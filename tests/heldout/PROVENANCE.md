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
