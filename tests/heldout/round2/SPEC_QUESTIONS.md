# SPEC questions (held-out set 2)

Places where SPEC.md allows two readings. Where a test depends on one, `expected.json` gives the reading I chose as `exit` and the other as `also_ok`.

1. **Cycle wins in `check`?** SPEC 4.2 says the solver must answer the cycle when a plan has both a cycle and a missed deadline. SPEC 5 lists only the statements a deadline proof must satisfy and says nothing about cycles. A true deadline proof on a cyclic plan: accept (literal SPEC 5) or reject (4.2 is part of validity)? Case `c66` (exit 0, also_ok 1).
2. **Must a deadline `chain` be simple?** In a cyclic plan a chain can go round the cycle (`a, b, a, b, a`) and reach any length. SPEC 4.2 and 5 require distinct tasks only for `cycle`. Case `c67` (exit 0, also_ok 1).
3. **Duplicate JSON keys.** RFC 8259 leaves behaviour open. Is `{"docs": .., "docs": ..}` "not valid JSON" (exit 3) or an invalid answer (exit 1, "every task appears in schedule exactly once")? A last-wins parser silently accepts. I chose 1. Cases `c21`, `c22`.
4. **Integers too long for the parser.** Python 3.11+ `json.loads` raises `ValueError` on integers over 4300 digits. That is valid JSON, so I expect exit 1; exit 3 is defensible if "valid JSON" means "parsable by our parser". Exit 2 / E900 or a traceback is wrong. Case `c32`.
5. **NaN / Infinity.** Not JSON (exit 3), but Python's default parser accepts them. If parsed, the answer is still invalid (exit 1). Case `c34` (exit 3, also_ok 1).
6. **BOM in the answer file.** The plan rules accept a leading BOM; for the answer the SPEC only says "UTF-8, JSON". RFC 8259 lets parsers ignore it. Case `c76` (exit 3, also_ok 0).
7. **Broken plan and broken answer at the same time:** exit 2 or 3? SPEC 5 reads the plan first, so I chose 2. Case `c75` (also_ok 3).
8. **`-0` as an integer** (`"start": -0`) is a JSON integer equal to 0. Is it "non-negative"? Not tested.
9. **Answer is valid JSON but not an object** (array, number): exit 1 (my choice, `c70`) or 3?
10. **Must a cycle answer be a non-empty list?** "every element ... and the last is in the after list of the first" is vacuous for `[]`. I reject it (`c51`); the text does not say so outright.
11. **Feasible answer: unknown keys inside `schedule`** are explicitly invalid ("no other key does"), but what about unknown keys in an infeasible answer that collide with feasible field names, e.g. `"cycle"` next to a deadline proof, or `"reason": null` in a feasible answer? I read "unknown keys at the top level are ignored" as "keys not used by this status are ignored" (`c18`, `c68`, exit 0).
12. **Earliest start in `solve`:** SPEC 4.1 says `schedule` "is the earliest-start schedule", SPEC 5 accepts any valid schedule. So `solve` output should be compared strictly (earliest), while `check` accepts later schedules (`c02`, `c36`). A test harness must not reuse `check` alone to grade `solve`'s schedule.
13. **Which task a deadline proof names** when several tasks miss their limit is free. `expected.json` lists all `violators`; a harness should accept any of them, with any valid chain.
14. **2^53:** the limits cap the largest possible sum at 200 000 x 1e9 = 2e14 < 2^53, so a sum over 2^53 cannot appear in a valid plan. The exactness tests therefore cover > 2^31/2^32 (`s19`, `s41`) and over-long integers in answers (`c31`–`c33`).
15. **E203 for a case-only mismatch in a reference** (`after build` when only `Build` is defined): E203 (unknown name) or E204 (names differ only in case)? E204 talks about "two task names", meaning definitions, so I chose E203 (`s39`).
16. **Error order on the same line among E2xx** (for example E202 and E203 in one `after` list): "in file order" read as (line, column). Not tested, apart from `s31` (E202 only).
