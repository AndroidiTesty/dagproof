"""README.md and docs/EVIDENCE.md say only what the tests show.

- the claims table in docs/EVIDENCE.md names tests by their unittest id;
  every one of them must exist, and the number of claims stated above the
  table is the number of rows;
- every `python -m dagproof ...` line in a code block of README.md or
  docs/EVIDENCE.md that ends with `# exit N` is run as a real process from
  the repository root and must exit with N; the lines printed under it in the
  same block (up to the next command) must appear in what it really prints,
  so the README never shows output the program does not give;
- the table under "## The number" in README.md is what
  tools/proof_baseline.py measures;
- the graphlib baseline table in docs/EVIDENCE.md is what
  tools/graphlib_baseline.py measures (the full table needs the slow
  regeneration, DAGPROOF_SLOW=1);
- the test count under "## Numbers" is what unittest discovers;
- the workflows, and the example workflows in examples/ci, pin every action
  to a commit SHA and only the release workflow's publish job can write.
"""

import importlib
import os
import re
import shlex
import subprocess
import sys
import unittest

from tests.helpers import ROOT

README = os.path.join(ROOT, "README.md")
EVIDENCE = os.path.join(ROOT, "docs", "EVIDENCE.md")
WORKFLOWS = os.path.join(ROOT, ".github", "workflows")
EXAMPLE_WORKFLOWS = os.path.join(ROOT, "examples", "ci")
SLOW = os.environ.get("DAGPROOF_SLOW") == "1"


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def readme():
    return read(README)


def evidence():
    return read(EVIDENCE)


def section(text, heading):
    m = re.search(r"^## %s\n(.*?)(?=^## |\Z)" % re.escape(heading), text, re.M | re.S)
    if m is None:
        raise AssertionError("no section %r" % heading)
    return m.group(1)


def table_rows(text):
    """Cells of every Markdown table row in text, header and rule rows left out."""
    rows = []
    for line in text.splitlines():
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if all(set(c) <= set("-") for c in cells):
            continue
        rows.append(cells)
    return rows[1:] if rows else rows


def claims():
    """[(claim, [test id, ...])] from the claims table."""
    rows = []
    for cells in table_rows(section(evidence(), "Claims and the tests that prove them")):
        if len(cells) == 2:
            rows.append((cells[0], re.findall(r"`([^`]+)`", cells[1])))
    return rows


def resolve(test_id):
    """The test method for `package.module.Class.method`, or None."""
    module, cls, method = test_id.rsplit(".", 2)
    try:
        mod = importlib.import_module(module)
    except ImportError:
        return None
    return getattr(getattr(mod, cls, None), method, None)


COMMAND = re.compile(r"^python -m dagproof (.*?)\s+# exit (\d)\b")


def commands():
    """[(argv, expected exit, [output lines shown under it])] from both files."""
    out = []
    for text in (readme(), evidence()):
        for block in re.findall(r"^```\n(.*?)^```", text, re.M | re.S):
            current = None
            for line in block.splitlines():
                m = COMMAND.match(line)
                if m:
                    current = (shlex.split(m.group(1)), int(m.group(2)), [])
                    out.append(current)
                elif re.match(r"^(python|git|cd|#)\b", line) or not line.strip():
                    current = None if line.startswith(("python", "git", "cd")) else current
                elif current is not None:
                    current[2].append(line.strip())
    return out


def run_cli(argv):
    p = subprocess.run([sys.executable, "-m", "dagproof"] + argv,
                       capture_output=True, cwd=ROOT, timeout=120)
    return p.returncode, p.stdout + p.stderr


class ClaimsTable(unittest.TestCase):
    def test_every_named_test_exists(self):
        rows = claims()
        self.assertGreaterEqual(len(rows), 15)
        for claim, ids in rows:
            with self.subTest(claim=claim[:60]):
                self.assertTrue(ids, "a claim without a test")
                for test_id in ids:
                    self.assertTrue(test_id.startswith("tests.test_"), test_id)
                    self.assertTrue(callable(resolve(test_id)), "no such test: " + test_id)

    def test_stated_number_of_claims(self):
        text = section(evidence(), "Claims and the tests that prove them")
        m = re.match(r"\s*(\d+) claims\.", text)
        self.assertIsNotNone(m, "no 'N claims.' at the start of the claims section")
        self.assertEqual(int(m.group(1)), len(claims()))

    def test_readme_links_the_evidence(self):
        self.assertIn("(docs/EVIDENCE.md", readme())

    def test_resolve_finds_a_missing_test(self):
        # the check above would be worthless if resolve() accepted anything
        self.assertIsNone(resolve("tests.test_solve.Feasible.test_does_not_exist"))
        self.assertIsNone(resolve("tests.test_no_such_module.A.test_b"))
        self.assertIsNotNone(resolve("tests.test_solve.Feasible.test_diamond"))


class ReadmeCommands(unittest.TestCase):
    def test_commands_give_the_stated_exit_codes(self):
        cmds = commands()
        self.assertGreaterEqual(len(cmds), 10)
        self.assertEqual({code for _, code, _ in cmds}, {0, 1, 2, 3})
        for argv, code, _shown in cmds:
            with self.subTest(argv=" ".join(argv)):
                got, output = run_cli(argv)
                self.assertEqual(got, code, output.decode("utf-8", "replace"))
                self.assertNotIn(b"Traceback", output)

    def test_shown_output_is_what_the_command_prints(self):
        shown = [(argv, lines) for argv, _, lines in commands() if lines]
        self.assertGreaterEqual(len(shown), 2)
        for argv, lines in shown:
            _, output = run_cli(argv)
            printed = output.decode("utf-8", "replace").replace("\r\n", "\n")
            for line in lines:
                with self.subTest(argv=" ".join(argv), line=line):
                    self.assertIn(line, printed)

    def test_hand_written_answer_is_rejected_for_the_stated_reason(self):
        code, output = run_cli(["check", "examples/release.plan", "examples/release.18days.json"])
        self.assertEqual(code, 1)
        self.assertIn(b"C117 'test' starts on day 14 before 'build' ends on day 15", output)
        # the forged answer claims 18 days; the shortest schedule takes 19
        code, output = run_cli(["examples/release.plan"])
        self.assertEqual(code, 0)
        self.assertIn(b'"makespan": 19', output)


class ProofBaseline(unittest.TestCase):
    def test_numbers_in_readme(self):
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        try:
            import proof_baseline
        finally:
            sys.path.pop(0)
        res = proof_baseline.measure()
        va, fs = res["valid alternative"], res["false shortest"]
        # what the README says in words: diff rejects every valid alternative,
        # the check without a proof accepts every false claim, dagproof neither
        self.assertEqual(va["diff"], va["cases"])
        self.assertEqual(fs["no proof"], fs["cases"])
        self.assertEqual((va["dagproof"], fs["dagproof"]), (0, 0))
        # a second solver you trust catches both too (first floor k2, finding 5)
        self.assertEqual((va["own solver"], fs["own solver"]), (0, 0))
        rows = {r[0].strip("`*"): r[1:] for r in table_rows(section(readme(), "The number"))}
        names = {"diff": "compare with the solver's own output (diff)",
                 "no proof": "check the schedule itself, without a proof",
                 "own solver": "recompute the length with your own second solver",
                 "dagproof": "dagproof check"}
        for m, label in names.items():
            with self.subTest(method=m):
                cells = [c.strip("*") for c in rows[label]]
                self.assertEqual(cells, ["%d of %d" % (va[m], va["cases"]),
                                         "%d of %d" % (fs[m], fs["cases"])])
        self.assertIn("on %d random plans" % proof_baseline.PLANS, section(readme(), "The number"))


class GraphlibBaseline(unittest.TestCase):
    # class -> (plans, graphlib rejects, dagproof gives the expected answer)
    FULL = {"cycle": (15, 15, 15), "undefined": (4, 0, 4), "duplicate": (2, 1, 2)}

    def test_numbers_in_evidence(self):
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        try:
            import graphlib_baseline
        finally:
            sys.path.pop(0)
        totals, _rows = graphlib_baseline.measure(slow=SLOW)
        got = {c: (t["cases"] + t["skipped"] * (not SLOW), t["graphlib"], t["dagproof"])
               for c, t in totals.items()}
        if SLOW:
            self.assertEqual(got, self.FULL)
        else:
            # the two big round-2 cycle plans are skipped without DAGPROOF_SLOW
            self.assertEqual(totals["cycle"]["skipped"], 2)
            self.assertEqual(totals["cycle"]["graphlib"], 13)
            self.assertEqual(totals["cycle"]["dagproof"], 13)
            self.assertEqual(got, dict(self.FULL, cycle=(15, 13, 13)))
        text = section(evidence(), "graphlib baseline")
        for c, (n, g, d) in self.FULL.items():
            self.assertIn("| %s | %d | %d | %d |" % (c, n, g, d), text)
        # graphlib names the problem itself only for cycles: it accepts every
        # undefined name, and the one duplicate plan it rejects is rejected
        # for the cycle in it
        plans = sum(n for n, _, _ in self.FULL.values())
        named = self.FULL["cycle"][1]
        caught = sum(d for _, _, d in self.FULL.values())
        self.assertIn("in %d of %d plans; dagproof in %d of %d" % (named, plans, caught, plans), text)


class Numbers(unittest.TestCase):
    def test_test_count(self):
        m = re.search(r"runs \*\*(\d+) tests\*\*", section(evidence(), "Numbers"))
        self.assertIsNotNone(m, "no 'runs **N tests**' under Numbers")
        found = unittest.defaultTestLoader.discover(ROOT, top_level_dir=ROOT).countTestCases()
        self.assertEqual(int(m.group(1)), found,
                         "docs/EVIDENCE.md, Numbers: update the test count to %d" % found)

    def test_test_time_in_readme_is_the_ci_range_in_evidence(self):
        # README once said "about 20 s" with nothing behind it. The time now
        # lives in EVIDENCE (CI step times from the GitHub API); README
        # repeats only the range, and this keeps the two the same.
        m = re.search(r"^python -m unittest\s+# (\d+) to (\d+) s in CI$", readme(), re.M)
        self.assertIsNotNone(m, "README: no '# A to B s in CI' after python -m unittest")
        rows = [r for r in table_rows(section(evidence(), "Numbers"))
                if r[0] in ("ubuntu", "macOS", "Windows")]
        self.assertEqual(len(rows), 3)
        spans = [re.fullmatch(r"(\d+) to (\d+) s", r[1]) for r in rows]
        self.assertTrue(all(spans), rows)
        low = min(int(x.group(1)) for x in spans)
        high = max(int(x.group(2)) for x in spans)
        self.assertEqual((int(m.group(1)), int(m.group(2))), (low, high))


class Workflows(unittest.TestCase):
    def files(self):
        # the repository's workflows and the example workflows for users
        found = []
        for d in (WORKFLOWS, EXAMPLE_WORKFLOWS):
            names = sorted(n for n in os.listdir(d) if n.endswith((".yml", ".yaml")))
            self.assertTrue(names, d)
            found += [(n, read(os.path.join(d, n))) for n in names]
        return found

    def test_actions_are_pinned_to_a_sha(self):
        seen = 0
        for name, text in self.files():
            for ref in re.findall(r"^\s*-?\s*uses:\s*(\S+)", text, re.M):
                seen += 1
                with self.subTest(workflow=name, uses=ref):
                    self.assertRegex(ref, r"@[0-9a-f]{40}$")
        self.assertGreater(seen, 0)

    def test_only_publish_can_write(self):
        writers = []
        for name, text in self.files():
            job = None
            for line in text.splitlines():
                m = re.match(r"^  ([A-Za-z0-9_-]+):\s*$", line)
                if m:
                    job = m.group(1)
                if re.search(r"^\s*[a-z-]+:\s*write\b", line):
                    writers.append((name, job))
        self.assertEqual(writers, [("release.yml", "publish")])


if __name__ == "__main__":
    unittest.main()
