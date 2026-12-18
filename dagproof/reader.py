"""Bytes to statements (SPEC sections 1.1, 1.3, 1.4).

Two layers, each reporting its first error in file order:

1. read_lines(data): the file as text. Size limit (checked on the raw bytes,
   before any decoding), UTF-8, byte order mark, line endings, NUL, line
   length. Errors: E100-E104, E107.
2. parse_line(text, lineno): one line as a statement. Errors: E110-E114.

A text-layer error anywhere in the file is reported before any syntax error:
a file that is not valid text is broken before it is wrong.

Columns are 1-based and count characters (code points) of the line after the
byte order mark is removed.
"""

import re

from .errors import PlanError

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

SEPARATORS = " \t"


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


def read_lines(data):
    """Validate the raw bytes and return the lines as a list of str.

    Line endings are removed. A final newline is optional; an empty file
    gives an empty list.
    """
    check_size(len(data))
    if data.startswith(BOM_BYTES):
        data = data[len(BOM_BYTES):]
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = None
    if text is not None:
        unified = text.replace("\r\n", "\n")
        if "\x00" not in unified and "\r" not in unified and BOM_CHAR not in unified:
            lines = unified.split("\n")
            if lines[-1] == "":
                lines.pop()
            for i, line in enumerate(lines):
                if len(line) > MAX_LINE_CHARS:
                    raise PlanError("E103", i + 1, MAX_LINE_CHARS + 1,
                                    "%d characters" % len(line))
            return lines
    # Something is wrong; find the first error in file order.
    _first_text_error(data)
    raise AssertionError("text layer found no error on the slow path")


def _first_text_error(data):
    pieces = data.split(b"\n")
    last = len(pieces) - 1
    for i, piece in enumerate(pieces):
        if i < last and piece.endswith(b"\r"):
            piece = piece[:-1]          # the CR of a CRLF
        err = _line_error(piece, i + 1)
        if err is not None:
            raise err


def _line_error(piece, lineno):
    """The leftmost text-layer error in one line, or None."""
    found = []
    try:
        text = piece.decode("utf-8")
    except UnicodeDecodeError as e:
        text = piece[:e.start].decode("utf-8")
        found.append(PlanError("E100", lineno, len(text) + 1,
                               "byte 0x%02x" % piece[e.start]))
    for ch, code in (("\x00", "E101"), ("\r", "E102"), (BOM_CHAR, "E107")):
        at = text.find(ch)
        if at >= 0:
            found.append(PlanError(code, lineno, at + 1))
    if len(text) > MAX_LINE_CHARS:
        found.append(PlanError("E103", lineno, MAX_LINE_CHARS + 1))
    if not found:
        return None
    return min(found, key=lambda err: err.col)


# -------------------------------------------------------------- syntax layer

def _skip_sep(text, i):
    n = len(text)
    while i < n and text[i] in SEPARATORS:
        i += 1
    return i


def _word(text, i, stop=SEPARATORS):
    """Read a run of characters not in `stop`, starting at i."""
    j = i
    n = len(text)
    while j < n and text[j] not in stop:
        j += 1
    return text[i:j], j


def parse_name(word, col):
    if len(word) > MAX_NAME_CHARS:
        raise PlanError("E111", 0, col, "longer than %d characters" % MAX_NAME_CHARS)
    if NAME_RE.fullmatch(word) is None:
        raise PlanError("E111", 0, col, repr(word))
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


def parse_line(text, lineno):
    """Parse one line. Returns Task, Deadline or None (empty line)."""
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
        raise PlanError("E110", lineno, i + 1, repr(keyword))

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
    duration = parse_duration(word, k + 1)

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
                raise PlanError("E114", lineno, k + 1, "extra token " + repr(word))
            m = _skip_sep(text, j)
            if m == n:
                raise missing(j, "duration after 'by'")
            word, j = _word(text, m)
            by = parse_duration(word, m + 1)
            k = _skip_sep(text, j)
            if k < n:
                word, _ = _word(text, k)
                raise PlanError("E114", lineno, k + 1, "extra token " + repr(word))
    return Task(lineno, i + 1, name, name_col, duration, by, deps)


def _after_list(text, j, deps, lineno):
    """Parse `<name>[, <name>]...` starting at j (just after `after`)."""
    n = len(text)
    item_stop = SEPARATORS + ","
    while True:
        k = _skip_sep(text, j)
        if k == n:
            raise PlanError("E114", lineno, j + 1, "missing name in the after list")
        if text[k] == ",":
            raise PlanError("E114", lineno, k + 1, "empty item in the after list")
        word, j = _word(text, k, item_stop)
        deps.append((parse_name(word, k + 1), k + 1))
        k = _skip_sep(text, j)
        if k < n and text[k] == ",":
            j = k + 1
            continue
        return j


def statements(lines):
    """Yield the statements of validated lines, in file order."""
    for i, text in enumerate(lines):
        st = parse_line(text, i + 1)
        if st is not None:
            yield st
