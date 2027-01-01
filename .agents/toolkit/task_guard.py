"""Small, opt-in Codex hook guard for complete implementation tasks.

Run as a UserPromptSubmit or Stop command hook; input and output use JSON stdin/stdout.
"""

import hashlib
import json
import os
from pathlib import Path
import re
import sys
from datetime import datetime, timezone

MAX_CONTINUATIONS = 3
STATE_DIR = Path(__file__).resolve().parent / "scratch" / "task-guard"
MARKER = re.compile(r"<!--\s*task-guard:\s*(completed|blocked)\s*-->\s*$", re.I)
BLOCKER = re.compile(r"(?im)^\s*BLOCKER:\s*(.{20,})$")
HUMAN_ACTION = re.compile(r"(?im)^\s*HUMAN_ACTION:\s*(.{20,})$")
NOT_EXTERNAL = re.compile(
    r"\b(unfinished|incomplete|remaining|remains|further execution|"
    r"further verification|not yet complete|more work)\b", re.I
)
CONTINUATION_PREFIX = "Task guard continuation:"


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _state_path(payload):
    session = payload.get("session_id")
    if not isinstance(session, str) or not session:
        return None
    # A blocked Stop creates a new prompt/turn: preserve state across those turns.
    key = hashlib.sha256(session.encode()).hexdigest()[:32]
    directory = Path(os.environ.get("TASK_GUARD_STATE_DIR", STATE_DIR))
    return directory / f"{key}.json"


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def _submit(payload):
    # Do not track delegated worker prompts or ordinary conversational turns.
    if payload.get("agent_id"):
        return None
    prompt = payload.get("prompt", "")
    if not isinstance(prompt, str):
        return None
    path = _state_path(payload)
    if path is None:
        return None
    # Codex may emit a UserPromptSubmit for a Stop-hook continuation.
    # Keep its existing counter rather than treating it as a new task.
    if prompt.startswith(CONTINUATION_PREFIX):
        return None
    if not (
        re.search(r"\[task-guard\]", prompt, re.I)
        or re.search(r"(?im)^\s*#+\s*implementation task\b", prompt)
    ):
        # An unrelated new user prompt must not inherit an unfinished task.
        path.unlink(missing_ok=True)
        return None
    _write(path, {
        "status": "in_progress",
        "started_at": _now(),
        "continuation_count": 0,
        "last_stop_at": None,
    })
    return {
        "hookSpecificOutput": {
            "hookEventName": "UserPromptSubmit",
            "additionalContext": (
                "Task completion guard active for this turn. Finish all approved scope and "
                "verification. At the end of your final response append "
                "<!-- task-guard:completed --> only when complete. "
                "Only a genuine EXTERNAL blocker qualifies: state BLOCKER: with the "
                "external obstacle, then HUMAN_ACTION: with the specific action needed "
                "from a person, followed by <!-- task-guard:blocked -->. "
                "Remaining implementation, tests or audits are NOT blockers. "
                "Do not claim completion for partial work."
            ),
        }
    }


def _stop(payload):
    path = _state_path(payload)
    if path is None or not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("status") != "in_progress":
        return None
    message = payload.get("last_assistant_message") or ""
    if not isinstance(message, str):
        message = ""
    match = MARKER.search(message)
    if match:
        kind = match.group(1).lower()
        blocker = BLOCKER.search(message)
        human_action = HUMAN_ACTION.search(message)
        genuine_blocker = (
            blocker is not None
            and human_action is not None
            and not NOT_EXTERNAL.search(blocker.group(1))
            and not NOT_EXTERNAL.search(human_action.group(1))
        )
        if kind == "completed" or (kind == "blocked" and genuine_blocker):
            data["status"] = kind
            data["last_stop_at"] = _now()
            _write(path, data)
            return None
    data["last_stop_at"] = _now()
    if data["continuation_count"] >= MAX_CONTINUATIONS:
        data["status"] = "retry_limit_reached"
        _write(path, data)
        return {"systemMessage": "Task guard reached its continuation limit. Stop normally; report incomplete work or blockers accurately."}
    data["continuation_count"] += 1
    _write(path, data)
    return {
        "decision": "block",
        "reason": (
            f"{CONTINUATION_PREFIX} completion is not confirmed (continuation "
            f"{data['continuation_count']}/{MAX_CONTINUATIONS}). Review the full original "
            "implementation requirements and verify remaining work. Continue if actionable. "
            "When fully complete append <!-- task-guard:completed --> to the final "
            "response. Ordinary unfinished work is not a blocker: continue it. "
            "For a genuine external dependency, provide BLOCKER: and HUMAN_ACTION: "
            "lines explaining the missing prerequisite and required human action, "
            "then append <!-- task-guard:blocked -->. Do not mark partial work complete."
        ),
    }


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in {"submit", "stop"}:
        print("usage: task_guard.py submit|stop", file=sys.stderr)
        return 2
    try:
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict):
            return 0
        result = (_submit if sys.argv[1] == "submit" else _stop)(payload)
        if result is not None or sys.argv[1] == "stop":
            print(json.dumps(result if result is not None else {}))
    except (OSError, ValueError, TypeError) as exc:
        # A broken local tracker must never trap an agent in a stop loop.
        print(f"task guard unavailable: {exc}", file=sys.stderr)
        if sys.argv[1] == "stop":
            print("{}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
