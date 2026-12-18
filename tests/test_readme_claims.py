"""README.md says only what the tests show.

- the table under "## Claims and the tests that prove them" (folded in a
  <details> block, whose <summary> states the number of claims) names tests
  by their unittest id; every one of them must exist;
- the number at the top of the README (graphlib 15 of 21, dagproof 21 of 21)
  is the one the graphlib baseline table gives;
- every `python -m dagproof ...` line in a README code block that ends with
  `# exit N` is run as a real process from the repository root and must exit
  with N;
- the graphlib baseline table is what tools/graphlib_baseline.py measures
  (the full table needs the slow regeneration, DAGPROOF_SLOW=1).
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
SLOW = os.environ.get("DAGPROOF_SLOW") == "1"


def readme():
    with open(README, encoding="utf-8") as f:
        return f.read()


def section(text, heading):
    m = re.search(r"^## %s\n(.*?)(?=^## |\Z)" % re.escape(heading), text, re.M | re.S)
    if m is None:
        raise AssertionError("README has no section %r" % heading)
    return m.group(1)


def claims():
    """[(claim, [test id, ...])] from the claims table."""
    rows = []
    for line in section(readme(), "Claims and the tests that prove them").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) != 2 or cells[0] in ("Claim", "") or set(cells[0]) <= set("-"):
            continue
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


def commands():
    """[(argv, expected exit)] from README code blocks."""
    out = []
    for block in re.findall(r"^```\n(.*?)^```", readme(), re.M | re.S):
        for line in block.splitlines():
            m = re.match(r"^python -m dagproof (.*?)\s+# exit (\d)\b", line)
            if m:
                out.append((shlex.split(m.group(1)), int(m.group(2))))
    return out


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

    def test_summary_states_the_number_of_claims(self):
        text = section(readme(), "Claims and the tests that prove them")
        m = re.search(r"<summary>(\d+) claims", text)
        self.assertIsNotNone(m, "no <summary> with the number of claims")
        self.assertEqual(int(m.group(1)), len(claims()))
        # the table must sit inside the <details> block, with blank lines so GitHub renders it
        start, end = text.index("<details>"), text.index("</details>")
        self.assertIn("\n\n| Claim | Tests |", text[start:end])

    def test_resolve_finds_a_missing_test(self):
        # the check above would be worthless if resolve() accepted anything
        self.assertIsNone(resolve("tests.test_solve.Feasible.test_does_not_exist"))
        self.assertIsNone(resolve("tests.test_no_such_module.A.test_b"))
        self.assertIsNotNone(resolve("tests.test_solve.Feasible.test_diamond"))


class ReadmeCommands(unittest.TestCase):
    def test_commands_give_the_stated_exit_codes(self):
        cmds = commands()
        self.assertGreaterEqual(len(cmds), 10)
        self.assertEqual({code for _, code in cmds}, {0, 1, 2, 3})
        for argv, code in cmds:
            with self.subTest(argv=" ".join(argv)):
                p = subprocess.run([sys.executable, "-m", "dagproof"] + argv,
                                   capture_output=True, cwd=ROOT, timeout=120)
                self.assertEqual(p.returncode, code, p.stderr.decode("utf-8", "replace"))
                self.assertNotIn(b"Traceback", p.stderr)

    def test_hand_written_answer_is_rejected_for_the_stated_reason(self):
        p = subprocess.run([sys.executable, "-m", "dagproof", "check", "examples/release.plan",
                            "examples/release.18days.json"],
                           capture_output=True, cwd=ROOT, timeout=120)
        self.assertEqual(p.returncode, 1)
        self.assertTrue(p.stderr.startswith(b"C117 "), p.stderr)


class GraphlibBaseline(unittest.TestCase):
    # class -> (plans, graphlib rejects, dagproof gives the expected answer)
    FULL = {"cycle": (15, 15, 15), "undefined": (4, 0, 4), "duplicate": (2, 1, 2)}

    def test_numbers_in_readme(self):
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
        text = section(readme(), "graphlib baseline")
        for c, (n, g, d) in self.FULL.items():
            self.assertIn("| %s | %d | %d | %d |" % (c, n, g, d), text)

    def test_number_at_the_top(self):
        # graphlib names the problem itself only for cycles: it accepts every
        # undefined name, and the one duplicate plan it rejects is rejected
        # for the cycle in it (the baseline section says so)
        plans = sum(n for n, _, _ in self.FULL.values())
        named = self.FULL["cycle"][1]
        caught = sum(d for _, _, d in self.FULL.values())
        intro = readme().split("\n## ", 1)[0]
        self.assertIn("names the real problem in **%d of %d**" % (named, plans), intro)
        self.assertIn("dagproof in **%d of %d**" % (caught, plans), intro)
        self.assertIn("in %d of %d plans; dagproof in %d of %d" % (named, plans, caught, plans),
                      section(readme(), "graphlib baseline"))


if __name__ == "__main__":
    unittest.main()
