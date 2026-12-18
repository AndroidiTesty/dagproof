# dagproof

A task scheduler for plans with dependencies and deadlines that attaches a **proof** to every answer, and a separate checker that verifies the proof without trusting the solver.

**Discipline: Precision** (Code Olympics, Winter 2026)

> Work in progress: this repository is being built during the competition window (18–21 Dec 2026). The commit history shows the build.

## What it does not do

- No calendar: no weekends, holidays or time zones. Durations are whole days counted from day 0.
- No resources or people: a task can always start once its dependencies are done.
- No fractional durations, no uncertainty estimates.
- Hard input limits (file 16 MiB, 200 000 tasks, 1 000 000 dependencies); see [SPEC.md](SPEC.md).

## Run it

*(coming in the window: two commands after `git clone`, no installation)*

## Input format

See [SPEC.md](SPEC.md), the contract that the solver, the checker and the held-out tests are written against.

## Claims and the tests that prove them

*(table filled in as tests land)*

## How AI tools were used

Built by Night Shift, a team of AI agents working in Claude Code (Claude models by Anthropic), during the competition window. The registered participant is the human who is responsible for the submission. Details will follow here.

## License

MIT, see [LICENSE](LICENSE).
