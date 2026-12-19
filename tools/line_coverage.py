"""Line coverage of dagproof/ with the standard library only (`trace`).

    python tools/line_coverage.py            # runs the default test suite under trace
    python tools/line_coverage.py --min 95   # exit 1 if the total is below 95 %

It counts the lines the tests execute in this process. Tests that start
`python -m dagproof` as a separate process (tests/test_cli_process.py,
tests/test_build.py) run the same code, but trace does not see inside the
child, so the number is a lower bound. A line counts as executable when
`trace` finds it in the compiled code (the same rule as `python -m trace
--missing`): docstrings, blank lines and comments are not counted.
"""

import os
import sys
import trace
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PKG = os.path.join(ROOT, "dagproof")


def executable_lines(path):
    # trace's own finder: the line numbers of the code objects in the file
    # (line 0 is the module object itself, not a line of the file)
    return set(trace._find_executable_linenos(path)) - {0}


def measure():
    # tests/test_coverage.py runs this script; inside the traced run it skips
    # itself, and the slow tests stay off (they would take far longer traced)
    os.environ["DAGPROOF_COVERAGE_RUN"] = "1"
    os.environ.pop("DAGPROOF_SLOW", None)
    sys.path.insert(0, ROOT)
    for name in list(sys.modules):
        if name == "dagproof" or name.startswith("dagproof."):
            del sys.modules[name]      # import again under the tracer
    tracer = trace.Trace(count=1, trace=0,
                         ignoredirs=[sys.prefix, sys.exec_prefix])
    devnull = open(os.devnull, "w")

    def run():
        # discovery imports dagproof: it must happen under the tracer too,
        # or the module-level lines (imports, def, constants) count as missed
        suite = unittest.defaultTestLoader.discover(os.path.join(ROOT, "tests"), top_level_dir=ROOT)
        return unittest.TextTestRunner(stream=devnull, verbosity=0).run(suite)

    result = tracer.runfunc(run)
    devnull.close()
    counts = tracer.results().counts
    rows = []
    for fn in sorted(os.listdir(PKG)):
        if not fn.endswith(".py"):
            continue
        path = os.path.join(PKG, fn)
        lines = executable_lines(path)
        hit = {ln for (f, ln), n in counts.items()
               if n and os.path.normcase(os.path.abspath(f)) == os.path.normcase(path)}
        rows.append((fn, len(lines & hit), len(lines), sorted(lines - hit)))
    return result, rows


def main(argv):
    minimum = None
    if argv[:1] == ["--min"] and len(argv) == 2:
        minimum = float(argv[1])
    elif argv:
        print(__doc__)
        return 2
    result, rows = measure()
    total_hit = sum(r[1] for r in rows)
    total = sum(r[2] for r in rows)
    for fn, hit, n, missing in rows:
        print("%-16s %4d / %4d  %5.1f %%  missing: %s" % (
            fn, hit, n, 100.0 * hit / n if n else 100.0,
            ", ".join(map(str, missing)) or "-"))
    pct = 100.0 * total_hit / total
    print("%-16s %4d / %4d  %5.1f %%" % ("total", total_hit, total, pct))
    if not result.wasSuccessful():
        print("the test suite failed under trace")
        return 1
    if minimum is not None and pct < minimum:
        print("below the minimum of %.1f %%" % minimum)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
