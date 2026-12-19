"""Error messages say what is right (Vojta, second floor, round 1).

A user who writes `2h` or `"deploy prod"` (the first thing a model writes in
a plan) got E112 or E111 with no word on the correct form. Every code whose
message alone does not say how to fix the line now ends with a hint after
"; ". These tests check, for every such code, that `solve` and `check` print
the hint, that both print the same one, and that the code, line, column and
exit code stay what they were (SPEC 3: only the message text may change).
"""

import os
import tempfile
import unittest

from dagproof import check_reader, errors
from tests.helpers import ROOT, run, solve_bytes

# One plan per hinted code, with the position SPEC 1.5 gives it.
CASES = {
    "E100": (b"task a 1d # \x80\n", 1, 13),
    "E101": (b"task a 1d\x00\n", 1, 10),
    "E102": (b"task a\r 1d\n", 1, 7),
    "E107": (b"task a 1d\n\xef\xbb\xbftask b 1d\n", 2, 1),
    "E110": (b"Task a 1d\n", 1, 1),
    "E111": (b'task "deploy prod" 2d\n', 1, 6),
    "E112": (b"task a 2h\n", 1, 8),
    "E114": (b"task a 1d after\n", 1, 16),
    "E120": (b"# only a comment\n", 0, 0),
    "E201": (b"task a 1d\ntask a 2d\n", 2, 6),
    "E202": (b"task b 1d\ntask a 1d after b, b\n", 2, 20),
    "E203": (b"task a 1d after x\n", 1, 17),
    "E204": (b"task Build 1d\ntask build 1d\n", 2, 6),
    "E205": (b"deadline 1d\ntask a 1d\ndeadline 2d\n", 3, 1),
}

# Codes whose message already states the limit: no hint.
NO_HINT = {
    "E103": b"task a 1d #" + b"x" * 4100 + b"\n",
    "E113": b"task a 1000000001d\n",
}


def check_bytes(data):
    """Run `check` on a plan from standard input; the answer is never read
    because the plan is broken, but it must exist."""
    with tempfile.TemporaryDirectory() as tmp:
        ans = os.path.join(tmp, "answer.json")
        with open(ans, "wb") as f:
            f.write(b"{}")
        return run(["check", "-", ans], data)


class Hints(unittest.TestCase):
    def test_both_readers_have_the_same_hints(self):
        self.assertEqual(errors.HINTS, check_reader.HINTS)

    def test_every_hinted_code_has_a_case(self):
        self.assertEqual(set(CASES), set(errors.HINTS))
        self.assertTrue(set(errors.HINTS) <= set(errors.CODES))

    def test_hints_are_one_short_line(self):
        for code, hint in errors.HINTS.items():
            with self.subTest(code=code):
                self.assertNotIn("\n", hint)
                self.assertLessEqual(len(hint), 120)

    def test_e112_hours_says_whole_days(self):
        r = solve_bytes(b"task a 2h\n")
        self.assertEqual((r.code, r.error), (2, ("E112", 1, 8)))
        first = r.err.splitlines()[0]
        self.assertTrue(first.endswith(": E112 invalid duration: '2h'; durations are "
                                       "whole days, e.g. 2d (no hours, weeks, fractions "
                                       "or leading zeros)"), first)

    def test_e112_other_wrong_durations_get_the_same_hint(self):
        for word in ("2w", "1.5d", "05d", "-1d", "2"):
            with self.subTest(word=word):
                r = solve_bytes(b"task a " + word.encode() + b"\n")
                self.assertEqual(r.error, ("E112", 1, 8))
                self.assertIn("whole days, e.g. 2d", r.err)

    def test_e111_name_with_space_lists_the_allowed_characters(self):
        r = solve_bytes(b'task "deploy prod" 2d\n')
        self.assertEqual((r.code, r.error), (2, ("E111", 1, 6)))
        self.assertIn("""E111 invalid name: '"deploy'; names use only A-Z a-z 0-9 _ -""", r.err)
        self.assertIn("""E111 invalid name: '"deploy'; names use""", check_bytes(b'task "deploy prod" 2d\n').err)
        self.assertIn("e.g. deploy_prod", r.err)

    # v1.3 (first floor k2, findings 1, 6, 7; second floor k2, 1): the hint on
    # the input a person or a model really writes, unquoted, and the same
    # message from solve and check; code, line and column as before
    def same_line(self, data, code, line, col):
        firsts = []
        for name, r in (("solve", solve_bytes(data)), ("check", check_bytes(data))):
            self.assertEqual((r.code, r.error), (2, (code, line, col)), "%s: %s" % (name, r.err))
            self.assertNotIn("Traceback", r.err)
            firsts.append(r.err.splitlines()[0])
        self.assertEqual(firsts[0], firsts[1])
        return firsts[0]

    def test_e112_name_with_a_space_unquoted_says_name(self):
        first = self.same_line(b"task deploy prod 2d\n", "E112", 1, 13)
        self.assertTrue(first.endswith(": E112 invalid duration: 'prod'; a name cannot contain "
                                       "spaces: names use only A-Z a-z 0-9 _ -, e.g. deploy_prod 2d"),
                        first)

    def test_e112_name_with_spaces_and_an_after_list(self):
        first = self.same_line(b"task build 1d\ntask Deploy to prod 1d after build\n",
                               "E112", 2, 13)
        self.assertIn("a name cannot contain spaces", first)
        self.assertIn("e.g. Deploy_to_prod 1d", first)

    def test_e112_without_a_duration_after_it_keeps_the_days_hint(self):
        for data in (b"task a 2h\n", b"task a prod\n", b"task a prod after b\n",
                     b"task a b c\n", b"task a after 2d\n"):
            with self.subTest(data=data):
                first = self.same_line(data, "E112", 1, 8)
                self.assertTrue(first.endswith("; " + errors.HINTS["E112"]), first)

    def test_e110_homoglyph_names_the_foreign_character(self):
        with open(os.path.join(ROOT, "tests", "hostile", "homoglyph_keyword.plan"), "rb") as f:
            data = f.read()
        first = self.same_line(data, "E110", 1, 1)
        self.assertIn("'t\u0430sk' (U+0430 CYRILLIC SMALL LETTER A at column 2)", first)
        self.assertIn("(did you mean 'task'?)", first)

    def test_e111_homoglyph_in_a_name(self):
        first = self.same_line("task b\u0443ild 1d\n".encode("utf-8"), "E111", 1, 6)
        self.assertIn("(U+0443 CYRILLIC SMALL LETTER U at column 7)", first)

    def test_ascii_words_get_no_character_note(self):
        first = self.same_line(b"tsak a 1d\n", "E110", 1, 1)
        self.assertNotIn("U+", first)
        self.assertIn("(did you mean 'task'?)", first)

    def test_e203_typo_suggests_the_defined_name(self):
        with open(os.path.join(ROOT, "examples", "typo.plan"), "rb") as f:
            data = f.read()
        first = self.same_line(data, "E203", 5, 20)
        self.assertIn("never defined: 'biuld' (did you mean 'build'?); ", first)

    def test_e203_case_suggestion_and_no_suggestion(self):
        first = self.same_line(b"task build 1d\ntask t 1d after Build\n", "E203", 2, 17)
        self.assertIn("(did you mean 'build'?)", first)
        first = self.same_line(b"task build 1d\ntask t 1d after zzz\n", "E203", 2, 17)
        self.assertNotIn("did you mean", first)

    def test_e203_no_difflib_over_a_huge_plan(self):
        # over errors.MAX_SUGGEST_NAMES defined names the suggestion is skipped
        n = errors.MAX_SUGGEST_NAMES + 1
        data = b"".join(b"task t%d 1d\n" % i for i in range(n)) + b"task x 1d after t0x\n"
        first = self.same_line(data, "E203", n + 1, 17)
        self.assertNotIn("did you mean", first)

    def test_e114_keyword_typo_suggests_after(self):
        for data, col in ((b"task b 1d\ntask a 1d afer b\n", 11),
                          (b"task b 1d\ntask a 1d AFTER b\n", 11)):
            with self.subTest(data=data):
                for r in (solve_bytes(data), check_bytes(data)):
                    self.assertEqual(r.error, ("E114", 2, col))
                    self.assertIn("(did you mean 'after'?)", r.err)

    def test_limit_codes_have_no_hint(self):
        for code, data in NO_HINT.items():
            with self.subTest(code=code):
                for r in (solve_bytes(data), check_bytes(data)):
                    self.assertEqual(r.error[0], code)
                    self.assertNotIn(";", r.err.splitlines()[0].split(code, 1)[1])


def _make(code, data, line, col):
    hint = errors.HINTS[code]

    def test(self):
        s = solve_bytes(data)
        c = check_bytes(data)
        for name, r in (("solve", s), ("check", c)):
            self.assertEqual(r.code, 2, "%s: %s" % (name, r.err))
            self.assertEqual(r.error, (code, line, col), name)
            first = r.err.splitlines()[0]
            self.assertTrue(first.endswith("; " + hint), "%s: %r" % (name, first))
            self.assertNotIn("Traceback", r.err)
    test.__name__ = "test_%s_message_ends_with_hint" % code.lower()
    return test


for _code, (_data, _line, _col) in CASES.items():
    _t = _make(_code, _data, _line, _col)
    setattr(Hints, _t.__name__, _t)


if __name__ == "__main__":
    unittest.main()
