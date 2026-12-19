"""The file itself (SPEC 1.3), limits on text (1.4) and tokens (1.1, 1.5).

Every fixture in tests/hostile/ is raw bytes (git keeps them byte-exact,
see .gitattributes). Each test first asserts that the bytes really contain
the edge it is named after, then asserts exit code, error code, line and
column. Message text is never compared.
"""

import os
import random
import unittest

from dagproof import reader
from dagproof.errors import PlanError
from tests.helpers import HOSTILE, run, solve_bytes
from tests.verifier import parse_simple, verify

BOM = b"\xef\xbb\xbf"

# fixture -> ("ok", makespan) or (code, line, col)
EXPECTED = {
    "bom.plan": ("ok", 1),
    "bom_crlf.plan": ("ok", 5),
    "crlf.plan": ("ok", 3),
    "mixed_eol.plan": ("ok", 3),
    "no_final_newline.plan": ("ok", 3),
    "tabs_indent.plan": ("ok", 1),
    "keywords_as_names.plan": ("ok", 6),
    "line_4096_chars.plan": ("ok", 1),
    "line_4096_multibyte.plan": ("ok", 1),
    "empty.plan": ("E120", 0, 0),
    "only_comments.plan": ("E120", 0, 0),
    "blank_lines.plan": ("E120", 0, 0),
    "bom_only.plan": ("E120", 0, 0),
    "bom_twice.plan": ("E107", 1, 1),
    "bom_line2.plan": ("E107", 2, 1),
    "bom_in_comment.plan": ("E107", 1, 14),
    "lone_cr.plan": ("E102", 1, 10),
    "cr_at_eof.plan": ("E102", 1, 10),
    "cr_cr_lf.plan": ("E102", 1, 10),
    "nul_byte.plan": ("E101", 2, 7),
    "nul_in_comment.plan": ("E101", 1, 13),
    "utf8_truncated.plan": ("E100", 1, 16),
    "utf8_bad_after_multibyte.plan": ("E100", 1, 13),
    "utf16_le_bom.plan": ("E100", 1, 1),
    "utf8_overlong.plan": ("E100", 1, 13),
    "utf8_surrogate.plan": ("E100", 1, 3),
    "binary_png_header.plan": ("E100", 1, 1),
    "line_4097_chars.plan": ("E103", 2, 4097),
    "line_4097_multibyte.plan": ("E103", 1, 4097),
    "homoglyph_keyword.plan": ("E110", 1, 1),
    "nbsp_separator.plan": ("E110", 1, 1),
    "uppercase_keyword.plan": ("E110", 1, 1),
    "rtl_override_name.plan": ("E111", 1, 6),
    "fullwidth_digit.plan": ("E112", 1, 8),
    "arabic_digit.plan": ("E112", 1, 8),
    "line_separator_u2028.plan": ("E112", 1, 8),
}


def fixture(name):
    with open(os.path.join(HOSTILE, name), "rb") as f:
        return f.read()


class FixturesAreWhatTheyClaim(unittest.TestCase):
    """The bytes on disk really contain the edge case (guards against an
    editor or git silently normalising them)."""

    def test_every_fixture_has_an_expectation(self):
        self.assertEqual(sorted(os.listdir(HOSTILE)), sorted(EXPECTED))

    def test_bom_fixtures_start_with_bom(self):
        for name in ("bom.plan", "bom_crlf.plan", "bom_only.plan", "bom_twice.plan"):
            self.assertTrue(fixture(name).startswith(BOM), name)
        self.assertTrue(fixture("bom_twice.plan").startswith(BOM + BOM))
        self.assertFalse(fixture("bom_line2.plan").startswith(BOM))
        self.assertIn(b"\n" + BOM, fixture("bom_line2.plan"))

    def test_crlf_fixtures_contain_crlf(self):
        self.assertEqual(fixture("crlf.plan").count(b"\r\n"), 2)
        self.assertEqual(fixture("crlf.plan").count(b"\n"), 2)
        self.assertIn(b"\r\n", fixture("bom_crlf.plan"))
        mixed = fixture("mixed_eol.plan")
        self.assertEqual(mixed.count(b"\r\n"), 2)
        self.assertEqual(mixed.count(b"\n"), 3)       # one bare LF

    def test_lone_cr_fixtures(self):
        self.assertIn(b"\rt", fixture("lone_cr.plan"))
        self.assertTrue(fixture("cr_at_eof.plan").endswith(b"\r"))
        self.assertIn(b"\r\r\n", fixture("cr_cr_lf.plan"))

    def test_other_raw_bytes(self):
        self.assertIn(b"\x00", fixture("nul_byte.plan"))
        self.assertIn(b"\x00", fixture("nul_in_comment.plan"))
        self.assertEqual(fixture("empty.plan"), b"")
        self.assertFalse(fixture("no_final_newline.plan").endswith(b"\n"))
        self.assertIn(b"\t", fixture("tabs_indent.plan"))
        self.assertTrue(fixture("utf16_le_bom.plan").startswith(b"\xff\xfe"))
        self.assertIn(b"\xc0\xaf", fixture("utf8_overlong.plan"))
        self.assertIn(b"\xed\xa0\x80", fixture("utf8_surrogate.plan"))

    def test_line_length_fixtures_are_measured_in_characters(self):
        for name, chars in (("line_4096_chars.plan", 4096), ("line_4097_chars.plan", 4097),
                            ("line_4096_multibyte.plan", 4096),
                            ("line_4097_multibyte.plan", 4097)):
            lines = fixture(name).decode("utf-8").split("\n")
            self.assertEqual(max(len(l) for l in lines), chars, name)
        # the multibyte one is far over 4096 bytes but exactly 4096 characters
        first = fixture("line_4096_multibyte.plan").split(b"\n")[0]
        self.assertGreater(len(first), 8000)


class FixtureResults(unittest.TestCase):
    def test_each_fixture(self):
        for name, exp in EXPECTED.items():
            with self.subTest(fixture=name):
                path = os.path.join(HOSTILE, name)
                r = run(["solve", path])
                self.assertNotIn("Traceback", r.err)
                if exp[0] == "ok":
                    self.assertEqual(r.code, 0, r.err)
                    self.assertEqual(r.answer["makespan"], exp[1])
                    text = fixture(name).decode("utf-8").lstrip("﻿")
                    verify(parse_simple(text), r.answer)
                else:
                    self.assertEqual(r.code, 2)
                    self.assertEqual(r.out, b"")
                    self.assertEqual(r.error, exp)
                    self.assertTrue(r.err.startswith(path + ":"))

    def test_same_answer_from_stdin_and_file(self):
        for name in EXPECTED:
            with self.subTest(fixture=name):
                a = run([os.path.join(HOSTILE, name)])
                b = run(["-"], fixture(name))
                self.assertEqual((a.code, a.out), (b.code, b.out))
                if a.code == 2:
                    self.assertEqual(a.error, b.error)


class FileLevel(unittest.TestCase):
    def expect(self, data, code, line, col):
        r = solve_bytes(data)
        self.assertEqual(r.code, 2, r.err)
        self.assertEqual(r.error, (code, line, col))

    def test_line_endings_do_not_change_the_answer(self):
        lf = b"deadline 9d\ntask a 2d\ntask b 3d after a by 5d\n"
        base = solve_bytes(lf)
        self.assertEqual(base.code, 0)
        for variant in (lf.replace(b"\n", b"\r\n"), lf.rstrip(b"\n"),
                        BOM + lf, BOM + lf.replace(b"\n", b"\r\n"),
                        b"\n\n" + lf + b"\n\n", lf.replace(b"\n", b"\n# c\r\n")):
            with self.subTest(variant=variant):
                self.assertEqual(solve_bytes(variant).out, base.out)

    def test_bom_column_counting(self):
        # columns count characters after the BOM is removed
        self.expect(BOM + b"task a 5x\n", "E112", 1, 8)
        self.expect(b"task a 5x\n", "E112", 1, 8)

    def test_columns_count_characters_not_bytes(self):
        self.expect("# ěščř\ntask a 1d # ž\x00\n".encode(), "E101", 2, 14)
        self.expect("# 𝔘 \x00\n".encode(), "E101", 1, 5)   # 4-byte UTF-8 char is one column

    def test_cr_before_crlf_and_crlf_at_eof(self):
        self.expect(b"task a 1d\r\r\n", "E102", 1, 10)
        self.assertEqual(solve_bytes(b"task a 1d\r\n").code, 0)

    def test_lone_cr_in_the_middle_of_a_comment(self):
        self.expect(b"task a 1d # x\ry\n", "E102", 1, 14)

    def test_text_error_wins_over_syntax_error_on_the_same_line(self):
        # E110 would be at column 1, but the line is not valid text (stavba Q1)
        self.expect(b"tusk\x00\n", "E101", 1, 5)
        self.expect(b"tusk \xff\n", "E100", 1, 6)

    def test_line_errors_in_file_order(self):
        self.expect(b"tusk a 1d\ntask b\x00 1d\n", "E110", 1, 1)
        self.expect(b"task a 1d\x00\ntusk b 1d\n", "E101", 1, 10)
        self.expect(b"task a 1d\ntask b 1d\n#" + b"x" * 5000 + b"\x00\n", "E103", 3, 4097)
        self.expect(b"#" + b"x" * 5000 + b"\ntask \x00\n", "E103", 1, 4097)

    def test_leftmost_text_error_within_a_line(self):
        self.expect(b"# \x00 \r x\n", "E101", 1, 3)
        self.expect(b"# \r \x00 x\n", "E102", 1, 3)
        self.expect(b"# " + BOM + b"\xff\n", "E107", 1, 3)
        self.expect(b"# x" * 2000 + b"\x00\n", "E103", 1, 4097)

    def test_invalid_utf8_after_long_valid_prefix(self):
        self.expect(b"#" + b"x" * 5000 + b"\xff\n", "E103", 1, 4097)
        self.expect(b"#" + b"x" * 100 + b"\xff\n", "E100", 1, 102)

    def test_e104_size_limit_is_on_bytes_and_checked_first(self):
        limit = 16 * 1024 * 1024
        line = b"#" + b"x" * 1022 + b"\n"                    # 1024 bytes
        exactly = line * (limit // 1024)
        self.assertEqual(len(exactly), limit)
        self.expect(exactly, "E120", 0, 0)                   # read in full, no tasks
        self.expect(exactly + b"x", "E104", 0, 0)
        # checked before any decoding: a NUL on line 1 does not win
        self.expect(b"\x00" + exactly, "E104", 0, 0)

    def test_e104_from_a_file_path(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "big.plan")
            with open(path, "wb") as f:
                f.write(b"\xff" * (16 * 1024 * 1024 + 1))
            r = run([path])
            self.assertEqual((r.code, r.error), (2, ("E104", 0, 0)))


class Tokens(unittest.TestCase):
    def parse(self, line):
        return reader.parse_line(line, 1)

    def test_names(self):
        for ok in ("a", "_", "A_b-9", "x" * 64, "task", "after", "by", "deadline", "Task"):
            with self.subTest(name=ok):
                self.assertEqual(self.parse("task %s 1d" % ok).name, ok)

    def test_durations(self):
        for text, value in (("0d", 0), ("5d", 5), ("120d", 120), ("1000000000d", 1000000000)):
            with self.subTest(d=text):
                self.assertEqual(self.parse("task a " + text).duration, value)

    def test_separators_and_comments(self):
        st = self.parse(" \t task\t \ta 3d after b ,c\t,  d by 9d \t# after x")
        self.assertEqual(st.name, "a")
        self.assertEqual([d for d, _ in st.deps], ["b", "c", "d"])
        self.assertEqual([c for _, c in st.deps], [22, 25, 30])
        self.assertEqual(st.by, 9)
        self.assertIsNone(self.parse("   \t # only a comment"))
        self.assertIsNone(self.parse(""))
        self.assertEqual(self.parse("task a 1d#c").duration, 1)

    def test_by_after_a_name_starts_the_by_part(self):
        st = self.parse("task a 1d after b by 4d")
        self.assertEqual(([d for d, _ in st.deps], st.by), (["b"], 4))
        st = self.parse("task a 1d after by")          # right after `after`: a name
        self.assertEqual(([d for d, _ in st.deps], st.by), (["by"], None))
        st = self.parse("task a 1d after x, by by 2d")  # right after a comma: a name
        self.assertEqual(([d for d, _ in st.deps], st.by), (["x", "by"], 2))


class FastPathAgreesWithScanner(unittest.TestCase):
    """reader.parse_line has a regex fast path; the character scanner is the
    reference. On random lines built from tricky tokens both must give the
    same statement or the same (code, column)."""

    TOKENS = ["task", "deadline", "after", "by", ",", " , ", "a", "b", "by", "B_1",
              "x-y", "1d", "0d", "05d", "1000000000d", "1000000001d", "99999999999d",
              "d", "5", "-1d", "a" * 64, "a" * 65, "#c", "é", " ", "task,a", "after,"]

    def outcome(self, line, fast):
        try:
            st = reader.parse_line(line, 7, fast=fast)
        except PlanError as e:
            return ("error", e.code, e.line, e.col)
        if st is None:
            return None
        if isinstance(st, reader.Deadline):
            return ("deadline", st.line, st.col, st.value)
        return ("task", st.line, st.kwcol, st.name, st.col, st.duration, st.by, st.deps)

    def test_random_lines(self):
        rng = random.Random(2026)
        seps = [" ", "  ", "\t", " \t ", ""]
        accepted = 0
        names = ["a", "b", "by", "after", "task", "X-1", "_", "a" * 64]
        durs = ["0d", "7d", "1000000000d"]
        for _ in range(6000):
            if rng.random() < 0.6:
                # a well-formed task line, then maybe one token replaced
                toks = ["task", rng.choice(names), rng.choice(durs)]
                if rng.random() < 0.6:
                    toks.append("after")
                    for k in range(rng.randint(1, 3)):
                        if k:
                            toks.append(",")
                        toks.append(rng.choice(names))
                if rng.random() < 0.5:
                    toks += ["by", rng.choice(durs)]
                if rng.random() < 0.4:
                    toks[rng.randrange(len(toks))] = rng.choice(self.TOKENS)
            else:
                toks = [rng.choice(self.TOKENS) for _ in range(rng.randint(0, 9))]
            line = rng.choice(["", " ", "\t"]) + toks[0] if toks else ""
            for t in toks[1:]:
                # tokens need a separator, except around commas
                line += rng.choice(seps if (t == "," or line.endswith(",")) else seps[:4]) + t
            line += rng.choice(["", " ", "\t", " # x"])
            fast = self.outcome(line, True)
            self.assertEqual(fast, self.outcome(line, False), repr(line))
            accepted += fast is not None and fast[0] == "task"
        self.assertGreater(accepted, 1500)     # the generator does reach valid lines



class OneSourceForLimits(unittest.TestCase):
    """Code-quality findings of A148 patro 1 (finding 3): no dead constant,
    every limit written once, E103 without a repeated detail."""

    def test_no_dead_separators_constant(self):
        self.assertFalse(hasattr(reader, "SEPARATORS"))

    def test_over_limit_error_takes_the_limits_from_the_caller(self):
        import inspect
        params = inspect.signature(reader.over_limit_error).parameters
        self.assertTrue(all(params[k].default is inspect.Parameter.empty
                            for k in ("max_tasks", "max_deps")))

    def test_numbers_upto_matches_exactly_0_to_n(self):
        import re
        for n in (1, 5, 9, 10, 19, 100, 305, 999, 1000, 4096, 10 ** 9):
            rx = re.compile(reader._numbers_upto(n))
            values = set(range(0, min(n, 1200) + 20)) | {n - 1, n, n + 1, 10 * n, n + 10 ** 9}
            for k in sorted(values):
                self.assertEqual(bool(rx.fullmatch(str(k))), k <= n, (n, k))
            self.assertIsNone(rx.fullmatch("0" + str(n)), n)
            self.assertIsNone(rx.fullmatch("00"), n)

    def test_plain_line_duration_follows_max_duration(self):
        top = str(reader.MAX_DURATION).encode()
        over = str(reader.MAX_DURATION + 1).encode()
        self.assertIsNotNone(reader._PLAIN_LINE.fullmatch(b"task a " + top + b"d"))
        self.assertIsNotNone(reader._PLAIN_LINE.fullmatch(b"deadline " + top + b"d"))
        self.assertIsNone(reader._PLAIN_LINE.fullmatch(b"task a " + over + b"d"))
        self.assertIsNone(reader._PLAIN_LINE.fullmatch(b"task a 01d"))
        name = b"n" * reader.MAX_NAME_CHARS
        self.assertIsNotNone(reader._PLAIN_LINE.fullmatch(b"task " + name + b" 1d"))
        self.assertIsNone(reader._PLAIN_LINE.fullmatch(b"task " + name + b"n 1d"))

    def test_e103_message_says_it_once(self):
        r = run(["-"], b"task a 1d #" + b"x" * 4100 + b"\n")
        self.assertEqual(r.code, 2)
        self.assertTrue(r.err.endswith(": E103 line longer than 4096 characters\n"), r.err)


if __name__ == "__main__":
    unittest.main()
