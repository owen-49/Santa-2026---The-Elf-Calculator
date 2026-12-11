#!/usr/bin/env python3
"""
125,280 SNIPER ENGINE: 10-Core M4 triwalk_turbo (Fixed-Cap + Unbounded Geometric Annealing + V-Chaining)
Laser-focused on the 78 Tier-1 + 100 Tier-2 freshly-changed sweet-spot puzzles where
100% of today's -2 wins and 60%+ of all gains occurred!
"""
import argparse
import concurrent.futures
import csv
import hashlib
import json
import os
import random
import shutil
import subprocess
import sys
import threading
import time

sys.path.insert(0, "/Users/sefa/Desktop/KaggleHub")
import machine

PUZZLES_PATH = "/Users/sefa/Desktop/KaggleHub/puzzles.csv"
SUB_PATH = "/Users/sefa/Desktop/KaggleHub/submission.csv"
BEST_PATH = "/Users/sefa/Desktop/KaggleHub/santa_135000_devam/experiments/target_128000/work/best.csv"
ARCH_PATH = "/Users/sefa/Desktop/KaggleHub/santa_135000_devam/experiments/target_128000/work/v_archive.jsonl"
TRIWALK_BIN = "/tmp/triwalk_turbo"

# Balanced 50/50 portfolio: Proven Fixed-Cap Deep + Unbounded Geometric Annealing (scored_0833 -2 recipe!)
SNIPER_CFGS = [
    ("CAP2_D4", ["--cap", "2", "--T", "0.2", "--rb", "0.85", "--deep", "0.4"]),
    ("GEO_35",  ["--pu0", "0.035", "--pu1", "0.0001", "--cycles", "3", "--rb", "0.85", "--deep", "0.4"]),
    ("CAP1_D4", ["--cap", "1", "--T", "0.2", "--rb", "0.85", "--deep", "0.4"]),
    ("GEO_60",  ["--pu0", "0.06", "--pu1", "0.0002", "--cycles", "4", "--rb", "0.75", "--deep", "0.3"]),
    ("CAP3_D2", ["--cap", "3", "--T", "0.2", "--rb", "0.85", "--deep", "0.2"]),
    ("GEO_20",  ["--pu0", "0.02", "--pu1", "0.00005", "--cycles", "2", "--rb", "0.85", "--deep", "0.4"]),
]


def enc_triwalk(p, prog):
    lines = [
        f"P {p.id} {len(p.seeds)} " + " ".join(map(str, p.seeds)),
        f"{len(p.targets)} " + " ".join(map(str, p.targets)),
        f"{p.limit} {p.slots} {len(prog)}",
    ]
    for op, a, b, d in prog:
        lines.append(f"{op} {a} {b} {d}")
    return "\n".join(lines) + "\n"


def parse_triwalk(stdout, pid):
    lines = [ln.strip() for ln in stdout.splitlines() if ln.strip()]
    i = 0
    while i < len(lines):
        parts = lines[i].split()
        if parts and parts[0] in ("R", "V") and len(parts) >= 4 and parts[1] == pid:
            m = int(parts[3])
            prog = []
            for j in range(1, m + 1):
                op, a, b, d = lines[i + j].split()
                prog.append([op, int(a), int(b), int(d)])
            return parts[0], prog
        i += 1
    return None, None


def mids_hash(p, prog):
    r = list(p.seeds) + [None] * (p.slots - len(p.seeds))
    T = set(p.targets)
    vals = []
    for op, a, b, d in prog:
        x, y = r[a], r[b]
        v = x + y if op == "+" else x - y if op == "-" else x * y if op == "*" else x // y
        r[d] = v
        if v not in T:
            vals.append(v)
    return hash(frozenset(vals))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--secs", type=float, default=45.0)
    ap.add_argument("--jobs", type=int, default=10)
    ap.add_argument("--max-jobs", type=int, default=3000)
    ap.add_argument("--seed", type=int, default=202612019)
    ap.add_argument("--no-write", action="store_true")
    args = ap.parse_args()

    plist = machine.load_puzzles(PUZZLES_PATH)
    pmap = {p.id: p for p in plist}
    progs = machine.load_programs(SUB_PATH)

    tier1 = [ln.split()[0] for ln in open("/tmp/sniper_tier1.txt") if ln.strip()]
    tier2 = [ln.split()[0] for ln in open("/tmp/sniper_tier2.txt") if ln.strip()]
    sniper_set = set(tier1) | set(tier2)

    start_tot = sum(len(progs[p.id]) for p in plist)
    cur_tot = start_tot
    lock = threading.Lock()
    t0 = time.time()

    seen_hashes = {pid: {mids_hash(pmap[pid], progs[pid])} for pid in sniper_set}
    # Load any existing excess=0 lineages for our sniper targets!
    sniper_ex0 = []
    if os.path.exists(ARCH_PATH):
        for ln in open(ARCH_PATH):
            try:
                rec = json.loads(ln)
                pid = rec["k"]
                pr = rec["p"]
                if pid in sniper_set and len(pr) == len(progs[pid]):
                    h = mids_hash(pmap[pid], pr)
                    if h not in seen_hashes[pid]:
                        seen_hashes[pid].add(h)
                        sniper_ex0.append((pid, pr))
            except Exception:
                pass

    # Dynamic priority queue: (prio, tag, pid, seed_prog, cfg_idx)
    queue = []
    # Seed initial excess=0 lineages for sniper targets
    for i, (pid, pr) in enumerate(sniper_ex0):
        queue.append((1, "ex0_arch", pid, pr, i % len(SNIPER_CFGS)))
    # Multi-wave sniper schedule: 2 waves of Tier1 (both Fixed + Geo), then Tier2, repeating!
    for wave in range(15):
        for i, pid in enumerate(tier1):
            queue.append((2 + wave * 3, f"T1_w{wave+1}", pid, None, (wave * 2 + i) % len(SNIPER_CFGS)))
        for i, pid in enumerate(tier1):
            # Guaranteed opposite mode (Fixed vs Geo) on same Tier1!
            queue.append((3 + wave * 3, f"T1b_w{wave+1}", pid, None, (wave * 2 + i + 1) % len(SNIPER_CFGS)))
        for i, pid in enumerate(tier2):
            queue.append((4 + wave * 3, f"T2_w{wave+1}", pid, None, (wave + i) % len(SNIPER_CFGS)))

    wins = []
    v_new = 0
    done_cnt = 0
    err_cnt = 0
    job_seq = 0

    print(
        f"[SNIPER START] score={start_tot:,} | Tier1={len(tier1)} | Tier2={len(tier2)} | ex0_seeds={len(sniper_ex0)} | secs={args.secs}s | jobs={args.jobs} | max_jobs={args.max_jobs}",
        flush=True,
    )

    def pop_job():
        nonlocal job_seq
        with lock:
            if job_seq >= args.max_jobs or not queue:
                return None
            best_i = 0
            best_p = queue[0][0]
            for i in range(1, min(len(queue), 96)):
                if queue[i][0] < best_p:
                    best_p = queue[i][0]
                    best_i = i
                    if best_p == 0:
                        break
            item = queue.pop(best_i)
            job_seq += 1
            return (job_seq, item)

    def save_win(pid, new_prog, tag, cfg_name):
        nonlocal cur_tot
        p = pmap[pid]
        try:
            n_new = machine.replay(p, new_prog)
        except Exception as e:
            print(f"  [INVALID] {pid}: {e}", flush=True)
            return 0
        with lock:
            old_n = len(progs[pid])
            if n_new >= old_n:
                return 0
            gain = old_n - n_new
            progs[pid] = new_prog
            cur_tot -= gain
            seen_hashes[pid] = {mids_hash(p, new_prog)}
            wins.append((pid, old_n, n_new, tag, cfg_name))
            # Immediate 5x cascade follow-up across both Fixed and Geo configs!
            for c_i in range(5):
                queue.insert(0, (0, f"CASCADE_{c_i+1}", pid, None, c_i % len(SNIPER_CFGS)))
            print(
                f"  >>> [SNIPER WIN -{gain}] {pid}: {old_n} -> {n_new} ({tag} | {cfg_name}) | NEW TOTAL = {cur_tot:,} (dt={time.time()-t0:.1f}s)",
                flush=True,
            )
            if not args.no_write:
                tmp = SUB_PATH + ".sn.tmp"
                with open(tmp, "w", newline="") as f:
                    w = csv.writer(f)
                    w.writerow(["id", "program"])
                    for pz in plist:
                        w.writerow([pz.id, json.dumps(progs[pz.id], separators=(",", ":"))])
                os.replace(tmp, SUB_PATH)
                shutil.copy2(SUB_PATH, f"/Users/sefa/Desktop/KaggleHub/submission_{cur_tot}.csv")
                if os.path.isdir(os.path.dirname(BEST_PATH)):
                    shutil.copy2(SUB_PATH, BEST_PATH)
            return gain

    def worker(wid):
        nonlocal done_cnt, err_cnt, v_new
        while True:
            got_j = pop_job()
            if got_j is None:
                return
            seq, (prio, tag, pid, seed_prog, cfg_idx) = got_j
            p = pmap[pid]
            with lock:
                cur_best = list(progs[pid])
            prog_in = seed_prog if (seed_prog is not None and len(seed_prog) == len(cur_best)) else cur_best
            cfg_name, cfg_flags = SNIPER_CFGS[cfg_idx % len(SNIPER_CFGS)]
            sd = args.seed + seq * 1009 + wid * 41
            cmd = [TRIWALK_BIN, "--time", str(args.secs), "--seed", str(sd)] + cfg_flags
            r = subprocess.run(cmd, input=enc_triwalk(p, prog_in), text=True, capture_output=True)
            if r.returncode != 0:
                with lock:
                    err_cnt += 1
                    done_cnt += 1
                continue
            rtag, out_prog = parse_triwalk(r.stdout, pid)
            if out_prog:
                try:
                    n_out = machine.replay(p, out_prog)
                except Exception:
                    n_out = 10**9
                if n_out < len(cur_best):
                    save_win(pid, out_prog, tag, cfg_name)
                elif n_out == len(cur_best):
                    h = mids_hash(p, out_prog)
                    with lock:
                        if h not in seen_hashes[pid]:
                            seen_hashes[pid].add(h)
                            v_new += 1
                            if not args.no_write:
                                with open(ARCH_PATH, "a") as f:
                                    f.write(
                                        json.dumps(
                                            {"k": pid, "len": n_out, "ex": 0, "ov": -1, "tries": 0, "src": f"sn_{cfg_name}", "p": out_prog},
                                            separators=(",", ":"),
                                        )
                                        + "\n"
                                    )
                            # Chain live V-variant with the opposite mode!
                            if not tag.startswith("V_chain"):
                                queue.insert(0, (1, f"V_chain_{cfg_name}", pid, out_prog, (cfg_idx + 1) % len(SNIPER_CFGS)))
            with lock:
                done_cnt += 1
                if done_cnt % 20 == 0 or done_cnt == args.max_jobs:
                    print(
                        f"  [SNIPER {done_cnt}/{args.max_jobs}] total={cur_tot:,} (saved={start_tot-cur_tot}, wins={len(wins)}, new_V={v_new}, errs={err_cnt}, dt={time.time()-t0:.1f}s)",
                        flush=True,
                    )

    with concurrent.futures.ThreadPoolExecutor(args.jobs) as ex:
        futs = [ex.submit(worker, i) for i in range(args.jobs)]
        for f in futs:
            f.result()

    print(
        f"[SNIPER DONE] start={start_tot:,} -> end={cur_tot:,} (saved={start_tot-cur_tot}) | wins={len(wins)} | new_V={v_new} | dt={time.time()-t0:.1f}s",
        flush=True,
    )
    if cur_tot < start_tot and not args.no_write:
        sha = hashlib.sha256(open(SUB_PATH, "rb").read()).hexdigest()
        print(f"FINAL SHA256: {sha}", flush=True)


if __name__ == "__main__":
    main()
