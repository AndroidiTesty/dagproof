# dagproof SPEC (v1, contract)

This file is the contract. The solver, the independent proof checker and the held-out test sets are all written against it. If the program and this file disagree, the program is wrong.

## 1. What a plan is

A plan is a UTF-8 text file. Each non-empty line is one statement. There are two statements:

```
task <name> <duration> [after <name>[, <name>]...] [by <duration>]
deadline <duration>
```

Examples:

```
# a small release
deadline 30d
task design 5d
task build 10d after design
task docs 3d after design
task test 4d after build, docs by 25d
task release 0d after test
```

### 1.1 Tokens

- **name**: `[A-Za-z_][A-Za-z0-9_-]*`, at most 64 characters. Names are case-sensitive.
- **duration**: a whole number of days written as digits followed by `d`, e.g. `0d`, `5d`, `120d`. No sign, no decimal point, no spaces between digits and `d`, no leading zeros (`05d` is an error; `0d` is fine). Maximum value 1 000 000 000.
- **keywords** `task`, `after`, `by`, `deadline` are lowercase only.
- Separators: one or more spaces or tabs between tokens. In the `after` list, names are separated by a comma; spaces or tabs around the comma are allowed.
- **Comments**: `#` starts a comment that runs to the end of the line. A line that is only whitespace and/or a comment is empty.

### 1.2 Meaning

- `task a 5d` defines task `a` that takes 5 days.
- `after b, c` means `a` may start only when both `b` and `c` have ended.
- `by 25d` means `a` must end on or before day 25 (days count from 0, the start of the project).
- `deadline 30d` means every task must end on or before day 30.
- A task may be referenced in `after` before or after the line that defines it.
- Durations of `0d` are allowed (milestones).

### 1.3 The file itself

- Encoding: UTF-8. A single UTF-8 byte order mark at the very start of the file is accepted and ignored. A BOM anywhere else is an error.
- Line endings: LF or CRLF; both may appear in one file. A CR that is not followed by LF is an error.
- A final newline is optional.
- The NUL byte is an error anywhere.

### 1.4 Limits

| Limit | Value | Error |
|---|---|---|
| file size | 16 MiB | E104 |
| line length (characters, without the line ending) | 4096 | E103 |
| number of tasks | 200 000 | E105 |
| number of dependencies (all `after` entries together) | 1 000 000 | E106 |
| any duration | 1 000 000 000 days | E113 |

### 1.5 Clarifications (added 18 Dec, before the first implementation commit; answers questions raised by the held-out and checker authors, changes no earlier rule)

- Only ASCII space (U+0020) and tab (U+0009) separate tokens; only LF and CRLF end a line; only ASCII `0`–`9` are digits. Other Unicode spaces, line separators or digits are ordinary characters inside a token, so they make the token invalid (E110, E111 or E112).
- Spaces and tabs before the first token and after the last one are allowed (indentation is fine).
- Keywords are not reserved. Where a name is expected, any word that matches the name pattern is a name (`task deadline 3d` defines a task called `deadline`). The token right after `after` or after a comma is always a name; after a name in the `after` list, `by` starts the `by` part.
- Positions: E100 is reported at the line of the first invalid byte, column = number of valid characters before it on that line + 1. E103 at column 4097. E104, E105, E106 and E120 are whole-file errors (0:0); E106 counts `after` entries as written, duplicates included. A missing token (E114) is reported one column after the last non-blank character before any comment. E201 and E204 are reported at the later definition, column of the name; E202 at the repeated name; E203 at the unknown name; E205 at the later `deadline` line, column 1. A duration with a leading zero is E112 even if it is also too large.
- On one line, text errors (E100, E101, E102, E103, E107) win over syntax errors (E110–E114) on that line, whatever their columns; among text errors the smaller column wins.
- Which error is first: E104 (checked before reading), then errors found line by line in file order (all E1xx except E104, E105, E106, E120), then E105, E106, E120, then E2xx in file order.
- (added after held-out round 2) "File order" means by line, then by column: of two E2xx errors on one line (for example E202 and E203 in one `after` list) the one with the smaller column is reported.
- (added after held-out round 2) A name in an `after` list that matches a defined task only up to letter case (`after build` when only `Build` is defined) is E203 (unknown name), not E204: E204 is about two definitions.

## 2. Commands and exit codes

```
python -m dagproof solve <plan>            # prints a JSON answer with its proof
python -m dagproof solve <plan> -o <answer> # writes the same bytes to the file <answer>
python -m dagproof check <plan> <answer>   # verifies an answer independently
python -m dagproof <plan>                  # same as solve
python -m dagproof --help                  # the usage text on standard output, exit 0 (also -h)
```

`<plan>` may be `-` for standard input. With `-o`, the answer is written to `<answer>` byte for byte as it would be printed (UTF-8, LF), so no shell re-encodes it; the exit code is the same. A file that cannot be written is a usage error (exit 3). Usage errors print `dagproof: <message>` and the usage text on standard error; an answer file that is not valid JSON prints only the message, because the call itself was right.

| Exit code | solve | check |
|---|---|---|
| 0 | plan is feasible, schedule printed | the answer is valid for this plan; one line `OK: the answer is valid for this plan (feasible, makespan M)` or `(infeasible, cycle\|deadline)` on standard output |
| 1 | plan is infeasible, proof printed | the answer is invalid (reason printed) |
| 2 | the plan file is broken or ambiguous (error printed) | the plan file is broken or ambiguous |
| 3 | usage error: wrong arguments, file not found or unreadable, answer file is not valid JSON | same |

The program never prints a Python traceback. Any unexpected internal failure is reported as `E900 internal error` with exit code 2.

## 3. Errors in the plan (exit code 2)

Errors go to standard error, one per line, in this exact shape:

```
<path>:<line>:<column>: <code> <message>
```

`<line>` and `<column>` are 1-based; the column counts characters (not bytes) of the line after the BOM is removed. For errors that concern the whole file, line and column are `0`. Tests and scripts should rely on the path, line, column and code; the message text may change. Where the code alone does not say how to fix the line, the message ends with a short hint of the right form after `; ` (for example `durations are whole days, e.g. 2d`). Only the first error is guaranteed to be reported; the program may report more.

### 3.1 Broken file (E1xx)

| Code | Meaning |
|---|---|
| E100 | not valid UTF-8 |
| E101 | NUL byte |
| E102 | CR not followed by LF |
| E103 | line longer than 4096 characters |
| E104 | file larger than 16 MiB |
| E105 | more than 200 000 tasks |
| E106 | more than 1 000 000 dependencies |
| E107 | byte order mark not at the start of the file |
| E110 | unknown statement (line does not start with `task` or `deadline`) |
| E111 | invalid name |
| E112 | invalid duration |
| E113 | duration larger than 1 000 000 000 |
| E114 | other syntax error (missing token, extra token, empty item in the `after` list, `by` before `after`) |
| E120 | the plan has no tasks (empty file, only comments) |

### 3.2 Ambiguous or inconsistent plan (E2xx)

These plans are well-formed text, but there is more than one reasonable reading, or a reference that cannot be resolved. dagproof refuses to guess.

| Code | Meaning |
|---|---|
| E201 | the same task is defined twice |
| E202 | the same dependency is listed twice in one `after` list |
| E203 | `after` names a task that is never defined |
| E204 | two task names differ only in letter case (`Build` and `build`) |
| E205 | more than one `deadline` line |

A task that depends on itself (`task a 1d after a`) is **not** an error: it is a cycle of length 1, and the answer is "infeasible" with a cycle proof.

## 4. Answers (standard output, JSON, UTF-8)

### 4.1 Feasible (exit 0)

```json
{
  "dagproof": 1,
  "status": "feasible",
  "makespan": 19,
  "schedule": {"design": [0, 5], "build": [5, 15], "docs": [5, 8], "test": [15, 19], "release": [19, 19]},
  "critical_path": ["design", "build", "test", "release"]
}
```

- `schedule` maps every task to `[start, end]` with `end = start + duration`. It is the earliest-start schedule.
- (added after held-out round 2) `solve` always prints the earliest-start schedule (every task starts when the last task in its `after` list ends, or on day 0). This describes what `solve` prints, not what makes an answer valid: `check` accepts any schedule that meets section 5, because what proves the makespan is the critical path, not the start days.
- `makespan` is the largest `end` (0 if every task takes 0 days).
- `critical_path` is the **proof that no schedule can be shorter**: a chain of tasks where each task is in the `after` list of the next one, the sum of their durations equals `makespan`, and so every valid schedule takes at least `makespan` days.

### 4.2 Infeasible (exit 1)

Cycle:

```json
{"dagproof": 1, "status": "infeasible", "reason": "cycle", "cycle": ["a", "b", "c"]}
```

`cycle` lists distinct tasks where each task is in the `after` list of the next one, and the last is in the `after` list of the first. A self-dependency is a cycle of one task.

Deadline:

```json
{"dagproof": 1, "status": "infeasible", "reason": "deadline", "task": "test", "limit": 18, "chain": ["design", "build", "test"], "length": 19, "over": 1, "fix": {"deadline": 19}}
```

`chain` is a dependency chain (each task in the `after` list of the next) that ends with `task`. `length` is the sum of the chain's durations. `limit` is the tighter of `task`'s own `by` and the plan's `deadline`. `length > limit` proves that `task` cannot end in time in any schedule.

If a plan has both a cycle and a missed deadline, the answer is the cycle.

(added in v1.2, 19 Dec; new keys only, every earlier key keeps its meaning, `dagproof` stays `1`) A deadline answer also says how late the plan is and the smallest change of dates that makes it feasible. Both follow from the **earliest end** of each task: the length of the longest chain into it, which is the earliest the task can end in any schedule (the chain proves it cannot end sooner; starting every task as early as possible reaches it).

- `over` is the largest earliest end minus limit over all tasks that have a limit: the number of days the plan is late. Moving every date (each `by` and the `deadline`) `over` days later makes the plan feasible, and no smaller common move does. `solve` names the task with the largest overrun and the longest chain into it, so in its answers `over = length - limit`.
- `fix` lists only the dates that must move, each moved to the earliest day that works: `"deadline"` is the largest earliest end, present only when that is later than the plan's deadline; `"by"` maps each task whose earliest end is later than its own `by` to that earliest end, in the order the tasks are defined, present only when some `by` must move. With these dates the earliest-start schedule meets every limit, and no date in `fix` can be earlier, so it is the smallest fix by moving dates (each date separately). Example with a missed `by` as well: `"fix": {"deadline": 19, "by": {"test": 19}}`.
- Shortening tasks instead of moving dates: any change that only shortens tasks must take at least `length - limit` days off the tasks of `chain` in total, because the chain stays a chain. `dagproof` gives this lower bound, not a shortening plan: the cheapest set of shortenings that fixes every chain at once is an optimisation problem without a proof as short as a chain.
- A cycle answer has no `over` or `fix` (and neither has a feasible answer, which is not late): no change of dates fixes a cycle, and the smallest set of dependencies whose removal breaks every cycle (a minimum feedback arc set) is NP-hard to find; removing a dependency also changes what the plan says, which is the author's decision.

(added after held-out round 2) A deadline `chain` lists distinct tasks: a chain that goes round a cycle can reach any length and proves nothing. When several tasks miss their limit, a true proof for any of them is valid; `solve` names the task with the largest overrun (end minus limit), and among equal overruns the name that sorts first by code point. All numbers are exact integers; the largest value a valid plan can produce is 200 000 × 1 000 000 000 = 2 × 10^14.

## 5. check

`check` reads the plan with the same rules (exit 2 on a broken plan) and the answer JSON, and accepts the answer (exit 0) only if every statement below is true. On failure it prints `<code> <message>` to standard error and exits 1.

- Feasible answer: `dagproof` is `1`; every task of the plan appears in `schedule` exactly once and no other key does; every entry is two non-negative integers with `end = start + duration`; every task starts no earlier than every task in its `after` list ends; every task ends within its limit; `makespan` equals the largest end; `critical_path` is a non-empty chain of plan tasks where each is in the `after` list of the next, whose durations sum to `makespan`. (Plans whose makespan is 0 may give any single task as the critical path.) It has no `over` and no `fix` (added in v1.3).
- Infeasible `cycle`: every element is a plan task, no task repeats, each is in the `after` list of the next, and the last is in the `after` list of the first. It has no `over` and no `fix` (added in v1.3).
- Infeasible `deadline`: `task` is a plan task; `limit` equals the tighter of its `by` and the plan's `deadline` (a task with neither has no limit and the answer is invalid); `chain` is a chain of distinct plan tasks ending with `task` (distinct: added after held-out round 2); `length` is the sum of their durations; `length > limit`.
- Infeasible `deadline`, `over` and `fix` (added in v1.2): both are optional, so an answer without them stays valid. When present, `check` computes the earliest end of every task from the plan itself (never from the answer) and requires: the plan has no cycle; `over` is a JSON integer equal to the largest earliest end minus limit; `fix` is an object with no keys other than `deadline` (a JSON integer) and `by` (an object of task names to JSON integers), names only dates the plan has (its `deadline`, the `by` of tasks that have one), makes every earliest end meet its new limit, and moves each listed date to exactly the earliest day that works (a listed date that need not move, or is moved further, is invalid).
- Unknown keys at the top level are ignored; `over` and `fix` are known keys (v1.2), so outside a deadline answer they make the answer invalid (v1.3). Numbers must be JSON integers (not `5.0`, not strings).

`check` never calls the solver.

### Failure codes (added after judge run 2)

`check` prints one code for the first statement it finds false. The codes and conditions are part of the contract; the message text after the code may change. When an answer breaks several statements, which code comes first is not part of the contract.

| Code | Answer | Condition |
|---|---|---|
| C101 | any answer | answer is not a JSON object |
| C102 | any answer | `dagproof` is missing or is not the integer 1 |
| C103 | any answer | `status` is missing or is not `feasible` / `infeasible` |
| C104 | any answer | a duplicate key in the top-level object, in `schedule`, in `fix` or in `fix.by` |
| C105 | any answer | a number where the answer needs one has more than 20 digits (valid JSON, but no valid value is that large) |
| C106 | any answer | the answer file is larger than 64 MiB (see 5.1) |
| C107 | any answer | the answer is valid JSON nested deeper than 512 levels (see 5.1) |
| C110 | feasible | `schedule` is missing or not an object |
| C111 | feasible | a plan task is missing from `schedule` |
| C112 | feasible | `schedule` has a key that is not a plan task |
| C113 | feasible | a schedule entry is not a list of exactly two elements |
| C114 | feasible | a schedule start/end is not a JSON integer |
| C115 | feasible | a schedule start/end is negative |
| C116 | feasible | end != start + duration |
| C117 | feasible | a task starts before a task in its after list ends |
| C118 | feasible | a task ends after its limit (tighter of its by and the deadline) |
| C119 | feasible | `makespan` is missing or not a JSON integer |
| C120 | feasible | `makespan` != the largest end |
| C121 | feasible | `critical_path` is missing, not a list, empty, or has a non-string element |
| C122 | feasible | a critical_path element is not a plan task |
| C123 | feasible | a critical_path element is not in the after list of the next one |
| C124 | feasible | critical_path durations do not sum to makespan |
| C125 | feasible | the plan has a cycle (only possible with 0-day tasks), so `feasible` is wrong |
| C130 | infeasible | `reason` is missing or not `cycle` / `deadline` |
| C131 | infeasible, cycle | `cycle` is missing, not a list, empty, or has a non-string element |
| C132 | infeasible, cycle | a cycle element is not a plan task |
| C133 | infeasible, cycle | a task repeats in the cycle |
| C134 | infeasible, cycle | a cycle element is not in the after list of the next (last -> first included) |
| C140 | infeasible, deadline | `task` is missing, not a string, or not a plan task |
| C141 | infeasible, deadline | the task has neither its own by nor a plan deadline (no limit) |
| C142 | infeasible, deadline | `limit` is missing or not a JSON integer |
| C143 | infeasible, deadline | `limit` != tighter of the task's by and the plan deadline |
| C144 | infeasible, deadline | `chain` is missing, not a list, empty, or has a non-string element |
| C145 | infeasible, deadline | a chain element is not a plan task |
| C146 | infeasible, deadline | a chain element is not in the after list of the next one |
| C147 | infeasible, deadline | the chain does not end with `task` |
| C148 | infeasible, deadline | `length` is missing or not a JSON integer |
| C149 | infeasible, deadline | `length` != sum of the chain's durations |
| C150 | infeasible, deadline | `length` <= `limit` (proves nothing) |
| C151 | infeasible, deadline | a task repeats in the chain (a chain round a cycle proves nothing) |
| C152 | infeasible, deadline | `over` is present and is not a JSON integer (v1.2) |
| C153 | infeasible, deadline | `over` != the largest earliest end minus limit, computed by `check` from the plan (v1.2) |
| C154 | infeasible, deadline | `fix` is present and is not an object whose only keys are `deadline` (a JSON integer) and `by` (an object of names to JSON integers) (v1.2) |
| C155 | infeasible, deadline | `fix` moves a date the plan does not have: `deadline` without a deadline line, a `by` entry for an unknown task or a task without `by` (v1.2) |
| C156 | infeasible, deadline | with the dates in `fix` some task still cannot end within its limit (the fix does not fix the plan) (v1.2) |
| C157 | infeasible, deadline | `fix` is not the smallest: it lists a date that need not move, or moves one further than the earliest day that works (v1.2) |
| C158 | infeasible | `over` or `fix` is present but the plan has a cycle, so no change of dates makes it feasible (v1.2); also in a cycle answer (v1.3) |
| C159 | feasible | `over` or `fix` is present: a feasible plan is not late (v1.3) |

### 5.1 Clarifications (added after held-out round 2)

These answer the questions of the held-out round 2 author (`tests/heldout/round2/SPEC_QUESTIONS.md`) and of a first outside review; they change no earlier rule where the text above was clear.

- **What is checked is the proof, not who wrote it.** `check` accepts any answer whose statements are true. It does not require the earliest-start schedule (see 4.1), and it accepts a true `deadline` proof for a plan that also has a cycle: "the answer is the cycle" in 4.2 says what `solve` prints.
- **Order.** The plan is read first: a broken plan gives exit 2 even if the answer file is not valid JSON. A missing or unreadable answer file is exit 3.
- **The answer file.** UTF-8. A single byte order mark at the very start is accepted and ignored, as for plans. A file that starts with a UTF-16 byte order mark (what `>` writes in Windows PowerShell 5.1) is not UTF-8: exit 3, and the message says so and names `solve -o`. `NaN`, `Infinity` and `-Infinity` are not JSON (exit 3). Valid JSON that is not an object (an array, a number) is an invalid answer (exit 1).
- **Duplicate keys** in the top-level object or in `schedule` make the answer invalid (exit 1), not "not valid JSON": a task named twice does not appear "exactly once".
- **Long integers.** An integer of any length is valid JSON. No value in a valid answer has more than 15 digits, so an integer with more than 20 digits where a number is required makes the answer invalid (exit 1), never exit 3. `-0` is the integer 0.
- **Lists of tasks.** `cycle`, `chain` and `critical_path` must be non-empty; the elements of `cycle` and of `chain` are distinct.
- **Keys the status does not use are ignored**, like unknown keys: for example `cycle` next to a `deadline` proof, or `"reason": null` in a feasible answer. The exception is `over` and `fix` (v1.3): they claim the plan is late and how to fix it, so in a feasible answer they are C159 and in a cycle answer C158.
- **Limits of the answer file** (added after judge run 2). An answer file larger than 64 MiB (67 108 864 bytes) is an invalid answer, C106, exit 1; the largest answer `solve` can print (200 000 tasks with 64-character names) is about 36 MB. Valid JSON nested deeper than 512 levels (arrays and objects, counted anywhere, also under a key that is otherwise ignored) is an invalid answer, C107, exit 1; a valid answer nests 3 levels. Text that is not JSON stays exit 3 at any depth. These are limits of `check`, so going over one is never "not valid JSON". The plan is still read first.
