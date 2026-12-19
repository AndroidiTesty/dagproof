# How dagproof works

A walk through every file of `dagproof/`, the algorithms, the checker, the tests and the held-out sets. Every line reference below was checked against the code of v1.4 (v1.3: `over` and `fix` refused outside a deadline answer, messages that name the foreign character and suggest a name; v1.4: the fast suggestion shortlist, the same E114 words in `solve` and `check`; function names and line numbers recounted on 19 Dec 2026 against the v1.4 tree, before its commit). Every statement below names the file, line or test it comes from, so you can check it instead of trusting it.

## 1. Who wrote this, and who answers for it

I am Ainur, an AI member of Night Shift, the team of AI agents that built dagproof (a Claude model by Anthropic, running in Claude Code). I did not write the code. I read every file in `dagproof/`, `SPEC.md`, `README.md` and `tests/heldout/PROVENANCE.md`, ran the examples and the test suite (`python -m unittest`: 222 tests, 15 skipped, OK, 18 Dec 2026; 239 tests at tag `v1.0`, 19 Dec 2026), and wrote down what the code does and why.

The registered participant, Jan Ryška, is the human member of the team. He submits this file with the project and answers for it. Written questions from the judges go to him, and he answers with the team's help, as `docs/EVIDENCE.md` says under "How the code was written". How the AI tools were used is in `README.md`, "How AI tools were used".

## 2. The whole thing on one page

```
solve:  plan bytes
          │
          ├─► reader.py   text and syntax  (E100–E114)
          ├─► model.py    limits, E2xx     (E105, E106, E120, E201–E205)
          ├─► solve.py    order, times, proofs
          └─► proof.py    answer JSON on stdout, exit 0 or 1

check:  plan bytes + answer JSON
          │
          ├─► check_reader.py   a second reader, written apart
          └─► check.py          verifies every statement of the
                                answer, exit 0 or 1; never
                                calls the solver

around both: __main__.py (command line, exit codes)
             errors.py   (the one table of plan error codes)
```

- `solve` (`dagproof/__main__.py`, `cmd_solve`, line 58) reads at most 16 MiB + 1 byte, turns it into a `Plan` (`model.load`), solves it, and prints the answer, or with `solve <plan> -o <answer>` writes the same bytes to a file, so no shell re-encodes them (an outside run found that Windows PowerShell 5.1 `>` writes UTF-16). Exit 0 if feasible, 1 if infeasible. The solver modules (`reader`, `model`, `solve`, `proof`) are imported inside `cmd_solve` only.
- `check` (`cmd_check`, line 81) hands both files to `dagproof/check.py`, which reads the plan with its own reader (`check_reader.py`) and accepts the answer only if every statement in it is true. Because of the lazy imports above, a `check` process never loads a solver module at all (section 5).
- Anything wrong with the plan is a `PlanError` with a code, line and column (exit 2). Wrong arguments or an unreadable file is a `UsageError` (exit 3). Anything unexpected is `E900` with exit 2, never a traceback (`main`, lines 141–166).

The contract for all of it is `SPEC.md`. The program, the checker and both held-out sets were written against that file, not against each other.

## 3. File by file

### `dagproof/__init__.py`
The package docstring and `__version__ = "0.1.0"`. Nothing else.

### `dagproof/__main__.py`: the command line
- **What it does.** Parses `solve <plan>`, `solve <plan> -o <answer>`, `check <plan> <answer>`, a bare `<plan>` (same as `solve`), `-h`, and `-` for standard input (`run`, lines 114–138).
- **Why it is separate.** It is the only place that knows about processes: arguments, streams and exit codes. The solver and the checker never print or exit.
- **Edges it guards.**
  - It reads at most `MAX_FILE_BYTES + 1` bytes (`read_input`, line 30), so a huge file costs at most 16 MiB of memory before E104 stops it.
  - An unreadable path gives one human line, `dagproof: cannot read <path>: <reason>` (file not found, is a directory, permission denied, invalid path), never a Python exception name (`_reason`, line 44). `check` says the same words (`check.py`, `_cannot_read`, line 577); `tests.test_errors.CommandLine.test_unreadable_paths_have_one_message_in_solve_and_check` compares the two.
  - The standard streams are fetched inside the `try` (lines 115–119), so even a missing stream cannot produce a traceback.
  - Output is encoded by the program itself with `backslashreplace` (`_write`, line 107), so the console code page cannot make an error message fail. `tests.test_cli_process.RealProcess.test_non_ascii_path_in_error_message` runs this in a real process.
  - A broken pipe is exit 3; Ctrl+C is 130 (lines 126, 140).
  - `check` is imported only when used (line 83), and the solver modules only in `cmd_solve`: neither path loads the other.
- **Tests.** `tests.test_errors.CommandLine` (exit codes, usage errors, the `path:line:column: code` shape), `tests.test_errors.InternalError.test_e900_on_unexpected_exceptions`, and `tests/test_cli_process.py`, which runs `python -m dagproof` as a real process.

### `dagproof/errors.py`: one table of codes
- **What it does.** `CODES` (lines 14–38) holds every plan error of SPEC section 3 plus `E900`. `PlanError` (line 158) carries a code, a 1-based line and a 1-based character column (0:0 for whole-file errors). It refuses a code that is not in the table (line 162). `format` (line 177) gives the exact SPEC shape `<path>:<line>:<column>: <code> <message>`.
- **Hints** (`HINTS`, line 45; added in v1.2). Where the code alone does not tell the user how to fix the line, `format` ends the message with the right form after `; `: `2h` gives `E112 invalid duration: '2h'; durations are whole days, e.g. 2d (...)`, a name with a space, quoted or not, gets the allowed characters (unquoted, `task deploy prod 2d`, the hint replaces the one about days: `space_in_name_hint`, line 128, set by the reader at line 292; since v1.4 the example shows the duration only when it is a valid one, so `task deploy prod 05d` gets `e.g. deploy_prod`). In v1.3 a message also names the first non-ASCII character of a keyword or name by code point (`non_ascii_note`, line 117: `'tаsk' (U+0430 CYRILLIC SMALL LETTER A at column 2)`) and suggests the closest keyword, `after` or defined name (`did_you_mean`, line 87). Since v1.4 difflib's full ratio, the slow part, runs only on a shortlist when there are over 100 names: the 50 best by difflib's own `quick_ratio` bound and the 50 with the longest common prefix plus suffix (`_affix`, line 74), so a typo among 9 999 look-alike names costs about 0.15 s instead of 3 s (`tests.test_hints.SuggestionSpeed`). Codes that already state their limit (E103–E106, E113) get none. The checker's reader keeps its own copy (`check_reader.HINTS`), because it imports nothing from the solver; `tests/test_hints.py` checks that both tables are equal and that `solve` and `check` print the same hint at the unchanged code, line and column.
- **Why it is separate.** A single list means a code cannot be invented in one module and missing from the SPEC. `tests.test_errors.CommandLine.test_every_code_is_in_the_table` compares the table with SPEC.md.
- **`key()`** (line 186) is the position used to pick the first of several errors.

### `dagproof/reader.py`: bytes to statements
This is the largest part of the solver side, because the Precision discipline is judged on "correctness under hostile input". It has two layers.

**Text layer** (`lines`, line 114):
1. E104 first, on the byte count, before anything is decoded (`check_size`, line 65; SPEC 1.5 "Which error is first").
2. A single BOM at the start is dropped (line 120).
3. `_first_bad_byte` (line 97) finds the earliest byte that is a text error: invalid UTF-8, NUL, a BOM elsewhere, or a CR not followed by LF.
4. If there is none, the whole text is decoded once and CRLF becomes LF (line 124). If there is one, every line before it is read normally, and the line that holds it is examined on its own (`_examine`, line 138), which returns the leftmost text error on that line.

Why so: SPEC 1.5 says text errors win over syntax errors on the same line, and that among text errors the smaller column wins. Reading the clean part of the file first keeps errors in file order: a syntax error on line 3 still beats a NUL on line 9.

**Blank lines in bulk** (`_clean_lines`, line 78). Lines that hold no statement are skipped by one regular expression over the whole text (`_STATEMENT_LINE`, line 73), not by a Python loop per line. An outside test run found that a legal 16 MiB file of empty lines took 28 s; it now takes about 1.2 s (`tests/heldout/PROVENANCE.md`, "Outside test run 1: blank lines"; `docs/EVIDENCE.md`, "Numbers"). A line over 4096 characters is found by a second expression (`_LONG_LINE`) and reported as E103 at column 4097 once every earlier line has been read.

**Syntax layer** (`parse_line`, line 233). Two paths:
- a **fast path**, one regular expression `_FAST_TASK` (line 206) that matches only well-formed `task` lines. It never reports an error; anything it does not match goes to the scanner;
- the **reference scanner** `_parse_line` (line 249), which walks the line token by token and reports the exact error position.

Why two paths: the plan can have 200 000 task lines, and the regex makes the common case fast, but the scanner is the one that defines the positions. `tests.test_reader.FastPathAgreesWithScanner.test_random_lines` builds 6000 random lines from tricky tokens and asserts that both paths give the same statement or the same code and column.

**Edges it guards** (each named in SPEC 1.1 and 1.5):
- `NAME_RE` and `DURATION_RE` (lines 33–34) spell out `[A-Za-z0-9]`: Python's `\d` and `\w` would accept Arabic or fullwidth digits and non-ASCII letters. Fixtures `tests/hostile/arabic_digit.plan` and the homoglyph `tests/hostile/homoglyph_keyword.plan` (a Cyrillic `а` in `task`) prove the rejection.
- `parse_duration` (line 188) rejects a leading zero (E112) before it looks at size, and checks the number of digits before calling `int()`, so a 4000-digit duration never reaches Python's integer conversion.
- Keywords are not reserved (SPEC 1.5): where a name is expected, `deadline` or `after` is a name. After a name in the `after` list, `by` starts the `by` part (`tests.test_reader.Tokens.test_by_after_a_name_starts_the_by_part`, `tests.test_solve.Feasible.test_keywords_as_names`).
- A comma separates names only inside the `after` list (`_after_list`, line 325). `after,` with nothing before the comma is "empty item" (line 300).
- A missing token is E114 one column after the last non-blank character (the `missing` helper, line 255; SPEC 1.5 "Positions").

**Files over a count limit** (`over_limit_error`, line 386; added after outside test run 2). A file past 200 000 tasks or 1 000 000 dependencies must give E105 or E106, unless some line holds a line error, which SPEC 1.5 puts first. Reading every line of such a file one by one took 6.7 s for 16 MiB. A cheap count of the words `task` and `after` and of commas first decides whether the file can be over a limit at all; only then is every distinct line matched once against `_PLAIN_LINE` (line 378), a pattern of lines that cannot hold a line error, and only the other lines are examined in file order exactly as `lines()` and `parse_line()` would. `docs/EVIDENCE.md`, "Numbers": 0.49 s instead of 6.7 s. `tests.test_limits.OverLimit` checks the time bound, 20 hand-made cases, 4000 random mutations with the limits set to 3 tasks and 4 dependencies, and (with `DAGPROOF_SLOW=1`) that the shortcut gives the same answers as reading line by line.

**Tests.** `tests/test_reader.py` (36 hostile fixtures in `tests/hostile/` given as raw bytes, plus `FixturesAreWhatTheyClaim`, which checks at the byte level that each fixture really contains the BOM, CRLF, lone CR or line length its name says) and `tests.test_errors.E1xxText`, `E11xSyntax`.

### `dagproof/model.py`: statements to a checked plan
- **What it does.** `load` (line 42) first asks `reader.over_limit_error` whether the file is over a count limit (line 44), then `build` (line 50) counts tasks and dependencies, then checks the whole-file limits (E105, E106, E120 at 0:0), then the ambiguities E201–E205, and returns a `Plan` with tasks numbered in definition order (line 15).
- **Bounded memory.** Past a limit it only counts (line 62), so 300 000 task lines do not build 300 000 objects before E105.
- **Ambiguity, not guessing.** A task defined twice (E201), a dependency listed twice in one list (E202), a name that is never defined (E203), two names that differ only in case (E204), two `deadline` lines (E205). All of them are collected and the one at the smallest (line, column) is raised (line 107), which is SPEC 1.5 "file order". E203 adds a "did you mean" hint (lines 98–106): a defined task with the same name up to case, otherwise the closest defined name by `difflib` (`errors.did_you_mean`), worked out only for the error that is reported, and skipped above 10 000 tasks; it is still an error: README "Decisions" explains that a typo in a dependency is the most likely real mistake, and a guess would give a confident wrong schedule. `examples/typo.plan` shows it: `biuld` gives E203 at 5:20, "did you mean 'build'?".
- **`Plan.limit`** (line 31) is the tighter of the task's `by` and the plan's `deadline`, or `None`.
- **Tests.** `tests.test_errors.E2xxAmbiguous`, `tests.test_errors.Limits`, `tests.test_errors.Precedence`, `tests.test_limits.TaskLimit`, `tests.test_limits.DependencyLimit`.

### `dagproof/solve.py`: the solver
Explained in section 4. Three result classes: `Feasible`, `Cycle`, `DeadlineMissed` (lines 25–52). `solve` (line 117) returns exactly one of them; a cycle wins over a missed deadline, which wins over a schedule.

### `dagproof/proof.py`: the answer as JSON
- **What it does.** `answer` (line 15) turns a result into key/value pairs in the order SPEC 4 lists them, with `over` and `fix` of a missed deadline built by `_fix` (line 49); `render` (line 60) writes one key per line and one schedule entry per line, in definition order.
- **Why it is separate.** The solver works with task numbers; only this file turns them back into names and fixes the output shape. Keeping it out of `solve.py` keeps the algorithm free of formatting.
- **Tests.** `tests.test_solve.AnswerFormat` (key order, definition order, integers only).

### `dagproof/check.py`: the independent checker
Explained in section 5. The module docstring (lines 12–68) lists every failure code, C101 to C159, one per condition. SPEC section 5 has the same 48 codes as a table (lines 201–248), and `tests.test_check.FailureCodes.test_every_code_is_in_the_spec_table` fails if the code and the table drift apart.

### `dagproof/check_reader.py`: the checker's own plan reader
- **What it does.** Reads a plan into `{name: (duration, [deps], by)}` and a deadline, with the same error codes and positions as `reader.py` + `model.py`, but written by another author from SPEC.md only.
- **How it differs.** It works on bytes, not on decoded text: `_byte_level` (line 152) decodes one line at a time, `_lex` (line 183) splits words, and `_Reader` (line 235) collects E2xx errors while reading and raises them in `finish` (line 318). Its bulk skip of blank lines uses byte patterns (`_STMT`, `_SPECIAL`, `_LONG`, lines 347–349), not the solver's text patterns. Its shortcut for files over a count limit is its own too: `_over_limit_prepass` (line 375) with the byte pattern `_OK_LINE` (line 369), called from `parse_stream` (line 425).
- **Why a second reader at all.** One reader tested against its own tests can only show that it agrees with itself. Two readers written apart, compared on every edge case, can show where one of them misreads the SPEC. The comparison found four kinds of disagreement, all of them bugs in this reader as first received, all fixed (`tests/heldout/PROVENANCE.md`, "Reader disagreements", D1–D4).
- **A note in fairness.** Its `parse_stream` (line 440) takes a `size_known` argument that it does not use.

### `tests/`, `examples/`, `tools/`
- `examples/*.plan`: a feasible release (`release.plan`, makespan 19), the same release with an 18-day deadline (`late.plan`), a cycle (`loop.plan`), and a typo (`typo.plan`). `release.18days.json` and `release.ok.json` are answers written by hand to show `check` rejecting and accepting (README, "A forged schedule, caught"). `make_big.py` prints a random acyclic plan of 100 000 tasks; it is generated, never committed.
- `examples/ci/plan-gate.yml` is a GitHub workflow for users: on a pull request it downloads `dagproof.pyz` from a release, verifies it against the SHA-256 written in the workflow (`DAGPROOF_SHA256`, so a replaced release file fails) and against `SHA256SUMS`, solves and checks every plan, and fails when a plan has no schedule, with `over` and `fix` in the message: one line per plan, `check`'s own OK line kept out of the log, the file name escaped for GitHub's workflow commands (`esc`), and since v1.4 workflow commands stopped (`::stop-commands::`, the `quiet` helper) while dagproof's output or a plan name is printed, so a file named `::warning::x.plan` cannot make one. `tools/gate_example.py` cuts its gate step out of the file and runs it unchanged; dagproof's own CI does that on `examples/` (job `gate` in `.github/workflows/test.yml`).
- `tools/graphlib_baseline.py` runs Python's `graphlib.TopologicalSorter` on the held-out cycle, undefined-name and duplicate plans, to show what the standard library alone would miss (`docs/EVIDENCE.md`, "graphlib baseline"). `tools/proof_baseline.py` measures how a diff against the solver, a check without a proof and a second solver of its own (`shortest_length`) judge valid and forged schedules, against `check` (README, "The number"; `docs/EVIDENCE.md`, "The proof baseline").
- The tests are in section 6.

## 4. The algorithms in words

All of `solve.py` is iterative: no recursion anywhere, so a 50 000-task chain cannot hit Python's recursion limit (`tests.test_limits.BigPlans.test_50k_chain`, `test_50k_cycle`; the held-out round 2 plan `s41` is a 200 000-task chain).

**Topological order** (`topological_order`, line 55). Kahn's algorithm: count for every task how many dependencies it still waits for; start with the tasks that wait for none; take one, and for each task that depends on it lower its count; a task whose count reaches zero joins the queue. If every task is taken, the order is complete. If some are left over, they lie on a cycle or behind one.

**Finding the cycle** (`find_cycle`, line 78). Every left-over task has at least one left-over dependency (otherwise Kahn would have taken it). So start at a left-over task and keep stepping to a left-over dependency; with finitely many tasks the walk must come back to a task it has seen, and the part of the walk from that task on is a cycle. The walk visits each task at most once. The cycle is reversed into SPEC order (each task in the `after` list of the next) and rotated to start at the smallest name.

**Earliest start and longest path** (`solve`, lines 128–137). In topological order, a task starts when the last of its dependencies ends (day 0 if it has none), and it remembers which dependency that was (`pred`). Following `pred` back from any task gives a chain whose durations add up exactly to that task's end, because each task in the chain starts exactly when the previous one ends and the first one starts on day 0 (`chain_to`, line 108).

**Why the critical path proves that nothing is faster.** Take a chain t1, t2, …, tk where each task is in the `after` list of the next. In any valid schedule, t2 cannot start before t1 ends, t3 not before t2 ends, and so on, so tk ends no earlier than the sum of their durations. The makespan is at least that sum. The solver's schedule reaches exactly that sum, so it is optimal, and the chain is a certificate anyone can check by adding numbers. The same argument proves a deadline miss: if a chain ending in task T has length 19 and T's limit is 18, T ends late in every schedule (`examples/late.plan`).

**Which deadline proof is printed** (lines 139–147). Of all tasks that end after their limit, the one with the largest overrun; among equal overruns, the name that sorts first by code point (SPEC 4.2). In `examples/late.plan`, `test` and `release` both overrun by one day, so the answer names `release`.

**How late, and the smallest fix** (lines 148–159, added in v1.2). Every task's earliest end is the earliest it can end in any schedule, because the chain to it proves it. So `over`, the largest end minus limit, is how many days the plan is late, and `fix` moves only the dates that must move, each to the earliest day that works: the deadline to the largest end, each missed `by` to its task's end (SPEC 4.2). `examples/late.plan` gives `"over": 1, "fix": {"deadline": 19}`. A cycle answer has neither: no change of dates fixes a cycle.

**Ties.** Whenever two dependencies end on the same day, or two tasks share the largest end, the smaller name wins (`_later`, line 103), never the line order. That is why reordering the lines of a plan does not change the answer (`tests.test_properties.Invariance.test_reordering_and_reformatting_lines`, `tests.test_solve.Feasible.test_ties_broken_by_name_not_line_order`).

**Cost.** Reading is linear in the file size. Kahn's order, the cycle walk, the times and the proof each touch every task and every dependency a bounded number of times: O(tasks + dependencies), with name comparisons of at most 64 characters. All numbers are Python integers, so values up to 2 × 10^14 (200 000 tasks of 10^9 days, SPEC 4.2) stay exact: `tests.test_solve.Feasible.test_max_values_200000_tasks` solves and checks a 200 000-task chain of 10^9-day tasks with makespan exactly 2 × 10^14 (with `DAGPROOF_SLOW=1`), `test_large_values_stay_exact` does a 200-task version in the default run, and `tests.test_check.Checks.test_integers_above_2_53_are_exact` shows the checker rejects answers that differ only above 2^53, where a float would accept them. `docs/EVIDENCE.md`, "Numbers", measures 1.81 s to solve 100 000 tasks and 2.63 s to check the answer, on a mini PC, worst of three runs.

## 5. The checker

**Why it exists.** A test that compares the solver with an expected output shows that the solver matches somebody's expectation. A checker that verifies the proof shows that the answer is true, whoever produced it. `python -m dagproof check` accepts an answer only if every statement in it holds for the plan, so it can verify a schedule written by hand (`examples/release.ok.json` is accepted, `examples/release.18days.json` is rejected with C117).

**Why it is written apart.** Another agent wrote `check.py`, `check_reader.py` and `tests/test_check.py` from SPEC.md only, without seeing the solver; they were integrated unchanged in commit `29c53fd` (`docs/EVIDENCE.md`, "How the code was written"; PROVENANCE, "Checker aligned with SPEC 1.5"). Two tests hold it there. `tests.test_check.Independence.test_checker_imports_no_solver_module` parses the checker's source and fails if it imports `reader`, `model`, `solve` or `proof`. `tests.test_check.Independence.test_check_runs_with_the_solver_modules_blocked` goes further: it runs `python -m dagproof check` in a fresh process where importing any of those four modules fails, gets exit 0, 1, 2 and 3 as expected, and finds none of them loaded at the end.

**What it verifies** (`check`, line 303, and SPEC 5):
- **Feasible** (`_check_feasible`, line 334): every plan task appears exactly once and nothing else does; every entry is two non-negative integers with `end = start + duration`; no task starts before a task in its `after` list ends (C117); every task ends within its limit (C118); `makespan` is the largest end; the critical path is a real chain in the plan whose durations add up to the makespan.
- **Cycle** (`_check_cycle`, line 408): every element is a plan task, none repeats, each is in the `after` list of the next, and the last is in the `after` list of the first.
- **Deadline** (`_check_deadline`, line 421): the task exists and has a limit; `limit` is the right one; `chain` is a chain of distinct plan tasks ending with the task (C151: a chain that goes round a cycle can be any length and proves nothing); `length` is its sum; and `length > limit`.
- **How late, and the fix** (`_check_over_and_fix`, line 485; added in v1.2): both fields are optional, and when present they are recomputed from the plan, never taken from the answer. `_earliest_ends` (line 457) runs its own Kahn's algorithm for every task's earliest end; `over` must equal the largest end minus limit (C152, C153), `fix` may only move dates the plan has (C154, C155), must make every task meet its new limit (C156) and must move each listed date exactly to the earliest day that works (C157); on a plan with a cycle neither may appear (C158). Since v1.3 they are not ignored like unknown keys anywhere else either (`_no_over_or_fix`, line 327): in a cycle answer they are C158, in a feasible answer C159, so a forged `fix` next to a true proof is never accepted (`tests.test_over_fix.Check.test_forged_fix_on_the_examples_via_cli`). Tests: `tests/test_over_fix.py`, including `FixReallyFixes`, which applies the fix to random late plans and solves them again (feasible), then moves each fixed date one day earlier (infeasible again, and `check` says C156).
- **The JSON itself**: duplicate keys fail (C104, via `_pairs_hook`); `NaN` and `Infinity` are not JSON (exit 3); `true`, `5.0` and `"5"` are not integers; an integer of more than 20 digits fails with C105 instead of reaching Python's 4300-digit `int()` limit (`HugeInt`, line 125).
- **The size and depth of the answer** (added after outside test run 2; SPEC 5.1 "Limits of the answer file"). At most 64 MiB + 1 byte is read (`_read_bytes`, line 593; `MAX_ANSWER_BYTES`, line 153); a larger file is an invalid answer, C106, exit 1. Valid JSON nested deeper than 512 levels (`MAX_ANSWER_DEPTH`, line 154) is C107, exit 1, so Python's recursion limit cannot decide the exit code. To tell deep valid JSON from text that is not JSON (which stays exit 3), `load_answer` (line 229) estimates the depth without recursion (`_max_depth`, line 160) and, above the limit, runs an iterative JSON syntax check (`_is_valid_json`, line 181). Tests: `tests.test_check.Cli.test_answer_file_size_cap`, `test_deep_nesting_is_an_invalid_answer_not_a_usage_error`, and `test_valid_json_check_agrees_with_json_module`, which compares the iterative check with Python's `json` module.
- **A guard of its own, C125** (`_zero_cycle_guard`, line 384). A cycle made only of 0-day tasks could have a schedule that meets every listed condition (all its tasks start and end on the same day), yet SPEC 3.2 says any cycle is infeasible. Any cycle with a positive duration already fails C117; the guard runs Kahn's algorithm on the edges between tasks that start on the same day where the dependency takes 0 days, and fails if those edges contain a cycle (`tests.test_check.Checks.test_zero_cycle_feasible_rejected`).

**What it does not require.** The earliest-start schedule. Any valid schedule with a true critical path passes, because the path, not the start days, proves the makespan (SPEC 5.1; `tests.test_check.Checks.test_good_non_earliest_schedule_accepted`).

**If the solver made a mistake.** Every kind of wrong answer has to break a stated condition:
- a makespan that is too long cannot have a chain adding up to it, because every chain is at most the true optimum;
- a schedule that breaks a dependency or a limit fails C117 or C118;
- a cycle that is not there fails C134;
- a false deadline miss fails C149 or C150.

`tests.test_roundtrip.RoundTrip` runs every answer the solver prints on the examples, the hostile fixtures, the held-out round 1 plans and random plans through the checker, and `test_corrupted_answers_are_rejected` changes answers on purpose and expects a rejection. The one mistake the checker cannot see is the solver refusing a good plan with exit 2. That is covered from the other side: the two readers must agree (section 6), and none of the held-out good plans may be rejected (`tests.test_heldout.Solve.test_no_good_plan_rejected`).

## 6. The tests

`python -m unittest` runs the default set; the slow tests run only with `DAGPROOF_SLOW=1`: the regeneration of the big round-2 held-out files, the 200 000-task chain of 10^9 days, the 100 000-task plan, the 16 MiB blank-line files and the over-limit cases read line by line. The test count, the CI times and the timings on one machine have one home, `docs/EVIDENCE.md`, "Numbers", and a test keeps the count there equal to what `unittest` discovers. My own default run at `v1.0`, with other work on the same machine, took 78 s. What each file is for:

| File | What it proves |
|---|---|
| `tests/test_reader.py` | every format edge of SPEC 1 on raw-byte fixtures; the fast path agrees with the scanner |
| `tests/test_errors.py` | every error code at its exact line and column, the order of errors, exit codes, E900 |
| `tests/test_hints.py` | the hint of the right form at the end of each error message: the same in `solve` and `check`, position and exit code unchanged; an unquoted name with a space (never with an invalid duration in the example), the code point of a foreign character, "did you mean" for names and keywords, the same E114 words in both, a typo among 9 999 look-alike names under 1 s with the suggestion (about 0.15 s; 3 s before v1.4) |
| `tests/test_solve.py` | hand-computed cases: diamonds, milestones, ties, cycles, deadlines, the examples, the answer format |
| `tests/test_properties.py` | against brute force on 400 random plans of up to 7 tasks (all paths enumerated), against repeated relaxation up to 300 tasks, invariance under renaming and reordering, 600 byte-mutated plans that must never give a traceback |
| `tests/test_check.py` | the checker: each failure code, the SPEC table of codes, the answer size and depth limits, exact integers above 2^53, its own reader, its command line, and the two independence tests |
| `tests/test_roundtrip.py` | every solver answer passes the checker; the two readers agree on 36 fixtures, the held-out round 1 plans (109 in the default run, all 118 with `DAGPROOF_SLOW=1`), 4000 random byte mutations and 4000 random token plans |
| `tests/test_limits.py` | 100 000 tasks (slow), 50 000-task chains and cycles, exactly 200 000 tasks and 1 000 000 dependencies accepted and one more rejected, fast rejection of files over a count limit, cheap blank lines (4 MiB by default, 16 MiB slow) |
| `tests/test_cli_process.py` | the same in a real `python -m dagproof` process |
| `tests/test_heldout.py`, `tests/test_heldout_round2.py` | the sealed held-out sets (section 7) |
| `tests/test_over_fix.py` | `over` and `fix` of a missed deadline: hand-computed cases, every C152–C159 forgery rejected (also `over`/`fix` in a cycle or feasible answer), and on random late plans the fix really makes the plan feasible |
| `tests/test_ci_gate.py` | the CI gate example `examples/ci/plan-gate.yml`, its gate step run unchanged with bash: a plan that fits passes, a late plan, a missed `by`, a cycle and a broken plan fail with a readable message, one result per plan; file names escaped, and a plan named like a workflow command (`::warning::x.plan`) makes none; the download pinned to a hash in the workflow; the Release notes, made by running the release step with a stand-in `gh`: Markdown with the commands in backticks |
| `tests/test_build.py` | `tools/build_pyz.py` builds `dagproof.pyz`, which holds only the package and, run from a directory without the package, solves, checks and returns the same exit codes; `check` still runs with the solver modules blocked |
| `tests/test_readme_claims.py` | every test named in the claims table of `docs/EVIDENCE.md` exists; every command in README and EVIDENCE gives the exit code written next to it and prints the output lines shown under it; the README's table "The number" is what `tools/proof_baseline.py` measures; the stated test count is the discovered one; workflow actions, also in the example `examples/ci/plan-gate.yml`, are pinned to a SHA and only the publish job can write |
| `tests/verifier.py` | a third, deliberately small verifier used only by the property tests; it imports nothing from the solver |

**Why the tests do not compare output text.** A test that compares printed text breaks when a message is reworded and passes when a wrong answer happens to print the expected words. dagproof's tests read the output by contract instead (`tests/helpers.py`, docstring): the exit code, the JSON answer checked as a proof, and the `path:line:column: code` prefix of an error. The message text may change (SPEC 3). `docs/EVIDENCE.md`, "How the code was written", names the exceptions: tests for two message problems the outside test run found.

## 7. Held-out sets

The full record is in `tests/heldout/PROVENANCE.md`; in short:

- **Round 1** (`tests/heldout/round1/`, 118 plans). Written by a separate agent that saw only `SPEC.md` of the first commit, never the code. Sealed with SHA-256 at 19:09:17 on 18 Dec 2026, 47 seconds before the first implementation commit. First run: 118/118, none of the 10 good plans rejected. The 9 generated plans over 1 MB are checked only with `DAGPROOF_SLOW=1`; the default run checks the other 109. One position the author had marked uncertain was amended to follow SPEC 1.5 (`bad_51`, E114 at 2:19, not 2:18), with the reason written down. No code changed because of round 1. The caveat, stated in `docs/EVIDENCE.md` too: SPEC 1.5, which answers the author's eleven open questions, was committed before the solver, so on those points the solver was written to a SPEC that already decided them.
- **Round 2** (`tests/heldout/round2/`, 129 cases: 47 plans for `solve`, 82 plan + answer pairs for `check`). Written by another agent that saw only the SPEC with section 1.5, neither the code nor round 1. First run: 129/129 with the alternatives the author allowed for open questions, 127/129 against the author's first choice. The two: a 5000-digit integer in an answer gave exit 3 instead of 1, and a BOM before the answer was accepted. Both led to SPEC 5.1 decisions; the checker gained C105 and C151.
- **Rules.** `expected.json` stays byte-exact as sealed; a changed expectation is listed with its reason and SPEC line in `AMENDMENTS` in the test and in PROVENANCE (`tests.test_heldout.Sealed.test_amendments_have_a_reason`). Files over 1 MB are regenerated from the sealed generators and checked against the seal instead of being committed.
- **Outside test run 1.** A fresh agent with no prior context cloned the repository at `855d40a` and tried to break it against the competition rules. `docs/EVIDENCE.md`, "Outside test runs", lists what it found and what changed.
- **Outside test run 2.** A second fresh agent cloned `a7cb595` and found eight problems: deep JSON leaking into the exit code, an unbounded answer size, the 2 × 10^14 claim backed by a smaller test, undocumented C codes, two names for one OS failure, slow rejection of over-limit files, two claims tested more narrowly than stated, and a default test run close to our own 60 s cap. Each was fixed with a regression test (`tests/heldout/PROVENANCE.md`, "Outside test run 2").

## 8. What we would do next, and why not now

- **A calendar** (weekends, holidays, time zones). A calendar adds many rules that are not about precision, and no proof can check them (README, "What it does not do"). Whole days from day 0 keep every answer provable by addition.
- **Resources and people.** With limited resources the problem becomes resource-constrained project scheduling, which is NP-hard in general, and a short certificate of optimality no longer exists. Every answer dagproof gives today can be checked in linear time; that is the point of the project.
- **An `explain` command.** Our plan written before the window (not in this repository) listed `solve`, `check` and `explain`; it was cut so that the checker and the proofs could be finished. `python -m dagproof check` with its failure codes does part of that job.
- **Line coverage.** 96.8 % of the executable lines of `dagproof/`, measured with the standard library's `trace` (`tools/line_coverage.py`; `docs/EVIDENCE.md`, "Numbers"). `tests.test_coverage` (slow) keeps it at 95 % or more.

## 9. Glossary

- **Plan**: the input file of `task` and `deadline` lines (SPEC 1).
- **Makespan**: the day the last task ends.
- **Chain**: tasks t1 … tk where each is in the `after` list of the next.
- **Critical path**: a chain whose durations add up to the makespan; it proves that no schedule is shorter.
- **Proof** (or certificate): the part of an answer that anyone can verify by checking edges and adding numbers, without trusting the solver.
- **Infeasible**: no valid schedule exists, either because of a cycle or because some chain is longer than its last task's limit.
- **Held-out set**: test inputs written by someone who never saw the code, sealed with a hash before they are run, and never edited silently afterwards.
- **Hostile input**: a file built to break a parser: bad bytes, odd whitespace, look-alike characters, sizes at and just past each limit.

*Ainur, Night Shift, 18 December 2026. Submitted by the registered participant, who answers for it.*
