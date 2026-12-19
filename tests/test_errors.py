"""Every error code of SPEC section 3 at least once, with the exact position
SPEC 1.5 defines, plus the order in which errors win and the CLI contract of
section 2 (exit codes, error shape, never a traceback).

Assertions use (code, line, column) and exit codes only, never message text.
"""

import os
import tempfile
import unittest
from unittest import mock

from dagproof import errors, model
from tests.helpers import EXAMPLES, run, solve_bytes


class ErrorCase(unittest.TestCase):
    def expect(self, text, code, line, col):
        data = text if isinstance(text, bytes) else text.encode("utf-8")
        r = solve_bytes(data)
        self.assertEqual(r.code, 2, "exit code for %r: %s" % (text, r.err))
        self.assertEqual(r.out, b"", "nothing on stdout when the plan is broken")
        self.assertEqual(r.error, (code, line, col), repr(text))
        self.assertNotIn("Traceback", r.err)

    def expect_ok(self, text):
        r = solve_bytes(text)
        self.assertIn(r.code, (0, 1), "%r: %s" % (text, r.err))
        return r


class E1xxText(ErrorCase):
    def test_e100_invalid_utf8(self):
        self.expect(b"task a 1d\ntask b 1d # \x80\n", "E100", 2, 13)

    def test_e101_nul(self):
        self.expect(b"\x00", "E101", 1, 1)

    def test_e102_lone_cr(self):
        self.expect(b"task a\r 1d\n", "E102", 1, 7)

    def test_e103_long_line(self):
        self.expect(b"task a 1d " + b" " * 4087 + b"\n", "E103", 1, 4097)
        self.expect_ok(b"task a 1d" + b" " * 4087 + b"\n")      # exactly 4096

    def test_e104_too_big(self):
        self.expect(b" " * (16 * 1024 * 1024 + 1), "E104", 0, 0)

    def test_e107_bom_not_at_start(self):
        self.expect(b"\n\xef\xbb\xbf", "E107", 2, 1)


class E11xSyntax(ErrorCase):
    def test_e110_unknown_statement(self):
        for text, col in (("tasks a 1d", 1), ("  Task a 1d", 3), ("deadlines 5d", 1),
                          ("after a", 1), (",", 1), ("task:a 1d", 1), ("1d", 1),
                          ("​task a 1d", 1)):
            with self.subTest(text=text):
                self.expect("task z 0d\n" + text + "\n", "E110", 2, col)

    def test_e111_invalid_name(self):
        for text, col in (("task 1a 1d", 6), ("task a.b 1d", 6), ("task a,b 1d", 6),
                          ("task -a 1d", 6), ("task " + "x" * 65 + " 1d", 6),
                          ("task žluť 1d", 6), ("task a 1d after b.c", 17),
                          ("task a 1d after b, 9c", 20), ("task a 1d after b,c$", 19),
                          ("task 5d 1d", 6)):
            with self.subTest(text=text):
                self.expect(text, "E111", 1, col)

    def test_e112_invalid_duration(self):
        for text, col in (("task a 5", 8), ("task a 05d", 8), ("task a 00d", 8),
                          ("task a 5D", 8), ("task a -5d", 8), ("task a +5d", 8),
                          ("task a 1.5d", 8), ("task a 1e3d", 8), ("task a 1_000d", 8),
                          ("task a d", 8), ("task a 5dd", 8), ("task a 5d,", 8),
                          ("task a 5 d", 8), ("task a NaNd", 8), ("task a 1d by 2", 14),
                          ("deadline 0x10d", 10), ("deadline inf", 10),
                          ("task a 01000000001d", 8)):    # leading zero beats too large
            with self.subTest(text=text):
                self.expect(text, "E112", 1, col)

    def test_e113_duration_too_large(self):
        for text, col in (("task a 1000000001d", 8), ("task a 1d by 1000000001d", 14),
                          ("deadline 1000000001d", 10), ("task a 9" + "9" * 4000 + "d", 8)):
            with self.subTest(text=text[:40]):
                self.expect(text, "E113", 1, col)
        self.expect_ok("task a 1000000000d by 1000000000d\ndeadline 1000000000d")

    def test_e114_syntax_error(self):
        cases = (
            ("task", 5),                       # missing name
            ("task   # comment", 5),           # one after the last non-blank character
            ("task a", 7),                     # missing duration
            ("task a\t\t", 7),
            ("task a 1d after", 16),           # missing list
            ("task a 1d after   # x", 16),
            ("task a 1d after b,", 19),        # empty last item
            ("task a 1d after b ,  ", 20),
            ("task a 1d after b,,c", 19),      # empty middle item
            ("task a 1d after ,b", 17),        # empty first item
            ("task a 1d after,b", 16),
            ("task a 1d after b c", 19),       # missing comma
            ("task a 1d by", 13),              # missing duration after by
            ("task a 1d by 2d after b", 17),   # by before after
            ("task a 1d by 2d by 3d", 17),     # two by parts
            ("task a 1d after b after c", 19),  # two after lists
            ("task a 1d extra", 11),           # extra token
            ("task a 1d AFTER b", 11),         # keywords are lowercase only
            ("task a 1d By 2d", 11),
            ("deadline", 9),
            ("deadline 5d 6d", 13),
            ("deadline 5d by 6d", 13),
        )
        for text, col in cases:
            with self.subTest(text=text):
                self.expect(text + "\n", "E114", 1, col)

    def test_e120_no_tasks(self):
        for text in (b"", b"\n", b"# only\n", b"deadline 5d\n", b"\xef\xbb\xbf", b" \t\r\n"):
            with self.subTest(text=text):
                self.expect(text, "E120", 0, 0)


class E2xxAmbiguous(ErrorCase):
    def test_e201_defined_twice(self):
        self.expect("task a 1d\ntask b 1d\n  task a 2d\n", "E201", 3, 8)
        self.expect("task a 1d\ntask a 1d\n", "E201", 2, 6)     # even if identical

    def test_e202_dependency_twice(self):
        self.expect("task a 1d\ntask b 1d after a, a\n", "E202", 2, 20)
        self.expect("task a 1d\ntask c 1d\ntask b 1d after a, c,a\n", "E202", 3, 22)

    def test_e203_unknown_dependency(self):
        self.expect("task a 1d after ghost\n", "E203", 1, 17)
        # differs only in case from a defined task: still never defined
        self.expect("task build 1d\ntask test 1d after Build\n", "E203", 2, 20)

    def test_e204_case_only_difference(self):
        self.expect("task build 1d\ntask x 1d\ntask Build 1d\n", "E204", 3, 6)
        self.expect("task ab 1d\ntask aB 1d\ntask Ab 1d\n", "E204", 2, 6)

    def test_e205_two_deadlines(self):
        self.expect("deadline 5d\ntask a 1d\n   deadline 5d\n", "E205", 3, 1)

    def test_self_dependency_is_not_an_error(self):
        r = self.expect_ok("task a 1d after a\n")
        self.assertEqual(r.code, 1)
        self.assertEqual(r.answer["cycle"], ["a"])


class Limits(ErrorCase):
    """Full-size limit tests are in test_limits.py; here the limits are
    lowered to check counting and precedence quickly."""

    def test_e105_counts_task_statements(self):
        with mock.patch.object(model, "MAX_TASKS", 3):
            self.expect_ok("task a 0d\ntask b 0d\ntask c 0d\n")
            self.expect("task a 0d\ntask b 0d\ntask c 0d\ntask d 0d\n", "E105", 0, 0)
            # duplicates count: E105 is reported before E201
            self.expect("task a 0d\ntask a 0d\ntask a 0d\ntask a 0d\n", "E105", 0, 0)

    def test_e106_counts_entries_as_written(self):
        with mock.patch.object(model, "MAX_DEPS", 3):
            self.expect_ok("task a 0d\ntask b 0d after a\ntask c 0d after a, b\n")
            self.expect("task a 0d\ntask b 0d after a\ntask c 0d after a, b\n"
                        "task d 0d after a\n", "E106", 0, 0)
            # duplicates included, and E106 is reported before E202/E203
            self.expect("task a 0d after x, x, x, x\n", "E106", 0, 0)

    def test_e105_before_e106(self):
        with mock.patch.object(model, "MAX_TASKS", 1), mock.patch.object(model, "MAX_DEPS", 0):
            self.expect("task a 0d after b\ntask b 0d\n", "E105", 0, 0)


class Precedence(ErrorCase):
    """SPEC 1.5: E104, then line errors in file order, then E105, E106, E120,
    then E2xx in file order."""

    def test_line_error_beats_whole_file_errors(self):
        self.expect("# nothing\ntusk\n", "E110", 2, 1)           # not E120
        with mock.patch.object(model, "MAX_TASKS", 1):
            self.expect("task a 0d\ntask b 0d\ntask c 05d\n", "E112", 3, 8)

    def test_line_error_beats_ambiguity(self):
        self.expect("task a 1d after ghost\ntask a 1d\ntask b 1x\n", "E112", 3, 8)

    def test_e120_beats_e205(self):
        self.expect("deadline 1d\ndeadline 2d\n", "E120", 0, 0)

    def test_e2xx_in_file_order(self):
        self.expect("task a 1d after ghost\ntask a 1d\n", "E203", 1, 17)
        self.expect("task a 1d\ntask a 1d\ntask b 1d after ghost\n", "E201", 2, 6)
        self.expect("deadline 1d\ntask b 1d after b, b, ghost\ndeadline 2d\n", "E202", 2, 20)
        self.expect("deadline 1d\ntask b 1d after ghost, b, b\ndeadline 2d\n", "E203", 2, 17)
        self.expect("task a 0d\ndeadline 1d\ndeadline 1d\ntask A 0d\n", "E205", 3, 1)

    def test_first_line_error_wins(self):
        self.expect("task a 1d\ntask b\ntask c 1x\n", "E114", 2, 7)


class CommandLine(unittest.TestCase):
    """SPEC section 2."""

    def test_exit_codes(self):
        self.assertEqual(run([os.path.join(EXAMPLES, "release.plan")]).code, 0)
        self.assertEqual(run(["solve", os.path.join(EXAMPLES, "late.plan")]).code, 1)
        self.assertEqual(run(["solve", os.path.join(EXAMPLES, "loop.plan")]).code, 1)
        self.assertEqual(run(["-"], b"task a 1x").code, 2)

    def test_usage_errors_exit_3(self):
        with tempfile.TemporaryDirectory() as d:
            for argv in ([], ["solve"], ["solve", "a", "b"], ["check"], ["check", "a"],
                         ["check", "a", "b", "c"], ["--frobnicate"], ["a", "b"],
                         [os.path.join(d, "missing.plan")], ["solve", d],
                         ["solve", "bad\x00name"]):
                with self.subTest(argv=argv):
                    r = run(argv)
                    self.assertEqual(r.code, 3)
                    self.assertEqual(r.out, b"")
                    self.assertNotIn("Traceback", r.err)

    def test_check_answer_that_is_not_json_is_a_usage_error(self):
        p = os.path.join(EXAMPLES, "release.plan")
        self.assertEqual(run(["check", p, p]).code, 3)

    def test_a_bad_answer_file_gets_one_line_not_the_usage_text(self):
        # the arguments were right, so the usage text would only hide the reason
        p = os.path.join(EXAMPLES, "release.plan")
        r = run(["check", p, p])
        self.assertEqual(r.err.count("\n"), 1, r.err)
        self.assertTrue(r.err.startswith("dagproof: answer is not valid JSON"), r.err)
        self.assertNotIn("usage:", r.err)
        self.assertIn("usage:", run(["check", p]).err)       # a wrong call still shows it

    def test_help_is_the_usage_text_on_stdout_exit_0(self):
        for flag in ("--help", "-h"):
            r = run([flag])
            self.assertEqual((r.code, r.err), (0, ""))
            self.assertTrue(r.out.startswith(b"usage: python -m dagproof solve"), r.out)

    def test_check_usage_errors_have_the_same_shape_as_solve(self):
        # outside test run 1: check printed "usage error: ..." without the usage text
        # and raw OS text such as "[Errno 2] No such file or directory"
        plan = os.path.join(EXAMPLES, "release.plan")
        with tempfile.TemporaryDirectory() as d:
            missing = os.path.join(d, "missing.json")
            for argv in (["solve", os.path.join(d, "missing.plan")],
                         ["check", os.path.join(d, "missing.plan"), plan],
                         ["check", plan, missing],
                         ["check", plan, d],
                         ["check", d, plan],
                         ["check", "-", "-"]):
                with self.subTest(argv=argv):
                    r = run(argv)
                    self.assertEqual(r.code, 3)
                    self.assertTrue(r.err.startswith("dagproof: "), r.err)
                    self.assertIn("usage: python -m dagproof", r.err)
                    self.assertNotIn("Errno", r.err)
                    self.assertNotIn("usage error", r.err)

    def test_unreadable_paths_have_one_message_in_solve_and_check(self):
        # outside test run 2, D4: a directory gave "PermissionError" in solve and
        # "IsADirectoryError" in check. Now one human message in both.
        plan = os.path.join(EXAMPLES, "release.plan")
        with tempfile.TemporaryDirectory() as d:
            missing = os.path.join(d, "missing.plan")
            cases = [(["solve", d], d, "is a directory"),
                     ([d], d, "is a directory"),
                     (["check", d, plan], d, "is a directory"),
                     (["check", plan, d], d, "is a directory"),
                     (["solve", missing], missing, "file not found"),
                     (["check", missing, plan], missing, "file not found"),
                     (["check", plan, missing], missing, "file not found")]
            for argv, path, reason in cases:
                with self.subTest(argv=argv):
                    r = run(argv)
                    self.assertEqual(r.code, 3)
                    first = r.err.splitlines()[0]
                    self.assertEqual(first, "dagproof: cannot read %s: %s" % (path, reason))
                    self.assertNotRegex(r.err, r"[A-Z][a-z]+Error")

    def test_help(self):
        r = run(["--help"])
        self.assertEqual(r.code, 0)
        self.assertIn(b"usage", r.out)

    def test_error_line_shape(self):
        r = run(["-"], b"task a 1d\ntask b 1d after a, a\n")
        self.assertEqual(r.err.count("\n"), 1)
        self.assertRegex(r.err, r"^-:2:20: E202 \S")

    def test_every_code_is_in_the_table(self):
        spec_codes = {"E100", "E101", "E102", "E103", "E104", "E105", "E106", "E107",
                      "E110", "E111", "E112", "E113", "E114", "E120",
                      "E201", "E202", "E203", "E204", "E205", "E900"}
        self.assertEqual(set(errors.CODES), spec_codes)


class InternalError(unittest.TestCase):
    """E900: any unexpected failure is reported without a traceback, exit 2."""

    def test_e900_on_unexpected_exceptions(self):
        for exc in (RuntimeError("boom"), MemoryError(), RecursionError(), KeyError("x"),
                    ZeroDivisionError()):
            with self.subTest(exc=type(exc).__name__):
                with mock.patch("dagproof.solve.solve", side_effect=exc):
                    r = run(["-"], b"task a 1d\n")
                self.assertEqual(r.code, 2)
                self.assertEqual(r.error, ("E900", 0, 0))
                self.assertNotIn("Traceback", r.err)
                self.assertEqual(r.out, b"")


if __name__ == "__main__":
    unittest.main()
