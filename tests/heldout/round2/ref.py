"""Reference for dagproof held-out set 2. Written from SPEC.md only.

python ref.py solve <plan>          -> prints answer JSON, exit 0/1/2/3
python ref.py check <plan> <answer> -> exit 0/1/2/3
Library use: parse_bytes(), solve(), check().
"""
import json
import re
import sys

sys.set_int_max_str_digits(0)

NAME_RE = re.compile(r'[A-Za-z_][A-Za-z0-9_-]*\Z')
DUR_RE = re.compile(r'(0|[1-9][0-9]*)d\Z')
DIGITS_D_RE = re.compile(r'[0-9]+d\Z')
TOK_RE = re.compile(r',|[^ \t,]+')
MAXDUR = 1_000_000_000


class PlanError(Exception):
    def __init__(self, code, line, col, msg=''):
        super().__init__(f'{line}:{col}: {code} {msg}')
        self.code, self.line, self.col = code, line, col


class Plan:
    def __init__(self):
        self.order = []        # task names in definition order
        self.dur = {}
        self.after = {}        # name -> list of predecessor names
        self.by = {}
        self.deadline = None

    def limit(self, t):
        vals = [v for v in (self.by.get(t), self.deadline) if v is not None]
        return min(vals) if vals else None


def _dur(tok, line):
    text, col = tok
    if not DUR_RE.match(text):
        raise PlanError('E112', line, col, 'invalid duration')
    v = int(text[:-1])
    if v > MAXDUR:
        raise PlanError('E113', line, col, 'duration too large')
    return v


def parse_bytes(data):
    if len(data) > 16 * 1024 * 1024:
        raise PlanError('E104', 0, 0)
    if data.startswith(b'\xef\xbb\xbf'):
        data = data[3:]
    raw_lines = data.split(b'\n')
    stmts = []  # (lineno, kind, payload)
    for ln, raw in enumerate(raw_lines, 1):
        if raw.endswith(b'\r'):
            raw = raw[:-1]
        # text errors (simplified: this set does not attack the format)
        if b'\x00' in raw:
            raise PlanError('E101', ln, raw.index(b'\x00') + 1)
        if b'\r' in raw:
            raise PlanError('E102', ln, len(raw[:raw.index(b'\r')].decode('utf-8', 'replace')) + 1)
        try:
            s = raw.decode('utf-8')
        except UnicodeDecodeError as e:
            raise PlanError('E100', ln, len(raw[:e.start].decode('utf-8', 'replace')) + 1)
        if '﻿' in s:
            raise PlanError('E107', ln, s.index('﻿') + 1)
        if len(s) > 4096:
            raise PlanError('E103', ln, 4097)
        body = s.split('#', 1)[0]
        toks = [(m.group(0), m.start() + 1) for m in TOK_RE.finditer(body)]
        if not toks:
            continue
        stripped = body.rstrip(' \t')
        end_col = len(stripped) + 1

        def need(i, toks=toks, ln=ln, end_col=end_col):
            if i >= len(toks):
                raise PlanError('E114', ln, end_col, 'missing token')
            return toks[i]

        kw = toks[0][0]
        if kw == 'deadline':
            d = _dur(need(1), ln)
            if len(toks) > 2:
                raise PlanError('E114', ln, toks[2][1], 'extra token')
            stmts.append((ln, 'deadline', d))
        elif kw == 'task':
            nt = need(1)
            if nt[0] == ',' or not NAME_RE.match(nt[0]) or len(nt[0]) > 64:
                raise PlanError('E111', ln, nt[1], 'invalid name')
            d = _dur(need(2), ln)
            i = 3
            deps = []
            by = None
            if i < len(toks) and toks[i][0] == 'after':
                i += 1
                while True:
                    t = need(i)
                    if t[0] == ',':
                        raise PlanError('E114', ln, t[1], 'empty item')
                    if not NAME_RE.match(t[0]) or len(t[0]) > 64:
                        raise PlanError('E111', ln, t[1], 'invalid name')
                    deps.append(t)
                    i += 1
                    if i < len(toks) and toks[i][0] == ',':
                        i += 1
                        continue
                    break
            if i < len(toks) and toks[i][0] == 'by':
                by = _dur(need(i + 1), ln)
                i += 2
            if i < len(toks):
                raise PlanError('E114', ln, toks[i][1], 'extra token')
            stmts.append((ln, 'task', (nt, d, deps, by)))
        else:
            raise PlanError('E110', ln, toks[0][1], 'unknown statement')
    ntasks = sum(1 for s in stmts if s[1] == 'task')
    ndeps = sum(len(s[2][2]) for s in stmts if s[1] == 'task')
    if ntasks > 200_000:
        raise PlanError('E105', 0, 0)
    if ndeps > 1_000_000:
        raise PlanError('E106', 0, 0)
    if ntasks == 0:
        raise PlanError('E120', 0, 0)
    errs = []
    p = Plan()
    lower = {}
    seen_deadline = False
    for ln, kind, pay in stmts:
        if kind == 'deadline':
            if seen_deadline:
                errs.append((ln, 1, 'E205'))
            else:
                seen_deadline = True
                p.deadline = pay
            continue
        (name, ncol), d, deps, by = pay
        if name in p.dur:
            errs.append((ln, ncol, 'E201'))
            continue
        if name.lower() in lower and lower[name.lower()] != name:
            errs.append((ln, ncol, 'E204'))
        lower.setdefault(name.lower(), name)
        p.order.append(name)
        p.dur[name] = d
        p.by[name] = by
        p.after[name] = []
        seenl = set()
        for dn, dc in deps:
            if dn in seenl:
                errs.append((ln, dc, 'E202'))
            seenl.add(dn)
            p.after[name].append(dn)
    for ln, kind, pay in stmts:
        if kind != 'task':
            continue
        for dn, dc in pay[2]:
            if dn not in p.dur:
                errs.append((ln, dc, 'E203'))
    if errs:
        ln, col, code = min(errs)
        raise PlanError(code, ln, col)
    for t in p.order:
        p.after[t] = list(dict.fromkeys(p.after[t]))
    return p


def solve(p):
    succ = {t: [] for t in p.order}
    indeg = {t: 0 for t in p.order}
    for t in p.order:
        for a in p.after[t]:
            succ[a].append(t)
            indeg[t] += 1
    q = [t for t in p.order if indeg[t] == 0]
    topo = []
    while q:
        t = q.pop()
        topo.append(t)
        for s in succ[t]:
            indeg[s] -= 1
            if indeg[s] == 0:
                q.append(s)
    if len(topo) < len(p.order):
        rem = {t for t in p.order if indeg[t] > 0}
        cur = next(t for t in p.order if t in rem)
        pos = {}
        walk = []
        while cur not in pos:
            pos[cur] = len(walk)
            walk.append(cur)
            cur = next(a for a in p.after[cur] if a in rem)
        cyc = walk[pos[cur]:]
        cyc.reverse()
        return 1, {'dagproof': 1, 'status': 'infeasible', 'reason': 'cycle', 'cycle': cyc}
    end = {}
    pred = {}
    for t in topo:
        st = 0
        pr = None
        for a in p.after[t]:
            if end[a] > st or pr is None and end[a] >= st:
                st, pr = end[a], a
        end[t] = st + p.dur[t]
        pred[t] = pr

    def chain(t):
        c = []
        while t is not None:
            c.append(t)
            t = pred[t]
        return c[::-1]

    for t in p.order:
        lim = p.limit(t)
        if lim is not None and end[t] > lim:
            return 1, {'dagproof': 1, 'status': 'infeasible', 'reason': 'deadline', 'task': t,
                       'limit': lim, 'chain': chain(t), 'length': end[t]}
    ms = max(end.values())
    last = max(p.order, key=lambda t: end[t])
    return 0, {'dagproof': 1, 'status': 'feasible', 'makespan': ms,
               'schedule': {t: [end[t] - p.dur[t], end[t]] for t in p.order},
               'critical_path': chain(last)}


# ---------------- check ----------------

class Bad(Exception):
    pass


class JsonFloat:
    def __init__(self, s):
        self.s = s


def _no_const(s):
    raise ValueError('not JSON: ' + s)


class Dup(Exception):
    pass


def _pairs(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise Dup(k)
        d[k] = v
    return d


def is_int(x):
    return type(x) is int


def check_answer(p, ans):
    """Raise Bad(reason) if invalid."""
    if not isinstance(ans, dict):
        raise Bad('answer is not an object')
    if not is_int(ans.get('dagproof')) or ans['dagproof'] != 1:
        raise Bad('dagproof must be integer 1')
    st = ans.get('status')
    if st == 'feasible':
        sch = ans.get('schedule')
        if not isinstance(sch, dict):
            raise Bad('schedule')
        if set(sch) != set(p.dur):
            raise Bad('schedule keys')
        for t, v in sch.items():
            if not isinstance(v, list) or len(v) != 2 or not all(is_int(x) for x in v):
                raise Bad('entry ' + t)
            if v[0] < 0 or v[1] < 0 or v[1] != v[0] + p.dur[t]:
                raise Bad('entry ' + t)
        for t in p.order:
            for a in p.after[t]:
                if sch[t][0] < sch[a][1]:
                    raise Bad('order ' + a + ' ' + t)
            lim = p.limit(t)
            if lim is not None and sch[t][1] > lim:
                raise Bad('limit ' + t)
        ms = ans.get('makespan')
        if not is_int(ms) or ms != max(v[1] for v in sch.values()):
            raise Bad('makespan')
        cp = ans.get('critical_path')
        _chain(p, cp)
        if sum(p.dur[t] for t in cp) != ms:
            raise Bad('critical path sum')
    elif st == 'infeasible':
        r = ans.get('reason')
        if r == 'cycle':
            c = ans.get('cycle')
            if not isinstance(c, list) or not c:
                raise Bad('cycle')
            if not all(isinstance(t, str) and t in p.dur for t in c):
                raise Bad('cycle task')
            if len(set(c)) != len(c):
                raise Bad('cycle repeats')
            for i in range(len(c)):
                if c[i] not in p.after[c[(i + 1) % len(c)]]:
                    raise Bad('cycle edge')
        elif r == 'deadline':
            t = ans.get('task')
            if not isinstance(t, str) or t not in p.dur:
                raise Bad('task')
            lim = p.limit(t)
            if lim is None:
                raise Bad('no limit')
            if not is_int(ans.get('limit')) or ans['limit'] != lim:
                raise Bad('limit')
            ch = ans.get('chain')
            _chain(p, ch)
            if ch[-1] != t:
                raise Bad('chain end')
            ln = ans.get('length')
            if not is_int(ln) or ln != sum(p.dur[x] for x in ch):
                raise Bad('length')
            if not ln > lim:
                raise Bad('length <= limit')
        else:
            raise Bad('reason')
    else:
        raise Bad('status')


def _chain(p, c):
    if not isinstance(c, list) or not c:
        raise Bad('chain empty')
    if not all(isinstance(t, str) and t in p.dur for t in c):
        raise Bad('chain task')
    for i in range(len(c) - 1):
        if c[i] not in p.after[c[i + 1]]:
            raise Bad('chain link')


def check_files(plan_bytes, answer_bytes):
    """Return (exit_code, message)."""
    try:
        p = parse_bytes(plan_bytes)
    except PlanError as e:
        return 2, f'{e.line}:{e.col}: {e.code}'
    if answer_bytes is None:
        return 3, 'answer missing'
    try:
        txt = answer_bytes.decode('utf-8')
        ans = json.loads(txt, parse_float=JsonFloat, parse_constant=_no_const,
                         object_pairs_hook=_pairs)
    except Dup as e:
        return 1, 'duplicate key ' + str(e)
    except (ValueError, UnicodeDecodeError) as e:
        return 3, 'not JSON: ' + str(e)[:80]
    try:
        check_answer(p, ans)
    except Bad as e:
        return 1, str(e)
    return 0, 'ok'


def main(argv):
    if len(argv) >= 2 and argv[0] == 'solve':
        data = open(argv[1], 'rb').read()
        try:
            p = parse_bytes(data)
        except PlanError as e:
            print(f'{argv[1]}:{e.line}:{e.col}: {e.code}', file=sys.stderr)
            return 2
        code, ans = solve(p)
        print(json.dumps(ans))
        return code
    if len(argv) == 3 and argv[0] == 'check':
        try:
            a = open(argv[2], 'rb').read()
        except OSError:
            a = None
        code, msg = check_files(open(argv[1], 'rb').read(), a)
        if code:
            print(msg, file=sys.stderr)
        return code
    print('usage', file=sys.stderr)
    return 3


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
