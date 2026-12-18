"""Plan reader for dagproof SPEC v1, sections 1 and 3 (independent of the solver).

The checker's own reader, written by the checker author from SPEC.md only and
kept separate from dagproof/reader.py on purpose: two readers written apart
are compared on every hostile fixture and on random byte mutations
(tests/test_check.py, ReadersAgree).

parse_bytes(data) / parse_stream(fp) / parse_path(path) -> (tasks, deadline)
    tasks:    {name: (duration, [deps in file order], by_or_None)}  (insertion = definition order)
    deadline: int or None
Raises PlanError(code, line, col, message); line/col are 1-based, 0/0 for whole-file errors.

Decisions where SPEC leaves room (documented, deliberate; aligned with SPEC 1.5
on integration, see tests/heldout/PROVENANCE.md, "Checker aligned with SPEC 1.5"):
- Error order (SPEC 1.5): E104 first (the size is known before any line is
  parsed), then line errors in file order, then E105, E106, E120 (all 0:0),
  then the E2xx error at the smallest (line, column).
- Within one line, the byte-level errors (E100, E101, E102, E107) and E103
  compete by column (E103 sits at column 4097); any of them beats a syntax
  error on the same line.
- E203 points to the first reference (in file order) to a name that is never
  defined.
- Leading and trailing spaces/tabs on a line are allowed.
- Only spaces and tabs separate tokens; a comma separates names only inside the
  `after` list (`task a,b 1d` is an invalid name, `by 5d,` an invalid duration).
- Where a name is expected any word counts as a name (keywords are not reserved);
  after a dependency name a bare word `by` starts the `by` clause.
- E205 at the second `deadline` line, column 1; E201/E204 at the later
  definition's name, E202 at the repeated name. E106 counts `after` entries as
  written, duplicates included.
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
    """Words separated by spaces/tabs, up to a comment: list of (word, col), end column."""
    words = []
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
        j = i
        while j < n and text[j] not in " \t#":
            j += 1
        words.append((text[i:j], i + 1))
        i = j
        end_col = j + 1
    return words, end_col


def _after_tokens(words, k):
    """Comma-split tokens of the `after` list, starting in words[k] just after
    the keyword `after`: list of (kind, value, col, word_index)."""
    out = []
    first = True
    for wi in range(k, len(words)):
        word, col = words[wi]
        i = 5 if first else 0
        first = False
        while i < len(word):
            if word[i] == ",":
                out.append((",", ",", col + i, wi))
                i += 1
                continue
            j = word.find(",", i)
            if j < 0:
                j = len(word)
            out.append(("w", word[i:j], col + i, wi))
            i = j
    return out


def _duration(tok, end_col):
    if tok is None:
        raise PlanError("E114", 0, end_col, "missing duration")
    val, col = tok
    if not _DUR_RE.match(val):
        raise PlanError("E112", 0, col, f"invalid duration {val!r}")
    if len(val) > 11 or int(val[:-1]) > MAX_DUR:
        raise PlanError("E113", 0, col, "duration larger than 1 000 000 000")
    return int(val[:-1])


def _name(tok, end_col, what):
    if tok is None:
        raise PlanError("E114", 0, end_col, f"missing {what}")
    val, col = tok
    if len(val) > 64 or not _NAME_RE.match(val):
        raise PlanError("E111", 0, col, f"invalid name {val!r}")
    return val, col


class _Reader:
    def __init__(self):
        self.tasks = {}
        self.lower = {}
        self.deadline = None
        self.deadline_seen = False
        self.ntasks = 0
        self.ndeps = 0
        self.first_e2 = None       # first E201/E202/E204/E205 in file order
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

    def _e2(self, code, line, col, message):
        if self.first_e2 is None:
            self.first_e2 = PlanError(code, line, col, message)

    def _statement(self, toks, end_col, lineno):
        kw, kwcol = toks[0]
        n = len(toks)
        nxt = lambda k: toks[k] if k < n else None
        if kw == "deadline":
            d = _duration(nxt(1), end_col)
            if n > 2:
                raise PlanError("E114", lineno, toks[2][1], "extra token")
            if self.deadline_seen:
                self._e2("E205", lineno, 1, "more than one deadline line")
                return
            self.deadline_seen = True
            self.deadline = d
            return
        if kw != "task":
            raise PlanError("E110", lineno, kwcol, "unknown statement")
        name, ncol = _name(nxt(1), end_col, "task name")
        dur = _duration(nxt(2), end_col)
        k = 3
        deps = []
        depcols = []
        by = None
        t = nxt(k)
        if t is not None and (t[0] == "after" or t[0].startswith("after,")):
            sub = _after_tokens(toks, k)
            m = 0
            while True:
                t = sub[m] if m < len(sub) else None
                if t is None:
                    raise PlanError("E114", lineno, end_col, "missing name in after list")
                if t[0] == ",":
                    raise PlanError("E114", lineno, t[2], "empty item in after list")
                d, dcol = _name((t[1], t[2]), end_col, "name")
                deps.append(d)
                depcols.append(dcol)
                m += 1
                if m < len(sub) and sub[m][0] == ",":
                    m += 1
                    continue
                k = t[3] + 1   # a list item always ends its word
                break
        t = nxt(k)
        if t is not None and t[0] == "by":
            by = _duration(nxt(k + 1), end_col)
            k += 2
        t = nxt(k)
        if t is not None:
            if t[0] == "after":
                raise PlanError("E114", lineno, t[1], "'by' before 'after'")
            raise PlanError("E114", lineno, t[1], "extra token")
        # counts (E105/E106 are whole-file errors, reported after all line errors)
        self.ntasks += 1
        self.ndeps += len(deps)
        if self.ntasks > MAX_TASKS or self.ndeps > MAX_DEPS:
            return
        # ambiguity checks (E2xx), reported after E105/E106/E120 in file order
        if name in self.tasks:
            self._e2("E201", lineno, ncol, f"task {name!r} defined twice")
        else:
            low = name.lower()
            if low in self.lower:
                self._e2("E204", lineno, ncol,
                         f"task names {self.lower[low]!r} and {name!r} differ only in case")
            else:
                self.lower[low] = name
            self.tasks[name] = (dur, deps, by)
        seen = set()
        for d, dcol in zip(deps, depcols):
            if d in seen:
                self._e2("E202", lineno, dcol, f"dependency {d!r} listed twice")
            seen.add(d)
        self.undefined_first.pop(name, None)
        for d, dcol in zip(deps, depcols):
            if d not in self.tasks and d not in self.undefined_first:
                self.undefined_first[d] = (lineno, dcol)

    def finish(self):
        if self.ntasks > MAX_TASKS:
            raise PlanError("E105", 0, 0, "more than 200 000 tasks")
        if self.ndeps > MAX_DEPS:
            raise PlanError("E106", 0, 0, "more than 1 000 000 dependencies")
        if not self.tasks:
            raise PlanError("E120", 0, 0, "the plan has no tasks")
        err = self.first_e2
        if self.undefined_first:
            name, (ln, col) = min(self.undefined_first.items(), key=lambda kv: kv[1])
            if err is None or (ln, col) < (err.line, err.col):
                err = PlanError("E203", ln, col, f"after names undefined task {name!r}")
        if err is not None:
            raise err
        return self.tasks, self.deadline


def parse_stream(fp, size_known=False):
    """fp: binary file object.

    Unless the size is already known to be within the limit, the stream is read
    up to one byte over the limit first: E104 comes before every other error
    (SPEC 1.5), so no line may be judged before the size is known."""
    if not size_known:
        data = fp.read(MAX_FILE + 1)
        if len(data) > MAX_FILE:
            raise PlanError("E104", 0, 0, "file larger than 16 MiB")
        import io
        fp = io.BytesIO(data)
    r = _Reader()
    total = 0
    lineno = 0
    first = True
    while True:
        raw = fp.readline()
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
