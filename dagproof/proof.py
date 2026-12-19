"""Answer JSON (SPEC section 4) with a fixed key order.

Keys appear in the order the SPEC lists them; schedule entries appear in the
order the tasks are defined in the plan. One key per line, one schedule entry
per line, so the answer is easy to read and to diff.
"""

import json

from .solve import Cycle, DeadlineMissed, Feasible

VERSION = 1


def answer(plan, result):
    """The answer as a list of (key, value) pairs in output order."""
    names = plan.names
    if isinstance(result, Feasible):
        schedule = [(names[t], [result.start[t], result.end[t]]) for t in range(len(plan))]
        return [
            ("dagproof", VERSION),
            ("status", "feasible"),
            ("makespan", result.makespan),
            ("schedule", schedule),
            ("critical_path", [names[t] for t in result.critical_path]),
        ]
    if isinstance(result, Cycle):
        return [
            ("dagproof", VERSION),
            ("status", "infeasible"),
            ("reason", "cycle"),
            ("cycle", [names[t] for t in result.cycle]),
        ]
    if isinstance(result, DeadlineMissed):
        return [
            ("dagproof", VERSION),
            ("status", "infeasible"),
            ("reason", "deadline"),
            ("task", names[result.task]),
            ("limit", result.limit),
            ("chain", [names[t] for t in result.chain]),
            ("length", result.length),
            ("over", result.over),
            ("fix", _fix(plan, result)),
        ]
    raise TypeError("unknown result " + type(result).__name__)


def _fix(plan, result):
    """SPEC 4.2: only the dates that must move, deadline first, then the
    `by` dates in the order the tasks are defined."""
    fix = {}
    if result.fix_deadline is not None:
        fix["deadline"] = result.fix_deadline
    if result.fix_by:
        fix["by"] = {plan.names[t]: value for t, value in result.fix_by}
    return fix


def render(plan, result):
    """The answer as JSON text ending with a newline."""
    out = ["{"]
    pairs = answer(plan, result)
    for i, (key, value) in enumerate(pairs):
        comma = "," if i < len(pairs) - 1 else ""
        if key == "schedule":
            out.append('  "schedule": {')
            for j, (name, span) in enumerate(value):
                sep = "," if j < len(value) - 1 else ""
                out.append("    %s: [%d, %d]%s" % (json.dumps(name), span[0], span[1], sep))
            out.append("  }" + comma)
        else:
            out.append("  %s: %s%s" % (json.dumps(key), json.dumps(value), comma))
    out.append("}")
    return "\n".join(out) + "\n"
