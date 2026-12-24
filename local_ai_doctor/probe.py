"""On-demand, bounded inspection of one configured loopback model API."""

import errno
from http.client import HTTPException, HTTPResponse, IncompleteRead
import io
import json
import re
import socket
import struct
import sys
import time
from typing import NamedTuple, Optional


_ENDPOINT = re.compile(r"http://(127\.0\.0\.1|localhost|\[::1\]):([0-9]{1,5})/v1")
# "@" marks a quantization variant in LM Studio (model@q4_k_m); "+" joins adapters.
_MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,127}")
_MAX_TIMEOUT = 5.0
_MAX_BODY = 256 * 1024
_MAX_WIRE = _MAX_BODY + 32 * 1024
_MAX_DISPLAYED_MODELS = 100
# Windows may expose native Winsock codes instead of POSIX errno values.
_REFUSED_CODES = {errno.ECONNREFUSED, 10061}
_TIMEOUT_CODES = {errno.ETIMEDOUT, 10060}
_HTTP_ERRORS = {
    401: ("auth_required", "The model-list endpoint requires authentication."),
    403: ("forbidden", "The model-list endpoint denied access."),
    404: ("wrong_route", "The model-list route was not found."),
    429: ("rate_limited", "The model-list request was rate limited."),
}


class _ResponseLimit(ValueError):
    """The response exceeds the inspection budget."""


class _DeadlineReader(io.RawIOBase):
    """Bound each socket read by the same deadline, including slow HTTP headers."""

    def __init__(self, sock, deadline):
        self._sock = sock
        self._deadline = deadline
        self._budget = _MAX_WIRE

    def readable(self):
        return True

    def readinto(self, buffer):
        if not buffer:
            return 0
        if self._budget <= 0:
            raise _ResponseLimit
        self._sock.settimeout(_seconds_left(self._deadline))
        amount = self._sock.recv_into(memoryview(buffer)[: self._budget])
        self._budget -= amount
        return amount


class _ResponseSocket:
    """Supply HTTPResponse with a deadline- and size-bounded buffered stream."""

    def __init__(self, sock, deadline):
        self._sock = sock
        self._deadline = deadline

    def makefile(self, mode):
        if mode != "rb":
            raise ValueError("Binary response expected")
        return io.BufferedReader(_DeadlineReader(self._sock, self._deadline))


def _seconds_left(deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError
    return remaining


def _safe_model_id(value):
    return (
        isinstance(value, str)
        and _MODEL.fullmatch(value) is not None
        and "//" not in value
        and re.match(r"[A-Za-z]:/", value) is None
        and all(part not in {".", ".."} for part in value.split("/"))
    )


def _result(status, endpoint="", expected_model="", available_models=None, detail="",
            *, http_status=None, reason=None, similar_model=None):
    return {
        "status": status,
        "endpoint": endpoint,
        "expected_model": expected_model,
        "available_models": [] if available_models is None else available_models,
        "detail": detail,
        "http_status": http_status,
        "reason": reason,
        "similar_model": similar_model,
    }


def _response_code(response):
    value = getattr(response, "status", None)
    return value if type(value) is int and 100 <= value <= 599 else None


def _reject_json_constant(_):
    raise ValueError("Invalid JSON number")


def _unique_json_members(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Ambiguous JSON member")
        result[key] = value
    return result


class _Target(NamedTuple):
    normalized: str
    authority: str
    address: tuple
    family: int


class _ModelList(NamedTuple):
    status: str
    detail: str
    http_status: Optional[int]
    reason: Optional[str]
    models: tuple[str, ...]
    incomplete: bool


def tidy_endpoint(endpoint):
    """Drop the single trailing slash often copied with a base URL; validation stays strict."""
    return endpoint[:-1] if isinstance(endpoint, str) and endpoint.endswith("/v1/") else endpoint


def _report_refusal_promptly(sock):
    """Ask Windows not to retry a refused loopback connection.

    By default Windows retries for about two seconds, so a shorter deadline turns
    every refusal into a timeout. Best effort (Windows 10 1709 or later): if the
    option is unavailable, the connection simply keeps its normal behavior.
    """
    if sys.platform != "win32":
        return
    try:
        import ctypes
        from ctypes import wintypes

        handle = sock.fileno()
        # TCP_INITIAL_RTO_PARAMETERS: unspecified RTT, no SYN retransmission.
        options = struct.pack("=HBx", 0xFFFF, 0xFE)
        control = ctypes.WinDLL("ws2_32", winmode=0x800).WSAIoctl
        control.argtypes = [ctypes.c_size_t, wintypes.DWORD, ctypes.c_char_p, wintypes.DWORD, ctypes.c_void_p,
                            wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p, ctypes.c_void_p]
        control.restype = ctypes.c_int
        returned = wintypes.DWORD()
        control(handle, 0x98000011, options, len(options), None, 0, ctypes.byref(returned), None, None)
    except (AttributeError, OSError):
        return


def _local_target(endpoint):
    match = _ENDPOINT.fullmatch(endpoint) if isinstance(endpoint, str) else None
    if match is None or not 1 <= int(match[2]) <= 65535:
        return None
    host, port = match[1], int(match[2])
    ipv6 = host == "[::1]"
    authority = f"{'[::1]' if ipv6 else '127.0.0.1'}:{port}"
    address = ("::1", port, 0, 0) if ipv6 else ("127.0.0.1", port)
    family = socket.AF_INET6 if ipv6 else socket.AF_INET
    return _Target(f"http://{authority}/v1", authority, address, family)


def _valid_timeout(timeout):
    return not isinstance(timeout, bool) and isinstance(timeout, (int, float)) and 0 < timeout <= _MAX_TIMEOUT


def _matches_socket_error(error, codes):
    return error.errno in codes or getattr(error, "winerror", None) in codes


def _is_timeout(error):
    return isinstance(error, (TimeoutError, socket.timeout)) or _matches_socket_error(error, _TIMEOUT_CODES)


def _http_error(code):
    if 300 <= code < 400:
        return "redirect_not_followed", "HTTP redirect not followed."
    if code in _HTTP_ERRORS:
        return _HTTP_ERRORS[code]
    if 500 <= code < 600:
        return "server_error", "The server returned an HTTP error."
    return "unexpected_http_status", "The model-list endpoint did not return HTTP 200."


def _request_model_list(target, timeout):
    _, authority, address, family = target
    request = (
        f"GET /v1/models HTTP/1.1\r\nHost: {authority}\r\n"
        "Accept: application/json\r\nAccept-Encoding: identity\r\nConnection: close\r\n\r\n"
    ).encode("ascii")

    response = None
    connecting = connected = False

    def observed(status, detail, *, models=(), reason=None, incomplete=False):
        return _ModelList(status, detail, _response_code(response), reason, models, incomplete)

    try:
        # A family-specific socket and a literal avoid URLs, proxies and DNS in transport.
        deadline = time.monotonic() + timeout
        with socket.socket(family, socket.SOCK_STREAM) as sock:
            sock.settimeout(_seconds_left(deadline))
            _report_refusal_promptly(sock)
            connecting = True
            sock.connect(address)
            connected = True
            sock.settimeout(_seconds_left(deadline))
            sock.sendall(request)
            with HTTPResponse(_ResponseSocket(sock, deadline), method="GET") as response:
                response.begin()
                code = _response_code(response)
                if code is None:
                    return observed(
                        "not_api", "Endpoint returned an invalid HTTP status.", reason="invalid_http_response",
                    )
                if code != 200:
                    reason, detail = _http_error(code)
                    return observed("not_api", detail, reason=reason)
                if response.getheader("Content-Encoding", "").strip().lower() not in ("", "identity"):
                    return observed(
                        "not_api", "Encoded responses are not inspected.", reason="unsupported_content_encoding",
                    )
                lengths = [value.strip(" \t") for value in response.headers.get_all("Content-Length", [])]
                if lengths and (len(lengths) != 1 or re.fullmatch(r"[0-9]{1,10}", lengths[0]) is None):
                    return observed("not_api", "Endpoint returned an invalid response.", reason="invalid_http_response")
                length = int(lengths[0]) if lengths else None
                if length is not None and length > _MAX_BODY:
                    raise _ResponseLimit
                if response.chunked and length is not None:
                    return observed("not_api", "Endpoint returned an invalid response.", reason="invalid_http_response")
                body = response.read(_MAX_BODY + 1)
                if len(body) > _MAX_BODY:
                    raise _ResponseLimit
                if length is not None and len(body) != length:
                    return observed("not_api", "Endpoint response was incomplete.", reason="response_incomplete")
    except _ResponseLimit:
        return observed("not_api", "Endpoint response was too large.", reason="response_too_large")
    except OSError as error:
        # A refused connection is evidence about this port at this moment,
        # not proof that the selected engine is stopped.
        timed_out = _is_timeout(error)
        if not connected:
            if connecting and (
                isinstance(error, ConnectionRefusedError) or _matches_socket_error(error, _REFUSED_CODES)
            ):
                return observed("unreachable", "The local TCP connection was refused.", reason="connect_refused")
            if timed_out:
                return observed("unreachable", "The local TCP connection timed out.", reason="connect_timeout")
            return observed("unreachable", "A local TCP connection could not be made.", reason="connect_failed")
        if _response_code(response) is None:
            if timed_out:
                return observed("not_api", "TCP connected, but no HTTP status arrived in time.", reason="http_timeout")
            return observed("not_api", "TCP connected, but reading HTTP was interrupted.", reason="http_interrupted")
        if timed_out:
            return observed(
                "not_api", "The HTTP response did not complete before the deadline.",
                reason="response_timeout",
            )
        return observed(
            "not_api", "The HTTP response was interrupted.", reason="response_interrupted",
        )
    except IncompleteRead:
        return observed("not_api", "Endpoint response was incomplete.", reason="response_incomplete")
    except (HTTPException, ValueError, OverflowError):
        if not connected:
            return observed("unreachable", "A local TCP connection could not be made.", reason="connect_failed")
        return observed("not_api", "Endpoint returned an invalid HTTP response.", reason="invalid_http_response")

    try:
        payload = json.loads(body, parse_constant=_reject_json_constant,
                             object_pairs_hook=_unique_json_members)
    except (ValueError, RecursionError):
        return observed("not_api", "Endpoint did not return a JSON model list.", reason="model_catalog_shape")
    data = payload.get("data") if isinstance(payload, dict) else None
    if isinstance(payload, dict) and payload.get("object") == "list" and payload.get("data", ()) is None:
        data = []  # Several Ollama versions send null when no model is installed.
    if not isinstance(data, list):
        return observed("not_api", "Endpoint did not return a JSON model list.", reason="model_catalog_shape")

    valid_ids = set()
    incomplete = False
    for item in data:
        identifier = item.get("id") if isinstance(item, dict) else None
        if _safe_model_id(identifier):
            valid_ids.add(identifier)
        else:
            incomplete = True
    return observed("ok", "", models=tuple(sorted(valid_ids)), incomplete=incomplete)


def _ask(endpoint, target, timeout):
    """Read the list once; for "localhost" only, also try IPv6 after an explicit IPv4 refusal.

    Many clients resolve "localhost" to both loopback addresses. Both attempts share
    one deadline, and any answer or timeout on IPv4 is kept as it is.
    """
    if not endpoint.startswith("http://localhost:"):
        return target, _request_model_list(target, timeout)
    started = time.monotonic()
    reply = _request_model_list(target, timeout)
    remaining = timeout - (time.monotonic() - started)
    if reply.reason != "connect_refused" or remaining <= 0:
        return target, reply
    other = _local_target(endpoint.replace("localhost", "[::1]", 1))
    second = _request_model_list(other, remaining)
    return (target, reply) if second.status == "unreachable" else (other, second)


def _similar_model(expected, models):
    """Find the only listed ID that differs by letter case or the ":latest" tag.

    This is a hint for the person reading the result. It never counts as a match.
    """
    def base(value):
        value = value.casefold()
        return value[:-len(":latest")] if value.endswith(":latest") else value

    close = [name for name in models if base(name) == base(expected)]
    return close[0] if len(close) == 1 else None


def inspect_endpoint(endpoint: str, expected_model: str, timeout: float = 1.5) -> dict:
    """Check one loopback model list. Never invokes a model or follows redirects."""
    target = _local_target(endpoint)
    if target is None:
        return _result(
            "invalid_config",
            expected_model=expected_model if _safe_model_id(expected_model) else "",
            detail="Use an explicit loopback HTTP address, port and /v1.",
            reason="invalid_address",
        )
    if not _safe_model_id(expected_model):
        return _result(
            "invalid_config", target.normalized, detail="Invalid expected model identifier.", reason="invalid_model",
        )
    if not _valid_timeout(timeout):
        return _result(
            "invalid_config", target.normalized, expected_model, detail="Timeout must be between 0 and 5 seconds.",
            reason="invalid_timeout",
        )

    target, reply = _ask(endpoint, target, timeout)

    def observed(status, detail, *, models=None, reason=None, similar_model=None):
        return _result(
            status, target.normalized, expected_model, models, detail,
            http_status=reply.http_status, reason=reason, similar_model=similar_model,
        )

    if reply.status != "ok":
        return observed(reply.status, reply.detail, reason=reply.reason)
    visible = list(reply.models[:_MAX_DISPLAYED_MODELS])
    if expected_model in reply.models:
        if expected_model not in visible:
            visible[-1] = expected_model
        return observed("ok", "The model is listed. No generation was tested.", models=visible)
    # An exact observed match establishes presence. Do not infer absence from rows we could not interpret.
    if reply.incomplete:
        return observed("not_api", "The model list contains unrecognized entries.", reason="model_catalog_incomplete")
    if not reply.models:
        return observed("model_missing", "The model list is empty.", reason="model_catalog_empty")
    return observed("model_missing", "The expected model was not listed.", models=visible,
                    similar_model=_similar_model(expected_model, reply.models))


def fetch_model_catalog(base_url: str, timeout: float = 1.5) -> dict:
    """Fetch selectable model IDs once, for an explicit local UI action.

    IDs are exact, sanitized, deduplicated and bounded to 100. No endpoint, raw
    response or headers are returned. This function neither logs nor persists IDs.
    """
    target = _local_target(base_url)
    if target is None or not _valid_timeout(timeout):
        return {"status": "invalid_config", "model_ids": (), "http_status": None, "reason": None}

    _, reply = _ask(base_url, target, timeout)
    status, reason = reply.status, reply.reason
    models = ()
    if status == "ok":
        models = reply.models[:_MAX_DISPLAYED_MODELS]
        if reply.incomplete:
            reason = "model_catalog_incomplete"
            if not models:
                status = "not_api"
        elif len(reply.models) > _MAX_DISPLAYED_MODELS:
            reason = "model_catalog_truncated"
    return {"status": status, "model_ids": models, "http_status": reply.http_status, "reason": reason}
