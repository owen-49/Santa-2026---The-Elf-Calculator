#!/usr/bin/env python3
"""
2-STAGE TARGET-CONE HYBRID (A x B) CROSSOVER + DEEP 180s G4 HIGH-MODE ENGINE
============================================================================
Stage 1 (Fast Exact Target-Cone A x B Crossover Synthesis, ~15-30s total):
  - Harvests ALL 2,200+ verified distinct lineages across submission.csv,
    verified_lineages.jsonl, work/v_archive.jsonl, and historical frontier CSVs.
  - For every multi-basin puzzle, computes per-target upstream dependency cones
    C_A(t) and C_B(t) and runs exact iterative target-swap recombination to find:
      (a) Any direct union < Lb win,
      (b) Tight genuine Hybrid A x B Crossover DAGs (excess in [0..3], >=15% targets
          from EACH parent, distinct from both parents!).
  - Schedules every Hybrid DAG into <= 48 registers via fast register-aware list
    scheduling + HYPERWALK C++20 5-mode scheduler fallback, and verifies via
    official machine.replay().

Stage 2 (10-Core M4 triwalk_turbo: Cascade + Hybrid A x B Seeds + Deep 180s G4):
  - Priority 0: Deep 180s cascade on scored_0853 (166 -> 165 -> 164) & any new win.
  - Priority 1: 120s aggressive geometric annealing + fixed-cap seeded directly from
                brand-new verified excess=0..2 Hybrid A x B Crossover Genomes!
  - Priority 2: 120s runs on ultra-low-overlap (< 0.45) alternative Basin B lineages.
  - Priority 3+: 180s long-horizon deep annealing on top 60 G4_Hybrid_HighMode &
                 60b Independent puzzles (dead_ratio >= 0.25, len >= 145).
"""
import argparse
import collections
import csv
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path("/Users/sefa/Desktop/KaggleHub")
EXP = ROOT / "santa_135000_devam/experiments/target_128000"
SUB_PATH = ROOT / "submission.csv"
BEST_PATH = EXP / "work/best.csv"
ARCH_PATH = EXP / "work/v_archive.jsonl"
HYBRID_OUT = EXP / "work/hybrid_genomes.jsonl"
FORENSIC_CSV = ROOT / "kaggle_publish_datasets/forensic_xray/forensic_1000_puzzles.csv"
TRIWALK_BIN = "/tmp/triwalk_turbo"
HYPERWALK_BIN = str(EXP / "bin/hyperwalk")

sys.path.insert(0, str(ROOT))
import machine  # noqa: E402

OPS = {
    "+": lambda a, b: a + b,
    "-": lambda a, b: a - b,
    "*": lambda a, b: a * b,
    "/": lambda a, b: a // b,
}

DEEP_CFGS = [
    ("GEO_45_C4", ["--pu0", "0.045", "--pu1", "0.0001", "--cycles", "4", "--rb", "0.80", "--deep", "0.4"]),
    ("CAP3_T25",  ["--cap", "3", "--T", "0.25", "--rb", "0.85", "--deep", "0.35"]),
    ("GEO_70_C5", ["--pu0", "0.070", "--pu1", "0.0002", "--cycles", "5", "--rb", "0.75", "--deep", "0.3"]),
    ("CAP2_D4",   ["--cap", "2", "--T", "0.20", "--rb", "0.85", "--deep", "0.4"]),
    ("GEO_25_C3", ["--pu0", "0.025", "--pu1", "0.00005", "--cycles", "3", "--rb", "0.85", "--deep", "0.4"]),
    ("CAP4_T30",  ["--cap", "4", "--T", "0.30", "--rb", "0.80", "--deep", "0.25"]),
]


def analyze_prog(p, prog):
    regs = list(p.seeds) + [None] * (p.slots - len(p.seeds))
    sset = set(p.seeds)
    rec = {}
    for op, i, j, d in prog:
        a, b = regs[i], regs[j]
        v = OPS[op](a, b)
        regs[d] = v
        if v not in sset and v not in rec:
            rec[v] = (op, a, b)
    cones = {}
    for t in set(p.targets) - sset:
        c = set()
        st = [t]
        while st:
            u = st.pop()
            if u in sset or u in c or u not in rec:
                continue
            c.add(u)
            op, a, b = rec[u]
            st.append(a)
            st.append(b)
        cones[t] = frozenset(c)
    return rec, frozenset(rec.keys()), cones


def mids_hash(mids):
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


def parse_results(txt, want_pid):
    best_prog = None
    lines = txt.splitlines()
    k = 0
    while k < len(lines):
        toks = lines[k].split()
        if len(toks) >= 4 and toks[0] == "R" and toks[1] == want_pid:
            n = int(toks[3])
            prog = [
                [l.split()[0], int(l.split()[1]), int(l.split()[2]), int(l.split()[3])]
                for l in lines[k + 1 : k + 1 + n]
            ]
            if best_prog is None or len(prog) < len(best_prog):
                best_prog = prog
            k += n + 1
        else:
            k += 1
    return best_prog


def list_schedule_dag(p, chosen_map):
    """Fast register-aware topological list scheduler for <= 48 regs."""
    seeds = list(p.seeds)
    sset = set(seeds)
    R = p.slots
    users = collections.defaultdict(list)
    for v, (op, a, b) in chosen_map.items():
        users[a].append(v)
        if b != a:
            users[b].append(v)
    # Compute DAG height for priority tie-breaking
    depth = {}

    def get_dep(v):
        if v in sset:
            return 0
        if v in depth:
            return depth[v]
        depth[v] = -1  # cycle guard
        op, a, b = chosen_map[v]
        da, db = get_dep(a), get_dep(b)
        if da < 0 or db < 0:
            return -1
        depth[v] = 1 + max(da, db)
        return depth[v]

    for v in chosen_map:
        if get_dep(v) < 0:
            return None

    rem_use = {v: len(users[v]) for v in list(chosen_map) + seeds}
    indeg = {v: sum(1 for x in {chosen_map[v][1], chosen_map[v][2]} if x not in sset) for v in chosen_map}
    ready = [v for v in chosen_map if indeg[v] == 0]
    val_reg = {v: idx for idx, v in enumerate(seeds)}
    free_regs = list(range(len(seeds), R))
    prog = []

    while ready:
        def prio(v):
            op, a, b = chosen_map[v]
            freed = (1 if rem_use[a] == 1 else 0) + (1 if (b != a and rem_use[b] == 1) else 0)
            need_slot = 1 if users[v] else 0
            return (need_slot - freed, -len(users[v]), depth[v])

        ready.sort(key=prio)
        v = ready.pop(0)
        op, a, b = chosen_map[v]
        ia, ib = val_reg[a], val_reg[b]
        rem_use[a] -= 1
        if b != a:
            rem_use[b] -= 1

        # Reclaim dead operands BEFORE allocating d (or reuse one of them!)
        for o in (a, b):
            if o in val_reg and rem_use[o] == 0:
                r = val_reg.pop(o)
                free_regs.append(r)

        if not free_regs:
            for o in list(val_reg):
                if rem_use[o] == 0:
                    r = val_reg.pop(o)
                    free_regs.append(r)
                    break
        if not free_regs:
            return None
        d = free_regs.pop()
        prog.append([op, ia, ib, d])
        if users[v]:
            val_reg[v] = d
        else:
            # Target/leaf with 0 future users: register is immediately free again!
            free_regs.append(d)
        for u in users[v]:
            indeg[u] -= 1
            if indeg[u] == 0:
                ready.append(u)

    if len(prog) != len(chosen_map):
        return None
    try:
        machine.replay(p, prog)
        return prog
    except Exception:
        return None


def schedule_vset_via_hyperwalk(p, hint_prog, chosen_vals, sched_time=3, tries=35, iters=120000):
    sf = Path(f"/tmp/hyb_{p.id}_{os.getpid()}_{threading.get_ident()}.sets")
    try:
        Lb = len(hint_prog)
        sf.write_text(
            f"V {p.id} {Lb} {len(chosen_vals)} {len(chosen_vals)-Lb} 1 "
            + " ".join(str(v) for v in chosen_vals)
            + "\n"
        )
        cp = subprocess.run(
            [
                HYPERWALK_BIN,
                "--time", str(sched_time),
                "--seed", str(20261297 + len(chosen_vals)),
                "--sched-tries", str(tries),
                "--sched-iters", str(iters),
                "--seed-sets", str(sf),
            ],
            input=encode_block(p, hint_prog),
            capture_output=True,
            text=True,
        )
        return parse_results(cp.stdout, p.id)
    finally:
        sf.unlink(missing_ok=True)


def build_hybrid_dag(p, recA, recB, conesA, conesB, choice):
    """Assemble acyclic recipe map for union of chosen target cones."""
    sset = set(p.seeds)
    chosen_nodes = set()
    # Assign recipe priority based on whether node belongs to A-targets or B-targets
    needA, needB = set(), set()
    for t, c in choice.items():
        if c == 0:
            needA |= conesA[t]
        else:
            needB |= conesB[t]
    chosen_nodes = needA | needB

    # Build acyclic map: if node in both, prefer recipe whose operands are both in chosen_nodes
    # and break cycles cleanly by topological layer
    cmap = {}
    for v in chosen_nodes:
        inA = v in recA and (recA[v][1] in sset or recA[v][1] in chosen_nodes) and (recA[v][2] in sset or recA[v][2] in chosen_nodes)
        inB = v in recB and (recB[v][1] in sset or recB[v][1] in chosen_nodes) and (recB[v][2] in sset or recB[v][2] in chosen_nodes)
        if v in needA and inA:
            cmap[v] = recA[v]
        elif v in needB and inB:
            cmap[v] = recB[v]
        elif inA:
            cmap[v] = recA[v]
        elif inB:
            cmap[v] = recB[v]
        else:
            return None
    return cmap


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage2-jobs", type=int, default=10)
    ap.add_argument("--xover-secs", type=float, default=120.0)
    ap.add_argument("--deep-secs", type=float, default=180.0)
    ap.add_argument("--max-stage2", type=int, default=350)
    ap.add_argument("--only-stage1", action="store_true")
    ap.add_argument("--seed", type=int, default=202612031)
    args = ap.parse_args()

    plist = machine.load_puzzles(ROOT / "puzzles.csv")
    pmap = {p.id: p for p in plist}
    progs = machine.load_programs(SUB_PATH)
    start_tot = sum(len(progs[p.id]) for p in plist)
    cur_tot = start_tot
    lock = threading.Lock()
    t0 = time.time()
    wins = []

    print(f"=== TARGET-CONE HYBRID (A x B) + DEEP 180s G4 ENGINE | START TOTAL = {start_tot:,} ===", flush=True)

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
            wins.append((pid, old_n, n_new, tag))
            print(
                f"  >>> [VERIFIED WIN -{gain}] {pid}: {old_n} -> {n_new} ({tag}) | NEW TOTAL = {cur_tot:,} (dt={time.time()-t0:.1f}s)",
                flush=True,
            )
            tmp = SUB_PATH.with_suffix(".xover.tmp")
            machine.save_verified(tmp, plist, progs)
            os.replace(tmp, SUB_PATH)
            shutil.copy2(SUB_PATH, ROOT / f"submission_{cur_tot}.csv")
            if BEST_PATH.parent.exists():
                shutil.copy2(SUB_PATH, BEST_PATH)
            return gain

    # ------------------------------------------------------------------
    # Harvest ALL distinct verified lineages
    # ------------------------------------------------------------------
    by_pid = {p.id: {} for p in plist}
    for p in plist:
        rec, mids, cones = analyze_prog(p, progs[p.id])
        by_pid[p.id][mids] = (len(progs[p.id]), progs[p.id], rec, cones)

    for jp in [ROOT / "kaggle_publish_datasets/lineages_pool/verified_lineages.jsonl", ARCH_PATH]:
        if not jp.exists():
            continue
        for ln in jp.open():
            try:
                d = json.loads(ln)
            except Exception:
                continue
            pid = d.get("id") or d.get("k")
            pr = d.get("program") or d.get("p")
            if isinstance(pr, str):
                pr = json.loads(pr)
            if pid not in pmap or not pr or len(pr) > len(progs[pid]) + 3:
                continue
            try:
                machine.replay(pmap[pid], pr)
                rec, mids, cones = analyze_prog(pmap[pid], pr)
                if mids not in by_pid[pid] or len(pr) < by_pid[pid][mids][0]:
                    by_pid[pid][mids] = (len(pr), pr, rec, cones)
            except Exception:
                pass

    csv_banks = [
        ROOT / "submission_125281.csv",
        ROOT / "submission_125282.csv",
        ROOT / "submission_125283.csv",
        ROOT / "submission_125284.csv",
        ROOT / "submission_125298.csv",
        ROOT / "submission_126614.csv",
        ROOT / "submission_127980.csv",
    ]
    for bd in [EXP / "seeds_fresh_128k", EXP / "seeds_fresh"]:
        if bd.exists():
            csv_banks.extend(sorted(bd.glob("*.csv"))[:20])

    for bp in csv_banks:
        if not bp.exists():
            continue
        try:
            bk = machine.load_programs(bp, reference=True)
        except Exception:
            continue
        for pid, pr in bk.items():
            if pid not in pmap or len(pr) > len(progs[pid]) + 3:
                continue
            try:
                machine.replay(pmap[pid], pr)
                rec, mids, cones = analyze_prog(pmap[pid], pr)
                if mids not in by_pid[pid] or len(pr) < by_pid[pid][mids][0]:
                    by_pid[pid][mids] = (len(pr), pr, rec, cones)
            except Exception:
                pass

    # ------------------------------------------------------------------
    # STAGE 1: INSTANT TARGET-CONE HYBRID (A x B) CROSSOVER SYNTHESIS
    # ------------------------------------------------------------------
    t_s1 = time.time()
    candidates = []  # (excess, ov, pid, cmap, union_vals, tag)
    low_ov_basins = []  # (ov, pid, alt_prog)

    for pid, mdict in by_pid.items():
        if len(mdict) < 2:
            continue
        p = pmap[pid]
        Lb = len(progs[pid])
        T = sorted(set(p.targets) - set(p.seeds))
        lins = sorted(mdict.values(), key=lambda x: x[0])[:10]
        _, _, recA, conesA = lins[0]
        midsA = frozenset(recA.keys())
        seen_hyb_mids = set(mdict.keys())

        best_alt_ov = 1.0
        best_alt_p = None
        for b_idx in range(1, len(lins)):
            lb_alt, prB, recB, conesB = lins[b_idx]
            midsB = frozenset(recB.keys())
            ov = len(midsA & midsB) / max(1, len(midsA | midsB))
            if ov < best_alt_ov and lb_alt <= Lb + 1:
                best_alt_ov = ov
                best_alt_p = prB
            if ov > 0.92:
                continue

            for mode in (0, 1, 2):
                if mode == 0:
                    choice = {t: 0 for t in T}
                elif mode == 1:
                    choice = {t: 1 for t in T}
                else:
                    choice = {t: (0 if len(conesA[t]) <= len(conesB[t]) else 1) for t in T}
                    if sum(choice.values()) == 0 or sum(choice.values()) == len(T):
                        continue
                for _ in range(4):
                    changed = False
                    for t in T:
                        base = set()
                        for u in T:
                            if u == t:
                                continue
                            base |= conesA[u] if choice[u] == 0 else conesB[u]
                        c0 = len(base | conesA[t])
                        c1 = len(base | conesB[t])
                        n1 = sum(choice.values())
                        if mode == 2:
                            if choice[t] == 0 and c1 < c0 and n1 + 1 <= int(0.82 * len(T)):
                                choice[t] = 1
                                changed = True
                            elif choice[t] == 1 and c0 < c1 and n1 - 1 >= max(1, int(0.18 * len(T))):
                                choice[t] = 0
                                changed = True
                        else:
                            if choice[t] == 0 and c1 < c0:
                                choice[t] = 1
                                changed = True
                            elif choice[t] == 1 and c0 < c1:
                                choice[t] = 0
                                changed = True
                    if not changed:
                        break

                n1 = sum(choice.values())
                if min(n1, len(T) - n1) < max(2, int(0.12 * len(T))):
                    continue
                union = set()
                for u in T:
                    union |= conesA[u] if choice[u] == 0 else conesB[u]
                u_f = frozenset(union)
                if u_f in seen_hyb_mids:
                    continue
                ex = len(union) - Lb
                if ex <= 3:
                    cmap = build_hybrid_dag(p, recA, recB, conesA, conesB, choice)
                    if cmap is not None:
                        seen_hyb_mids.add(u_f)
                        candidates.append((ex, ov, pid, cmap, sorted(union), f"HYB_AxB_ex{ex}_ov{ov:.2f}"))

        if best_alt_p is not None and best_alt_ov < 0.55:
            low_ov_basins.append((best_alt_ov, pid, best_alt_p))

    candidates.sort(key=lambda x: (x[0], x[1]))
    # Keep at most 2 tightest hybrids per puzzle
    dedup_cands = []
    cnt_p = collections.Counter()
    for c in candidates:
        if cnt_p[c[2]] >= 2:
            continue
        cnt_p[c[2]] += 1
        dedup_cands.append(c)

    print(
        f"[STAGE 1 SCAN @ {time.time()-t_s1:.2f}s] {len(dedup_cands)} novel Hybrid A x B DAGs across {len(cnt_p)} puzzles "
        f"(ex=0: {sum(1 for c in dedup_cands if c[0]==0)}, ex=1: {sum(1 for c in dedup_cands if c[0]==1)}, "
        f"ex<=0: {sum(1 for c in dedup_cands if c[0]<=0)}) | low_ov_basins={len(low_ov_basins)}",
        flush=True,
    )

    # Schedule every Hybrid DAG into <= 48 registers in parallel!
    verified_hybrids = []  # (ex, ov, pid, prog, tag)

    def sched_one(cand):
        ex, ov, pid, cmap, uvals, tag = cand
        p = pmap[pid]
        hp = list_schedule_dag(p, cmap)
        if hp is None:
            hp = schedule_vset_via_hyperwalk(p, progs[pid], uvals, sched_time=3, tries=35, iters=120000)
        if hp is not None:
            try:
                ln = machine.replay(p, hp)
                return (ln - len(progs[pid]), ov, pid, hp, tag)
            except Exception:
                return None
        return None

    with ThreadPoolExecutor(max_workers=10) as ex_pool:
        for res in ex_pool.map(sched_one, dedup_cands):
            if res is None:
                continue
            r_ex, ov, pid, hp, tag = res
            if r_ex < 0:
                save_win(pid, hp, "STAGE1_DIRECT_XOVER_" + tag)
            elif r_ex <= 3:
                verified_hybrids.append((r_ex, ov, pid, hp, tag))

    verified_hybrids.sort(key=lambda x: (x[0], x[1]))
    with HYBRID_OUT.open("w") as hf:
        for r_ex, ov, pid, hp, tag in verified_hybrids:
            hf.write(json.dumps({"id": pid, "ex": r_ex, "ov": round(ov, 4), "len": len(hp), "tag": tag, "p": hp}, separators=(",", ":")) + "\n")

    print(
        f"[STAGE 1 SCHEDULED @ {time.time()-t0:.1f}s] {len(verified_hybrids)} VERIFIED <=48-reg Hybrid A x B Genomes ready! "
        f"(ex=0: {sum(1 for x in verified_hybrids if x[0]==0)}, ex=1: {sum(1 for x in verified_hybrids if x[0]==1)}, "
        f"ex=2..3: {sum(1 for x in verified_hybrids if x[0]>=2)}) | wins={len(wins)} | total={cur_tot:,}",
        flush=True,
    )

    if args.only_stage1:
        return

    # ------------------------------------------------------------------
    # STAGE 2: 10-CORE HYBRID A x B + CASCADE + DEEP 180s G4 HUNT
    # ------------------------------------------------------------------
    g4_targets = []
    if FORENSIC_CSV.exists():
        with FORENSIC_CSV.open() as f:
            for r in csv.DictReader(f):
                pid = r["id"]
                arch = r.get("archetype", "")
                n_cur = int(r["n_cur"])
                dead_r = float(r.get("dead_ratio", 0.0))
                if arch == "G4_Hybrid_HighMode" or (n_cur >= 150 and dead_r >= 0.25):
                    g4_targets.append((-dead_r * n_cur, pid))
    g4_targets.sort()
    top_g4 = [pid for _, pid in g4_targets[:60]]

    queue = []
    # Priority 0: Immediate Deep 180s cascade on ALL 3 freshly broken cascade puzzles!
    for hot_pid in ("scored_0895", "scored_0081", "scored_0853"):
        for c_i in range(4):
            queue.append((0, args.deep_secs, f"CASCADE_{hot_pid}_{c_i+1}", hot_pid, None, c_i))

    # Priority 1: All verified excess=0..1 Hybrid A x B Genomes (120s Geometric + Cap)!
    for idx, (r_ex, ov, pid, hp, tag) in enumerate(verified_hybrids):
        if r_ex <= 1:
            queue.append((1, args.xover_secs, tag, pid, hp, idx % 3))
            queue.append((2, args.xover_secs, tag + "_CAP", pid, hp, (idx + 1) % 4))
        else:
            queue.append((2, args.xover_secs, tag, pid, hp, idx % 3))

    # Priority 2: Ultra-low-overlap (< 0.55) alternative Basin B lineages (120s)
    low_ov_basins.sort()
    for idx, (ov, pid, alt_p) in enumerate(low_ov_basins[:60]):
        queue.append((2, args.xover_secs, f"BASIN_B_ov{ov:.2f}", pid, alt_p, (idx + 2) % len(DEEP_CFGS)))

    # Priority 3+: Deep 180s Long-Horizon G4_Hybrid_HighMode (3 waves x 60 puzzles)
    for wave in range(3):
        for idx, pid in enumerate(top_g4):
            queue.append((3 + wave, args.deep_secs, f"G4_DEEP_w{wave+1}", pid, None, (idx + wave * 2) % len(DEEP_CFGS)))

    print(
        f"\n[STAGE 2] Launching {args.stage2_jobs}-core M4 triwalk_turbo | queue={len(queue)} (max={args.max_stage2}) | "
        f"hybrids={len(verified_hybrids)} | low_ov_B={min(60, len(low_ov_basins))} | G4_deep={len(top_g4)}",
        flush=True,
    )

    seen_hashes = {}
    for p in plist:
        _, m, _ = analyze_prog(p, progs[p.id])
        seen_hashes[p.id] = {mids_hash(m)}

    job_seq = 0
    done_cnt = 0
    v_new = 0
    err_cnt = 0

    def pop_job():
        nonlocal job_seq
        with lock:
            if job_seq >= args.max_stage2 or not queue:
                return None
            best_i = 0
            best_p = queue[0][0]
            for i in range(1, min(len(queue), 128)):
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
            prog_in = seed_prog if (seed_prog is not None and len(seed_prog) <= len(cur_best) + 3) else cur_best
            cfg_name, cfg_flags = DEEP_CFGS[cfg_idx % len(DEEP_CFGS)]
            sd = args.seed + seq * 1013 + wid * 53
            cmd = [TRIWALK_BIN, "--time", str(secs), "--seed", str(sd)] + cfg_flags
            r = subprocess.run(cmd, input=encode_block(p, prog_in), text=True, capture_output=True)
            if r.returncode != 0:
                with lock:
                    err_cnt += 1
                    done_cnt += 1
                continue
            out_prog = parse_results(r.stdout, pid)
            if out_prog:
                try:
                    n_out = machine.replay(p, out_prog)
                except Exception:
                    n_out = 10**9
                if n_out < len(cur_best):
                    g = save_win(pid, out_prog, f"{tag}|{cfg_name}")
                    if g > 0:
                        with lock:
                            for c_i in range(4):
                                queue.insert(0, (0, args.deep_secs, f"CASCADE_{pid}_{c_i+1}", pid, None, c_i))
                elif n_out == len(cur_best):
                    _, m, _ = analyze_prog(p, out_prog)
                    h = mids_hash(m)
                    with lock:
                        if h not in seen_hashes[pid]:
                            seen_hashes[pid].add(h)
                            v_new += 1
                            with ARCH_PATH.open("a") as af:
                                af.write(
                                    json.dumps(
                                        {"k": pid, "len": n_out, "ex": 0, "ov": -1, "tries": 0, "src": f"xo_{cfg_name}", "p": out_prog},
                                        separators=(",", ":"),
                                    )
                                    + "\n"
                                )
            with lock:
                done_cnt += 1
                if done_cnt % 10 == 0 or done_cnt == args.max_stage2:
                    print(
                        f"  [STAGE 2 {done_cnt}/{args.max_stage2} @ {time.time()-t0:.0f}s] total={cur_tot:,} "
                        f"(saved={start_tot-cur_tot}, wins={len(wins)}, new_V={v_new}, errs={err_cnt})",
                        flush=True,
                    )

    threads = [threading.Thread(target=worker, args=(w,)) for w in range(args.stage2_jobs)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()

    print(
        f"\n=== DONE @ {time.time()-t0:.1f}s | start={start_tot:,} -> end={cur_tot:,} (saved={start_tot-cur_tot}) | wins={len(wins)} ===",
        flush=True,
    )


if __name__ == "__main__":
    main()
