"""Shared helpers: run the CLI in-process and read its output by contract
(exit code, JSON answer, `path:line:col: CODE` prefix), never by message text."""

import io
import json
import os
import re

from dagproof.__main__ import main

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
HOSTILE = os.path.join(HERE, "hostile")
EXAMPLES = os.path.join(ROOT, "examples")

# DAGPROOF_SLOW=1 also runs the slow tests (big generated plans, full loops).
SLOW = os.environ.get("DAGPROOF_SLOW") == "1"

ERROR_LINE = re.compile(r"^(?P<path>.*):(?P<line>\d+):(?P<col>\d+): (?P<code>E\d{3}) ")


class Run:
    def __init__(self, code, out, err):
        self.code = code
        self.out = out            # bytes
        self.err = err            # str

    @property
    def answer(self):
        return json.loads(self.out.decode("utf-8"))

    @property
    def error(self):
        """(code, line, col) of the first error line on stderr."""
        first = self.err.splitlines()[0]
        m = ERROR_LINE.match(first)
        if m is None:
            raise AssertionError("stderr does not have the SPEC shape: %r" % first)
        return (m.group("code"), int(m.group("line")), int(m.group("col")))


def run(argv, stdin=b""):
    out = io.BytesIO()
    err = io.BytesIO()
    code = main(argv, io.BytesIO(stdin), out, err)
    return Run(code, out.getvalue(), err.getvalue().decode("utf-8"))


def solve_bytes(data):
    """Solve a plan given as bytes through standard input."""
    if isinstance(data, str):
        data = data.encode("utf-8")
    return run(["solve", "-"], data)
