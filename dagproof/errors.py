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
        """The exact shape from SPEC section 3."""
        return "%s:%d:%d: %s %s" % (path, self.line, self.col, self.code, self.message())

    def key(self):
        """Position used to pick the first error."""
        return (self.line, self.col)


class UsageError(Exception):
    """Wrong arguments or an unreadable file. Exit code 3."""
