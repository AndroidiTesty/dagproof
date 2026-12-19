"""The one table of error codes (SPEC section 3).

Every error dagproof reports about a plan is a PlanError carrying a code from
CODES, a 1-based line and a 1-based character column (0 and 0 when the error
concerns the whole file). Tests rely on code, line and column, never on the
message text.
"""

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
    "E203": "after names a task that is never defined",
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

# Exit codes (SPEC section 2).
EXIT_OK = 0
EXIT_INFEASIBLE = 1
EXIT_BROKEN = 2
EXIT_USAGE = 3


class PlanError(Exception):
    """An error in the plan file. Exit code 2."""

    def __init__(self, code, line, col, detail=""):
        if code not in CODES:
            raise ValueError("unknown error code " + repr(code))
        self.code = code
        self.line = line
        self.col = col
        self.detail = detail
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
        if self.code in HINTS:
            text += "; " + HINTS[self.code]
        return "%s:%d:%d: %s %s" % (path, self.line, self.col, self.code, text)

    def key(self):
        """Position used to pick the first error."""
        return (self.line, self.col)


class UsageError(Exception):
    """Wrong arguments or an unreadable file. Exit code 3."""
