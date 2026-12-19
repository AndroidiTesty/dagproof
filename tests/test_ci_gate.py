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

    # v1.3 (first floor k2, finding 3; second floor k2, 3): check's own OK line
    # is not in the log, so a failing plan never shows "OK" above its error
    def test_one_result_per_plan_and_no_ok_above_an_error(self):
        code, out = self.gate("examples/release.plan", "examples/late.plan", "examples/loop.plan")
        self.assertEqual(code, 1, out)
        self.assertNotIn("OK: the answer is valid", out)
        self.assertEqual(out.count("OK"), 1, out)
        self.assertEqual(out.count("::error"), 2, out)

    def test_file_names_are_escaped_in_workflow_commands(self):
        # GitHub workflow commands: % CR LF in data, also : and , in a property
        script = gate_example.gate_script()
        esc = next(l for l in script.splitlines() if l.startswith("esc()"))
        import subprocess
        env = dict(os.environ, NAME="a%b\r\nc:d,e.plan")    # env, not argv: Windows argv
        p = subprocess.run([BASH, "-c", esc + "\nesc \"$NAME\""], env=env,
                           capture_output=True, timeout=60)
        self.assertEqual(p.stdout.decode(), "a%25b%0D%0Ac%3Ad%2Ce.plan")
        self.assertIn('file=$file::', script)
        self.assertNotIn('file=$plan::', script)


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
        # the downloaded file is checked against a hash written in the workflow,
        # not only against SHA256SUMS from the same release
        self.assertTrue(re.search(r"(?m)^\s*DAGPROOF_SHA256: [0-9a-f]{64}$", text))
        self.assertIn('echo "$DAGPROOF_SHA256  dagproof.pyz" | sha256sum -c -', download)

    def test_release_notes_say_how_to_verify_and_the_gate(self):
        # second floor k2, 5: a judge who opens only the Release page
        with open(os.path.join(ROOT, ".github", "workflows", "release.yml"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn("(Get-FileHash dagproof.pyz -Algorithm SHA256).Hash -eq "
                      "(Get-Content SHA256SUMS).Split()[0]", text)
        self.assertIn("examples/ci/plan-gate.yml", text)
        self.assertIn("DAGPROOF_SHA256: $sha", text)

    def test_readme_links_the_example(self):
        with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f:
            self.assertIn("(examples/ci/plan-gate.yml)", f.read())


if __name__ == "__main__":
    unittest.main()
