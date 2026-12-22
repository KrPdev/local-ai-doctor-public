"""Read-only comparison of two manually obtained, sanitized v1 check reports."""

import re
from typing import NamedTuple, Optional


CHECK_STATUSES = frozenset({"ok", "unreachable", "not_api", "model_missing", "invalid_config"})
CONTEXTS = frozenset({"windows", "wsl"})
VALID_MODEL_OUTCOMES = frozenset({"ok", "model_missing"})
MAX_REPORT_FIELDS = 32
_HEX_DIGEST = re.compile(r"[0-9a-f]{64}\Z")

ACTION_HINTS = {
    "use_named_live_reports": "Use two saved check reports, one from each named context.",
    "use_distinct_contexts": "Run the check separately in Windows and WSL and label each run correctly.",
    "review_configuration": "Review the invalid local configuration before comparing the two checks.",
    "check_configured_service": "Check whether the explicitly configured service is currently available in each context.",
    "recheck_unreachable_context": "Repeat the check from the context that did not get a response.",
    "review_endpoint_api": "Verify that the configured endpoint serves the expected model-list API.",
    "configure_expected_model": "Set the same explicit expected model in the two configurations before comparing models.",
    "align_expected_models": "The two configurations expect different models; choose one common model for a parity check.",
    "verify_model_registration": "Verify that the responding service lists the configured model in the affected context.",
    "review_configured_endpoints": "The configured endpoint addresses differ. Check whether the configurations are meant to target the same endpoint.",
    "matching_addresses_not_same_service": "Matching addresses do not establish that both contexts reached the same service.",
    "test_clients_separately": "If a client still fails, verify its own configuration separately; these checks did not exercise the client.",
}


class _Reading(NamedTuple):
    context: Optional[str]
    status: str
    endpoint_fingerprint: Optional[str]
    model_fingerprint: Optional[str]
    http_status: Optional[int]

    @property
    def confirmed_http(self):
        # Old reports may omit status codes, but valid model-list outcomes require HTTP.
        return self.status in VALID_MODEL_OUTCOMES or (self.status == "not_api" and self.http_status is not None)

    def summary(self):
        result = {"context": self.context, "status": self.status}
        # Only the ambiguous not_api case needs extra observed HTTP evidence.
        if self.status == "not_api" and self.http_status is not None:
            result["http_status"] = self.http_status
        return result


def _fingerprint(value):
    return value is None or (
        type(value) is str and len(value) == 64 and _HEX_DIGEST.fullmatch(value) is not None
    )


def _reading(report):
    if type(report) is not dict or len(report) > MAX_REPORT_FIELDS:
        return None
    version = report.get("result_version")
    context = report.get("context")
    status = report.get("status")
    mode = report.get("mode")
    network_used = report.get("network_used")
    endpoint_fingerprint = report.get("endpoint_fingerprint")
    model_fingerprint = report.get("expected_model_fingerprint")
    http_status = report.get("http_status")
    if http_status is not None and (type(http_status) is not int or not 100 <= http_status <= 599):
        return None
    if type(version) is not int or version != 1 or type(mode) is not str or mode != "check":
        return None
    if context is not None and (type(context) is not str or context not in CONTEXTS):
        return None
    if type(status) is not str or status not in CHECK_STATUSES:
        return None
    if network_used is not (status != "invalid_config"):
        return None
    if not (_fingerprint(endpoint_fingerprint) and _fingerprint(model_fingerprint)):
        return None
    if status == "invalid_config":
        endpoint_fingerprint = model_fingerprint = None
    return _Reading(context, status, endpoint_fingerprint, model_fingerprint, http_status)


def _relation(left, right):
    if left is None or right is None:
        return "unknown"
    return "same" if left == right else "different"


def compare_snapshots(left, right) -> dict:
    """Compare two saved v1 check results without reading anything or probing a service.

    Context labels are user-declared. Reachability here means an HTTP response to
    this particular check. A not_api report without a status can describe malformed
    bytes rather than a confirmed HTTP response. This does not connect failures to a firewall, prove the
    Windows and WSL loopback targets share a backend, or verify client integrations.
    Only categorical results are copied out. Endpoint and model fingerprints are
    compared for equality but are never included in the comparison.
    """
    lhs, rhs = _reading(left), _reading(right)
    default_side = {"context": None, "status": "invalid_report"}
    out = {
        "compare_version": 1,
        "mode": "compare",
        "network_used": False,
        "status": "invalid_report",
        "left": lhs.summary() if lhs is not None else default_side.copy(),
        "right": rhs.summary() if rhs is not None else default_side.copy(),
        "reachability": "unknown",
        "endpoint_relation": "unknown",
        "model_relation": "unknown",
        "actions": [],
    }

    def result(status, *actions):
        out["status"] = status
        out["actions"].extend(actions)
        return out

    if lhs is None or rhs is None:
        return result("invalid_report", "use_named_live_reports")
    if {lhs.context, rhs.context} != CONTEXTS:
        return result("context_mismatch", "use_distinct_contexts")
    if "invalid_config" in {lhs.status, rhs.status}:
        return result("invalid_config", "review_configuration")

    endpoint_relation = _relation(lhs.endpoint_fingerprint, rhs.endpoint_fingerprint)
    model_relation = _relation(lhs.model_fingerprint, rhs.model_fingerprint)
    out["endpoint_relation"] = endpoint_relation
    out["model_relation"] = model_relation
    responded = sum(item.confirmed_http for item in (lhs, rhs))
    out["reachability"] = ("neither", "one", "both")[responded]

    if any(item.status == "not_api" and not item.confirmed_http for item in (lhs, rhs)):
        result("api_not_confirmed", "review_endpoint_api")
    elif responded == 0:
        result("unreachable_both", "check_configured_service")
    elif responded == 1:
        result("unreachable_one", "recheck_unreachable_context")
    elif "not_api" in {lhs.status, rhs.status}:
        result("api_not_confirmed", "review_endpoint_api")
    elif model_relation == "unknown":
        result("model_expectation_required", "configure_expected_model")
    elif model_relation == "different":
        result("model_mismatch", "align_expected_models")
    elif "model_missing" in {lhs.status, rhs.status}:
        result("model_missing", "verify_model_registration")
    else:
        result("reachable_both", "test_clients_separately")

    if endpoint_relation == "different":
        out["actions"].append("review_configured_endpoints")
    elif endpoint_relation == "same":
        out["actions"].append("matching_addresses_not_same_service")
    return out
