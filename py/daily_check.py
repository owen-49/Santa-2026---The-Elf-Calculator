#!/usr/bin/env python3
"""Daily health check for the Santa 2026 pipeline.

Checks:
  - submission.csv: rows, total instructions, full exact-referee replay
  - refresh history: improvements in the last 24 h (count, total gain)
  - leaderboard snapshot: top1/top10/gold/top50/top100/silver/bronze and our gaps
  - competition deadline countdown

Usage:
    python3 -I py/daily_check.py             # full check (including replay)
    python3 -I py/daily_check.py --no-verify # fast (skip replay)

Cron example (daily at 09:00 local time):
    0 9 * * * cd "/path/to/project" && python3 -I py/daily_check.py >> logs/daily_cron.log 2>&1
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from verify import load_puzzles, verify_program  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SUB = ROOT / "submission.csv"
HIST = ROOT / "best_solutions" / "refresh_history.jsonl"
LOGDIR = ROOT / "logs"
LOG = LOGDIR / "daily.log"
DEADLINE = datetime(2027, 1, 28, 23, 59, tzinfo=timezone.utc)

LB_KEYS = ["top1_score", "top10_score", "gold_cutoff_score", "top50_score",
           "top100_score", "silver_cutoff_score", "bronze_cutoff_score"]


def load_sub(path):
    rows = []
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            rows.append((r.get("id"), json.loads(r["program"])))
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-verify", action="store_true", help="skip the referee replay")
    ap.add_argument("--days", type=float, default=1.0, help="history window in days")
    args = ap.parse_args()

    now = datetime.now(timezone.utc)
    out = []
    out.append("=" * 64)
    out.append("Santa 2026 daily check  |  %s UTC" % now.strftime("%Y-%m-%d %H:%M"))
    days_left = (DEADLINE - now).total_seconds() / 86400.0
    out.append("days until deadline (2027-01-28): %.1f" % days_left)

    # --- submission ---
    if not SUB.exists():
        out.append("!! submission.csv missing")
    else:
        try:
            rows = load_sub(SUB)
            total = sum(len(p) for _, p in rows)
            out.append("submission: %d rows, %d instructions" % (len(rows), total))
            if not args.no_verify:
                puzzles = load_puzzles(ROOT / "puzzles.csv")
                errors, missing = [], set(puzzles)
                for pid, prog in rows:
                    if pid not in puzzles:
                        errors.append((pid, "unknown id"))
                        continue
                    missing.discard(pid)
                    ok, info = verify_program(puzzles[pid]["starting_values"], puzzles[pid]["targets"],
                                              puzzles[pid]["value_limit"], prog)
                    if not ok:
                        errors.append((pid, info.get("error")))
                status = "OK" if not errors and not missing else "FAIL"
                out.append("referee replay: %s (%d errors, %d missing)" %
                           (status, len(errors), len(missing)))
                if errors:
                    out.append("  first errors: %s" % str(errors[:3]))
        except Exception as e:
            out.append("!! submission read failed: %s" % e)

    # --- refresh history window ---
    if HIST.exists():
        cutoff = now - timedelta(days=args.days)
        n_runs = n_improved = gain = 0
        last = None
        with open(HIST) as f:
            for line in f:
                try:
                    rec = json.loads(line)
                except Exception:
                    continue
                last = rec
                try:
                    ts = datetime.fromisoformat(rec.get("ts", ""))
                    if ts.tzinfo is None:
                        ts = ts.replace(tzinfo=timezone.utc)
                except Exception:
                    continue
                if ts >= cutoff:
                    n_runs += 1
                    if rec.get("improved"):
                        n_improved += 1
                        gain += max(0, int(rec.get("prev_submission", 0)) - int(rec.get("candidate_total", 0)))
        out.append("refresh (last %.0fh): %d runs, %d improved, -%d instructions" %
                   (args.days * 24, n_runs, n_improved, gain))
        if last:
            out.append("last refresh: %s | pool=%s candidate=%s prev=%s improved=%s" % (
                last.get("ts"), last.get("pool_total"), last.get("candidate_total"),
                last.get("prev_submission"), last.get("improved")))
    else:
        out.append("refresh history: none yet")

    # --- leaderboard snapshot ---
    snaps = glob.glob(str(ROOT / "data" / "**" / "frontier_analysis_snapshot.json"), recursive=True)
    lb = {}
    if snaps:
        try:
            data = json.load(open(snaps[0]))
            lb = data.get("kpis", {})
            out.append("LB snapshot: %s" % data.get("generated_utc"))
        except Exception:
            pass
    if lb:
        try:
            ours = sum(len(p) for _, p in load_sub(SUB)) if SUB.exists() else None
        except Exception:
            ours = None
        for k in LB_KEYS:
            v = lb.get(k)
            gap = ""
            if ours is not None and isinstance(v, (int, float)):
                gap = "  | ours %+d" % (int(ours) - int(v))
            out.append("  %-22s %s%s" % (k, v, gap))

    text = "\n".join(out)
    print(text)
    LOGDIR.mkdir(exist_ok=True)
    with open(LOG, "a") as f:
        f.write(text + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
