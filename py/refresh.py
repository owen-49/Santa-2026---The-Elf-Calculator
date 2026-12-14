#!/usr/bin/env python3
"""Periodic public-pool refresh: download -> merge -> verify -> update submission.

Designed for cron.  Downloads the public datasets (failures fall back to the
cached copies), re-merges the shortest valid program per puzzle, merges the
current submission and every campaign output, replays the exact referee, and
only replaces submission.csv when the total strictly improves.

Usage:
    python3 -I py/refresh.py                 # download + merge + verify
    python3 -I py/refresh.py --no-download   # use cached data only
    python3 -I py/refresh.py --force         # ignore a recent lock

Cron example (every 6 hours):
    0 */6 * * * cd "/path/to/Santa 2026 - The Elf Calculator" && \
        /usr/bin/python3 -I py/refresh.py >> logs/cron.log 2>&1
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from verify import load_puzzles, verify_program  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
BEST = ROOT / "best_solutions" / "merged_best.csv"
SUB = ROOT / "submission.csv"
HIST = ROOT / "best_solutions" / "refresh_history.jsonl"
LOGDIR = ROOT / "logs"
LOCK = ROOT / "best_solutions" / ".refresh.lock"
BACKUP = ROOT / "best_solutions" / "backups"

DATASETS = [
    "ishankarnick/santa-2026-frontier-programs",
    "zhurunda/santa-2026-verified-frontier-programs",
    "georgymamarin/santa-2026-two-program-lineages",
    "alexchilton/santa-2026-rudolph-programs",
    "goodpjw2008/santa-2026-dag-lns-programs",
    "sefacicek46/santa-2026-hyperwalk-programs-127988",
    "raunakdey07/santa-2026-solver",
    "rosswade/santa-2026-elf-calculator-proved",
    "konbu17/santa-2026-elf-calculator-programs",
    "kmmvs/santa-2026-improver-programs",
    "sefacicek46/santa-2026-verified-excess0-lineages-pool",
    "evgendvorkin/santa-2026-arithmetic-program-atlas",
    "pablodiegoo/santa-2026-puzzle-structure-atlas",
    "boruikang/santa-2026-leaderboard-and-baseline-intel",
]


def log(msg: str):
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] {msg}"
    print(line, flush=True)
    LOGDIR.mkdir(exist_ok=True)
    with open(LOGDIR / "refresh.log", "a") as f:
        f.write(line + "\n")


def kaggle_cmd(args):
    """Find the kaggle CLI: PATH first, then next to the interpreter, then ~/.local/bin,
    finally fall back to `python -m kaggle` (kaggle >= 2.x)."""
    exe = shutil.which("kaggle")
    if not exe:
        for cand in (Path(sys.executable).with_name("kaggle"),
                     Path.home() / ".local" / "bin" / "kaggle"):
            try:
                if cand.exists():
                    exe = str(cand)
                    break
            except OSError:
                pass
    if exe:
        return [exe] + args
    return [sys.executable, "-m", "kaggle"] + args


def download_all():
    ok = fail = 0
    for slug in DATASETS:
        dest = DATA / slug.replace("/", "_")
        dest.mkdir(parents=True, exist_ok=True)
        cmd = kaggle_cmd(["datasets", "download", "-d", slug, "-p", str(dest), "--unzip", "-q"])
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode == 0:
            ok += 1
        else:
            fail += 1
            log(f"  download FAIL {slug}: {(r.stderr or r.stdout).strip()[-160:]}")
    log(f"downloads: {ok} ok, {fail} failed (cached data still used)")


def load_progs(path):
    out = {}
    try:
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
    except Exception:
        pass
    return out


def total_of(path):
    progs = load_progs(path)
    return sum(len(v) for v in progs.values()), len(progs)


def verify_file(path, puzzles):
    rows = list(csv.DictReader(open(path, newline="")))
    seen = set()
    errors = []
    total = 0
    for r in rows:
        pid = r.get("id")
        if pid in seen:
            errors.append((pid, "duplicate"))
            continue
        seen.add(pid)
        if pid not in puzzles:
            errors.append((pid, "unknown"))
            continue
        try:
            prog = json.loads(r["program"])
        except Exception:
            errors.append((pid, "json"))
            continue
        total += len(prog)
        ok, info = verify_program(puzzles[pid]["starting_values"], puzzles[pid]["targets"],
                                  puzzles[pid]["value_limit"], prog)
        if not ok:
            errors.append((pid, info.get("error")))
    missing = set(puzzles) - seen
    return total, len(rows), errors, missing


def acquire_lock(force: bool) -> bool:
    if LOCK.exists() and not force:
        age = time.time() - LOCK.stat().st_mtime
        if age < 6 * 3600:
            log(f"lock exists (age {age/60:.0f} min); another refresh is running. Use --force to override.")
            return False
    LOCK.parent.mkdir(exist_ok=True)
    LOCK.write_text(str(os.getpid()))
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-download", action="store_true")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    LOGDIR.mkdir(exist_ok=True)
    if not acquire_lock(args.force):
        return 0
    try:
        t0 = time.time()
        log("=== refresh start ===")

        if not args.no_download:
            download_all()
        else:
            log("download skipped (--no-download)")

        # 1. re-merge the public pool from data/
        r = subprocess.run([sys.executable, "-I", str(ROOT / "py" / "pool.py")],
                           capture_output=True, text=True, cwd=str(ROOT))
        if r.returncode != 0:
            log("pool.py FAILED: " + (r.stderr or r.stdout)[-300:])
            return 1
        pool_total, pool_n = total_of(BEST)
        log(f"public pool: {pool_n} puzzles, {pool_total} instructions")

        # 2. merge pool + current submission + every campaign output
        puzzles = load_puzzles(ROOT / "puzzles.csv")
        extras = []
        if SUB.exists():
            extras.append(str(SUB))
        for p in sorted(glob.glob(str(ROOT / "best_solutions" / "*.csv"))):
            name = os.path.basename(p)
            if name in ("merged_best.csv", "merge_report.csv"):
                continue
            if name.startswith("refresh_history"):
                continue
            extras.append(p)
        tmp = Path(tempfile.mkdtemp(prefix="elfrefresh_")) / "merged.csv"
        cmd = [sys.executable, "-I", str(ROOT / "py" / "merge_final.py"),
               "--out", str(tmp)] + (["--extra"] + extras if extras else [])
        r = subprocess.run(cmd, capture_output=True, text=True, cwd=str(ROOT))
        if r.returncode != 0 or not tmp.exists():
            log("merge_final FAILED: " + (r.stderr or r.stdout)[-300:])
            return 1

        new_total, n_rows, errors, missing = verify_file(tmp, puzzles)
        log(f"candidate: rows={n_rows} total={new_total} errors={len(errors)} missing={len(missing)}")
        if errors or missing or n_rows != len(puzzles):
            log("candidate REJECTED (invalid). First errors: " + str(errors[:5]))
            return 1

        prev_total, prev_n = total_of(SUB) if SUB.exists() else (10**9, 0)
        improved = new_total < prev_total
        changed = 0
        if improved:
            old = load_progs(SUB) if SUB.exists() else {}
            new = load_progs(tmp)
            changed = sum(1 for pid in new if pid not in old or len(new[pid]) < len(old[pid]))
            BACKUP.mkdir(parents=True, exist_ok=True)
            if SUB.exists():
                shutil.copy2(SUB, BACKUP / f"submission_{prev_total}.csv")
            shutil.copy2(tmp, SUB)
            log(f"UPDATED submission.csv: {prev_total} -> {new_total} "
                f"({changed} puzzles improved, -{prev_total - new_total})")
        else:
            log(f"no improvement (candidate {new_total} >= current {prev_total}); submission unchanged")

        # 3. history + LB snapshot
        lb = {}
        snaps = glob.glob(str(DATA / "**" / "frontier_analysis_snapshot.json"), recursive=True)
        if snaps:
            try:
                lb = json.load(open(snaps[0])).get("kpis", {})
            except Exception:
                pass
        rec = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "pool_total": pool_total,
            "candidate_total": new_total,
            "prev_submission": prev_total,
            "improved": improved,
            "changed": changed,
            "top1": lb.get("top1_score"),
            "top100": lb.get("top100_score"),
            "silver": lb.get("silver_cutoff_score"),
            "bronze": lb.get("bronze_cutoff_score"),
            "elapsed_s": round(time.time() - t0, 1),
        }
        with open(HIST, "a") as f:
            f.write(json.dumps(rec) + "\n")
        log(f"=== refresh done in {rec['elapsed_s']}s ===")
        return 0
    finally:
        try:
            LOCK.unlink()
        except OSError:
            pass


if __name__ == "__main__":
    sys.exit(main())
