"""Deterministic baseline constructor (Layer 2).

Builds a valid program for a puzzle from scratch:
  1. make 1 (a/a) when needed;
  2. for each target, try a one-op derivation from the current value pool;
  3. else a two-op derivation through one fresh intermediate;
  4. else fall back to the binary method (double + add bits).
The generated sequence is then scheduled into 48 registers with a linear-scan
allocator (last-use eviction) and replayed with the exact referee.

This is a safety-net baseline; the scored pipeline uses the merged public pool,
which is far shorter.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from verify import verify_program, load_puzzles  # noqa: E402

NREG = 48


def build_ops(starts, targets, limit):
    """Return (values, ops) where ops[k] = (op, src_val1, src_val2, value)."""
    pool = list(dict.fromkeys(starts))
    pool_set = set(pool)
    ops = []

    def have(v):
        return v in pool_set

    def add_value(v, op, a, b):
        if v in pool_set:
            return
        pool.append(v)
        pool_set.add(v)
        ops.append((op, a, b, v))

    # ensure 1 exists if a target needs it or for the binary fallback
    need_one = any(t == 1 for t in targets)
    if need_one and not have(1):
        s = starts[0]
        add_value(1, "/", s, s)

    def binary_build(t):
        # assumes 1 in pool; build t by repeated doubling and addition
        if not have(1):
            s = starts[0]
            add_value(1, "/", s, s)
        # express t in binary, build from the top
        bits = bin(t)[2:]
        cur = 1
        for ch in bits[1:]:
            add_value(cur * 2, "+", cur, cur)
            cur = cur * 2
            if ch == "1":
                if not have(1):
                    add_value(1, "/", starts[0], starts[0])
                add_value(cur + 1, "+", cur, 1)
                cur = cur + 1

    def one_op(v):
        for a in pool:
            if v > a and (v - a) in pool_set:
                return ("+", a, v - a)
            if a > v and (a - v) in pool_set:
                return ("-", a, a - v)
            if a and v % a == 0 and (v // a) in pool_set:
                return ("*", a, v // a)
            if v and a % v == 0 and (a // v) in pool_set:
                return ("/", a, a // v)
        return None

    def two_op(v):
        # v = h op z, h = x op y, all from pool except h
        for z in pool:
            cands = []
            if v > z:
                cands.append(("+", v - z))       # v = h + z
            if v + z <= limit:
                cands.append(("-", v + z))       # v = h - z
            if z > v:
                cands.append(("-r", z - v))      # v = z - h
            if z and v % z == 0:
                cands.append(("*", v // z))      # v = h * z
            if v * z <= limit:
                cands.append(("/", v * z))       # v = h / z
            if v and z % v == 0:
                cands.append(("/r", z // v))     # v = z / h
            for kind, h in cands:
                if h <= 0 or h > limit or h in pool_set or h == v:
                    continue
                one = one_op(h)
                if one:
                    return (kind, z, h, one)
        return None

    for t in targets:
        if have(t):
            continue
        d = one_op(t)
        if d:
            add_value(t, *d)
            continue
        d2 = two_op(t)
        if d2:
            kind, z, h, one = d2
            add_value(h, *one)
            if kind == "+":
                add_value(t, "+", h, z)
            elif kind == "-":
                add_value(t, "-", h, z)
            elif kind == "-r":
                add_value(t, "-", z, h)
            elif kind == "*":
                add_value(t, "*", h, z)
            elif kind == "/":
                add_value(t, "/", h, z)
            elif kind == "/r":
                add_value(t, "/", z, h)
            continue
        binary_build(t)
    return pool, ops


def schedule(starts, ops, limit):
    """Linear-scan register allocation over the op sequence; returns ins list."""
    values = list(starts)
    for (_, _, _, v) in ops:
        values.append(v)
    # position of each value: starts at index i, op values after
    val_pos = {}
    for i, s in enumerate(starts):
        val_pos.setdefault(s, i)
    for k, (_, _, _, v) in enumerate(ops):
        val_pos.setdefault(v, len(starts) + k)
    # last use per value: max consumer position, or its own position
    last = dict(val_pos)
    for k, (_, a, b, v) in enumerate(ops):
        pos = len(starts) + k
        for x in (a, b):
            last[x] = max(last.get(x, pos), pos)
    reg_of = {}
    reg_val = [None] * NREG
    free = list(range(len(starts), NREG))
    for i, s in enumerate(starts):
        if s not in reg_of:
            reg_of[s] = i
            reg_val[i] = s
    ins = []
    for k, (op, a, b, v) in enumerate(ops):
        pos = len(starts) + k
        ra, rb = reg_of.get(a), reg_of.get(b)
        if ra is None or rb is None:
            return None
        dest = None
        for r in free:
            dest = r
            break
        if dest is None:
            for r in range(NREG):
                held = reg_val[r]
                if held is not None and last.get(held, -1) <= pos and r not in (ra, rb):
                    dest = r
                    break
        if dest is None:
            # allow clobbering a dead source
            for r in (ra, rb):
                held = reg_val[r]
                if held is not None and last.get(held, -1) <= pos:
                    dest = r
                    break
        if dest is None:
            return None
        if dest in free:
            free.remove(dest)
        ins.append([op, ra, rb, dest])
        reg_val[dest] = v
        reg_of[v] = dest
        for src in (a, b):
            r = reg_of.get(src)
            if r is not None and last.get(src, -1) == pos and reg_val[r] == src and r != dest:
                reg_val[r] = None
                reg_of[src] = None
                free.append(r)
    return ins


def solve(p):
    starts, targets, limit = p["starting_values"], p["targets"], p["value_limit"]
    _, ops = build_ops(starts, targets, limit)
    ins = schedule(starts, ops, limit)
    return ins


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--puzzles", default="puzzles.csv")
    ap.add_argument("--out", default="best_solutions/constructed_baseline.csv")
    args = ap.parse_args()
    puzzles = load_puzzles(args.puzzles)
    rows = []
    total = 0
    for pid, p in puzzles.items():
        ins = solve(p)
        if ins is None:
            print("schedule failed", pid)
            continue
        ok, info = verify_program(p["starting_values"], p["targets"], p["value_limit"], ins)
        if not ok:
            print("invalid", pid, info["error"])
            continue
        rows.append((pid, ins))
        total += len(ins)
    with open(args.out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "program"])
        for pid, ins in rows:
            w.writerow([pid, json.dumps([[o, a, b, d] for o, a, b, d in ins], separators=(",", ":"))])
    print(f"constructed {len(rows)} puzzles, total {total}")


if __name__ == "__main__":
    main()
