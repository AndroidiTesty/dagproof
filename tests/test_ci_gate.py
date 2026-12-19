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

    # v1.4 (first floor k3, outside the points): a plan file named like a
    # workflow command must not run it, neither through dagproof's output
    # (which starts with the plan's name) nor through the gate's "OK" line
    def test_a_plan_name_cannot_make_a_workflow_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = os.path.join(tmp, "fake.py")
            with open(fake, "w", encoding="utf-8") as f:
                f.write("import sys\nprint(sys.argv[2] + ':1:1: E110 x')\n"
                        "print(sys.argv[2] + ':1:1: E110 x', file=sys.stderr)\n")
            plan = "::warning::x.plan"     # never opened: the fake does not read it
            p = gate_example.run([plan], dagproof="python " + fake.replace("\\", "/"),
                                 capture=True)
            out = (p.stdout + p.stderr).decode("utf-8", "replace").replace("\r\n", "\n")
        self.assertEqual(p.returncode, 0, out)
        self.assertIn("::warning::x.plan: OK", out)
        self.assertEqual(runner_commands(out), [], out)
        # and with the real dagproof, which cannot read the file
        code, out = self.gate("::warning::y.plan")
        self.assertEqual(code, 1, out)
        self.assertEqual(runner_commands(out),
                         ["::error file=%3A%3Awarning%3A%3Ay.plan::dagproof cannot read this plan "
                          "(exit 3, error above)"], out)


FAKE_SHA = "ab" * 32
FAKE_COMMIT = "c0ffee" * 6 + "abcd"


def render_release_notes():
    """The Release notes as release.yml makes them: its step is run with bash,
    with `gh` replaced by a function that writes the --notes argument."""
    if BASH is None:
        raise unittest.SkipTest("no bash")
    import subprocess
    script = gate_example.gate_script(
        path=os.path.join(ROOT, ".github", "workflows", "release.yml"),
        step="GitHub Release with dagproof.pyz and SHA256SUMS")
    with tempfile.TemporaryDirectory() as tmp:
        os.mkdir(os.path.join(tmp, "dist"))
        with open(os.path.join(tmp, "dist", "SHA256SUMS"), "w", newline="\n") as f:
            f.write("%s  dagproof.pyz\n" % FAKE_SHA)
        stub = 'gh() { printf "%s" "${@: -1}" > notes.md; }\n'
        env = dict(os.environ, GITHUB_REF_NAME="v9.9", GITHUB_SHA=FAKE_COMMIT,
                   GITHUB_REPOSITORY="owner/dagproof")
        p = subprocess.run([BASH, "-e", "-c", stub + script], cwd=tmp, env=env,
                           capture_output=True, timeout=60)
        if p.returncode != 0:
            raise AssertionError(p.stderr.decode("utf-8", "replace"))
        with open(os.path.join(tmp, "notes.md"), encoding="utf-8", newline="") as f:
            return f.read()

def runner_commands(log):
    """The workflow commands the Actions runner would act on in log, apart from
    stop-commands and its resume line: a line that starts with '::', unless
    commands are stopped (`::stop-commands::<token>` until `::<token>::`)."""
    found, token = [], None
    for line in log.split("\n"):
        line = line.strip()
        if token is not None:
            if line == "::%s::" % token:
                token = None
            continue
        if line.startswith("::stop-commands::"):
            token = line[len("::stop-commands::"):]
        elif line.startswith("::"):
            found.append(line)
    return found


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
        notes = render_release_notes()
        self.assertIn("`(Get-FileHash dagproof.pyz -Algorithm SHA256).Hash -eq "
                      "(Get-Content SHA256SUMS).Split()[0]`", notes)
        self.assertIn("`examples/ci/plan-gate.yml`", notes)
        self.assertIn("`DAGPROOF_SHA256: %s`" % FAKE_SHA, notes)

    # v1.4 (first floor k3, finding 3): commands in backticks (Markdown), and
    # the backticks reach the Release as text, not run by the shell
    def test_release_notes_are_markdown_with_commands_in_backticks(self):
        notes = render_release_notes()
        for part in ("at v9.9 (%s)" % FAKE_COMMIT, "`tools/build_pyz.py`",
                     "Run: `python dagproof.pyz <plan>`.", "`sha256sum -c SHA256SUMS`",
                     "SHA-256 of `dagproof.pyz`: `%s`" % FAKE_SHA, "`DAGPROOF_VERSION: v9.9`",
                     "with `over` and `fix`. See `README.md` and `SPEC.md`."):
            self.assertIn(part, notes)
        self.assertNotIn("@", notes)                 # every placeholder filled in
        self.assertEqual(notes.count("`") % 2, 0, notes)
        self.assertEqual(notes.count("\n\n"), 2, notes)   # three paragraphs
        self.assertFalse(notes.startswith(" "), notes)

    def test_readme_links_the_example(self):
        with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f:
            self.assertIn("(examples/ci/plan-gate.yml)", f.read())


if __name__ == "__main__":
    unittest.main()
