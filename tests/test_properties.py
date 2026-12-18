"""Seeded random plans checked against methods that share no code with the
solver:

- brute force for up to 7 tasks: every path of the graph is enumerated
  (iteratively), giving the longest path into every task; a cycle is found
  by transitive closure;
- for medium plans (up to 300 tasks), longest paths by repeated relaxation
  (Bellman-Ford style) instead of a topological order;
- every answer, feasible or not, is checked by tests/verifier.py, so every
  infeasible proof is shown to be a real cycle or a real chain;
- reordering and reformatting lines gives the same answer; renaming tasks
  gives the same answer up to the renaming;
- random byte mutations of valid plans never produce a traceback or an
  answer outside the contract.
"""

import json
import random
import string
import unittest

from tests.helpers import ERROR_LINE, solve_bytes
from tests.verifier import limit_of, verify

SEEDS = range(400)


# ------------------------------------------------------------ plan generator

def random_name(rng, used_folded):
    while True:
        first = rng.choice(string.ascii_letters + "_")
        rest = "".join(rng.choice(string.ascii_letters + string.digits + "_-")
                       for _ in range(rng.randint(0, 6)))
        name = first + rest
        if name.lower() not in used_folded:
            used_folded.add(name.lower())
            return name


def random_graph(rng, n, acyclic, limits=True):
    used = set()
    names = [random_name(rng, used) for _ in range(n)]
    tasks = {}
    for i, name in enumerate(names):
        pool = names[:i] if acyclic else names
        k = rng.randint(0, min(3, len(pool)))
        deps = rng.sample(pool, k)
        by = rng.randint(0, 25) if limits and rng.random() < 0.25 else None
        tasks[name] = (rng.randint(0, 9), by, deps)
    deadline = rng.randint(0, 40) if limits and rng.random() < 0.3 else None
    return {"tasks": tasks, "deadline": deadline}


def render(graph, rng=None):
    """Plan text for a graph; with rng, lines are shuffled and reformatted."""
    lines = []
    for name, (dur, by, deps) in graph["tasks"].items():
        sep = (lambda: rng.choice([" ", "\t", "  ", " \t"])) if rng else (lambda: " ")
        line = "task" + sep() + name + sep() + "%dd" % dur
        if deps:
            comma = (lambda: rng.choice([",", ", ", " ,", "\t,\t"])) if rng else (lambda: ", ")
            line += sep() + "after" + sep() + deps[0]
            for d in deps[1:]:
                line += comma() + d
        if by is not None:
            line += sep() + "by" + sep() + "%dd" % by
        if rng and rng.random() < 0.3:
            line = rng.choice(["", " ", "\t"]) + line + rng.choice(["", " # note", "#x"])
        lines.append(line)
    if graph["deadline"] is not None:
        lines.append("deadline %dd" % graph["deadline"])
    if rng:
        rng.shuffle(lines)
        if rng.random() < 0.3:
            lines.insert(rng.randint(0, len(lines)), "# comment")
        eol = rng.choice(["\n", "\r\n"])
        return eol.join(lines) + rng.choice(["", eol])
    return "\n".join(lines) + "\n"


# --------------------------------------------------------- reference methods

def has_cycle(graph):
    """Transitive closure: is any task reachable from itself?"""
    tasks = graph["tasks"]
    reach = {t: set(deps) for t, (_, _, deps) in tasks.items()}
    changed = True
    while changed:
        changed = False
        for t in tasks:
            extra = set()
            for u in reach[t]:
                extra |= reach[u]
            if not extra <= reach[t]:
                reach[t] |= extra
                changed = True
    return any(t in reach[t] for t in tasks)


def all_paths_longest(graph):
    """Brute force: the longest path (sum of durations) ending at each task,
    by enumerating every path with an explicit stack. Only for DAGs."""
    tasks = graph["tasks"]
    best = {}
    for end in tasks:
        longest = 0
        stack = [(end, tasks[end][0])]
        while stack:
            t, total = stack.pop()
            longest = max(longest, total)
            for d in tasks[t][2]:
                stack.append((d, total + tasks[d][0]))
        best[end] = longest
    return best


def relaxation_longest(graph):
    """Longest path into each task by repeated relaxation. Only for DAGs."""
    tasks = graph["tasks"]
    end = {t: tasks[t][0] for t in tasks}
    for _ in range(len(tasks)):
        changed = False
        for t, (dur, _, deps) in tasks.items():
            for d in deps:
                if end[d] + dur > end[t]:
                    end[t] = end[d] + dur
                    changed = True
        if not changed:
            break
    return end


def expected_status(graph, longest_fn):
    if has_cycle(graph):
        return "cycle", None
    longest = longest_fn(graph)
    for t in graph["tasks"]:
        lim = limit_of(graph, t)
        if lim is not None and longest[t] > lim:
            return "deadline", longest
    return "feasible", longest


# --------------------------------------------------------------------- tests

class AgainstBruteForce(unittest.TestCase):
    def compare(self, graph, longest_fn, rng=None):
        text = render(graph, rng)
        r = solve_bytes(text)
        self.assertNotEqual(r.code, 2, r.err)
        ans = r.answer
        verify(graph, ans)
        kind, longest = expected_status(graph, longest_fn)
        if kind == "feasible":
            self.assertEqual(r.code, 0)
            self.assertEqual(ans["makespan"], max(longest.values()))
            for t, (dur, _, _) in graph["tasks"].items():
                self.assertEqual(ans["schedule"][t], [longest[t] - dur, longest[t]])
        else:
            self.assertEqual(r.code, 1)
            self.assertEqual(ans["reason"], kind)
        return ans

    def test_small_dags_brute_force(self):
        counts = {"feasible": 0, "deadline": 0}
        for seed in SEEDS:
            rng = random.Random(seed)
            graph = random_graph(rng, rng.randint(1, 7), acyclic=True)
            with self.subTest(seed=seed):
                ans = self.compare(graph, all_paths_longest)
                counts[ans.get("reason", "feasible")] += 1
        # the generator really produces both kinds
        self.assertGreater(counts["feasible"], 50)
        self.assertGreater(counts["deadline"], 50)

    def test_small_graphs_with_cycles(self):
        cycles = 0
        for seed in SEEDS:
            rng = random.Random(10_000 + seed)
            graph = random_graph(rng, rng.randint(1, 7), acyclic=False)
            with self.subTest(seed=seed):
                ans = self.compare(graph, all_paths_longest)
                cycles += ans.get("reason") == "cycle"
        self.assertGreater(cycles, 100)

    def test_medium_dags_relaxation(self):
        for seed in range(30):
            rng = random.Random(20_000 + seed)
            graph = random_graph(rng, rng.randint(20, 300), acyclic=True, limits=False)
            with self.subTest(seed=seed):
                self.compare(graph, relaxation_longest, rng)

    def test_medium_graphs_with_one_back_edge(self):
        for seed in range(30):
            rng = random.Random(30_000 + seed)
            graph = random_graph(rng, rng.randint(20, 200), acyclic=True, limits=False)
            names = list(graph["tasks"])
            # close a cycle: an early task now waits for a later one that
            # (directly or not) may depend on it
            a, b = sorted(rng.sample(range(len(names)), 2))
            graph["tasks"][names[a]][2].append(names[b])
            if names[b] in graph["tasks"][names[a]][2][:-1]:
                continue
            with self.subTest(seed=seed):
                self.compare(graph, relaxation_longest, rng)


class Invariance(unittest.TestCase):
    def test_reordering_and_reformatting_lines(self):
        for seed in range(200):
            rng = random.Random(40_000 + seed)
            graph = random_graph(rng, rng.randint(1, 12), acyclic=rng.random() < 0.7)
            base = solve_bytes(render(graph))
            with self.subTest(seed=seed):
                for _ in range(3):
                    other = solve_bytes(render(graph, rng))
                    self.assertEqual(other.code, base.code)
                    self.assertEqual(other.answer, base.answer)   # dicts: key order aside

    def test_renaming_tasks(self):
        for seed in range(200):
            rng = random.Random(50_000 + seed)
            graph = random_graph(rng, rng.randint(1, 12), acyclic=rng.random() < 0.7)
            used = set()
            new = {t: random_name(rng, used) for t in graph["tasks"]}
            renamed = {"deadline": graph["deadline"],
                       "tasks": {new[t]: (d, by, [new[x] for x in deps])
                                 for t, (d, by, deps) in graph["tasks"].items()}}
            a = solve_bytes(render(graph))
            b = solve_bytes(render(renamed))
            with self.subTest(seed=seed):
                self.assertEqual(a.code, b.code)
                verify(renamed, b.answer)
                x, y = a.answer, b.answer
                self.assertEqual(x.get("reason"), y.get("reason"))
                if x["status"] == "feasible":
                    self.assertEqual(x["makespan"], y["makespan"])
                    self.assertEqual({new[t]: s for t, s in x["schedule"].items()},
                                     y["schedule"])
                elif x["reason"] == "deadline":
                    # the worst miss is the same size (the task may differ on a tie)
                    self.assertEqual(x["length"] - x["limit"], y["length"] - y["limit"])


class HostileMutations(unittest.TestCase):
    """Random byte edits of valid plans: the answer is always inside the
    contract (exit 0/1 with a JSON answer, or exit 2 with one SPEC-shaped
    error line), never a traceback."""

    NASTY = [b"\x00", b"\r", b"\n", b"\xef\xbb\xbf", b"\xff", b"\xc3", b",", b"#", b" ",
             b"\t", b"after", b"by", b"task", b"0", b"9", b"d", b"\xe2\x80\xae", b"-"]

    def test_mutations(self):
        for seed in range(600):
            rng = random.Random(60_000 + seed)
            graph = random_graph(rng, rng.randint(1, 6), acyclic=rng.random() < 0.6)
            data = bytearray(render(graph, rng).encode("utf-8"))
            for _ in range(rng.randint(1, 4)):
                at = rng.randint(0, len(data))
                op = rng.random()
                if op < 0.4:
                    data[at:at] = rng.choice(self.NASTY)
                elif op < 0.7:
                    del data[at:at + rng.randint(1, 3)]
                else:
                    data[at:at + 1] = bytes([rng.randrange(256)])
            r = solve_bytes(bytes(data))
            with self.subTest(seed=seed, data=bytes(data)):
                self.assertNotIn("Traceback", r.err)
                self.assertIn(r.code, (0, 1, 2))
                if r.code == 2:
                    self.assertEqual(r.out, b"")
                    self.assertRegex(r.err.splitlines()[0], ERROR_LINE)
                    self.assertNotEqual(r.error[0], "E900")
                else:
                    ans = json.loads(r.out.decode("utf-8"))
                    self.assertEqual(ans["status"], "feasible" if r.code == 0 else "infeasible")
                    self.assertEqual(r.err, "")


if __name__ == "__main__":
    unittest.main()
