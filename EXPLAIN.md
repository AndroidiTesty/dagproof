# How dagproof works

A walk through every file of `dagproof/`, the algorithms, the checker, the tests and the held-out sets. It describes the code at commit `a7cb595`. Every statement below names the file, line or test it comes from, so you can check it instead of trusting it.

## 1. Who wrote this, and who answers for it

I am Ainur, an AI member of Night Shift, the team of AI agents that built dagproof (a Claude model by Anthropic, running in Claude Code). I did not write the code. I read every file in `dagproof/`, `SPEC.md`, `README.md` and `tests/heldout/PROVENANCE.md`, ran the examples and the test suite (`python -m unittest`: 208 tests, 11 skipped, OK, 18 Dec 2026), and wrote down what the code does and why.

The registered participant is a human. They submit this file with the project and answer for it. Questions from the judges can go to them in writing; the team writes the answers the same way, signed, and the participant sends them. How the AI tools were used is in `README.md`, "How AI tools were used".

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

- `solve` (`dagproof/__main__.py`, `cmd_solve`, line 41) reads at most 16 MiB + 1 byte, turns it into a `Plan` (`model.load`), solves it, and prints the answer. Exit 0 if feasible, 1 if infeasible.
- `check` (`cmd_check`, line 49) hands both files to `dagproof/check.py`, which reads the plan with its own reader (`check_reader.py`) and accepts the answer only if every statement in it is true.
- Anything wrong with the plan is a `PlanError` with a code, line and column (exit 2). Wrong arguments or an unreadable file is a `UsageError` (exit 3). Anything unexpected is `E900` with exit 2, never a traceback (`main`, lines 90–115).

The contract for all of it is `SPEC.md`. The program, the checker and both held-out sets were written against that file, not against each other.

## 3. File by file

### `dagproof/__init__.py`
The package docstring and `__version__ = "0.1.0"`. Nothing else.

### `dagproof/__main__.py`: the command line
- **What it does.** Parses `solve <plan>`, `check <plan> <answer>`, a bare `<plan>` (same as `solve`), `-h`, and `-` for standard input (`run`, lines 66–87).
- **Why it is separate.** It is the only place that knows about processes: arguments, streams and exit codes. The solver and the checker never print or exit.
- **Edges it guards.**
  - It reads at most `MAX_FILE_BYTES + 1` bytes (`read_input`, line 28), so a huge file costs at most 16 MiB of memory before E104 stops it.
  - The standard streams are fetched inside the `try` (lines 96–100), so even a missing stream cannot produce a traceback.
  - Output is encoded by the program itself with `backslashreplace` (`_write`, line 59), so the console code page cannot make an error message fail. `tests.test_cli_process.RealProcess.test_non_ascii_path_in_error_message` runs this in a real process.
  - A broken pipe is exit 3; Ctrl+C is 130 (lines 107, 121).
  - `check` is imported only when used (line 51): the solver path never loads the checker.
- **Tests.** `tests.test_errors.CommandLine` (exit codes, usage errors, the `path:line:column: code` shape), `tests.test_errors.InternalError.test_e900_on_unexpected_exceptions`, and `tests/test_cli_process.py`, which runs `python -m dagproof` as a real process.

### `dagproof/errors.py`: one table of codes
- **What it does.** `CODES` (lines 9–33) holds every plan error of SPEC section 3 plus `E900`. `PlanError` (line 42) carries a code, a 1-based line and a 1-based character column (0:0 for whole-file errors). It refuses a code that is not in the table (line 46). `format` gives the exact SPEC shape `<path>:<line>:<column>: <code> <message>`.
- **Why it is separate.** A single list means a code cannot be invented in one module and missing from the SPEC. `tests.test_errors.CommandLine.test_every_code_is_in_the_table` compares the table with SPEC.md.
- **`key()`** (line 64) is the position used to pick the first of several errors.

### `dagproof/reader.py`: bytes to statements
This is the largest part of the solver side, because the Precision discipline is judged on "correctness under hostile input". It has two layers.

**Text layer** (`lines`, line 114):
1. E104 first, on the byte count, before anything is decoded (`check_size`, line 65; SPEC 1.5 "Which error is first").
2. A single BOM at the start is dropped (line 120).
3. `_first_bad_byte` (line 97) finds the earliest byte that is a text error: invalid UTF-8, NUL, a BOM elsewhere, or a CR not followed by LF.
4. If there is none, the whole text is decoded once and CRLF becomes LF (line 124). If there is one, every line before it is read normally, and the line that holds it is examined on its own (`_examine`, line 138), which returns the leftmost text error on that line.

Why so: SPEC 1.5 says text errors win over syntax errors on the same line, and that among text errors the smaller column wins. Reading the clean part of the file first keeps errors in file order: a syntax error on line 3 still beats a NUL on line 9.

**Blank lines in bulk** (`_clean_lines`, line 78). Lines that hold no statement are skipped by one regular expression over the whole text (`_STATEMENT_LINE`, line 73), not by a Python loop per line. An outside test run found that a legal 16 MiB file of empty lines took 28 s; it now takes about 1.2 s (`tests/heldout/PROVENANCE.md`, "Judge run 1: blank lines"; README, "Numbers"). A line over 4096 characters is found by a second expression (`_LONG_LINE`) and reported as E103 at column 4097 once every earlier line has been read.

**Syntax layer** (`parse_line`, line 233). Two paths:
- a **fast path**, one regular expression `_FAST_TASK` (line 206) that matches only well-formed `task` lines. It never reports an error; anything it does not match goes to the scanner;
- the **reference scanner** `_parse_line` (line 249), which walks the line token by token and reports the exact error position.

Why two paths: the plan can have 200 000 task lines, and the regex makes the common case fast, but the scanner is the one that defines the positions. `tests.test_reader.FastPathAgreesWithScanner.test_random_lines` builds 6000 random lines from tricky tokens and asserts that both paths give the same statement or the same code and column.

**Edges it guards** (each named in SPEC 1.1 and 1.5):
- `NAME_RE` and `DURATION_RE` (lines 31–32) spell out `[A-Za-z0-9]`: Python's `\d` and `\w` would accept Arabic or fullwidth digits and non-ASCII letters. Fixtures `tests/hostile/arabic_digit.plan` and the homoglyph `tests/hostile/homoglyph_keyword.plan` (a Cyrillic `а` in `task`) prove the rejection.
- `parse_duration` (line 188) rejects a leading zero (E112) before it looks at size, and checks the number of digits before calling `int()`, so a 4000-digit duration never reaches Python's integer conversion.
- Keywords are not reserved (SPEC 1.5): where a name is expected, `deadline` or `after` is a name. After a name in the `after` list, `by` starts the `by` part (`tests.test_reader.Tokens.test_by_after_a_name_starts_the_by_part`, `tests.test_solve.Feasible.test_keywords_as_names`).
- A comma separates names only inside the `after` list (`_after_list`, line 316). `after,` with nothing before the comma is "empty item" (line 294).
- A missing token is E114 one column after the last non-blank character (the `missing` helper, line 255; SPEC 1.5 "Positions").

**Tests.** `tests/test_reader.py` (36 hostile fixtures in `tests/hostile/` given as raw bytes, plus `FixturesAreWhatTheyClaim`, which checks at the byte level that each fixture really contains the BOM, CRLF, lone CR or line length its name says) and `tests.test_errors.E1xxText`, `E11xSyntax`.

### `dagproof/model.py`: statements to a checked plan
- **What it does.** `build` (line 47) counts tasks and dependencies, then checks the whole-file limits (E105, E106, E120 at 0:0), then the ambiguities E201–E205, and returns a `Plan` with tasks numbered in definition order (line 15).
- **Bounded memory.** Past a limit it only counts (line 59), so 300 000 task lines do not build 300 000 objects before E105.
- **Ambiguity, not guessing.** A task defined twice (E201), a dependency listed twice in one list (E202), a name that is never defined (E203), two names that differ only in case (E204), two `deadline` lines (E205). All of them are collected and the one at the smallest (line, column) is raised (line 99), which is SPEC 1.5 "file order". E203 adds a "did you mean" hint when the name matches a defined task up to case (line 94), but it is still an error: README "Decisions" explains that a typo in a dependency is the most likely real mistake, and a guess would give a confident wrong schedule. `examples/typo.plan` shows it: `biuld` gives E203 at 5:20.
- **`Plan.limit`** (line 31) is the tighter of the task's `by` and the plan's `deadline`, or `None`.
- **Tests.** `tests.test_errors.E2xxAmbiguous`, `tests.test_errors.Limits`, `tests.test_errors.Precedence`, `tests.test_limits.TaskLimit`, `tests.test_limits.DependencyLimit`.

### `dagproof/solve.py`: the solver
Explained in section 4. Three result classes: `Feasible`, `Cycle`, `DeadlineMissed` (lines 21–46). `solve` (line 110) returns exactly one of them; a cycle wins over a missed deadline, which wins over a schedule.

### `dagproof/proof.py`: the answer as JSON
- **What it does.** `answer` (line 15) turns a result into key/value pairs in the order SPEC 4 lists them; `render` (line 47) writes one key per line and one schedule entry per line, in definition order.
- **Why it is separate.** The solver works with task numbers; only this file turns them back into names and fixes the output shape. Keeping it out of `solve.py` keeps the algorithm free of formatting.
- **Tests.** `tests.test_solve.AnswerFormat` (key order, definition order, integers only).

### `dagproof/check.py`: the independent checker
Explained in section 5. The module docstring (lines 12–52) lists every failure code, C101 to C151, one per condition.

### `dagproof/check_reader.py`: the checker's own plan reader
- **What it does.** Reads a plan into `{name: (duration, [deps], by)}` and a deadline, with the same error codes and positions as `reader.py` + `model.py`, but written by another author from SPEC.md only.
- **How it differs.** It works on bytes, not on decoded text: `_byte_level` (line 58) decodes one line at a time, `_lex` (line 89) splits words, and `_Reader` (line 141) collects E2xx errors while reading and raises them in `finish` (line 244). Its bulk skip of blank lines uses byte patterns (`_STMT`, `_SPECIAL`, `_LONG`, lines 270–272), not the solver's text patterns.
- **Why a second reader at all.** One reader tested against its own tests can only show that it agrees with itself. Two readers written apart, compared on every edge case, can show where one of them misreads the SPEC. The comparison found four kinds of disagreement, all of them bugs in this reader as first received, all fixed (`tests/heldout/PROVENANCE.md`, "Reader disagreements", D1–D4).
- **A note in fairness.** Its docstring says the comparison lives in `tests/test_check.py`; it is actually in `tests/test_roundtrip.py`, class `ReadersAgree`. Its `parse_stream` takes a `size_known` argument that it does not use.

### `tests/`, `examples/`, `tools/`
- `examples/*.plan`: a feasible release (`release.plan`, makespan 19), the same release with an 18-day deadline (`late.plan`), a cycle (`loop.plan`), and a typo (`typo.plan`). `release.18days.json` and `release.ok.json` are answers written by hand to show `check` rejecting and accepting (README, "Check a schedule somebody else made"). `make_big.py` prints a random acyclic plan of 100 000 tasks; it is generated, never committed.
- `tools/graphlib_baseline.py` runs Python's `graphlib.TopologicalSorter` on the held-out cycle, undefined-name and duplicate plans, to show what the standard library alone would miss (README, "graphlib baseline").
- The tests are in section 6.

## 4. The algorithms in words

All of `solve.py` is iterative: no recursion anywhere, so a 50 000-task chain cannot hit Python's recursion limit (`tests.test_limits.BigPlans.test_50k_chain`, `test_50k_cycle`; the held-out round 2 plan `s41` is a 200 000-task chain).

**Topological order** (`topological_order`, line 48). Kahn's algorithm: count for every task how many dependencies it still waits for; start with the tasks that wait for none; take one, and for each task that depends on it lower its count; a task whose count reaches zero joins the queue. If every task is taken, the order is complete. If some are left over, they lie on a cycle or behind one.

**Finding the cycle** (`find_cycle`, line 71). Every left-over task has at least one left-over dependency (otherwise Kahn would have taken it). So start at a left-over task and keep stepping to a left-over dependency; with finitely many tasks the walk must come back to a task it has seen, and the part of the walk from that task on is a cycle. The walk visits each task at most once. The cycle is reversed into SPEC order (each task in the `after` list of the next) and rotated to start at the smallest name.

**Earliest start and longest path** (`solve`, lines 121–130). In topological order, a task starts when the last of its dependencies ends (day 0 if it has none), and it remembers which dependency that was (`pred`). Following `pred` back from any task gives a chain whose durations add up exactly to that task's end, because each task in the chain starts exactly when the previous one ends and the first one starts on day 0 (`chain_to`, line 101).

**Why the critical path proves that nothing is faster.** Take a chain t1, t2, …, tk where each task is in the `after` list of the next. In any valid schedule, t2 cannot start before t1 ends, t3 not before t2 ends, and so on, so tk ends no earlier than the sum of their durations. The makespan is at least that sum. The solver's schedule reaches exactly that sum, so it is optimal, and the chain is a certificate anyone can check by adding numbers. The same argument proves a deadline miss: if a chain ending in task T has length 19 and T's limit is 18, T ends late in every schedule (`examples/late.plan`).

**Which deadline proof is printed** (lines 132–142). Of all tasks that end after their limit, the one with the largest overrun; among equal overruns, the name that sorts first by code point (SPEC 4.2). In `examples/late.plan`, `test` and `release` both overrun by one day, so the answer names `release`.

**Ties.** Whenever two dependencies end on the same day, or two tasks share the largest end, the smaller name wins (`_later`, line 96), never the line order. That is why reordering the lines of a plan does not change the answer (`tests.test_properties.Invariance.test_reordering_and_reformatting_lines`, `tests.test_solve.Feasible.test_ties_broken_by_name_not_line_order`).

**Cost.** Reading is linear in the file size. Kahn's order, the cycle walk, the times and the proof each touch every task and every dependency a bounded number of times: O(tasks + dependencies), with name comparisons of at most 64 characters. All numbers are Python integers, so values up to 2 × 10^14 (200 000 tasks of 10^9 days, SPEC 4.2) stay exact (`tests.test_solve.Feasible.test_large_values_stay_exact`). README, "Numbers", measures 1.81 s to solve 100 000 tasks and 2.63 s to check the answer, on a mini PC, worst of three runs.

## 5. The checker

**Why it exists.** A test that compares the solver with an expected output shows that the solver matches somebody's expectation. A checker that verifies the proof shows that the answer is true, whoever produced it. `python -m dagproof check` accepts an answer only if every statement in it holds for the plan, so it can verify a schedule written by hand (`examples/release.ok.json` is accepted, `examples/release.18days.json` is rejected with C117).

**Why it is written apart.** Another agent wrote `check.py`, `check_reader.py` and `tests/test_check.py` from SPEC.md only, without seeing the solver; they were integrated unchanged in commit `29c53fd` (README, "How AI tools were used"; PROVENANCE, "Checker aligned with SPEC 1.5"). `tests.test_check.Independence.test_checker_imports_no_solver_module` parses the checker's source and fails if it imports `reader`, `model`, `solve` or `proof`.

**What it verifies** (`check`, line 192, and SPEC 5):
- **Feasible** (`_check_feasible`, line 214): every plan task appears exactly once and nothing else does; every entry is two non-negative integers with `end = start + duration`; no task starts before a task in its `after` list ends (C117); every task ends within its limit (C118); `makespan` is the largest end; the critical path is a real chain in the plan whose durations add up to the makespan.
- **Cycle** (`_check_cycle`, line 288): every element is a plan task, none repeats, each is in the `after` list of the next, and the last is in the `after` list of the first.
- **Deadline** (`_check_deadline`, line 301): the task exists and has a limit; `limit` is the right one; `chain` is a chain of distinct plan tasks ending with the task (C151: a chain that goes round a cycle can be any length and proves nothing); `length` is its sum; and `length > limit`.
- **The JSON itself**: duplicate keys fail (C104, via `_pairs_hook`); `NaN` and `Infinity` are not JSON (exit 3); `true`, `5.0` and `"5"` are not integers; an integer of more than 20 digits fails with C105 instead of reaching Python's 4300-digit `int()` limit (`HugeInt`, line 104).
- **A guard of its own, C125** (`_zero_cycle_guard`, line 264). A cycle made only of 0-day tasks could have a schedule that meets every listed condition (all its tasks start and end on the same day), yet SPEC 3.2 says any cycle is infeasible. Any cycle with a positive duration already fails C117; the guard runs Kahn's algorithm on the edges between tasks that start on the same day where the dependency takes 0 days, and fails if those edges contain a cycle (`tests.test_check.Checks.test_zero_cycle_feasible_rejected`).

**What it does not require.** The earliest-start schedule. Any valid schedule with a true critical path passes, because the path, not the start days, proves the makespan (SPEC 5.1; `tests.test_check.Checks.test_good_non_earliest_schedule_accepted`).

**If the solver made a mistake.** Every kind of wrong answer has to break a stated condition:
- a makespan that is too long cannot have a chain adding up to it, because every chain is at most the true optimum;
- a schedule that breaks a dependency or a limit fails C117 or C118;
- a cycle that is not there fails C134;
- a false deadline miss fails C149 or C150.

`tests.test_roundtrip.RoundTrip` runs every answer the solver prints on the examples, the hostile fixtures, the held-out round 1 plans and random plans through the checker, and `test_corrupted_answers_are_rejected` changes answers on purpose and expects a rejection. The one mistake the checker cannot see is the solver refusing a good plan with exit 2. That is covered from the other side: the two readers must agree (section 6), and none of the held-out good plans may be rejected (`tests.test_heldout.Solve.test_no_good_plan_rejected`).

## 6. The tests

`python -m unittest` runs 208 tests in about a minute; 11 of them are skipped unless `DAGPROOF_SLOW=1` is set, because they regenerate the big held-out files (README, "Run it"). What each file is for:

| File | What it proves |
|---|---|
| `tests/test_reader.py` | every format edge of SPEC 1 on raw-byte fixtures; the fast path agrees with the scanner |
| `tests/test_errors.py` | every error code at its exact line and column, the order of errors, exit codes, E900 |
| `tests/test_solve.py` | hand-computed cases: diamonds, milestones, ties, cycles, deadlines, the examples, the answer format |
| `tests/test_properties.py` | against brute force on 400 random plans of up to 7 tasks (all paths enumerated), against repeated relaxation up to 300 tasks, invariance under renaming and reordering, 600 byte-mutated plans that must never give a traceback |
| `tests/test_check.py` | the checker: each failure code, its own reader, its command line, and the independence test |
| `tests/test_roundtrip.py` | every solver answer passes the checker; the two readers agree on 36 fixtures, 118 held-out plans, 4000 random byte mutations and 4000 random token plans |
| `tests/test_limits.py` | 100 000 tasks, 50 000-task chains and cycles, exactly 200 000 tasks and 1 000 000 dependencies accepted and one more rejected, cheap blank lines |
| `tests/test_cli_process.py` | the same in a real `python -m dagproof` process |
| `tests/test_heldout.py`, `tests/test_heldout_round2.py` | the sealed held-out sets (section 7) |
| `tests/test_readme_claims.py` | every test named in the README's claims table exists, and every README command gives the exit code written next to it |
| `tests/verifier.py` | a third, deliberately small verifier used only by the property tests; it imports nothing from the solver |

**Why the tests do not compare output text.** A test that compares printed text breaks when a message is reworded and passes when a wrong answer happens to print the expected words. dagproof's tests read the output by contract instead (`tests/helpers.py`, docstring): the exit code, the JSON answer checked as a proof, and the `path:line:column: code` prefix of an error. The message text may change (SPEC 3). README, "Decisions", names the two exceptions: tests for two message problems the outside test run found.

## 7. Held-out sets

The full record is in `tests/heldout/PROVENANCE.md`; in short:

- **Round 1** (`tests/heldout/round1/`, 118 plans). Written by a separate agent that saw only `SPEC.md` of the first commit, never the code. Sealed with SHA-256 at 19:09:17 on 18 Dec 2026, 47 seconds before the first implementation commit. First run: 118/118, none of the 10 good plans rejected. One position the author had marked uncertain was amended to follow SPEC 1.5 (`bad_51`, E114 at 2:19, not 2:18), with the reason written down. No code changed because of round 1. The caveat, stated in the README too: SPEC 1.5, which answers the author's eleven open questions, was committed before the solver, so on those points the solver was written to a SPEC that already decided them.
- **Round 2** (`tests/heldout/round2/`, 129 cases: 47 plans for `solve`, 82 plan + answer pairs for `check`). Written by another agent that saw only the SPEC with section 1.5, neither the code nor round 1. First run: 129/129 with the alternatives the author allowed for open questions, 127/129 against the author's first choice. The two: a 5000-digit integer in an answer gave exit 3 instead of 1, and a BOM before the answer was accepted. Both led to SPEC 5.1 decisions; the checker gained C105 and C151.
- **Rules.** `expected.json` stays byte-exact as sealed; a changed expectation is listed with its reason and SPEC line in `AMENDMENTS` in the test and in PROVENANCE (`tests.test_heldout.Sealed.test_amendments_have_a_reason`). Files over 1 MB are regenerated from the sealed generators and checked against the seal instead of being committed.
- **Judge run 1.** A fresh agent with no prior context cloned the repository at `855d40a` and tried to break it against the competition rules. README, "Held-out testing", lists what it found and what changed.

## 8. What we would do next, and why not now

- **A calendar** (weekends, holidays, time zones). README "Decisions": a calendar adds many rules that are not about precision, and no proof can check them. Whole days from day 0 keep every answer provable by addition.
- **Resources and people.** With limited resources the problem becomes resource-constrained project scheduling, which is NP-hard in general, and a short certificate of optimality no longer exists. Every answer dagproof gives today can be checked in linear time; that is the point of the project.
- **An `explain` command.** Our plan written before the window (not in this repository) listed `solve`, `check` and `explain`; it was cut so that the checker and the proofs could be finished. `python -m dagproof check` with its failure codes does part of that job.
- **A size limit for answers.** SPEC sets limits for plans only; `check` reads the answer file whole (README, "What it does not do").
- **Line coverage.** Not reported, because coverage.py is a third-party package and the project uses the standard library only (README, "Numbers").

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
