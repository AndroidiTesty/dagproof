"""The solver and the independent checker against each other.

1. Round trip: every answer `solve` gives (examples, hostile fixtures,
   held-out plans, seeded random plans) is accepted by `check`, and a
   corrupted answer is rejected.
2. Two readers: the solver's reader (dagproof/reader.py + model.py) and the
   checker's own reader (dagproof/check_reader.py), written apart, must give
   the same error (code, line, column) or the same parsed plan on every
   hostile fixture, every held-out plan and random byte and token mutations.
   Every disagreement is a bug in one of them, decided by the SPEC text and
   recorded in tests/heldout/PROVENANCE.md ("Reader disagreements").
"""

import glob
import json
import os
import random
import unittest

from dagproof import check as C
from dagproof import check_reader as CR
from dagproof import model
from dagproof.errors import PlanError
from tests.helpers import EXAMPLES, HOSTILE, run, solve_bytes
from tests.test_heldout import clear_cache, expectations, fast_subset, plan_path, solved
from tests.test_properties import HostileMutations, random_graph, render


def read(path):
    with open(path, "rb") as f:
        return f.read()


# ------------------------------------------------------------- two readers

def solver_view(data):
    try:
        p = model.load(data)
    except PlanError as e:
        return ("error", e.code, e.line, e.col)
    tasks = tuple((name, p.durations[i], tuple(p.names[d] for d in p.deps[i]), p.by[i])
                  for i, name in enumerate(p.names))
    return ("plan", tasks, p.deadline)


def checker_parse(data):
    try:
        return CR.parse_bytes(data)
    except CR.PlanError as e:
        return e


_HELDOUT_PARSED = {}


def heldout_checker_parse(name):
    """The checker's reading of one held-out plan, once per test process."""
    if name not in _HELDOUT_PARSED:
        _HELDOUT_PARSED[name] = checker_parse(read(plan_path(name)))
    return _HELDOUT_PARSED[name]


def tearDownModule():
    _HELDOUT_PARSED.clear()
    clear_cache()


def checker_view(data, parsed=None):
    parsed = checker_parse(data) if parsed is None else parsed
    if isinstance(parsed, CR.PlanError):
        e = parsed
        return ("error", e.code, e.line, e.col)
    tasks, deadline = parsed
    return ("plan", tuple((name, d, tuple(deps), by) for name, (d, deps, by) in tasks.items()),
            deadline)


def short(view):
    return view if view[0] == "error" else ("plan", len(view[1]), view[2])


NASTY = HostileMutations.NASTY + [
    b", ", b" ,", b"after,", b"by ", b" by", b"deadline ", b"\r\n", b"0d", b"01d",
    b"1000000001d", b"\xe2\x80\xa8", b"\xc2\xa0", b"\xef\xbb\xbf"]

TOKENS = ["task", "deadline", "after", "by", "a", "b", "A", "c", "1d", "0d", "05d",
          "1000000000d", "1000000001d", ",", "#x", "x,y", "a,", ",a", "after,a", "by,",
          "\t", " ", "  ", "9", "d", "-", "_", "Task", "\xa0", " ", "﻿", "\xe9"]


def byte_mutation(seed):
    rng = random.Random(70_000 + seed)
    graph = random_graph(rng, rng.randint(1, 6), acyclic=rng.random() < 0.6)
    data = bytearray(render(graph, rng).encode("utf-8"))
    for _ in range(rng.randint(1, 4)):
        at = rng.randint(0, len(data))
        op = rng.random()
        if op < 0.5:
            data[at:at] = rng.choice(NASTY)
        elif op < 0.75:
            del data[at:at + rng.randint(1, 3)]
        else:
            data[at:at + 1] = bytes([rng.randrange(256)])
    return bytes(data)


def token_line_plan(seed):
    """Short plans glued from keywords, names, durations, commas and odd spaces."""
    rng = random.Random(80_000 + seed)
    lines = []
    for _ in range(rng.randint(1, 5)):
        parts = [rng.choice(TOKENS) for _ in range(rng.randint(0, 9))]
        if rng.random() < 0.6:
            parts = ["task", rng.choice("abcA"), rng.choice(["1d", "0d", "2d"])] + parts
        lines.append("".join(p + rng.choice(["", " ", " ", "\t", ""]) for p in parts))
    return ("\n".join(lines) + rng.choice(["", "\n", "\r\n"])).encode("utf-8")


class ReadersAgree(unittest.TestCase):
    def agree(self, data, label, parsed=None):
        a, b = solver_view(data), checker_view(data, parsed)
        if a != b:
            self.fail("%s: solver reader %r, checker reader %r, data %r"
                      % (label, short(a), short(b), data[:200]))

    def test_hostile_fixtures(self):
        names = sorted(glob.glob(os.path.join(HOSTILE, "*.plan")))
        self.assertGreater(len(names), 30)
        for p in names:
            with self.subTest(fixture=os.path.basename(p)):
                self.agree(read(p), p)

    def test_heldout_round1(self):
        # the 9 generated plans over 1 MB only with DAGPROOF_SLOW=1 (fast_subset)
        for name in fast_subset(sorted(expectations())):
            with self.subTest(plan=name):
                self.agree(read(plan_path(name)), name, heldout_checker_parse(name))

    def test_random_byte_mutations(self):
        for seed in range(4000):
            with self.subTest(seed=seed):
                self.agree(byte_mutation(seed), "byte mutation %d" % seed)

    def test_random_token_plans(self):
        for seed in range(4000):
            with self.subTest(seed=seed):
                self.agree(token_line_plan(seed), "token plan %d" % seed)

    def test_found_disagreements_stay_fixed(self):
        """One case for each disagreement recorded in PROVENANCE.md."""
        cases = [
            b"task\tIw,Cq7\t2d\n",                          # D1 comma in a task name
            b"task, a 1d\n",                                # D1 comma glued to the keyword
            b"deadline, 38d\ntask a 1d\n",                  # D1
            b"task a 4d,\n",                                # D1 comma after a duration
            b"task a 1d after a by, 2d\n",                  # D1 `by,` is not `by`
            b"task a 1d by 171000000001d,d\n",              # D1 E112, not E113
            b"task a 1d\ntask a 1d\ntak b 1d\n",            # D2 line error before E201
            b"task A 1d\ntask a 1d\ntask b 1d -\n",         # D2 line error before E204
            b"task a 1d\ntask a 1d\n\xef\xbb\xbftask c 1d\n",  # D2 E107 before E201
            b"task a 1d after b\ntask a 1d\n",              # D3 E203 before a later E201
            b"task a 0d after a ,a_,a\n",                   # D3 E203 before E202 on one line
        ]
        for data in cases:
            with self.subTest(data=data):
                self.agree(data, "recorded case")

    def test_bulk_skip_of_blank_lines(self):
        # both readers skip blank and comment-only lines in bulk (outside test run 1,
        # 16 MiB of empty lines); every line that can hold an error is still read
        cases = [
            b"\xef\xbb\xbf\n\n# c\ntask a 1d\n",
            b"\xef\xbb\xbf  task a 1d\n\n",
            b"\n\n" + b" " * 4097 + b"\ntask a 1d\n",
            b"task a 1d\n" + b" " * 4097,
            b"task a 1d\n#" + b"x" * 4096 + b"\n",
            b"task a 1d\n#" + b"x" * 4095 + b"\r\n",
            b"\n# caf\xc3\xa9\n\n\t# \xff\ntask a 1d\n",
            b"\n# \xef\xbb\xbf\ntask a 1d\n",
            b"\n# a\x00\ntask a 1d\n",
            b"\n \r\ntask a 1d\n\n\r\n# x\r",
            b"\n\n\x0c\ntask a 1d\n",
            b"\n\n\xe2\x80\xa8\ntask a 1d\n",                  # U+2028 is not a line end
            b"task a 1d\n   \n\t\n  # x\ntask b 1d after a\n   task c 1d after b # z\n",
            b"\n\n\n",
        ]
        for data in cases:
            with self.subTest(data=data[:40]):
                self.agree(data, "bulk skip")

    def test_limits_are_whole_file_errors_in_both(self):
        # D4: E105/E106 at 0:0 (held-out bad_73 and bad_74 cover the real limits)
        old = CR.MAX_TASKS, CR.MAX_DEPS, model.MAX_TASKS, model.MAX_DEPS
        try:
            CR.MAX_TASKS = model.MAX_TASKS = 2
            CR.MAX_DEPS = model.MAX_DEPS = 3
            for data in (b"task a 0d\ntask b 0d\ntask c 0d\n",
                         b"task a 0d\ntask b 0d after a, a, a, a\n",
                         b"task a 0d\ntask b 0d\ntask c 0d\ntask 9 0d\n"):
                with self.subTest(data=data):
                    self.agree(data, "lowered limits")
        finally:
            CR.MAX_TASKS, CR.MAX_DEPS, model.MAX_TASKS, model.MAX_DEPS = old


# --------------------------------------------------------------- round trip

class RoundTrip(unittest.TestCase):
    """solve, then check the answer with the independent checker."""

    def solve_then_check(self, data, label, r=None, plan=None):
        r = solve_bytes(data) if r is None else r
        if r.code not in (0, 1):
            return None
        answer = json.loads(r.out.decode("utf-8"))
        plan = CR.parse_bytes(data) if plan is None else plan
        try:
            C.check(plan, answer)
        except C.CheckFail as e:
            self.fail("%s: checker rejects the solver's answer: %s" % (label, e))
        return plan, answer

    def test_examples(self):
        for name in ("release.plan", "late.plan", "loop.plan"):
            with self.subTest(example=name):
                self.assertIsNotNone(self.solve_then_check(read(os.path.join(EXAMPLES, name)), name))

    def test_examples_through_the_command_line(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            for name, exit_code in (("release.plan", 0), ("late.plan", 1), ("loop.plan", 1)):
                plan = os.path.join(EXAMPLES, name)
                ans = os.path.join(d, name + ".json")
                with open(ans, "wb") as f:
                    f.write(run(["solve", plan]).out)
                with self.subTest(example=name):
                    self.assertEqual(run(["solve", plan]).code, exit_code)
                    r = run(["check", plan, ans])
                    self.assertEqual((r.code, r.err), (0, ""))

    def test_hostile_fixtures(self):
        for p in sorted(glob.glob(os.path.join(HOSTILE, "*.plan"))):
            with self.subTest(fixture=os.path.basename(p)):
                self.solve_then_check(read(p), p)

    def test_heldout_round1(self):
        exp_all = expectations()
        for name in fast_subset(sorted(exp_all)):
            exp = exp_all[name]
            if exp["exit"] == 2:
                continue
            with self.subTest(plan=name):
                plan = heldout_checker_parse(name)
                self.assertNotIsInstance(plan, CR.PlanError)
                self.assertIsNotNone(self.solve_then_check(None, name, solved(name), plan))

    def test_random_property_plans(self):
        checked = 0
        for seed in range(600):
            rng = random.Random(90_000 + seed)
            n = rng.choice([1, 2, 3, 5, 8, 20, 60])
            graph = random_graph(rng, n, acyclic=rng.random() < 0.7)
            data = render(graph, rng if rng.random() < 0.5 else None).encode("utf-8")
            with self.subTest(seed=seed):
                if self.solve_then_check(data, "seed %d" % seed) is not None:
                    checked += 1
        self.assertEqual(checked, 600)

    def test_corrupted_answers_are_rejected(self):
        """The round trip is not vacuous: small edits of a valid answer fail."""
        data = read(os.path.join(EXAMPLES, "release.plan"))
        plan, answer = self.solve_then_check(data, "release")
        edits = [
            lambda a: a.update(makespan=a["makespan"] + 1),
            lambda a: a["critical_path"].pop(0),
            lambda a: a["schedule"].popitem(),
            lambda a: a["schedule"].__setitem__(next(iter(a["schedule"])), [1, 1]),
            lambda a: a.update(dagproof=2),
        ]
        for i, edit in enumerate(edits):
            bad = json.loads(json.dumps(answer))
            edit(bad)
            with self.subTest(edit=i):
                with self.assertRaises(C.CheckFail):
                    C.check(plan, bad)


if __name__ == "__main__":
    unittest.main()
