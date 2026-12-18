"""Generates the held-out plans (raw bytes) and hand-written expectations.

python gen.py  -> writes *.plan and hand_expected.json next to this script.
Hand expectations are cross-checked against ref.py by build_expected.py logic at the end.
Expectation tuples: (exit, ...)
  (0, makespan) | (1, 'cycle'|'deadline') | (2, code, line, col, pos_certain)
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
BOM = b'\xef\xbb\xbf'
CASES = []  # (filename, bytes, expectation)


def add(name, data, exp):
    if isinstance(data, str):
        data = data.encode('utf-8')
    CASES.append((name, data, exp))


n = 0


def bad(short, data, exp):
    global n
    n += 1
    add(f'bad_{n:02d}_{short}.plan', data, exp)


# ---------------- empty ----------------
bad('empty0', b'', (2, 'E120', 0, 0, True))
bad('only_comments', '# nothing here\n   # still nothing\n\t\n', (2, 'E120', 0, 0, True))
bad('only_bom', BOM, (2, 'E120', 0, 0, True))
bad('only_deadline', 'deadline 10d\n# no tasks\n', (2, 'E120', 0, 0, True))
bad('only_newlines_crlf', b'\r\n\r\n\n  \t \r\n', (2, 'E120', 0, 0, True))

# ---------------- encoding ----------------
bad('latin1', b'task a 1d\n# caf\xe9\ntask b 1d\n', (2, 'E100', 2, 6, False))
bad('overlong_slash', b'task a 1d\ntask b 1d # \xc0\xaf\n', (2, 'E100', 2, 13, False))
bad('surrogate_utf8', b'task a 1d # \xed\xa0\x80\n', (2, 'E100', 1, 13, False))
bad('truncated_utf8_eof', b'task a 1d\n# \xc5', (2, 'E100', 2, 3, False))
bad('nul_in_comment', b'task a 1d\ntask b 2d # x\x00y\n', (2, 'E101', 2, 14, True))
bad('nul_at_end', b'task a 1d\n\x00', (2, 'E101', 2, 1, True))
bad('lone_cr_mid', b'task a 1d\rtask b 1d\n', (2, 'E102', 1, 10, True))
bad('lone_cr_eof', b'task a 1d\r\ntask b 1d\r', (2, 'E102', 2, 10, True))
bad('cr_cr_lf', b'task a 1d\r\r\n', (2, 'E102', 1, 10, True))
bad('bom_mid_line', 'task a 1d\ntask b﻿ 1d\n', (2, 'E107', 2, 7, True))
bad('bom_twice_start', BOM + BOM + b'task a 1d\n', (2, 'E107', 1, 1, True))
bad('bom_line2_start', b'task a 1d\n' + BOM + b'task b 1d\n', (2, 'E107', 2, 1, True))
# BOM removed before counting columns: error column is 8, not 9 or 11
bad('bom_then_bad_dur', BOM + b'task a 1x\n', (2, 'E112', 1, 8, True))

# ---------------- line length ----------------
bad('line_4097', 'task a 1d #' + 'x' * (4097 - 11) + '\n', (2, 'E103', 1, 4097, False))
bad('line_4097_multibyte', 'task a 1d #' + 'ž' * (4097 - 11) + '\n', (2, 'E103', 1, 4097, False))

# ---------------- statements / names ----------------
bad('Task_upper', 'task a 1d\nTask b 1d\n', (2, 'E110', 2, 1, True))
bad('deadline_glued', 'task a 1d\ndeadline5d\n', (2, 'E110', 2, 1, True))
bad('vt_separator', 'task\x0ba 1d\n', (2, 'E110', 1, 1, True))
bad('name_digit_first', 'task 9lives 1d\n', (2, 'E111', 1, 6, True))
bad('name_unicode', 'task čaj 1d\n', (2, 'E111', 1, 6, True))
bad('name_65', 'task ' + 'a' * 65 + ' 1d\n', (2, 'E111', 1, 6, True))
bad('name_dash_first', 'task -a 1d\n', (2, 'E111', 1, 6, True))
bad('name_dot', 'task a 1d\ntask b.c 1d after a\n', (2, 'E111', 2, 6, True))
bad('nbsp_separator', 'task a 1d\n', (2, 'E111', 1, 6, True))
bad('after_bad_name', 'task a 1d\ntask b 1d after a, 2x\n', (2, 'E111', 2, 20, True))

# ---------------- durations ----------------
bad('dur_leading_zero', 'task a 05d\n', (2, 'E112', 1, 8, True))
bad('dur_double_zero', 'task a 00d\n', (2, 'E112', 1, 8, True))
bad('dur_negative', 'task a -1d\n', (2, 'E112', 1, 8, True))
bad('dur_plus', 'task a +1d\n', (2, 'E112', 1, 8, True))
bad('dur_decimal', 'task a 1.5d\n', (2, 'E112', 1, 8, True))
bad('dur_space', 'task a 5 d\n', (2, 'E112', 1, 8, True))
bad('dur_upper_D', 'task a 5D\n', (2, 'E112', 1, 8, True))
bad('dur_no_unit', 'task a 5\n', (2, 'E112', 1, 8, True))
bad('dur_arabic_digits', 'task a ٣d\n', (2, 'E112', 1, 8, True))
bad('dur_fullwidth', 'task a ５d\n', (2, 'E112', 1, 8, True))
bad('dur_hours', 'task a 8h\n', (2, 'E112', 1, 8, True))
bad('dur_underscore', 'task a 1_000d\n', (2, 'E112', 1, 8, True))
bad('dur_max_plus1', 'task a 1000000001d\n', (2, 'E113', 1, 8, True))
bad('dur_400_digits', 'task a 1' + '0' * 400 + 'd\n', (2, 'E113', 1, 8, True))
bad('by_too_big', 'task a 1d by 99999999999999999999d\n', (2, 'E113', 1, 14, True))
bad('deadline_too_big', 'deadline 1000000001d\ntask a 1d\n', (2, 'E113', 1, 10, True))
bad('deadline_leading_zero', 'deadline 010d\ntask a 1d\n', (2, 'E112', 1, 10, True))

# ---------------- syntax (E114) ----------------
bad('task_no_dur', 'task a\n', (2, 'E114', 1, 7, False))
bad('task_alone', 'task\n', (2, 'E114', 1, 5, False))
bad('after_empty', 'task a 1d\ntask b 1d after\n', (2, 'E114', 2, 16, False))
bad('after_trailing_comma', 'task a 1d\ntask b 1d after a,\n', (2, 'E114', 2, 18, False))
bad('after_double_comma', 'task a 1d\ntask c 1d\ntask b 1d after a,,c\n', (2, 'E114', 3, 19, False))
bad('after_leading_comma', 'task a 1d\ntask b 1d after ,a\n', (2, 'E114', 2, 17, False))
bad('after_no_comma', 'task a 1d\ntask c 1d\ntask b 1d after a c\n', (2, 'E114', 3, 19, False))
bad('by_before_after', 'task a 1d\ntask b 1d by 5d after a\n', (2, 'E114', 2, 17, False))
bad('by_twice', 'task a 1d by 5d by 6d\n', (2, 'E114', 1, 17, False))
bad('extra_token', 'task a 1d urgent\n', (2, 'E114', 1, 11, False))
bad('after_upper', 'task a 1d\ntask b 1d AFTER a\n', (2, 'E114', 2, 11, False))
bad('by_no_value', 'task a 1d by\n', (2, 'E114', 1, 13, False))
bad('deadline_no_value', 'deadline\ntask a 1d\n', (2, 'E114', 1, 9, False))
bad('deadline_two_values', 'deadline 5d 6d\ntask a 1d\n', (2, 'E114', 1, 13, False))
bad('after_after', 'task a 1d\ntask b 1d after a after a\n', (2, 'E114', 2, 19, False))

# ---------------- U+2028 / NEL are not line endings ----------------
bad('u2028_not_newline', 'task a 1d task b 1d\n', (2, 'E112', 1, 8, True))
bad('nel_not_newline', 'task a 1d\u0085task b 1d\n', (2, 'E112', 1, 8, True))
bad('formfeed_sep', 'task a\x0c1d\n', (2, 'E111', 1, 6, True))

# ---------------- ambiguous E2xx ----------------
bad('dup_task', 'task a 1d\ntask b 2d after a\ntask a 1d\n', (2, 'E201', 3, 6, False))
bad('dup_dep', 'task a 1d\ntask b 1d after a, a\n', (2, 'E202', 2, 20, False))
bad('dup_dep_nospace', 'task a 1d\ntask c 1d\ntask b 1d after a,c,a\n', (2, 'E202', 3, 21, False))
bad('undefined_dep', 'task a 1d\ntask b 1d after a, ghost\n', (2, 'E203', 2, 20, False))
bad('undefined_case', 'task design 1d\ntask build 1d after Design\n', (2, 'E203', 2, 21, False))
bad('case_clash', 'task Build 1d\ntask x 1d after Build\ntask build 2d\n', (2, 'E204', 3, 6, False))
bad('two_deadlines', 'deadline 10d\ntask a 1d\ndeadline 10d\n', (2, 'E205', 3, 1, False))

# ---------------- huge ----------------
L = ['task t%d 0d' % i for i in range(200_001)]
bad('tasks_200001', '\n'.join(L) + '\n', (2, 'E105', 0, 0, False))

hubs = ['h%d' % i for i in range(2000)]
lines = ['task %s 1d' % h for h in hubs]
for i in range(2000):
    lines.append('task c%d 1d after %s' % (i, ','.join(hubs[(i + j) % 2000] for j in range(500))))
lines.append('task extra 1d after h0')   # 2000*500 + 1 = 1 000 001
bad('deps_1000001', '\n'.join(lines) + '\n', (2, 'E106', 0, 0, False))

big = b'task a 1d\n'
filler = b'#' + b'x' * 4094 + b'\n'          # 4096 bytes per line
need = 16 * 1024 * 1024 + 1 - len(big)
body = filler * (need // len(filler))
rem = need - len(body)
body += b'#' + b'y' * (rem - 2) + b'\n'
bad('size_16MiB_plus1', big + body, (2, 'E104', 0, 0, True))

bad('chain_cycle_50000', '\n'.join(['task c0 1d after c49999'] +
                                   ['task c%d 1d after c%d' % (i, i - 1) for i in range(1, 50_000)]) + '\n',
    (1, 'cycle'))

# ---------------- tricky but valid / exit 1 ----------------
bad('self_dep', 'task a 1d after a\n', (1, 'cycle'))
bad('cycle_two', 'task a 1d after b\ntask b 1d after a\ntask c 1d\n', (1, 'cycle'))
bad('cycle_and_deadline', 'deadline 1d\ntask x 5d\ntask a 1d after b\ntask b 1d after a\n', (1, 'cycle'))
bad('cycle_downstream', 'task s 1d\ntask a 1d after s, c\ntask b 1d after a\ntask c 1d after b\ntask z 1d after c\n', (1, 'cycle'))
bad('zero_all', 'task a 0d\ntask b 0d after a\ntask c 0d after b\n', (0, 0))
bad('zero_deadline_zero', 'deadline 0d\ntask m 0d\ntask n 0d after m by 0d\n', (0, 0))
bad('forward_refs', 'task z 3d after y\ntask y 2d after x\ntask x 1d\n', (0, 6))
bad('crlf_mixed', b'task a 2d\r\ntask b 3d after a\ntask c 1d after b\r\n', (0, 6))
bad('tabs_and_comments', 'task\ta\t2d#c\n\t task  b 3d\tafter\ta ,\tc  by 9d  # done\ntask c 4d#x\n', (0, 7))
bad('comment_glued', 'task a 1d after b#b is below\ntask b 1d#!\n', (0, 2))
bad('deadline_met', 'deadline 10d\ntask a 4d\ntask b 6d after a\n', (0, 10))
bad('deadline_missed_by_1', 'deadline 9d\ntask a 4d\ntask b 6d after a\n', (1, 'deadline'))
bad('by_met', 'task a 4d\ntask b 6d after a by 10d\ntask c 20d\n', (0, 20))
bad('by_missed_by_1', 'task a 4d\ntask b 6d after a by 9d\ntask c 20d\n', (1, 'deadline'))
bad('by_tighter_than_deadline', 'deadline 100d\ntask a 5d by 4d\n', (1, 'deadline'))
bad('deadline_tighter_than_by', 'deadline 4d\ntask a 5d by 100d\n', (1, 'deadline'))
bad('deadline_after_tasks', 'task a 5d\ntask b 5d after a\ndeadline 9d\n', (1, 'deadline'))
bad('max_durations_overflow', 'deadline 1000000000d\ntask a 1000000000d\ntask b 1000000000d after a\n', (1, 'deadline'))
bad('max_durations_ok', 'task a 1000000000d\ntask b 1000000000d after a\ntask c 1000000000d after b\n', (0, 3_000_000_000))
bad('no_final_newline', 'task a 1d\ntask b 2d after a', (0, 3))
bad('bom_ok', BOM + b'task a 1d\r\ntask b 1d after a\r\n', (0, 2))
bad('line_4096_multibyte_ok', 'task a 1d #' + 'ž' * (4096 - 11) + '\r\n', (0, 1))
bad('name_64_ok', 'task ' + 'A' * 64 + ' 2d\ntask b 1d after ' + 'A' * 64 + '\n', (0, 3))
bad('name_odd_ok', 'task _ 1d\ntask a-b 1d after _\ntask A_1-x 1d after a-b\n', (0, 3))
bad('diamond_zero_milestone', 'task start 0d\ntask l 3d after start\ntask r 7d after start\ntask end 0d after l,r\n', (0, 7))
bad('keyword_names', 'task deadline 3d\ntask by 1d after deadline\n', (0, 4))
bad('indented_statement', '   task a 1d\n\ttask b 1d after a\n', (0, 2))

chain = ['task c0 1d'] + ['task c%d 1d after c%d' % (i, i - 1) for i in range(1, 50_000)]
bad('chain_50000', '\n'.join(chain) + '\n', (0, 50_000))
bad('chain_50000_reversed', '\n'.join(reversed(chain)) + '\n', (0, 50_000))
bad('tasks_200000_ok', '\n'.join(L[:200_000]) + '\n', (0, 0))
bad('deps_1000000_ok', '\n'.join(lines[:-1]) + '\n', (0, 2))
need = 16 * 1024 * 1024 - len(big)
body = filler * (need // len(filler))
rem = need - len(body)
body += b'#' + b'y' * (rem - 2) + b'\n'
bad('size_16MiB_exact_ok', big + body, (0, 1))

# ---------------- good, realistic ----------------
GOOD = []


def good(short, text):
    GOOD.append((short, text))


good('web_release', """# Web shop release 2.4
deadline 60d
task kickoff 0d
task requirements 5d after kickoff
task ux_research 7d after kickoff
task wireframes 4d after requirements, ux_research
task visual_design 6d after wireframes
task api_spec 3d after requirements
task db_schema 2d after api_spec
task backend_auth 5d after db_schema
task backend_catalog 6d after db_schema
task backend_checkout 8d after backend_auth, backend_catalog
task frontend_shell 4d after visual_design
task frontend_catalog 5d after frontend_shell, api_spec
task frontend_checkout 6d after frontend_catalog, backend_checkout
task payment_gateway 4d after backend_checkout
task integration_test 5d after frontend_checkout, payment_gateway
task perf_test 3d after integration_test
task security_review 4d after integration_test
task docs 3d after frontend_checkout
task go_live 0d after perf_test, security_review, docs by 60d
""")

good('house_build', """# Family house, ground to keys
task permit 30d
task survey 5d
task excavation 6d after permit, survey
task foundations 10d after excavation
task walls_ground 15d after foundations
task walls_first 15d after walls_ground
task roof_truss 7d after walls_first
task roofing 6d after roof_truss
task windows 4d after roofing
task electrics_rough 8d after roofing
task plumbing_rough 8d after roofing
task heating 6d after plumbing_rough
task plaster 12d after electrics_rough, plumbing_rough, heating, windows
task screed 5d after plaster
task drying 21d after screed
task floors 6d after drying
task kitchen 4d after floors
task bathroom_fitout 7d after floors
task painting 6d after floors
task facade 10d after windows
task landscaping 8d after facade
task inspection 2d after kitchen, bathroom_fitout, painting, landscaping
task keys 0d after inspection
""")

good('conference', """# Regional dev conference
deadline 120d
task venue_shortlist 7d
task budget 3d
task venue_contract 10d after venue_shortlist, budget
task cfp_open 30d after venue_contract
task speaker_selection 7d after cfp_open
task schedule 3d after speaker_selection
task sponsors 45d after budget
task website 10d after venue_contract
task tickets_on_sale 0d after website by 30d
task marketing 40d after tickets_on_sale
task catering 5d after venue_contract
task av_setup 2d after schedule, catering
task swag 14d after sponsors
task volunteers 10d after schedule
task dry_run 1d after av_setup, volunteers, swag
task event 2d after dry_run, marketing
""")

good('mobile_app_late', """# Mobile app MVP - deadline is too tight on purpose
deadline 45d
task discovery 5d
task design_system 8d after discovery
task screens 10d after design_system
task backend_api 15d after discovery
task push_notifications 4d after backend_api
task ios_build 12d after screens, backend_api
task android_build 12d after screens, backend_api
task qa 6d after ios_build, android_build, push_notifications
task store_review 5d after qa
task launch 0d after store_review
""")

good('data_migration', """# Legacy CRM to new platform
deadline 90d
task inventory 5d
task data_profiling 8d after inventory
task mapping 10d after data_profiling
task target_schema 6d after inventory
task etl_dev 15d after mapping, target_schema
task test_env 4d after target_schema
task trial_load_1 3d after etl_dev, test_env
task fix_round_1 5d after trial_load_1
task trial_load_2 3d after fix_round_1
task user_acceptance 7d after trial_load_2
task freeze 0d after user_acceptance
task final_load 2d after freeze
task cutover 1d after final_load by 80d
task hypercare 10d after cutover
""")

good('thesis_late', """# Master thesis, hand-in is fixed
deadline 150d
task topic 10d
task literature 30d after topic
task method 15d after literature
task ethics_approval 20d after method
task data_collection 40d after ethics_approval
task analysis 25d after data_collection
task writing_intro 10d after literature
task writing_results 15d after analysis
task supervisor_review 10d after writing_results, writing_intro
task revisions 7d after supervisor_review
task hand_in 0d after revisions
""")

good('kitchen_reno', """deadline 40d
task measure 1d
task design 3d after measure
task order_cabinets 15d after design   # long lead time
task order_appliances 10d after design
task demolition 2d after measure
task electrics 3d after demolition
task plumbing 2d after demolition
task walls 3d after electrics, plumbing
task tiling 3d after walls
task cabinets_install 3d after order_cabinets, tiling
task worktop_template 1d after cabinets_install
task worktop_make 7d after worktop_template
task worktop_fit 1d after worktop_make
task appliances_install 1d after worktop_fit, order_appliances
task cleanup 1d after appliances_install
""")

good('product_launch_late', """# Hardware gadget launch; the trade show date cannot move
deadline 180d
task market_research 20d
task industrial_design 30d after market_research
task electronics 45d after market_research
task firmware 50d after electronics
task prototype_1 15d after industrial_design, electronics
task user_tests 20d after prototype_1
task prototype_2 15d after user_tests, firmware
task certification 40d after prototype_2
task tooling 35d after prototype_2
task packaging 20d after industrial_design
task pilot_run 10d after tooling, certification, packaging
task trade_show 3d after pilot_run by 200d
""")

good('ci_pipeline', """# Platform team: new CI pipeline
deadline 30d
task inventory_jobs 2d
task pick_runner 1d
task runner_infra 4d after pick_runner
task secrets_vault 3d after runner_infra
task build_templates 5d after inventory_jobs, runner_infra
task cache_layer 3d after build_templates
task test_sharding 4d after build_templates
task artifact_store 2d after runner_infra
task deploy_stage 3d after artifact_store, secrets_vault
task migrate_team_a 2d after cache_layer, test_sharding, deploy_stage
task migrate_team_b 2d after migrate_team_a
task migrate_team_c 2d after migrate_team_a
task decommission_old 1d after migrate_team_b, migrate_team_c
task retro 0d after decommission_old
""")


def big_good():
    out = ['# Game studio vertical slice, 60 tasks', 'deadline 180d']
    areas = ['art', 'code', 'audio', 'design', 'qa']
    out.append('task pitch 5d')
    out.append('task greenlight 0d after pitch')
    prev = {}
    durs = [3, 5, 8, 4, 6, 2, 7, 5, 3, 4, 6]
    k = 0
    for a in areas:
        prev[a] = 'greenlight'
        for step in range(11):
            nm = '%s_m%d' % (a, step + 1)
            deps = [prev[a]]
            if a == 'qa' and step >= 1:
                deps.append('code_m%d' % step)
            if a == 'audio' and step == 5:
                deps.append('design_m4')
            out.append('task %s %dd after %s' % (nm, durs[(step + k) % len(durs)], ', '.join(deps)))
            prev[a] = nm
        k += 2
    out.append('task integration 10d after art_m11, code_m11, audio_m11, design_m11')
    out.append('task polish 8d after integration, qa_m11')
    out.append('task cert_build 3d after polish by 175d')
    return '\n'.join(out) + '\n'


good('game_slice_60', big_good())

for i, (short, text) in enumerate(GOOD, 1):
    add(f'good_{i:02d}_{short}.plan', text, None)

if __name__ == '__main__':
    hand = {}
    for name, data, exp in CASES:
        with open(os.path.join(HERE, name), 'wb') as f:
            f.write(data)
        hand[name] = exp
    with open(os.path.join(HERE, 'hand_expected.json'), 'w', encoding='utf-8') as f:
        json.dump(hand, f, indent=1)
    print(len([c for c in CASES if c[0].startswith('bad_')]), 'bad,', len(GOOD), 'good')
