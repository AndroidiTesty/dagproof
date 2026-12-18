"""Statements to a checked plan (SPEC sections 1.2, 1.4 and 3.2).

Limits E105 and E106 are counted while the statements stream in, so they are
reported in file order together with syntax errors. E120 comes after the
whole file has been read. The ambiguity checks E201-E205 run last; if several
apply, the one at the earliest (line, column) is reported.
"""

from .errors import PlanError
from .reader import Deadline, read_lines, statements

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
    return build(statements(read_lines(data)))


def build(stmts):
    tasks = []
    deadlines = []
    dep_count = 0
    for st in stmts:
        if isinstance(st, Deadline):
            deadlines.append(st)
            continue
        tasks.append(st)
        if len(tasks) > MAX_TASKS:
            raise PlanError("E105", st.line, st.kwcol,
                            "the limit is %d" % MAX_TASKS)
        dep_count += len(st.deps)
        if dep_count > MAX_DEPS:
            over = len(st.deps) - (dep_count - MAX_DEPS)   # 0-based index of the first one over
            raise PlanError("E106", st.line, st.deps[over][1], "the limit is %d" % MAX_DEPS)
    if not tasks:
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
                hint = ""
                near = first_fold.get(dep.lower())
                if near is not None:
                    hint = " (did you mean %r?)" % near.name
                errors.append(PlanError("E203", t.line, col, repr(dep) + hint))
    for d in deadlines[1:]:
        errors.append(PlanError("E205", d.line, d.col, "first on line %d" % deadlines[0].line))
    if errors:
        raise min(errors, key=PlanError.key)

    names = [t.name for t in tasks]
    index = {name: i for i, name in enumerate(names)}
    deps = [[index[dep] for dep, _ in t.deps] for t in tasks]
    return Plan(names, [t.duration for t in tasks], [t.by for t in tasks], deps,
                deadlines[0].value if deadlines else None)
