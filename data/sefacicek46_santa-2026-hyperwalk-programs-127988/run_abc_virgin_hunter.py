#!/usr/bin/env python3
"""
ABC VIRGIN & MISSED-GCD HUNTER (Starting from 125,269)
======================================================
Wave A (44 Missed Exact-GCD Puzzles, missed >= 10 bits):
  - Finds exact common target factor g = gcd(t_i, t_j) missing >= 10 bits from V.
  - Runs BOTH:
      (1) Direct multi-mode triwalk_turbo (CAP + GEO) on the puzzle, AND
      (2) Explicit g-injected seed program (appends a short verified binary-chain
          building g so triwalk starts with g already alive in V!) when <=48 regs.
Wave B (326 Completely Untouched Virgin Puzzles: sn=NO, lin<=1):
  - Priority 1: Top 25 longest untouched 60b puzzles (scored_0183=266, 0218=263, 0069=262, ...)
  - Priority 2: Top 75 untouched G5_Structured (peak <= 43 — exact profile of 0081, 0895, 0206, 0488!)
  - Priority 3: Top 75 untouched G4_Hybrid_HighMode (scored_0287=+61, 0179=+58, 0335=+58, 0440=+56, ...)
Wave C (Live Cascade + V-Chaining):
  - Any win triggers immediate 4x deep cascade (120s) + atomic verified save to
    submission.csv, submission_<score>.csv, work/best.csv.
  - Every new excess=0 V-variant is saved to work/v_archive.jsonl and chained once
    with the opposite annealing mode.
"""
import argparse
import collections
import csv
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path("/Users/sefa/Desktop/KaggleHub")
EXP = ROOT / "santa_135000_devam/experiments/target_128000"
SUB_PATH = ROOT / "submission.csv"
BEST_PATH = EXP / "work/best.csv"
ARCH_PATH = EXP / "work/v_archive.jsonl"
FORENSIC_CSV = ROOT / "kaggle_publish_datasets/forensic_xray/forensic_1000_puzzles.csv"
TRIWALK_BIN = "/tmp/triwalk_turbo"

sys.path.insert(0, str(ROOT))
import machine  # noqa: E402

OPS = {"+": lambda a, b: a + b, "-": lambda a, b: a - b, "*": lambda a, b: a * b, "/": lambda a, b: a // b}

CFGS = [
    ("GEO_45_C4", ["--pu0", "0.045", "--pu1", "0.0001", "--cycles", "4", "--rb", "0.80", "--deep", "0.4"]),
    ("CAP2_D4",   ["--cap", "2", "--T", "0.20", "--rb", "0.85", "--deep", "0.4"]),
    ("CAP3_D2",   ["--cap", "3", "--T", "0.25", "--rb", "0.85", "--deep", "0.25"]),
    ("GEO_65_C4", ["--pu0", "0.065", "--pu1", "0.0002", "--cycles", "4", "--rb", "0.75", "--deep", "0.3"]),
    ("CAP1_D4",   ["--cap", "1", "--T", "0.20", "--rb", "0.85", "--deep", "0.4"]),
    ("GEO_25_C3", ["--pu0", "0.025", "--pu1", "0.00005", "--cycles", "3", "--rb", "0.85", "--deep", "0.4"]),
]


def eval_vals(p, prog):
    r = list(p.seeds) + [None] * (p.slots - len(p.seeds))
    vals = set(p.seeds)
    for op, i, j, d in prog:
        v = OPS[op](r[i], r[j])
        r[d] = v
        vals.add(v)
    return vals, r


def mids_hash(p, prog):
    vals, _ = eval_vals(p, prog)
    mids = vals - set(p.seeds)
    return hashlib.blake2b(",".join(str(x) for x in sorted(mids)).encode(), digest_size=12).hexdigest()


def encode_block(puz, prog):
    head = (
        ["P", puz.id, str(len(puz.seeds))]
        + [str(x) for x in puz.seeds]
        + [str(len(puz.targets))]
        + [str(x) for x in puz.targets]
        + [str(puz.limit), str(puz.slots), str(len(prog))]
    )
    return "\n".join([" ".join(head)] + [f"{op} {i} {j} {d}" for op, i, j, d in prog]) + "\n"


def parse_triwalk(txt, want_pid):
    best_prog = None
    best_tag = None
    lines = [ln.strip() for ln in txt.splitlines() if ln.strip()]
    k = 0
    while k < len(lines):
        toks = lines[k].split()
        if len(toks) >= 4 and toks[0] in ("R", "V") and toks[1] == want_pid:
            n = int(toks[3])
            prog = [
                [l.split()[0], int(l.split()[1]), int(l.split()[2]), int(l.split()[3])]
                for l in lines[k + 1 : k + 1 + n]
            ]
            if best_prog is None or len(prog) < len(best_prog):
                best_prog = prog
                best_tag = toks[0]
            k += n + 1
        else:
            k += 1
    return best_tag, best_prog


def make_g_injected_seed(p, base_prog, g):
    """Append a tiny verified binary-chain suffix building missing common factor g (if 1 is reachable or in regs)
    so triwalk sees g inside V on iteration 0. Only returns valid <=48-reg program."""
    vals, end_regs = eval_vals(p, base_prog)
    if g in vals:
        return None
    # Find largest divisor d of g currently present in final registers end_regs
    best_d = None
    for idx, v in enumerate(end_regs):
        if v is not None and v >= 1 and g % v == 0:
            if best_d is None or v > best_d[0]:
                best_d = (v, idx)
    if best_d is None:
        return None
    d_val, d_reg = best_d
    rem = g // d_val
    if rem <= 1 or rem.bit_length() > 22:
        return None
    # Build rem * d_val via binary double-and-add using 2 scratch registers at end of program
    # Pick 2 scratch registers != d_reg
    scratch = [r for r in range(p.slots) if r != d_reg][:2]
    if len(scratch) < 2:
        return None
    acc_r, pow_r = scratch[0], scratch[1]
    extra = []
    # Check if rem is small binary chain: initialize pow_r = d_reg + d_reg (2*d) etc.
    bits = bin(rem)[2:]  # MSB first
    # Double-and-add starting from d_val in d_reg
    # First op: copy or build 2*d_val
    cur_r = d_reg
    cur_val = d_val
    for b in bits[1:]:
        # Double cur_r -> pow_r (or acc_r)
        nxt_r = acc_r if cur_r != acc_r else pow_r
        if cur_val * 2 > p.limit:
            return None
        extra.append(["+", cur_r, cur_r, nxt_r])
        cur_r = nxt_r
        cur_val *= 2
        if b == "1":
            nxt_r2 = acc_r if cur_r != acc_r else pow_r
            if cur_val + d_val > p.limit:
                return None
            extra.append(["+", cur_r, d_reg, nxt_r2])
            cur_r = nxt_r2
            cur_val += d_val
    if cur_val != g or len(extra) > 26:
        return None
    cand = list(base_prog) + extra
    try:
        machine.replay(p, cand)
        return cand
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", type=int, default=10)
    ap.add_argument("--secs", type=float, default=60.0)
    ap.add_argument("--deep-secs", type=float, default=120.0)
    ap.add_argument("--max-jobs", type=int, default=600)
    ap.add_argument("--seed", type=int, default=202612301)
    ap.add_argument("--skip-wave-a", action="store_true")
    args = ap.parse_args()

    plist = machine.load_puzzles(ROOT / "puzzles.csv")
    pmap = {p.id: p for p in plist}
    progs = machine.load_programs(SUB_PATH)
    start_tot = sum(len(progs[p.id]) for p in plist)
    cur_tot = start_tot
    lock = threading.Lock()
    t0 = time.time()
    wins = []

    print(f"=== ABC VIRGIN + MISSED-GCD HUNTER | START TOTAL = {start_tot:,} ===", flush=True)

    # Load forensic metadata & lineage coverage
    fdata = {}
    with FORENSIC_CSV.open() as f:
        for r in csv.DictReader(f):
            fdata[r["id"]] = r

    arch_cnt = collections.Counter()
    for jp in [ARCH_PATH, ROOT / "kaggle_publish_datasets/lineages_pool/verified_lineages.jsonl"]:
        if not jp.exists():
            continue
        for ln in jp.open():
            try:
                d = json.loads(ln)
                pid = d.get("id") or d.get("k")
                if pid:
                    arch_cnt[pid] += 1
            except Exception:
                pass

    t1 = set(ln.strip() for ln in open(EXP / "work/sniper_tier1.txt") if ln.strip()) if (EXP / "work/sniper_tier1.txt").exists() else set()
    t2 = set(ln.strip() for ln in open(EXP / "work/sniper_tier2.txt") if ln.strip()) if (EXP / "work/sniper_tier2.txt").exists() else set()
    sniper_touched = t1 | t2

    # --- WAVE A: 44 Missed Exact-GCD Puzzles (gap >= 10 bits) ---
    missed_gcd = []
    for p in plist:
        vals, _ = eval_vals(p, progs[p.id])
        ts = sorted(set(p.targets) - set(p.seeds))
        best_gap = (0, 0)
        for i in range(len(ts)):
            for j in range(i + 1, len(ts)):
                g = math.gcd(ts[i], ts[j])
                if g < (1 << 16) or g == ts[i]:
                    continue
                in_v = max((v for v in vals if g % v == 0), default=1)
                gap = g.bit_length() - in_v.bit_length()
                if gap > best_gap[0]:
                    best_gap = (gap, g)
        if best_gap[0] >= 10:
            missed_gcd.append((best_gap[0], p.id, best_gap[1]))
    missed_gcd.sort(reverse=True)

    # --- WAVE B: Virgin / Untouched Puzzles (sn=NO, lin<=1) ---
    virgin_60b = []
    virgin_g5 = []
    virgin_g4 = []
    for p in plist:
        pid = p.id
        if pid in sniper_touched or arch_cnt[pid] > 1:
            continue
        L = len(progs[pid])
        fr = fdata[pid]
        arch = fr["archetype"]
        dead_r = float(fr["dead_ratio"])
        peak = int(fr["peak_live"])
        nT = max(1, int(fr["n_targets"]))
        if arch == "G1_Indep_60b_RegWall48":
            virgin_60b.append((-L, pid))
        elif arch == "G5_Structured_SharedMixed" and L >= 95:
            # Prioritize high ops/target & low peak headroom like 0081, 0895, 0206, 0488!
            virgin_g5.append((-(L / nT) - 0.5 * dead_r, peak, pid))
        elif arch == "G4_Hybrid_HighMode":
            virgin_g4.append((-(L - 3.6 * nT), pid))

    virgin_60b.sort()
    virgin_g5.sort()
    virgin_g4.sort()

    # Build priority queue: (prio, secs, tag, pid, seed_prog, cfg_idx)
    queue = []

    # Priority 0: Freshly broken 125,267 cascade puzzles!
    for hot_pid in ("scored_0238", "scored_0273"):
        for c_i in range(4):
            queue.append((0, args.deep_secs, f"CASCADE_{hot_pid}_{c_i+1}", hot_pid, None, c_i))

    # Priority 1 (Wave A): 44 Missed-GCD puzzles (2 configs each + g-injected seed where valid!)
    g_inj_cnt = 0
    if not args.skip_wave_a:
        for idx, (gap, pid, g) in enumerate(missed_gcd):
            queue.append((1, args.secs, f"WAVE_A_GCD{gap}b", pid, None, idx % len(CFGS)))
            queue.append((2, args.secs, f"WAVE_A_GCD{gap}b_ALT", pid, None, (idx + 1) % len(CFGS)))
            inj = make_g_injected_seed(pmap[pid], progs[pid], g)
            if inj is not None:
                g_inj_cnt += 1
                queue.append((1, args.secs, f"WAVE_A_GINJ{gap}b", pid, inj, 0))

    # Priority 2 (Wave B1): Top 25 longest virgin 60b puzzles (scored_0183=266 FIRST!)
    for idx, (_, pid) in enumerate(virgin_60b[:25]):
        queue.append((2, args.deep_secs, f"WAVE_B_LONG60B", pid, None, idx % 3))
        queue.append((4, args.deep_secs, f"WAVE_B_LONG60B_w2", pid, None, (idx + 2) % len(CFGS)))

    # Priority 3 (Wave B2): Top 75 virgin G5_Structured (exact recent-win profile!)
    for idx, (_, _, pid) in enumerate(virgin_g5[:75]):
        queue.append((3, args.secs, f"WAVE_B_VIRGIN_G5", pid, None, idx % len(CFGS)))
        queue.append((5, args.secs, f"WAVE_B_VIRGIN_G5_w2", pid, None, (idx + 3) % len(CFGS)))

    # Priority 3 (Wave B3): Top 75 virgin G4_Hybrid_HighMode (+52..+61 bloated!)
    for idx, (_, pid) in enumerate(virgin_g4[:75]):
        queue.append((3, args.deep_secs, f"WAVE_B_VIRGIN_G4", pid, None, (idx + 1) % len(CFGS)))
        queue.append((5, args.deep_secs, f"WAVE_B_VIRGIN_G4_w2", pid, None, (idx + 4) % len(CFGS)))

    print(
        f"[QUEUE] Wave A: {len(missed_gcd)} missed-GCD ({g_inj_cnt} g-injected) | "
        f"Wave B: {min(25,len(virgin_60b))} longest-60b + {min(75,len(virgin_g5))} virgin-G5 + {min(75,len(virgin_g4))} virgin-G4 | "
        f"total_queued={len(queue)} (max={args.max_jobs})",
        flush=True,
    )

    seen_hashes = {p.id: {mids_hash(p, progs[p.id])} for p in plist}
    job_seq = 0
    done_cnt = 0
    v_new = 0
    err_cnt = 0

    def save_win(pid, new_prog, tag):
        nonlocal cur_tot
        p = pmap[pid]
        try:
            n_new = machine.replay(p, new_prog)
        except Exception as e:
            print(f"  [REJECTED] {pid} ({tag}): {e}", flush=True)
            return 0
        with lock:
            old_n = len(progs[pid])
            if n_new >= old_n:
                return 0
            gain = old_n - n_new
            progs[pid] = new_prog
            cur_tot -= gain
            seen_hashes[pid] = {mids_hash(p, new_prog)}
            wins.append((pid, old_n, n_new, tag))
            for c_i in range(4):
                queue.insert(0, (0, args.deep_secs, f"CASCADE_{pid}_{c_i+1}", pid, None, c_i))
            print(
                f"  >>> [ABC WIN -{gain}] {pid}: {old_n} -> {n_new} ({tag}) | NEW TOTAL = {cur_tot:,} (dt={time.time()-t0:.1f}s)",
                flush=True,
            )
            tmp = SUB_PATH.with_suffix(".abc.tmp")
            machine.save_verified(tmp, plist, progs)
            os.replace(tmp, SUB_PATH)
            shutil.copy2(SUB_PATH, ROOT / f"submission_{cur_tot}.csv")
            if BEST_PATH.parent.exists():
                shutil.copy2(SUB_PATH, BEST_PATH)
            return gain

    def pop_job():
        nonlocal job_seq
        with lock:
            if job_seq >= args.max_jobs or not queue:
                return None
            best_i = 0
            best_p = queue[0][0]
            for i in range(1, min(len(queue), 160)):
                if queue[i][0] < best_p:
                    best_p = queue[i][0]
                    best_i = i
                    if best_p == 0:
                        break
            item = queue.pop(best_i)
            job_seq += 1
            return (job_seq, item)

    def worker(wid):
        nonlocal done_cnt, v_new, err_cnt
        while True:
            got = pop_job()
            if got is None:
                return
            seq, (prio, secs, tag, pid, seed_prog, cfg_idx) = got
            p = pmap[pid]
            with lock:
                cur_best = list(progs[pid])
            prog_in = seed_prog if seed_prog is not None else cur_best
            cfg_name, cfg_flags = CFGS[cfg_idx % len(CFGS)]
            sd = args.seed + seq * 1019 + wid * 59
            cmd = [TRIWALK_BIN, "--time", str(secs), "--seed", str(sd)] + cfg_flags
            r = subprocess.run(cmd, input=encode_block(p, prog_in), text=True, capture_output=True)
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
                    save_win(pid, out_prog, f"{tag}|{cfg_name}")
                elif n_out == len(cur_best):
                    h = mids_hash(p, out_prog)
                    with lock:
                        if h not in seen_hashes[pid]:
                            seen_hashes[pid].add(h)
                            v_new += 1
                            with ARCH_PATH.open("a") as af:
                                af.write(
                                    json.dumps(
                                        {"k": pid, "len": n_out, "ex": 0, "ov": -1, "tries": 0, "src": f"abc_{cfg_name}", "p": out_prog},
                                        separators=(",", ":"),
                                    )
                                    + "\n"
                                )
                            if not tag.startswith("V_chain"):
                                queue.insert(0, (2, args.secs, f"V_chain_{cfg_name}", pid, out_prog, (cfg_idx + 1) % len(CFGS)))
            with lock:
                done_cnt += 1
                if done_cnt % 10 == 0 or done_cnt == args.max_jobs:
                    print(
                        f"  [ABC {done_cnt}/{args.max_jobs} @ {time.time()-t0:.0f}s] total={cur_tot:,} "
                        f"(saved={start_tot-cur_tot}, wins={len(wins)}, new_V={v_new}, errs={err_cnt})",
                        flush=True,
                    )

    threads = [threading.Thread(target=worker, args=(w,)) for w in range(args.jobs)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()

    print(
        f"\n=== ABC DONE @ {time.time()-t0:.1f}s | start={start_tot:,} -> end={cur_tot:,} (saved={start_tot-cur_tot}) | wins={len(wins)} ===",
        flush=True,
    )


if __name__ == "__main__":
    main()
