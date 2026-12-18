"""The solver (SPEC section 4). No recursion; every step is O(tasks + deps).

1. Kahn's algorithm gives a topological order. Tasks it cannot order lie on
   or behind a cycle; the cycle is extracted from them by an iterative walk.
   A cycle takes priority over every other answer.
2. In topological order: earliest start = the largest end among the task's
   dependencies (0 if none), end = start + duration, and a predecessor
   pointer to the dependency that ends last. Following the pointers from any
   task gives a chain whose durations sum to that task's end: the longest
   path into the task, which is the proof that it cannot end earlier.
3. Every task whose end exceeds its limit misses the deadline; the chain to
   it is the proof.

Ties are broken by task name, never by line order, so reordering the lines
of a plan does not change the answer.
"""

from collections import deque


class Feasible:
    __slots__ = ("start", "end", "makespan", "critical_path")

    def __init__(self, start, end, makespan, critical_path):
        self.start = start
        self.end = end
        self.makespan = makespan
        self.critical_path = critical_path      # list of task indices


class Cycle:
    __slots__ = ("cycle",)

    def __init__(self, cycle):
        self.cycle = cycle                      # list of task indices


class DeadlineMissed:
    __slots__ = ("task", "limit", "chain", "length")

    def __init__(self, task, limit, chain, length):
        self.task = task
        self.limit = limit
        self.chain = chain                      # list of task indices
        self.length = length


def topological_order(plan):
    """Kahn's algorithm. Returns (order, leftover): leftover lists the tasks
    that could not be ordered (empty if and only if the plan has no cycle)."""
    n = len(plan)
    deps = plan.deps
    indegree = [len(d) for d in deps]
    dependents = [[] for _ in range(n)]
    for t in range(n):
        for d in deps[t]:
            dependents[d].append(t)
    queue = deque(t for t in range(n) if indegree[t] == 0)
    order = []
    while queue:
        t = queue.popleft()
        order.append(t)
        for s in dependents[t]:
            indegree[s] -= 1
            if indegree[s] == 0:
                queue.append(s)
    leftover = [t for t in range(n) if indegree[t] > 0]
    return order, leftover


def find_cycle(plan, leftover):
    """A cycle inside the tasks Kahn could not order.

    Every leftover task has at least one dependency that is also leftover
    (otherwise Kahn would have ordered it), so walking from a leftover task to
    a leftover dependency must eventually revisit a task. The walk visits each
    task at most once. Returned in SPEC order: each task is in the after list
    of the next, the last in the after list of the first, starting at the
    smallest name.
    """
    names = plan.names
    left = set(leftover)
    position = {}               # task -> index in walk
    walk = []
    t = min(leftover, key=names.__getitem__)
    while t not in position:
        position[t] = len(walk)
        walk.append(t)
        t = min((d for d in plan.deps[t] if d in left), key=names.__getitem__)
    cycle = walk[position[t]:]  # cycle[i+1] is in the after list of cycle[i]
    cycle.reverse()             # now cycle[i] is in the after list of cycle[i+1]
    first = min(range(len(cycle)), key=lambda i: names[cycle[i]])
    return cycle[first:] + cycle[:first]


def _later(a_end, a_name, b_end, b_name):
    """True if a should be preferred over b: later end, then smaller name."""
    return a_end > b_end or (a_end == b_end and a_name < b_name)


def chain_to(pred, t):
    chain = []
    while t >= 0:
        chain.append(t)
        t = pred[t]
    chain.reverse()
    return chain


def solve(plan):
    order, leftover = topological_order(plan)
    if leftover:
        return Cycle(find_cycle(plan, leftover))

    n = len(plan)
    names = plan.names
    durations = plan.durations
    start = [0] * n
    end = [0] * n
    pred = [-1] * n
    for t in order:
        best = -1
        s = 0
        for d in plan.deps[t]:
            if best < 0 or _later(end[d], names[d], s, names[best]):
                best = d
                s = end[d]
        start[t] = s
        end[t] = s + durations[t]
        pred[t] = best

    worst = -1
    worst_over = 0
    for t in range(n):
        limit = plan.limit(t)
        if limit is not None and end[t] > limit:
            over = end[t] - limit
            if worst < 0 or over > worst_over or (over == worst_over and names[t] < names[worst]):
                worst = t
                worst_over = over
    if worst >= 0:
        return DeadlineMissed(worst, plan.limit(worst), chain_to(pred, worst), end[worst])

    last = 0
    for t in range(1, n):
        if _later(end[t], names[t], end[last], names[last]):
            last = t
    return Feasible(start, end, end[last], chain_to(pred, last))
