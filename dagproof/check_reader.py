"""Plan reader for dagproof SPEC v1, sections 1 and 3 (independent of the solver).

The checker's own reader, written by the checker author from SPEC.md only and
kept separate from dagproof/reader.py on purpose: two readers written apart
are compared on every hostile fixture and on random byte mutations
(tests/test_check.py, ReadersAgree).

parse_bytes(data) / parse_stream(fp) / parse_path(path) -> (tasks, deadline)
    tasks:    {name: (duration, [deps in file order], by_or_None)}  (insertion = definition order)
    deadline: int or None
Raises PlanError(code, line, col, message); line/col are 1-based, 0/0 for whole-file errors.

Decisions where SPEC leaves room (documented, deliberate):
- Errors are reported in file order as lines are read. Within one line, the
  byte-level errors (E100, E101, E102, E107) and E103 compete by column (E103
  sits at column 4097); any of them beats a syntax error on the same line.
- E203 (undefined reference) and E120 (no tasks) can only be known at end of
  file, so they are reported only when every line is otherwise clean. E203
  points to the first reference (in file order) to a name that is never defined.
- E104: a path is measured by its size before reading; a stream reports E104 as
  soon as more than 16 MiB has been read.
- Leading and trailing spaces/tabs on a line are allowed.
- Where a name is expected any word counts as a name (keywords are not reserved);
  after a dependency name a bare word `by` starts the `by` clause.
- E105 is reported at the 200 001st task definition (column of `task`), E106 at
  the dependency that crosses 1 000 000, E205 at the second `deadline` (its
  keyword column), E201/E204 at the later definition's name, E202 at the
  repeated name.
- A missing token (E114) is reported at the column just after the last
  non-blank character before the comment / line end.
"""

import os
import re

MAX_FILE = 16 * 1024 * 1024
MAX_LINE = 4096
MAX_TASKS = 200_000
MAX_DEPS = 1_000_000
MAX_DUR = 1_000_000_000

_NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_-]*\Z")
_DUR_RE = re.compile(r"(0|[1-9][0-9]*)d\Z")
_BOM = b"\xef\xbb\xbf"


class PlanError(Exception):
    def __init__(self, code, line, col, message):
        super().__init__(f"{line}:{col}: {code} {message}")
        self.code = code
        self.line = line
        self.col = col
        self.message = message


def _byte_level(raw, lineno, final_no_lf):
    """Decode one line (bytes without the LF). Returns text or raises."""
    if raw.endswith(b"\r"):
        raw = raw[:-1]
        trailing_lone_cr = final_no_lf  # CR at EOF without LF is lone
    else:
        trailing_lone_cr = False
    err = None  # (col, code, msg)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as e:
        text = raw[: e.start].decode("utf-8")
        err = (len(text) + 1, "E100", "not valid UTF-8")
    for ch, code, msg in (("\x00", "E101", "NUL byte"),
                          ("\r", "E102", "CR not followed by LF"),
                          ("﻿", "E107", "byte order mark not at the start of the file")):
        i = text.find(ch)
        if i >= 0 and (err is None or i + 1 < err[0]):
            err = (i + 1, code, msg)
    if err is None and trailing_lone_cr:
        err = (len(text) + 1, "E102", "CR not followed by LF")
    if len(text) > MAX_LINE and (err is None or MAX_LINE + 1 < err[0]):
        err = (MAX_LINE + 1, "E103", "line longer than 4096 characters")
    if err is not None:
        raise PlanError(err[1], lineno, err[0], err[2])
    return text


def _lex(text):
    """Return list of (kind, value, col) with kind 'w' (word) or ',' and the end column."""
    toks = []
    n = len(text)
    i = 0
    end_col = 1
    while i < n:
        c = text[i]
        if c == "#":
            break
        if c == " " or c == "\t":
            i += 1
            continue
        if c == ",":
            toks.append((",", ",", i + 1))
            i += 1
            end_col = i + 1
            continue
        j = i
        while j < n and text[j] not in " \t,#":
            j += 1
        toks.append(("w", text[i:j], i + 1))
        i = j
        end_col = j + 1
    return toks, end_col


def _duration(tok, end_col):
    if tok is None:
        raise PlanError("E114", 0, end_col, "missing duration")
    kind, val, col = tok
    if kind != "w" or not _DUR_RE.match(val):
        raise PlanError("E112", 0, col, f"invalid duration {val!r}")
    if len(val) > 11 or int(val[:-1]) > MAX_DUR:
        raise PlanError("E113", 0, col, "duration larger than 1 000 000 000")
    return int(val[:-1])


def _name(tok, end_col, what):
    if tok is None:
        raise PlanError("E114", 0, end_col, f"missing {what}")
    kind, val, col = tok
    if kind != "w" or len(val) > 64 or not _NAME_RE.match(val):
        raise PlanError("E111", 0, col, f"invalid name {val!r}")
    return val, col


class _Reader:
    def __init__(self):
        self.tasks = {}
        self.lower = {}
        self.deadline = None
        self.deadline_seen = False
        self.ndeps = 0
        self.undefined_first = {}  # name -> (line, col) of first reference while undefined

    def statement(self, text, lineno):
        toks, end_col = _lex(text)
        if not toks:
            return
        try:
            self._statement(toks, end_col, lineno)
        except PlanError as e:
            if e.line == 0:
                e.line = lineno
                e.args = (f"{e.line}:{e.col}: {e.code} {e.message}",)
            raise

    def _statement(self, toks, end_col, lineno):
        kind, kw, kwcol = toks[0]
        n = len(toks)
        nxt = lambda k: toks[k] if k < n else None
        if kind == "w" and kw == "deadline":
            d = _duration(nxt(1), end_col)
            if n > 2:
                raise PlanError("E114", lineno, toks[2][2], "extra token")
            if self.deadline_seen:
                raise PlanError("E205", lineno, kwcol, "more than one deadline line")
            self.deadline_seen = True
            self.deadline = d
            return
        if not (kind == "w" and kw == "task"):
            raise PlanError("E110", lineno, kwcol, "unknown statement")
        name, ncol = _name(nxt(1), end_col, "task name")
        dur = _duration(nxt(2), end_col)
        k = 3
        deps = []
        depcols = []
        by = None
        t = nxt(k)
        if t is not None and t[0] == "w" and t[1] == "after":
            k += 1
            while True:
                t = nxt(k)
                if t is None:
                    raise PlanError("E114", lineno, end_col, "missing name in after list")
                if t[0] == ",":
                    raise PlanError("E114", lineno, t[2], "empty item in after list")
                d, dcol = _name(t, end_col, "name")
                deps.append(d)
                depcols.append(dcol)
                k += 1
                t = nxt(k)
                if t is not None and t[0] == ",":
                    k += 1
                    nt = nxt(k)
                    if nt is None:
                        raise PlanError("E114", lineno, end_col, "empty item in after list")
                    if nt[0] == ",":
                        raise PlanError("E114", lineno, nt[2], "empty item in after list")
                    continue
                break
        t = nxt(k)
        if t is not None and t[0] == "w" and t[1] == "by":
            by = _duration(nxt(k + 1), end_col)
            k += 2
        t = nxt(k)
        if t is not None:
            if t[0] == "w" and t[1] == "after":
                raise PlanError("E114", lineno, t[2], "'by' before 'after'")
            raise PlanError("E114", lineno, t[2], "extra token")
        # semantic, line-local checks
        if len(self.tasks) >= MAX_TASKS:
            raise PlanError("E105", lineno, kwcol, "more than 200 000 tasks")
        if name in self.tasks:
            raise PlanError("E201", lineno, ncol, f"task {name!r} defined twice")
        low = name.lower()
        if low in self.lower:
            raise PlanError("E204", lineno, ncol,
                            f"task names {self.lower[low]!r} and {name!r} differ only in case")
        seen = set()
        for d, dcol in zip(deps, depcols):
            if d in seen:
                raise PlanError("E202", lineno, dcol, f"dependency {d!r} listed twice")
            seen.add(d)
            self.ndeps += 1
            if self.ndeps > MAX_DEPS:
                raise PlanError("E106", lineno, dcol, "more than 1 000 000 dependencies")
        self.tasks[name] = (dur, deps, by)
        self.lower[low] = name
        self.undefined_first.pop(name, None)
        for d, dcol in zip(deps, depcols):
            if d not in self.tasks and d not in self.undefined_first:
                self.undefined_first[d] = (lineno, dcol)

    def finish(self):
        if self.undefined_first:
            name, (ln, col) = min(self.undefined_first.items(), key=lambda kv: kv[1])
            raise PlanError("E203", ln, col, f"after names undefined task {name!r}")
        if not self.tasks:
            raise PlanError("E120", 0, 0, "the plan has no tasks")
        return self.tasks, self.deadline


def parse_stream(fp, size_known=False):
    """fp: binary file object. Reads line by line, never the whole file at once."""
    r = _Reader()
    total = 0
    lineno = 0
    first = True
    while True:
        raw = fp.readline(MAX_FILE + 2 - total) if not size_known else fp.readline()
        if not raw:
            break
        total += len(raw)
        if total > MAX_FILE:
            raise PlanError("E104", 0, 0, "file larger than 16 MiB")
        lineno += 1
        has_lf = raw.endswith(b"\n")
        if has_lf:
            raw = raw[:-1]
        if first:
            first = False
            if raw.startswith(_BOM):
                raw = raw[3:]
        text = _byte_level(raw, lineno, not has_lf)
        r.statement(text, lineno)
    return r.finish()


def parse_bytes(data):
    if len(data) > MAX_FILE:
        raise PlanError("E104", 0, 0, "file larger than 16 MiB")
    import io
    return parse_stream(io.BytesIO(data), size_known=True)


def parse_path(path):
    """Raises OSError if unreadable, PlanError if broken."""
    if os.path.getsize(path) > MAX_FILE:
        raise PlanError("E104", 0, 0, "file larger than 16 MiB")
    with open(path, "rb") as fp:
        return parse_stream(fp)
