"""Plan reader for dagproof SPEC v1, sections 1 and 3 (independent of the solver).

The checker's own reader, written by the checker author from SPEC.md only and
kept separate from dagproof/reader.py on purpose: two readers written apart
are compared on every hostile fixture and on random byte mutations
(tests/test_roundtrip.py, ReadersAgree).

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

import difflib
import heapq
import os
import re
import unicodedata

# The same limits as the solver's (reader.py, model.py), written again on
# purpose: this reader is built from SPEC.md alone and imports nothing from
# the solver, so a wrong limit on one side shows up as a disagreement in
# tests/test_roundtrip.py instead of being shared by both.
MAX_FILE = 16 * 1024 * 1024
MAX_LINE = 4096
MAX_TASKS = 200_000
MAX_DEPS = 1_000_000
MAX_DUR = 1_000_000_000

# The hint printed after an error message (SPEC 3: message text may change).
# The same text as dagproof/errors.py HINTS, written again here because this
# reader imports nothing from the solver; tests/test_errors.py checks that
# solve and check print the same hint for every code.
HINTS = {
    "E100": "save the plan as UTF-8",
    "E101": "a plan is plain text; remove the NUL byte",
    "E102": "end lines with LF or CRLF",
    "E107": "a byte order mark is allowed only at the very start of the file",
    "E110": "a statement starts with 'task' or 'deadline' (ASCII, lower case); '#' starts a comment",
    "E111": "names use only A-Z a-z 0-9 _ -, start with a letter or _, "
            "and have at most 64 characters, e.g. deploy_prod",
    "E112": "durations are whole days, e.g. 2d (no hours, weeks, fractions or leading zeros)",
    "E114": "the forms are: task <name> <days>d [after <name>, <name>] [by <days>d] "
            "and: deadline <days>d",
    "E120": "add a task line, e.g. task build 2d",
    "E201": "give each task one definition, or rename one of them",
    "E202": "list each dependency once",
    "E203": "define that task with a task line, or fix the name",
    "E204": "rename one of them; names may not differ only in letter case",
    "E205": "keep one deadline line",
}

_NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_-]*\Z")

# Extra words in a message (v1.3), the same as dagproof/errors.py writes
# (did_you_mean, non_ascii_note, space_in_name_hint), written again here for
# the same reason as HINTS; tests/test_hints.py compares the output of both.
_KEYWORDS = ("task", "deadline")
_CLAUSE_WORDS = ("after", "by")


def _suggest(word, candidates, fold=False):
    """Same result as dagproof/errors.py did_you_mean: above 100 names the
    full difflib ratio runs only on the 50 best by quick_ratio plus the 50
    best by common prefix + suffix length (v1.4, keeps a typo on a plan of
    9 999 look-alike names fast)."""
    if len(candidates) > 10_000 or len(word) > 64:
        return ""
    w = word.lower() if fold else word
    if len(candidates) > 100:
        m = difflib.SequenceMatcher()
        m.set_seq2(w)
        quick = []
        for c in candidates:
            m.set_seq1(c)
            if m.real_quick_ratio() >= 0.75:
                quick.append((m.quick_ratio(), c))

        def ends(c):
            n = min(len(w), len(c))
            i = next((k for k in range(n) if w[k] != c[k]), n)
            j = next((k for k in range(n - i) if w[-1 - k] != c[-1 - k]), n - i)
            return i + j
        short = {c for _, c in heapq.nlargest(50, quick)}
        short |= {c for _, c in heapq.nlargest(50, ((ends(c), c) for c in candidates))}
        candidates = sorted(short)
    near = difflib.get_close_matches(w, candidates, n=1, cutoff=0.75)
    return f" (did you mean {near[0]!r}?)" if near and near[0] != word else ""


def _foreign(word, col):
    for i, ch in enumerate(word):
        if ord(ch) > 127:
            name = unicodedata.name(ch, "")
            return f" (U+{ord(ch):04X}{' ' + name if name else ''} at column {col + i})"
    return ""


def _spaced_name(words):
    """Hint for E112 on `task deploy prod 2d`; words: name, bad duration, rest."""
    def is_name(w):
        return _NAME_RE.match(w) is not None and w not in _CLAUSE_WORDS
    if len(words) < 3 or not is_name(words[1]):
        return None
    for k in range(2, len(words)):
        if re.fullmatch(r"[0-9]+d", words[k]):
            joined = "_".join(words[:k])
            ex = joined if len(joined) <= 64 else "deploy_prod"
            if _DUR_RE.match(words[k]) and int(words[k][:-1]) <= MAX_DUR:
                ex = f"{ex} {words[k]}"     # only a valid duration goes in the example
            return f"a name cannot contain spaces: names use only A-Z a-z 0-9 _ -, e.g. {ex}"
        if not is_name(words[k]):
            return None
    return None
_DUR_RE = re.compile(r"(0|[1-9][0-9]*)d\Z")
_BOM = b"\xef\xbb\xbf"


class PlanError(Exception):
    def __init__(self, code, line, col, message, hint=None):
        if code == "E114":
            message = "syntax error: " + message    # the solver's words (v1.4, SPEC 3 table)
        super().__init__(f"{line}:{col}: {code} {message}")
        self.code = code
        self.line = line
        self.col = col
        self.message = message
        self.hint = hint     # replaces HINTS[code] when the line shows a better one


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


_WORD_RE = re.compile(r"[^ \t]+")


def _lex(text):
    """Words separated by spaces/tabs, up to a comment: list of (word, col), end column."""
    hash_at = text.find("#")
    if hash_at >= 0:
        text = text[:hash_at]
    words = [(m.group(), m.start() + 1) for m in _WORD_RE.finditer(text)]
    end_col = words[-1][1] + len(words[-1][0]) if words else 1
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


def _duration(tok, end_col, what="duration"):
    if tok is None:
        raise PlanError("E114", 0, end_col, f"missing {what}")
    val, col = tok
    if not _DUR_RE.match(val):
        raise PlanError("E112", 0, col, f"invalid duration: {val!r}")
    if len(val) > 11 or int(val[:-1]) > MAX_DUR:
        raise PlanError("E113", 0, col, "duration larger than 1 000 000 000")
    return int(val[:-1])


def _name(tok, end_col, what):
    if tok is None:
        raise PlanError("E114", 0, end_col, f"missing {what}")
    val, col = tok
    if len(val) > 64 or not _NAME_RE.match(val):
        raise PlanError("E111", 0, col, f"invalid name: {val!r}{_foreign(val, col)}")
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
            raise PlanError("E110", lineno, kwcol, f"unknown statement: {kw!r}{_foreign(kw, kwcol)}"
                            f"{_suggest(kw, _KEYWORDS, fold=True)}")
        name, ncol = _name(nxt(1), end_col, "task name")
        try:
            dur = _duration(nxt(2), end_col)
        except PlanError as e:
            if e.code == "E112":    # `task deploy prod 2d`: a name with a space
                e.hint = _spaced_name([w for w, _ in toks[1:]])
            raise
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
                    raise PlanError("E114", lineno, end_col, "missing name in the after list")
                if t[0] == ",":
                    raise PlanError("E114", lineno, t[2], "empty item in the after list")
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
            by = _duration(nxt(k + 1), end_col, "duration after 'by'")
            k += 2
        t = nxt(k)
        if t is not None:
            if t[0] == "after" and by is not None:
                raise PlanError("E114", lineno, t[1], "'by' before 'after'")
            raise PlanError("E114", lineno, t[1], f"extra token {t[0]!r}"
                            f"{_suggest(t[0], _CLAUSE_WORDS, fold=True) if by is None else ''}")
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
                near = next((n for n in self.tasks if n.lower() == name.lower()), None)
                tip = f" (did you mean {near!r}?)" if near else _suggest(name, list(self.tasks))
                err = PlanError("E203", ln, col, f"the after list names a task that is never defined: "
                                                 f"{name!r}{tip}")
        if err is not None:
            raise err
        return self.tasks, self.deadline


# Lines with nothing to read (only spaces/tabs and maybe a plain-ASCII comment)
# are skipped in bulk: a 16 MiB file of empty lines must not cost 16 million
# Python iterations. Between `pos` and the next line that may matter, every
# line is skippable. A line may matter if it starts a statement (_STMT), holds
# a byte that can be a text error or non-ASCII (_SPECIAL: NUL, a lone CR, any
# byte >= 0x80, which covers invalid UTF-8 and a misplaced BOM) or is longer
# than 4096 characters (_LONG, looked for only inside the skipped range, where
# every byte is ASCII). Those lines go through _byte_level and the statement
# reader as before.
_STMT = re.compile(rb"^[ \t]*[^ \t\r\n#]", re.M)
_SPECIAL = re.compile(rb"[\x00\x80-\xff]|\r(?!\n)")
_LONG = re.compile(rb"^[^\r\n]{%d}" % (MAX_LINE + 1), re.M)   # tried at line starts only


_MAYBE_NOTHING = frozenset(b" \t\r\n#")


def _line_start(data, i):
    return data.rfind(b"\n", 0, i) + 1


# Why a prepass: a file with more task or dependency entries than the limits
# is E105 or E106 unless some line holds a line error, which comes first
# (SPEC 1.5). Reading every line of such a file the normal way took 12.7 s for
# 16 MiB. _over_limit_prepass decides it in bulk instead: every distinct line
# is matched once against _OK_LINE, which accepts only lines that certainly
# hold no line error (blank, a comment, or a well-formed ASCII statement);
# the other lines go through the normal reader in file order, and the task
# and dependency counts come from the matches.
_ON = rb"[A-Za-z_][A-Za-z0-9_-]{0,63}"
_OD = rb"(?:1000000000|0|[1-9][0-9]{0,8})d"
_OK_LINE = re.compile(
    rb"[ \t]*(?:(?P<task>task)[ \t]+%s[ \t]+%s"
    rb"(?:[ \t]+after[ \t]+(?P<deps>%s(?:[ \t]*,[ \t]*%s)*))?(?:[ \t]+by[ \t]+%s)?"
    rb"|deadline[ \t]+%s)?[ \t]*(?:#[\x01-\x0c\x0e-\x7f]*)?\r?" % (_ON, _OD, _ON, _ON, _OD, _OD))


def _over_limit_prepass(data, start, max_tasks=MAX_TASKS, max_deps=MAX_DEPS):
    """None if the plan is within the limits (read it normally); otherwise
    raises its first error: a line error, else E105 or E106. The limits are
    parameters only so that tests can try it on small files."""
    if (data.count(b"task", start) <= max_tasks
            and data.count(b",", start) + data.count(b"after", start) <= max_deps):
        return None                       # cannot be over a limit
    lines = data[start:].split(b"\n")
    tail = lines.pop()                    # the piece after the last LF ("" if none)
    from collections import Counter
    count = Counter(lines)
    tasks = deps = 0
    odd = set()
    for line, k in count.items():
        m = _OK_LINE.fullmatch(line) if len(line) <= MAX_LINE else None
        if m is None:
            odd.add(line)
        elif m.group("task"):
            tasks += k
            if m.group("deps") is not None:
                deps += k * (m.group("deps").count(b",") + 1)
    r = _Reader()
    r.ntasks, r.ndeps = MAX_TASKS + 1, MAX_DEPS + 1     # count only, store nothing
    base_t, base_d = r.ntasks, r.ndeps
    for i, line in enumerate(lines):
        if line in odd:
            r.statement(_byte_level(line, i + 1, False), i + 1)
    if tail:
        r.statement(_byte_level(tail, len(lines) + 1, True), len(lines) + 1)
    tasks += r.ntasks - base_t
    deps += r.ndeps - base_d
    if tasks > max_tasks:
        raise PlanError("E105", 0, 0, "more than 200 000 tasks")
    if deps > max_deps:
        raise PlanError("E106", 0, 0, "more than 1 000 000 dependencies")
    return None


def parse_stream(fp, size_known=False):
    """fp: binary file object.

    The stream is read up to one byte over the limit first: E104 comes before
    every other error (SPEC 1.5), so no line may be judged before the size is
    known."""
    data = fp.read(MAX_FILE + 1)
    if len(data) > MAX_FILE:
        raise PlanError("E104", 0, 0, "file larger than 16 MiB")
    r = _Reader()
    n = len(data)
    pos = 3 if data.startswith(_BOM) else 0
    _over_limit_prepass(data, pos)
    lineno = 0
    special = -1               # line start of the next _SPECIAL match at or after pos
    first = True
    while pos < n:
        # A line that starts with anything but a space, tab, '#', CR or LF is read
        # as is (the common case: a statement at column 1). So is line 1: ^ does
        # not match at pos 3, after the BOM.
        if not first and data[pos] in _MAYBE_NOTHING:
            if special is not None and special < pos:
                m = _SPECIAL.search(data, pos)
                special = None if m is None else _line_start(data, m.start())
            m = _STMT.search(data, pos)
            stop = n if m is None else m.start()
            if special is not None and special < stop:
                stop = special
            m = _LONG.search(data, pos, stop)
            if m is not None:
                stop = _line_start(data, m.start())
            if stop > pos:
                lineno += data.count(b"\n", pos, stop)
                pos = stop
                if pos >= n:
                    break
        first = False
        lf = data.find(b"\n", pos)
        has_lf = lf >= 0
        end = lf if has_lf else n
        raw = data[pos:end]
        pos = end + 1
        lineno += 1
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
