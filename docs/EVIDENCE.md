# dagproof: the evidence

Everything [README.md](../README.md) claims, with the test or the command that shows it. Start with the claims table; the sections under it are the longer records. Every number here has one home: this file, or the table it names.

- [Claims and the tests that prove them](#claims-and-the-tests-that-prove-them)
- [The proof baseline](#the-proof-baseline) (the table under "The number" in the README)
- [graphlib baseline](#graphlib-baseline)
- [Held-out testing](#held-out-testing)
- [Outside test runs](#outside-test-runs)
- [Numbers](#numbers): test count, CI, timings, coverage
- [How the code was written](#how-the-code-was-written)

## Claims and the tests that prove them

32 claims. `tests/test_readme_claims.py` reads this table and fails if a test named here does not exist, or if the number of claims above is not the number of rows.

| Claim | Tests |
|---|---|
| The makespan equals the longest path found by brute force (all paths, up to 7 tasks, 400 seeds) and by repeated relaxation (up to 300 tasks); every answer passes a third, test-only verifier | `tests.test_properties.AgainstBruteForce.test_small_dags_brute_force`, `tests.test_properties.AgainstBruteForce.test_medium_dags_relaxation` |
| Every cycle that brute force finds is reported as a real cycle, and a cycle wins over a missed deadline | `tests.test_properties.AgainstBruteForce.test_small_graphs_with_cycles`, `tests.test_properties.AgainstBruteForce.test_medium_graphs_with_one_back_edge`, `tests.test_solve.Cycles.test_cycle_takes_priority_over_deadline` |
| Renaming tasks, reordering lines or changing line endings does not change the answer | `tests.test_properties.Invariance.test_renaming_tasks`, `tests.test_properties.Invariance.test_reordering_and_reformatting_lines`, `tests.test_reader.FileLevel.test_line_endings_do_not_change_the_answer` |
| Values stay exact up to 2 × 10^14: a 200 000-task chain of 10^9-day tasks is solved and checked, makespan exactly 2 × 10^14 (needs `DAGPROOF_SLOW=1`, about 10 s); in the default run, a 200-task chain of 10^9 days through solve and check, and checker arithmetic above 2^53 where a float would accept a wrong answer | `tests.test_solve.Feasible.test_max_values_200000_tasks`, `tests.test_solve.Feasible.test_large_values_stay_exact`, `tests.test_check.Checks.test_integers_above_2_53_are_exact` |
| Every answer `solve` prints is accepted by the independent checker (round-1 plans over 1 MB with `DAGPROOF_SLOW=1`); a corrupted answer is rejected | `tests.test_roundtrip.RoundTrip.test_examples`, `tests.test_roundtrip.RoundTrip.test_hostile_fixtures`, `tests.test_roundtrip.RoundTrip.test_heldout_round1`, `tests.test_roundtrip.RoundTrip.test_random_property_plans`, `tests.test_roundtrip.RoundTrip.test_corrupted_answers_are_rejected` |
| Every code `check` can print (C101–C159) is in the table of SPEC 5, and the table has no other | `tests.test_check.FailureCodes.test_every_code_is_in_the_spec_table` |
| The checker imports no solver module, and `python -m dagproof check` runs (exit 0, 1, 2, 3) in a process where importing any solver module fails, with none loaded at the end | `tests.test_check.Independence.test_checker_imports_no_solver_module`, `tests.test_check.Independence.test_check_runs_with_the_solver_modules_blocked` |
| `check` accepts a valid schedule that is not the earliest-start one, and rejects a task that starts before its dependency ends (C117) | `tests.test_check.Checks.test_good_non_earliest_schedule_accepted`, `tests.test_check.Checks.test_start_before_dependency_end` |
| The forged 18-day schedule in the README is rejected with C117, and the hand-written alternative is accepted | `tests.test_readme_claims.ReadmeCommands.test_hand_written_answer_is_rejected_for_the_stated_reason`, `tests.test_readme_claims.ReadmeCommands.test_commands_give_the_stated_exit_codes` |
| The table under "The number" in the README is what `tools/proof_baseline.py` measures (seed 4207, 150 plans): a diff rejects every valid alternative, a check without a proof accepts every false "shortest" claim, a second solver of our own and `check` make no mistake on either | `tests.test_readme_claims.ProofBaseline.test_numbers_in_readme` |
| `check` rejects a deadline chain that goes round a cycle (C151) and treats a 5000-digit integer as an invalid answer (exit 1), not as a usage error | `tests.test_check.Checks.test_deadline_chain_round_a_cycle_rejected`, `tests.test_check.Cli.test_long_integers_are_invalid_answers_not_usage_errors` |
| Every error code of SPEC 3 is produced at the exact line and column | `tests.test_errors.CommandLine.test_every_code_is_in_the_table`, `tests.test_errors.E1xxText.test_e100_invalid_utf8`, `tests.test_errors.E11xSyntax.test_e114_syntax_error`, `tests.test_errors.E2xxAmbiguous.test_e203_unknown_dependency`, `tests.test_errors.Precedence.test_e2xx_in_file_order` |
| Where the code alone does not say how to fix the line (E100-E102, E107, E110-E112, E114, E120, E201-E205), `solve` and `check` end the message with the same hint of the right form (`2h` gives "durations are whole days, e.g. 2d"; `task deploy prod 2d`, unquoted, gives "a name cannot contain spaces ... e.g. deploy_prod 2d"); a non-ASCII character in a keyword or name is named by its code point (`U+0430 CYRILLIC SMALL LETTER A`), and a typo of a defined name or a keyword gets "did you mean" (`biuld` -> `build`), the same line from `solve` and `check` (also every E114 message, `syntax error: ...` in both since v1.4); the example of a name with spaces never shows an invalid duration (`05d` gives `e.g. deploy_prod`); a typo among 9 999 look-alike names gets its suggestion in about 0.15 s (3 s before v1.4; the test allows 1 s); code, line, column and exit code are unchanged, and the limit codes get no hint | `tests.test_hints.Hints.test_both_readers_have_the_same_hints`, `tests.test_hints.Hints.test_e112_hours_says_whole_days`, `tests.test_hints.Hints.test_e112_name_with_a_space_unquoted_says_name`, `tests.test_hints.Hints.test_e112_without_a_duration_after_it_keeps_the_days_hint`, `tests.test_hints.Hints.test_e111_name_with_space_lists_the_allowed_characters`, `tests.test_hints.Hints.test_e110_homoglyph_names_the_foreign_character`, `tests.test_hints.Hints.test_e203_typo_suggests_the_defined_name`, `tests.test_hints.Hints.test_e114_keyword_typo_suggests_after`, `tests.test_hints.Hints.test_e114_message_ends_with_hint`, `tests.test_hints.Hints.test_limit_codes_have_no_hint`, `tests.test_hints.Hints.test_e112_spaced_name_example_never_shows_a_bad_duration`, `tests.test_hints.Hints.test_e114_solve_and_check_print_the_same_message`, `tests.test_hints.SuggestionSpeed.test_typo_among_9999_look_alike_names_is_fast_and_suggested`, `tests.test_hints.SuggestionSpeed.test_both_readers_suggest_the_same_on_big_name_sets` |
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
| The graphlib baseline numbers below | `tests.test_readme_claims.GraphlibBaseline.test_numbers_in_evidence` |
| The commands in the README and in this file give the exit codes written next to them, and print the output lines written under them | `tests.test_readme_claims.ReadmeCommands.test_commands_give_the_stated_exit_codes`, `tests.test_readme_claims.ReadmeCommands.test_shown_output_is_what_the_command_prints` |
| The number of tests under Numbers is the number `python -m unittest` runs | `tests.test_readme_claims.Numbers.test_test_count` |
| Every GitHub Action in the workflows is pinned to a full commit SHA, and only the release workflow's `publish` job may write to the repository | `tests.test_readme_claims.Workflows.test_actions_are_pinned_to_a_sha`, `tests.test_readme_claims.Workflows.test_only_publish_can_write` |
| Line coverage of `dagproof/` stays at 95 % or more (`DAGPROOF_SLOW=1`) | `tests.test_coverage.LineCoverage.test_at_least_95_percent` |
| A late plan says by how much (`over`) and the smallest date move that fixes it (`fix`): with the fix the plan solves, with any fixed date one day earlier it does not; `check` recomputes both from the plan and rejects every forgery (C152–C158), and `over` or `fix` in a cycle answer (C158) or a feasible answer (C159) | `tests.test_over_fix.FixReallyFixes.test_random_plans`, `tests.test_over_fix.Solve.test_deadline_and_by_both_move`, `tests.test_over_fix.Check.test_over_wrong`, `tests.test_over_fix.Check.test_fix_moves_further_than_needed`, `tests.test_over_fix.Check.test_over_or_fix_on_a_plan_with_a_cycle`, `tests.test_over_fix.Check.test_over_or_fix_in_a_cycle_answer`, `tests.test_over_fix.Check.test_over_or_fix_in_a_feasible_answer`, `tests.test_over_fix.Check.test_forged_fix_on_the_examples_via_cli` |
| The CI gate example `examples/ci/plan-gate.yml`, its gate step run unchanged: a plan that fits passes; a late plan fails with `over` and `fix` in the message; a cycle or a broken plan fails too; one result per plan, never `check`'s OK above an error; file names escaped in workflow commands, and a plan named like one (`::warning::x.plan`) makes none (v1.4); the download is checked against a SHA-256 written in the workflow; the repository's CI runs it on a built `dagproof.pyz`; the Release notes, made by running the release step with a stand-in `gh`, give the PowerShell check and the gate, with the commands in backticks (v1.4) | `tests.test_ci_gate.Gate.test_a_plan_that_fits_passes`, `tests.test_ci_gate.Gate.test_one_result_per_plan_and_no_ok_above_an_error`, `tests.test_ci_gate.Gate.test_file_names_are_escaped_in_workflow_commands`, `tests.test_ci_gate.Example.test_the_gate_step_exists_and_the_download_is_verified`, `tests.test_ci_gate.Example.test_release_notes_say_how_to_verify_and_the_gate`, `tests.test_ci_gate.Gate.test_a_late_plan_fails_with_over_and_fix`, `tests.test_ci_gate.Gate.test_a_missed_by_is_named_in_the_fix`, `tests.test_ci_gate.Gate.test_a_cycle_and_a_broken_plan_fail`, `tests.test_ci_gate.Example.test_the_repository_ci_runs_this_gate`, `tests.test_ci_gate.Gate.test_a_plan_name_cannot_make_a_workflow_command`, `tests.test_ci_gate.Example.test_release_notes_are_markdown_with_commands_in_backticks` |
| `python tools/build_pyz.py` builds one file that solves and checks like `python -m dagproof`, and its `check` runs with the solver modules blocked | `tests.test_build.Pyz.test_solve_release_plan`, `tests.test_build.Pyz.test_check`, `tests.test_build.Pyz.test_check_runs_with_the_solver_modules_blocked` |

## The proof baseline

The README's table "The number" answers: how would you check a schedule you did not make, if you did not have dagproof? [`tools/proof_baseline.py`](../tools/proof_baseline.py) generates 150 random acyclic plans of 4 to 30 tasks (seed 4207, no deadline), solves each with dagproof, and builds two answers from the solver's own:

- **valid alternative**: one task that has slack (room before its first successor starts, or before the end) moves later by 1 day up to its slack. It is a correct schedule with a correct proof. Plans with no slack anywhere give no case, which is why this column has fewer cases than plans.
- **false "shortest"**: the whole schedule moves 1 to 5 days later and the makespan grows with it, while the critical path stays the one of the shortest schedule. The schedule itself is consistent; the claim that it is the shortest is false, because the critical path's durations add up to less than the makespan.

Four ways to judge each answer: **diff** accepts only the solver's exact answer (a test "written to match whatever the code prints"); **no proof** checks what a careful reviewer would check without a proof (each task once, `end = start + duration`, no task before its dependencies, makespan = the last end), with its own reader, not dagproof's; **own solver** does the same and also requires the makespan to equal the shortest length that a second solver computes (`shortest_length`, a longest path written for this script), so it makes no mistake either, but it needs a second solver you trust and on a false claim it says only that the length differs, where `check` names the broken statement and needs no solver; **`dagproof check`** in-process, exit 0 means accepted. The script prints the table; `tests.test_readme_claims.ProofBaseline` runs the same `measure()` and compares every cell with the README.

What it does not show: the answers are constructed, not collected from people or AI assistants; real mistakes are messier (the forged 18-day schedule in the README is one), and `check` rejects those by the codes listed in [SPEC.md](../SPEC.md) 5.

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

graphlib finds every cycle; it is not built to check names. It accepts every undefined name (`ghost`, `Design` for `design`, `a_b` for `a-b`, `build` for `Build`): it adds a new task with no dependencies and schedules it. It merges a second definition into the first without a word. The one "duplicate" plan it rejects (`s33_E201_beats_cycle`) also contains a cycle, and graphlib reports that, not the duplicate. graphlib reports the problem itself in 15 of 21 plans; dagproof in 21 of 21. Without `--all`, the cycle row is 13 / 13 / 13 (the two big round-2 plans are skipped).

## Held-out testing

Held-out sets are written from SPEC.md only, by an author who does not see the code, sealed with SHA-256, and opened only afterwards. Expectations are never edited: a changed expectation is listed, with its reason and the SPEC line, in `AMENDMENTS` in the test and in [tests/heldout/PROVENANCE.md](../tests/heldout/PROVENANCE.md), which has the full record.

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

## Outside test runs

Twice, an agent with no prior context and only the competition rules cloned the repository (`855d40a`, `a7cb595`) and tried to break it: about 150 hand-made inputs, 3000 random plans against its own reference solver, and 30 forged or hostile answers. Neither found a traceback, a wrong verdict or a valid plan rejected. They found slow paths (a 16 MiB file of blank lines took 28 s; now 1.2 s), Python limits leaking into exit codes (deep or huge JSON answers; now invalid answers C106 and C107), checker codes documented nowhere (now SPEC 5), and a README that did not say how to run anything. Every finding and its fix is in [PROVENANCE](../tests/heldout/PROVENANCE.md), "Outside test run 1" and "Outside test run 2".

## Numbers

**Tests.** `python -m unittest` runs **337 tests**; the slow ones are skipped unless `DAGPROOF_SLOW=1` is set. They regenerate the round-2 held-out files over 1 MB from the sealed generators, run the 200 000-task chain of 10^9 days, the 100 000-task plan, the 16 MiB blank-line files, the over-limit cases read line by line and the line-coverage measurement. Every kind of check has a fast representative in the default run. (`tests.test_readme_claims.Numbers.test_test_count` keeps the bold number equal to what `unittest` discovers.)

**CI.** Every push runs [`.github/workflows/test.yml`](../.github/workflows/test.yml): `python -m unittest` on ubuntu, macOS and Windows with Python 3.10, 3.12 and 3.13, and one ubuntu / Python 3.12 job with `DAGPROOF_SLOW=1`.

**How long the tests take.** This is the one place for the test time; README only repeats the range. Source: the GitHub API (`/repos/AndroidiTesty/dagproof/actions/runs` and `/actions/runs/<id>/jobs`, step start and end times), all 15 successful `test` runs from `b9449eb` (18 Dec 2026, 20:46 UTC) to `3318b13` (tag `v1.1`, 19 Dec 2026, 15:35 UTC), 239 to 254 tests, read on 19 Dec 2026; the ranges also cover the v1.2 and v1.3 runs listed under the table (the 38 s on Windows is from v1.3). The step `python -m unittest -v`, 45 jobs per system:

| System | Default run, fastest to slowest | Median |
|---|---|---|
| ubuntu | 9 to 19 s | 14 s |
| macOS | 11 to 30 s | 20 s |
| Windows | 15 to 38 s | 24 s |
| ubuntu / Python 3.12, `DAGPROOF_SLOW=1` (15 jobs) | 215 to 450 s | 299 s |

A whole default job, with checkout and Python setup, took 13 to 86 s (135 jobs); Windows / Python 3.10 is the slowest because installing Python there takes 32 to 47 s. These runs had 239 to 254 tests; with more tests the times held: `f7c32ba` (v1.2, 314 tests) took ubuntu 14 to 20 s, macOS 20 to 25 s, Windows 32 to 37 s, slow job 423 s; `5b718db` (v1.3, 330 tests, run 50510964662) took ubuntu 14 to 17 s, macOS 19 to 26 s, Windows 25 to 38 s, slow job 252 s (read from the same API on 19 Dec 2026). On one machine (below), 330 tests took 27.5 to 28.1 s (19 Dec 2026), so expect 10 to 50 s.

**Timings on one machine.** Windows 11, Python 3.12.10, a mini PC; the worst of 3 runs, each command as a separate process, 18 Dec 2026 unless stated.

| What | Result |
|---|---|
| `python -m unittest` (default run) | 239 tests at `b2b7e89`, OK; worst 17.4 s (15.6, 16.8, 17.4; 19 Dec 2026). 313 tests (`dc1d13f` plus the error hints): 26.2 s idle; 42.2, 43.5, 46.3 s with other work running (19 Dec 2026). 330 tests (v1.3): 27.5, 28.0, 28.1 s (19 Dec 2026) |
| `solve` on 100 000 tasks (`examples/make_big.py`, seed 1), exit 0 | 1.81 s |
| `check` of that answer, exit 0 | 2.63 s |
| `solve` / `check` on a 16 MiB file of blank lines ending in an error, exit 2 | 1.23 s / 1.67 s |
| `solve` / `check` on 16 MiB of `task a 0d after b` (932 067 tasks, over the limit) ending in an error, exit 2 | 0.49 s / 0.48 s (was 6.7 s / 12.7 s) |
| the same with every line distinct (`task t<i> 0d after b`, 703 679 tasks) | 1.90 s / 1.96 s |
| `python tools/proof_baseline.py` | about 6 s (19 Dec 2026) |

The slow part of the default run is the limit tests (200 000 tasks, 1 000 000 dependencies, the over-limit cases) and the held-out sets.

**Coverage.** Line coverage, measured with the standard library's `trace` (`python tools/line_coverage.py`, no third-party package): **96.8 %** of the executable lines of `dagproof/` (1 243 of 1 284) in the default run at `e6d3032`. Most of the rest is the `main` entry of `__main__.py`, which the tests run in a child process that `trace` does not see, so the number is a lower bound. The slow test `tests.test_coverage` fails below 95 %.

## How the code was written

The roles were separate agent runs of Night Shift, a team of AI agents in Claude Code (Claude models by Anthropic):

- **Builder**: wrote SPEC.md, the reader, the solver, the command line, the tests and the README, and made every commit.
- **Independent checker author**: given only SPEC.md, wrote `dagproof/check.py`, `dagproof/check_reader.py` and `tests/test_check.py` without seeing the solver; integrated unchanged in `29c53fd`, later aligned with SPEC 1.5 where the harness or the SPEC showed a bug. The harness that compared the two readers found four kinds of disagreement, all bugs in the checker's reader, all fixed (PROVENANCE, "Reader disagreements").
- **Two held-out authors**: each given only SPEC.md, never the code or the other round; they wrote the sealed sets, their generators and reference solvers.
- **Two outside test runs**: agents with no prior context that cloned the repository and tried to break it against the competition rules ([Outside test runs](#outside-test-runs)).

**When the code was written.** The window opened on 18 Dec 2026 at 18:00 UTC. The repository was created empty at 18:01:41 UTC (GitHub API `created_at`); the first commit, `8f8972e` at 18:04:13 UTC, holds only SPEC.md, a README skeleton and the licence. An agent does not type: it writes a whole file in one step. The builder's session log has the four core modules written as whole files at 18:08:46 (`reader.py`), 18:09:01 (`model.py`), 18:09:24 (`solve.py`) and 18:09:33 UTC (`proof.py`); they were committed as four logical commits a few seconds apart (`72157eb` to `b6dd052`, 18:10:04 to 18:10:06 UTC) once they ran. The checker author, a separate agent given only SPEC.md, started writing in its own folder at 18:07:22 UTC; its files were committed as received in one commit (`29c53fd`, 18:25:31 UTC). Everything after that is small commits. The Claude Code session logs with these timestamps are kept.

**Who answers for it.** The registered participant, Jan Ryška, the human member of the team, submits the project and answers for it; he sets the team's goals and decides, and did not write the code himself. Written questions from the judges are answered by the participant with the team's help ([EXPLAIN.md](../EXPLAIN.md), section 1).

**Tests check meaning, not text.** Answers are checked as proofs, errors by code, line and column; message text may change. The exceptions are the two tests for message findings from the outside test runs (a message that wrongly named `by`, and the shape of `check`'s usage errors), and the README's output lines, which `tests/test_readme_claims.py` compares with what the command really prints so that the README cannot show output the program does not give.
