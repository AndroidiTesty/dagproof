"""Baseline: what Python's own graphlib catches on our held-out plans.

    python tools/graphlib_baseline.py          committed and quickly regenerated plans
    python tools/graphlib_baseline.py --all    also the two round-2 plans that need
                                               the slow regeneration (about 95 s)
    python tools/graphlib_baseline.py -v       one line per plan

Three classes only, taken from the sealed expectations of held-out rounds 1
and 2 (tests/heldout/*/expected.json):

    cycle       expected answer: infeasible, reason "cycle"
    undefined   expected error E203 (`after` names a task that is never defined)
    duplicate   expected error E201 (the same task is defined twice)

graphlib side: every `task` line is read with a deliberately simple parser
(name, then the names between `after` and `by`), each task is added with
TopologicalSorter.add(name, *deps), and static_order() is run. graphlib can
only raise CycleError; an unknown name becomes a new node and a second
definition is merged into the first, both silently. "Rejected" means
graphlib raised an error for the plan.

dagproof side: `solve` on the same file; "caught" means the exit code and
the error code (or the reason "cycle") are the ones the sealed set expects.
"""

import argparse
import graphlib
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from dagproof.__main__ import main  # noqa: E402

HELDOUT = os.path.join(ROOT, "tests", "heldout")
CLASSES = ("cycle", "undefined", "duplicate")


def classify(exp):
    if exp.get("exit") == 1 and exp.get("reason") == "cycle":
        return "cycle"
    code = exp.get("code") or (exp.get("error") or {}).get("code")
    return {"E203": "undefined", "E201": "duplicate"}.get(code)


def cases():
    """(round, name, class, expected code or 'cycle', committed path or None)."""
    out = []
    with open(os.path.join(HELDOUT, "round1", "expected.json"), encoding="utf-8") as f:
        r1 = json.load(f)
    for name, exp in r1.items():
        cls = classify(exp)
        if cls:
            out.append(("round1", name, cls, exp.get("code", "cycle")))
    with open(os.path.join(HELDOUT, "round2", "expected.json"), encoding="utf-8") as f:
        r2 = json.load(f)["solve"]
    for name, exp in r2.items():
        cls = classify(exp)
        if cls:
            out.append(("round2", exp["plan"], cls, (exp.get("error") or {}).get("code", "cycle")))
    return out


def plan_path(rnd, name, slow):
    """Path of the plan, regenerating files over 1 MB with the sealed gen.py."""
    p = os.path.join(HELDOUT, rnd, name)
    if os.path.exists(p):
        return p
    if rnd == "round1":
        from tests.test_heldout import GeneratedSet      # fast (about 1 s)
        return GeneratedSet.path(name)
    if not slow:
        return None
    from tests.test_heldout_round2 import GeneratedSet   # slow (about 95 s)
    return GeneratedSet.path(name)


def naive_graph(data):
    """task name -> list of `after` names, one entry per `task` line, in file order."""
    text = data.decode("utf-8", "replace").lstrip("﻿")
    lines = []
    for line in text.splitlines():
        toks = line.split("#", 1)[0].split()
        if len(toks) < 3 or toks[0] != "task":
            continue
        rest = toks[3:]
        if len(rest) >= 2 and rest[-2] == "by":
            rest = rest[:-2]
        deps = []
        if rest and rest[0] == "after":
            deps = [d.strip() for d in " ".join(rest[1:]).split(",") if d.strip()]
        lines.append((toks[1], deps))
    return lines


def graphlib_rejects(data):
    ts = graphlib.TopologicalSorter()
    for name, deps in naive_graph(data):
        ts.add(name, *deps)
    try:
        list(ts.static_order())
    except graphlib.CycleError:
        return True
    return False


def dagproof_catches(data, want):
    out, err = io.BytesIO(), io.BytesIO()
    code = main(["solve", "-"], io.BytesIO(data), out, err)
    if want == "cycle":
        return code == 1 and json.loads(out.getvalue()).get("reason") == "cycle"
    first = err.getvalue().decode("utf-8").split("\n", 1)[0]
    return code == 2 and (" %s " % want) in first


def measure(slow=False):
    """{class: {"cases", "graphlib", "dagproof", "skipped"}} and per-plan rows."""
    totals = {c: {"cases": 0, "graphlib": 0, "dagproof": 0, "skipped": 0} for c in CLASSES}
    rows = []
    for rnd, name, cls, want in cases():
        path = plan_path(rnd, name, slow)
        if path is None:
            totals[cls]["skipped"] += 1
            rows.append((rnd, name, cls, None, None))
            continue
        with open(path, "rb") as f:
            data = f.read()
        g, d = graphlib_rejects(data), dagproof_catches(data, want)
        t = totals[cls]
        t["cases"] += 1
        t["graphlib"] += g
        t["dagproof"] += d
        rows.append((rnd, name, cls, g, d))
    return totals, rows


def main_cli(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--all", action="store_true",
                    help="regenerate the big round-2 plans too (about 95 s)")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)
    totals, rows = measure(slow=args.all)
    if args.verbose:
        for rnd, name, cls, g, d in rows:
            if g is None:
                print("%-6s %-10s %-45s skipped (run with --all)" % (rnd, cls, name))
            else:
                why = " (CycleError)" if g and cls != "cycle" else ""
                print("%-6s %-10s %-45s graphlib %-8s dagproof %s%s" % (
                    rnd, cls, name, "rejects" if g else "accepts",
                    "catches" if d else "MISSES", why))
    print("class       plans  graphlib rejects  dagproof catches")
    for c in CLASSES:
        t = totals[c]
        note = "  (%d skipped, run with --all)" % t["skipped"] if t["skipped"] else ""
        print("%-10s  %5d  %16d  %16d%s" % (c, t["cases"], t["graphlib"], t["dagproof"], note))
    print("graphlib raises only CycleError: a rejection outside the cycle class is a cycle"
          " in the same plan, not the undefined name or the duplicate.")
    return 0


if __name__ == "__main__":
    sys.exit(main_cli())
