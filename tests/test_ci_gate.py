"""The CI gate example, examples/ci/plan-gate.yml, does what its comment says.

Its "plan gate" step is cut out of the workflow file and run with bash
(tools/gate_example.py), on the examples and on a plan written here: a plan
that fits passes, a late plan fails with over and fix, a cycle and a broken
plan fail too. The download step is not run here (it needs the network and a
release); dagproof's CI runs the same gate on a freshly built dagproof.pyz.
"""

import os
import re
import sys
import tempfile
import unittest

from tests.helpers import ROOT

sys.path.insert(0, os.path.join(ROOT, "tools"))
try:
    import gate_example
finally:
    sys.path.pop(0)

BASH = gate_example.find_bash()


@unittest.skipIf(BASH is None, "no bash")
class Gate(unittest.TestCase):
    def gate(self, *plans):
        p = gate_example.run(list(plans), dagproof="python -m dagproof", capture=True)
        return p.returncode, (p.stdout + p.stderr).decode("utf-8", "replace").replace("\r\n", "\n")

    def test_a_plan_that_fits_passes(self):
        code, out = self.gate("examples/release.plan")
        self.assertEqual(code, 0, out)
        self.assertIn("examples/release.plan: OK", out)
        self.assertNotIn("::error", out)

    def test_a_late_plan_fails_with_over_and_fix(self):
        code, out = self.gate("examples/late.plan")
        self.assertEqual(code, 1, out)
        self.assertIn("::error file=examples/late.plan::'release' cannot end before day 19, "
                      "its limit is day 18: 1 day late; smallest fix: move the deadline to day 19", out)

    def test_one_late_plan_fails_the_whole_gate(self):
        code, out = self.gate("examples/late.plan", "examples/release.plan")
        self.assertEqual(code, 1, out)
        self.assertIn("examples/release.plan: OK", out)

    def test_a_missed_by_is_named_in_the_fix(self):
        with tempfile.TemporaryDirectory() as d:
            plan = os.path.join(d, "by.plan")
            with open(plan, "w", encoding="utf-8", newline="\n") as f:
                f.write("deadline 30d\ntask a 5d\ntask b 4d after a by 7d\n")
            code, out = self.gate(plan)
        self.assertEqual(code, 1, out)
        self.assertIn("'b' cannot end before day 9, its limit is day 7: 2 days late; "
                      "smallest fix: move the 'by' of 'b' to day 9", out)

    def test_a_cycle_and_a_broken_plan_fail(self):
        code, out = self.gate("examples/loop.plan")
        self.assertEqual(code, 1, out)
        self.assertIn("the plan has a cycle: code -> fix -> review -> code", out)
        code, out = self.gate("examples/typo.plan")
        self.assertEqual(code, 1, out)
        self.assertIn("E203", out)
        self.assertIn("cannot read this plan (exit 2", out)
        self.assertNotIn("Traceback", out)


class Example(unittest.TestCase):
    def test_the_repository_ci_runs_this_gate(self):
        with open(os.path.join(ROOT, ".github", "workflows", "test.yml"), encoding="utf-8") as f:
            ci = f.read()
        self.assertIn("python tools/gate_example.py examples/release.plan", ci)
        self.assertIn("python tools/gate_example.py examples/late.plan", ci)

    def test_the_gate_step_exists_and_the_download_is_verified(self):
        script = gate_example.gate_script()
        self.assertIn("$DAGPROOF solve", script)
        self.assertIn("$DAGPROOF check", script)
        download = gate_example.gate_script(step="download dagproof.pyz and verify SHA256SUMS")
        self.assertIn("sha256sum -c SHA256SUMS", download)
        with open(gate_example.WORKFLOW, encoding="utf-8") as f:
            text = f.read()
        self.assertRegex(text, r"(?m)^permissions:\n  contents: read$")
        self.assertIn("persist-credentials: false", text)
        self.assertTrue(re.search(r"(?m)^\s*DAGPROOF_VERSION: v\d", text))

    def test_readme_links_the_example(self):
        with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f:
            self.assertIn("(examples/ci/plan-gate.yml)", f.read())


if __name__ == "__main__":
    unittest.main()
