"""Exact probe of cross-program helper import.

For a puzzle, try importing one helper value from an alternative program
(together with its cone) and closing all targets it enables, then prune and
measure the real cost change.  Reports only exact improvements.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from collections import defaultdict
sys.setrecursionlimit(20000)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from verify import load_puzzles  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def dag_of(p, prog):
    regs = [None] * 48
    regnode = [None] * 48
    nodes = []
    for i, v in enumerate(p["starting_values"]):
        regs[i] = v
        regnode[i] = len(nodes)
        nodes.append({"v": v, "op": "S", "a": None, "b": None})
    for ins in prog:
        op, i, j, d = ins
        a, b = regs[i], regs[j]
        r = {"+": a + b, "-": a - b, "*": a * b, "/": a // b}[op]
        regs[d] = r
        nodes.append({"v": r, "op": op, "a": regnode[i], "b": regnode[j]})
        regnode[d] = len(nodes) - 1
    return nodes


def model(nodes):
    byval = {}
    for k, n in enumerate(nodes):
        byval.setdefault(n["v"], k)
    return byval


def cone_nodes(nodes, byval, h):
    """Indices of nodes in h's backward cone (starts excluded)."""
    seen = set()
    stack = [byval[h]]
    while stack:
        k = stack.pop()
        if k in seen:
            continue
        seen.add(k)
        n = nodes[k]
        if n["op"] == "S":
            continue
        stack.append(n["a"])
        stack.append(n["b"])
    return seen


def prune_cost(nodes, byval, tset):
    need = set()
    stack = [byval[t] for t in tset if t in byval]
    while stack:
        k = stack.pop()
        if k in need:
            continue
        need.add(k)
        n = nodes[k]
        if n["op"] == "S":
            continue
        stack.append(n["a"])
        stack.append(n["b"])
    return sum(1 for k in need if nodes[k]["op"] != "S"), need


def try_import(p, nodes0, alt_nodes, h, benefits):
    """Apply helper cone import + target closings, return new cost or None."""
    byval = model(nodes0)
    nodes = [dict(n) for n in nodes0]
    # import cone of h from alt (recursively), reusing values already present
    alt_byval = model(alt_nodes)
    added = {}

    visiting = set()

    def import_val(v):
        if v in byval:
            return True
        if v in added:
            return True
        if v in visiting:
            return False
        ai = alt_byval.get(v)
        if ai is None:
            return False
        n = alt_nodes[ai]
        if n["op"] == "S":
            return False
        visiting.add(v)
        ok = True
        if not import_val(alt_nodes[n["a"]]["v"]):
            ok = False
        elif not import_val(alt_nodes[n["b"]]["v"]):
            ok = False
        visiting.discard(v)
        if not ok:
            return False
        k = len(nodes)
        nodes.append({"v": v, "op": n["op"], "a": byval[alt_nodes[n["a"]]["v"]],
                      "b": byval[alt_nodes[n["b"]]["v"]]})
        byval[v] = k
        added[v] = k
        return True

    if not import_val(h):
        return None
    # close targets that are enabled by h
    for (t, op, z, side) in benefits:
        if t not in byval:
            continue
        zi = byval.get(z)
        if zi is None:
            continue  # z must be in the pool (it is by construction)
        if byval.get(t) == byval.get(z):
            return None
        ti = byval[t]
        # rewrite the node that produces t
        if side == "h_left":
            nodes[ti] = {"v": t, "op": op, "a": byval[h], "b": zi}
        else:
            nodes[ti] = {"v": t, "op": op, "a": zi, "b": byval[h]}
    # cycle check: rewritten targets must not feed their own cones
    tset = set(p["targets"])
    for t in tset:
        if t not in byval:
            return None
    # detect cycles via DFS on the (possibly rewritten) graph
    state = {}

    def dfs(k):
        s = state.get(k, 0)
        if s == 1:
            return False
        if s == 2:
            return True
        state[k] = 1
        n = nodes[k]
        if n["op"] != "S":
            if not dfs(n["a"]) or not dfs(n["b"]):
                return False
        state[k] = 2
        return True

    for t in tset:
        if not dfs(byval[t]):
            return None
    cost, _ = prune_cost(nodes, byval, tset)
    return cost


def try_import2(p, nodes0, alt_nodes, h1, h2, t, op, side):
    byval = model(nodes0)
    nodes = [dict(n) for n in nodes0]
    alt_byval = model(alt_nodes)
    added = {}

    def import_val(v, visiting=None):
        if visiting is None:
            visiting = set()
        if v in byval:
            return True
        if v in added:
            return True
        if v in visiting:
            return False
        ai = alt_byval.get(v)
        if ai is None:
            return False
        n = alt_nodes[ai]
        if n["op"] == "S":
            return False
        visiting.add(v)
        ok = import_val(alt_nodes[n["a"]]["v"], visiting) and import_val(alt_nodes[n["b"]]["v"], visiting)
        visiting.discard(v)
        if not ok:
            return False
        k = len(nodes)
        nodes.append({"v": v, "op": n["op"], "a": byval[alt_nodes[n["a"]]["v"]],
                      "b": byval[alt_nodes[n["b"]]["v"]]})
        byval[v] = k
        added[v] = k
        return True

    if not import_val(h1) or not import_val(h2):
        return None
    if t not in byval:
        return None
    ti = byval[t]
    nodes[ti] = {"v": t, "op": op, "a": byval[h1], "b": byval[h2]}
    tset = set(p["targets"])
    state = {}

    def dfs(k):
        s = state.get(k, 0)
        if s == 1:
            return False
        if s == 2:
            return True
        state[k] = 1
        n = nodes[k]
        if n["op"] != "S":
            if not dfs(n["a"]) or not dfs(n["b"]):
                return False
        state[k] = 2
        return True

    for tt in tset:
        if tt not in byval or not dfs(byval[tt]):
            return None
    cost, _ = prune_cost(nodes, byval, tset)
    return cost


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", required=True)
    ap.add_argument("--limit", type=int, default=5)
    ap.add_argument("--budget", type=int, default=40)
    args = ap.parse_args()
    puzzles = load_puzzles(os.path.join(ROOT, "puzzles.csv"))
    cur = {}
    for r in csv.DictReader(open(os.path.join(ROOT, "best_solutions", "merged_best.csv"), newline="")):
        cur[r["id"]] = json.loads(r["program"])
    alts = defaultdict(list)
    for line in open(os.path.join(ROOT, "best_solutions", "alt_pool.jsonl")):
        o = json.loads(line)
        alts[o["id"]].append(o["program"])
    ids = [x.strip() for x in open(args.ids) if x.strip()][: args.limit]
    for pid in ids:
        p = puzzles[pid]
        tset = set(p["targets"])
        nodes0 = dag_of(p, cur[pid])
        byval0 = model(nodes0)
        base_cost, _ = prune_cost(nodes0, byval0, tset)
        v0 = set(byval0)
        best = None
        for ai, prog in enumerate(alts[pid]):
            alt_nodes = dag_of(p, prog)
            alt_byval = model(alt_nodes)
            # per-helper benefit list
            benefits = defaultdict(list)
            for t in tset:
                for h in alt_byval:
                    if h in v0 or h == t:
                        continue
                    found = None
                    if t > h:
                        z = t - h
                        if z in v0 and z != t:
                            found = ("+", z, "h_left")
                    if not found and h > t:
                        z = h - t
                        if z in v0 and z != t:
                            found = ("-", z, "h_left")
                    if not found and h and t % h == 0:
                        z = t // h
                        if z in v0 and z != t:
                            found = ("*", z, "h_left")
                    if not found and t and h % t == 0:
                        z = h // t
                        if z in v0 and z != t:
                            found = ("/", z, "h_left")
                    if not found:
                        z = t + h
                        if z in v0 and z != t:
                            found = ("-", z, "h_right")   # z - h = t
                    if not found and t * h > 0:
                        z = t * h
                        if z in v0 and z != t:
                            found = ("/", z, "h_right")   # z / h = t
                    if found:
                        benefits[h].append((t, found[0], found[1], found[2]))
            for h, blist in benefits.items():
                if len(blist) < 1:
                    continue
                cost = try_import(p, nodes0, alt_nodes, h, blist)
                if cost is None:
                    continue
                gain = base_cost - cost
                if gain > 0 and (best is None or gain > best[0]):
                    best = (gain, h, len(blist), ai, cost)
            # two imported helpers: t = h1 op h2, both from this alternative
            for t in tset:
                for h1 in alt_byval:
                    if h1 in v0 or h1 == t:
                        continue
                    pairs = []
                    if t > h1:
                        pairs.append(("+", t - h1, "h_left"))     # t = h1 + h2
                    if h1 > t:
                        pairs.append(("-", h1 - t, "h_left"))     # t = h1 - h2
                    if h1 and t % h1 == 0:
                        pairs.append(("*", t // h1, "h_left"))    # t = h1 * h2
                    if t and h1 % t == 0:
                        pairs.append(("/", h1 // t, "h_left"))    # t = h1 / h2
                    for op, h2, side in pairs:
                        if h2 == t or h2 == h1 or h2 in v0 or h2 not in alt_byval:
                            continue
                        cost = try_import2(p, nodes0, alt_nodes, h1, h2, t, op, side)
                        if cost is None:
                            continue
                        gain = base_cost - cost
                        if gain > 0 and (best is None or gain > best[0]):
                            best = (gain, (h1, h2), 1, ai, cost)
        if best:
            print(f"{pid}: base={base_cost} EXACT GAIN {best[0]} (h={best[1]}, targets={best[2]}, alt#{best[3]}, cost={best[4]})")
        else:
            print(f"{pid}: base={base_cost} no exact gain")


if __name__ == "__main__":
    main()
