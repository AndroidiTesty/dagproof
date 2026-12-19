"""SPEC 4.2 and 5 (v1.2): a deadline answer says how late the plan is
(`over`) and the smallest change of dates that fixes it (`fix`); `check`
recomputes both from the plan and rejects forgeries with C152-C159.

Expected values are worked out by hand in the comments. The random test
does not trust either side: it applies `fix` to the plan text and asks the
solver whether the plan is now feasible, and moves each fixed date one day
earlier to show that it would no longer be."""

import copy
import json
import random
import re
import unittest

from dagproof import check as C
from dagproof import check_reader as P
from tests.helpers import solve_bytes
from tests.test_properties import random_graph, render
from tests.verifier import parse_simple, verify

# design 0-5, build 5-15, test 15-19; deadline 18, test by 16:
# over = max(19-16, 15-18, 5-18) = 3; deadline -> 19, test's by -> 19.
BOTH = "deadline 18d\ntask design 5d\ntask build 10d after design\ntask test 4d after build by 16d\n"
BOTH_GOOD = {"dagproof": 1, "status": "infeasible", "reason": "deadline", "task": "test",
             "limit": 16, "chain": ["design", "build", "test"], "length": 19,
             "over": 3, "fix": {"deadline": 19, "by": {"test": 19}}}


def plan(text):
    return P.parse_bytes(text.encode("utf-8"))


class Solve(unittest.TestCase):
    def solve(self, text):
        r = solve_bytes(text)
        self.assertEqual(r.code, 1, r.err)
        verify(parse_simple(text), r.answer)      # tests/verifier.py checks over and fix too
        return r.answer

    def test_deadline_and_by_both_move(self):
        self.assertEqual(self.solve(BOTH), BOTH_GOOD)

    def test_only_the_deadline_moves(self):
        # a 0-5, b 5-12; deadline 10, b by 20 is met: only the deadline moves, to 12
        a = self.solve("deadline 10d\ntask a 5d\ntask b 7d after a by 20d\n")
        self.assertEqual((a["over"], a["fix"]), (2, {"deadline": 12}))

    def test_only_by_moves_and_the_deadline_is_kept(self):
        # deadline 30 is met (makespan 6); b by 5 ends 6: only b's by moves
        a = self.solve("deadline 30d\ntask a 3d\ntask b 3d after a by 5d\n")
        self.assertEqual((a["over"], a["fix"]), (1, {"by": {"b": 6}}))

    def test_no_deadline_line(self):
        a = self.solve("task a 5d by 3d\n")
        self.assertEqual((a["over"], a["fix"]), (2, {"by": {"a": 5}}))

    def test_over_is_the_largest_miss_and_fix_lists_every_miss(self):
        # a ends 3 vs by 2 (1 late), c ends 2+9 = 11 vs by 4 (7 late)
        a = self.solve("task a 3d by 2d\ntask b 2d\ntask c 9d after b by 4d\n")
        self.assertEqual((a["task"], a["over"], a["length"] - a["limit"]), ("c", 7, 7))
        self.assertEqual(a["fix"], {"by": {"a": 3, "c": 11}})

    def test_fix_by_in_definition_order(self):
        r = solve_bytes("task z 2d by 1d\ntask a 2d by 1d\ntask m 2d by 1d\n")
        self.assertEqual(list(r.answer["fix"]["by"]), ["z", "a", "m"])

    def test_cycle_answer_has_no_over_or_fix(self):
        r = solve_bytes("deadline 1d\ntask a 5d after b\ntask b 5d after a\n")
        self.assertEqual(r.answer["reason"], "cycle")
        self.assertNotIn("over", r.answer)
        self.assertNotIn("fix", r.answer)

    def test_feasible_answer_unchanged(self):
        r = solve_bytes("deadline 30d\ntask a 5d\ntask b 3d after a\n")
        self.assertEqual(list(r.answer), ["dagproof", "status", "makespan", "schedule",
                                          "critical_path"])

    def test_largest_numbers(self):
        # 3 tasks of 10^9 in a chain, deadline 1: over 3*10^9 - 1, exact integers
        a = self.solve("deadline 1d\ntask a 1000000000d\ntask b 1000000000d after a\n"
                       "task c 1000000000d after b\n")
        self.assertEqual((a["over"], a["fix"]), (3 * 10 ** 9 - 1, {"deadline": 3 * 10 ** 9}))


class Check(unittest.TestCase):
    def ok(self, ans, text=BOTH):
        C.check(plan(text), ans)

    def bad(self, ans, code, text=BOTH):
        with self.assertRaises(C.CheckFail) as cm:
            C.check(plan(text), ans)
        self.assertEqual(cm.exception.code, code, cm.exception.message)

    def edit(self, **kw):
        a = copy.deepcopy(BOTH_GOOD)
        for k, v in kw.items():
            if v is None:
                a.pop(k)
            else:
                a[k] = v
        return a

    def test_good_answer_accepted(self):
        self.ok(BOTH_GOOD)

    def test_old_answer_without_over_and_fix_accepted(self):
        self.ok(self.edit(over=None, fix=None))

    def test_each_field_alone_accepted(self):
        self.ok(self.edit(fix=None))
        self.ok(self.edit(over=None))

    def test_cli_accepts_the_solver_answer(self):
        r = solve_bytes(BOTH)
        a = C.load_answer(r.out.decode("utf-8"))
        self.ok(a)

    # over
    def test_over_not_an_integer(self):
        for v in ["3", 3.0, True, [3]]:
            with self.subTest(v=v):
                self.bad(self.edit(over=v), "C152")

    def test_over_wrong(self):
        for v in [2, 4, 0, -3, 1]:
            with self.subTest(v=v):
                self.bad(self.edit(over=v), "C153")

    def test_over_from_a_shorter_chain_is_still_the_plan_overrun(self):
        # a true but non-longest chain proof: b alone (5) vs 4; the plan is 9 late
        text = "task a 5d\ntask b 5d after a by 4d\n"
        ans = {"dagproof": 1, "status": "infeasible", "reason": "deadline", "task": "b",
               "limit": 4, "chain": ["b"], "length": 5, "over": 1}
        self.bad(ans, "C153", text)
        ans["over"] = 6
        self.ok(ans, text)

    def test_over_huge(self):
        self.bad(self.edit(over=C.HugeInt(30)), "C105")

    # fix shape
    def test_fix_not_an_object(self):
        for v in [[19], "deadline 19", 19, None]:
            with self.subTest(v=v):
                a = copy.deepcopy(BOTH_GOOD)
                a["fix"] = v
                self.bad(a, "C154")

    def test_fix_unknown_key(self):
        self.bad(self.edit(fix={"deadline": 19, "by": {"test": 19}, "shorten": 1}), "C154")

    def test_fix_values_not_integers(self):
        self.bad(self.edit(fix={"deadline": "19", "by": {"test": 19}}), "C154")
        self.bad(self.edit(fix={"deadline": 19, "by": {"test": 19.0}}), "C154")
        self.bad(self.edit(fix={"deadline": 19, "by": [["test", 19]]}), "C154")

    def test_fix_duplicate_keys(self):
        text = ('{"dagproof": 1, "status": "infeasible", "reason": "deadline", "task": "test",'
                ' "limit": 16, "chain": ["design", "build", "test"], "length": 19,'
                ' "fix": {"deadline": 19, "by": {"test": 19, "test": 19}}}')
        self.bad(C.load_answer(text), "C104")
        text = text.replace('"deadline": 19, "by"', '"deadline": 19, "deadline": 19, "by"')
        self.bad(C.load_answer(text), "C104")

    # fix names dates the plan does not have
    def test_fix_deadline_without_a_deadline_line(self):
        text = "task a 5d by 3d\n"
        ans = {"dagproof": 1, "status": "infeasible", "reason": "deadline", "task": "a",
               "limit": 3, "chain": ["a"], "length": 5, "fix": {"deadline": 5, "by": {"a": 5}}}
        self.bad(ans, "C155", text)

    def test_fix_by_of_unknown_task_or_task_without_by(self):
        self.bad(self.edit(fix={"deadline": 19, "by": {"test": 19, "ghost": 3}}), "C155")
        self.bad(self.edit(fix={"deadline": 19, "by": {"test": 19, "build": 15}}), "C155")

    # fix does not fix the plan
    def test_fix_that_leaves_the_plan_infeasible(self):
        cases = [
            {},                                         # nothing moves
            {"deadline": 19},                           # test's by 16 still missed
            {"by": {"test": 19}},                       # deadline 18 still missed
            {"deadline": 18 + 0, "by": {"test": 19}},   # "moves" the deadline to itself
            {"deadline": 19, "by": {"test": 18}},       # by one day short
            {"deadline": 10, "by": {"test": 19}},       # deadline moved the wrong way
        ]
        for fix in cases:
            with self.subTest(fix=fix):
                self.bad(self.edit(fix=fix), "C156")

    # fix is not the smallest
    def test_fix_moves_further_than_needed(self):
        self.bad(self.edit(fix={"deadline": 20, "by": {"test": 19}}), "C157")
        self.bad(self.edit(fix={"deadline": 19, "by": {"test": 25}}), "C157")

    def test_fix_lists_a_date_that_need_not_move(self):
        # b's by 20 is met; listing it (same value, later, or earlier but still met) is not smallest
        text = "deadline 10d\ntask a 5d\ntask b 7d after a by 20d\n"
        base = {"dagproof": 1, "status": "infeasible", "reason": "deadline", "task": "b",
                "limit": 10, "chain": ["a", "b"], "length": 12, "over": 2,
                "fix": {"deadline": 12}}
        self.ok(base, text)
        for by in [20, 21, 12, 15]:
            with self.subTest(by=by):
                a = copy.deepcopy(base)
                a["fix"]["by"] = {"b": by}
                self.bad(a, "C157", text)

    def test_fix_deadline_that_need_not_move(self):
        text = "deadline 30d\ntask a 3d\ntask b 3d after a by 5d\n"
        base = {"dagproof": 1, "status": "infeasible", "reason": "deadline", "task": "b",
                "limit": 5, "chain": ["a", "b"], "length": 6, "fix": {"by": {"b": 6}}}
        self.ok(base, text)
        for d in [30, 31, 6]:
            with self.subTest(d=d):
                a = copy.deepcopy(base)
                a["fix"]["deadline"] = d
                self.bad(a, "C157", text)

    # cycle
    def test_over_or_fix_on_a_plan_with_a_cycle(self):
        # a deadline proof for x is true (SPEC 5.1) but no date fixes the cycle a <-> b
        text = "task x 5d by 3d\ntask a 1d after b\ntask b 1d after a\n"
        base = {"dagproof": 1, "status": "infeasible", "reason": "deadline", "task": "x",
                "limit": 3, "chain": ["x"], "length": 5}
        self.ok(base, text)
        for extra in [{"over": 2}, {"fix": {"by": {"x": 5}}}]:
            with self.subTest(extra=extra):
                self.bad(dict(base, **extra), "C158", text)

    # v1.3 (first floor k2, finding 2): over and fix are known keys, so they are
    # not ignored outside a deadline answer; forgeries a judge would try
    def test_over_or_fix_in_a_cycle_answer(self):
        text = "task code 1d after review\ntask review 1d after code\n"
        base = {"dagproof": 1, "status": "infeasible", "reason": "cycle", "cycle": ["code", "review"]}
        self.ok(base, text)
        for extra in [{"over": 3, "fix": {"deadline": 99}}, {"over": 3}, {"fix": {}},
                      {"fix": {"deadline": 99}}, {"over": "x"}]:
            with self.subTest(extra=extra):
                self.bad(dict(base, **extra), "C158", text)

    def test_over_or_fix_in_a_feasible_answer(self):
        text = "deadline 30d\ntask a 5d\ntask b 7d after a\n"
        base = {"dagproof": 1, "status": "feasible", "makespan": 12,
                "schedule": {"a": [0, 5], "b": [5, 12]}, "critical_path": ["a", "b"]}
        self.ok(base, text)
        for extra in [{"over": 5, "fix": {"deadline": 1}}, {"over": 0}, {"fix": {}},
                      {"fix": {"by": {"b": 12}}}, {"over": None}]:
            with self.subTest(extra=extra):
                self.bad(dict(base, **extra), "C159", text)

    def test_forged_fix_on_the_examples_via_cli(self):
        # the two forgeries from the first-floor review, on the shipped examples
        import io
        import os
        import tempfile
        from dagproof.__main__ import main
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "examples", "release.ok.json"), encoding="utf-8") as f:
            feasible = json.load(f)
        cases = [("loop.plan", {"dagproof": 1, "status": "infeasible", "reason": "cycle",
                                "cycle": ["code", "fix", "review"], "over": 3,
                                "fix": {"deadline": 99}}, b"C158 "),
                 ("release.plan", dict(feasible, over=5, fix={"deadline": 1}), b"C159 ")]
        for name, answer, code in cases:
            with self.subTest(plan=name), tempfile.TemporaryDirectory() as d:
                a = os.path.join(d, "a.json")
                with open(a, "w", encoding="utf-8") as f:
                    json.dump(answer, f)
                err = io.BytesIO()
                rc = main(["check", os.path.join(root, "examples", name), a],
                          io.BytesIO(), io.BytesIO(), err)
                self.assertEqual(rc, 1, err.getvalue())
                self.assertTrue(err.getvalue().startswith(code), err.getvalue())

    def test_cli_prints_the_code(self):
        import io
        import os
        import tempfile
        from dagproof.__main__ import main
        with tempfile.TemporaryDirectory() as d:
            p, a = os.path.join(d, "p.plan"), os.path.join(d, "a.json")
            with open(p, "w", encoding="utf-8", newline="\n") as f:
                f.write(BOTH)
            with open(a, "w", encoding="utf-8") as f:
                json.dump(self.edit(over=1), f)
            err = io.BytesIO()
            code = main(["check", p, a], io.BytesIO(), io.BytesIO(), err)
        self.assertEqual(code, 1)
        self.assertTrue(err.getvalue().startswith(b"C153 "), err.getvalue())


def apply_fix(text, fix):
    """The plan text with the dates of `fix` written in (well-formed test plans only)."""
    out = []
    for line in text.splitlines():
        toks = line.split()
        if toks and toks[0] == "deadline" and "deadline" in fix:
            line = "deadline %dd" % fix["deadline"]
        elif toks and toks[0] == "task" and toks[1] in fix.get("by", {}):
            line = re.sub(r" by \d+d$", " by %dd" % fix["by"][toks[1]], line)
        out.append(line)
    return "\n".join(out) + "\n"


class FixReallyFixes(unittest.TestCase):
    """End to end, trusting neither side: the fixed plan solves feasibly,
    each fixed date one day earlier does not, and `check` accepts the answer."""

    def test_random_plans(self):
        seen = 0
        for seed in range(300):
            rng = random.Random(4213_000 + seed)
            graph = random_graph(rng, rng.randint(1, 7), acyclic=True)
            text = render(graph)
            r = solve_bytes(text)
            if r.code != 1 or r.answer.get("reason") != "deadline":
                continue
            seen += 1
            a = r.answer
            with self.subTest(seed=seed):
                verify(parse_simple(text), a)
                C.check(plan(text), a)
                self.assertEqual(a["over"], a["length"] - a["limit"])
                self.assertEqual(solve_bytes(apply_fix(text, a["fix"])).code, 0)
                for key in a["fix"]:
                    items = [(None, a["fix"]["deadline"])] if key == "deadline" else \
                        list(a["fix"]["by"].items())
                    for name, value in items:
                        tight = copy.deepcopy(a["fix"])
                        if name is None:
                            tight["deadline"] = value - 1
                        else:
                            tight["by"][name] = value - 1
                        self.assertEqual(solve_bytes(apply_fix(text, tight)).code, 1,
                                         (key, name, value))
                        bad = dict(a, fix=tight)
                        with self.assertRaises(C.CheckFail) as cm:
                            C.check(plan(text), bad)
                        self.assertEqual(cm.exception.code, "C156")
        self.assertGreater(seen, 30)


if __name__ == "__main__":
    unittest.main()
