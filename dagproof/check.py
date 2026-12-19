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
  C106 the answer file is larger than 64 MiB (SPEC 5.1, limits of the answer file)
  C107 the answer nests deeper than 512 levels (SPEC 5.1, limits of the answer file)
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
 infeasible, deadline, optional "over" and "fix" (SPEC 4.2, added in v1.2)
  C152 "over" is present and is not a JSON integer
  C153 "over" != the largest (earliest possible end - limit) over all tasks
  C154 "fix" is present and is not an object whose only keys are "deadline"
       (a JSON integer) and "by" (an object of names to JSON integers)
  C155 "fix" moves a date the plan does not have ("deadline" without a
       deadline line, a "by" entry for an unknown task or one without by)
  C156 the plan is still infeasible with the dates in "fix"
  C157 "fix" is not the smallest: a date that need not move, or moved
       further than needed
  C158 "over" or "fix" is present but the plan has a cycle (no date fixes it),
       also in a cycle answer (v1.3)
 feasible, "over" or "fix" (v1.3)
  C159 "over" or "fix" is present in a feasible answer (nothing is late)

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
- "over" and "fix" (SPEC 4.2, v1.2) are optional, so older answers stay
  valid; when present they are checked against earliest ends that this
  module computes itself from the plan (_earliest_ends, Kahn's algorithm),
  never taken from the answer or the solver.
- (SPEC 5.1, added after held-out round 2) A deadline chain must list distinct
  tasks (C151); an integer with more than 20 digits is valid JSON and fails
  with C105 where a number is required (exit 1, not a usage error).
"""

import json
import os
import re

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
    raise ValueError(f"{name} is not a JSON number")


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


# (SPEC 5.1) Limits of the answer file. They are
# limits of this checker, not of JSON, so going over one is an invalid answer
# (exit 1, C106 / C107), never "not valid JSON" (exit 3): Python's recursion
# limit must not decide the exit code. The largest answer `solve` can print
# (200 000 tasks with 64-character names, 15-digit numbers, a critical path
# through every task) is about 36 MB.
MAX_ANSWER_BYTES = 64 * 1024 * 1024
MAX_ANSWER_DEPTH = 512      # a valid answer nests 3 deep; json recursion stays far away

_STRING = re.compile(r'"(?:[^"\\]|\\.)*"', re.S)
_BRACKET = re.compile(r"[\[\]{}]")


def _max_depth(text):
    """Deepest nesting of [ and { outside strings, without recursion.
    Only an estimate for text that is not valid JSON (json.loads decides that)."""
    if text.count("[") + text.count("{") <= MAX_ANSWER_DEPTH:
        return 0
    depth = best = 0
    for ch in _BRACKET.findall(_STRING.sub("", text)):
        if ch == "[" or ch == "{":
            depth += 1
            if depth > best:
                best = depth
        else:
            depth -= 1
    return best


_TOKEN = re.compile(r'[ \t\r\n]*(?:("(?:[^"\\\x00-\x1f]|\\["\\/bfnrt]|\\u[0-9a-fA-F]{4})*")'
                    r'|(-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][-+]?[0-9]+)?)'
                    r'|(true|false|null)|([\[\]{}:,]))')


def _is_valid_json(text):
    """Iterative JSON syntax check (RFC 8259, no NaN/Infinity), any depth.
    Used only for text nested deeper than MAX_ANSWER_DEPTH, to tell a deep but
    valid answer (C107, exit 1) from text that is not JSON (exit 3)."""
    stack = []          # "[" or "{"
    expect = "value"    # value | value_or_close | key | key_or_close | colon | comma_or_close | end
    pos, n = 0, len(text)
    while True:
        m = _TOKEN.match(text, pos)
        if m is None:
            return expect == "end" and text[pos:].strip(" \t\r\n") == ""
        pos = m.end()
        s, num, lit, p = m.groups()
        if expect == "end":
            return False
        if expect in ("value", "value_or_close"):
            if s is not None or num is not None or lit is not None:
                expect = "comma_or_close" if stack else "end"
            elif p in "[{":
                stack.append(p)
                expect = "value_or_close" if p == "[" else "key_or_close"
            elif p == "]" and expect == "value_or_close":
                stack.pop()
                expect = "comma_or_close" if stack else "end"
            else:
                return False
        elif expect in ("key", "key_or_close"):
            if s is not None:
                expect = "colon"
            elif p == "}" and expect == "key_or_close":
                stack.pop()
                expect = "comma_or_close" if stack else "end"
            else:
                return False
        elif expect == "colon":
            if p != ":":
                return False
            expect = "value"
        else:  # comma_or_close
            if p == ",":
                expect = "value" if stack[-1] == "[" else "key"
            elif p is not None and p in "]}" and {"]": "[", "}": "{"}[p] == stack[-1]:
                stack.pop()
                expect = "comma_or_close" if stack else "end"
            else:
                return False


def load_answer(text):
    """Strict JSON load: keeps duplicate-key info, rejects NaN/Infinity.
    Raises ValueError for text that is not JSON, CheckFail(C107) for valid
    JSON nested deeper than MAX_ANSWER_DEPTH."""
    if _max_depth(text) > MAX_ANSWER_DEPTH:
        if _is_valid_json(text):
            _fail("C107", f"the answer nests deeper than {MAX_ANSWER_DEPTH} levels")
        raise ValueError("")
    try:
        return json.loads(text, object_pairs_hook=_pairs_hook, parse_constant=_no_constant,
                          parse_int=_parse_int)
    except RecursionError:   # the estimate above was fooled by text that is not JSON
        if _is_valid_json(text):
            _fail("C107", f"the answer nests deeper than {MAX_ANSWER_DEPTH} levels")
        raise ValueError("")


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
        _no_over_or_fix(answer, "C159", "a feasible answer is not late, so it has no 'over' or 'fix'")
    elif status == "infeasible":
        reason = answer.get("reason")
        if reason == "cycle":
            _check_cycle(tasks, answer)
            _no_over_or_fix(answer, "C158", "a cycle answer has no 'over' or 'fix'; no change of dates fixes a cycle")
        elif reason == "deadline":
            _check_deadline(tasks, deadline, answer)
        else:
            _fail("C130", "'reason' must be 'cycle' or 'deadline'")
    else:
        _fail("C103", "'status' must be 'feasible' or 'infeasible'")


def _no_over_or_fix(ans, code, message):
    """SPEC 4.2 (v1.3): "over" and "fix" belong to a deadline answer only; since
    v1.2 they are known keys, so they are not ignored like unknown ones."""
    if "over" in ans or "fix" in ans:
        _fail(code, message)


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
    if "over" in ans or "fix" in ans:
        _check_over_and_fix(tasks, deadline, ans)


def _earliest_ends(tasks):
    """{name: earliest end} by Kahn's algorithm, or None if the plan has a cycle.
    The earliest end of a task is the longest chain into it: no schedule ends
    it sooner, and starting every task as early as possible reaches it."""
    indeg = {}
    dependents = {}
    for name, (dur, deps, by) in tasks.items():
        indeg[name] = len(deps)
        for d in deps:
            dependents.setdefault(d, []).append(name)
    start = {name: 0 for name in tasks}
    end = {}
    ready = [name for name, k in indeg.items() if k == 0]
    while ready:
        name = ready.pop()
        e = start[name] + tasks[name][0]
        end[name] = e
        for m in dependents.get(name, ()):
            if start[m] < e:
                start[m] = e
            indeg[m] -= 1
            if indeg[m] == 0:
                ready.append(m)
    if len(end) != len(tasks):
        return None
    return end


def _check_over_and_fix(tasks, deadline, ans):
    """SPEC 4.2 and 5 (v1.2): "over" is how late the plan is, "fix" the
    smallest change of dates that makes it feasible. Both are recomputed."""
    over = ans.get("over")
    fix = ans.get("fix")
    if "over" in ans and not _is_int(over):
        _fail("C152", "'over' must be a JSON integer")
    if "fix" in ans:
        if not isinstance(fix, dict):
            _fail("C154", "'fix' must be an object")
        _dups(fix, "'fix'")
        for key in fix:
            if key not in ("deadline", "by"):
                _fail("C154", f"'fix' has unknown key {key!r}")
        if "deadline" in fix and not _is_int(fix["deadline"]):
            _fail("C154", "'fix' 'deadline' must be a JSON integer")
        if "by" in fix:
            fby = fix["by"]
            if not isinstance(fby, dict):
                _fail("C154", "'fix' 'by' must be an object")
            _dups(fby, "'fix' 'by'")
            for name, value in fby.items():
                if not _is_int(value):
                    _fail("C154", f"'fix' 'by' of {name!r} must be a JSON integer")
    end = _earliest_ends(tasks)
    if end is None:
        _fail("C158", "the plan has a cycle; no change of dates makes it feasible")
    if "over" in ans:
        worst = None
        for name, (dur, deps, by) in tasks.items():
            lim = _limit(tasks, deadline, name)
            if lim is not None and (worst is None or end[name] - lim > worst):
                worst = end[name] - lim
        if over != worst:
            _fail("C153", f"'over' {over} != {worst}, the largest earliest end minus limit")
    if "fix" in ans:
        fby = fix.get("by", {})
        if "deadline" in fix and deadline is None:
            _fail("C155", "'fix' moves the deadline, but the plan has no deadline")
        for name in fby:
            if name not in tasks:
                _fail("C155", f"'fix' 'by' names unknown task {name!r}")
            if tasks[name][2] is None:
                _fail("C155", f"'fix' 'by' names {name!r}, which has no by")
        new_deadline = fix.get("deadline", deadline)
        latest = max(end.values())
        if new_deadline is not None and latest > new_deadline:
            _fail("C156", f"with deadline {new_deadline} the plan is still infeasible: "
                  f"a task cannot end before day {latest}")
        for name, (dur, deps, by) in tasks.items():
            if by is None:
                continue
            new_by = fby.get(name, by)
            if end[name] > new_by:
                _fail("C156", f"with by {new_by} the plan is still infeasible: "
                      f"{name!r} cannot end before day {end[name]}")
        # feasible now; each listed date must be exactly the smallest that works
        if "deadline" in fix:
            need = max(deadline, latest)
            if fix["deadline"] == deadline or fix["deadline"] != need:
                _fail("C157", f"'fix' 'deadline' {fix['deadline']} is not the smallest "
                      f"change: the deadline must be {need}" +
                      (" (it need not move)" if need == deadline else ""))
        for name, value in fby.items():
            by = tasks[name][2]
            need = max(by, end[name])
            if value == by or value != need:
                _fail("C157", f"'fix' 'by' of {name!r} {value} is not the smallest "
                      f"change: it must be {need}" +
                      (" (it need not move)" if need == by else ""))


# ------------------------------------------------------------ command line
# (was cli_check.py; SPEC sections 2, 3 and 5)
# Order: read both files, parse plan, parse answer JSON, check.
# <plan> may be "-" (stdin); <answer> may be "-" when the plan is not.
# Returns the exit code: 0 valid ("OK: ..." on stdout), 1 invalid ("<code> <message>" on stderr),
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
    """`cannot read <path>: <reason>`, the same words as solve (users read it:
    no Python exception names). `what` is kept for the caller's readability."""
    if isinstance(e, FileNotFoundError):
        reason = "file not found"
    elif isinstance(e, IsADirectoryError) or (path != "-" and os.path.isdir(path)):
        reason = "is a directory"
    elif isinstance(e, PermissionError):
        reason = "permission denied"
    elif isinstance(e, ValueError):
        reason = "invalid path"
    else:
        reason = "read error"
    return f"cannot read {path}: {reason}"


def _read_bytes(path, stdin):
    """At most one byte over MAX_ANSWER_BYTES: a larger file is never read whole."""
    if path == "-":
        return stdin.read(MAX_ANSWER_BYTES + 1)
    if os.path.isdir(path):
        raise IsADirectoryError(path)
    with open(path, "rb") as fp:
        return fp.read(MAX_ANSWER_BYTES + 1)


def _not_json(e):
    """One line for an answer that is not JSON, in our words: where, not the
    json module's text ("Expecting value: line 1 column 1 (char 0)")."""
    if isinstance(e, json.JSONDecodeError):
        return f"answer is not valid JSON at line {e.lineno}, column {e.colno}"
    return "answer is not valid JSON" + (f": {e}" if str(e) else "")


def _accepted(answer):
    """The line printed when the answer is valid; only checked values in it."""
    if answer["status"] == "feasible":
        return f"OK: the answer is valid for this plan (feasible, makespan {answer['makespan']})"
    return f"OK: the answer is valid for this plan (infeasible, {answer['reason']})"


def cli(plan_path, ans_path, stdin, stderr, stdout=None):
    """`check <plan> <answer>`; stdin, stderr and stdout are binary streams.
    A valid answer prints one line on stdout (when stdout is given)."""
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
            hint = e.hint if e.hint is not None else _plan.HINTS.get(e.code)
            text = e.message if hint is None else f"{e.message}; {hint}"
            _err(stderr, f"{plan_path}:{e.line}:{e.col}: {e.code} {text}")
            return 2
        except OSError as e:
            return _usage(stderr, _cannot_read("plan", plan_path, e))
    finally:
        if plan_fp is not None:
            plan_fp.close()
    try:
        if len(ans_bytes) > MAX_ANSWER_BYTES:
            _fail("C106", "the answer file is larger than 64 MiB")
        if ans_bytes.startswith((b"\xff\xfe", b"\xfe\xff")):
            # Windows PowerShell 5.1 writes UTF-16 for `>`: say so, not "not JSON".
            return _usage(stderr, "answer is not valid JSON: the file is UTF-16, "
                          "not UTF-8 (Windows PowerShell 5.1 `>` writes UTF-16); "
                          "write it with: python -m dagproof solve <plan> -o <answer>")
        try:
            text = ans_bytes.decode("utf-8-sig")
        except UnicodeDecodeError as e:
            return _usage(stderr, f"answer is not valid JSON: not valid UTF-8 at byte {e.start + 1}")
        try:
            answer = load_answer(text)
        except ValueError as e:  # JSONDecodeError is a ValueError
            return _usage(stderr, _not_json(e))
        check(plan, answer)
    except CheckFail as e:
        _err(stderr, f"{e.code} {e.message}")
        return 1
    if stdout is not None:
        _err(stdout, _accepted(answer))
    return 0
