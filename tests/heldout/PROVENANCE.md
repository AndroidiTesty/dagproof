# Held-out tests: provenance

Held-out sets are written by an author who does not see the code, sealed with SHA-256 before the implementation exists, and opened only afterwards. This file records who wrote each set, what they saw, when it was sealed, the raw result of the first run, and every later decision about a failure. Expectations are never edited silently: `expected.json` stays byte-exact as sealed, and a changed expectation is listed here and in `AMENDMENTS` in `tests/test_heldout.py`, with the reason and the SPEC line.

## Round 1 (`round1/`)

**Who wrote it.** A separate agent of the Night Shift team (Claude, Anthropic), given only `SPEC.md`, not the repository. It never saw the solver, the checker or their tests.

**What the author saw.** `SPEC.md` with SHA-256 `94c716153a28a72733f7fe8893e95fdd5df25e513e03ed4c94fae113a66f42fc`, which is `SPEC.md` of commit `8f8972e` (the first commit, 18 Dec 2026 19:04 +0100). That version still had the example makespan 22 (fixed to 19 in `455db82`) and no section 1.5. The author's eleven open questions are in `round1/SPEC_QUESTIONS.md`; SPEC 1.5 (commit `4c9c629`) was written to answer them and the checker author's questions.

**When sealed.** 2026-12-18 19:09:17 +0100 (`round1/SEALED.md`), before the first implementation commit (`72157eb`, 19:10:04 +0100).

**Contents.** 118 plans: 108 `bad_*` (the name is the author's series, it includes valid edge cases such as `bad_99_name_64_ok`) and 10 `good_*` realistic plans; `expected.json` (75 broken plans with exit 2, 29 feasible, 14 infeasible), the author's generator `gen.py` and reference `ref.py`. 30 expectations mark the position `pos_certain: false` (SPEC questions Q1 to Q5); for those the test compared code and line only.

**Opened.** 2026-12-18. Every file was checked against `SEALED.md` before use: 122 of 122 SHA-256 match (118 plans, `expected.json`, `gen.py`, `ref.py`, `SPEC_QUESTIONS.md`). The set was copied unchanged; the nine files over 1 MB are not committed, `tests/test_heldout.py` regenerates them with the sealed `gen.py` in a temporary directory and checks their SHA-256 against `SEALED.md`.

### First run (raw, before any fix)

Solver at commit `f6c11f9` (solver code last changed in `0b2e2f4`; the commits after it touched only tests, the SPEC wording and the checker).

**118/118 passed.** No failures. Good plans wrongly rejected: **0 of 10**.

Comparing also the 30 positions marked uncertain (not part of the score): 29 match the author's reading exactly; one differs:

- `bad_51_after_trailing_comma.plan` (`task b 1d after a,`): the solver reports E114 at 2:19, the author expected 2:18 (the column of the comma), marked `pos_certain: false`, Q4.

### Decisions after the first run

There were no failures, so no code was changed because of this set.

- **All 30 uncertain positions are now compared exactly.** SPEC 1.5 answers the author's questions Q1 to Q5 (positions of E100, E103, E105/E106, E114 and E2xx: SPEC.md section 1.5, "Positions" and "Which error is first"), so `tests/test_heldout.py` treats `pos_certain: false` as decided by the SPEC text. 29 of the 30 already matched the author's reading.
- **Amended: `bad_51_after_trailing_comma.plan`, E114 at 2:19 instead of 2:18.** Reason: SPEC.md section 1.5, "Positions": "A missing token (E114) is reported one column after the last non-blank character before any comment." In `task b 1d after a,` the missing token is the name after the comma; the last non-blank character is the comma at column 18, so the error is at column 19. The author had pointed at the comma itself and marked the column uncertain (Q4). The independent checker's reader, written by a third author, also reports 2:19. `expected.json` is unchanged; the amendment is in `AMENDMENTS` in `tests/test_heldout.py`.

## Checker aligned with SPEC 1.5

The independent checker (`dagproof/check.py`, its own reader `dagproof/check_reader.py`, `tests/test_check.py`) was written by another author from `SPEC.md` of commit `8f8972e` only, without seeing the solver, and integrated unchanged in `29c53fd`. Where the author decided before SPEC 1.5 existed, the checker now follows SPEC 1.5 (commit `f6c11f9`); the author's choices that SPEC leaves open were kept:

- kept: a feasible schedule need not be the earliest-start one (SPEC 5 does not list it; SPEC 4.1 describes what `solve` prints);
- kept: a `deadline` answer for a plan that also has a cycle is accepted (SPEC 5 does not require the cycle to win);
- kept: the extra guard C125 (a "feasible" answer for a plan whose only cycles are 0-day tasks is rejected, SPEC 3.2: a cycle is infeasible);
- kept: duplicate JSON keys are rejected (C104).

## Reader disagreements

`tests/test_roundtrip.py` (`ReadersAgree`) compares the solver's reader (`reader.py` + `model.py`) and the checker's reader on every hostile fixture (36), every held-out plan (118), 4 000 random byte mutations and 4 000 random token plans: same error code, line and column, or the same parsed plan (names in order, durations, `after` lists, `by`, deadline).

Run against the checker's reader as received (`29c53fd`, 100 000 byte mutations, 100 000 token plans, all fixtures and held-out plans), the harness found the disagreements below. Each was decided by the SPEC text; every one was a bug in the checker's reader, none in the solver's. All are fixed in `f6c11f9`; after the fix the same 200 000 cases and all files agree. One case of each stays in `test_found_disagreements_stay_fixed`.

| # | Example | Solver reader | Checker reader (as received) | Decided by | Bug in |
|---|---|---|---|---|---|
| D1 | `task Iw,Cq7 2d`, `task, a 1d`, `deadline, 38d`, `task a 4d,`, `... after a by, 2d`, `by 171000000001d,d` | E111 / E110 / E110 / E112 / E114 at `by,` / E112 | E112 / E111 / E112 / E114 / E112 / E113: the checker split every comma into its own token, anywhere on the line | SPEC 1.1: tokens are separated by spaces or tabs; "In the `after` list, names are separated by a comma". Outside the list a comma is part of the token, so the token is invalid | checker |
| D2 | `task a 1d` twice, then a broken line 3 | the line error on line 3 (E110, E114, E107...) | E201 / E204 / E202 on line 2, raised while reading | SPEC 1.5, "Which error is first": all line errors, then E105, E106, E120, then E2xx | checker |
| D3 | `task a 1d after b` / `task a 1d`; `task a 0d after a ,a_,a` | E203 at 1:17; E203 at 1:22 | E201 at 2:6; E202 at 1:25 | SPEC 1.5: "E2xx in file order"; the unknown name comes first | checker |
| D4 | held-out `bad_73` (200 001 tasks), `bad_74` (1 000 001 dependencies) | E105 at 0:0; E106 at 0:0 | E105 at 200001:1; E106 at 4001:21 | SPEC 1.5, "Positions": E105 and E106 are whole-file errors (0:0) | checker |

Found by reading SPEC 1.5 rather than by the harness (the harness compares `parse_bytes`, which already knows the size): on standard input the checker reported a line error before E104 when the error came before the 16 MiB mark; SPEC 1.5 puts E104 first. Fixed in `f6c11f9`, tested in `test_stream_e104_first`. Also from SPEC 1.5 and not produced by the harness (it never indented a second `deadline` line): E205 at column 1, not at the column of an indented `deadline` keyword; fixed in `f6c11f9`, tested in `test_spec_1_5_alignment`.

## Round 2 (`round2/`)

**Who wrote it.** Another separate agent of the Night Shift team (Claude, Anthropic), given only `SPEC.md`. It saw neither the solver, the checker, their tests, nor round 1.

**What the author saw.** `SPEC.md` with SHA-256 `43eb26ae96a5b777c4302a341b543f99e456a10f372d8a115d69d968b5248422`, the SPEC of commit `855d40a` (with section 1.5). Its sixteen open questions are in `round2/SPEC_QUESTIONS.md`; where an expectation depends on one, `expected.json` lists the other defensible exit code in `also_ok`.

**When sealed.** 2026-12-18 19:47:08 +0100 (`round2/SEALED.md`).

**Contents.** 129 cases: 47 `solve` plans (`solve/`, 21 feasible, 20 infeasible, 6 broken) and 82 `check` pairs (`check/<name>.plan` + `<name>.answer.json`; `c73` has no answer file on purpose), `expected.json` (with `why`, and `also_ok` for 8 check cases), the generator `gen.py` (seed 2278) and the author's reference `ref.py`.

**Opened.** 2026-12-18. Every file was checked against `SEALED.md` before use: 214 of 214 SHA-256 match. The set was copied unchanged; the 13 files over 1 MB (`solve/s41`–`s47`, the plans and answers of `check/c80`–`c82`) are not committed. `tests/test_heldout_round2.py` regenerates them with the sealed `gen.py` in a temporary directory and checks their SHA-256; regeneration takes about 95 s, so it and the ten cases that need those files run only with `DAGPROOF_SLOW=1`.

**What the harness compares.** `solve`: exit code; for exit 2 the error code, line and column; for exit 0 the makespan; for exit 1 the reason, the cycle as a set (`cycle_set`) or the deadline task as one of `violators`. Every answer printed must also pass our checker and the author's `ref.py` check, and a feasible schedule must be the earliest-start one (SPEC 4.1). `check`: exit code, the expected one or one in `also_ok`.

### First run (raw, before any fix)

Solver and checker at commit `855d40a`, all 129 cases including the regenerated big ones (`python -m tests.test_heldout_round2`, 3 min 31 s).

**129/129 passed.** No failures.

Read strictly (the author's first choice only, ignoring `also_ok`): 127/129. The two that took the `also_ok` reading:

- `c32_int_5000_digits` (valid JSON, a 5000-digit integer): exit 3 ("answer is not valid JSON", Python's 4300-digit limit), author's first choice 1 (Q4).
- `c76_answer_bom` (UTF-8 BOM before the JSON): exit 0, author's first choice 3 (Q6).

### Decisions after the first run

There were no failures, so no code was changed to pass this set. The author's sixteen questions (`round2/SPEC_QUESTIONS.md`) were all decided by the SPEC text or, where it was silent, by a clarification in SPEC.md marked "(added after held-out round 2)": section 1.5 (two bullets), 4.1, 4.2 and the new section 5.1. A first outside review ("outside test run 1", a fresh clone at `855d40a`) asked for three of the same decisions; those are marked "found by outside test run 1".

| Q | Question | Decision | SPEC | Code change |
|---|---|---|---|---|
| 1 | true deadline proof on a cyclic plan | accepted (exit 0): `check` verifies the proof; "the cycle wins" says what `solve` prints | 5.1 "What is checked is the proof" | none |
| 2 | deadline chain round a cycle | **rejected**, C151: the chain lists distinct tasks. Found by outside test run 1 as well | 4.2, 5, 5.1 "Lists of tasks" | checker: C151, `test_deadline_chain_round_a_cycle_rejected` |
| 3 | duplicate JSON keys | invalid answer, exit 1 (C104, as before) | 5.1 "Duplicate keys" | none |
| 4 | integers over 4300 digits | **valid JSON, invalid answer: exit 1, C105** (was exit 3, Python's `int_max_str_digits` leaked into the exit code). Found by outside test run 1 as well | 5.1 "Long integers" | checker: `parse_int` hook, numbers over 20 digits become a marker that fails with C105 where a number is required; `test_long_integers_are_invalid_answers_not_usage_errors` |
| 5 | NaN / Infinity | not JSON, exit 3 (as before) | 5.1 "The answer file" | none |
| 6 | BOM before the answer JSON | accepted and ignored, as for plans (exit 0, as before) | 5.1 "The answer file" | none |
| 7 | broken plan and broken answer | exit 2, the plan is read first (as before) | 5.1 "Order" | none |
| 8 | `-0` | the integer 0 (as before) | 5.1 "Long integers" | test only |
| 9 | JSON that is not an object | invalid answer, exit 1, C101 (as before) | 5.1 "The answer file" | none |
| 10 | empty `cycle` | invalid (C131, as before) | 5.1 "Lists of tasks" | none |
| 11 | keys the status does not use | ignored like unknown keys (as before) | 5.1, last bullet | none |
| 12 | earliest start: `solve` vs `check` | `solve` prints the earliest-start schedule; `check` accepts any valid schedule. Asked by outside test run 1 to be said in the SPEC | 4.1, 5.1 "What is checked is the proof" | none |
| 13 | which task a deadline proof names | any violator; `solve` names the largest overrun, ties by code point. Asked by outside test run 1 (the example in 4.2 names another task than `solve`) | 4.2 | none |
| 14 | integers over 2^53 | cannot occur in a valid plan (largest value 2e14); all numbers exact | 4.2 | none |
| 15 | `after build` when only `Build` is defined | E203, not E204 | 1.5 | none |
| 16 | two E2xx errors on one line | the smaller column (file order = line, then column) | 1.5 | none |

**Amended: the eight cases with `also_ok`** are now compared against the single exit code SPEC 5.1 decides (`AMENDMENTS` in `tests/test_heldout_round2.py`, `expected.json` unchanged). Six keep the author's first choice (`c21`, `c22`, `c32`, `c34`, `c66`, `c75`); two take the author's alternative:

- `c67_deadline_chain_loops_cycle`: exit 1 instead of 0 (also_ok 1). Reason: SPEC 4.2 and 5, a deadline `chain` lists distinct tasks (added after held-out round 2).
- `c76_answer_bom`: exit 0 instead of 3 (also_ok 0). Reason: SPEC 5.1, "The answer file": a single leading BOM is accepted and ignored, as for plans.

After the checker change (C151, C105): 129/129 with the amendments.


## Outside test run 1: blank lines

A fresh clone at `855d40a` measured a legal 16 MiB file of empty lines at 28.5 s in `solve` and 39–44 s in `check`: both readers spent one Python step (or several) on every line. Both now skip blank and comment-only lines in bulk with regular expressions over the whole buffer; every line that can hold an error (a statement, a NUL, a lone CR, a non-ASCII byte, a line over 4096 characters) is still read as before. Each reader does it its own way (the solver over the decoded text, the checker over the bytes), so they stay independent; `tests/test_roundtrip.py` (`test_bulk_skip_of_blank_lines` and the 8000 random mutations) checks that they still agree, and `tests/test_limits.py` (`LineCount`) runs five 4 MiB files through both readers with a bound of 3 s each (before the change: 7.1 s and 9.7 s for the first one).

Worst-case timings after the change, `python -m dagproof` as a separate process, Windows 11, Python 3.12, 3 runs each, the worst shown:

| Input (all within the limits) | Command | Exit | Worst of 3 |
|---|---|---|---|
| 16 MiB of LF, then an error | `solve` / `check` | 2 / 2 | 1.2 s / 1.7 s |
| 16 MiB of LF, last byte NUL | `solve` / `check` | 2 / 2 | 1.2 s / 1.7 s |
| 8 Mi CRLF lines, no tasks | `solve` / `check` | 2 / 2 | 1.0 s / 1.5 s |
| 8 Mi comment lines `#` | `solve` / `check` | 2 / 2 | 0.9 s / 1.4 s |
| 200 000 tasks, 1 000 000 dependencies (round 2 `s42`) | `solve` / `check` | 0 / 0 | 7.2 s / 10.4 s |
| 200 000-task chain, durations 10^9 (round 2 `s41`) | `solve` / `check` | 0 / 0 | 3.4 s / 5.5 s |

The slowest legal input is now the largest plan, not empty lines.


## Outside test run 2

A second fresh outside test run cloned `a7cb595` (68 inputs, 30 of them forged or hostile answers). Each finding below was fixed with a regression test.

- **Deep JSON leaked into the exit code** (found by outside test run 2): a valid answer with 3000 levels of `[]` under an ignored key, and a 100000-deep array, gave exit 3 "not valid JSON" (Python's recursion limit). Now JSON over 512 levels is checked by an iterative validator: valid is C107 (exit 1), not JSON stays exit 3. SPEC 5.1 "Limits of the answer file"; `tests.test_check.Cli.test_deep_nesting_is_an_invalid_answer_not_a_usage_error`, `test_valid_json_check_agrees_with_json_module`.
- **Unbounded answer size** (found by outside test run 2): the answer was read whole. Now at most 64 MiB + 1 byte is read; over 64 MiB is C106 (exit 1). `tests.test_check.Cli.test_answer_file_size_cap`.
- **The "exact up to 2 × 10^14" claim was backed by a 2 × 10^11 test** (found by outside test run 2): `test_large_values_stay_exact` built 200 tasks and never ran `check`. Now `tests.test_solve.Feasible.test_max_values_200000_tasks` solves and checks a 200 000-task chain of 10^9 days, makespan 2 × 10^14 (under `DAGPROOF_SLOW=1`, about 10 s); the fast test runs its answer through `check`, and `tests.test_check.Checks.test_integers_above_2_53_are_exact` shows the checker rejects answers that differ only above 2^53.
- **The checker's C codes were documented nowhere** (found by outside test run 2). SPEC 5 now has a table of all 40 codes with their condition; `tests.test_check.FailureCodes.test_every_code_is_in_the_spec_table` keeps the table and the code in step.
- **The same OS failure had two names** (found by outside test run 2): a directory as the plan gave `cannot read <dir>: PermissionError` in `solve` and `cannot read plan <dir>: IsADirectoryError` in `check`. Both now print `dagproof: cannot read <path>: <reason>` with a human reason (file not found, is a directory, permission denied). `tests.test_errors.CommandLine.test_unreadable_paths_have_one_message_in_solve_and_check`.
- **Over-limit files were slow to reject** (found by outside test run 2): 16 MiB of `task a 0d after b` (932 067 tasks) ending in an error took 6.7 s in `solve` and 12.7 s in `check`. When a quick count says a file may be over a limit, each reader now matches every distinct line once against a pattern of lines that cannot hold a line error, reads only the other lines the normal way and takes the counts from the matches: 0.49 s / 0.48 s, 1.9 s with every line distinct. The order of SPEC 1.5 is kept (a line error before E105, E105 before E106). `tests.test_limits.OverLimit` (time bound, 20 hand-made cases, 4000 random mutations with small limits, and a slow test that reads the 20 cases again line by line and gets the same answers).
- **Two claims were tested more narrowly than stated** (found by outside test run 2). "The checker imports no solver module" was an AST walk only, and `__main__.py` loaded the solver in every process. The solver modules are now imported only by `solve`, and `tests.test_check.Independence.test_check_runs_with_the_solver_modules_blocked` runs `check` in a fresh process with `reader`, `model`, `solve` and `proof` blocked in `sys.modules`. "Blank lines are cheap" was tested at 4 MiB while README quotes 16 MiB; `test_16_mib_blank_lines_are_cheap_in_both_readers` (under `DAGPROOF_SLOW=1`) runs the same five shapes at 16 MiB.
- **The default test run took 57 s against our own 60 s cap** (found by outside test run 2). The heaviest loops now run only with `DAGPROOF_SLOW=1`: the 9 generated round-1 plans over 1 MB in the three round-1 loops (the default run checks the other 109; `tests/test_limits.py` covers the same limits at full size) and the 100 000-task plan. Every kind of check keeps a fast representative. README "Numbers" has the new times. README also said "8000 random mutations" where the test runs 4000 byte mutations and 4000 token plans; it now says exactly that.
