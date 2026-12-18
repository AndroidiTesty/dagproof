"""Generates held-out set 2 (solve/ and check/) and expected.json. Written from SPEC.md only.

python gen.py      (deterministic, seed fixed)
Every hand-written expectation is cross-checked against ref.py; a disagreement aborts.
"""
import json
import os
import random
import sys

sys.set_int_max_str_digits(0)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ref  # noqa: E402

SOLVE = os.path.join(HERE, 'solve')
CHECK = os.path.join(HERE, 'check')
os.makedirs(SOLVE, exist_ok=True)
os.makedirs(CHECK, exist_ok=True)
G = 1_000_000_000

expected = {'_format': {
    'solve': 'exit = expected exit of `solve`; makespan for exit 0; reason for exit 1 '
             '(cycle_set = the only cycle, compare as a set; violators = every task that may be named '
             'as `task` in a deadline proof); error = code/line/col for exit 2. Any answer printed '
             'must also pass ref.py check.',
    'check': 'exit = expected exit of `check <name>.plan <name>.answer.json`; also_ok lists other exit '
             'codes defensible under an ambiguity listed in SPEC_QUESTIONS.md (never a traceback).'},
    'solve': {}, 'check': {}}


def lines(*ls):
    return ('\n'.join(ls) + '\n').encode()


def chain_text(prefix, n, dur, reverse=False, start_after=None):
    out = []
    for i in range(n):
        dep = f'{prefix}{i-1}' if i else start_after
        out.append(f'task {prefix}{i} {dur(i) if callable(dur) else dur}d' + (f' after {dep}' if dep else ''))
    if reverse:
        out.reverse()
    return out


# ------------------------------------------------------------------ solve
def S(name, data, why, exit, makespan=None, reason=None, cycle_set=None, task=None, error=None):
    path = os.path.join(SOLVE, name + '.plan')
    with open(path, 'wb') as f:
        f.write(data)
    assert len(data) < 16 * 1024 * 1024, (name, len(data))
    e = {'plan': 'solve/' + name + '.plan', 'exit': exit, 'why': why}
    try:
        p = ref.parse_bytes(data)
    except ref.PlanError as pe:
        assert exit == 2 and error == (pe.code, pe.line, pe.col), (name, pe.code, pe.line, pe.col)
        e['error'] = {'code': pe.code, 'line': pe.line, 'col': pe.col}
        expected['solve'][name] = e
        return
    code, ans = ref.solve(p)
    assert code == exit, (name, code, ans if len(str(ans)) < 300 else '')
    rc, msg = ref.check_files(data, json.dumps(ans).encode())
    assert rc == 0, (name, msg)
    if exit == 0:
        assert ans['makespan'] == makespan, (name, ans['makespan'])
        e['makespan'] = makespan
    else:
        assert ans['reason'] == reason, (name, ans['reason'])
        e['reason'] = reason
        if reason == 'cycle' and cycle_set is not None:
            assert set(ans['cycle']) == set(cycle_set), (name, ans['cycle'][:5])
            e['cycle_set'] = sorted(cycle_set)
        if reason == 'deadline':
            # recompute earliest ends to list every possible violator
            _, full = ref.solve(_strip_limits(p))
            v = sorted(t for t in p.order if p.limit(t) is not None and full['schedule'][t][1] > p.limit(t))
            assert ans['task'] in v
            if task is not None:
                assert v == [task], (name, v)
            e['violators'] = v if len(v) <= 50 else {'count': len(v), 'first': v[:20]}
    expected['solve'][name] = e


def _strip_limits(p):
    q = ref.Plan()
    q.order, q.dur, q.after = p.order, p.dur, p.after
    q.by = {t: None for t in p.order}
    return q


DIAMOND = ['task s 1d', 'task l 10d after s', 'task r 2d after s', 'task j 3d after l, r']

S('s01_two_equal_critical_paths', lines('task a 3d', 'task b 4d after a', 'task c 2d', 'task d 5d after c',
  'task e 1d after b, d'), 'two disjoint 7-day chains into e; any critical path must be a real chain', 0, 8)
S('s02_zero_chain', lines('task a 0d', 'task b 0d after a', 'task c 0d after b'),
  'all milestones: makespan 0, not empty/None', 0, 0)
S('s03_zero_duration_cycle', lines('task a 0d after c', 'task b 0d after a', 'task c 0d after b', 'task d 5d'),
  'cycle of 0d tasks has length 0 but is still a cycle (longest-path relaxation never sees it grow)',
  1, reason='cycle', cycle_set=['a', 'b', 'c'])
S('s04_diamond', lines(*DIAMOND), 'diamond: join waits for the longer branch', 0, 14)
S('s05_deadline_met_exactly', lines('deadline 14d', *DIAMOND), 'end == deadline is allowed (on or before)', 0, 14)
S('s06_deadline_exceeded_by_1', lines('deadline 13d', *DIAMOND), 'j ends 14 > 13', 1, reason='deadline', task='j')
S('s07_by_met_exactly', lines(*DIAMOND[:3], 'task j 3d after l, r by 14d'), 'by 14 and j ends 14', 0, 14)
S('s08_by_exceeded_by_1', lines(*DIAMOND[:3], 'task j 3d after l, r by 13d'), 'j ends 14 > by 13', 1,
  reason='deadline', task='j')
S('s09_by_tighter_than_deadline', lines('deadline 100d', 'task s 1d', 'task l 10d after s by 10d',
  'task r 2d after s', 'task j 3d after l, r'), 'only l fails (11 > by 10); deadline 100 is loose; limit must be 10',
  1, reason='deadline', task='l')
S('s10_deadline_tighter_than_by', lines('deadline 12d', *DIAMOND[:3], 'task j 3d after l, r by 50d'),
  'j ends 14; its by 50 is loose but deadline 12 is tighter; limit must be 12', 1, reason='deadline', task='j')
S('s11_cycle_beats_deadline', lines('deadline 1d', 'task x 5d', 'task a 1d after b', 'task b 1d after a'),
  'x misses the deadline and a<->b is a cycle: cycle wins', 1, reason='cycle', cycle_set=['a', 'b'])
S('s12_cycle_behind_long_prefix',
  lines(*chain_text('p', 1000, 1, reverse=True), 'task c0 1d after p999, c2', 'task c1 1d after c0',
        'task c2 1d after c1'),
  'cycle c0->c1->c2 reachable only through 1000-task prefix (defined in reverse order)', 1,
  reason='cycle', cycle_set=['c0', 'c1', 'c2'])
S('s13_disconnected', lines('task a 5d', 'task b 5d after a', 'task x 1d', 'task y 20d after x',
  'task z 0d after y', 'task q 7d'), 'longest component is the second one (21)', 0, 21)
S('s14_dash_underscore_names', lines('task a-b 5d', 'task a_b 7d', 'task a--b 9d', 'task a__b 2d',
  'task c 1d after a-b', 'task d 1d after a_b', 'task e 1d after a__b'),
  'a-b, a_b, a--b, a__b are four different tasks; makespan 9 from a--b alone', 0, 9)
S('s15_keywords_as_names', lines('deadline 20d', 'task task 1d', 'task after 2d after task',
  'task by 3d after after by 10d', 'task deadline 4d after by, task by 15d', 'task d 0d after deadline'),
  'tasks named task/after/by/deadline; chain task-after-by-deadline = 10', 0, 10)
S('s16_after_by_name_then_by', lines('task by 2d', 'task x 1d after by', 'task y 1d after by by 3d'),
  '"after by by 3d": first by is a name, second starts the by part; y ends 3 == by 3', 0, 3)
S('s17_self_loop', lines('task b 1d', 'task a 1d after a'), 'self-dependency is a 1-task cycle, not an error',
  1, reason='cycle', cycle_set=['a'])
S('s18_self_loop_in_list', lines('task x 1d', 'task y 2d', 'task m 0d after x, m, y'),
  'self loop hidden in the middle of an after list on a 0d task', 1, reason='cycle', cycle_set=['m'])
S('s19_sum_over_2_31', lines('task a 1000000000d', 'task b 1000000000d after a', 'task c 1000000000d after b'),
  '3e9 overflows int32 / uint32 wraps', 0, 3 * G)
S('s20_deadline_max_plus_1', lines('deadline 1000000000d', 'task a 500000000d', 'task b 500000001d after a'),
  'chain 1000000001 > deadline 1e9 by exactly one', 1, reason='deadline', task='b')
S('s21_by_max_exact', lines('task a 600000000d', 'task b 400000000d after a by 1000000000d'),
  'by at max value met exactly', 0, G)
S('s22_deadline0_all_milestones', lines('deadline 0d', 'task a 0d', 'task b 0d after a'),
  'deadline 0 with only 0d tasks is feasible', 0, 0)
S('s23_deadline0_one_day', lines('deadline 0d', 'task a 0d', 'task b 1d'), 'b ends 1 > 0', 1,
  reason='deadline', task='b')
S('s24_milestone_by', lines('task a 5d', 'task b 5d after a', 'task m 0d after b by 9d'),
  '0d milestone ends at 10, by 9: violator is m (chain a,b,m length 10)', 1, reason='deadline', task='m')
S('s25_unconstrained_milestone_by0', lines('task m 0d by 0d', 'task a 5d'), 'root milestone ends 0 <= by 0', 0, 5)
fan = [f'task f{i} {(i * 37) % 101}d' for i in range(500)]
fan.append('task sink 1d after ' + ', '.join(f'f{i}' for i in range(500)))
S('s26_fan_in_500', lines(*fan), 'sink waits for the max of 500 parents (100) -> 101', 0, 101)
S('s27_two_cycles', lines('task a 1d after b', 'task b 1d after a', 'task c 1d after e', 'task d 1d after c',
  'task e 1d after d'), 'two cycles; either is a valid proof', 1, reason='cycle')
S('s28_cycle_in_later_component', lines('task a 1d', 'task b 1d after a', 'task z 1d after y',
  'task y 1d after x', 'task x 1d after z', 'task w 1d after x'),
  'cycle x->z->y defined with forward references; w hangs off it but is not in it', 1,
  reason='cycle', cycle_set=['x', 'y', 'z'])
S('s29_tabs_around_comma', b'task a 2d\ntask b 3d\ntask c 1d after\ta\t,\tb\t by 4d\n',
  'tabs around the comma; c ends 4 == by 4', 0, 4)
S('s30_E203_underscore_vs_dash', lines('task a-b 1d', 'task c 1d after a_b'),
  'a_b is not a-b -> unknown name at its column', 2, error=('E203', 2, 17))
S('s31_E202_beats_self_cycle', lines('task a 1d after a, a'), 'duplicate dependency is an error before cycle',
  2, error=('E202', 1, 20))
S('s32_E204_beats_cycle', lines('task Build 1d after build', 'task build 1d after Build'),
  'case-only difference is an error, even though it would also be a cycle', 2, error=('E204', 2, 6))
S('s33_E201_beats_cycle', lines('task a 1d after b', 'task b 1d after a', 'task a 2d'),
  'duplicate definition reported at later line, column of name', 2, error=('E201', 3, 6))
S('s34_E205_beats_cycle', lines('deadline 5d', 'task a 1d after a', 'deadline 9d'),
  'second deadline line is an error; the cycle is never reached', 2, error=('E205', 3, 1))
S('s35_cycle_with_deadline0', lines('deadline 0d', 'task a 0d after a'), 'zero-length self cycle with deadline 0',
  1, reason='cycle', cycle_set=['a'])
S('s36_by_on_root', lines('task a 5d by 4d', 'task b 1d after a'), 'root task alone breaks its by', 1,
  reason='deadline', task='a')
S('s37_reverse_definition_order', lines('task e 1d after d', 'task d 4d after b, c', 'task c 2d after a',
  'task b 7d after a', 'task a 3d'), 'all after references are forward; 3+7+4+1 = 15', 0, 15)
S('s38_comment_cuts_after_list', lines('task a 2d', 'task b 9d', 'task c 1d after a # , b'),
  'b behind # is a comment: c only after a; makespan 9 from b alone', 0, 9)
S('s39_E203_case_reference', lines('task Build 1d', 'task t 1d after build'),
  'reference differs in case from the definition: unknown name (E203), not E204', 2, error=('E203', 2, 17))
S('s40_by_tighter_and_deadline_both_fail', lines('deadline 5d', 'task a 3d', 'task b 3d after a by 4d'),
  'b ends 6: fails both; limit must be min(4,5)=4', 1, reason='deadline', task='b')

# ---- large
random.seed(2278)
N = 200_000
S('s41_chain_200k_max', lines(*chain_text('t', N, G, reverse=True)),
  '200 000 x 1e9 = 2e14 (exact int, > 2^32); reverse order defeats naive recursion', 0, N * G)
dag = []
deg_total = 0
for i in range(N):
    k = 0 if i < 10 else 5
    deps = random.sample(range(max(0, i - 2000), i), k) if k else []
    deg_total += len(deps)
    d = random.randint(0, G)
    dag.append(f'task n{i} {d}d' + (' after ' + ', '.join(f'n{j}' for j in deps) if deps else ''))
random.shuffle(dag)
assert deg_total <= 1_000_000
_p = ref.parse_bytes(lines(*dag))
_ms = ref.solve(_p)[1]['makespan']
S('s42_dag_200k_near_dep_limit', lines(*dag),
  f'200k tasks, {deg_total} deps, random 0..1e9 durations, shuffled lines', 0, _ms)
cyc = chain_text('x', 150_000, 1)
cyc += [f'task c{i} 1d after c{i-1}' for i in range(1, 50_000)]
cyc.append('task c0 1d after c49999, x77777')
cyc.insert(0, 'deadline 1d')
S('s43_cycle_50k_from_one_node', lines(*cyc), '50 000-task cycle entered only from x77777; deadline also missed',
  1, reason='cycle', cycle_set=[f'c{i}' for i in range(50_000)])
deep = chain_text('t', N - 1, 1, reverse=True) + [f'task z 1d after z, t{N-2}']
S('s44_chain_200k_then_self_loop', lines(*deep), 'self loop at the far end of a 199 999 chain', 1,
  reason='cycle', cycle_set=['z'])
S('s45_chain_200k_zero', lines('deadline 0d', *chain_text('m', N, 0)), '200k milestones, deadline 0: feasible, 0', 0, 0)
S('s46_200k_x_5000_eq_deadline', lines('deadline 1000000000d', *chain_text('t', N, 5000)),
  '200 000 x 5000 = 1e9 == deadline exactly', 0, G)
S('s47_200k_x_5000_plus1', lines('deadline 1000000000d', *chain_text('t', N, lambda i: 5001 if i == 7 else 5000)),
  't7 is 5001d: only the last task ends 1e9+1 > deadline; length must be exact', 1, reason='deadline',
  task='t199999')


# ------------------------------------------------------------------ check
def C(name, plan, answer, why, exit, also_ok=()):
    with open(os.path.join(CHECK, name + '.plan'), 'wb') as f:
        f.write(plan)
    ap = os.path.join(CHECK, name + '.answer.json')
    if answer is not None:
        with open(ap, 'wb') as f:
            f.write(answer if isinstance(answer, bytes) else answer.encode())
    elif os.path.exists(ap):
        os.remove(ap)
    rc, msg = ref.check_files(plan, None if answer is None else (answer if isinstance(answer, bytes)
                                                               else answer.encode()))
    assert rc == exit, (name, rc, msg)
    e = {'plan': 'check/' + name + '.plan', 'answer': 'check/' + name + '.answer.json', 'exit': exit, 'why': why}
    if answer is None:
        e['answer_note'] = 'answer file deliberately missing'
    if also_ok:
        e['also_ok'] = list(also_ok)
    expected['check'][name] = e


REL = lines('deadline 30d', 'task design 5d', 'task build 10d after design', 'task docs 3d after design',
            'task test 4d after build, docs by 25d', 'task release 0d after test')
SCH = '{"design": [0, 5], "build": [5, 15], "docs": [5, 8], "test": [15, 19], "release": [19, 19]}'
CP = '["design", "build", "test", "release"]'


def feas(sch=SCH, ms='19', cp=CP, head='"dagproof": 1, "status": "feasible", ', extra=''):
    return '{' + head + f'"makespan": {ms}, "schedule": {sch}, "critical_path": {cp}' + extra + '}'


C('c01_correct', REL, feas(), 'the SPEC example answer', 0)
C('c02_non_earliest_slack', REL, feas(SCH.replace('"docs": [5, 8]', '"docs": [12, 15]')),
  'docs moved into its slack and still ends by test start 15: valid, not earliest (SPEC 5 does not require earliest)', 0)
C('c03_slack_overrun_by_1', REL, feas(SCH.replace('"docs": [5, 8]', '"docs": [13, 16]')),
  'docs ends 16 but test starts 15', 1)
PAR = lines('task a 5d', 'task b 5d', 'task c 5d after a')
C('c04_cp_sum_right_link_missing', PAR,
  feas('{"a": [0, 5], "b": [0, 5], "c": [5, 10]}', '10', '["b", "c"]'),
  'b+c = 10 = makespan but b is not in the after list of c', 1)
C('c05_cp_reversed', REL, feas(cp='["release", "test", "build", "design"]'), 'chain written backwards', 1)
C('c06_cp_without_trailing_milestone', REL, feas(cp='["design", "build", "test"]'),
  'valid chain, sum 19, release (0d) left out: still a proof', 0)
C('c07_cp_short', REL, feas(cp='["build", "test", "release"]'), 'real chain but sums to 14, not 19', 1)
C('c08_dagproof_true', REL, feas(head='"dagproof": true, "status": "feasible", '),
  'true == 1 in Python; must be the integer 1', 1)
C('c09_dagproof_1_0', REL, feas(head='"dagproof": 1.0, "status": "feasible", '), '1.0 is not a JSON integer', 1)
C('c10_dagproof_string', REL, feas(head='"dagproof": "1", "status": "feasible", '), 'string', 1)
C('c11_dagproof_missing', REL, feas(head='"status": "feasible", '), 'dagproof key missing', 1)
C('c12_dagproof_2', REL, feas(head='"dagproof": 2, "status": "feasible", '), 'unknown version', 1)
C('c13_makespan_float', REL, feas(ms='19.0'), 'makespan 19.0 is not an integer', 1)
C('c14_makespan_string', REL, feas(ms='"19"'), 'makespan as string', 1)
C('c15_start_false', REL, feas(SCH.replace('"design": [0, 5]', '"design": [false, 5]')),
  'false == 0 and false + 5 == 5 in Python', 1)
HUND = lines('task a 100d')
C('c16_makespan_1e2', HUND, feas('{"a": [0, 100]}', '1e2', '["a"]'), '1e2 is a JSON float even if == 100', 1)
C('c17_end_100e0', HUND, feas('{"a": [0, 100e0]}', '100', '["a"]'), 'end written 100e0', 1)
C('c18_unknown_top_keys', REL, feas(extra=', "note": "hi", "proof_version": [1, 2], "reason": null'),
  'unknown top-level keys must be ignored', 0)
C('c19_extra_schedule_key', REL, feas(SCH[:-1] + ', "ghost": [0, 0]}'), 'schedule has a key that is no task', 1)
C('c20_schedule_missing_task', REL, feas(SCH.replace(', "release": [19, 19]', '')), 'release missing', 1)
C('c21_duplicate_schedule_key', REL,
  feas(SCH.replace('"docs": [5, 8]', '"docs": [0, 3], "docs": [5, 8]')),
  'docs appears twice (first copy violates order); last-wins parser would accept; SPEC: exactly once', 1, (3,))
C('c22_duplicate_top_key', REL, feas(head='"dagproof": 1, "status": "feasible", "makespan": 7, '),
  'makespan given twice (7 then 19)', 1, (3,))
C('c23_escaped_key_ok', REL, feas(SCH.replace('"design": [0, 5]', '"\\u0064esign": [0, 5]')
                                    , cp='["d\\u0065sign", "build", "test", "release"]'),
  'JSON escapes spell exactly "design": must accept', 0)
KEL = lines('task Kx 2d', 'task y 1d after Kx')
C('c24_kelvin_sign_name', KEL, feas('{"Kx": [0, 2], "y": [2, 3]}', '3', '["Kx", "y"]'),
  'KELVIN SIGN U+212A NFKC-normalizes to K: not the task Kx', 1)
C('c25_fullwidth_name', KEL, feas('{"Ｋx": [0, 2], "y": [2, 3]}', '3', '["Kx", "y"]'),
  'fullwidth K in schedule key', 1)
C('c26_case_folded_key', REL, feas(SCH.replace('"design"', '"Design"')), 'Design is not design', 1)
C('c27_trailing_space_key', REL, feas(SCH.replace('"docs"', '"docs "')), 'key with trailing space', 1)
C('c28_entry_three_items', REL, feas(SCH.replace('[5, 8]', '[5, 8, 0]')), 'entry must be exactly two', 1)
C('c29_entry_object', REL, feas(SCH.replace('[5, 8]', '{"start": 5, "end": 8}')), 'entry is an object', 1)
LOOSE = lines('task a 5d', 'task m 0d')
C('c30_negative_start_0d', LOOSE, feas('{"a": [0, 5], "m": [-3, -3]}', '5', '["a"]'),
  'negative start on an unconstrained milestone (end = start + 0 holds)', 1)
C('c31_huge_int_start', LOOSE, feas('{"a": [0, 5], "m": [9007199254740993, 9007199254740993]}', '5', '["a"]'),
  '2^53+1 as float equals 2^53; end > makespan 5 so invalid either way; must not crash', 1)
C('c32_int_5000_digits', LOOSE, feas('{"a": [0, 5], "m": [' + '9' * 5000 + ', ' + '9' * 5000 + ']}', '5', '["a"]'),
  'Python 3.11+ json.loads raises ValueError on >4300-digit ints; valid JSON, invalid answer', 1, (3,))
C('c33_float_overflow', LOOSE, feas('{"a": [0, 5], "m": [1e400, 1e400]}', '5', '["a"]'), '1e400 -> inf', 1)
C('c34_nan', REL, feas(ms='NaN'), 'NaN is not JSON (Python accepts it by default)', 3, (1,))
C('c35_makespan_shift_all', REL,
  feas('{"design": [1, 6], "build": [6, 16], "docs": [6, 9], "test": [16, 20], "release": [20, 20]}', '20'),
  'everything shifted by 1: precedence ok, makespan = largest end 20, but the critical path sums to 19', 1)
C('c36_milestone_late_ok', lines('task a 5d', 'task b 3d after a', 'task m 0d'),
  feas('{"a": [0, 5], "b": [5, 8], "m": [8, 8]}', '8', '["a", "b"]'),
  'free milestone placed at the very end: valid', 0)
C('c37_cp_zero_dur_nonedge', lines('task a 0d', 'task b 5d', 'task c 3d after b', 'task m 0d'),
  feas('{"a": [0, 0], "b": [0, 5], "c": [5, 8], "m": [0, 0]}', '8', '["m", "b", "c"]'),
  'prepending an unrelated 0d task keeps the sum but breaks the chain', 1)
C('c38_by_violated_in_non_earliest', lines('task a 5d', 'task d 3d after a by 9d', 'task e 7d after a'),
  feas('{"a": [0, 5], "d": [7, 10], "e": [5, 12]}', '12', '["a", "e"]'),
  'd has slack until 12 but its by is 9; ends 10', 1)
ZERO = lines('task a 0d', 'task b 0d after a', 'task c 0d')
C('c39_makespan0_any_single', ZERO, feas('{"a": [0, 0], "b": [0, 0], "c": [0, 0]}', '0', '["c"]'),
  'makespan 0: any single task is a valid critical path', 0)
C('c40_makespan0_empty_cp', ZERO, feas('{"a": [0, 0], "b": [0, 0], "c": [0, 0]}', '0', '[]'),
  'critical path must be non-empty', 1)
C('c41_status_capital', REL, feas(head='"dagproof": 1, "status": "Feasible", '), 'status is case-sensitive', 1)
C('c42_cp_string', REL, feas(cp='"design"'), 'critical_path is a string, not a list', 1)
C('c43_schedule_null', REL, feas(sch='null'), 'schedule null', 1)
TRI = lines('task a 1d after c', 'task b 1d after a', 'task c 1d after b', 'task x 1d')


def cyc(lst, extra=''):
    return '{"dagproof": 1, "status": "infeasible", "reason": "cycle", "cycle": ' + json.dumps(lst) + extra + '}'


C('c44_cycle_ok', TRI, cyc(['a', 'b', 'c']), 'a before b before c before a', 0)
C('c45_cycle_rotated', TRI, cyc(['c', 'a', 'b']), 'any rotation is fine', 0)
C('c46_cycle_reversed', TRI, cyc(['c', 'b', 'a']), 'reverse direction: c is not in the after list of b', 1)
CH = lines('task a 1d', 'task b 1d after a', 'task c 1d after b', 'task d 1d after e', 'task e 1d after d')
C('c47_cycle_missing_closing_edge', CH, cyc(['a', 'b', 'c']),
  'a->b->c is a path, a is not after c (a real cycle d<->e exists elsewhere)', 1)
C('c48_cycle_repeat', TRI, cyc(['a', 'b', 'c', 'a']), 'first task repeated at the end', 1)
C('c49_cycle_self_ok', lines('task a 1d after a', 'task b 1d'), cyc(['a']), 'self loop is a 1-cycle', 0)
C('c50_cycle_self_fake', lines('task a 1d after b', 'task b 1d after a', 'task x 1d'), cyc(['x']),
  'x is not in its own after list', 1)
C('c51_cycle_empty', TRI, cyc([]), 'empty cycle proves nothing', 1)
C('c52_cycle_unknown_task', TRI, cyc(['a', 'b', 'c', 'zz']), 'unknown task in cycle', 1)
C('c53_cycle_for_feasible_plan', REL, cyc(['design', 'build']), 'no cycle exists; closing edge missing', 1)
C('c54_feasible_for_cyclic_plan', TRI, feas('{"a": [0, 1], "b": [1, 2], "c": [2, 3], "x": [0, 1]}', '3',
  '["a", "b", "c"]'), 'feasible answer for a cyclic plan: a must start after c ends', 1)
DL = lines('deadline 18d', 'task design 5d', 'task build 10d after design', 'task docs 3d after design',
           'task test 4d after build, docs by 25d', 'task release 0d after test')


def dl(task, limit, chain, length, extra=''):
    return ('{"dagproof": 1, "status": "infeasible", "reason": "deadline", "task": ' + json.dumps(task) +
            f', "limit": {limit}, "chain": ' + json.dumps(chain) + f', "length": {length}' + extra + '}')


C('c55_deadline_ok', DL, dl('test', 18, ['design', 'build', 'test'], 19), 'SPEC example', 0)
C('c56_deadline_wrong_by', DL, dl('test', 25, ['design', 'build', 'test'], 19),
  'limit uses test\'s by 25 although deadline 18 is tighter (and 19 > 25 is false anyway)', 1)
BYT = lines('deadline 30d', 'task a 5d', 'task b 11d after a by 15d')
C('c57_deadline_uses_loose_deadline', BYT, dl('b', 30, ['a', 'b'], 31),
  'limit must be by 15, not deadline 30; length also forged as 31', 1)
C('c58_deadline_limit_float', DL, dl('test', '18.0', ['design', 'build', 'test'], 19), 'limit 18.0', 1)
NOLIM = lines('task a 5d', 'task b 5d after a', 'task c 1d after b by 3d')
C('c59_deadline_task_without_limit', NOLIM, dl('b', 3, ['a', 'b'], 10),
  'b has no by and there is no deadline line: limit 3 belongs to c', 1)
C('c60_deadline_length_equals_limit', lines('task a 5d', 'task b 5d after a by 10d', 'task c 1d after b by 10d'),
  dl('b', 10, ['a', 'b'], 10), 'length 10 is not > limit 10 (and c is the real violator)', 1)
C('c61_deadline_subchain_ok', lines('task design 5d', 'task build 10d after design', 'task test 4d after build by 13d'),
  dl('test', 13, ['build', 'test'], 14), 'chain need not start at a root: 14 > 13 is already a proof', 0)
C('c62_deadline_chain_wrong_end', DL, dl('test', 18, ['design', 'build'], 15), 'chain must end with task', 1)
C('c63_deadline_chain_nonedge', DL, dl('test', 18, ['docs', 'build', 'test'], 17),
  'docs is not in build\'s after list (and 17 is not > 18)', 1)
C('c64_deadline_chain_nonedge_sum_ok', lines('deadline 10d', 'task a 6d', 'task b 6d', 'task c 5d after a'),
  dl('c', 10, ['b', 'c'], 11), 'a,c is the real 11-day chain; b,c has the same sum but no edge', 1)
C('c65_deadline_length_forged', DL, dl('test', 18, ['design', 'build', 'test'], 20), 'sum is 19, claimed 20', 1)
CYD = lines('deadline 3d', 'task x 5d', 'task a 1d after b', 'task b 1d after a')
C('c66_deadline_proof_on_cyclic_plan', CYD, dl('x', 3, ['x'], 5),
  'plan has a cycle (solve must print it) but this deadline proof is true; SPEC 5 lists no cycle-wins rule',
  0, (1,))
C('c67_deadline_chain_loops_cycle', lines('deadline 3d', 'task a 1d after b', 'task b 1d after a'),
  dl('a', 3, ['a', 'b', 'a', 'b', 'a'], 5),
  'chain walks round the cycle; SPEC does not say a chain must be simple', 0, (1,))
C('c68_deadline_with_extra_cycle_key', DL, dl('test', 18, ['design', 'build', 'test'], 19, ', "cycle": ["x"]'),
  'unknown/irrelevant top-level key cycle is ignored', 0)
C('c69_reason_missing', DL, '{"dagproof": 1, "status": "infeasible", "task": "test", "limit": 18, '
  '"chain": ["design", "build", "test"], "length": 19}', 'reason missing', 1)
C('c70_answer_array', REL, '[1, "feasible"]', 'valid JSON but not an object', 1)
C('c71_answer_truncated', REL, feas()[:-20], 'not valid JSON', 3)
C('c72_answer_empty', REL, '', 'empty file is not JSON', 3)
C('c73_answer_missing_file', REL, None, 'answer path does not exist', 3)
C('c74_broken_plan', lines('task a 1d', 'task b 1d after c'), feas('{"a": [0, 1], "b": [0, 1]}', '1', '["a"]'),
  'plan has E203: check exits 2 before judging the answer', 2)
C('c75_broken_plan_and_bad_json', lines('task a 1d', 'task b 1d after c'), '{oops',
  'broken plan and broken answer: plan first (SPEC 5 "reads the plan ... (exit 2 on a broken plan)")', 2, (3,))
C('c76_answer_bom', REL, b'\xef\xbb\xbf' + feas().encode(),
  'UTF-8 BOM before JSON (RFC 8259: may be ignored)', 3, (0,))
C('c77_cp_dup_unknown_ws', REL, feas(cp='["design", "build", "test", "release", "release"]'),
  'release repeated: release is not in its own after list', 1)
C('c78_start_bool_true_end', lines('task a 1d'), feas('{"a": [0, true]}', '1', '["a"]'),
  'true == 1 == 0 + 1 in Python', 1)
C('c79_makespan_true', lines('task a 1d'), feas('{"a": [0, 1]}', 'true', '["a"]'), 'makespan true', 1)

# large check cases
chain_plan = lines(*chain_text('t', N, G, reverse=True))
sch = {f't{i}': [i * G, (i + 1) * G] for i in range(N)}
big = {'dagproof': 1, 'status': 'feasible', 'makespan': N * G, 'schedule': sch,
       'critical_path': [f't{i}' for i in range(N)]}
C('c80_big_chain_correct', chain_plan, json.dumps(big, separators=(',', ':')), '2e14 makespan, 200k chain', 0)
sch2 = dict(sch)
sch2['t123456'] = [123456 * G - 1, 123457 * G - 1]
big['schedule'] = sch2
C('c81_big_chain_off_by_one', chain_plan, json.dumps(big, separators=(',', ':')),
  't123456 starts 1 day before t123455 ends', 1)
big['schedule'] = sch
big['critical_path'] = [f't{i}' for i in range(N) if i != 100000]
big['critical_path'].insert(0, 't100000')
C('c82_big_cp_moved_link', chain_plan, json.dumps(big, separators=(',', ':')),
  'same multiset of tasks (sum right) but t100000 moved to the front', 1)

with open(os.path.join(HERE, 'expected.json'), 'w', encoding='utf-8') as f:
    json.dump(expected, f, indent=1, ensure_ascii=False)
print(len(expected['solve']), 'solve,', len(expected['check']), 'check')
