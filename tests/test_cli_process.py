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


class AnswerFile(unittest.TestCase):
    """`solve -o` and the answer files a shell writes (outside review, #4186:
    Windows PowerShell 5.1 `>` writes UTF-16, and `check` used to print the
    raw Python codec text)."""

    def setUp(self):
        import tempfile
        self.dir = tempfile.mkdtemp()
        self.plan = os.path.join(EXAMPLES, "release.plan")
        self.ans = os.path.join(self.dir, "answer.json")

    def tearDown(self):
        import shutil
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_solve_o_writes_the_same_utf8_bytes_and_check_accepts_them(self):
        stdout = cli([self.plan]).stdout
        p = cli(["solve", self.plan, "-o", self.ans])
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b"", b""))
        with open(self.ans, "rb") as f:
            self.assertEqual(f.read(), stdout)
        self.assertEqual(cli(["check", self.plan, self.ans]).returncode, 0)

    def test_solve_o_keeps_the_exit_code_of_an_infeasible_plan(self):
        p = cli(["solve", os.path.join(EXAMPLES, "loop.plan"), "-o", self.ans])
        self.assertEqual(p.returncode, 1, p.stderr)
        with open(self.ans, "rb") as f:
            self.assertEqual(json.loads(f.read())["status"], "infeasible")

    def test_solve_o_to_a_directory_is_a_usage_error(self):
        p = cli(["solve", self.plan, "-o", self.dir])
        self.assertEqual(p.returncode, 3)
        self.assertIn(b"cannot write", p.stderr)
        self.assertNotIn(b"Traceback", p.stderr)

    def test_solve_o_without_a_file_is_a_usage_error(self):
        self.assertEqual(cli(["solve", self.plan, "-o"]).returncode, 3)

    def test_utf16_answer_says_so_and_how_to_fix_it(self):
        stdout = cli([self.plan]).stdout
        for data in (b"\xff\xfe" + stdout.decode("utf-8").encode("utf-16-le"),
                     b"\xfe\xff" + stdout.decode("utf-8").encode("utf-16-be")):
            with open(self.ans, "wb") as f:
                f.write(data)
            p = cli(["check", self.plan, self.ans])
            self.assertEqual(p.returncode, 3)
            err = p.stderr.decode("utf-8")
            self.assertIn("UTF-16", err)
            self.assertIn("-o <answer>", err)
            self.assertNotIn("codec", err)

    def test_invalid_utf8_answer_has_no_python_codec_text(self):
        with open(self.ans, "wb") as f:
            f.write(b'{"status": "feasible\x80"}')
        p = cli(["check", self.plan, self.ans])
        self.assertEqual(p.returncode, 3)
        err = p.stderr.decode("utf-8")
        self.assertIn("not valid UTF-8 at byte 21", err)
        self.assertNotIn("codec", err)


if __name__ == "__main__":
    unittest.main()
