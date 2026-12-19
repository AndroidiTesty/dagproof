"""Error messages say what is right (Vojta, second floor, round 1).

A user who writes `2h` or `"deploy prod"` (the first thing a model writes in
a plan) got E112 or E111 with no word on the correct form. Every code whose
message alone does not say how to fix the line now ends with a hint after
"; ". These tests check, for every such code, that `solve` and `check` print
the hint, that both print the same one, and that the code, line, column and
exit code stay what they were (SPEC 3: only the message text may change).
"""

import difflib
import os
import random
import sys
import tempfile
import time
import unittest

from dagproof import check_reader, errors
from tests.helpers import ROOT, SLOW, run, solve_bytes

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

# Every E114 case SPEC 3 names (missing token, extra token, empty item in the
# after list, `by` before `after`), in each statement.
E114_LINES = (
    b"task a 1d afer b\n", b"task a 1d After b\n", b"task a 1d x\n", b"task a 1d by 2d x\n",
    b"task a 1d after\n", b"task a 1d after b,\n", b"task a 1d after ,b\n",
    b"task b 1d\ntask a 1d after b,,c\n", b"task b 1d\ntask a 1d after b x\n",
    b"task b 1d\ntask a 1d by 2d after b\n", b"task b 1d\ntask a 1d after b by\n",
    b"task a 1d by\n", b"task b 1d\ntask a 1d after b by 2d by 3d\n",
    b"task a\n", b"task\n", b"deadline\n", b"deadline 2d x\n",
)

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

    def test_e112_spaced_name_example_never_shows_a_bad_duration(self):
        # v1.4: `05d` (leading zero) and `2000000000d` (over the limit) are
        # wrong themselves, so the example names the joined name only
        for word in (b"05d", b"00d", b"2000000000d"):
            with self.subTest(word=word):
                first = self.same_line(b"task deploy prod " + word + b"\n", "E112", 1, 13)
                self.assertTrue(first.endswith("e.g. deploy_prod"), first)
                self.assertNotIn(word.decode(), first.split("e.g.", 1)[1])
        for word in (b"0d", b"1000000000d"):
            with self.subTest(word=word):
                first = self.same_line(b"task deploy prod " + word + b"\n", "E112", 1, 13)
                self.assertTrue(first.endswith("e.g. deploy_prod " + word.decode()), first)

    def test_e114_solve_and_check_print_the_same_message(self):
        # v1.4: check printed `E114 extra token 'afer'`, solve `E114 syntax
        # error: extra token 'afer'`; now both use the solver's words
        for data in E114_LINES:
            with self.subTest(data=data):
                firsts = [r.err.splitlines()[0].split(": ", 1)[1]
                          for r in (solve_bytes(data), check_bytes(data))]
                self.assertTrue(firsts[0].startswith("E114 syntax error: "), firsts[0])
                self.assertEqual(firsts[0], firsts[1])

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


def look_alike_names(n, seed=1):
    """n distinct 64-character names over the letters a and b: difflib's
    quick bounds pass for nearly all of them, so its full ratio, the slow
    part, would run on every one (finding 1 of A148 floor 1, round 3)."""
    rnd = random.Random(seed)
    names = set()
    while len(names) < n:
        names.add("".join(rnd.choice("ab") for _ in range(64)))
    return sorted(names)


TRACED = sys.gettrace() is not None or os.environ.get("DAGPROOF_COVERAGE_RUN") == "1"


class SuggestionSpeed(unittest.TestCase):
    """A typo on a plan of 9 999 look-alike names: solve and check took about
    3 s before v1.4 (difflib's full ratio on every name), now about 0.2 s."""

    LIMIT = 1.0     # seconds per run; the measured time is ~0.2 s, v1.3 ~3 s

    def test_typo_among_9999_look_alike_names_is_fast_and_suggested(self):
        names = look_alike_names(9998)
        typo = names[5][:63] + "c"
        data = ("".join("task %s 1d\n" % x for x in names)
                + "task zz 1d after %s\n" % typo).encode()
        for name, cmd in (("solve", solve_bytes), ("check", check_bytes)):
            with self.subTest(cmd=name):
                t0 = time.perf_counter()
                r = cmd(data)
                took = time.perf_counter() - t0
                self.assertEqual(r.error, ("E203", 9999, 18), name)
                self.assertIn("(did you mean %r?)" % names[5], r.err.splitlines()[0])
                if not TRACED:      # tools/line_coverage.py makes every line ~10x slower
                    self.assertLess(took, self.LIMIT, "%s took %.2f s" % (name, took))

    def test_both_readers_suggest_the_same_on_big_name_sets(self):
        rnd = random.Random(7)
        sets = [look_alike_names(500, seed=2),
                ["service_component_module_%05d" % i for i in range(3000)],
                ["n%d" % i for i in range(150)]]
        for names in sets:
            for _ in range(6):
                w = list(rnd.choice(names))
                w[rnd.randrange(len(w))] = rnd.choice("abcxyz_09")
                w = "".join(w)
                with self.subTest(word=w):
                    self.assertEqual(errors.did_you_mean(w, names),
                                     check_reader._suggest(w, names))

    @unittest.skipUnless(SLOW, "about 3 s (difflib over all names); set DAGPROOF_SLOW=1")
    def test_shortlist_finds_what_full_difflib_finds_for_one_typo(self):
        # one changed, dropped or added character: the shortlist keeps the
        # name difflib over all names would pick
        rnd = random.Random(11)
        names = ["service_component_module_%05d" % i for i in range(2000)] + \
            look_alike_names(300, seed=3)
        for _ in range(60):
            src = rnd.choice(names)
            i = rnd.randrange(len(src))
            op = rnd.randrange(3 if len(src) < 64 else 2)   # names have at most 64 characters
            w = (src[:i] + "q" + src[i + 1:], src[:i] + src[i + 1:], src[:i] + "q" + src[i:])[op]
            full = difflib.get_close_matches(w, names, n=1, cutoff=0.75)
            want = " (did you mean %r?)" % full[0] if full and full[0] != w else ""
            with self.subTest(word=w):
                self.assertEqual(errors.did_you_mean(w, names), want)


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
