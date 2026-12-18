"""Held-out round 2: a sealed adversarial set written from SPEC.md (with
section 1.5) by an author who saw neither the code nor round 1
(tests/heldout/round2/SEALED.md; provenance and the first run in
tests/heldout/PROVENANCE.md).

- every committed file of the set matches its SHA-256 in SEALED.md;
- files over 1 MB are not committed: the sealed gen.py regenerates the whole
  set into a temporary directory (about 95 s) and every generated file must
  match SEALED.md byte for byte. That, and the cases that need those files,
  run only with DAGPROOF_SLOW=1;
- solve cases (47): `solve` gives the expected exit code and, by exit code,
  the error code and line:col, the makespan, or the reason (a cycle compared
  as a set, a deadline proof naming any of the listed violators). Every
  answer printed must pass our checker (dagproof/check.py) and the author's
  reference checker (round2/ref.py), and a feasible schedule must be the
  earliest-start one (SPEC 4.1; `check` alone does not test that);
- check cases (82): `check <plan> <answer>` gives the expected exit code or
  one listed in `also_ok` (ambiguities in round2/SPEC_QUESTIONS.md).

Expectations are never edited in place: round2/expected.json is the sealed
file. A changed expectation is listed in AMENDMENTS below, with the reason
and the SPEC line, and in PROVENANCE.md.

    python -m tests.test_heldout_round2     prints the result of every case
                                            (regenerates the big files)
"""

import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

from dagproof import check as C
from dagproof import check_reader as CR
from tests.helpers import HERE, run

ROUND2 = os.path.join(HERE, "heldout", "round2")
BIG = 1024 * 1024
SLOW = os.environ.get("DAGPROOF_SLOW") == "1"

# ("solve" | "check", name) -> (fields that replace the sealed ones, reason
# with the SPEC line). See PROVENANCE.md, "Decisions after the first run".
# SPEC 5.1 decides every ambiguity the author marked with `also_ok`, so those
# eight cases are compared against the one decided exit code.
_S51 = "SPEC 5.1 (added after held-out round 2), "
AMENDMENTS = {
    ("check", "c21_duplicate_schedule_key"): (
        {"exit": 1, "also_ok": []}, _S51 + '"Duplicate keys": invalid answer, exit 1 (Q3)'),
    ("check", "c22_duplicate_top_key"): (
        {"exit": 1, "also_ok": []}, _S51 + '"Duplicate keys": invalid answer, exit 1 (Q3)'),
    ("check", "c32_int_5000_digits"): (
        {"exit": 1, "also_ok": []}, _S51 + '"Long integers": valid JSON, exit 1 with C105 (Q4)'),
    ("check", "c34_nan"): (
        {"exit": 3, "also_ok": []}, _S51 + '"The answer file": NaN is not JSON, exit 3 (Q5)'),
    ("check", "c66_deadline_proof_on_cyclic_plan"): (
        {"exit": 0, "also_ok": []}, _S51 + '"What is checked is the proof": a true deadline '
        'proof on a cyclic plan is accepted (Q1)'),
    ("check", "c67_deadline_chain_loops_cycle"): (
        {"exit": 1, "also_ok": []}, "SPEC 4.2 and 5 (distinct, added after held-out round 2): "
        "a deadline chain lists distinct tasks, C151 (Q2; sealed exit 0, also_ok 1)"),
    ("check", "c75_broken_plan_and_bad_json"): (
        {"exit": 2, "also_ok": []}, _S51 + '"Order": the plan is read first, exit 2 (Q7)'),
    ("check", "c76_answer_bom"): (
        {"exit": 0, "also_ok": []}, _S51 + '"The answer file": a single leading BOM is '
        "accepted and ignored, as for plans (Q6; sealed exit 3, also_ok 0)"),
}


def sealed_hashes():
    """relative path (solve/x.plan, check/y.answer.json, expected.json...) -> sha256"""
    with open(os.path.join(ROUND2, "SEALED.md"), encoding="utf-8") as f:
        text = f.read()
    return {p: h for h, p in re.findall(r"^([0-9a-f]{64}) \*\./(\S+)$", text, re.M)}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def expectations():
    with open(os.path.join(ROUND2, "expected.json"), encoding="utf-8") as f:
        exp = json.load(f)
    for (kind, name), (new, _reason) in AMENDMENTS.items():
        exp[kind][name] = dict(exp[kind][name], **new)
    return exp["solve"], exp["check"]


def committed(rel):
    return os.path.exists(os.path.join(ROUND2, rel))


def needs_regeneration(rel):
    return rel in sealed_hashes() and not committed(rel)


class GeneratedSet:
    """gen.py (with its ref.py) run in a temporary directory; it writes next to itself."""
    _dir = None

    @classmethod
    def path(cls, rel):
        if cls._dir is None:
            cls._tmp = tempfile.TemporaryDirectory()
            cls._dir = cls._tmp.name
            for f in ("gen.py", "ref.py"):
                shutil.copy(os.path.join(ROUND2, f), cls._dir)
            subprocess.run([sys.executable, "-I", os.path.join(cls._dir, "gen.py")],
                           cwd=cls._dir, check=True, capture_output=True, timeout=600)
        return os.path.join(cls._dir, rel)

    @classmethod
    def cleanup(cls):
        if cls._dir is not None:
            cls._tmp.cleanup()
            cls._dir = None


def file_path(rel):
    """The committed file, the regenerated one (over 1 MB), or the committed
    path of a file that does not exist on purpose (c73: missing answer)."""
    if needs_regeneration(rel):
        return GeneratedSet.path(rel)
    return os.path.join(ROUND2, rel)


def is_big(exp):
    return any(needs_regeneration(exp[k]) for k in ("plan", "answer") if k in exp)


_REF = None


def ref():
    """The author's reference (round2/ref.py). It lifts Python's limit on long
    integer strings at import; the limit is restored so that it cannot hide a
    bug in our own JSON reading (SPEC_QUESTIONS.md Q4)."""
    global _REF
    if _REF is None:
        old = sys.get_int_max_str_digits() if hasattr(sys, "get_int_max_str_digits") else None
        spec = importlib.util.spec_from_file_location("heldout2_ref", os.path.join(ROUND2, "ref.py"))
        _REF = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_REF)
        if old is not None:
            sys.set_int_max_str_digits(old)
    return _REF


def read(path):
    with open(path, "rb") as f:
        return f.read()


def earliest_start_diffs(plan, answer):
    tasks, _deadline = plan
    sched = answer["schedule"]
    for name, (dur, after, _by) in tasks.items():
        want = max((sched[d][1] for d in after), default=0)
        if sched[name][0] != want:
            return ["%s starts on day %d, earliest start is %d (SPEC 4.1)"
                    % (name, sched[name][0], want)]
    return []


def compare_solve(name, exp):
    """List of differences between `solve` on one plan and its expectation."""
    path = file_path(exp["plan"])
    r = run(["solve", path])
    if r.code != exp["exit"]:
        got = ""
        if r.code == 2:
            got = " (%s %d:%d)" % r.error
        elif r.code in (0, 1):
            a = r.answer
            got = " (%s)" % (a.get("makespan") if r.code == 0 else a.get("reason"))
        return ["exit %d%s, expected %d" % (r.code, got, exp["exit"])]
    diffs = []
    if r.code == 2:
        e = exp["error"]
        if r.error != (e["code"], e["line"], e["col"]):
            diffs.append("%s %d:%d, expected %s %d:%d" % (r.error + (e["code"], e["line"], e["col"])))
        return diffs
    answer = r.answer
    if r.code == 0:
        if answer.get("makespan") != exp["makespan"]:
            diffs.append("makespan %s, expected %d" % (answer.get("makespan"), exp["makespan"]))
    else:
        if answer.get("reason") != exp["reason"]:
            diffs.append("reason %s, expected %s" % (answer.get("reason"), exp["reason"]))
        elif "cycle_set" in exp and set(answer["cycle"]) != set(exp["cycle_set"]):
            diffs.append("cycle %s, expected the set %s" % (answer["cycle"], exp["cycle_set"]))
        elif "violators" in exp and answer["task"] not in exp["violators"]:
            diffs.append("deadline task %s, expected one of %s" % (answer["task"], exp["violators"]))
    data = read(path)
    plan = CR.parse_bytes(data)
    try:
        C.check(plan, answer)
    except C.CheckFail as e:
        diffs.append("our checker rejects the answer: %s" % (e,))
    rc, msg = ref().check_files(data, r.out)
    if rc != 0:
        diffs.append("ref.py rejects the answer: %s" % msg)
    if r.code == 0 and not diffs:
        diffs.extend(earliest_start_diffs(plan, answer))
    return diffs


def compare_check(name, exp):
    r = run(["check", file_path(exp["plan"]), file_path(exp["answer"])])
    ok = [exp["exit"]] + list(exp.get("also_ok", ()))
    if r.code not in ok:
        first = r.err.splitlines()[0] if r.err else ""
        return ["exit %d (%s), expected %s" % (r.code, first[:100], " or ".join(map(str, ok)))]
    if "Traceback" in r.err:
        return ["traceback on stderr"]
    return []


class Sealed(unittest.TestCase):
    def test_committed_files_match_sealed(self):
        hashes = sealed_hashes()
        self.assertEqual(len([n for n in hashes if n.startswith("solve/")]), 47)
        self.assertEqual(len([n for n in hashes if n.endswith(".plan") and n.startswith("check/")]), 82)
        for rel, digest in hashes.items():
            if not committed(rel):
                continue              # over 1 MB, checked by the regeneration test
            with self.subTest(file=rel):
                self.assertEqual(sha256(os.path.join(ROUND2, rel)), digest)

    def test_only_big_files_are_left_out(self):
        for rel in sealed_hashes():
            if not committed(rel):
                self.assertTrue(rel.endswith((".plan", ".answer.json")), rel)

    @unittest.skipUnless(SLOW, "regenerating the set takes about 95 s; set DAGPROOF_SLOW=1")
    def test_regenerated_set_matches_sealed(self):
        for rel, digest in sealed_hashes().items():
            if rel == "SPEC_QUESTIONS.md":
                continue              # written by hand, not by gen.py
            with self.subTest(file=rel):
                self.assertEqual(sha256(GeneratedSet.path(rel)), digest)

    def test_files_over_1_mb_are_not_committed(self):
        listed = subprocess.run(["git", "ls-files", "."], cwd=ROUND2,
                                capture_output=True, text=True)
        if listed.returncode != 0:
            self.skipTest("not a git checkout")
        for rel in listed.stdout.split():
            self.assertLessEqual(os.path.getsize(os.path.join(ROUND2, rel)), BIG, rel)

    def test_amendments_have_a_reason(self):
        solve, check = expectations()
        for (kind, name), (_new, reason) in AMENDMENTS.items():
            self.assertIn(name, solve if kind == "solve" else check)
            self.assertIn("SPEC", reason)


class Solve(unittest.TestCase):
    def test_every_plan(self):
        solve, _ = expectations()
        self.assertEqual(len(solve), 47)
        for name, exp in sorted(solve.items()):
            with self.subTest(name=name):
                if is_big(exp) and not SLOW:
                    self.skipTest("big generated plan; set DAGPROOF_SLOW=1")
                self.assertEqual(compare_solve(name, exp), [])


class Check(unittest.TestCase):
    def test_every_pair(self):
        _, check = expectations()
        self.assertEqual(len(check), 82)
        for name, exp in sorted(check.items()):
            with self.subTest(name=name):
                if is_big(exp) and not SLOW:
                    self.skipTest("big generated pair; set DAGPROOF_SLOW=1")
                self.assertEqual(compare_check(name, exp), [])


def tearDownModule():
    GeneratedSet.cleanup()


def report():
    solve, check = expectations()
    failed = 0
    for kind, exps, compare in (("solve", solve, compare_solve), ("check", check, compare_check)):
        for name in sorted(exps):
            diffs = compare(name, exps[name])
            if diffs:
                failed += 1
                print("FAIL", kind, name, "; ".join(diffs))
    total = len(solve) + len(check)
    print("%d/%d passed" % (total - failed, total))
    GeneratedSet.cleanup()


if __name__ == "__main__":
    report()
