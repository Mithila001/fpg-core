"""Application payload measurements for one owned MCP experiment."""

import hashlib
import json
from typing import Any


def payload_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
        "utf-8", errors="backslashreplace",
    )


class InteractionTotals:
    def __init__(self) -> None:
        self.summary: dict[str, Any] = {
            "total": 0, "by_capability": {}, "by_outcome": {},
            "successful": 0, "rejected": 0, "errors": 0, "unavailable": 0,
            "request_bytes": 0, "response_bytes": 0,
            "direct_candidate_requests": 0, "reference_candidate_requests": 0,
            "repeated_requests": 0, "repetition_complete": True, "rejected_completions": 0,
        }
        self._seen: set[bytes] = set()

    def add(self, capability: str, arguments: dict[str, Any], request: bytes,
            response: dict[str, Any] | None) -> dict[str, Any]:
        outcome = response["status"] if response is not None else "handler_error"
        response_size = len(payload_bytes(response)) if response is not None else 0
        request_digest = hashlib.sha256(capability.encode("utf-8") + b"\0")
        request_digest.update(request)
        identity = request_digest.digest()
        repeated = identity in self._seen
        if not repeated:
            # ponytail: bound fingerprint memory; use a disk-backed index if exact
            # repetition across more than 10,000 distinct requests is needed.
            if len(self._seen) < 10_000:
                self._seen.add(identity)
            else:
                self.summary["repetition_complete"] = False
        direct = arguments.get("candidate_document") is not None
        reference = arguments.get("candidate_reference") is not None
        data = response.get("data", {}) if response is not None else {}
        completion_rejected = (
            capability == "complete_experiment" and data.get("completion_accepted") is False
        )
        execution_rejected = outcome == "unavailable" and "execution_status" in data
        self.summary["total"] += 1
        for field, key in (("by_capability", capability), ("by_outcome", outcome)):
            counts = self.summary[field]
            counts[key] = counts.get(key, 0) + 1
        if outcome in {"internal_error", "handler_error"}:
            self.summary["errors"] += 1
        elif outcome in {"invalid_input", "resource_limit"} or completion_rejected or execution_rejected:
            self.summary["rejected"] += 1
        elif outcome in {"ok", "partial"}:
            self.summary["successful"] += 1
        elif outcome == "unavailable":
            self.summary["unavailable"] += 1
        self.summary["request_bytes"] += len(request)
        self.summary["response_bytes"] += response_size
        self.summary["direct_candidate_requests"] += direct
        self.summary["reference_candidate_requests"] += reference
        self.summary["repeated_requests"] += repeated
        self.summary["rejected_completions"] += completion_rejected
        return {
            "operation_status": outcome, "request_bytes": len(request), "response_bytes": response_size,
            "request_fingerprint": identity.hex(), "repeated_request": (
                repeated if repeated or self.summary["repetition_complete"] else None
            ),
            "direct_candidate_request": direct, "reference_candidate_request": reference,
        }
