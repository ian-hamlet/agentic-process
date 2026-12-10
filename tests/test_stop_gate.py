"""Tests for hooks/stop_gate.py (rule C08)."""
import json
import subprocess
import sys
import unittest

from helpers import HOOKS, Project, git

STOP = str(HOOKS / "stop_gate.py")


def stop(project, active=False):
    payload = json.dumps({"cwd": str(project.root), "stop_hook_active": active})
    r = subprocess.run([sys.executable, "-I", STOP], input=payload, capture_output=True, text=True,
                       env={"PATH": "/usr/bin:/bin:/usr/local/bin"})
    return r.returncode, r.stdout + r.stderr


class StopGate(unittest.TestCase):
    def setUp(self):
        # The "fast test command" passes while tests/result says ok.
        self.p = Project(branch="develop", config={
            "commands": {"test_fast": "grep -q ok tests/result"},
            "paths": {"source": ["src"], "tests": ["tests"]},
        })
        self.p.write("tests/result", "ok\n")
        git(self.p.root, "add", ".")
        git(self.p.root, "commit", "-q", "-m", "chore: baseline")
        git(self.p.root, "checkout", "-q", "-b", "feat/SPEC-001-x")

    def tearDown(self):
        self.p.close()

    def commit(self, message):
        git(self.p.root, "add", ".")
        git(self.p.root, "commit", "-q", "-m", message)

    def test_no_code_changes_skips_tests(self):
        self.p.write("tests/result", "fail\n")  # would fail, but only docs changed
        self.commit("test: x")
        git(self.p.root, "checkout", "-q", "develop")
        self.p.write("docs/x.md", "x")
        self.commit("docs: x")
        rc, _ = stop(self.p)
        self.assertEqual(rc, 0)

    def test_passing_tests_let_the_turn_end(self):
        self.p.write("src/a.cs", "x")
        rc, out = stop(self.p)
        self.assertEqual(rc, 0, out)

    def test_failing_tests_send_the_agent_back(self):
        self.p.write("src/a.cs", "x")
        self.p.write("tests/result", "fail\n")
        rc, out = stop(self.p)
        self.assertEqual(rc, 2)
        self.assertIn("AEP Stop gate: fast tests fail", out)

    def test_second_failure_warns_instead_of_looping(self):
        self.p.write("src/a.cs", "x")
        self.p.write("tests/result", "fail\n")
        rc, out = stop(self.p, active=True)
        self.assertEqual(rc, 0)
        self.assertIn("still failing", out)

    def test_red_phase_commit_is_allowed_to_fail(self):
        self.p.write("tests/result", "fail\n")
        self.commit("test(SPEC-001): failing tests for AC-001..AC-002")
        rc, out = stop(self.p)
        self.assertEqual(rc, 0, out)

    def test_red_phase_with_uncommitted_code_runs_tests(self):
        self.p.write("tests/result", "fail\n")
        self.commit("test(SPEC-001): failing tests")
        self.p.write("src/a.cs", "x")
        rc, _ = stop(self.p)
        self.assertEqual(rc, 2)


if __name__ == "__main__":
    unittest.main()
