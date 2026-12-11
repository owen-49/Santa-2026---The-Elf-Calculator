"""Run a community engine over all puzzles in parallel and merge verified gains.

Engines supported:
  hyperwalk  --time S [--seed-sets FILE]   (reads pfmt on stdin, emits R blocks)
  mega_lns   TRIALS WIDTH DELTA COUNT SEED (reads pfmt, emits V lines)

The script splits the puzzle list into chunks, runs one process per chunk,
parses improved programs, validates them with py/verify.py, and writes a
merged (id,program) CSV plus a report.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import subprocess
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from verify import verify_program, load_puzzles  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_programs(path):
    out = {}
    for r in csv.DictReader(open(path, newline="")):
        out[r["id"]] = json.loads(r["program"])
    return out


def emit_pfmt(puzzles, progs, ids, path):
    with open(path, "w") as out:
        for pid in ids:
            p = puzzles[pid]
            prog = progs[pid]
            out.write(f"P {pid} {len(p['starting_values'])} " + " ".join(map(str, p["starting_values"])) + "\n")
            out.write(f"{len(p['targets'])} " + " ".join(map(str, p["targets"])) + "\n")
            out.write(f"{p['value_limit']} 48 {len(prog)}\n")
            for ins in prog:
                out.write(f"{ins[0]} {ins[1]} {ins[2]} {ins[3]}\n")


def parse_R(text):
    """Parse R blocks into {id: program}."""
    out = {}
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        parts = lines[i].split()
        if len(parts) >= 4 and parts[0] == "R":
            pid = parts[1]
            new_len = int(parts[3])
            prog = []
            for k in range(new_len):
                i += 1
                q = lines[i].split()
                prog.append([q[0], int(q[1]), int(q[2]), int(q[3])])
            out[pid] = prog
        i += 1
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", default="hyperwalk")
    ap.add_argument("--bin", default=os.path.join(ROOT, "bin", "hyperwalk"))
    ap.add_argument("--time", type=float, default=10.0)
    ap.add_argument("--jobs", type=int, default=12)
    ap.add_argument("--seed-sets", default="")
    ap.add_argument("--mega-args", default="16 16 2 4 7")
    ap.add_argument("--engine-args", default="")
    ap.add_argument("--base", default=os.path.join(ROOT, "best_solutions", "merged_best.csv"))
    ap.add_argument("--out", default=os.path.join(ROOT, "best_solutions", "campaign_out.csv"))
    ap.add_argument("--ids", default="")
    ap.add_argument("--tag", default="run")
    args = ap.parse_args()

    puzzles = load_puzzles(os.path.join(ROOT, "puzzles.csv"))
    base = load_programs(args.base)
    ids = [i for i in puzzles if i in base]
    if args.ids:
        want = {x.strip() for x in open(args.ids) if x.strip()}
        ids = [i for i in ids if i in want]
    chunks = [ids[i::args.jobs] for i in range(args.jobs)]
    tmpdir = tempfile.mkdtemp(prefix=f"elfcamp_{args.tag}_")
    results = {}
    lock = threading.Lock()
    failed = []

    def work(ci):
        ids_c = chunks[ci]
        if not ids_c:
            return
        pf = os.path.join(tmpdir, f"chunk{ci}.pfmt")
        emit_pfmt(puzzles, base, ids_c, pf)
        cmd = [args.bin]
        if args.engine == "hyperwalk":
            cmd += ["--time", str(args.time)]
            if args.seed_sets:
                cmd += ["--seed-sets", args.seed_sets]
            if args.engine_args:
                cmd += args.engine_args.split()
        elif args.engine in ("triwalk", "rb_wrs"):
            cmd += ["--time", str(args.time)]
            if args.engine_args:
                cmd += args.engine_args.split()
        else:
            cmd += args.mega_args.split()
        t0 = time.time()
        with open(pf) as fin:
            pr = subprocess.run(cmd, stdin=fin, capture_output=True, text=True)
        dt = time.time() - t0
        if pr.returncode != 0:
            failed.append((ci, pr.returncode, pr.stderr[-500:]))
            return
        got = parse_R(pr.stdout) if args.engine in ("hyperwalk", "triwalk", "rb_wrs") else {}
        # mega_lns: pass V lines through
        if args.engine == "mega_lns":
            with lock:
                results.setdefault("__V__", []).append(pr.stdout)
            return
        with lock:
            results.update(got)
        print(f"[chunk {ci}] {len(ids_c)} puzzles, {len(got)} improved, {dt:.0f}s", flush=True)

    threads = [threading.Thread(target=work, args=(i,)) for i in range(args.jobs)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    if args.engine not in ("hyperwalk", "triwalk", "rb_wrs"):
        with open(args.out, "w") as f:
            for chunk in results.get("__V__", []):
                f.write(chunk)
        print(f"wrote mega value sets to {args.out}")
        return

    # validate improvements and merge
    rows = []
    total_gain = 0
    bad = 0
    for pid, prog in results.items():
        if pid not in puzzles:
            continue
        if len(prog) >= len(base[pid]):
            continue
        ok, info = verify_program(puzzles[pid]["starting_values"], puzzles[pid]["targets"],
                                  puzzles[pid]["value_limit"], prog)
        if not ok:
            bad += 1
            print("INVALID", pid, info.get("error"))
            continue
        rows.append((pid, prog, len(base[pid]), len(prog)))
        total_gain += len(base[pid]) - len(prog)
    with open(args.out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "program", "old_len", "new_len"])
        for pid, prog, a, b in sorted(rows):
            w.writerow([pid, json.dumps(prog, separators=(",", ":")), a, b])
    print(f"verified improvements: {len(rows)} puzzles, total gain {total_gain}, invalid {bad}")
    if failed:
        print("failed chunks:", failed[:3])


if __name__ == "__main__":
    main()
