"""Baseline: how would you check a schedule without dagproof?

    python tools/proof_baseline.py          the table, a few seconds
    python tools/proof_baseline.py -v       also how the cases were made

Two usual ways to check a schedule you did not make yourself, against
`dagproof check`, on random plans (seed 4207, 150 plans of 4 to 30 tasks,
no deadline):

    diff        compare it with the solver's own output; accept only an
                identical answer
    no proof    check the schedule itself: every task once, end = start +
                duration, no task before its dependencies, makespan = the
                last end; nothing about whether it is the shortest
    own solver  recompute the shortest length with a second solver you
                trust (here shortest_length(): longest path in definition
                order) and accept a consistent schedule only if its makespan
                is that length; needs that second solver, and on a mistake it
                says only "different length", not where
    dagproof    `python -m dagproof check <plan> <answer>`, exit 0 = accept

Two kinds of answer, made from the solver's answer for each plan:

    valid alternative   one task that has slack moves later by 1 day up to
                        its slack; still a correct schedule with a correct
                        proof (one per plan that has a task with slack)
    false "shortest"    the whole schedule moves 1 to 5 days later and the
                        makespan grows with it; the critical path stays as
                        it was, so the answer claims that a longer schedule
                        is the shortest possible (one per plan)

A mistake is a valid alternative rejected (false alarm) or a false claim
accepted (missed). The forged answers are constructed, not collected from
real use. tests/test_readme_claims.py runs measure() and compares it with
the table in README.md.
"""

import argparse
import io
import json
import os
import random
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from dagproof.__main__ import main  # noqa: E402

SEED, PLANS = 4207, 150
METHODS = ("diff", "no proof", "own solver", "dagproof")
KINDS = ("valid alternative", "false shortest")


def plan_text(rng, n):
    lines = []
    for i in range(n):
        deps = ["t%d" % j for j in range(i) if rng.random() < min(0.5, 2.5 / max(i, 1))]
        d = rng.randint(0, 9)
        lines.append("task t%d %dd" % (i, d) + (" after " + ", ".join(deps) if deps else ""))
    return "\n".join(lines) + "\n"


def parse(text):
    """task -> (duration, [dependencies]); our own reader, not dagproof's."""
    tasks = {}
    for line in text.splitlines():
        head, _, after = line.partition(" after ")
        _, name, dur = head.split()
        tasks[name] = (int(dur[:-1]), [x.strip() for x in after.split(",")] if after else [])
    return tasks


def no_proof_ok(tasks, ans):
    """The schedule is consistent; nothing about optimality."""
    s = ans["schedule"]
    if set(s) != set(tasks):
        return False
    for name, (dur, deps) in tasks.items():
        a, b = s[name]
        if a < 0 or b - a != dur or any(a < s[d][1] for d in deps):
            return False
    return ans["makespan"] == max([b for _, b in s.values()] or [0])


def shortest_length(tasks):
    """Our own solver for the own-solver method: the longest dependency chain.
    plan_text() makes every task depend only on tasks defined before it, so
    one pass in definition order is a topological order."""
    end = {}
    for name, (dur, deps) in tasks.items():
        end[name] = max([end[d] for d in deps] or [0]) + dur
    return max(end.values() or [0])


def own_solver_ok(tasks, ans):
    """A consistent schedule whose makespan is the shortest our solver finds."""
    return no_proof_ok(tasks, ans) and ans["makespan"] == shortest_length(tasks)


def dagproof_ok(plan_path, ans, tmp):
    ans_path = os.path.join(tmp, "answer.json")
    with open(ans_path, "w", encoding="utf-8") as f:
        json.dump(ans, f)
    return main(["check", plan_path, ans_path], io.BytesIO(), io.BytesIO(), io.BytesIO()) == 0


def cases(rng, sol, tasks):
    """[(kind, answer)] for one plan, drawing from rng in a fixed order."""
    out = []
    s = sol["schedule"]
    succ = {n: [m for m, (_, ds) in tasks.items() if n in ds] for n in tasks}
    slack = {n: min([s[m][0] for m in succ[n]] or [sol["makespan"]]) - s[n][1] for n in tasks}
    movable = [n for n in tasks if slack[n] > 0]
    if movable:
        n = rng.choice(movable)
        k = rng.randint(1, slack[n])
        alt = json.loads(json.dumps(sol))
        alt["schedule"][n] = [s[n][0] + k, s[n][1] + k]
        out.append(("valid alternative", alt))
    k = rng.randint(1, 5)
    fake = json.loads(json.dumps(sol))
    fake["schedule"] = {m: [a + k, b + k] for m, (a, b) in s.items()}
    fake["makespan"] = sol["makespan"] + k
    out.append(("false shortest", fake))
    return out


def measure(seed=SEED, plans=PLANS):
    """{kind: {"cases": n, method: mistakes}}."""
    rng = random.Random(seed)
    res = {k: dict({"cases": 0}, **{m: 0 for m in METHODS}) for k in KINDS}
    with tempfile.TemporaryDirectory() as tmp:
        plan_path = os.path.join(tmp, "plan.plan")
        for _ in range(plans):
            text = plan_text(rng, rng.randint(4, 30))
            with open(plan_path, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            out = io.BytesIO()
            code = main(["solve", plan_path], io.BytesIO(), out, io.BytesIO())
            if code != 0:
                raise AssertionError("a random acyclic plan was not solved: exit %d" % code)
            sol = json.loads(out.getvalue().decode("utf-8"))
            tasks = parse(text)
            for kind, ans in cases(rng, sol, tasks):
                accepted = {"diff": ans == sol, "no proof": no_proof_ok(tasks, ans),
                            "own solver": own_solver_ok(tasks, ans),
                            "dagproof": dagproof_ok(plan_path, ans, tmp)}
                r = res[kind]
                r["cases"] += 1
                for m in METHODS:
                    wrong = not accepted[m] if kind == "valid alternative" else accepted[m]
                    r[m] += wrong
    return res


def main_cli(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)
    if args.verbose:
        print(__doc__)
    res = measure()
    va, fs = res["valid alternative"], res["false shortest"]
    print("seed %d, %d random plans of 4-30 tasks" % (SEED, PLANS))
    print("%-10s  %-30s  %s" % ("method", "valid alternatives rejected",
                                "false 'shortest' claims accepted"))
    for m in METHODS:
        print("%-10s  %-30s  %s" % (m, "%d of %d" % (va[m], va["cases"]),
                                    "%d of %d" % (fs[m], fs["cases"])))
    return 0


if __name__ == "__main__":
    sys.exit(main_cli())
