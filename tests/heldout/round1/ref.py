"""Independent reference for dagproof `solve`, written from SPEC.md v1 only.

Usage: python ref.py <plan>   -> prints JSON {"exit":..,...}
Readings where SPEC is unclear are listed in SPEC_QUESTIONS.md.
"""
import json
import re
import sys
from collections import deque

MAXSIZE = 16 * 1024 * 1024
MAXLINE = 4096
MAXTASKS = 200_000
MAXDEPS = 1_000_000
MAXDUR = 1_000_000_000
NAME_RE = re.compile(r'[A-Za-z_][A-Za-z0-9_-]*\Z')
DUR_RE = re.compile(r'(0|[1-9][0-9]*)d\Z')
TOK_RE = re.compile(r'[^ \t]+')


class PlanError(Exception):
    def __init__(self, code, line, col):
        super().__init__(code)
        self.code, self.line, self.col = code, line, col


def err(code, line=0, col=0):
    raise PlanError(code, line, col)


def check_name(tok, line, col):
    if len(tok) > 64 or not NAME_RE.match(tok) or not tok.isascii():
        err('E111', line, col)
    return tok


def check_dur(tok, line, col):
    if not tok.isascii() or not DUR_RE.match(tok):
        err('E112', line, col)
    v = int(tok[:-1])
    if v > MAXDUR:
        err('E113', line, col)
    return v


def decode(data):
    if len(data) > MAXSIZE:
        err('E104')
    try:
        text = data.decode('utf-8', errors='strict')
    except UnicodeDecodeError as e:
        prefix = data[:e.start]
        ln = prefix.count(b'\n') + 1
        last = prefix.rfind(b'\n')
        part = prefix[last + 1:]
        if ln == 1 and part.startswith(b'\xef\xbb\xbf'):
            part = part[3:]
        col = len(part.decode('utf-8', errors='replace')) + 1
        err('E100', ln, col)
    if text.startswith('﻿'):
        text = text[1:]
    return text


def split_lines(text):
    # only LF / CRLF are line endings; everything else stays in the line
    raw = text.split('\n')
    lines = []
    for i, l in enumerate(raw):
        ln = i + 1
        if l.endswith('\r') and i < len(raw) - 1:
            l = l[:-1]
        lines.append(l)
        for ch, code in (('\x00', 'E101'), ('\r', 'E102'), ('﻿', 'E107')):
            p = l.find(ch)
            if p >= 0:
                err(code, ln, p + 1)
        if len(l) > MAXLINE:
            err('E103', ln, MAXLINE + 1)
    return lines


def parse(lines):
    tasks = {}       # name -> (dur, by, deps list, line, col)
    order = []
    deadline = None
    ndeps = 0
    lower_seen = {}
    for i, full in enumerate(lines):
        ln = i + 1
        h = full.find('#')
        line = full if h < 0 else full[:h]
        toks = [(m.group(), m.start() + 1) for m in TOK_RE.finditer(line)]
        if not toks:
            continue
        eol = len(line.rstrip(' \t')) + 1
        kw, kc = toks[0]
        if kw == 'deadline':
            if len(toks) < 2:
                err('E114', ln, eol)
            v = check_dur(toks[1][0], ln, toks[1][1])
            if len(toks) > 2:
                err('E114', ln, toks[2][1])
            if deadline is not None:
                err('E205', ln, kc)
            deadline = v
            continue
        if kw != 'task':
            err('E110', ln, kc)
        if len(toks) < 2:
            err('E114', ln, eol)
        name = check_name(toks[1][0], ln, toks[1][1])
        if len(toks) < 3:
            err('E114', ln, eol)
        dur = check_dur(toks[2][0], ln, toks[2][1])
        rest = toks[3:]
        deps, by = [], None
        k = 0
        if k < len(rest) and rest[k][0] == 'after':
            k += 1
            # collect list tokens up to 'by' or end, split on commas with positions
            items = []  # (text, col) ; ',' as separators
            while k < len(rest) and rest[k][0] != 'by':
                t, c = rest[k]
                parts = t.split(',')
                pos = c
                for j, p in enumerate(parts):
                    if p:
                        items.append(('N', p, pos))
                    pos += len(p)
                    if j < len(parts) - 1:
                        items.append((',', ',', pos))
                        pos += 1
                k += 1
            if not items:
                err('E114', ln, rest[k][1] if k < len(rest) else eol)
            expect_name = True
            for typ, t, c in items:
                if expect_name:
                    if typ != 'N':
                        err('E114', ln, c)       # empty item
                    deps.append((check_name(t, ln, c), c))
                    expect_name = False
                else:
                    if typ != ',':
                        err('E114', ln, c)       # two names without comma
                    expect_name = True
            if expect_name:
                err('E114', ln, items[-1][2])    # trailing comma
        if k < len(rest) and rest[k][0] == 'by':
            if k + 1 >= len(rest):
                err('E114', ln, eol)
            by = check_dur(rest[k + 1][0], ln, rest[k + 1][1])
            k += 2
        if k < len(rest):
            err('E114', ln, rest[k][1])          # extra token (incl. after after by)
        seen = set()
        for d, c in deps:
            if d in seen:
                err('E202', ln, c)
            seen.add(d)
        ndeps += len(deps)
        if name in tasks:
            err('E201', ln, toks[1][1])
        lo = name.lower()
        if lo in lower_seen:
            err('E204', ln, toks[1][1])
        lower_seen[lo] = name
        tasks[name] = (dur, by, deps, ln)
        order.append(name)
    if len(tasks) > MAXTASKS:
        err('E105')
    if ndeps > MAXDEPS:
        err('E106')
    if not tasks:
        err('E120')
    # E203: first unresolved reference in file order
    for n in order:
        dur, by, deps, ln = tasks[n]
        for d, c in deps:
            if d not in tasks:
                err('E203', ln, c)
    return tasks, order, deadline


def solve(tasks, order, deadline):
    succ = {n: [] for n in order}
    indeg = {n: 0 for n in order}
    for n in order:
        for d, _ in tasks[n][2]:
            succ[d].append(n)
            indeg[n] += 1
    q = deque(n for n in order if indeg[n] == 0)
    topo = []
    while q:
        n = q.popleft()
        topo.append(n)
        for s in succ[n]:
            indeg[s] -= 1
            if indeg[s] == 0:
                q.append(s)
    if len(topo) < len(order):
        return {'exit': 1, 'reason': 'cycle'}
    end = {}
    for n in topo:
        dur, by, deps, _ = tasks[n]
        st = max((end[d] for d, _ in deps), default=0)
        end[n] = st + dur
    for n in topo:
        lim = [x for x in (tasks[n][1], deadline) if x is not None]
        if lim and end[n] > min(lim):
            return {'exit': 1, 'reason': 'deadline'}
    return {'exit': 0, 'makespan': max(end.values(), default=0)}


def run(data):
    try:
        text = decode(data)
        lines = split_lines(text)
        tasks, order, deadline = parse(lines)
        return solve(tasks, order, deadline)
    except PlanError as e:
        return {'exit': 2, 'code': e.code, 'line': e.line, 'col': e.col}


if __name__ == '__main__':
    with open(sys.argv[1], 'rb') as f:
        print(json.dumps(run(f.read())))
