"""Hand-computed plans (SPEC sections 1.2 and 4). Each expected value below
was worked out by hand in the comment next to it; every answer is also run
through the independent verifier in tests/verifier.py."""

import json
import os
import unittest

import tempfile

from tests.helpers import EXAMPLES, SLOW, run, solve_bytes
from tests.verifier import parse_simple, verify


def solve_then_check(text):
    """(solve exit, check exit, makespan) through real files, as a user runs it."""
    with tempfile.TemporaryDirectory() as d:
        plan, ans = os.path.join(d, "p.plan"), os.path.join(d, "a.json")
        with open(plan, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        r = run(["solve", plan])
        with open(ans, "wb") as f:
            f.write(r.out)
        c = run(["check", plan, ans])
        return r.code, c.code, json.loads(r.out)["makespan"]


class SolveCase(unittest.TestCase):
    def solve(self, text, exit_code):
        r = solve_bytes(text)
        self.assertEqual(r.code, exit_code, r.err)
        verify(parse_simple(text), r.answer)
        return r.answer


class Feasible(SolveCase):
    def test_spec_example(self):
        a = self.solve(
            "deadline 30d\ntask design 5d\ntask build 10d after design\n"
            "task docs 3d after design\ntask test 4d after build, docs by 25d\n"
            "task release 0d after test\n", 0)
        # design 0-5; build 5-15; docs 5-8; test max(15, 8)=15 -> 19; release 19-19
        self.assertEqual(a["schedule"], {"design": [0, 5], "build": [5, 15], "docs": [5, 8],
                                         "test": [15, 19], "release": [19, 19]})
        self.assertEqual(a["makespan"], 19)
        self.assertEqual(a["critical_path"], ["design", "build", "test", "release"])

    def test_single_task(self):
        a = self.solve("task a 7d\n", 0)
        self.assertEqual((a["makespan"], a["schedule"], a["critical_path"]),
                         (7, {"a": [0, 7]}, ["a"]))

    def test_all_zero_durations(self):
        a = self.solve("task m1 0d\ntask m2 0d after m1\ntask m3 0d\n", 0)
        self.assertEqual(a["makespan"], 0)
        self.assertEqual(a["schedule"], {"m1": [0, 0], "m2": [0, 0], "m3": [0, 0]})

    def test_diamond(self):
        # a 0-2; b 2-5; c 2-9; d starts at max(5, 9) = 9 -> 10
        a = self.solve("task a 2d\ntask b 3d after a\ntask c 7d after a\n"
                       "task d 1d after b, c\n", 0)
        self.assertEqual(a["schedule"]["d"], [9, 10])
        self.assertEqual(a["critical_path"], ["a", "c", "d"])

    def test_reference_before_definition(self):
        a = self.solve("task z 1d after y\ntask y 2d after x\ntask x 3d\n", 0)
        self.assertEqual(a["schedule"], {"z": [5, 6], "y": [3, 5], "x": [0, 3]})
        self.assertEqual(a["critical_path"], ["x", "y", "z"])

    def test_ties_broken_by_name_not_line_order(self):
        # two equally long chains; the critical path takes the smaller names
        for text in ("task q 3d\ntask p 3d\ntask r 1d after q, p\n",
                     "task p 3d\ntask q 3d\ntask r 1d after p, q\n"):
            self.assertEqual(self.solve(text, 0)["critical_path"], ["p", "r"])
        # two tasks end last at the same time: the smaller name ends the path
        a = self.solve("task zz 4d\ntask aa 4d\n", 0)
        self.assertEqual(a["critical_path"], ["aa"])

    def test_zero_duration_task_on_the_critical_path(self):
        # gate ends at 5 (0d after a); b after gate: 5-8
        a = self.solve("task a 5d\ntask gate 0d after a\ntask b 3d after gate\n", 0)
        self.assertEqual(a["critical_path"], ["a", "gate", "b"])
        self.assertEqual(a["makespan"], 8)

    def test_limits_are_inclusive(self):
        # "must end on or before": end == limit is fine
        self.solve("deadline 5d\ntask a 5d\n", 0)
        self.solve("task a 5d by 5d\n", 0)
        self.solve("deadline 0d\ntask a 0d\ntask b 0d after a\n", 0)

    def test_large_values_stay_exact(self):
        # 200 x 1e9 = 2e11: no float, no overflow; the answer also passes the
        # independent checker after a JSON round trip (outside test run 2, D2)
        text = "task t0 1000000000d\n" + "".join(
            "task t%d 1000000000d after t%d\n" % (i, i - 1) for i in range(1, 200))
        a = self.solve(text, 0)
        self.assertEqual(a["makespan"], 200 * 10**9)
        self.assertIsInstance(a["makespan"], int)
        self.assertEqual(solve_then_check(text), (0, 0, 200 * 10**9))

    @unittest.skipUnless(SLOW, "200 000 tasks, solve and check take about 10 s; set DAGPROOF_SLOW=1")
    def test_max_values_200000_tasks(self):
        # outside test run 2, D2: the largest value a valid plan can produce,
        # 200 000 x 1 000 000 000 = 2 x 10^14 (SPEC 4.2), solved and checked
        text = "task t0 1000000000d\n" + "".join(
            "task t%d 1000000000d after t%d\n" % (i, i - 1) for i in range(1, 200000))
        self.assertEqual(solve_then_check(text), (0, 0, 2 * 10**14))

    def test_keywords_as_names(self):
        a = self.solve("task task 1d\ntask after 2d after task\ntask by 3d after after by 10d\n"
                       "task deadline 0d after by\n", 0)
        # by ends at 6 and deadline (0d) ends at 6: the tie goes to the smaller name
        self.assertEqual(a["critical_path"], ["task", "after", "by"])
        self.assertEqual(a["schedule"]["deadline"], [6, 6])


class Cycles(SolveCase):
    def test_self_dependency(self):
        a = self.solve("task a 1d after a\n", 1)
        self.assertEqual((a["reason"], a["cycle"]), ("cycle", ["a"]))

    def test_two_cycle(self):
        a = self.solve("task a 1d after b\ntask b 1d after a\n", 1)
        # each in the after list of the next: a in b's list, b in a's list
        self.assertEqual(a["cycle"], ["a", "b"])

    def test_three_cycle_starts_at_smallest_name(self):
        # c after b, b after a, a after c: a -> b -> c -> a
        a = self.solve("task c 1d after b\ntask b 1d after a\ntask a 1d after c\n", 1)
        self.assertEqual(a["cycle"], ["a", "b", "c"])

    def test_cycle_behind_a_tail(self):
        # x waits for the cycle; the cycle must not include x or start
        a = self.solve("task start 1d\ntask p 1d after start, q\ntask q 1d after p\n"
                       "task x 1d after q\n", 1)
        self.assertEqual(sorted(a["cycle"]), ["p", "q"])

    def test_cycle_takes_priority_over_deadline(self):
        a = self.solve("deadline 1d\ntask big 100d\ntask a 1d after b\ntask b 1d after a\n", 1)
        self.assertEqual(a["reason"], "cycle")

    def test_two_cycles_deterministic(self):
        text = "task m 1d after n\ntask n 1d after m\ntask b 1d after a\ntask a 1d after b\n"
        a = self.solve(text, 1)
        self.assertEqual(a["cycle"], ["a", "b"])
        self.assertEqual(solve_bytes(text).out, solve_bytes(text).out)


class Deadlines(SolveCase):
    def test_spec_deadline_example(self):
        a = self.solve("deadline 18d\ntask design 5d\ntask build 10d after design\n"
                       "task test 4d after build\n", 1)
        self.assertEqual(a, {"dagproof": 1, "status": "infeasible", "reason": "deadline",
                             "task": "test", "limit": 18,
                             "chain": ["design", "build", "test"], "length": 19,
                             "over": 1, "fix": {"deadline": 19}})

    def test_by_one_day_late(self):
        a = self.solve("task a 3d\ntask b 3d after a by 5d\n", 1)
        self.assertEqual((a["task"], a["limit"], a["chain"], a["length"]),
                         ("b", 5, ["a", "b"], 6))

    def test_limit_is_the_tighter_of_by_and_deadline(self):
        a = self.solve("deadline 4d\ntask a 5d by 9d\n", 1)
        self.assertEqual(a["limit"], 4)
        a = self.solve("deadline 9d\ntask a 5d by 4d\n", 1)
        self.assertEqual(a["limit"], 4)

    def test_task_without_dependencies(self):
        a = self.solve("task a 5d by 3d\n", 1)
        self.assertEqual((a["chain"], a["length"]), (["a"], 5))

    def test_reports_the_worst_miss(self):
        # a misses by 1, c (after b) ends at 2+9 = 11 against 4: misses by 7
        a = self.solve("task a 3d by 2d\ntask b 2d\ntask c 9d after b by 4d\n", 1)
        self.assertEqual((a["task"], a["length"], a["limit"]), ("c", 11, 4))

    def test_deadline_zero(self):
        a = self.solve("deadline 0d\ntask a 0d\ntask b 1d after a\n", 1)
        self.assertEqual((a["task"], a["chain"], a["length"], a["limit"]),
                         ("b", ["a", "b"], 1, 0))


class Examples(unittest.TestCase):
    def check(self, name, exit_code):
        path = os.path.join(EXAMPLES, name)
        r = run([path])
        self.assertEqual(r.code, exit_code, r.err)
        with open(path, encoding="utf-8") as f:
            verify(parse_simple(f.read()), r.answer)
        return r.answer

    def test_release(self):
        self.assertEqual(self.check("release.plan", 0)["makespan"], 19)

    def test_late(self):
        a = self.check("late.plan", 1)
        self.assertEqual((a["reason"], a["limit"], a["length"]), ("deadline", 18, 19))

    def test_loop(self):
        a = self.check("loop.plan", 1)
        self.assertEqual((a["reason"], a["cycle"]), ("cycle", ["code", "fix", "review"]))


class AnswerFormat(unittest.TestCase):
    """SPEC section 4: JSON, UTF-8, keys in the documented order."""

    def keys(self, text):
        r = solve_bytes(text)
        return list(json.loads(r.out.decode("utf-8")).keys()), r.out

    def test_key_order(self):
        keys, out = self.keys("task a 1d\n")
        self.assertEqual(keys, ["dagproof", "status", "makespan", "schedule", "critical_path"])
        self.assertTrue(out.endswith(b"}\n"))
        keys, _ = self.keys("task a 1d after a\n")
        self.assertEqual(keys, ["dagproof", "status", "reason", "cycle"])
        keys, _ = self.keys("task a 2d by 1d\n")
        self.assertEqual(keys, ["dagproof", "status", "reason", "task", "limit", "chain",
                                "length", "over", "fix"])

    def test_schedule_in_definition_order(self):
        r = solve_bytes("task z 1d\ntask a 1d after z\ntask m 1d\n")
        self.assertEqual(list(r.answer["schedule"]), ["z", "a", "m"])

    def test_numbers_are_integers(self):
        a = solve_bytes("task a 3d\ntask b 4d after a\n").answer
        for v in [a["makespan"], a["dagproof"]] + [x for s in a["schedule"].values() for x in s]:
            self.assertIs(type(v), int)


if __name__ == "__main__":
    unittest.main()
