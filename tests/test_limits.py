"""Size limits at full scale (SPEC 1.4): big plans finish without
RecursionError, long chains and long cycles are handled iteratively, and the
task and dependency limits hold exactly at the boundary.

Times are printed at the end of the module (stderr) so a slow machine is
visible; the assertions only check results, not speed.
"""

import os
import sys
import time
import unittest

from unittest import mock

from tests.helpers import EXAMPLES, SLOW, run, solve_bytes
from tests.verifier import parse_simple, verify

sys.path.insert(0, EXAMPLES)
from make_big import make_plan  # noqa: E402  (examples/ is not a package)

TIMES = {}


def timed(label, data):
    t = time.perf_counter()
    r = solve_bytes(data)
    TIMES[label] = time.perf_counter() - t
    return r


def tearDownModule():
    sys.stderr.write("\n[test_limits] " + ", ".join(
        "%s %.2f s" % kv for kv in TIMES.items()) + "\n")


def chain_text(n, reverse=False):
    lines = ["task t0 1d"] + ["task t%d 1d after t%d" % (i, i - 1) for i in range(1, n)]
    if reverse:
        lines.reverse()
    return "\n".join(lines) + "\n"


class BigPlans(unittest.TestCase):
    @unittest.skipUnless(SLOW, "about 3 s; 200 000 tasks are solved in TaskLimit; set DAGPROOF_SLOW=1")
    def test_100k_tasks(self):
        text = make_plan(100_000, 1)
        r = timed("100k tasks", text.encode("ascii"))
        self.assertEqual(r.code, 0, r.err)
        ans = r.answer
        self.assertEqual(len(ans["schedule"]), 100_000)
        verify(parse_simple(text), ans)

    def test_50k_chain(self):
        r = timed("50k chain", chain_text(50_000).encode())
        self.assertEqual(r.code, 0, r.err)
        self.assertEqual(r.answer["makespan"], 50_000)
        self.assertEqual(len(r.answer["critical_path"]), 50_000)

    def test_50k_chain_defined_backwards(self):
        r = timed("50k chain backwards", chain_text(50_000, reverse=True).encode())
        self.assertEqual(r.code, 0, r.err)
        self.assertEqual(r.answer["critical_path"][0], "t0")
        self.assertEqual(r.answer["critical_path"][-1], "t49999")

    def test_50k_cycle(self):
        text = chain_text(50_000).replace("task t0 1d\n", "task t0 1d after t49999\n", 1)
        r = timed("50k cycle", text.encode())
        self.assertEqual(r.code, 1, r.err)
        self.assertEqual(len(r.answer["cycle"]), 50_000)
        verify(parse_simple(text), r.answer)

    def test_50k_chain_misses_deadline(self):
        text = chain_text(50_000) + "deadline 49999d\n"
        r = timed("50k chain deadline", text.encode())
        self.assertEqual(r.code, 1, r.err)
        self.assertEqual((r.answer["length"], len(r.answer["chain"])), (50_000, 50_000))


class TaskLimit(unittest.TestCase):
    def tasks(self, n):
        return "".join("task t%d 0d\n" % i for i in range(n)).encode()

    def test_200000_tasks_accepted(self):
        r = timed("200k tasks", self.tasks(200_000))
        self.assertEqual(r.code, 0, r.err)

    def test_200001_tasks_rejected(self):
        r = timed("200001 tasks", self.tasks(200_001))
        self.assertEqual((r.code, r.error), (2, ("E105", 0, 0)))


class DependencyLimit(unittest.TestCase):
    @staticmethod
    def plan(total):
        """600 base tasks; then lines with up to 600 deps until `total`."""
        base = ["b%d" % i for i in range(600)]
        lines = ["task %s 0d" % b for b in base]
        i = 0
        while total > 0:
            k = min(600, total)
            lines.append("task x%d 1d after %s" % (i, ",".join(base[:k])))
            total -= k
            i += 1
        return ("\n".join(lines) + "\n").encode()

    def test_1000000_deps_accepted(self):
        data = self.plan(1_000_000)
        self.assertLess(max(len(l) for l in data.split(b"\n")), 4097)
        r = timed("1M deps", data)
        self.assertEqual(r.code, 0, r.err)
        self.assertEqual(r.answer["makespan"], 1)

    def test_1000001_deps_rejected(self):
        r = timed("1M+1 deps", self.plan(1_000_001))
        self.assertEqual((r.code, r.error), (2, ("E106", 0, 0)))


class LineCount(unittest.TestCase):
    """Many lines with nothing to read (outside test run 1: a 16 MiB file of empty
    lines took 28 s in solve and 39-44 s in check, one Python step per line).
    Both readers now skip blank and comment-only lines in bulk. The bound is
    generous (the 4 MiB files take about 0.3 s each on the build machine); it
    is there to catch a return to per-line cost: before the change the first
    case took 7.1 s in solve's reader and 9.7 s in check's."""

    BOUND = 3.0      # seconds per file, per reader

    def cases(self, mb=4 * 1024 * 1024):
        return [
            ("LF then error", b"\n" * (mb - 4) + b"bad\n", ("E110", mb - 3, 1)),
            ("LF then NUL", b"\n" * (mb - 1) + b"\x00", ("E101", mb, 1)),
            ("CRLF only", b"\r\n" * (mb // 2), ("E120", 0, 0)),
            ("comments then task", b"# c\n" * (mb // 4 - 3) + b"task a 1d\n", None),
            ("BOM, blanks, long blank line", b"\xef\xbb\xbf" + b" \t\n" * (mb // 3 - 1400)
             + b" " * 4097 + b"\ntask a 1d\n", ("E103", mb // 3 - 1400 + 1, 4097)),
        ]

    def test_blank_lines_are_cheap_in_both_readers(self):
        self.run_cases(self.cases(), "")

    @unittest.skipUnless(SLOW, "five 16 MiB files through both readers; set DAGPROOF_SLOW=1")
    def test_16_mib_blank_lines_are_cheap_in_both_readers(self):
        # outside test run 2: README's numbers are for 16 MiB, the fast test uses 4 MiB
        self.run_cases(self.cases(16 * 1024 * 1024), ", 16 MiB")

    def run_cases(self, cases, size):
        from dagproof import check_reader, model
        from dagproof.errors import PlanError
        readers = (("solve", model.load, PlanError), ("check", check_reader.parse_bytes,
                                                      check_reader.PlanError))
        for label, data, want in cases:
            label += size
            self.assertLessEqual(len(data), 16 * 1024 * 1024, label)
            for who, read, error in readers:
                with self.subTest(case=label, reader=who):
                    t = time.perf_counter()
                    try:
                        read(data)
                        got = None
                    except error as e:
                        got = (e.code, e.line, e.col)
                    took = time.perf_counter() - t
                    TIMES["%s (%s)" % (label, who)] = took
                    self.assertEqual(got, want)
                    self.assertLess(took, self.BOUND)


def both_readers():
    from dagproof import check_reader, model
    from dagproof.errors import PlanError
    return (("solve", model.load, PlanError),
            ("check", check_reader.parse_bytes, check_reader.PlanError))


def read_error(read, error, data):
    try:
        read(data)
        return None
    except error as e:
        return (e.code, e.line, e.col)


class OverLimit(unittest.TestCase):
    """Files over the task or dependency limit (outside test run 2: a 16 MiB file of
    932 067 `task a 0d after b` lines ending in an error took 6.7 s in solve
    and 12.7 s in check). Both readers now classify each distinct line once;
    line errors still come before E105 and E106 (SPEC 1.5)."""

    BOUND = 3.0
    LINE = b"task a 0d after b\n"

    def test_16_mib_over_the_task_limit_fails_fast(self):
        import tempfile
        mib = 16 * 1024 * 1024
        n = (mib - 4) // len(self.LINE)
        same = self.LINE * n + b"bad\n"
        cases = [("same lines", same, ("E110", n + 1, 1))]
        if SLOW:   # about 2 s per command: every line distinct, so every line is matched
            unique = b"".join(b"task t%d 0d after b\n" % i for i in range(700_000))
            unique = unique[:unique.rfind(b"\n", 0, mib - 4) + 1]
            cases.append(("distinct lines", unique + b"bad\n",
                          ("E110", unique.count(b"\n") + 1, 1)))
        with tempfile.TemporaryDirectory() as d:
            ans = os.path.join(d, "a.json")
            with open(ans, "w") as f:
                f.write("{}")
            for label, data, want in cases:
                self.assertLessEqual(len(data), mib)
                plan = os.path.join(d, "p.plan")
                with open(plan, "wb") as f:
                    f.write(data)
                for cmd in (["solve", plan], ["check", plan, ans]):
                    with self.subTest(case=label, cmd=cmd[0]):
                        t = time.perf_counter()
                        r = run(cmd)
                        took = time.perf_counter() - t
                        TIMES["16 MiB over limit, %s (%s)" % (label, cmd[0])] = took
                        self.assertEqual((r.code, r.error), (2, want))
                        self.assertLess(took, self.BOUND)

    def cases(self):
        n = 200_001
        base = self.LINE * n
        deps = b"".join(b"task x%d 1d after %s\n" % (i, b",".join(b"b%d" % k for k in range(600)))
                        for i in range(1700))                       # 1 020 000 deps
        mid = len(self.LINE) * 100_000
        return [
            ("just over", base, ("E105", 0, 0)),
            ("error at the end", base + b"bad\n", ("E110", n + 1, 1)),
            ("error at the end, no LF", base + b"task", ("E114", n + 1, 5)),
            ("error early", b"task x 05d\n" + base, ("E112", 1, 8)),
            ("lone CR in the middle", base[:mid] + b"task a 0d\rx\n" + base[mid:],
             ("E102", 100_001, 10)),
            ("CR at the very end", base + b"task a 0d\r", ("E102", n + 1, 10)),
            ("long blank line", base + b" " * 4097 + b"\n", ("E103", n + 1, 4097)),
            ("4096 spaces is fine", base + b" " * 4096 + b"\n", ("E105", 0, 0)),
            ("BOM at start, BOM later", b"\xef\xbb\xbf" + base + b"# \xef\xbb\xbf\n",
             ("E107", n + 1, 3)),
            ("non-ASCII comments are fine", base + "# é\n".encode() * 3, ("E105", 0, 0)),
            ("non-ASCII then error", base + "# é\n".encode() + b"task a 0d by\n",
             ("E114", n + 2, 13)),
            ("CRLF", base.replace(b"\n", b"\r\n"), ("E105", 0, 0)),
            ("dependencies over", deps, ("E106", 0, 0)),
            ("dependencies over, then tasks over", deps + base, ("E105", 0, 0)),
            ("deps over, invalid UTF-8 later", deps + b"task a\xff 1d\n", ("E100", 1701, 7)),
            ("keyword names", b"task after 1d after by by 5d\n" * n, ("E105", 0, 0)),
            ("name of 65 characters", base + b"task " + b"a" * 65 + b" 1d\n", ("E111", n + 1, 6)),
            ("duration over 10^9", base + b"task a 1000000001d\n", ("E113", n + 1, 8)),
            ("10^9 is fine", base + b"task a 1000000000d by 1000000000d\n", ("E105", 0, 0)),
            ("comma names glued", base + b"task a 1d after b,,c\n", ("E114", n + 1, 19)),
        ]

    def test_over_limit_errors_in_both_readers(self):
        for label, data, want in self.cases():
            for who, read, error in both_readers():
                with self.subTest(case=label, reader=who):
                    self.assertEqual(read_error(read, error, data), want)

    def test_plan_that_only_looks_over_the_limit_is_read_normally(self):
        # many names containing "task": the quick estimate says "maybe over",
        # the count says no, and the plan is read and solved as usual
        data = b"".join(b"task tasktask%dtask 0d\n" % i for i in range(51_000))
        for who, read, error in both_readers():
            with self.subTest(reader=who):
                self.assertIsNone(read_error(read, error, data))

    def test_shortcut_on_random_mutations_with_small_limits(self):
        # the same logic with limits of 3 tasks and 4 dependencies, on the
        # 4000 byte mutations of tests/test_roundtrip.py: both shortcuts agree
        # with each other, and a line error they report is the one the normal
        # line-by-line readers report
        from dagproof import check_reader, reader
        from tests.test_roundtrip import byte_mutation, checker_view, solver_view
        fired = 0
        for seed in range(4000):
            data = byte_mutation(seed)
            if len(data) > check_reader.MAX_FILE:
                continue
            a = reader.over_limit_error(data, 3, 4)
            a = None if a is None else (a.code, a.line, a.col)
            start = 3 if data.startswith(b"\xef\xbb\xbf") else 0
            try:
                check_reader._over_limit_prepass(data, start, 3, 4)
                b = None
            except check_reader.PlanError as e:
                b = (e.code, e.line, e.col)
            with self.subTest(seed=seed):
                self.assertEqual(a, b, data)
                if a is not None:
                    fired += 1
                    if a[0] not in ("E105", "E106"):
                        self.assertEqual(("error",) + a, solver_view(data))
                        self.assertEqual(("error",) + a, checker_view(data))
        self.assertGreater(fired, 500)

    @unittest.skipUnless(SLOW, "reads every case again line by line; set DAGPROOF_SLOW=1")
    def test_over_limit_shortcut_agrees_with_line_by_line_reading(self):
        from dagproof import check_reader, reader
        for label, data, want in self.cases():
            for who, read, error in both_readers():
                with self.subTest(case=label, reader=who):
                    with mock.patch.object(reader, "over_limit_error", return_value=None), \
                            mock.patch("dagproof.model.over_limit_error", return_value=None), \
                            mock.patch.object(check_reader, "_over_limit_prepass",
                                              return_value=None):
                        self.assertEqual(read_error(read, error, data), want)


if __name__ == "__main__":
    unittest.main()
