# dagproof

[![test](https://github.com/AndroidiTesty/dagproof/actions/workflows/test.yml/badge.svg)](https://github.com/AndroidiTesty/dagproof/actions/workflows/test.yml)

dagproof schedules a plan of tasks with dependencies and deadlines, and every answer it gives carries a proof that a separately written checker verifies without trusting the solver.

**Discipline: Precision** (Code Olympics, Winter 2026) · [SPEC.md](SPEC.md), the contract · [EXPLAIN.md](EXPLAIN.md), every file and algorithm explained · [CI](https://github.com/AndroidiTesty/dagproof/actions/workflows/test.yml), 3 OS × Python 3.10/3.12/3.13 · [Build](#build), one-file `dagproof.pyz` ([download from the latest Release](https://github.com/AndroidiTesty/dagproof/releases/latest))

**The number.** On the held-out plans of three classes (a cycle, a dependency that is never defined, a task defined twice), Python's `graphlib` names the real problem in **15 of 21**; dagproof in **21 of 21** ([graphlib baseline](#graphlib-baseline)). Two held-out sets written from the SPEC by authors who never saw the code passed on their first run: **118/118** and **129/129** (127/129 against the second author's first choice where they allowed alternatives). Two fresh judge runs with no prior context tried to break it; the defects they found are fixed, each with a regression test ([Held-out testing](#held-out-testing)).

## Run it

Python 3.10 or later, standard library only, nothing to install.

```
git clone https://github.com/AndroidiTesty/dagproof
cd dagproof
python -m dagproof examples/release.plan     # exit 0: schedule, makespan 19, critical path
python -m unittest                           # 236 tests, about 35 s
```

15 slow tests are skipped by default; `DAGPROOF_SLOW=1 python -m unittest` runs all of them in about 8 minutes ([Numbers](#numbers)).

## Check a schedule somebody else made

Every answer has a proof: a feasible schedule comes with a critical path that shows no schedule can be shorter; "impossible" comes with a cycle or with a dependency chain that is longer than the deadline. `check` verifies such a proof, including one you wrote by hand.

`examples/release.18days.json` was written by hand, not by the solver: someone claims the release in `examples/release.plan` fits into 18 days.

```
python -m dagproof check examples/release.plan examples/release.18days.json     # exit 1
C117 'test' starts on day 14 before 'build' ends on day 15
```

`examples/release.ok.json`, also written by hand, starts `docs` later than the solver would. It is still a valid schedule with a valid proof, so `check` accepts it:

```
python -m dagproof check examples/release.plan examples/release.ok.json         # exit 0
```

## Build

The whole program as one file, made with the standard `zipapp` module ([`tools/build_pyz.py`](tools/build_pyz.py)):

```
python tools/build_pyz.py                                   # writes dist/dagproof.pyz
python dist/dagproof.pyz examples/release.plan              # exit 0, same answer as python -m dagproof
python dist/dagproof.pyz check examples/release.plan examples/release.18days.json   # exit 1, C117
```

It runs anywhere Python 3.10+ runs, with the same exit codes and messages, and `check` in it still runs with every solver module blocked (`tests/test_build.py` builds it into a temporary directory and runs these commands). `dist/` is not committed. Every tag `v*` builds the same file in CI from that commit, after the full test suite, and attaches it to the [GitHub Release](https://github.com/AndroidiTesty/dagproof/releases) (`.github/workflows/release.yml`).

## Try to break it

| Exit | `solve` (`python -m dagproof <plan>`) | `check <plan> <answer>` |
|---|---|---|
| 0 | feasible: schedule and critical path printed | the answer is valid for this plan |
| 1 | infeasible: cycle or deadline proof printed | the answer is invalid: `Cnnn reason` printed, codes in [SPEC.md](SPEC.md) 5 |
| 2 | the plan is broken or ambiguous: `path:line:column: Ennn message` | same, for the plan |
| 3 | usage error: arguments, missing file, answer that is not JSON | same |

```
python -m dagproof examples/late.plan                        # exit 1: chain of 19 days, limit 18
python -m dagproof examples/loop.plan                        # exit 1: cycle code, fix, review
python -m dagproof examples/typo.plan                        # exit 2: E203 at 5:20, 'biuld' is never defined
python -m dagproof tests/hostile/homoglyph_keyword.plan      # exit 2: E110, the 'a' in 'task' is Cyrillic
python -m dagproof tests/hostile/nul_byte.plan               # exit 2: E101 at 2:7
python -m dagproof check examples/release.plan examples/loop.plan    # exit 3: the answer is not JSON
python -m dagproof no_such.plan                              # exit 3
```

A plan can also come from standard input: `python -m dagproof -`. The program never prints a Python traceback; an unexpected internal failure is reported as `E900` with exit 2. Every `python -m dagproof` command in this README marked `# exit N` is run by `tests/test_readme_claims.py`, which compares the exit codes with the ones written here; the `dagproof.pyz` commands under Build are run by `tests/test_build.py`.

## Hostile input

The brief names four kinds of bad input; this is what dagproof does with each (codes in [SPEC.md](SPEC.md) section 3, all exit 2 with `path:line:column: code`):

- **empty**: an empty file, only comments, only blank lines, only a BOM: E120 at 0:0.
- **broken**: invalid UTF-8 (E100), NUL (E101), CR without LF (E102), a BOM anywhere but the start (E107), an unknown statement (E110, including `TASK` and a Cyrillic `tаsk`), an invalid name (E111), an invalid duration (E112: `05d`, `1.5d`, `-1d`, `١d`, `１d`), extra or missing tokens (E114).
- **huge**: over 16 MiB (E104, checked before reading), a line over 4096 characters (E103), over 200 000 tasks (E105), over 1 000 000 dependencies (E106), a duration over 10^9 (E113).
- **ambiguous**: a task defined twice (E201), a dependency listed twice (E202), a name that is never defined (E203, also when it differs only in case or in `-` vs `_`), two names that differ only in case (E204), two `deadline` lines (E205).

Only the first error is guaranteed; which one is first is fixed by SPEC 1.5, so two correct implementations report the same code at the same line and column.

## What it does not do

- No calendar: no weekends, holidays or time zones. Durations are whole days counted from day 0.
- No resources or people: a task can start as soon as its dependencies are done.
- No fractional durations, no uncertainty estimates.
- It does not guess. A typo in a dependency (E203), a task defined twice (E201), two names that differ only in case (E204) or two `deadline` lines (E205) stop it with an error instead of a schedule.
- Hard input limits: file 16 MiB, line 4096 characters, 200 000 tasks, 1 000 000 dependencies, any duration 1 000 000 000 days ([SPEC.md](SPEC.md) 1.4). Over a limit it stops with an error.
- Answer limits for `check`: 64 MiB and 512 levels of JSON nesting; over either the answer is invalid (C106, C107, exit 1), never "not JSON" ([SPEC.md](SPEC.md) 5.1).

## Input format

```
# a small release
deadline 30d
task design 5d
task build 10d after design
task docs 3d after design
task test 4d after build, docs by 25d
task release 0d after test
```

`task <name> <duration> [after <name>, ...] [by <duration>]` and `deadline <duration>`. Names are case-sensitive, durations are whole days (`0d` is a milestone), `#` starts a comment, LF and CRLF both work. The full grammar, every error code with its exact position, and the order in which errors are reported are in [SPEC.md](SPEC.md), the contract the solver, the checker and the held-out tests are written against.

## Output and proofs

`solve` prints JSON (SPEC 4):

- **feasible**: the earliest-start `schedule` (`[start, end]` per task), the `makespan`, and a `critical_path`, a chain of tasks, each in the `after` list of the next, whose durations sum to the makespan. That chain is the proof that no schedule is shorter.
- **cycle**: `cycle`, distinct tasks, each in the `after` list of the next and the last in the `after` list of the first.
- **deadline**: a `chain` of distinct tasks ending with `task`, its `length`, and the task's `limit`. `length > limit` proves that `task` cannot end in time in any schedule.

`check` (SPEC 5) reads the plan with its own reader and verifies every statement of the answer: each task once, `end = start + duration`, no task before its dependencies, every limit kept, the makespan, and that the proof is a real chain or a real cycle in this plan. It accepts any valid schedule, not only the earliest-start one, because what proves the makespan is the critical path. It never calls the solver.

```
python -m dagproof solve examples/release.plan -o answer.json
python -m dagproof check examples/release.plan answer.json      # accepted, exit 0
```

`-o` writes the answer in UTF-8 whatever the shell; `> answer.json` gives the same bytes in bash, cmd and PowerShell 7, but Windows PowerShell 5.1 re-encodes it to UTF-16, which `check` rejects with a message that says so.

## graphlib baseline

How much of this would Python's standard library catch on its own? `tools/graphlib_baseline.py` runs `graphlib.TopologicalSorter` on the held-out plans of three classes: a cycle, a dependency on a task that is never defined, and a task defined twice. Each `task` line is read with a simple parser and added with `TopologicalSorter.add(name, *deps)`, then `static_order()` runs.

```
python tools/graphlib_baseline.py -v          # committed plans, about 1 s
python tools/graphlib_baseline.py --all -v    # also the two big round-2 plans, about 100 s
```

Result with `--all` (rounds 1 and 2 together):

| class | plans | graphlib rejects | dagproof gives the expected answer |
|---|---|---|---|
| cycle | 15 | 15 | 15 |
| undefined | 4 | 0 | 4 |
| duplicate | 2 | 1 | 2 |

graphlib finds every cycle. It accepts every undefined name (`ghost`, `Design` for `design`, `a_b` for `a-b`, `build` for `Build`): it adds a new task with no dependencies and schedules it. It merges a second definition into the first without a word. The one "duplicate" plan it rejects (`s33_E201_beats_cycle`) also contains a cycle, and graphlib reports that, not the duplicate. graphlib reports the problem itself in 15 of 21 plans; dagproof in 21 of 21. Without `--all`, the cycle row is 13 / 13 / 13 (the two big round-2 plans are skipped).

## Held-out testing

Held-out sets are written from SPEC.md only, by an author who does not see the code, sealed with SHA-256, and opened only afterwards. Expectations are never edited: a changed expectation is listed, with its reason and the SPEC line, in `AMENDMENTS` in the test and in [tests/heldout/PROVENANCE.md](tests/heldout/PROVENANCE.md), which has the full record.

**Round 1** (`tests/heldout/round1/`, 118 plans: 108 edge and hostile cases, 10 realistic plans).
- *Who and what they saw:* a separate agent of the team, given only `SPEC.md` of the first commit (`8f8972e`), which did not yet have section 1.5.
- *Sealed:* 2026-12-18 19:09:17 +0100, 47 seconds before the first implementation commit (`72157eb`).
- *First run:* 118/118, no good plan rejected (0 of 10). The caveat: the author listed eleven open questions, and SPEC 1.5, which answers them, was committed before the solver. The builder saw the questions (not the expectations), so on those points the solver was written to a SPEC that already decided them. The 30 positions the author marked uncertain were scored by code and line only; compared exactly, 29 matched and one (`bad_51`, E114 at 2:19, not 2:18) was amended following SPEC 1.5.
- No code was changed because of round 1.

**Round 2** (`tests/heldout/round2/`, 129 cases: 47 plans for `solve`, 82 plan + answer pairs for `check`).
- *Who and what they saw:* another agent, given only `SPEC.md` with section 1.5 (the SPEC of `855d40a`). It saw neither the code nor round 1.
- *Sealed:* 2026-12-18 19:47:08 +0100.
- *First run:* 129/129 with the alternatives the author allowed for their sixteen open questions; 127/129 against the author's first choice. The two: a 5000-digit integer in an answer gave exit 3 (Python's own 4300-digit limit leaked into the exit code), and a BOM before the answer JSON was accepted.
- *What changed:* every question was decided in the SPEC (marked "added after held-out round 2"). Two were code changes in the checker: a deadline `chain` must list distinct tasks (C151), and an integer over 20 digits is an invalid answer, exit 1 (C105). The eight cases with alternatives are now compared against the one decided exit code; two of them take the author's alternative (`c67`, `c76`).

**Judge run 1.** A fresh agent run with no prior context cloned the repository at `855d40a`, read only the rules and the repository, and tried to break it (about 80 hand-made inputs and 3000 random plans against its own reference solver: no traceback, no wrong verdict, no valid plan rejected). It found:
- the README did not say how to run anything (this README is the fix);
- a deadline chain round a cycle was accepted, and a huge integer gave exit 3 (the same two points as round 2; fixed as above);
- a legal 16 MiB file of blank lines took 28 to 44 s; both readers now skip blank and comment-only lines in bulk (1.2 s / 1.7 s, below);
- SPEC 4.1 and 5 seemed to disagree about the earliest start (SPEC 4.1 and 5.1 now say that `solve` prints it and `check` does not require it);
- the checker said "'by' before 'after'" for `after a after c` with no `by` on the line, and `check` printed usage errors in another shape than `solve`, with raw OS text; both fixed, each with a test.

**Judge run 2.** A second fresh agent run cloned `a7cb595` and scored it 81/100 (68 inputs, 30 of them forged or hostile answers). Its findings, each fixed with a regression test (full list in [PROVENANCE](tests/heldout/PROVENANCE.md), "Judge run 2"):
- deep JSON (3000 levels) and huge answer files gave exit 3 "not JSON"; now they are invalid answers, C107 and C106, exit 1;
- "exact up to 2 × 10^14" was backed by a 2 × 10^11 test; now a 200 000-task chain of 10^9 days is solved and checked;
- the checker's C codes were documented nowhere; SPEC 5 now lists all of them and a test keeps it in step;
- `solve` and `check` named the same OS failure differently; now one `cannot read <path>: <reason>` line;
- 16 MiB over the task limit took 6.7 s / 12.7 s to reject; now about 0.5 s;
- "the checker imports no solver module" was an AST walk only; now `check` runs in a process where the solver modules cannot be imported.

## Numbers

Every push runs [`.github/workflows/test.yml`](.github/workflows/test.yml) on GitHub Actions; all jobs passed on 18 Dec 2026 (run 50385046470, commit `b9449eb`):

| `python -m unittest` | Python 3.10 | Python 3.12 | Python 3.13 |
|---|---|---|---|
| ubuntu-latest | OK | OK | OK |
| macos-latest | OK | OK | OK |
| windows-latest | OK | OK | OK |
| ubuntu-latest with `DAGPROOF_SLOW=1` | | OK, no test skipped (job about 5 min) | |

The first slow run on Linux found one platform difference: the sealed round-2 `gen.py` writes `expected.json` in text mode, so it has CRLF line endings on Windows, where the set was sealed, and LF elsewhere. The test now compares it after exactly that LF to CRLF step and is otherwise byte for byte (`tests.test_heldout_round2.Sealed.test_text_mode_files_are_the_ones_gen_py_writes_in_text_mode`).

The slow tests (`DAGPROOF_SLOW=1`; in Windows `cmd`, `set DAGPROOF_SLOW=1` first; in PowerShell, `$env:DAGPROOF_SLOW=1`): 11 regenerate the round-2 held-out files over 1 MB from the sealed generators (about 95 s) and run the cases that need them; the other four are the 200 000-task chain of 10^9 days through solve and check, the 100 000-task plan, the 16 MiB blank-line files and the over-limit cases read again line by line. The held-out round-1 loops also read their 9 generated plans over 1 MB only then. Every kind of check has a fast representative in the default run.

The timings below are from one machine:

Measured on 18 Dec 2026: Windows 11, Python 3.12.10, a mini PC; the worst of 3 runs, each command as a separate process.

| What | Result |
|---|---|
| `python -m unittest` | 236 tests, 15 skipped, OK; worst 35.2 s (35.2, 33.7, 33.6; measured with 230 tests, the 6 added since run in under 2 s) |
| `python -m unittest` with `DAGPROOF_SLOW=1` | 230 tests (before `solve -o`), none skipped, OK; worst 504 s (495, 481, 504; it regenerates the big held-out files, round 2 alone about 95 s, and reads 20 over-limit cases line by line, about 90 s) |
| `solve` on 100 000 tasks (`examples/make_big.py`, seed 1), exit 0 | 1.81 s |
| `check` of that answer, exit 0 | 2.63 s |
| `solve` / `check` on a 16 MiB file of blank lines ending in an error, exit 2 | 1.23 s / 1.67 s |
| `solve` / `check` on 16 MiB of `task a 0d after b` (932 067 tasks, over the limit) ending in an error, exit 2 | 0.49 s / 0.48 s (was 6.7 s / 12.7 s) |
| the same with every line distinct (`task t<i> 0d after b`, 703 679 tasks) | 1.90 s / 1.96 s |

The slow part of the default test run is the limit tests (200 000 tasks, 1 000 000 dependencies, the over-limit cases) and the held-out sets. Line coverage is not reported: the project uses no third-party packages, and coverage.py is one.

## Claims and the tests that prove them

`tests/test_readme_claims.py` reads this table and fails if a test named here does not exist; it also runs every `python -m dagproof` command in this README that is followed by `# exit N`.

<details>
<summary>24 claims, each with the tests that prove it (click to open)</summary>

| Claim | Tests |
|---|---|
| The makespan equals the longest path found by brute force (all paths, up to 7 tasks, 400 seeds) and by repeated relaxation (up to 300 tasks); every answer passes a third, test-only verifier | `tests.test_properties.AgainstBruteForce.test_small_dags_brute_force`, `tests.test_properties.AgainstBruteForce.test_medium_dags_relaxation` |
| Every cycle that brute force finds is reported as a real cycle, and a cycle wins over a missed deadline | `tests.test_properties.AgainstBruteForce.test_small_graphs_with_cycles`, `tests.test_properties.AgainstBruteForce.test_medium_graphs_with_one_back_edge`, `tests.test_solve.Cycles.test_cycle_takes_priority_over_deadline` |
| Renaming tasks, reordering lines or changing line endings does not change the answer | `tests.test_properties.Invariance.test_renaming_tasks`, `tests.test_properties.Invariance.test_reordering_and_reformatting_lines`, `tests.test_reader.FileLevel.test_line_endings_do_not_change_the_answer` |
| Values stay exact up to 2 × 10^14: a 200 000-task chain of 10^9-day tasks is solved and checked, makespan exactly 2 × 10^14 (needs `DAGPROOF_SLOW=1`, about 10 s); in the default run, a 200-task chain of 10^9 days through solve and check, and checker arithmetic above 2^53 where a float would accept a wrong answer | `tests.test_solve.Feasible.test_max_values_200000_tasks`, `tests.test_solve.Feasible.test_large_values_stay_exact`, `tests.test_check.Checks.test_integers_above_2_53_are_exact` |
| Every answer `solve` prints is accepted by the independent checker (round-1 plans over 1 MB with `DAGPROOF_SLOW=1`); a corrupted answer is rejected | `tests.test_roundtrip.RoundTrip.test_examples`, `tests.test_roundtrip.RoundTrip.test_hostile_fixtures`, `tests.test_roundtrip.RoundTrip.test_heldout_round1`, `tests.test_roundtrip.RoundTrip.test_random_property_plans`, `tests.test_roundtrip.RoundTrip.test_corrupted_answers_are_rejected` |
| Every code `check` can print (C101–C151) is in the table of SPEC 5, and the table has no other | `tests.test_check.FailureCodes.test_every_code_is_in_the_spec_table` |
| The checker imports no solver module, and `python -m dagproof check` runs (exit 0, 1, 2, 3) in a process where importing any solver module fails, with none loaded at the end | `tests.test_check.Independence.test_checker_imports_no_solver_module`, `tests.test_check.Independence.test_check_runs_with_the_solver_modules_blocked` |
| `check` accepts a valid schedule that is not the earliest-start one, and rejects a task that starts before its dependency ends (C117) | `tests.test_check.Checks.test_good_non_earliest_schedule_accepted`, `tests.test_check.Checks.test_start_before_dependency_end` |
| `check` rejects a deadline chain that goes round a cycle (C151) and treats a 5000-digit integer as an invalid answer (exit 1), not as a usage error | `tests.test_check.Checks.test_deadline_chain_round_a_cycle_rejected`, `tests.test_check.Cli.test_long_integers_are_invalid_answers_not_usage_errors` |
| Every error code of SPEC 3 is produced at the exact line and column | `tests.test_errors.CommandLine.test_every_code_is_in_the_table`, `tests.test_errors.E1xxText.test_e100_invalid_utf8`, `tests.test_errors.E11xSyntax.test_e114_syntax_error`, `tests.test_errors.E2xxAmbiguous.test_e203_unknown_dependency`, `tests.test_errors.Precedence.test_e2xx_in_file_order` |
| 36 hostile files (bad UTF-8, NUL, lone CR, BOMs, homoglyphs, NBSP, U+2028, fullwidth and Arabic digits, 4096/4097-character lines) give the expected code and position, and are what their names say at the byte level | `tests.test_reader.FixtureResults.test_each_fixture`, `tests.test_reader.FixturesAreWhatTheyClaim.test_lone_cr_fixtures`, `tests.test_reader.FixturesAreWhatTheyClaim.test_line_length_fixtures_are_measured_in_characters` |
| The two readers, written apart, give the same code, line and column (or the same plan) on the hostile files, the 109 committed round-1 plans (all 118 with `DAGPROOF_SLOW=1`), 4000 random byte mutations and 4000 random token plans | `tests.test_roundtrip.ReadersAgree.test_hostile_fixtures`, `tests.test_roundtrip.ReadersAgree.test_heldout_round1`, `tests.test_roundtrip.ReadersAgree.test_random_byte_mutations`, `tests.test_roundtrip.ReadersAgree.test_random_token_plans` |
| Random byte mutations never produce a traceback or an answer outside the contract; an internal failure is E900 with exit 2 | `tests.test_properties.HostileMutations.test_mutations`, `tests.test_errors.InternalError.test_e900_on_unexpected_exceptions` |
| Exit codes 0, 1, 2 and 3, also in a real `python -m dagproof` process | `tests.test_errors.CommandLine.test_exit_codes`, `tests.test_errors.CommandLine.test_usage_errors_exit_3`, `tests.test_cli_process.RealProcess.test_feasible_example`, `tests.test_cli_process.RealProcess.test_broken_plan_from_file` |
| `check` reports usage errors in the same shape as `solve`, without raw OS text or Python exception names; a missing file or a directory gives the same `dagproof: cannot read <path>: <reason>` line in both | `tests.test_errors.CommandLine.test_check_usage_errors_have_the_same_shape_as_solve`, `tests.test_errors.CommandLine.test_unreadable_paths_have_one_message_in_solve_and_check` |
| Limits are exact: 200 000 tasks and 1 000 000 dependencies are accepted, one more is rejected; a file over 16 MiB is rejected first | `tests.test_limits.TaskLimit.test_200000_tasks_accepted`, `tests.test_limits.TaskLimit.test_200001_tasks_rejected`, `tests.test_limits.DependencyLimit.test_1000000_deps_accepted`, `tests.test_limits.DependencyLimit.test_1000001_deps_rejected`, `tests.test_reader.FileLevel.test_e104_size_limit_is_on_bytes_and_checked_first` |
| A plan of 100 000 tasks is solved and its answer verified (`DAGPROOF_SLOW=1`); 50 000-task chains and cycles work without recursion | `tests.test_limits.BigPlans.test_100k_tasks`, `tests.test_limits.BigPlans.test_50k_chain`, `tests.test_limits.BigPlans.test_50k_cycle` |
| A 16 MiB file over the task limit is rejected in under 3 s by `solve` and `check`, and a line error in it still comes before E105/E106: 20 hand-made over-limit cases, 4000 random mutations with the limits set to 3 tasks and 4 dependencies, and (with `DAGPROOF_SLOW=1`) the 20 cases read again line by line | `tests.test_limits.OverLimit.test_16_mib_over_the_task_limit_fails_fast`, `tests.test_limits.OverLimit.test_over_limit_errors_in_both_readers`, `tests.test_limits.OverLimit.test_shortcut_on_random_mutations_with_small_limits`, `tests.test_limits.OverLimit.test_over_limit_shortcut_agrees_with_line_by_line_reading` |
| Files of blank or comment-only lines are cheap in both readers: five 4 MiB shapes under 3 s each, and the same five at 16 MiB with `DAGPROOF_SLOW=1` | `tests.test_limits.LineCount.test_blank_lines_are_cheap_in_both_readers`, `tests.test_limits.LineCount.test_16_mib_blank_lines_are_cheap_in_both_readers` |
| Held-out round 1: all 118 sealed plans give the sealed expectation (the 9 generated plans over 1 MB with `DAGPROOF_SLOW=1`; the default run checks the other 109); none of the 10 good plans is rejected; the files match their seal | `tests.test_heldout.Solve.test_every_plan`, `tests.test_heldout.Solve.test_no_good_plan_rejected`, `tests.test_heldout.Sealed.test_committed_files_match_sealed`, `tests.test_heldout.Sealed.test_regenerated_set_matches_sealed` |
| Held-out round 2: all 129 sealed cases pass (10 of them need `DAGPROOF_SLOW=1`); the files match their seal | `tests.test_heldout_round2.Solve.test_every_plan`, `tests.test_heldout_round2.Check.test_every_pair`, `tests.test_heldout_round2.Sealed.test_committed_files_match_sealed` |
| The graphlib baseline numbers below | `tests.test_readme_claims.GraphlibBaseline.test_numbers_in_readme` |
| The commands in this README give the exit codes written next to them | `tests.test_readme_claims.ReadmeCommands.test_commands_give_the_stated_exit_codes` |
| `python tools/build_pyz.py` builds one file that solves and checks like `python -m dagproof`, and its `check` runs with the solver modules blocked | `tests.test_build.Pyz.test_solve_release_plan`, `tests.test_build.Pyz.test_check`, `tests.test_build.Pyz.test_check_runs_with_the_solver_modules_blocked` |

</details>

## Decisions

- **Standard library only**, so `git clone` and one command are enough.
- **Whole days from day 0, no calendar**: a calendar would add many rules that are not about precision and that no proof can check.
- **Iterative algorithms** (Kahn's order for the schedule, a plain walk among the unordered tasks for the cycle proof): a 200 000-task chain does not hit Python's recursion limit.
- **A separate checker with its own reader**, written from the SPEC by another author who did not see the solver. Two readers that agree on every byte-level edge case are stronger evidence than one reader tested against itself; the harness that compared them found four kinds of disagreement, all bugs in the checker's reader, all fixed (PROVENANCE, "Reader disagreements").
- **Tests check meaning, not text**: answers are checked as proofs, errors by code, line and column. Message text may change. The exceptions are the two tests for the judge's message findings (a message that wrongly named `by`, and the shape of `check`'s usage errors).
- **The plan is refused when it is ambiguous** (E2xx) instead of guessed: a typo in a dependency name is the most likely real-world mistake, and a guess would give a confident wrong schedule.

## How AI tools were used

dagproof was built during the competition window by Night Shift, a team of AI agents working in Claude Code (Claude models by Anthropic). The registered participant is the human who is responsible for the submission. The roles were separate agent runs:

- **Builder**: wrote SPEC.md, the reader, the solver, the command line, the tests and this README, and made every commit.
- **Independent checker author**: given only SPEC.md, wrote `dagproof/check.py`, `dagproof/check_reader.py` and `tests/test_check.py` without seeing the solver; integrated unchanged in `29c53fd`, later aligned with SPEC 1.5 where the harness or the SPEC showed a bug.
- **Two held-out authors**: each given only SPEC.md, never the code or the other round; they wrote the sealed sets, their generators and reference solvers.
- **Two fresh judge runs**: agents with no prior context that cloned the repository and tried to break it against the competition rules; their findings are listed above.

All of this is visible in the commit history and in [tests/heldout/PROVENANCE.md](tests/heldout/PROVENANCE.md). [EXPLAIN.md](EXPLAIN.md) walks through every file of the code, the algorithms, the checker, the tests and the held-out sets, each statement with the file, line or test it comes from.

## License

MIT, see [LICENSE](LICENSE).
