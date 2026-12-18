# SPEC questions (held-out set 1)

Each is a place where SPEC.md v1 allows more than one reading. The case was written anyway; expected.json records our reading and marks the position `pos_certain: false` where only the column/line is in doubt.

- **Q1. Where is E100 reported?** SPEC says whole-file errors use 0:0, but invalid UTF-8 sits at a byte. Our reading: line of the bad byte, column = valid characters before it on that line + 1. Implementations reporting 0:0 are defensible. Cases: bad_*latin1, overlong_slash, surrogate_utf8, truncated_utf8_eof.
- **Q2. Column of E103.** 4097 (first character over the limit) or 1 (the line). Our reading: 4097. The limit counts characters, so a 4096-character line of two-byte letters (8192 bytes) is valid (bad_*line_4096_multibyte_ok).
- **Q3. Position of E105 / E106.** Whole-file (0:0) or the line where the limit is crossed? Our reading: 0:0. Also unclear: do duplicate entries count toward E106 (only matters together with E202)?
- **Q4. Column of E114 for a missing token.** Our reading: one past the last non-blank character before the comment. Code and line are firm. Related: `task a after b` (missing duration) could be E112 (bad duration token) or E114 (missing token); not used as a case.
- **Q5. Position of E2xx.** Which occurrence (we say the second / later one) and which column (we say the offending name; E205 column 1). E204 is reported on the later definition. Also unclear: `after a, A` with both `a` and `A` defined is both E202-like and E204; and an undefined reference in a plan that also has a cycle (we assume E203 wins, exit 2). Not used as cases.
- **Q6. Keywords as names.** The name regex allows `task`, `after`, `by`, `deadline`. Our reading: valid in name position (`task deadline 3d`, `task by 1d after deadline` -> makespan 4). `after by` is genuinely ambiguous (end of list vs. a task named `by`) and is not used. SPEC should either forbid keyword names or say how `after ... by` is split.
- **Q7. Leading whitespace before a statement.** SPEC defines separators between tokens only. Our reading: indentation is allowed (bad_*indented_statement -> valid).
- **Q8. Other whitespace and line breaks.** Only LF/CRLF end a line and only space/tab separate tokens. So U+2028, NEL (U+0085), VT, FF and NBSP are ordinary characters inside a token, giving E112/E111/E110. Python `str.splitlines()` / `str.split()` would silently accept these files.
- **Q9. Error precedence.** "Only the first error is guaranteed" does not say whether "first" means file order or a phase order (e.g. E104 before anything, E1xx byte errors before syntax). Every hostile file here contains exactly one error to stay out of this question.
- **Q10. Leading zero plus too large** (`0001000000001d`): E112 or E113? Our reading E112; not used as a case.
- **Q11. Empty plan with deadline only** gives E120 (we read "no tasks" literally).
