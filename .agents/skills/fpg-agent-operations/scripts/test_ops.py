"""Runner contract tests; use temporary repositories and mocked child processes."""
import importlib.util
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import ops


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.lab = self.root / "fpg-lab"
        self.target = "workspaces/v3/tests/test_example.py"
        test = self.lab / self.target
        test.parent.mkdir(parents=True)
        test.touch()
        self.python = self.lab / ".venv" / (
            "Scripts/python.exe" if os.name == "nt" else "bin/python"
        )
        self.python.parent.mkdir(parents=True)
        self.python.touch()
        scope = patch.object(ops, "ROOT", self.root)
        scope.start()
        self.addCleanup(scope.stop)

    def invoke(self, *args, results=(0, 0, 0)):
        with patch.object(sys, "argv", ["ops.py", *args]), patch.object(
            ops, "run", side_effect=results
        ) as run:
            result = ops.main()
        return result, [call.args for call in run.call_args_list]

    def test_check_lints_before_tests_and_routes_to_workspace(self):
        status, calls = self.invoke("v3", "check", self.target, "--", "-q")
        self.assertEqual(status, 0)
        probe, lint, test = calls
        self.assertIn("ruff", probe[0])
        self.assertIn("pytest", probe[0])
        self.assertIn("workspaces/v3", lint[0])
        self.assertNotIn("workspaces", lint[0])
        self.assertEqual(test[0][:6], [self.python, "-m", "fpg_lab", "workspace", "v3", "test"])
        self.assertIn(self.target, test[0])
        self.assertIn("-q", test[0])
        self.assertIn("-x", test[0])
        self.assertIn("--tb=short", test[0])
        self.assertTrue(all(cwd == self.lab for _, cwd in calls))

    def test_lint_failure_stops_before_test(self):
        status, calls = self.invoke("v3", "check", self.target, results=(0, 1))
        self.assertEqual(status, 1)
        self.assertEqual(len(calls), 2)

    def test_test_action_preserves_unrestricted_diagnostics(self):
        status, calls = self.invoke("v3", "test", self.target, "--", "-q", results=(0, 0))
        self.assertEqual(status, 0)
        self.assertNotIn("-x", calls[-1][0])
        self.assertNotIn("--tb=short", calls[-1][0])

    def test_check_respects_explicit_diagnostic_options(self):
        status, calls = self.invoke("v3", "check", self.target, "--", "--maxfail=2", "--tb=long")
        self.assertEqual(status, 0)
        self.assertIn("--maxfail=2", calls[-1][0])
        self.assertIn("--tb=long", calls[-1][0])
        self.assertNotIn("-x", calls[-1][0])
        self.assertNotIn("--tb=short", calls[-1][0])

    def test_wrong_path_detected_before_launch(self):
        with patch.object(sys, "argv", ["ops.py", "v3", "check", "test_example.py"]), patch.object(
            ops, "run"
        ) as run, self.assertRaises(SystemExit) as raised:
            ops.main()
        self.assertEqual(raised.exception.code, 2)
        run.assert_not_called()

    def test_core_independent_workspace_type_check(self):
        toolkit_path = Path(__file__).resolve().parents[3] / "toolkit" / "cli.py"
        spec = importlib.util.spec_from_file_location("toolkit_cli", toolkit_path)
        toolkit = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(toolkit)
        (self.lab / "workspaces/v3/workspace.toml").write_text(
            'id = "v3"\nrequires_core = false\n', encoding="utf-8"
        )
        original_cwd, original_path = Path.cwd(), sys.path[:]
        self.addCleanup(os.chdir, original_cwd)
        self.addCleanup(lambda: sys.path.__setitem__(slice(None), original_path))
        with patch.object(toolkit, "ROOT", self.root), patch.object(
            sys, "argv", ["cli.py", "check", "--target", "v3", "--mypy-only", self.target]
        ), patch.object(toolkit.subprocess, "run") as run:
            run.return_value.returncode = 0
            run.return_value.stdout = run.return_value.stderr = ""
            self.assertEqual(toolkit.main(), 0)
        self.assertEqual(run.call_args.args[0][:3], [str(self.python), "-m", "mypy"])
        paths = run.call_args.kwargs["env"]["MYPYPATH"].split(os.pathsep)
        self.assertEqual(paths, [str(self.lab / "workspaces/v3"), str(self.lab / "src")])


if __name__ == "__main__":
    unittest.main()
