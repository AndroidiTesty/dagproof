"""The one table of error codes (SPEC section 3).

Every error dagproof reports about a plan is a PlanError carrying a code from
CODES, a 1-based line and a 1-based character column (0 and 0 when the error
concerns the whole file). Tests rely on code, line and column, never on the
message text.
"""

import difflib
import heapq
import re
import unicodedata

CODES = {
    # 3.1 broken file
    "E100": "not valid UTF-8",
    "E101": "NUL byte",
    "E102": "CR not followed by LF",
    "E103": "line longer than 4096 characters",
    "E104": "file larger than 16 MiB",
    "E105": "more than 200 000 tasks",
    "E106": "more than 1 000 000 dependencies",
    "E107": "byte order mark not at the start of the file",
    "E110": "unknown statement",
    "E111": "invalid name",
    "E112": "invalid duration",
    "E113": "duration larger than 1 000 000 000",
    "E114": "syntax error",
    "E120": "the plan has no tasks",
    # 3.2 ambiguous or inconsistent plan
    "E201": "task defined twice",
    "E202": "dependency listed twice in one after list",
    "E203": "the after list names a task that is never defined",
    "E204": "task names differ only in letter case",
    "E205": "more than one deadline line",
    # section 2
    "E900": "internal error",
}

# What the correct form is, printed after the message where the code alone
# does not tell the user how to fix the line (README "Bad input the brief
# names"). The checker's reader keeps its own copy (check_reader.HINTS), and
# tests/test_errors.py checks that solve and check print the same hint.
# Codes that already state the limit (E103-E106, E113) need none.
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

# Extra words in a message (v1.3). They only add to the message text; code,
# line and column never change (SPEC 3). The checker's reader has its own
# copy of each (check_reader.py), and tests/test_hints.py checks that solve
# and check print the same words.
KEYWORDS = ("task", "deadline")
CLAUSE_WORDS = ("after", "by")
MAX_SUGGEST_NAMES = 10_000    # difflib over more names than this is skipped
SHORTLIST = 50                # names that get the full difflib ratio, per measure (v1.4)


def _affix(a, b):
    """Length of the common prefix plus the common suffix: a typo in one place
    leaves both ends of the name intact."""
    n = min(len(a), len(b))
    i = 0
    while i < n and a[i] == b[i]:
        i += 1
    j = 0
    while j < n - i and a[-1 - j] == b[-1 - j]:
        j += 1
    return i + j


def did_you_mean(word, candidates, fold=False):
    """' (did you mean 'x'?)' for the closest candidate, or ''. A suggestion,
    not a guess: the error stays (README, Decisions: refuse, don't guess).
    fold=True compares in lower case (keywords: `Task` -> 'task').

    difflib's full ratio costs up to ~0.3 ms per name, so on a big plan it
    runs only on a shortlist (v1.4): the SHORTLIST names with the best
    quick_ratio (difflib's own upper bound) and the SHORTLIST names with the
    longest common prefix plus suffix. 9 999 look-alike names stay under
    0.3 s for the whole run (tests/test_hints.py, SuggestionSpeed)."""
    if len(candidates) > MAX_SUGGEST_NAMES or len(word) > 64:
        return ""
    probe = word.lower() if fold else word
    if len(candidates) > 2 * SHORTLIST:
        sm = difflib.SequenceMatcher()
        sm.set_seq2(probe)
        by_quick = []
        for name in candidates:
            sm.set_seq1(name)
            if sm.real_quick_ratio() >= 0.75:
                by_quick.append((sm.quick_ratio(), name))
        by_quick = heapq.nlargest(SHORTLIST, by_quick)
        by_affix = heapq.nlargest(SHORTLIST, ((_affix(probe, n), n) for n in candidates))
        candidates = list({n for _, n in by_quick} | {n for _, n in by_affix})
    near = difflib.get_close_matches(probe, candidates, n=1, cutoff=0.75)
    if not near or near[0] == word:
        return ""
    return " (did you mean %r?)" % near[0]


def non_ascii_note(word, col):
    """' (U+0430 CYRILLIC SMALL LETTER A at column 2)' for the first non-ASCII
    character of a word that starts at column col, or ''. A Cyrillic 'а'
    looks like 'a', so without this the message shows the same word twice."""
    for i, ch in enumerate(word):
        if ord(ch) > 127:
            name = unicodedata.name(ch, "")
            return " (U+%04X%s at column %d)" % (ord(ch), " " + name if name else "", col + i)
    return ""


def space_in_name_hint(words):
    """The hint for E112 when the bad duration is the second word of a name
    written with spaces (`task deploy prod 2d`): words are the task's name, the
    word read as its duration and the words after it. None when the line does
    not look like that."""
    def name(w):
        return re.fullmatch(r"[A-Za-z_][A-Za-z0-9_-]*", w) is not None and w not in CLAUSE_WORDS
    if len(words) < 3 or not name(words[1]):
        return None
    for k in range(2, len(words)):
        if re.fullmatch(r"[0-9]+d", words[k]):
            joined = "_".join(words[:k])
            example = joined if len(joined) <= 64 else "deploy_prod"
            # the example shows the duration only when it is a valid one
            # (`05d` is E112 too, `2000000000d` is E113): v1.4
            if re.fullmatch(r"(0|[1-9][0-9]*)d", words[k]) and int(words[k][:-1]) <= 1_000_000_000:
                example += " " + words[k]
            return "a name cannot contain spaces: names use only A-Z a-z 0-9 _ -, e.g. " + example
        if not name(words[k]):
            return None
    return None


# Exit codes (SPEC section 2).
EXIT_OK = 0
EXIT_INFEASIBLE = 1
EXIT_BROKEN = 2
EXIT_USAGE = 3


class PlanError(Exception):
    """An error in the plan file. Exit code 2."""

    def __init__(self, code, line, col, detail="", hint=None):
        if code not in CODES:
            raise ValueError("unknown error code " + repr(code))
        self.code = code
        self.line = line
        self.col = col
        self.detail = detail
        self.hint = hint    # replaces HINTS[code] when the line shows a better one
        super().__init__(self.message())

    def message(self):
        text = CODES[self.code]
        if self.detail:
            text += ": " + self.detail
        return text

    def format(self, path):
        """The exact shape from SPEC section 3; a hint from HINTS follows the
        message after "; " when the code has one."""
        text = self.message()
        hint = self.hint if self.hint is not None else HINTS.get(self.code)
        if hint is not None:
            text += "; " + hint
        return "%s:%d:%d: %s %s" % (path, self.line, self.col, self.code, text)

    def key(self):
        """Position used to pick the first error."""
        return (self.line, self.col)


class UsageError(Exception):
    """Wrong arguments or an unreadable file. Exit code 3."""
