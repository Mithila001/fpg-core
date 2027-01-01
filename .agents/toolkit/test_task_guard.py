"""Standard-library regression tests for the Codex task completion guard."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).with_name("task_guard.py")


class TaskGuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = {**os.environ, "TASK_GUARD_STATE_DIR": self.tmp.name}
        self.payload = {"session_id": "session-1", "turn_id": "turn-1"}

    def hook(self, phase, **extra):
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), phase],
            input=json.dumps({**self.payload, **extra}), text=True, capture_output=True,
            env=self.env, check=True,
        )
        return json.loads(proc.stdout) if proc.stdout else None

    def state(self):
        paths = list(Path(self.tmp.name).glob("*.json"))
        self.assertEqual(len(paths), 1)
        return json.loads(paths[0].read_text(encoding="utf-8"))

    def test_plain_prompts_are_ignored(self):
        self.assertIsNone(self.hook("submit", prompt="Explain what a hook is"))
        self.assertEqual(self.hook("stop", last_assistant_message="Done"), {})
        self.assertEqual(list(Path(self.tmp.name).iterdir()), [])

    def test_implementation_header_activates(self):
        output = self.hook("submit", prompt="# Implementation Task: Fix geometry")
        self.assertEqual(output["hookSpecificOutput"]["hookEventName"], "UserPromptSubmit")
        self.assertEqual(self.state()["status"], "in_progress")

    def test_marker_activates_but_subagents_do_not(self):
        self.assertIsNone(self.hook("submit", prompt="[task-guard] do it", agent_id="worker-1"))
        self.hook("submit", prompt="[task-guard] do it")
        self.assertEqual(self.state()["continuation_count"], 0)

    def test_completed_allows_stop(self):
        self.hook("submit", prompt="[task-guard] build")
        self.assertEqual(self.hook("stop", last_assistant_message="Tests passed.\n<!-- task-guard:completed -->"), {})
        self.assertEqual(self.state()["status"], "completed")

    def test_unverified_stop_requests_continuation(self):
        self.hook("submit", prompt="[task-guard] build")
        result = self.hook("stop", last_assistant_message="Finished the first module.")
        self.assertEqual(result["decision"], "block")
        self.assertEqual(self.state()["continuation_count"], 1)

    def test_blocker_needs_specific_explanation(self):
        self.hook("submit", prompt="[task-guard] build")
        result = self.hook("stop", last_assistant_message="<!-- task-guard:blocked -->")
        self.assertEqual(result["decision"], "block")
        self.assertEqual(self.hook("stop", last_assistant_message=(
            "BLOCKER: Cannot access the protected deployment credentials.\n"
            "HUMAN_ACTION: Grant the required repository secret permissions.\n"
            "<!-- task-guard:blocked -->")), {})
        self.assertEqual(self.state()["status"], "blocked")

    def test_bounded_continuation(self):
        self.hook("submit", prompt="[task-guard] build")
        for _ in range(3):
            self.assertEqual(self.hook("stop", last_assistant_message="not done")["decision"], "block")
        self.assertIn("continuation limit", self.hook("stop", last_assistant_message="still unfinished")["systemMessage"])
        self.assertEqual(self.state()["status"], "retry_limit_reached")
        self.assertEqual(self.hook("stop", last_assistant_message="done"), {})

    def test_continuation_survives_new_turn_and_submit_hook(self):
        self.hook("submit", prompt="[task-guard] build")
        first = self.hook("stop", last_assistant_message="Partial work.")
        self.assertEqual(first["decision"], "block")
        self.assertEqual(self.hook("submit", turn_id="turn-2", prompt=first["reason"]), None)
        second = self.hook("stop", turn_id="turn-2", last_assistant_message="Still partial.")
        self.assertEqual(second["decision"], "block")
        self.assertEqual(self.state()["continuation_count"], 2)

    def test_unfinished_verification_is_not_an_external_blocker(self):
        self.hook("submit", prompt="[task-guard] build")
        response = (
            "Phase D is not yet complete.\n"
            "BLOCKER: The full requested verification remains unfinished.\n"
            "HUMAN_ACTION: Further execution is needed before completion.\n"
            "<!-- task-guard:blocked -->"
        )
        self.assertEqual(self.hook("stop", last_assistant_message=response)["decision"], "block")
        self.assertEqual(self.state()["status"], "in_progress")

    def test_blocked_without_human_action_is_rejected(self):
        self.hook("submit", prompt="[task-guard] build")
        response = (
            "BLOCKER: Cannot access protected deployment credentials.\n"
            "<!-- task-guard:blocked -->"
        )
        self.assertEqual(self.hook("stop", last_assistant_message=response)["decision"], "block")

    def test_unrelated_prompt_clears_active_session(self):
        self.hook("submit", prompt="[task-guard] build")
        self.assertIsNone(self.hook("submit", turn_id="turn-2", prompt="Explain architecture"))
        self.assertEqual(self.hook("stop", turn_id="turn-2", last_assistant_message="done"), {})
        self.assertEqual(list(Path(self.tmp.name).glob("*.json")), [])

    def test_other_sessions_are_isolated(self):
        self.hook("submit", prompt="[task-guard] build")
        self.assertEqual(self.hook("stop", session_id="another-session", last_assistant_message="done"), {})
        self.assertEqual(self.state()["status"], "in_progress")

    def test_corrupt_state_fails_open(self):
        self.hook("submit", prompt="[task-guard] build")
        next(Path(self.tmp.name).glob("*.json")).write_text("bad json", encoding="utf-8")
        self.assertEqual(self.hook("stop", last_assistant_message="done"), {})


if __name__ == "__main__":
    unittest.main()
