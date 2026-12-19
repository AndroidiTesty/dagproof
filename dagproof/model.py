"""Statements to a checked plan (SPEC sections 1.2, 1.4 and 3.2).

Error order follows SPEC 1.5: after every line-level error (reader.py) come
the whole-file errors E105, E106 and E120 (all at 0:0), then the ambiguity
checks E201-E205, of which the one at the earliest (line, column) wins.
"""

from .errors import PlanError, did_you_mean
from .reader import Deadline, over_limit_error, statements

MAX_TASKS = 200_000
MAX_DEPS = 1_000_000


class Plan:
    """A plan whose tasks are numbered 0..n-1 in definition order."""

    __slots__ = ("names", "durations", "by", "deps", "deadline", "index")

    def __init__(self, names, durations, by, deps, deadline):
        self.names = names            # list of str
        self.durations = durations    # list of int
        self.by = by                  # list of int or None
        self.deps = deps              # list of list of int (the after lists)
        self.deadline = deadline      # int or None
        self.index = {name: i for i, name in enumerate(names)}

    def __len__(self):
        return len(self.names)

    def limit(self, i):
        """The tighter of the task's `by` and the plan's deadline, or None."""
        b = self.by[i]
        d = self.deadline
        if b is None:
            return d
        if d is None:
            return b
        return min(b, d)


def load(data):
    """Raw bytes of a plan file to a Plan. Raises PlanError."""
    err = over_limit_error(data, MAX_TASKS, MAX_DEPS)   # over-limit files fail fast, in bulk
    if err is not None:
        raise err
    return build(statements(data))


def build(stmts):
    tasks = []
    deadlines = []
    task_count = 0
    dep_count = 0
    for st in stmts:
        if isinstance(st, Deadline):
            deadlines.append(st)
            continue
        task_count += 1
        dep_count += len(st.deps)   # as written, duplicates included
        if task_count <= MAX_TASKS and dep_count <= MAX_DEPS:
            tasks.append(st)        # past a limit we only count (bounded memory)
    if task_count > MAX_TASKS:
        raise PlanError("E105", 0, 0, "%d tasks, the limit is %d" % (task_count, MAX_TASKS))
    if dep_count > MAX_DEPS:
        raise PlanError("E106", 0, 0, "%d dependencies, the limit is %d" % (dep_count, MAX_DEPS))
    if task_count == 0:
        raise PlanError("E120", 0, 0)

    errors = []
    first_def = {}      # name -> Task
    first_fold = {}     # lower-case name -> Task
    for t in tasks:
        prev = first_def.get(t.name)
        if prev is not None:
            errors.append(PlanError("E201", t.line, t.col,
                                    "%r, first defined on line %d" % (t.name, prev.line)))
            continue
        first_def[t.name] = t
        folded = t.name.lower()
        other = first_fold.get(folded)
        if other is not None:
            errors.append(PlanError("E204", t.line, t.col,
                                    "%r and %r on line %d" % (t.name, other.name, other.line)))
        else:
            first_fold[folded] = t
    for t in tasks:
        seen = set()
        for dep, col in t.deps:
            if dep in seen:
                errors.append(PlanError("E202", t.line, col, repr(dep)))
            seen.add(dep)
            if dep not in first_def:
                errors.append(PlanError("E203", t.line, col, dep))
    for d in deadlines[1:]:
        errors.append(PlanError("E205", d.line, 1, "first on line %d" % deadlines[0].line))
    if errors:
        err = min(errors, key=PlanError.key)
        if err.code == "E203":
            # the suggestion is worked out for the reported error only: a plan
            # with a million undefined names must not run difflib a million times
            dep = err.detail
            near = first_fold.get(dep.lower())
            hint = " (did you mean %r?)" % near.name if near is not None else \
                did_you_mean(dep, list(first_def))
            err = PlanError("E203", err.line, err.col, repr(dep) + hint)
        raise err

    names = [t.name for t in tasks]
    index = {name: i for i, name in enumerate(names)}
    deps = [[index[dep] for dep, _ in t.deps] for t in tasks]
    return Plan(names, [t.duration for t in tasks], [t.by for t in tasks], deps,
                deadlines[0].value if deadlines else None)
