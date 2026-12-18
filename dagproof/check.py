"""Independent answer checker for dagproof SPEC v1, section 5.

Written by a separate author from SPEC.md only, without seeing the solver.
It reads the plan with its own reader (check_reader.py) and never imports
solver modules (reader, model, solve, proof): see tests/test_check.py.

check(plan, answer) -> None, or raises CheckFail(code, message).
plan is (tasks, deadline) as returned by plan.parse_*; tasks = {name: (dur, [deps], by)}.
Runs in O(tasks + dependencies + answer size), iteratively, integers only
(bool and float are rejected, strings are rejected).

Failure codes (one per distinct condition):
  C101 answer is not a JSON object
  C102 "dagproof" is missing or is not the integer 1
  C103 "status" is missing or is not "feasible" / "infeasible"
  C104 a duplicate key in the top-level object or in "schedule"
  C105 a number has more than 20 digits (valid JSON, but no valid value is that large)
 feasible
  C110 "schedule" is missing or not an object
  C111 a plan task is missing from "schedule"
  C112 "schedule" has a key that is not a plan task
  C113 a schedule entry is not a list of exactly two elements
  C114 a schedule start/end is not a JSON integer
  C115 a schedule start/end is negative
  C116 end != start + duration
  C117 a task starts before a task in its after list ends
  C118 a task ends after its limit (tighter of its by and the deadline)
  C119 "makespan" is missing or not a JSON integer
  C120 "makespan" != the largest end
  C121 "critical_path" is missing, not a list, empty, or has a non-string element
  C122 a critical_path element is not a plan task
  C123 a critical_path element is not in the after list of the next one
  C124 critical_path durations do not sum to makespan
  C125 the plan has a cycle (only possible with 0-day tasks), so "feasible" is wrong
 infeasible
  C130 "reason" is missing or not "cycle" / "deadline"
  C131 "cycle" is missing, not a list, empty, or has a non-string element
  C132 a cycle element is not a plan task
  C133 a task repeats in the cycle
  C134 a cycle element is not in the after list of the next (last -> first included)
  C140 "task" is missing, not a string, or not a plan task
  C141 the task has neither its own by nor a plan deadline (no limit)
  C142 "limit" is missing or not a JSON integer
  C143 "limit" != tighter of the task's by and the plan deadline
  C144 "chain" is missing, not a list, empty, or has a non-string element
  C145 a chain element is not a plan task
  C146 a chain element is not in the after list of the next one
  C147 the chain does not end with "task"
  C148 "length" is missing or not a JSON integer
  C149 "length" != sum of the chain's durations
  C150 "length" <= "limit" (proves nothing)
  C151 a task repeats in the chain (a chain round a cycle proves nothing)

Decisions where SPEC section 5 leaves room:
- The feasible schedule is not required to be the earliest-start one (section 5
  does not list it); any valid schedule with a matching makespan/proof passes.
- C125 is an extra guard: a plan whose cycle consists only of 0-day tasks admits
  a schedule meeting every listed condition, but SPEC 3.2/4.2 says such a plan is
  infeasible. It is detected only on the edges a->b where both tasks share the
  same start and a lasts 0 days (any other cycle already fails C117).
- A "deadline" answer for a plan that also has a cycle is accepted (it is still a
  valid proof); section 5 does not require the cycle to win.
- Duplicate keys (only detectable when the JSON was loaded with
  load_answer / object_pairs_hook) fail with C104.
- (SPEC 5.1, added after held-out round 2) A deadline chain must list distinct
  tasks (C151); an integer with more than 20 digits is valid JSON and fails
  with C105 where a number is required (exit 1, not a usage error).
"""

import json
import os

from . import check_reader as _plan


class CheckFail(Exception):
    def __init__(self, code, message):
        super().__init__(f"{code} {message}")
        self.code = code
        self.message = message


class JsonObject(dict):
    """dict that remembers keys seen more than once while loading."""
    duplicate_keys = ()


def _pairs_hook(pairs):
    obj = JsonObject()
    dups = []
    for k, v in pairs:
        if k in obj:
            dups.append(k)
        obj[k] = v
    if dups:
        obj.duplicate_keys = tuple(dups)
    return obj


def _no_constant(name):
    raise ValueError(f"{name} is not valid JSON")


class HugeInt:
    """A JSON integer with more than MAX_INT_DIGITS digits. It is valid JSON
    (SPEC 5.1, "Long integers"), so it must not become a usage error; it is
    kept as this marker and fails with C105 where a number is required.
    Python 3.11+ refuses int() on strings over 4300 digits, so such a number
    is never converted."""
    __slots__ = ("digits",)

    def __init__(self, digits):
        self.digits = digits


MAX_INT_DIGITS = 20     # the largest valid value, 2e14, has 15 digits


def _parse_int(s):
    digits = len(s) - (s[0] == "-")
    if digits > MAX_INT_DIGITS:
        return HugeInt(digits)
    return int(s)


def load_answer(text):
    """Strict JSON load: keeps duplicate-key info, rejects NaN/Infinity. Raises ValueError."""
    try:
        return json.loads(text, object_pairs_hook=_pairs_hook, parse_constant=_no_constant,
                          parse_int=_parse_int)
    except RecursionError:
        raise ValueError("JSON nested too deeply")


def _is_int(x):
    if type(x) is HugeInt:
        _fail("C105", f"a number with {x.digits} digits; no value in a valid answer is that large")
    return type(x) is int


def _fail(code, msg):
    raise CheckFail(code, msg)


def _dups(obj, where):
    d = getattr(obj, "duplicate_keys", ())
    if d:
        _fail("C104", f"duplicate key {d[0]!r} in {where}")


class _Edges:
    """Answers 'a is in the after list of b' with per-task sets built lazily (O(E) total)."""
    def __init__(self, tasks):
        self.tasks = tasks
        self.cache = {}

    def has(self, a, b):
        s = self.cache.get(b)
        if s is None:
            s = set(self.tasks[b][1])
            self.cache[b] = s
        return a in s


def _name_list(ans, key, code_shape, code_task, tasks):
    lst = ans.get(key)
    if type(lst) is not list or not lst:
        _fail(code_shape, f"{key!r} must be a non-empty list of task names")
    for x in lst:
        if type(x) is not str:
            _fail(code_shape, f"{key!r} has a non-string element")
        if x not in tasks:
            _fail(code_task, f"{key!r} names unknown task {x!r}")
    return lst


def _chain(lst, key, code, edges):
    for i in range(len(lst) - 1):
        if not edges.has(lst[i], lst[i + 1]):
            _fail(code, f"{key!r}: {lst[i]!r} is not in the after list of {lst[i + 1]!r}")


def _limit(tasks, deadline, name):
    by = tasks[name][2]
    if by is None:
        return deadline
    if deadline is None:
        return by
    return min(by, deadline)


def check(plan, answer):
    tasks, deadline = plan
    if not isinstance(answer, dict):
        _fail("C101", "answer is not a JSON object")
    _dups(answer, "the answer object")
    if not (_is_int(answer.get("dagproof")) and answer.get("dagproof") == 1):
        _fail("C102", "'dagproof' must be the integer 1")
    status = answer.get("status")
    if status == "feasible":
        _check_feasible(tasks, deadline, answer)
    elif status == "infeasible":
        reason = answer.get("reason")
        if reason == "cycle":
            _check_cycle(tasks, answer)
        elif reason == "deadline":
            _check_deadline(tasks, deadline, answer)
        else:
            _fail("C130", "'reason' must be 'cycle' or 'deadline'")
    else:
        _fail("C103", "'status' must be 'feasible' or 'infeasible'")


def _check_feasible(tasks, deadline, ans):
    sched = ans.get("schedule")
    if not isinstance(sched, dict):
        _fail("C110", "'schedule' must be an object")
    _dups(sched, "'schedule'")
    for name in sched:
        if name not in tasks:
            _fail("C112", f"'schedule' has unknown task {name!r}")
    for name in tasks:
        if name not in sched:
            _fail("C111", f"task {name!r} is missing from 'schedule'")
    largest = None
    for name, (dur, deps, by) in tasks.items():
        e = sched[name]
        if type(e) is not list or len(e) != 2:
            _fail("C113", f"schedule entry of {name!r} must be [start, end]")
        s, t = e
        if not (_is_int(s) and _is_int(t)):
            _fail("C114", f"schedule entry of {name!r} must hold JSON integers")
        if s < 0 or t < 0:
            _fail("C115", f"schedule entry of {name!r} is negative")
        if t != s + dur:
            _fail("C116", f"{name!r}: end {t} != start {s} + duration {dur}")
        lim = _limit(tasks, deadline, name)
        if lim is not None and t > lim:
            _fail("C118", f"{name!r} ends on day {t}, after its limit {lim}")
        if largest is None or t > largest:
            largest = t
    # entries are validated for every task now; check precedence
    for name, (dur, deps, by) in tasks.items():
        s = sched[name][0]
        for d in deps:
            if s < sched[d][1]:
                _fail("C117", f"{name!r} starts on day {s} before {d!r} ends on day {sched[d][1]}")
    ms = ans.get("makespan")
    if not _is_int(ms):
        _fail("C119", "'makespan' must be a JSON integer")
    if ms != largest:
        _fail("C120", f"'makespan' {ms} != largest end {largest}")
    cp = _name_list(ans, "critical_path", "C121", "C122", tasks)
    edges = _Edges(tasks)
    _chain(cp, "critical_path", "C123", edges)
    total = 0
    for x in cp:
        total += tasks[x][0]
    if total != ms:
        _fail("C124", f"critical_path durations sum to {total}, not makespan {ms}")
    _zero_cycle_guard(tasks, sched)


def _zero_cycle_guard(tasks, sched):
    """Kahn's algorithm on 'tight zero' edges d->t (dur(d)==0, start(d)==start(t))."""
    indeg = {}
    out = {}
    for name, (dur, deps, by) in tasks.items():
        s = sched[name][0]
        for d in deps:
            if tasks[d][0] == 0 and sched[d][0] == s:
                indeg[name] = indeg.get(name, 0) + 1
                indeg.setdefault(d, 0)
                out.setdefault(d, []).append(name)
    stack = [n for n, k in indeg.items() if k == 0]
    done = 0
    while stack:
        n = stack.pop()
        done += 1
        for m in out.get(n, ()):
            indeg[m] -= 1
            if indeg[m] == 0:
                stack.append(m)
    if done != len(indeg):
        _fail("C125", "the plan has a cycle of 0-day tasks; it is infeasible")


def _check_cycle(tasks, ans):
    cyc = _name_list(ans, "cycle", "C131", "C132", tasks)
    seen = set()
    for x in cyc:
        if x in seen:
            _fail("C133", f"task {x!r} repeats in the cycle")
        seen.add(x)
    edges = _Edges(tasks)
    _chain(cyc, "cycle", "C134", edges)
    if not edges.has(cyc[-1], cyc[0]):
        _fail("C134", f"'cycle': {cyc[-1]!r} is not in the after list of {cyc[0]!r}")


def _check_deadline(tasks, deadline, ans):
    task = ans.get("task")
    if type(task) is not str or task not in tasks:
        _fail("C140", "'task' must name a plan task")
    lim = _limit(tasks, deadline, task)
    if lim is None:
        _fail("C141", f"task {task!r} has no limit")
    limit = ans.get("limit")
    if not _is_int(limit):
        _fail("C142", "'limit' must be a JSON integer")
    if limit != lim:
        _fail("C143", f"'limit' {limit} != {lim}")
    chain = _name_list(ans, "chain", "C144", "C145", tasks)
    if len(set(chain)) != len(chain):
        seen = set()
        for x in chain:
            if x in seen:
                _fail("C151", f"task {x!r} repeats in the chain")
            seen.add(x)
    _chain(chain, "chain", "C146", _Edges(tasks))
    if chain[-1] != task:
        _fail("C147", f"'chain' does not end with {task!r}")
    length = ans.get("length")
    if not _is_int(length):
        _fail("C148", "'length' must be a JSON integer")
    total = 0
    for x in chain:
        total += tasks[x][0]
    if length != total:
        _fail("C149", f"'length' {length} != chain sum {total}")
    if length <= limit:
        _fail("C150", f"'length' {length} <= 'limit' {limit}")


# ------------------------------------------------------------ command line
# (was cli_check.py; SPEC sections 2, 3 and 5)
# Order: read both files, parse plan, parse answer JSON, check.
# <plan> may be "-" (stdin); <answer> may be "-" when the plan is not.
# Returns the exit code: 0 valid, 1 invalid ("<code> <message>" on stderr),
# 2 plan broken ("<path>:<line>:<col>: <code> <message>"), 3 usage error
# ("dagproof: <message>", the same shape as solve; __main__ adds the usage text).
# Unexpected exceptions propagate to dagproof.__main__, which prints E900.


def _err(stderr, line):
    stderr.write((line + "\n").encode("utf-8", "backslashreplace"))
    stderr.flush()


def _usage(stderr, message):
    _err(stderr, "dagproof: " + message)
    return 3


def _cannot_read(what, path, e):
    if isinstance(e, FileNotFoundError):
        return f"file not found: {path}"
    return f"cannot read {what} {path}: {e.__class__.__name__}"


def _read_bytes(path, stdin):
    if path == "-":
        return stdin.read()
    with open(path, "rb") as fp:
        return fp.read()


def cli(plan_path, ans_path, stdin, stderr):
    """`check <plan> <answer>`; stdin and stderr are binary streams."""
    if plan_path == "-" and ans_path == "-":
        return _usage(stderr, "plan and answer cannot both be standard input")
    plan_fp = None
    try:
        if plan_path != "-":
            if not os.path.exists(plan_path):
                raise FileNotFoundError(plan_path)
            if not os.path.isfile(plan_path):
                raise IsADirectoryError(plan_path)
            plan_size = os.path.getsize(plan_path)
            plan_fp = open(plan_path, "rb")
    except OSError as e:
        return _usage(stderr, _cannot_read("plan", plan_path, e))
    try:
        try:
            ans_bytes = _read_bytes(ans_path, stdin)
        except (OSError, ValueError) as e:  # ValueError: NUL in the path
            return _usage(stderr, _cannot_read("answer", ans_path, e))
        try:
            if plan_path == "-":
                plan = _plan.parse_stream(stdin)
            elif plan_size > _plan.MAX_FILE:
                raise _plan.PlanError("E104", 0, 0, "file larger than 16 MiB")
            else:
                plan = _plan.parse_stream(plan_fp)
        except _plan.PlanError as e:
            _err(stderr, f"{plan_path}:{e.line}:{e.col}: {e.code} {e.message}")
            return 2
        except OSError as e:
            return _usage(stderr, _cannot_read("plan", plan_path, e))
    finally:
        if plan_fp is not None:
            plan_fp.close()
    try:
        text = ans_bytes.decode("utf-8-sig")
        answer = load_answer(text)
    except ValueError as e:  # UnicodeDecodeError and JSONDecodeError are ValueErrors
        return _usage(stderr, f"answer is not valid JSON: {e}")
    try:
        check(plan, answer)
    except CheckFail as e:
        _err(stderr, f"{e.code} {e.message}")
        return 1
    return 0
