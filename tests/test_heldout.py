"""Held-out round 1: a sealed set written from an earlier SPEC by an author who
never saw the code (tests/heldout/round1/SEALED.md, provenance and the first
run in tests/heldout/PROVENANCE.md).

- every file of the set matches its SHA-256 in SEALED.md;
- files over 1 MB are not committed: gen.py (itself sealed) regenerates the
  whole set into a temporary directory and every generated file must match
  SEALED.md byte for byte;
- `solve` on every plan gives the expected exit code and, by exit code, the
  error code and line:col (position skipped only where pos_certain is false),
  the makespan, or the reason.

Expectations are never edited in place: tests/heldout/round1/expected.json is
the sealed file. A changed expectation is listed in AMENDMENTS below, with the
reason and the SPEC line, and in PROVENANCE.md.

    python -m tests.test_heldout        prints the result of every plan
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

from tests.helpers import HERE, SLOW, run

ROUND1 = os.path.join(HERE, "heldout", "round1")
BIG = 1024 * 1024

# name -> (replacement expectation, reason with the SPEC line). See PROVENANCE.md.
AMENDMENTS = {
    "bad_51_after_trailing_comma.plan": (
        {"exit": 2, "code": "E114", "line": 2, "col": 19, "pos_certain": True},
        "SPEC 1.5, Positions: a missing token (E114) is reported one column after "
        "the last non-blank character before any comment; the name missing after "
        "the trailing comma of `task b 1d after a,` is at 2:19 (sealed: 2:18, "
        "pos_certain false, Q4)"),
}

# SPEC 1.5 answers questions Q1 to Q5 of round1/SPEC_QUESTIONS.md, so every
# position the author marked uncertain is now decided by the SPEC text and is
# compared exactly (SPEC 1.5, "Positions" and "Which error is first").
POSITIONS_DECIDED_BY_SPEC_1_5 = True


def sealed_hashes():
    with open(os.path.join(ROUND1, "SEALED.md"), encoding="utf-8") as f:
        text = f.read()
    return dict(re.findall(r"^\| (\S+) \| `([0-9a-f]{64})` \|", text, re.M))


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def expectations():
    with open(os.path.join(ROUND1, "expected.json"), encoding="utf-8") as f:
        exp = json.load(f)
    if POSITIONS_DECIDED_BY_SPEC_1_5:
        for e in exp.values():
            if e.get("pos_certain") is False:
                e["pos_certain"] = True
    for name, (new, _reason) in AMENDMENTS.items():
        exp[name] = new
    return exp


class GeneratedSet:
    """gen.py run in a temporary directory (it writes next to itself)."""
    _dir = None

    @classmethod
    def path(cls, name):
        if cls._dir is None:
            cls._tmp = tempfile.TemporaryDirectory()
            cls._dir = cls._tmp.name
            shutil.copy(os.path.join(ROUND1, "gen.py"), cls._dir)
            subprocess.run([sys.executable, "-I", os.path.join(cls._dir, "gen.py")],
                           cwd=cls._dir, check=True, capture_output=True, timeout=300)
        return os.path.join(cls._dir, name)

    @classmethod
    def cleanup(cls):
        if cls._dir is not None:
            cls._tmp.cleanup()
            cls._dir = None


def generated(name):
    """True for the 9 plans over 1 MB that are not committed and that gen.py
    regenerates (the limit and big-chain cases; a local copy may exist).
    Solving and reading them takes about 20 s, so the default run skips them
    in the loops below and DAGPROOF_SLOW=1 runs them; tests/test_limits.py
    covers the same limits at full size."""
    p = os.path.join(ROUND1, name)
    return not os.path.exists(p) or os.path.getsize(p) > BIG


def fast_subset(names):
    """All names with DAGPROOF_SLOW=1, otherwise the committed ones."""
    return [n for n in names if SLOW or not generated(n)]


def plan_path(name):
    """The committed file, or the regenerated one for files over 1 MB."""
    p = os.path.join(ROUND1, name)
    if os.path.exists(p):
        return p
    return GeneratedSet.path(name)


_SOLVED = {}


def solved(name):
    """`solve` on one held-out plan, run once per test process (the large
    plans take seconds; tests/test_roundtrip.py checks the same answers)."""
    if name not in _SOLVED:
        _SOLVED[name] = run(["solve", plan_path(name)])
    return _SOLVED[name]


def clear_cache():
    _SOLVED.clear()
    GeneratedSet.cleanup()


def compare(name, exp):
    """List of differences between `solve` on one plan and its expectation."""
    r = solved(name)
    diffs = []
    if r.code != exp["exit"]:
        got = ""
        if r.code == 2:
            got = " (%s %d:%d)" % r.error
        elif r.code in (0, 1):
            a = r.answer
            got = " (%s)" % (a.get("makespan") if r.code == 0 else a.get("reason"))
        return ["exit %d%s, expected %d" % (r.code, got, exp["exit"])]
    if exp["exit"] == 2:
        code, line, col = r.error
        if code != exp["code"]:
            diffs.append("code %s %d:%d, expected %s %d:%d"
                         % (code, line, col, exp["code"], exp["line"], exp["col"]))
        elif exp.get("pos_certain", True) and (line, col) != (exp["line"], exp["col"]):
            diffs.append("%s at %d:%d, expected %d:%d" % (code, line, col, exp["line"], exp["col"]))
    elif exp["exit"] == 0:
        if r.answer["makespan"] != exp["makespan"]:
            diffs.append("makespan %d, expected %d" % (r.answer["makespan"], exp["makespan"]))
    else:
        if r.answer["reason"] != exp["reason"]:
            diffs.append("reason %s, expected %s" % (r.answer["reason"], exp["reason"]))
    return diffs


# The generated set and the solve results are kept for the whole test run
# (tests/test_roundtrip.py reuses them and clears them in tearDownModule);
# TemporaryDirectory removes the directory at exit in any case.


class Sealed(unittest.TestCase):
    def test_committed_files_match_sealed(self):
        hashes = sealed_hashes()
        self.assertEqual(len([n for n in hashes if n.endswith(".plan")]), 118)
        for name, digest in hashes.items():
            p = os.path.join(ROUND1, name)
            if not os.path.exists(p):
                continue              # over 1 MB, checked by the regeneration test
            with self.subTest(name=name):
                self.assertEqual(sha256(p), digest)

    def test_regenerated_set_matches_sealed(self):
        hashes = sealed_hashes()
        for name, digest in hashes.items():
            if not name.endswith(".plan"):
                continue
            with self.subTest(name=name):
                self.assertEqual(sha256(GeneratedSet.path(name)), digest)

    def test_files_over_1_mb_are_not_committed(self):
        # every file still in the repository is under 1 MB or regenerated
        listed = subprocess.run(["git", "ls-files", ROUND1], cwd=ROUND1,
                                capture_output=True, text=True)
        if listed.returncode != 0:
            self.skipTest("not a git checkout")
        for rel in listed.stdout.split():
            p = os.path.join(ROUND1, os.path.basename(rel))
            self.assertLessEqual(os.path.getsize(p), BIG, rel)

    def test_amendments_have_a_reason(self):
        exp = expectations()
        for name, (new, reason) in AMENDMENTS.items():
            self.assertIn(name, exp)
            self.assertIn("SPEC", reason)


class Solve(unittest.TestCase):
    def test_every_plan(self):
        exp = expectations()
        names = fast_subset(sorted(exp))
        self.assertEqual(len(names), 118 if SLOW else 109)
        for name in names:
            with self.subTest(name=name):
                self.assertEqual(compare(name, exp[name]), [])

    def test_no_good_plan_rejected(self):
        exp = expectations()
        good = [n for n in exp if n.startswith("good_")]
        self.assertEqual(len(good), 10)
        for name in good:
            with self.subTest(name=name):
                self.assertNotEqual(solved(name).code, 2)


def report():
    exp = expectations()
    failed = 0
    for name in sorted(exp):
        diffs = compare(name, exp[name])
        if diffs:
            failed += 1
            print("FAIL", name, "; ".join(diffs))
    print("%d/%d passed" % (len(exp) - failed, len(exp)))
    clear_cache()


if __name__ == "__main__":
    report()
