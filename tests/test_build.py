"""tools/build_pyz.py builds a single-file dagproof.pyz that behaves like
`python -m dagproof`: it is built into a temporary directory and run as a
real process, from a directory that has no `dagproof` package in it, so only
the archive can answer."""

import os
import subprocess
import sys
import tempfile
import unittest
import zipfile

from tests.helpers import EXAMPLES, ROOT

SOLVER = ["dagproof.reader", "dagproof.model", "dagproof.solve", "dagproof.proof"]


def load_builder():
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    try:
        import build_pyz
    finally:
        sys.path.pop(0)
    return build_pyz


class Pyz(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.pyz = load_builder().build(os.path.join(cls.tmp.name, "dagproof.pyz"))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_pyz(self, *args):
        # cwd is the temporary directory: no dagproof package next to it
        return subprocess.run([sys.executable, self.pyz] + list(args),
                              capture_output=True, cwd=self.tmp.name, timeout=120)

    def test_archive_holds_the_package_and_nothing_else(self):
        with zipfile.ZipFile(self.pyz) as z:
            names = sorted(n for n in z.namelist() if not n.endswith("/"))
        package = os.listdir(os.path.join(ROOT, "dagproof"))
        want = sorted(["__main__.py"] + ["dagproof/" + n for n in package if n.endswith(".py")])
        self.assertEqual(names, want)

    def test_solve_release_plan(self):
        p = self.run_pyz(os.path.join(EXAMPLES, "release.plan"))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn(b'"makespan": 19', p.stdout)

    def test_exit_codes_of_solve(self):
        for plan, code in [("late.plan", 1), ("loop.plan", 1), ("typo.plan", 2)]:
            with self.subTest(plan=plan):
                p = self.run_pyz(os.path.join(EXAMPLES, plan))
                self.assertEqual(p.returncode, code, p.stderr)
                self.assertNotIn(b"Traceback", p.stderr)
        p = self.run_pyz(os.path.join(self.tmp.name, "no_such.plan"))
        self.assertEqual(p.returncode, 3)

    def test_check(self):
        plan = os.path.join(EXAMPLES, "release.plan")
        ok = self.run_pyz("check", plan, os.path.join(EXAMPLES, "release.ok.json"))
        self.assertEqual(ok.returncode, 0, ok.stderr)
        bad = self.run_pyz("check", plan, os.path.join(EXAMPLES, "release.18days.json"))
        self.assertEqual(bad.returncode, 1)
        self.assertTrue(bad.stderr.startswith(b"C117 "), bad.stderr)

    def test_check_runs_with_the_solver_modules_blocked(self):
        # same probe as tests.test_check.Independence, run on the archive
        probe = (
            "import runpy, sys\n"
            "SOLVER = %r\n"
            "for m in SOLVER: sys.modules[m] = None\n"
            "pyz = sys.argv[1]\n"
            "sys.argv = [pyz] + sys.argv[2:]\n"
            "try:\n"
            "    runpy.run_path(pyz, run_name='__main__')\n"
            "except SystemExit as e:\n"
            "    loaded = [m for m in SOLVER if sys.modules.get(m) is not None]\n"
            "    sys.stderr.write('LOADED %%r\\n' %% loaded)\n"
            "    raise\n" % SOLVER)
        plan = os.path.join(EXAMPLES, "release.plan")
        for answer, code in [("release.ok.json", 0), ("release.18days.json", 1)]:
            with self.subTest(answer=answer):
                p = subprocess.run([sys.executable, "-c", probe, self.pyz, "check", plan,
                                    os.path.join(EXAMPLES, answer)],
                                   capture_output=True, cwd=self.tmp.name, timeout=120)
                self.assertEqual(p.returncode, code, p.stderr)
                self.assertIn(b"LOADED []", p.stderr)
                self.assertNotIn(b"Traceback", p.stderr)


if __name__ == "__main__":
    unittest.main()
