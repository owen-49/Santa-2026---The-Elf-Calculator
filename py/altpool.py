"""Collect all valid programs per puzzle from every public CSV.

Output: best_solutions/alt_pool.jsonl with one JSON object per line:
  {"id": ..., "program": [[op,i,j,d], ...], "source": "<file>"}
Programs are de-duplicated by their canonical JSON string and re-verified.
"""
from __future__ import annotations

import csv
import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from verify import load_puzzles, verify_program  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
OUT = os.path.join(ROOT, "best_solutions", "alt_pool.jsonl")


def find_col(fields, names):
    low = {f.lower(): f for f in fields}
    for n in names:
        if n in low:
            return low[n]
    return None


def main():
    puzzles = load_puzzles(os.path.join(ROOT, "puzzles.csv"))
    seen = {}  # id -> set of canonical program strings
    n_out = 0
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w") as out:
        for path in sorted(glob.glob(os.path.join(DATA, "**", "*.csv"), recursive=True)):
            try:
                with open(path, newline="") as f:
                    rd = csv.DictReader(f)
                    fields = rd.fieldnames or []
                    idc = find_col(fields, ["id", "puzzle_id"])
                    pc = find_col(fields, ["program"])
                    if not idc or not pc:
                        continue
                    for r in rd:
                        pid = (r.get(idc) or "").strip()
                        if pid not in puzzles:
                            continue
                        try:
                            prog = json.loads(r[pc])
                        except Exception:
                            continue
                        if not isinstance(prog, list) or not prog:
                            continue
                        canon = json.dumps(prog, separators=(",", ":"))
                        s = seen.setdefault(pid, set())
                        if canon in s:
                            continue
                        ok, _ = verify_program(
                            puzzles[pid]["starting_values"],
                            puzzles[pid]["targets"],
                            puzzles[pid]["value_limit"],
                            prog,
                        )
                        if not ok:
                            continue
                        s.add(canon)
                        out.write(json.dumps({"id": pid, "program": prog,
                                              "source": os.path.relpath(path, ROOT)}) + "\n")
                        n_out += 1
            except Exception:
                continue
    print(f"wrote {n_out} alternative programs for {len(seen)} puzzles to {OUT}")


if __name__ == "__main__":
    main()
