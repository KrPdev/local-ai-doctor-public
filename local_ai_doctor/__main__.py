"""One-shot loopback checks and offline report comparison."""

import argparse
import hashlib
import json
import os
import re
import stat
import sys
import time

from . import __version__
from .cli_text import DEFAULT_LANGUAGE, FR_COMPARE_ACTIONS, LANGUAGES, TEXT, language_from_argv
from .probe import _MODEL as SAFE_MODEL, _safe_model_id, inspect_endpoint, tidy_endpoint
from .system_context import execution_context


MAX_CONFIG_BYTES = 16 * 1024
SUPPORTED_CONTEXTS = ("windows", "wsl")
# These can be observed after TCP connects, before any HTTP status is known.
SILENT_REASONS = ("http_timeout", "http_interrupted")
FINGERPRINT = re.compile(r"[0-9a-f]{64}\Z")
DETAILS = TEXT[DEFAULT_LANGUAGE]["statuses"]
RESULT_KEYS = {
    "result_version", "mode", "context", "status", "duration_ms", "http_status",
    "network_used", "detail", "endpoint_fingerprint", "expected_model_fingerprint",
}


class InvalidInput(ValueError):
    """Malformed or inaccessible explicit input, with an optional safe context."""

    def __init__(self, *, context=None, reason=None):
        super().__init__()
        self.reason = reason
        self.context = context if type(context) is str and context in SUPPORTED_CONTEXTS else None


class SafeParser(argparse.ArgumentParser):
    def __init__(self, *args, language=DEFAULT_LANGUAGE, **kwargs):
        self.language = language
        help_enabled = kwargs.pop("add_help", True)
        super().__init__(*args, add_help=False, **kwargs)
        if help_enabled:
            self.add_argument("-h", "--help", action="help", help=TEXT[language]["help"])

    def error(self, message):
        # Do not echo arbitrary command-line arguments; they can contain credentials.
        self.print_usage(sys.stderr)
        self.exit(2, TEXT[self.language]["arguments"] + "\n")


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InvalidInput()
        result[key] = value
    return result


def _reject_json_constant(value):
    raise InvalidInput()


def _read_json_file(path):
    # Reject UNC/device paths and never block opening a FIFO. Policy permits only
    # the explicit input file, not any implied network-share, device or search.
    if not path or path.replace("\\", "/").startswith(("//", "/??/")):
        raise InvalidInput()
    flags = (os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
             | getattr(os, "O_NOFOLLOW", 0))
    try:
        # Windows does not offer O_NOFOLLOW; refuse obvious symlink inputs too.
        if os.path.islink(path):
            raise InvalidInput()
        fd = os.open(path, flags)
        try:
            file_status = os.fstat(fd)
            if not stat.S_ISREG(file_status.st_mode) or file_status.st_size > MAX_CONFIG_BYTES:
                raise InvalidInput()
            with os.fdopen(fd, "rb", closefd=False) as source:
                payload = source.read(MAX_CONFIG_BYTES + 1)
        finally:
            os.close(fd)
        if len(payload) > MAX_CONFIG_BYTES:
            raise InvalidInput()
        # In Windows PowerShell 5.1, ">" saves reports as UTF-16 with a byte order mark.
        encoding = "utf-16" if payload[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"
        return json.loads(payload.decode(encoding), object_pairs_hook=_unique_pairs,
                          parse_constant=_reject_json_constant)
    except (OSError, ValueError, RecursionError, UnicodeError) as error:
        raise InvalidInput() from error


def _load_check_config(path):
    value = _read_json_file(path)
    if not isinstance(value, dict):
        raise InvalidInput()
    context = value.get("context")
    if type(context) is not str or context not in SUPPORTED_CONTEXTS:
        raise InvalidInput()
    if set(value) != {"config_version", "context", "endpoint"}:
        raise InvalidInput(context=context)
    if type(value["config_version"]) is not int or value["config_version"] != 1:
        raise InvalidInput(context=context)
    endpoint = value["endpoint"]
    if not isinstance(endpoint, dict) or not {"url", "expected_model"} <= set(endpoint):
        raise InvalidInput(context=context)
    if not set(endpoint) <= {"url", "expected_model", "timeout_ms"}:
        raise InvalidInput(context=context)
    url = tidy_endpoint(endpoint["url"])
    model = endpoint["expected_model"]
    delay = endpoint.get("timeout_ms", 1500)
    if not isinstance(url, str) or not 1 <= len(url) <= 1024:
        raise InvalidInput(context=context, reason="invalid_address")
    if not isinstance(model, str) or SAFE_MODEL.fullmatch(model) is None:
        raise InvalidInput(context=context, reason="invalid_model")
    if type(delay) is not int or not 100 <= delay <= 5000:
        raise InvalidInput(context=context, reason="invalid_timeout")
    return context, url, model, delay / 1000


def _fingerprint(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _check_result(status, *, context=None, duration_ms=None, endpoint=None, expected_model=None,
                  http_status=None, reason=None, language=DEFAULT_LANGUAGE):
    text = TEXT[language]
    if type(http_status) is not int or not 100 <= http_status <= 599:
        http_status = None
    detail = text["statuses"][status]
    if status == "not_api":
        if http_status is None:
            # A local TCP connection can succeed while the HTTP status stays unknown.
            detail = text["http_unknown"]
        else:
            detail = text["http"].get(http_status, detail)
    if isinstance(reason, str) and (
        http_status is not None or status in ("unreachable", "invalid_config")
        or (status == "not_api" and reason in SILENT_REASONS)
    ):
        detail = text["reasons"].get(reason, detail)
    return {
        "result_version": 1,
        "mode": "check",
        "context": context,
        "status": status,
        "duration_ms": duration_ms,
        "http_status": http_status,
        "network_used": status != "invalid_config",
        "detail": detail,
        "endpoint_fingerprint": _fingerprint(endpoint) if endpoint else None,
        "expected_model_fingerprint": _fingerprint(expected_model) if expected_model else None,
    }


def _run_check(path, language=DEFAULT_LANGUAGE):
    """Return the public result and, apart from it, a similar listed ID for text output only."""
    try:
        context, url, expected_model, timeout = _load_check_config(path)
    except InvalidInput as error:
        return _check_result("invalid_config", context=error.context, reason=error.reason, language=language), None
    actual = execution_context()
    if actual in SUPPORTED_CONTEXTS and actual != context:
        # A mislabelled run would later look like evidence from the other system.
        return _check_result("invalid_config", context=context, reason="context_mismatch", language=language), None
    started = time.monotonic()
    probe = inspect_endpoint(url, expected_model, timeout=timeout)
    status = probe["status"]
    if status == "invalid_config":
        return _check_result(status, context=context, reason=probe.get("reason"), language=language), None
    similar = probe.get("similar_model") if status == "model_missing" else None
    return _check_result(
        status, context=context, duration_ms=int((time.monotonic() - started) * 1000),
        endpoint=probe.get("endpoint"), expected_model=expected_model,
        http_status=probe.get("http_status"), reason=probe.get("reason"), language=language,
    ), similar if _safe_model_id(similar) else None


def _demo_result(language=DEFAULT_LANGUAGE):
    return {
        "result_version": 1, "mode": "demo", "context": None, "status": "ok",
        "duration_ms": 42, "http_status": 200, "network_used": False,
        "detail": TEXT[language]["demo_detail"],
        "endpoint_fingerprint": None, "expected_model_fingerprint": None,
    }


def _validate_snapshot(value):
    required = {"result_version", "mode", "context", "status", "network_used"}
    if not isinstance(value, dict) or not required <= set(value) or not set(value) <= RESULT_KEYS:
        raise InvalidInput()
    if type(value["result_version"]) is not int or value["result_version"] != 1:
        raise InvalidInput()
    context = value["context"]
    if value["mode"] != "check" or (context is not None and context not in SUPPORTED_CONTEXTS):
        raise InvalidInput()
    if type(value["network_used"]) is not bool:
        raise InvalidInput()
    status = value["status"]
    if not isinstance(status, str) or status not in DETAILS:
        raise InvalidInput()
    if value["network_used"] != (status != "invalid_config") or (context is None and status != "invalid_config"):
        raise InvalidInput()
    duration = value.get("duration_ms")
    code = value.get("http_status")
    if duration is not None and (type(duration) is not int or not 0 <= duration <= 86_400_000):
        raise InvalidInput()
    if code is not None and (type(code) is not int or not 100 <= code <= 599):
        raise InvalidInput()
    for key in ("endpoint_fingerprint", "expected_model_fingerprint"):
        mark = value.get(key)
        if mark is not None and (not isinstance(mark, str) or FINGERPRINT.fullmatch(mark) is None):
            raise InvalidInput()
    # Ignore all free-text from previous reports; only forward allowlisted values.
    return {
        "result_version": 1, "mode": "check", "context": context, "status": status,
        "duration_ms": duration, "http_status": code, "network_used": value["network_used"],
        "endpoint_fingerprint": value.get("endpoint_fingerprint"),
        "expected_model_fingerprint": value.get("expected_model_fingerprint"),
    }


def _load_html_report(path):
    value = _read_json_file(path)
    if not isinstance(value, dict):
        raise InvalidInput()
    mode = value.get("mode")
    if mode == "check":
        return _validate_snapshot(value)
    if mode == "demo":
        version = value.get("result_version")
        duration = value.get("duration_ms")
        code = value.get("http_status")
        if type(version) is not int or version != 1 or value.get("network_used") is not False:
            raise InvalidInput()
        if value.get("status") not in ("ok", "healthy") or value.get("context") is not None:
            raise InvalidInput()
        if type(duration) is not int or not 0 <= duration <= 600_000 or type(code) is not int or not 100 <= code <= 599:
            raise InvalidInput()
        return {"mode": "demo", "status": "ok", "duration_ms": duration, "http_status": code}

    from .compare import ACTION_HINTS
    version = value.get("compare_version")
    if mode != "compare" or type(version) is not int or version != 1 or value.get("network_used") is not False:
        raise InvalidInput()
    allowed_statuses = (
        "invalid_report", "context_mismatch", "invalid_config", "unreachable_both", "unreachable_one",
        "api_not_confirmed", "model_expectation_required", "model_mismatch", "model_missing", "reachable_both",
    )
    status = value.get("status")
    if status not in allowed_statuses:
        raise InvalidInput()
    public = {"mode": mode, "status": status}
    reach = value.get("reachability")
    if reach not in ("both", "one", "neither", "unknown"):
        raise InvalidInput()
    public["reachability"] = reach
    for relation in ("endpoint_relation", "model_relation"):
        mark = value.get(relation)
        if mark not in ("same", "different", "unknown"):
            raise InvalidInput()
        public[relation] = mark
    for key in ("left", "right"):
        entry = value.get(key)
        if not isinstance(entry, dict):
            raise InvalidInput()
        context = entry.get("context")
        finding = entry.get("status")
        if context is not None and context not in SUPPORTED_CONTEXTS:
            raise InvalidInput()
        if not isinstance(finding, str) or (finding not in DETAILS and finding != "invalid_report"):
            raise InvalidInput()
        public[key] = {"context": context, "status": finding}
        code = entry.get("http_status")
        if code is not None and (type(code) is not int or not 100 <= code <= 599):
            raise InvalidInput()
        if finding == "not_api" and code is not None:
            public[key]["http_status"] = code
    actions = value.get("actions")
    if not isinstance(actions, list) or len(actions) > len(ACTION_HINTS):
        raise InvalidInput()
    if any(not isinstance(action, str) or action not in ACTION_HINTS for action in actions):
        raise InvalidInput()
    public["actions"] = actions
    return public


def _display(result, as_json, language=DEFAULT_LANGUAGE, similar_model=None):
    text = TEXT[language]
    if as_json:
        print(json.dumps(result, ensure_ascii=True, sort_keys=True))
    elif result.get("mode") == "compare":
        from .compare import ACTION_HINTS
        actions = ACTION_HINTS if language == "en" else FR_COMPARE_ACTIONS
        print(f"{text['comparison']}: {result['status']}")
        for side, context in (("left", "windows"), ("right", "wsl")):
            print(f"{context}: {result[side]['status']}")
        for action in result.get("actions", ()):
            hint = actions.get(action)
            if hint:
                print(f"- {hint}")
    elif result.get("mode") == "demo":
        print(text["demo_text"])
    else:
        context = result["context"] or text["unknown_context"]
        print(f"{context}: {result['status']}")
        print(result["detail"])
        if similar_model:
            print(text["similar_model"].format(name=similar_model))


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        # A limited console code page must not turn a finished check into a traceback.
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    argv = list(sys.argv[1:] if argv is None else argv)
    presentation = language_from_argv(argv)
    text = TEXT[presentation]
    # The raw formatter keeps one exit code per line.
    layout = {"epilog": text["exit_codes"], "formatter_class": argparse.RawDescriptionHelpFormatter}
    parser = SafeParser(prog="python -m local_ai_doctor", description=text["description"],
                        language=presentation, allow_abbrev=False, **layout)
    parser.add_argument("--version", action="version", version="Local AI Doctor " + __version__, help=text["version"])
    parser.add_argument("--lang", choices=LANGUAGES, default=DEFAULT_LANGUAGE, help=text["language"])
    commands = parser.add_subparsers(dest="command", required=True, title=text["commands"])
    sub = {}
    for name in ("check", "demo", "compare", "report"):
        command = commands.add_parser(name, help=text[name], description=text[name],
                                      language=presentation, allow_abbrev=False, **layout)
        # A subcommand override is optional; do not overwrite an explicit global switch.
        command.add_argument("--lang", choices=LANGUAGES, default=argparse.SUPPRESS, help=text["language"])
        if name != "report":
            command.add_argument("--json", action="store_true", help=text["json"])
        sub[name] = command
    sub["check"].add_argument("--config", required=True, metavar="PATH")
    sub["compare"].add_argument("--windows", required=True, metavar="PATH")
    sub["compare"].add_argument("--wsl", required=True, metavar="PATH")
    sub["report"].add_argument("--input", required=True, metavar="PATH")
    args = parser.parse_args(argv)
    language = args.lang
    text = TEXT[language]
    if args.command == "demo":
        _display(_demo_result(language), args.json, language)
        return 0
    if args.command == "report":
        from .report_html import render_report
        try:
            snapshot = _load_html_report(args.input)
        except InvalidInput:
            print(text["invalid_report"], file=sys.stderr)
            return 2
        # Character references keep the page intact through any console code page or shell redirection.
        page = render_report({**snapshot, "language": language})
        print(page.encode("ascii", "xmlcharrefreplace").decode("ascii"))
        return 0
    if args.command == "compare":
        from .compare import compare_snapshots
        readings = []
        for path in (args.windows, args.wsl):
            try:
                readings.append(_validate_snapshot(_read_json_file(path)))
            except InvalidInput:
                readings.append(None)
        contexts = [reading and reading["context"] for reading in readings]
        if contexts == ["wsl", "windows"]:
            print(text["swapped"], file=sys.stderr)
        readings = [reading if context == expected else None
                    for reading, context, expected in zip(readings, contexts, SUPPORTED_CONTEXTS)]
        _display(compare_snapshots(*readings), args.json, language)
        # Malformed inputs still return 2, but the valid side remains visible.
        return 2 if any(reading is None for reading in readings) else 0
    try:
        result, similar = _run_check(args.config, language)
    except Exception:
        # Keep unexpected probe errors from exposing input or server data in a traceback.
        print(text["check_failed"], file=sys.stderr)
        return 2
    _display(result, args.json, language, similar)
    return 0 if result["status"] == "ok" else 2 if result["status"] == "invalid_config" else 1


if __name__ == "__main__":
    raise SystemExit(main())
