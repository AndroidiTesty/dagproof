"""Tests for the independent checker: dagproof/check_reader.py, dagproof/check.py
and `python -m dagproof check` (unittest, standard library only).

Written by the checker author together with the checker (originally against
plan.py, check.py and cli_check.py); imports adapted on integration."""

import copy
import io
import json
import os
import tempfile
import unittest

from dagproof import check as C
from dagproof import check_reader as P
from dagproof.__main__ import main as dagproof_main

SAMPLE = b"""# a small release
deadline 30d
task design 5d
task build 10d after design
task docs 3d after design
task test 4d after build, docs by 25d
task release 0d after test
"""

GOOD = {
    "dagproof": 1, "status": "feasible", "makespan": 19,
    "schedule": {"design": [0, 5], "build": [5, 15], "docs": [5, 8],
                 "test": [15, 19], "release": [19, 19]},
    "critical_path": ["design", "build", "test", "release"],
}

CYC = b"task a 1d after c\ntask b 2d after a\ntask c 3d after b\ntask d 1d\n"
DL = b"task design 5d\ntask build 10d after design\ntask test 4d after build by 18d\n"
DL_GOOD = {"dagproof": 1, "status": "infeasible", "reason": "deadline", "task": "test",
           "limit": 18, "chain": ["design", "build", "test"], "length": 19}


def parse(b):
    return P.parse_bytes(b)


class PlanErrors(unittest.TestCase):
    def err(self, data, code, line=None, col=None):
        with self.assertRaises(P.PlanError) as cm:
            parse(data)
        e = cm.exception
        self.assertEqual(e.code, code, str(e))
        if line is not None:
            self.assertEqual((e.line, e.col), (line, col), str(e))

    def test_sample_ok(self):
        tasks, dl = parse(SAMPLE)
        self.assertEqual(dl, 30)
        self.assertEqual(tasks["test"], (4, ["build", "docs"], 25))
        self.assertEqual(tasks["release"], (0, ["test"], None))

    def test_bom_crlf_comments_ok(self):
        tasks, dl = parse(b"\xef\xbb\xbftask a 1d # c\r\n\t task b 2d after a ,a2\n\ntask a2 0d")
        self.assertEqual(tasks["b"], (2, ["a", "a2"], None))
        self.assertIsNone(dl)

    def test_forward_ref_and_self_loop_ok(self):
        tasks, _ = parse(b"task a 1d after b, a\ntask b 1d\n")
        self.assertEqual(tasks["a"][1], ["b", "a"])

    def test_invalid_utf8(self):
        self.err(b"task a 1d\ntask \xc3\xa9\xff 1d\n", "E100", 2, 7)

    def test_nul(self):
        self.err(b"task a\x00 1d\n", "E101", 1, 7)

    def test_lone_cr(self):
        self.err(b"task a 1d\rtask b 1d\n", "E102", 1, 10)

    def test_lone_cr_at_eof(self):
        self.err(b"task a 1d\r", "E102", 1, 10)

    def test_line_too_long(self):
        self.err(b"task a 1d #" + b"x" * 4086 + b"\n", "E103", 1, 4097)
        parse(b"task a 1d #" + b"x" * 4085 + b"\n")  # exactly 4096 ok

    def test_column_counts_characters(self):
        self.err("# é\ntask é 1d\n".encode(), "E111", 2, 6)
        self.err("task a 1d # é\x00\n".encode(), "E101", 1, 14)

    def test_file_too_big(self):
        self.err(b"#" * (16 * 1024 * 1024) + b"\n", "E104", 0, 0)

    def test_bom_elsewhere(self):
        self.err(b"task a 1d\n\xef\xbb\xbftask b 1d\n", "E107", 2, 1)
        self.err(b"\xef\xbb\xbf\xef\xbb\xbftask a 1d\n", "E107", 1, 1)

    def test_unknown_statement(self):
        self.err(b"  Task a 1d\n", "E110", 1, 3)

    def test_invalid_names(self):
        self.err(b"task 9a 1d\n", "E111", 1, 6)
        self.err(b"task " + b"a" * 65 + b" 1d\n", "E111", 1, 6)
        parse(b"task " + b"a" * 64 + b" 1d\n")

    def test_invalid_durations(self):
        for bad in (b"05d", b"5", b"-1d", b"5.0d", b"5D", b"\xd9\xa3d"):
            self.err(b"task a " + bad + b"\n", "E112", 1, 8)
        self.err(b"task a 5 d\n", "E112", 1, 8)
        self.err(b"task a 1000000001d\n", "E113", 1, 8)
        self.err(b"task a 99999999999999999999d\n", "E113", 1, 8)
        parse(b"task a 1000000000d\n")

    def test_syntax(self):
        self.err(b"task a\n", "E114", 1, 7)
        self.err(b"task a 1d after\n", "E114", 1, 16)
        self.err(b"task a 1d after b,,c\n", "E114", 1, 19)
        self.err(b"task a 1d after b,\n", "E114", 1, 19)
        self.err(b"task a 1d by 3d after b\n", "E114", 1, 17)
        self.err(b"task a 1d x\n", "E114", 1, 11)
        self.err(b"deadline 3d 4d\n", "E114", 1, 13)
        self.err(b"task a 1d after b c\ntask b 1d\ntask c 1d\n", "E114", 1, 19)

    def test_no_tasks(self):
        self.err(b"", "E120", 0, 0)
        self.err(b"# only\n  \ndeadline 3d\n", "E120", 0, 0)

    def test_ambiguous(self):
        self.err(b"task a 1d\ntask a 2d\n", "E201", 2, 6)
        self.err(b"task b 1d\ntask a 1d after b, b\n", "E202", 2, 20)
        self.err(b"task a 1d after x\ntask b 1d after y\n", "E203", 1, 17)
        self.err(b"task Build 1d\ntask build 1d\n", "E204", 2, 6)
        self.err(b"deadline 1d\ntask a 1d\ndeadline 2d\n", "E205", 3, 1)

    def test_after_twice_is_not_called_by_before_after(self):
        # outside test run 1: `after a after c` has no `by`, yet the message said
        # "'by' before 'after'"; the code and position were already right.
        # This is the one test that reads a message: it must not name `by`.
        plan = b"task a 1d\ntask c 1d\ntask b 1d after a after c\n"
        with self.assertRaises(P.PlanError) as cm:
            parse(plan)
        e = cm.exception
        self.assertEqual((e.code, e.line, e.col), ("E114", 3, 19))
        self.assertNotIn("by", e.message)
        with self.assertRaises(P.PlanError) as cm:
            parse(b"task a 1d\ntask b 1d by 3d after a\n")
        self.assertEqual((cm.exception.code, cm.exception.col), ("E114", 17))
        self.assertIn("'by' before 'after'", cm.exception.message)

    def test_first_error_wins(self):
        self.err(b"task a 1d after zz\ntask 1x 1d\n", "E111", 2, 6)
        self.err(b"task a 05d\x00\n", "E101", 1, 11)

    def test_task_and_dep_limits(self):
        old_t, old_d = P.MAX_TASKS, P.MAX_DEPS
        try:
            P.MAX_TASKS, P.MAX_DEPS = 2, 3
            # SPEC 1.5: E105 and E106 are whole-file errors (0:0)
            self.err(b"task a 0d\ntask b 0d\ntask c 0d\n", "E105", 0, 0)
            P.MAX_TASKS = 10
            self.err(b"task a 0d\ntask b 0d after a\ntask c 0d after a, b, x\ntask x 0d\n", "E106", 0, 0)
            # duplicates count (SPEC 1.5), E106 wins over the E202 it hides
            self.err(b"task a 0d\ntask b 0d after a, a, a, a\n", "E106", 0, 0)
            # a later line error wins over E105 (line errors come first)
            P.MAX_TASKS = 2
            self.err(b"task a 0d\ntask b 0d\ntask c 0d\ntask 9 0d\n", "E111", 4, 6)
        finally:
            P.MAX_TASKS, P.MAX_DEPS = old_t, old_d

    def test_spec_1_5_alignment(self):
        """Changes made on integration to follow SPEC 1.5 (see PROVENANCE.md)."""
        # E205 at column 1 even when the line is indented
        self.err(b"deadline 1d\ntask a 1d\n  deadline 2d\n", "E205", 3, 1)
        # E120 comes before E2xx; E2xx in file order (E203 before a later E201)
        self.err(b"deadline 1d\ndeadline 2d\n", "E120", 0, 0)
        self.err(b"task a 1d after x\ntask a 1d\n", "E203", 1, 17)
        self.err(b"task a 1d\ntask a 1d\ntask b 1d after x\n", "E201", 2, 6)
        # a later syntax error wins over an earlier E2xx
        self.err(b"task a 1d\ntask a 1d\ntask 9 1d\n", "E111", 3, 6)
        # a comma separates only inside the after list
        self.err(b"task a,b 1d\n", "E111", 1, 6)
        self.err(b"task a 1d,\n", "E112", 1, 8)
        self.err(b"deadline 5d,\ntask a 1d\n", "E112", 1, 10)
        self.err(b"task b 1d\ntask a 1d after b by 5d,\n", "E112", 2, 22)
        self.err(b"task a 1d after,b\ntask b 1d\n", "E114", 1, 16)
        tasks, _ = parse(b"task a 1d after b,c ,d\t,\te by 3d\ntask b 1d\ntask c 1d\ntask d 1d\ntask e 1d\n")
        self.assertEqual(tasks["a"], (1, ["b", "c", "d", "e"], 3))

    def test_stream_e104_first(self):
        """E104 is checked before any line (SPEC 1.5), also on a stream."""
        with self.assertRaises(P.PlanError) as cm:
            P.parse_stream(io.BytesIO(b"task 9 1d\n" + b"#" * (16 * 1024 * 1024)))
        self.assertEqual(cm.exception.code, "E104")

    def test_stream_e104(self):
        with self.assertRaises(P.PlanError) as cm:
            P.parse_stream(io.BytesIO(b"task a 1d\n" + b"#" * (16 * 1024 * 1024)))
        self.assertEqual(cm.exception.code, "E104")


class Checks(unittest.TestCase):
    def setUp(self):
        self.plan = parse(SAMPLE)

    def ok(self, plan, ans):
        C.check(plan, ans)

    def bad(self, ans, code, plan=None):
        with self.assertRaises(C.CheckFail) as cm:
            C.check(plan or self.plan, ans)
        self.assertEqual(cm.exception.code, code, str(cm.exception))

    def g(self):
        return copy.deepcopy(GOOD)

    # valid answers
    def test_good_feasible(self):
        self.ok(self.plan, self.g())

    def test_good_non_earliest_schedule_accepted(self):
        a = self.g()
        a["schedule"]["docs"] = [6, 9]
        self.ok(self.plan, a)

    def test_unknown_top_keys_ignored(self):
        a = self.g()
        a["extra"] = {"anything": 1.5}
        self.ok(self.plan, a)

    def test_makespan_zero_any_single_task(self):
        pl = parse(b"task a 0d\ntask b 0d after a\ntask c 0d\n")
        for t in ("a", "b", "c"):
            self.ok(pl, {"dagproof": 1, "status": "feasible", "makespan": 0,
                         "schedule": {"a": [0, 0], "b": [0, 0], "c": [0, 0]}, "critical_path": [t]})

    def test_good_cycle(self):
        pl = parse(CYC)
        self.ok(pl, {"dagproof": 1, "status": "infeasible", "reason": "cycle", "cycle": ["a", "b", "c"]})
        self.ok(pl, {"dagproof": 1, "status": "infeasible", "reason": "cycle", "cycle": ["b", "c", "a"]})

    def test_good_self_loop_cycle(self):
        pl = parse(b"task a 1d after a\n")
        self.ok(pl, {"dagproof": 1, "status": "infeasible", "reason": "cycle", "cycle": ["a"]})

    def test_good_deadline(self):
        self.ok(parse(DL), copy.deepcopy(DL_GOOD))

    def test_good_deadline_from_plan_deadline(self):
        pl = parse(b"deadline 10d\ntask a 6d\ntask b 6d after a by 20d\n")
        self.ok(pl, {"dagproof": 1, "status": "infeasible", "reason": "deadline", "task": "b",
                     "limit": 10, "chain": ["a", "b"], "length": 12})

    # forged feasible answers
    def test_top_level(self):
        self.bad([GOOD], "C101")
        a = self.g(); a["dagproof"] = True; self.bad(a, "C102")
        a = self.g(); a["dagproof"] = 1.0; self.bad(a, "C102")
        a = self.g(); del a["dagproof"]; self.bad(a, "C102")
        a = self.g(); a["status"] = "ok"; self.bad(a, "C103")

    def test_missing_task(self):
        a = self.g(); del a["schedule"]["docs"]; self.bad(a, "C111")

    def test_extra_task(self):
        a = self.g(); a["schedule"]["ghost"] = [0, 0]; self.bad(a, "C112")

    def test_bad_entry_shape(self):
        a = self.g(); a["schedule"]["docs"] = [5, 8, 9]; self.bad(a, "C113")
        a = self.g(); a["schedule"]["docs"] = {"0": 5}; self.bad(a, "C113")
        a = self.g(); a["schedule"] = []; self.bad(a, "C110")

    def test_floats_rejected(self):
        a = self.g(); a["schedule"]["docs"] = [5.0, 8.0]; self.bad(a, "C114")
        a = self.g(); a["makespan"] = 19.0; self.bad(a, "C119")

    def test_booleans_rejected(self):
        pl = parse(b"task a 1d\n")
        self.bad({"dagproof": 1, "status": "feasible", "makespan": True,
                  "schedule": {"a": [False, True]}, "critical_path": ["a"]}, "C114", pl)
        self.bad({"dagproof": 1, "status": "feasible", "makespan": True,
                  "schedule": {"a": [0, 1]}, "critical_path": ["a"]}, "C119", pl)

    def test_strings_as_numbers_rejected(self):
        a = self.g(); a["schedule"]["docs"] = ["5", "8"]; self.bad(a, "C114")
        a = self.g(); a["makespan"] = "19"; self.bad(a, "C119")
        b = copy.deepcopy(DL_GOOD); b["length"] = "19"; self.bad(b, "C148", parse(DL))
        b = copy.deepcopy(DL_GOOD); b["limit"] = "18"; self.bad(b, "C142", parse(DL))

    def test_negative(self):
        pl = parse(b"task a 0d\n")
        self.bad({"dagproof": 1, "status": "feasible", "makespan": -1,
                  "schedule": {"a": [-1, -1]}, "critical_path": ["a"]}, "C115", pl)

    def test_end_not_start_plus_duration(self):
        a = self.g(); a["schedule"]["docs"] = [5, 9]; self.bad(a, "C116")

    def test_start_before_dependency_end(self):
        a = self.g(); a["schedule"]["build"] = [4, 14]; self.bad(a, "C117")

    def test_task_after_limit(self):
        a = self.g()
        a["schedule"]["test"] = [22, 26]; a["schedule"]["release"] = [26, 26]
        a["makespan"] = 26
        self.bad(a, "C118")

    def test_makespan_off_by_one(self):
        a = self.g(); a["makespan"] = 20; self.bad(a, "C120")
        a = self.g(); a["makespan"] = 18; self.bad(a, "C120")

    def test_critical_path_shape(self):
        a = self.g(); a["critical_path"] = []; self.bad(a, "C121")
        a = self.g(); a["critical_path"] = ["design", 1]; self.bad(a, "C121")
        a = self.g(); a["critical_path"] = ["design", "ghost"]; self.bad(a, "C122")

    def test_critical_path_missing_edge(self):
        a = self.g(); a["critical_path"] = ["design", "test", "release"]; self.bad(a, "C123")

    def test_critical_path_wrong_sum(self):
        a = self.g(); a["critical_path"] = ["design", "docs", "test", "release"]; self.bad(a, "C124")

    def test_zero_cycle_feasible_rejected(self):
        pl = parse(b"task a 0d after a\n")
        self.bad({"dagproof": 1, "status": "feasible", "makespan": 0,
                  "schedule": {"a": [0, 0]}, "critical_path": ["a"]}, "C125", pl)
        pl = parse(b"task a 0d after b\ntask b 0d after a\ntask c 3d\n")
        self.bad({"dagproof": 1, "status": "feasible", "makespan": 3,
                  "schedule": {"a": [1, 1], "b": [1, 1], "c": [0, 3]}, "critical_path": ["c"]}, "C125", pl)

    # forged cycle answers
    def test_cycle_bad_reason(self):
        self.bad({"dagproof": 1, "status": "infeasible", "reason": "loop", "cycle": ["a"]}, "C130", parse(CYC))

    def test_cycle_non_edge(self):
        self.bad({"dagproof": 1, "status": "infeasible", "reason": "cycle", "cycle": ["a", "c", "b"]},
                 "C134", parse(CYC))
        self.bad({"dagproof": 1, "status": "infeasible", "reason": "cycle", "cycle": ["a", "b"]},
                 "C134", parse(CYC))  # closing edge b->a missing
        self.bad({"dagproof": 1, "status": "infeasible", "reason": "cycle", "cycle": ["d"]},
                 "C134", parse(CYC))

    def test_cycle_repeated_task(self):
        self.bad({"dagproof": 1, "status": "infeasible", "reason": "cycle",
                  "cycle": ["a", "b", "c", "a", "b", "c"]}, "C133", parse(CYC))

    def test_deadline_chain_round_a_cycle_rejected(self):
        # held-out round 2 c67 and outside test run 1: a chain that goes round a cycle
        # reaches any length and proves nothing (SPEC 4.2 and 5.1, C151)
        pl = parse(b"deadline 100d\ntask a 1d after b\ntask b 1d after a\n")
        self.bad({"dagproof": 1, "status": "infeasible", "reason": "deadline", "task": "a",
                  "limit": 100, "chain": ["a", "b"] * 50 + ["a"], "length": 101}, "C151", pl)
        pl = parse(b"deadline 2d\ntask a 2d after b\ntask b 1d after a\n")
        self.ok(pl, {"dagproof": 1, "status": "infeasible", "reason": "deadline", "task": "a",
                     "limit": 2, "chain": ["b", "a"], "length": 3})

    def test_cycle_shape_and_unknown(self):
        self.bad({"dagproof": 1, "status": "infeasible", "reason": "cycle", "cycle": []}, "C131", parse(CYC))
        self.bad({"dagproof": 1, "status": "infeasible", "reason": "cycle", "cycle": ["zz"]}, "C132", parse(CYC))

    # forged deadline answers
    def dl(self, **kw):
        a = copy.deepcopy(DL_GOOD); a.update(kw); return a

    def test_deadline_chain_not_ending_at_task(self):
        self.bad(self.dl(chain=["design", "build"], length=15, limit=18), "C147", parse(DL))

    def test_deadline_wrong_limit(self):
        self.bad(self.dl(limit=17), "C143", parse(DL))
        pl = parse(b"deadline 15d\n" + DL)
        self.bad(self.dl(limit=18), "C143", pl)
        self.ok(pl, self.dl(limit=15))

    def test_deadline_length_not_greater(self):
        pl = parse(b"task design 5d\ntask build 10d after design\ntask test 4d after build by 19d\n")
        self.bad(self.dl(limit=19), "C150", pl)

    def test_deadline_length_wrong_sum(self):
        self.bad(self.dl(length=20), "C149", parse(DL))

    def test_deadline_misc(self):
        self.bad(self.dl(task="ghost"), "C140", parse(DL))
        self.bad(self.dl(task="build", limit=0, chain=["design", "build"], length=15), "C141", parse(DL))
        self.bad(self.dl(chain=["build", "design", "test"]), "C146", parse(DL))
        self.bad(self.dl(chain=[]), "C144", parse(DL))
        self.bad(self.dl(chain=["x", "test"]), "C145", parse(DL))
        self.bad(self.dl(limit=18.0), "C142", parse(DL))
        self.bad(self.dl(length=19.0), "C148", parse(DL))

    def test_duplicate_schedule_key(self):
        text = json.dumps(GOOD).replace('"docs": [5, 8]', '"docs": [5, 8], "docs": [5, 8]')
        self.bad(C.load_answer(text), "C104")

    def test_integers_above_2_53_are_exact(self):
        # outside test run 2, D2: the checker's arithmetic is exact integers. Around
        # 2^53 a float cannot tell n from n + 1, so each answer below would pass
        # a checker that used floats.
        big = 2 ** 53
        self.assertEqual(float(big + 1) + 1, float(big + 1))      # what a float would do
        pl = parse(b"task a 1d\n")
        ans = {"dagproof": 1, "status": "feasible", "makespan": 1,
               "schedule": {"a": [big + 1, big + 1]}, "critical_path": ["a"]}
        self.bad(ans, "C116", pl)                                   # end != start + 1
        ans["schedule"]["a"] = [big + 1, big + 2]
        ans["makespan"] = big + 3
        self.bad(ans, "C120", pl)                                   # makespan != largest end
        # the answer is read as JSON text, not built in Python: same results
        text = '{"dagproof": 1, "status": "feasible", "makespan": %d, ' \
               '"schedule": {"a": [%d, %d]}, "critical_path": ["a"]}' % (big + 1, big + 1, big + 1)
        self.bad(C.load_answer(text), "C116", pl)
        # a deadline proof whose numbers differ only above 2^53
        pl = parse(b"deadline %dd\ntask a 1000000000d\n" % 10 ** 9)
        dl = {"dagproof": 1, "status": "infeasible", "reason": "deadline", "task": "a",
              "limit": big + 1, "chain": ["a"], "length": big + 2}
        self.bad(dl, "C143", pl)
        # 1e9-day tasks: exact sums in a real proof
        pl = parse(b"task a 1000000000d\ntask b 1000000000d after a\n"
                   b"task c 1000000000d after b by 1000000000d\n")
        self.ok(pl, {"dagproof": 1, "status": "infeasible", "reason": "deadline", "task": "c",
                     "limit": 10 ** 9, "chain": ["a", "b", "c"], "length": 3 * 10 ** 9})
        dl = {"dagproof": 1, "status": "infeasible", "reason": "deadline", "task": "c",
              "limit": 10 ** 9, "chain": ["a", "b", "c"], "length": 3 * 10 ** 9 + 1}
        self.bad(dl, "C149", pl)

    def test_large_chain_linear(self):
        n = 50_000
        lines = [b"task t0 1d"] + [b"task t%d 1d after t%d" % (i, i - 1) for i in range(1, n)]
        pl = parse(b"\n".join(lines))
        sched = {f"t{i}": [i, i + 1] for i in range(n)}
        self.ok(pl, {"dagproof": 1, "status": "feasible", "makespan": n, "schedule": sched,
                     "critical_path": [f"t{i}" for i in range(n)]})


class Cli(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.dir.cleanup()

    def f(self, name, data):
        p = os.path.join(self.dir.name, name)
        with open(p, "wb") as fp:
            fp.write(data if isinstance(data, bytes) else data.encode())
        return p

    def run_cli(self, argv, stdin=b""):
        out, err = io.BytesIO(), io.BytesIO()
        code = dagproof_main(argv, io.BytesIO(stdin), out, err)
        return code, err.getvalue().decode("utf-8")

    def test_exit_0(self):
        code, err = self.run_cli(["check", self.f("p", SAMPLE), self.f("a", json.dumps(GOOD))])
        self.assertEqual((code, err), (0, ""))

    def test_exit_0_plan_from_stdin(self):
        code, _ = self.run_cli(["check", "-", self.f("a", json.dumps(GOOD))], stdin=SAMPLE)
        self.assertEqual(code, 0)

    def test_exit_1(self):
        a = dict(GOOD, makespan=20)
        code, err = self.run_cli(["check", self.f("p", SAMPLE), self.f("a", json.dumps(a))])
        self.assertEqual(code, 1)
        self.assertTrue(err.startswith("C120 "), err)

    def test_exit_2_format(self):
        p = self.f("p", b"task a 1d\ntask b 1d after a, a\n")
        code, err = self.run_cli(["check", p, self.f("a", "{}")])
        self.assertEqual(code, 2)
        self.assertTrue(err.startswith(f"{p}:2:20: E202 "), err)

    def test_exit_3(self):
        p = self.f("p", SAMPLE)
        self.assertEqual(self.run_cli(["check", p])[0], 3)
        self.assertEqual(self.run_cli(["solve", p, p])[0], 3)
        self.assertEqual(self.run_cli(["check", p, os.path.join(self.dir.name, "nope")])[0], 3)
        self.assertEqual(self.run_cli(["check", os.path.join(self.dir.name, "nope"), p])[0], 3)
        self.assertEqual(self.run_cli(["check", p, self.f("a", "{not json")])[0], 3)
        self.assertEqual(self.run_cli(["check", p, self.f("a", '{"x": NaN}')])[0], 3)
        self.assertEqual(self.run_cli(["check", p, self.f("a", "[" * 100000)])[0], 3)   # unclosed
        self.assertEqual(self.run_cli(["check", p, self.f("a", b"\xff{}")])[0], 3)

    def test_long_integers_are_invalid_answers_not_usage_errors(self):
        # held-out round 2 c32 and outside test run 1: a 5000-digit integer is valid
        # JSON; Python 3.11+ refuses to convert it, which must not leak into
        # the exit code (SPEC 5.1, "Long integers": exit 1, C105)
        p = self.f("p", SAMPLE)
        text = json.dumps(GOOD)
        for digits in ("1" + "0" * 5000, "-" + "9" * 21, "1" + "0" * 20):
            a = self.f("a", text.replace('"makespan": 19', '"makespan": ' + digits))
            with self.subTest(digits=len(digits)):
                code, err = self.run_cli(["check", p, a])
                self.assertEqual(code, 1)
                self.assertTrue(err.startswith("C105 "), err)
        a = self.f("a", text.replace("[0, 5]", "[-0, 5]"))
        self.assertEqual(self.run_cli(["check", p, a]), (0, ""))
        # a long integer under a key the answer does not use is ignored
        a = self.f("a", text[:-1] + ', "note": ' + "7" * 5000 + "}")
        self.assertEqual(self.run_cli(["check", p, a]), (0, ""))

    def test_deep_nesting_is_an_invalid_answer_not_a_usage_error(self):
        # outside test run 2, D1: valid JSON nested 3000 deep (under an ignored key) or
        # 100000 deep (not an object) gave exit 3 "not valid JSON" because
        # Python's recursion limit decided. SPEC 5.1: over 512 levels is C107, exit 1.
        p = self.f("p", SAMPLE)
        text = json.dumps(GOOD)
        for depth in (2, C.MAX_ANSWER_DEPTH - 1):   # under the limit: ignored key, accepted
            a = self.f("a", text[:-1] + ', "note": ' + "[" * depth + "]" * depth + "}")
            with self.subTest(depth=depth):
                self.assertEqual(self.run_cli(["check", p, a]), (0, ""))
        deep = [text[:-1] + ', "note": ' + "[" * 3000 + "]" * 3000 + "}",
                "[" * 100000 + "]" * 100000,
                text[:-1] + ', "n": ' + '{"k": ' * 2000 + '"x"' + "}" * 2000 + "}",
                text[:-1] + ', "n": "' + "[" * 3000 + '"}']        # brackets in a string
        for i, t in enumerate(deep):
            with self.subTest(case=i):
                code, err = self.run_cli(["check", p, self.f("a", t)])
                if i == 3:
                    self.assertEqual((code, err), (0, ""))
                else:
                    self.assertEqual(code, 1, err)
                    self.assertTrue(err.startswith("C107 "), err)
        # deep but not JSON stays a usage error (exit 3)
        for t in ("[" * 100000, "[" * 3000 + "]" * 2999, "[" * 3000 + "NaN" + "]" * 3000,
                  "[" * 600 + "1,]" + "]" * 599, '{"a": ' * 600 + "1" + "}" * 600 + "x"):
            with self.subTest(bad=t[-12:]):
                code, err = self.run_cli(["check", p, self.f("a", t)])
                self.assertEqual(code, 3, err)

    def test_valid_json_check_agrees_with_json_module(self):
        # the iterative validator used for deep answers, against json.loads on
        # shallow texts (where json.loads is the reference)
        good = ['{}', '[]', '[1, -0, 2.5e3, "a\\u00e9\\n", true, false, null]',
                '{"a": {"b": [1, {"c": []}]}}', ' \r\n\t{"x" : 1 } ', '"s"', '0']
        bad = ['', '{', '{"a"}', '{"a":}', '[1,]', '[,1]', '{"a":1,}', '01', '1.', '.5',
               '"\x01"', '"\\x"', 'NaN', '[Infinity]', '{"a":1}}', '{} {}', "'a'", '[1 2]',
               '{1: 2}', '-', 'tru']
        for t in good:
            with self.subTest(good=t):
                json.loads(t)
                self.assertTrue(C._is_valid_json(t))
        for t in bad:
            with self.subTest(bad=t):
                self.assertFalse(C._is_valid_json(t))

    def test_answer_file_size_cap(self):
        # outside test run 2, D6: the answer was read whole whatever its size. SPEC 5.1:
        # over 64 MiB is C106, exit 1; the plan is still read first.
        p = self.f("p", SAMPLE)
        text = json.dumps(GOOD)
        pad = C.MAX_ANSWER_BYTES - len(text)
        a = self.f("a", text[:-1] + " " * pad + "}")          # exactly at the cap
        self.assertEqual(self.run_cli(["check", p, a]), (0, ""))
        a = self.f("a", text[:-1] + " " * (pad + 1) + "}")    # one byte over
        code, err = self.run_cli(["check", p, a])
        self.assertEqual(code, 1, err)
        self.assertTrue(err.startswith("C106 "), err)
        broken = self.f("b", b"task a 1d\ntask a 1d\n")
        self.assertEqual(self.run_cli(["check", broken, a])[0], 2)
        # a 200 000-task answer with 64-character names fits comfortably
        name = lambda i: "t%063d" % i
        big = {"dagproof": 1, "status": "feasible", "makespan": 2 * 10 ** 14,
               "schedule": {name(i): [10 ** 14, 10 ** 14 + 999999999] for i in range(200000)},
               "critical_path": [name(i) for i in range(200000)]}
        self.assertLess(len(json.dumps(big, indent=2)), C.MAX_ANSWER_BYTES // 1.5)

    def test_internal_error_no_traceback(self):
        orig = C.check
        try:
            def boom(*_):
                raise ZeroDivisionError
            C.check = boom
            code, err = self.run_cli(["check", self.f("p", SAMPLE), self.f("a", json.dumps(GOOD))])
        finally:
            C.check = orig
        self.assertEqual(code, 2)
        self.assertRegex(err, r"^.*:0:0: E900 internal error")
        self.assertNotIn("Traceback", err)


class FailureCodes(unittest.TestCase):
    def test_every_code_is_in_the_spec_table(self):
        # outside test run 2, D3: the C codes were documented nowhere. SPEC 5 now has
        # a table; every code the checker can print is in it, and no other.
        import re
        with open(C.__file__, encoding="utf-8") as f:
            src = f.read()
        body = src[src.index('"""', 3) + 3:]          # code only, not the docstring
        used = set(re.findall(r'"(C1\d\d)"', body))
        root = os.path.dirname(os.path.dirname(os.path.abspath(C.__file__)))
        with open(os.path.join(root, "SPEC.md"), encoding="utf-8") as f:
            spec = f.read()
        table = set(re.findall(r"^\| (C1\d\d) \| ", spec, re.M))
        self.assertEqual(len(used), 48)    # 40, then C152-C158 (v1.2, over and fix), C159 (v1.3)
        self.assertEqual(used, table)


class Independence(unittest.TestCase):
    """The checker must not import any solver module (SPEC 5: `check` never
    calls the solver); it may import only the standard library and itself."""

    def test_checker_imports_no_solver_module(self):
        import ast
        pkg = os.path.dirname(os.path.abspath(C.__file__))
        allowed_local = {"check", "check_reader"}
        for mod in ("check.py", "check_reader.py"):
            with open(os.path.join(pkg, mod), encoding="utf-8") as f:
                tree = ast.parse(f.read())
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    if node.level or (node.module or "").startswith("dagproof"):
                        names = {a.name for a in node.names} if node.module in (None, "dagproof") \
                            else {node.module.split(".")[-1]}
                        self.assertLessEqual(names, allowed_local, (mod, ast.dump(node)))
                elif isinstance(node, ast.Import):
                    for a in node.names:
                        self.assertFalse(a.name.startswith("dagproof"), (mod, a.name))

    def test_check_runs_with_the_solver_modules_blocked(self):
        # outside test run 2: the static test above would not see importlib or
        # __import__. Here `python -m dagproof check` runs in a fresh process
        # in which importing any solver module fails (sys.modules[name] = None),
        # and no solver module is loaded at the end.
        import subprocess
        import sys
        root = os.path.dirname(os.path.dirname(os.path.abspath(C.__file__)))
        examples = os.path.join(root, "examples")
        probe = (
            "import runpy, sys\n"
            "SOLVER = ['dagproof.reader', 'dagproof.model', 'dagproof.solve', 'dagproof.proof']\n"
            "for m in SOLVER: sys.modules[m] = None\n"
            "sys.argv = ['dagproof'] + sys.argv[1:]\n"
            "try:\n"
            "    runpy.run_module('dagproof', run_name='__main__')\n"
            "except SystemExit as e:\n"
            "    loaded = [m for m in SOLVER if sys.modules.get(m) is not None]\n"
            "    sys.stderr.write('LOADED %r\\n' % loaded)\n"
            "    raise\n")
        with tempfile.TemporaryDirectory() as d:
            broken = os.path.join(d, "broken.plan")
            with open(broken, "wb") as f:
                f.write(b"task a 1d\ntask a 1d\n")
            rel = os.path.join(examples, "release.plan")
            cases = [([rel, os.path.join(examples, "release.ok.json")], 0),
                     ([rel, os.path.join(examples, "release.18days.json")], 1),
                     ([broken, os.path.join(examples, "release.ok.json")], 2),
                     ([rel, rel], 3)]
            for args, want in cases:
                with self.subTest(args=[os.path.basename(a) for a in args]):
                    r = subprocess.run([sys.executable, "-c", probe, "check"] + args, cwd=root,
                                       capture_output=True, text=True, timeout=60)
                    self.assertEqual(r.returncode, want, r.stderr)
                    self.assertIn("LOADED []", r.stderr)
                    self.assertNotIn("E900", r.stderr)
            # the probe is not vacuous: solve under the same block fails
            r = subprocess.run([sys.executable, "-c", probe, "solve", rel], cwd=root,
                               capture_output=True, text=True, timeout=60)
            self.assertIn("E900", r.stderr)



class Messages(unittest.TestCase):
    """What a person sees from `check`: a valid answer says so in one line on
    stdout, and an answer that is not JSON gets our own words with the
    position, never the json module's text (A148 patro 1, findings 5 and 6)."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.plan = os.path.join(self.dir.name, "p")
        with open(self.plan, "wb") as fp:
            fp.write(SAMPLE)

    def tearDown(self):
        self.dir.cleanup()

    def run_cli(self, answer):
        a = os.path.join(self.dir.name, "a")
        with open(a, "wb") as fp:
            fp.write(answer if isinstance(answer, bytes) else answer.encode())
        out, err = io.BytesIO(), io.BytesIO()
        code = dagproof_main(["check", self.plan, a], io.BytesIO(b""), out, err)
        return code, out.getvalue().decode("utf-8"), err.getvalue().decode("utf-8")

    def test_valid_feasible_answer_prints_one_line(self):
        code, out, err = self.run_cli(json.dumps(GOOD))
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, "OK: the answer is valid for this plan (feasible, makespan %d)\n"
                         % GOOD["makespan"])

    def test_valid_infeasible_answer_prints_one_line(self):
        plan = b"task a 1d after b\ntask b 1d after a\n"
        with open(self.plan, "wb") as fp:
            fp.write(plan)
        ans = {"dagproof": 1, "status": "infeasible", "reason": "cycle", "cycle": ["a", "b"]}
        self.assertEqual(self.run_cli(json.dumps(ans)),
                         (0, "OK: the answer is valid for this plan (infeasible, cycle)\n", ""))

    def test_nothing_on_stdout_unless_valid(self):
        bad = copy.deepcopy(GOOD)
        bad["makespan"] += 1
        for answer, code in ((json.dumps(bad), 1), ("{not json", 3)):
            with self.subTest(answer=answer):
                got, out, _ = self.run_cli(answer)
                self.assertEqual((got, out), (code, ""))

    def test_not_json_names_line_and_column_in_one_line(self):
        for text, line, col in (("", 1, 1), ("task a 1d\n", 1, 1), ('{"a":\n  tru}', 2, 3),
                                ('{"a": 1}\n\n x', 3, 2)):
            with self.subTest(text=text):
                code, out, err = self.run_cli(text)
                self.assertEqual((code, out), (3, ""))
                self.assertEqual(err, "dagproof: answer is not valid JSON at line %d, column %d\n"
                                 % (line, col))

    def test_not_json_without_a_position(self):
        for text, want in (('{"x": NaN}', "dagproof: answer is not valid JSON: NaN is not a JSON number\n"),
                           ("[" * 100000, "dagproof: answer is not valid JSON\n")):
            with self.subTest(text=text[:12]):
                code, out, err = self.run_cli(text)
                self.assertEqual((code, out, err), (3, "", want))
                self.assertNotIn("Expecting", err)


if __name__ == "__main__":
    unittest.main()
