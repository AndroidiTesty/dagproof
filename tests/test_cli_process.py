"""The real command line in a separate process: `python -m dagproof` from
the repository root, exactly as the README tells a user to run it."""

import json
import os
import subprocess
import sys
import unittest

from tests.helpers import ERROR_LINE, EXAMPLES, HOSTILE, ROOT


def cli(args, stdin=b""):
    return subprocess.run([sys.executable, "-m", "dagproof"] + args, input=stdin,
                          capture_output=True, cwd=ROOT, timeout=120)


class RealProcess(unittest.TestCase):
    def test_feasible_example(self):
        p = cli([os.path.join("examples", "release.plan")])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout)["makespan"], 19)
        self.assertNotIn(b"\r\n", p.stdout)          # LF output on every platform
        self.assertEqual(p.stderr, b"")

    def test_infeasible_examples(self):
        for name in ("late.plan", "loop.plan"):
            p = cli(["solve", os.path.join(EXAMPLES, name)])
            self.assertEqual(p.returncode, 1, p.stderr)
            self.assertEqual(json.loads(p.stdout)["status"], "infeasible")

    def test_stdin(self):
        p = cli(["-"], b"task a 2d\r\ntask b 3d after a\r\n")
        self.assertEqual((p.returncode, json.loads(p.stdout)["makespan"]), (0, 5))

    def test_broken_plan_from_file(self):
        path = os.path.join(HOSTILE, "nul_byte.plan")
        p = cli([path])
        self.assertEqual(p.returncode, 2)
        self.assertEqual(p.stdout, b"")
        err = p.stderr.decode("utf-8")
        m = ERROR_LINE.match(err)
        self.assertEqual((m.group("path"), m.group("code"), m.group("line"), m.group("col")),
                         (path, "E101", "2", "7"))
        self.assertNotIn("Traceback", err)

    def test_usage_error(self):
        p = cli([])
        self.assertEqual(p.returncode, 3)
        self.assertNotIn(b"Traceback", p.stderr)

    def test_non_ascii_path_in_error_message(self):
        p = cli(["chybí-žluťoučký.plan"])
        self.assertEqual(p.returncode, 3)
        self.assertNotIn(b"Traceback", p.stderr)


if __name__ == "__main__":
    unittest.main()
