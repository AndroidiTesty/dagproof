"""Command line (SPEC section 2).

    python -m dagproof solve <plan> [-o <answer>]
    python -m dagproof check <plan> <answer>
    python -m dagproof <plan>                  (same as solve)

<plan> may be `-` for standard input. Exit codes: 0 feasible, 1 infeasible,
2 broken or ambiguous plan (or internal error E900), 3 usage error.
The program never prints a Python traceback.
"""

import os
import sys

from .errors import (EXIT_BROKEN, EXIT_INFEASIBLE, EXIT_OK, EXIT_USAGE,
                     PlanError, UsageError)

# The solver modules (reader, model, solve, proof) are imported in cmd_solve
# only, so `check` runs without them ever being loaded (tests/test_check.py,
# Independence.test_check_runs_with_the_solver_modules_blocked).

USAGE = """usage: python -m dagproof solve <plan> [-o <answer>]
       python -m dagproof check <plan> <answer>
       python -m dagproof <plan>
<plan> may be - for standard input. -o writes the answer to a file in
UTF-8 instead of standard output. See SPEC.md.
"""


def read_input(path, stdin):
    """Raw bytes of the plan, at most one byte over the size limit."""
    from .reader import MAX_FILE_BYTES
    if path == "-":
        return stdin.read(MAX_FILE_BYTES + 1)
    try:
        if os.path.isdir(path):
            raise IsADirectoryError(path)
        with open(path, "rb") as f:
            return f.read(MAX_FILE_BYTES + 1)
    except (OSError, ValueError) as e:
        raise UsageError("cannot read %s: %s" % (path, _reason(e)))


def _reason(e):
    """A human reason, never a Python exception name (users read it); the
    checker says the same words (check.py, _cannot_read)."""
    if isinstance(e, FileNotFoundError):
        return "file not found"
    if isinstance(e, IsADirectoryError):
        return "is a directory"
    if isinstance(e, PermissionError):
        return "permission denied"
    if isinstance(e, ValueError):
        return "invalid path"
    return "read error"


def cmd_solve(path, stdin, stdout, out_path=None):
    from .model import load
    from .proof import render
    from .solve import Feasible, solve
    plan = load(read_input(path, stdin))
    result = solve(plan)
    data = render(plan, result).encode("utf-8")
    if out_path is None:
        stdout.write(data)
        stdout.flush()
    else:
        # The shell does not re-encode the answer: Windows PowerShell 5.1
        # writes UTF-16 for `>`, which check would then reject.
        try:
            if os.path.isdir(out_path):
                raise IsADirectoryError(out_path)
            with open(out_path, "wb") as f:
                f.write(data)
        except (OSError, ValueError) as e:
            raise UsageError("cannot write %s: %s" % (out_path, _reason(e)))
    return EXIT_OK if isinstance(result, Feasible) else EXIT_INFEASIBLE


def cmd_check(plan_path, answer_path, stdin, stdout, stderr):
    # The checker has its own plan reader and never calls the solver.
    from .check import cli
    err = _Seen(stderr)
    code = cli(plan_path, answer_path, stdin, err, stdout)
    if code == EXIT_USAGE and b"answer is not valid JSON" not in err.seen:
        # the checker printed "dagproof: <message>"; add the usage text, as solve
        # does, but not when the arguments were right and only the file is wrong
        _write(stderr, USAGE)
    return code


class _Seen:
    """Passes writes through and keeps a copy, to tell what the checker said."""

    def __init__(self, stream):
        self.stream, self.seen = stream, b""

    def write(self, data):
        self.seen += data
        return self.stream.write(data)

    def flush(self):
        self.stream.flush()


def _write(stream, text):
    # Encode ourselves: the console code page must not decide whether an
    # error message can be printed.
    stream.write(text.encode("utf-8", "backslashreplace"))
    stream.flush()


def run(argv, stdin, stdout, stderr, ctx):
    if not argv:
        raise UsageError("missing arguments")
    if argv[0] in ("-h", "--help"):
        _write(stdout, USAGE)
        return EXIT_OK
    if argv[0] == "solve":
        if len(argv) == 4 and argv[2] == "-o":
            ctx["path"] = argv[1]
            return cmd_solve(argv[1], stdin, stdout, argv[3])
        if len(argv) != 2:
            raise UsageError("solve takes exactly one <plan> (and -o <answer>)")
        ctx["path"] = argv[1]
        return cmd_solve(argv[1], stdin, stdout)
    if argv[0] == "check":
        if len(argv) != 3:
            raise UsageError("check takes <plan> <answer>")
        ctx["path"] = argv[1]
        return cmd_check(argv[1], argv[2], stdin, stdout, stderr)
    if len(argv) != 1:
        raise UsageError("unknown command " + repr(argv[0]))
    if argv[0].startswith("-") and argv[0] != "-":
        raise UsageError("unknown option " + repr(argv[0]))
    ctx["path"] = argv[0]
    return cmd_solve(argv[0], stdin, stdout)


def main(argv=None, stdin=None, stdout=None, stderr=None):
    """Run the CLI. Streams are binary. Returns the exit code."""
    if argv is None:
        argv = sys.argv[1:]
    stderr = stderr if stderr is not None else sys.stderr.buffer
    ctx = {"path": "dagproof"}
    try:
        # inside the try: a missing standard stream must not give a traceback
        stdin = stdin if stdin is not None else sys.stdin.buffer
        stdout = stdout if stdout is not None else sys.stdout.buffer
        return run(list(argv), stdin, stdout, stderr, ctx)
    except PlanError as err:
        _write(stderr, err.format(ctx["path"]) + "\n")
        return EXIT_BROKEN
    except UsageError as err:
        _write(stderr, "dagproof: %s\n%s" % (err, USAGE))
        return EXIT_USAGE
    except BrokenPipeError:
        return EXIT_USAGE
    except Exception as err:   # never a traceback (SPEC section 2)
        try:
            _write(stderr, "%s:0:0: E900 internal error (%s)\n"
                   % (ctx["path"], err.__class__.__name__))
        except Exception:
            pass
        return EXIT_BROKEN


if __name__ == "__main__":
    try:
        code = main()
    except KeyboardInterrupt:
        code = 130
    sys.exit(code)
