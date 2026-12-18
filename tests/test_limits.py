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

from tests.helpers import EXAMPLES, solve_bytes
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


if __name__ == "__main__":
    unittest.main()
