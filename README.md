# dagproof

[![test](https://github.com/AndroidiTesty/dagproof/actions/workflows/test.yml/badge.svg)](https://github.com/AndroidiTesty/dagproof/actions/workflows/test.yml)

dagproof schedules a plan of tasks with dependencies and deadlines, and checks any schedule against the plan, for anyone who has to trust a schedule they did not compute themselves: one from a colleague, a script or an AI assistant.

**Discipline: Precision** (Code Olympics, Winter 2026). Python 3.10+, standard library only, nothing to install.

**In CI it is a gate:** [`examples/ci/plan-gate.yml`](examples/ci/plan-gate.yml) turns a pull request red when a plan stops working, and says how many days late it is and the smallest date move that fixes it (`over` and `fix`). dagproof's own CI runs it unchanged.

## A forged schedule, caught

Someone (say, an AI assistant asked to plan the release) claims that the release in [`examples/release.plan`](examples/release.plan) fits into 18 days. Their answer is [`examples/release.18days.json`](examples/release.18days.json). The shortest possible schedule takes 19 days, so the claim is false, and `check` says exactly where:

```
python -m dagproof check examples/release.plan examples/release.18days.json     # exit 1
C117 'test' starts on day 14 before 'build' ends on day 15
```

A schedule that differs from dagproof's own but is correct ([`examples/release.ok.json`](examples/release.ok.json) starts `docs` later) is accepted:

```
python -m dagproof check examples/release.plan examples/release.ok.json         # exit 0
OK: the answer is valid for this plan (feasible, makespan 19)
```

Every answer dagproof gives carries a proof: a schedule comes with a critical path, a chain of tasks whose durations add up to the length, which shows that no schedule can be shorter; "impossible" comes with a cycle or with a chain longer than the deadline. `check`, written separately from the solver and run without it, verifies such a proof whoever wrote it. This is what the literature calls a *certifying algorithm* (McConnell, Mehlhorn, Näher, Schweitzer, "Certifying algorithms", Computer Science Review 5(2), 2011, [doi:10.1016/j.cosrev.2010.09.009](https://doi.org/10.1016/j.cosrev.2010.09.009)).

## The number

How would you check a schedule without dagproof? Three usual ways, on 150 random plans, against `check`:

| How the schedule is checked | Valid alternative schedules rejected | False "this is the shortest" claims accepted |
|---|---|---|
| compare with the solver's own output (diff) | 147 of 147 | 0 of 150 |
| check the schedule itself, without a proof | 0 of 147 | 150 of 150 |
| recompute the length with your own second solver | 0 of 147 | 0 of 150 |
| `dagproof check` | **0 of 147** | **0 of 150** |

A diff rejects every correct schedule that is not the solver's; checking dependencies, durations and the end date accepts every schedule that is longer than it needs to be but claims to be the shortest. A second solver catches both too, but you need one you trust, and it says only that the length differs. `check` needs no solver: it verifies the proof in one pass and says where and why (C117 above). The alternatives and the false claims are constructed from the solver's answers (one task moved within its slack; the whole schedule moved 1 to 5 days later with the old critical path), not collected from real use. Reproduce it in a few seconds, fixed seed:

```
python tools/proof_baseline.py
```

## Run it

```
git clone https://github.com/AndroidiTesty/dagproof
cd dagproof
python -m dagproof examples/release.plan     # exit 0
python -m unittest                           # 9 to 38 s in CI
```

`python -m dagproof examples/release.plan` prints the schedule as JSON: `[start, end]` per task, the makespan (19 days) and the critical path. Slow tests (huge plans, regenerated held-out files) run only with `DAGPROOF_SLOW=1`. Test counts and times, with sources: [docs/EVIDENCE.md, Numbers](docs/EVIDENCE.md#numbers).

## Try to break it

| Exit | `solve` (`python -m dagproof <plan>`) | `check <plan> <answer>` |
|---|---|---|
| 0 | feasible: schedule and critical path | the answer is valid for this plan |
| 1 | infeasible: cycle or deadline proof | the answer is invalid: `Cnnn reason` |
| 2 | the plan is broken or ambiguous: `path:line:column: Ennn message` | same, for the plan |
| 3 | usage error: arguments, missing file, answer that is not JSON | same |

```
python -m dagproof examples/late.plan                        # exit 1
"over": 1,
"fix": {"deadline": 19}
python -m dagproof examples/loop.plan                        # exit 1
python -m dagproof examples/typo.plan                        # exit 2
examples/typo.plan:5:20: E203
'biuld' (did you mean 'build'?)
python -m dagproof tests/hostile/homoglyph_keyword.plan      # exit 2
'tаsk' (U+0430 CYRILLIC SMALL LETTER A at column 2)
python -m dagproof tests/hostile/nul_byte.plan               # exit 2
python -m dagproof check examples/release.plan examples/loop.plan    # exit 3
python -m dagproof no_such.plan                              # exit 3
```

`late.plan` misses its 18-day deadline by a day (`over`), and moving it to day 19 fixes that (`fix`); `loop.plan` has a cycle; `nul_byte.plan` has a NUL byte. The program never prints a Python traceback; an unexpected internal failure is `E900`, exit 2.

Bad input the brief names, and what happens (all exit 2, codes in [SPEC.md](SPEC.md) 3):

- **empty**: empty file, only comments, only a BOM: E120.
- **broken**: invalid UTF-8, NUL, lone CR, BOM in the middle, unknown statement (also `TASK`, Cyrillic `tаsk`), invalid name or duration (`05d`, `1.5d`, `-1d`, Arabic or fullwidth digits).
- **huge**: over 16 MiB (refused before reading), a line over 4096 characters, over 200 000 tasks or 1 000 000 dependencies, a duration over 10^9 days.
- **ambiguous**: a task defined twice, a dependency listed twice, a name never defined (also when it differs only in case or `-`/`_`), two names that differ only in case, two `deadline` lines.

Where the code alone does not say how to fix the line, the message ends with the right form: `2h` gives `E112 invalid duration: '2h'; durations are whole days, e.g. 2d (...)`; `task deploy prod 2d` gives `... 'prod'; a name cannot contain spaces: names use only A-Z a-z 0-9 _ -, e.g. deploy_prod 2d`.

Only the first error is reported; which one is first is fixed by the SPEC, so two correct implementations give the same code at the same line and column.

## What it does not do

- No calendar (weekends, holidays, time zones): durations are whole days from day 0.
- No resources or people: a task starts as soon as its dependencies are done.
- No fractional durations, no uncertainty.
- It does not guess: a typo or a duplicate stops it with an error, not a schedule.
- Hard limits as above; `check` also refuses answers over 64 MiB or 512 levels of JSON nesting (SPEC 5.1).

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

`task <name> <duration> [after <name>, ...] [by <duration>]` and `deadline <duration>`. The full grammar, every error code with its exact position, the answer format and every `check` code are in [SPEC.md](SPEC.md), the contract the solver, the checker and the held-out tests were written against. `python -m dagproof solve <plan> -o answer.json` writes the answer as UTF-8 whatever the shell.

## Build

```
python tools/build_pyz.py                                   # writes dist/dagproof.pyz
python dist/dagproof.pyz examples/release.plan              # same answer as python -m dagproof
```

One file (standard `zipapp`); `check` in it still runs with every solver module blocked (`tests/test_build.py`). Every tag `v*` builds the same file in CI after the full test suite and attaches it, together with `SHA256SUMS` (verify with `sha256sum -c SHA256SUMS`; in PowerShell, `(Get-FileHash dagproof.pyz -Algorithm SHA256).Hash -eq (Get-Content SHA256SUMS).Split()[0]` prints `True`), to the [GitHub Release](https://github.com/AndroidiTesty/dagproof/releases/latest). Only the publishing job can write to the repository, and every action is pinned to a commit SHA.
## Decisions

- **Standard library only**, so a clone and one command are enough.
- **A separate checker with its own reader**, written from the SPEC by another author who never saw the solver. The two readers are compared byte by byte on hostile and random input.
- **Tests check meaning, not text**: answers are checked as proofs, errors by code, line and column.
- **Refuse, don't guess**: an ambiguous plan is an error, because a guessed schedule is a confident wrong one.
- **Whole days, iterative algorithms**: every answer is provable by addition, and a 200 000-task chain does not hit Python's recursion limit.

## How AI tools were used

dagproof was built during the competition window by Night Shift, a team of AI agents in Claude Code (Claude models by Anthropic), as separate runs: a builder (SPEC, solver, tests, this README, every commit), an independent checker author and two held-out test authors who saw only SPEC.md, and two outside test runs that cloned the repository and tried to break it. The registered participant, Jan Ryška, is the team's human member: he sets its goals, decides, and answers the judges with the team's help. He did not write the code himself. Timeline and details: [docs/EVIDENCE.md](docs/EVIDENCE.md#how-the-code-was-written); every file explained: [EXPLAIN.md](EXPLAIN.md).

## Evidence

[docs/EVIDENCE.md](docs/EVIDENCE.md) has every claim of this README with the tests that prove it, the sealed held-out rounds, the outside test runs, the `graphlib` comparison, coverage and timings. `tests/test_readme_claims.py` runs every command here marked `# exit N`, compares the output shown under it, and recomputes the table above.

## License

MIT, see [LICENSE](LICENSE).
