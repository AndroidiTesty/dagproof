"""A small proof verifier written from SPEC sections 4 and 5, used only by
the tests. It does not import the solver, the reader or the model: plans are
given as plain data (or parsed by `parse_simple`, a deliberately naive parser
for the well-formed plans the tests generate).

graph = {"tasks": {name: (duration, by_or_None, [dep, ...])}, "deadline": int_or_None}
"""


def parse_simple(text):
    """Naive positional parser for well-formed test plans (no error handling)."""
    tasks = {}
    deadline = None
    for raw in text.splitlines():
        toks = raw.split("#", 1)[0].replace(",", " , ").split()
        if not toks:
            continue
        if toks[0] == "deadline":
            deadline = int(toks[1][:-1])
            continue
        name, dur, rest = toks[1], int(toks[2][:-1]), toks[3:]
        deps, by = [], None
        if rest and rest[0] == "after":
            deps.append(rest[1])
            rest = rest[2:]
            while rest and rest[0] == ",":
                deps.append(rest[1])
                rest = rest[2:]
        if rest:
            by = int(rest[1][:-1])
        tasks[name] = (dur, by, deps)
    return {"tasks": tasks, "deadline": deadline}


def is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def limit_of(graph, name):
    by = graph["tasks"][name][1]
    dl = graph["deadline"]
    if by is None:
        return dl
    if dl is None:
        return by
    return min(by, dl)


def check_chain(graph, chain):
    """Each element a task, each in the after list of the next. Returns sum."""
    tasks = graph["tasks"]
    assert isinstance(chain, list) and chain, "chain must be a non-empty list"
    for name in chain:
        assert name in tasks, "unknown task %r" % name
    for a, b in zip(chain, chain[1:]):
        assert a in tasks[b][2], "%r is not in the after list of %r" % (a, b)
    return sum(tasks[n][0] for n in chain)


def verify(graph, ans):
    """Raise AssertionError unless `ans` is a valid answer for `graph`."""
    tasks = graph["tasks"]
    assert ans.get("dagproof") == 1
    status = ans.get("status")
    if status == "feasible":
        sched = ans["schedule"]
        assert set(sched) == set(tasks), "schedule keys differ from plan tasks"
        for name, span in sched.items():
            assert isinstance(span, list) and len(span) == 2
            s, e = span
            assert is_int(s) and is_int(e) and s >= 0
            assert e == s + tasks[name][0], "end != start + duration for %r" % name
            for d in tasks[name][2]:
                assert sched[d][1] <= s, "%r starts before %r ends" % (name, d)
            lim = limit_of(graph, name)
            if lim is not None:
                assert e <= lim, "%r ends after its limit" % name
        makespan = ans["makespan"]
        assert is_int(makespan)
        assert makespan == max(span[1] for span in sched.values())
        assert check_chain(graph, ans["critical_path"]) == makespan
        return
    assert status == "infeasible"
    if ans["reason"] == "cycle":
        cyc = ans["cycle"]
        assert isinstance(cyc, list) and cyc
        assert len(set(cyc)) == len(cyc), "cycle repeats a task"
        check_chain(graph, cyc)
        assert cyc[-1] in tasks[cyc[0]][2], "cycle is not closed"
        return
    assert ans["reason"] == "deadline"
    task = ans["task"]
    assert task in tasks
    lim = limit_of(graph, task)
    assert lim is not None and ans["limit"] == lim
    chain = ans["chain"]
    assert chain[-1] == task
    length = check_chain(graph, chain)
    assert is_int(ans["length"]) and ans["length"] == length
    assert length > lim
    if "over" in ans or "fix" in ans:
        verify_over_and_fix(graph, ans)


def earliest_ends(graph):
    """Longest chain into every task by plain relaxation (n rounds at most),
    or None if the plan has a cycle. Slow on purpose: a third way to the
    same numbers, only for the small plans the tests generate."""
    tasks = graph["tasks"]
    end = {n: tasks[n][0] for n in tasks}
    for _ in range(len(tasks) + 1):
        changed = False
        for n, (dur, by, deps) in tasks.items():
            e = max([end[d] for d in deps] + [0]) + dur
            if e > end[n]:
                end[n] = e
                changed = True
        if not changed:
            return end
    return None


def verify_over_and_fix(graph, ans):
    """SPEC 4.2 (v1.2): over = largest earliest end minus limit; fix = the
    deadline moved to the largest end if it is passed, every missed by moved
    to its task's earliest end, nothing else."""
    tasks = graph["tasks"]
    end = earliest_ends(graph)
    assert end is not None, "over/fix on a plan with a cycle"
    over = max(end[n] - limit_of(graph, n) for n in tasks if limit_of(graph, n) is not None)
    assert is_int(ans["over"]) and ans["over"] == over, "wrong over"
    want = {}
    dl = graph["deadline"]
    if dl is not None and max(end.values()) > dl:
        want["deadline"] = max(end.values())
    by = {n: end[n] for n, (dur, b, deps) in tasks.items() if b is not None and end[n] > b}
    if by:
        want["by"] = by
    assert ans["fix"] == want, "wrong fix %r, want %r" % (ans["fix"], want)
