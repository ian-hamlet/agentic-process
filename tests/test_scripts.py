"""Tests for scripts/traceability.py (C01-C04), next_id.py and doc_drift.py (C05)."""
import unittest

from helpers import Project

try:
    import yaml  # noqa: F401  (doc_drift needs it; skip its tests without it)
    HAVE_YAML = True
except ImportError:
    HAVE_YAML = False

SPEC = """---
id: SPEC-001
status: {status}
---
# SPEC-001: x

### REQ-001: The system shall x.
- **AC-001**: Given a, when b, then c.
- **AC-002**: Given a, when d, then e.
"""
PLAN = """---
status: {status}
---
| AC-001 | AC_001_c |
| AC-002 | AC_002_e |
"""


class Traceability(unittest.TestCase):
    def setUp(self):
        self.p = Project()

    def tearDown(self):
        self.p.close()

    def spec(self, status="approved", plan_status=None, folder="SPEC-001-x", text=None):
        self.p.write("docs/specs/%s/spec.md" % folder, text or SPEC.format(status=status))
        if plan_status:
            self.p.write("docs/specs/%s/test-plan.md" % folder, PLAN.format(status=plan_status))

    def test_passes_with_no_specs(self):
        rc, out = self.p.run_script("traceability.py")
        self.assertEqual(rc, 0, out)

    def test_passes_when_every_ac_is_planned_and_tested(self):
        self.spec(plan_status="approved")
        self.p.write("tests/T.cs", "void AC_001_c(){}\nvoid AC_002_e(){}\n")
        rc, out = self.p.run_script("traceability.py", "--matrix")
        self.assertEqual(rc, 0, out)
        self.assertIn("| SPEC-001 | approved | approved | REQ-001 | AC-001 | yes | 1 (tests/T.cs:1) |", out)

    def test_c01_approved_spec_ac_missing_from_plan(self):
        self.spec(plan_status="draft")
        self.p.write("docs/specs/SPEC-001-x/test-plan.md", "---\nstatus: draft\n---\n| AC-001 |\n")
        rc, out = self.p.run_script("traceability.py")
        self.assertEqual(rc, 1)
        self.assertIn("C01 SPEC-001: AC-002 is not in the test plan", out)

    def test_c02_approved_plan_ac_without_test(self):
        self.spec(plan_status="approved")
        self.p.write("tests/T.cs", "void AC_001_c(){}\n")
        rc, out = self.p.run_script("traceability.py")
        self.assertEqual(rc, 1)
        self.assertIn("C02 SPEC-001: no test names AC-002", out)

    def test_c02_not_checked_while_plan_is_draft(self):
        self.spec(plan_status="draft")
        rc, out = self.p.run_script("traceability.py")
        self.assertEqual(rc, 0, out)

    def test_c03_test_names_unknown_ac(self):
        self.spec(status="draft")
        self.p.write("tests/T.cs", "void AC_007_z(){}\n")
        rc, out = self.p.run_script("traceability.py")
        self.assertEqual(rc, 1)
        self.assertIn("C03 tests name AC-007", out)

    def test_c04_ac_defined_in_two_specs(self):
        self.spec(status="draft")
        self.spec(status="draft", folder="SPEC-002-y", text=SPEC.replace("SPEC-001", "SPEC-002").format(status="draft"))
        rc, out = self.p.run_script("traceability.py")
        self.assertEqual(rc, 1)
        self.assertIn("C04 AC-001 is defined in both SPEC-001 and SPEC-002", out)

    def test_done_spec_without_plan_fails(self):
        self.spec(status="done")
        rc, out = self.p.run_script("traceability.py")
        self.assertEqual(rc, 1)
        self.assertIn("C01 SPEC-001 is done but has no test-plan.md", out)

    def test_paths_come_from_config(self):
        self.p.write("process/config.json", '{"paths": {"specs": "specs", "tests": ["test"]}}')
        self.spec(plan_status="approved", folder="../../specs/SPEC-001-x")
        self.p.write("test/t.py", "def test_AC_001_c(): pass\ndef test_AC_002_e(): pass\n")
        rc, out = self.p.run_script("traceability.py")
        self.assertEqual(rc, 0, out)
        self.assertIn("1 specs, 2 ACs", out)


class NextId(unittest.TestCase):
    def setUp(self):
        self.p = Project()

    def tearDown(self):
        self.p.close()

    def test_first_id(self):
        rc, out = self.p.run_script("next_id.py", "SPEC")
        self.assertEqual((rc, out.strip()), (0, "SPEC-001"))

    def test_counts_past_the_highest_defined_id(self):
        self.p.write("docs/specs/SPEC-004-x/spec.md", SPEC)
        self.p.write("docs/records/DEF-009.md", "x")
        self.assertEqual(self.p.run_script("next_id.py", "SPEC")[1].strip(), "SPEC-005")
        self.assertEqual(self.p.run_script("next_id.py", "AC", "--count", "2")[1].split(), ["AC-003", "AC-004"])
        self.assertEqual(self.p.run_script("next_id.py", "DEF")[1].strip(), "DEF-010")

    def test_ignores_ids_outside_definition_folders(self):
        self.p.write("README.md", "See SPEC-050 and AC-099.")
        self.assertEqual(self.p.run_script("next_id.py", "SPEC")[1].strip(), "SPEC-001")

    def test_rejects_unknown_prefix(self):
        rc, _ = self.p.run_script("next_id.py", "XYZ")
        self.assertNotEqual(rc, 0)


@unittest.skipUnless(HAVE_YAML, "PyYAML not installed")
class DocDrift(unittest.TestCase):
    def setUp(self):
        self.p = Project()
        self.p.write("src/Program.cs", "const int MinInterval = 15;\n")

    def tearDown(self):
        self.p.close()

    def doc(self, value):
        self.p.write("docs/architecture/overview.md", (
            "---\nfacts:\n  min_interval:\n    value: %s\n    source: src/Program.cs\n"
            "    pattern: 'MinInterval\\s*=\\s*(\\d+)'\n---\n# Overview\n") % value)

    def run_drift(self):
        import subprocess, sys
        from helpers import SCRIPTS
        r = subprocess.run([sys.executable, str(SCRIPTS / "doc_drift.py")], cwd=str(self.p.root),
                           capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr

    def test_matching_fact_passes(self):
        self.doc(15)
        rc, out = self.run_drift()
        self.assertEqual(rc, 0, out)

    def test_drifted_fact_fails(self):
        self.doc(30)
        rc, out = self.run_drift()
        self.assertEqual(rc, 1, out)


if __name__ == "__main__":
    unittest.main()
