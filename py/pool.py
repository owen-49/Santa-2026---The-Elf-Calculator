"""Merge every valid public program into a per-puzzle best set.

Scans all CSVs under data/ (excluding known non-program files), treats any CSV
with an id-like column and a program-like column as a program source, verifies
each program with py/verify.py, and keeps the shortest valid program per puzzle.

Outputs:
  best_solutions/merged_best.csv   (id,program) sorted by id
  best_solutions/merge_report.csv  per-source stats
  best_solutions/merge_summary.json
"""
from __future__ import annotations

import csv
import glob
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
from verify import verify_program  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
OUT = os.path.join(ROOT, "best_solutions")

ID_COLS = ("id", "puzzle_id", "puzzle", "puzzleid")
PROG_COLS = ("program", "instructions", "program_json")


def load_puzzles():
    pz = {}
    with open(os.path.join(ROOT, "puzzles.csv"), newline="") as f:
        for r in csv.DictReader(f):
            pz[r["id"]] = {
                "starting_values": json.loads(r["starting_values"]),
                "targets": json.loads(r["targets"]),
                "value_limit": int(r["value_limit"]),
            }
    return pz


def find_col(fieldnames, candidates):
    low = {f.lower().strip(): f for f in fieldnames}
    for c in candidates:
        if c in low:
            return low[c]
    return None


def main():
    t0 = time.time()
    puzzles = load_puzzles()
    best = {}  # id -> (len, program, source)
    report = []
    files = sorted(glob.glob(os.path.join(DATA, "**", "*.csv"), recursive=True))
    for path in files:
        rel = os.path.relpath(path, ROOT)
        try:
            with open(path, newline="") as f:
                sample = f.read(4096)
                f.seek(0)
                if "," not in sample:
                    continue
                rd = csv.DictReader(f)
                fields = rd.fieldnames or []
                idc = find_col(fields, ID_COLS)
                pc = find_col(fields, PROG_COLS)
                if not idc or not pc:
                    continue
                n_ok = n_bad = n_new = 0
                for r in rd:
                    pid = (r.get(idc) or "").strip()
                    if pid not in puzzles:
                        continue
                    raw = r.get(pc)
                    if not raw:
                        continue
                    try:
                        prog = json.loads(raw)
                        if not isinstance(prog, list) or not prog:
                            continue
                    except Exception:
                        n_bad += 1
                        continue
                    ok, info = verify_program(
                        puzzles[pid]["starting_values"],
                        puzzles[pid]["targets"],
                        puzzles[pid]["value_limit"],
                        prog,
                    )
                    if not ok:
                        n_bad += 1
                        continue
                    n_ok += 1
                    L = len(prog)
                    cur = best.get(pid)
                    if cur is None or L < cur[0]:
                        if cur is not None:
                            n_new += 1
                        best[pid] = (L, prog, rel)
                if n_ok or n_bad:
                    report.append({"file": rel, "valid": n_ok, "invalid": n_bad,
                                   "improved": n_new, "t": round(time.time() - t0, 1)})
        except Exception as e:
            report.append({"file": rel, "error": str(e)[:100]})

    os.makedirs(OUT, exist_ok=True)
    total = sum(v[0] for v in best.values())
    with open(os.path.join(OUT, "merged_best.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "program"])
        for pid in sorted(best):
            w.writerow([pid, json.dumps(best[pid][1], separators=(",", ":"))])
    with open(os.path.join(OUT, "merge_report.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["file", "valid", "invalid", "improved", "t", "error"])
        w.writeheader()
        for r in report:
            w.writerow(r)
    with open(os.path.join(OUT, "merge_summary.json"), "w") as f:
        json.dump({"total": total, "n": len(best), "best_source_counts": __import__("collections").Counter(v[2] for v in best.values()), "elapsed": time.time() - t0}, f, indent=1, default=str)
    print(f"merged {len(best)} puzzles, total={total}, elapsed={time.time()-t0:.1f}s")
    for r in sorted(report, key=lambda r: -r.get("valid", 0))[:25]:
        print(" ", r)


if __name__ == "__main__":
    main()
