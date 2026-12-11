"""Merge program pools per puzzle, verify everything, and build submission.csv.

Usage:
  python3 -I py/merge_final.py --out best_solutions/current_best.csv \
      --extra best_solutions/campaign_out.csv [more...]

Every candidate program is re-verified with the exact referee.  The shortest
valid program per puzzle wins.  The output is a drop-in submission file.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from verify import load_puzzles, verify_program  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_prog_csv(path):
    out = {}
    if not os.path.exists(path):
        return out
    with open(path, newline="") as f:
        rd = csv.DictReader(f)
        if "program" not in (rd.fieldnames or []):
            return out
        for r in rd:
            pid = r.get("id") or r.get("puzzle_id")
            if not pid:
                continue
            try:
                out[pid] = json.loads(r["program"])
            except Exception:
                pass
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "best_solutions", "current_best.csv"))
    ap.add_argument("--extra", nargs="*", default=[])
    ap.add_argument("--base", default=os.path.join(ROOT, "best_solutions", "merged_best.csv"))
    args = ap.parse_args()

    puzzles = load_puzzles(os.path.join(ROOT, "puzzles.csv"))
    best = load_prog_csv(args.base)
    sources = [("base", args.base)]
    for p in args.extra:
        prog = load_prog_csv(p)
        gained = 0
        for pid, pr in prog.items():
            if pid not in puzzles:
                continue
            cur = best.get(pid)
            if cur is None or len(pr) < len(cur):
                ok, _ = verify_program(puzzles[pid]["starting_values"], puzzles[pid]["targets"],
                                       puzzles[pid]["value_limit"], pr)
                if ok:
                    best[pid] = pr
                    gained += 1
        print(f"{p}: {len(prog)} rows, {gained} improved")
        sources.append((os.path.basename(p), p))

    missing = set(puzzles) - set(best)
    total = 0
    bad = []
    rows = []
    for pid in sorted(best):
        prog = best[pid]
        ok, info = verify_program(puzzles[pid]["starting_values"], puzzles[pid]["targets"],
                                  puzzles[pid]["value_limit"], prog)
        if not ok:
            bad.append((pid, info.get("error")))
            continue
        total += len(prog)
        rows.append((pid, prog))
    with open(args.out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "program"])
        for pid, prog in rows:
            w.writerow([pid, json.dumps(prog, separators=(",", ":"))])
    print(f"wrote {args.out}: {len(rows)} puzzles, total={total}, invalid={len(bad)}, missing={len(missing)}")
    for pid, err in bad[:5]:
        print("  INVALID", pid, err)
    if missing:
        print("  missing:", sorted(missing)[:5])


if __name__ == "__main__":
    main()
