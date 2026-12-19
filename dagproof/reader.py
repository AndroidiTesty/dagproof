"""Bytes to statements (SPEC sections 1.1, 1.3, 1.4).

Error order follows SPEC 1.5: E104 (size, checked on the raw bytes before
decoding), then line by line in file order the text errors (E100-E103, E107,
from lines()) and syntax errors (E110-E114, from parse_line); within one
line a text error wins over a syntax error (the text of the line is not
valid, so its syntax means nothing: a parse of broken text names a symptom).

Columns are 1-based and count characters (code points) of the line after the
byte order mark is removed.

Blank and comment-only lines are skipped by regular expressions over the
whole text, never one Python step per line: a 16 MiB file of empty lines
takes about a second (a per-line Python loop took 28 s).
"""

import re
from collections import Counter

from .errors import (CLAUSE_WORDS, KEYWORDS, PlanError, did_you_mean, non_ascii_note,
                     space_in_name_hint)

MAX_FILE_BYTES = 16 * 1024 * 1024
MAX_LINE_CHARS = 4096
MAX_DURATION = 1_000_000_000
MAX_NAME_CHARS = 64

BOM_BYTES = b"\xef\xbb\xbf"
BOM_CHAR = "﻿"

# Explicit ASCII classes: Python's \d and \w would also accept non-ASCII
# digits and letters, which the SPEC does not allow.
NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_-]*")
DURATION_RE = re.compile(r"[0-9]+d")


class Task:
    """`task <name> <duration> [after ...] [by <duration>]`"""

    __slots__ = ("line", "kwcol", "name", "col", "duration", "by", "deps")

    def __init__(self, line, kwcol, name, col, duration, by, deps):
        self.line = line          # 1-based line number
        self.kwcol = kwcol        # column of the keyword `task`
        self.name = name
        self.col = col            # column of the name
        self.duration = duration  # int
        self.by = by              # int or None
        self.deps = deps          # list of (name, column)


class Deadline:
    """`deadline <duration>`"""

    __slots__ = ("line", "col", "value")

    def __init__(self, line, col, value):
        self.line = line
        self.col = col            # column of the keyword
        self.value = value


# ---------------------------------------------------------------- text layer

def check_size(size):
    if size > MAX_FILE_BYTES:
        raise PlanError("E104", 0, 0, "%d bytes, the limit is %d" % (size, MAX_FILE_BYTES))


# A line that holds a statement: something other than spaces and tabs before
# any comment. Blank and comment-only lines never reach the Python loop, so a
# 16 MiB file of empty lines costs a few regex scans, not 16 million calls.
_STATEMENT_LINE = re.compile(r"^[ \t]*[^ \t\n#].*$", re.M)
_LONG_LINE = re.compile(r"^.{%d}" % (MAX_LINE_CHARS + 1), re.M)
_LONE_CR = re.compile(rb"\r(?!\n)")


def _clean_lines(text, lineno=1):
    """(line number, text) of every statement line of `text`, which has only
    LF line endings and no NUL, lone CR or BOM. Raises E103 for the first
    line over the limit (blank or not) once every earlier line was yielded."""
    long_at = _LONG_LINE.search(text)
    long_line = None
    if long_at is not None:
        long_line = lineno + text.count("\n", 0, long_at.start())
    pos = 0
    for m in _STATEMENT_LINE.finditer(text):
        lineno += text.count("\n", pos, m.start())
        pos = m.start()
        if long_line is not None and lineno >= long_line:
            break
        yield lineno, m.group()
    if long_line is not None:
        raise PlanError("E103", long_line, MAX_LINE_CHARS + 1)


def _first_bad_byte(data):
    """Offset of the first byte that makes a text-level error (E100, E101,
    E102, E107), or None. `data` has no leading BOM."""
    found = []
    try:
        data.decode("utf-8")
    except UnicodeDecodeError as e:
        found.append(e.start)
    for at in (data.find(b"\x00"), data.find(BOM_BYTES)):
        if at >= 0:
            found.append(at)
    m = _LONE_CR.search(data)
    if m is not None:
        found.append(m.start())
    return min(found) if found else None


def lines(data):
    """(line number, text) of every line that holds a statement, in file
    order, without its line ending; blank and comment-only lines are left
    out. Raises the first text-level error (E100-E104, E107) at its place in
    file order: every line before it has been yielded."""
    check_size(len(data))
    if data.startswith(BOM_BYTES):
        data = data[len(BOM_BYTES):]
    bad = _first_bad_byte(data)
    if bad is None:
        yield from _clean_lines(data.decode("utf-8").replace("\r\n", "\n"))
        return
    # Every line before the one holding the bad byte is clean.
    line_start = data.rfind(b"\n", 0, bad) + 1
    yield from _clean_lines(data[:line_start].decode("utf-8").replace("\r\n", "\n"))
    lineno = data.count(b"\n", 0, line_start) + 1
    line_end = data.find(b"\n", bad)
    piece = data[line_start:] if line_end < 0 else data[line_start:line_end]
    if line_end >= 0 and piece.endswith(b"\r"):
        piece = piece[:-1]          # the CR of a CRLF
    _text, err = _examine(piece, lineno)
    raise err


def _examine(piece, lineno):
    """(text, leftmost text-level error or None) for one line of bytes."""
    found = []
    try:
        text = piece.decode("utf-8")
    except UnicodeDecodeError as e:
        prefix = piece[:e.start].decode("utf-8")
        found.append(PlanError("E100", lineno, len(prefix) + 1,
                               "byte 0x%02x" % piece[e.start]))
        text = piece.decode("utf-8", "replace")
        check = prefix
    else:
        check = text
    for ch, code in (("\x00", "E101"), ("\r", "E102"), (BOM_CHAR, "E107")):
        at = check.find(ch)
        if at >= 0:
            found.append(PlanError(code, lineno, at + 1))
    if len(check) > MAX_LINE_CHARS:
        found.append(PlanError("E103", lineno, MAX_LINE_CHARS + 1))
    if not found:
        return text, None
    return text, min(found, key=lambda err: err.col)


# -------------------------------------------------------------- syntax layer

_SEP_RE = re.compile(r"[ \t]*")
_WORD_RE = re.compile(r"[^ \t]*")
_ITEM_RE = re.compile(r"[^ \t,]*")


def _skip_sep(text, i):
    """Index of the first character at or after i that is not a space or tab."""
    return _SEP_RE.match(text, i).end()


def _word(text, i, pattern=_WORD_RE):
    """Read a run of non-separator characters starting at i: (word, end)."""
    j = pattern.match(text, i).end()
    return text[i:j], j


def parse_name(word, col):
    if len(word) > MAX_NAME_CHARS:
        raise PlanError("E111", 0, col, "longer than %d characters" % MAX_NAME_CHARS)
    if NAME_RE.fullmatch(word) is None:
        raise PlanError("E111", 0, col, repr(word) + non_ascii_note(word, col))
    return word


def parse_duration(word, col):
    if DURATION_RE.fullmatch(word) is None:
        raise PlanError("E112", 0, col, repr(word))
    digits = word[:-1]
    if len(digits) > 1 and digits[0] == "0":
        raise PlanError("E112", 0, col, "leading zero in " + repr(word))
    # Check the length before int(): a 4000-digit number must not reach int().
    if len(digits) > len(str(MAX_DURATION)) or int(digits) > MAX_DURATION:
        raise PlanError("E113", 0, col)
    return int(digits)


# Fast path: one regular expression that accepts exactly the well-formed
# task lines (comment already removed). Anything it does not accept goes to
# the scanner below, which is the reference and finds the error position.
# tests/test_reader.py checks that both paths agree on thousands of lines.
_N = r"[A-Za-z_][A-Za-z0-9_-]{0,%d}" % (MAX_NAME_CHARS - 1)
_D = r"(?:0|[1-9][0-9]{0,9})d"
_FAST_TASK = re.compile(
    r"[ \t]*task[ \t]+(%s)[ \t]+(%s)"
    r"(?:[ \t]+after[ \t]+(%s(?:[ \t]*,[ \t]*%s)*))?"
    r"(?:[ \t]+by[ \t]+(%s))?[ \t]*" % (_N, _D, _N, _N, _D))
_DEP_NAME = re.compile(r"[A-Za-z0-9_-]+")


def _fast_task(text, lineno):
    m = _FAST_TASK.fullmatch(text)
    if m is None:
        return None
    duration = int(m.group(2)[:-1])
    by = m.group(4)
    if by is not None:
        by = int(by[:-1])
        if by > MAX_DURATION:
            return None
    if duration > MAX_DURATION:
        return None
    deps = []
    if m.group(3) is not None:
        base = m.start(3)
        deps = [(d.group(), d.start() + 1)
                for d in _DEP_NAME.finditer(text, base, m.end(3))]
    return Task(lineno, text.index("t") + 1, m.group(1), m.start(1) + 1, duration, by, deps)


def parse_line(text, lineno, fast=True):
    """Parse one line. Returns Task, Deadline or None (empty line).

    fast=False forces the reference scanner (used by the tests)."""
    if fast:
        hash_at = text.find("#")
        st = _fast_task(text if hash_at < 0 else text[:hash_at], lineno)
        if st is not None:
            return st
    try:
        return _parse_line(text, lineno)
    except PlanError as err:
        err.line = lineno
        raise


def _parse_line(text, lineno):
    hash_at = text.find("#")
    if hash_at >= 0:
        text = text[:hash_at]
    n = len(text)

    def missing(at, what):
        return PlanError("E114", lineno, at + 1, "missing " + what)

    i = _skip_sep(text, 0)
    if i == n:
        return None
    keyword, j = _word(text, i)
    if keyword == "deadline":
        k = _skip_sep(text, j)
        if k == n:
            raise missing(j, "duration")
        word, j = _word(text, k)
        value = parse_duration(word, k + 1)
        k = _skip_sep(text, j)
        if k < n:
            raise PlanError("E114", lineno, k + 1, "extra token")
        return Deadline(lineno, i + 1, value)
    if keyword != "task":
        raise PlanError("E110", lineno, i + 1, repr(keyword) + non_ascii_note(keyword, i + 1)
                        + did_you_mean(keyword, KEYWORDS, fold=True))

    # task <name>
    k = _skip_sep(text, j)
    if k == n:
        raise missing(j, "task name")
    word, j = _word(text, k)
    name_col = k + 1
    name = parse_name(word, name_col)
    # <duration>
    k = _skip_sep(text, j)
    if k == n:
        raise missing(j, "duration")
    word, j = _word(text, k)
    try:
        duration = parse_duration(word, k + 1)
    except PlanError as err:
        if err.code == "E112":    # `task deploy prod 2d`: a name with a space
            err.hint = space_in_name_hint([name, word] + text[j:].split())
        raise

    deps = []
    by = None
    k = _skip_sep(text, j)
    if k < n:
        word, j = _word(text, k)
        if word == "after" or word.startswith("after,"):
            if word != "after":
                raise PlanError("E114", lineno, k + 6, "empty item in the after list")
            j = _after_list(text, j, deps, lineno)
            k = _skip_sep(text, j)
            if k < n:
                word, j = _word(text, k)
        if k < n:
            if word != "by":
                raise PlanError("E114", lineno, k + 1, "extra token " + repr(word)
                                + did_you_mean(word, CLAUSE_WORDS, fold=True))
            m = _skip_sep(text, j)
            if m == n:
                raise missing(j, "duration after 'by'")
            word, j = _word(text, m)
            by = parse_duration(word, m + 1)
            k = _skip_sep(text, j)
            if k < n:
                word, _ = _word(text, k)
                if word == "after":    # SPEC 3 table names this case (v1.4)
                    raise PlanError("E114", lineno, k + 1, "'by' before 'after'")
                raise PlanError("E114", lineno, k + 1, "extra token " + repr(word))
    return Task(lineno, i + 1, name, name_col, duration, by, deps)


def _after_list(text, j, deps, lineno):
    """Parse `<name>[, <name>]...` starting at j (just after `after`)."""
    n = len(text)
    while True:
        k = _skip_sep(text, j)
        if k == n:
            raise PlanError("E114", lineno, j + 1, "missing name in the after list")
        if text[k] == ",":
            raise PlanError("E114", lineno, k + 1, "empty item in the after list")
        word, j = _word(text, k, _ITEM_RE)
        deps.append((parse_name(word, k + 1), k + 1))
        k = _skip_sep(text, j)
        if k < n and text[k] == ",":
            j = k + 1
            continue
        return j


def statements(data):
    """Yield the statements of a plan file (raw bytes), in file order.

    Raises the first line-level error: lines are examined in file order, and
    within one line a text error (E100-E103, E107) wins over a syntax error
    (E110-E114).
    """
    for lineno, text in lines(data):
        st = parse_line(text, lineno)
        if st is not None:
            yield st


# ------------------------------------------------- files over a count limit
# Why a prepass: past 200 000 tasks or 1 000 000 dependencies the answer is
# E105 or E106, unless a line holds a line error, which is reported first
# (SPEC 1.5). Reading all lines of such a file one by one took 6.7 s for
# 16 MiB; here every distinct line is classified once. _PLAIN_LINE accepts
# only lines that cannot hold a line error; all other lines are examined in
# file order exactly as lines() and parse_line() would.

def _numbers_upto(n):
    """A regular expression for the decimal numbers 0..n (n >= 1) without
    leading zeros, so that a limit is written once (MAX_DURATION), not again
    as digits inside a pattern. For 10^9: 0|[1-9][0-9]{0,8}|1000000000."""
    s = str(n)
    alts = ["0"]
    if len(s) > 1:
        alts.append("[1-9][0-9]{0,%d}" % (len(s) - 2))      # fewer digits than n
    for i, ch in enumerate(s):                              # as many digits, below n
        lo, hi = (1 if i == 0 else 0), int(ch) - 1
        if hi >= lo:
            alts.append("%s[%d-%d]%s" % (s[:i], lo, hi, "[0-9]{%d}" % (len(s) - i - 1)))
    alts.append(s)
    return "(?:%s)" % "|".join(alts)


_PLAIN_LINE = re.compile(
    (r"[ \t]*(?:(?P<task>task)[ \t]+{n}[ \t]+{d}(?:[ \t]+after[ \t]+(?P<after>{n}(?:[ \t]*,[ \t]*{n})*))?"
     r"(?:[ \t]+by[ \t]+{d})?|deadline[ \t]+{d})?[ \t]*(?:#[\x20-\x7e\t]*)?\r?")
    .format(n=_N, d=_numbers_upto(MAX_DURATION) + "d").encode("ascii"))


def over_limit_error(data, max_tasks, max_deps):
    """The first error of a plan over the task or dependency limit (a line
    error, else E105, else E106), or None if the plan is within the limits.
    Cheap when the plan cannot be over a limit. The limits live in model.py
    (MAX_TASKS, MAX_DEPS), which passes them in: model imports this module,
    so importing them here would be circular. Tests pass small limits."""
    check_size(len(data))
    if data.startswith(BOM_BYTES):
        data = data[len(BOM_BYTES):]
    if data.count(b"task") <= max_tasks and data.count(b"after") + data.count(b",") <= max_deps:
        return None
    pieces = data.split(b"\n")
    last = pieces.pop()
    tasks = deps = 0
    examine = set()
    for piece, times in Counter(pieces).items():
        m = None if len(piece) > MAX_LINE_CHARS else _PLAIN_LINE.fullmatch(piece)
        if m is None:
            examine.add(piece)
        elif m.group("task") is not None:
            tasks += times
            after = m.group("after")
            if after is not None:
                deps += times * (1 + after.count(b","))

    def one(piece, lineno):
        text, err = _examine(piece, lineno)
        if err is not None:
            raise err
        return parse_line(text, lineno)

    try:
        for at, piece in enumerate(pieces):
            if piece in examine:
                st = one(piece[:-1] if piece.endswith(b"\r") else piece, at + 1)
                if isinstance(st, Task):
                    tasks += 1
                    deps += len(st.deps)
        if last:
            st = one(last, len(pieces) + 1)
            if isinstance(st, Task):
                tasks += 1
                deps += len(st.deps)
    except PlanError as err:
        return err
    if tasks > max_tasks:
        return PlanError("E105", 0, 0, "%d tasks, the limit is %d" % (tasks, max_tasks))
    if deps > max_deps:
        return PlanError("E106", 0, 0, "%d dependencies, the limit is %d" % (deps, max_deps))
    return None
