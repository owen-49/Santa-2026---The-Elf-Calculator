#!/usr/bin/env python3
"""
DEEP 7-AXIS FORENSIC X-RAY OF ALL 1,000 SANTA 2026 PUZZLES (AT 125,284).
Computes intrinsic number-theoretic, DAG, bit-trajectory, 48-register liveness,
MST target-diff, twin-puzzle peer anomalies, and historical velocity metrics
for EVERY SINGLE ONE of the 1,000 puzzles.
"""
import collections
import csv
import json
import math
import os
import statistics
import sys

sys.path.insert(0, "/Users/sefa/Desktop/KaggleHub")
import machine

PUZZLES_PATH = "/Users/sefa/Desktop/KaggleHub/puzzles.csv"
SUB_CUR = "/Users/sefa/Desktop/KaggleHub/submission_125284.csv"
SUB_PREV = "/Users/sefa/Desktop/KaggleHub/submission_126613.csv"
SUB_OLD = "/Users/sefa/Desktop/KaggleHub/submission_127980.csv"
SUB_INIT = "/Users/sefa/Desktop/KaggleHub/submission_136809.csv"
FAM_CSV = "/tmp/harvest_ds/pjw/families.csv"
OUT_CSV = "/Users/sefa/Desktop/KaggleHub/santa_135000_devam/experiments/target_128000/work/forensic_1000.csv"


def load_families():
    fam = {}
    if os.path.exists(FAM_CSV):
        with open(FAM_CSV) as f:
            for r in csv.DictReader(f):
                pid = r.get("id") or r.get("puzzle_id") or list(r.values())[0]
                fl = r.get("family") or r.get("fam") or list(r.values())[1]
                fam[pid] = fl
    return fam


def mst_diff_bits(targets):
    """Prim MST over targets using edge weight = bit_length(|Ti - Tj|) vs root bit_length(Ti)."""
    m = len(targets)
    if m == 0:
        return 0.0, 0.0, 0
    # Node 0..m-1 are targets, node m is virtual origin 0 (weight = bit_length(Ti))
    in_tree = [False] * (m + 1)
    in_tree[m] = True
    dist = [t.bit_length() for t in targets] + [0]
    from_target = [False] * m
    total_mst_bits = 0
    diff_edges = 0
    for _ in range(m):
        u = -1
        best = 10**9
        for i in range(m):
            if not in_tree[i] and dist[i] < best:
                best = dist[i]
                u = i
        in_tree[u] = True
        total_mst_bits += best
        if from_target[u]:
            diff_edges += 1
        tu = targets[u]
        for v in range(m):
            if not in_tree[v]:
                d = abs(tu - targets[v])
                b = d.bit_length() if d > 0 else 0
                if b < dist[v]:
                    dist[v] = b
                    from_target[v] = True
    raw_bits = sum(t.bit_length() for t in targets)
    return raw_bits, total_mst_bits, diff_edges


def gcd_structure(targets):
    """Detect hidden GCD among targets and pairwise target differences."""
    m = len(targets)
    if m < 2:
        return 1, 1, 0.0
    # Pairwise target GCDs
    max_tgcd = 1
    big_gcd_pairs = 0
    ts = sorted(targets)
    for i in range(m):
        for j in range(i + 1, m):
            g = math.gcd(ts[i], ts[j])
            if g > max_tgcd:
                max_tgcd = g
            if g >= 16:
                big_gcd_pairs += 1
    # Pairwise difference GCDs (arithmetic progression / shared modulus M)
    diffs = [ts[i + 1] - ts[i] for i in range(m - 1) if ts[i + 1] > ts[i]]
    max_dgcd = 1
    if len(diffs) >= 2:
        # Check GCD of consecutive diffs and sampled pairs
        g_all = diffs[0]
        for d in diffs[1:]:
            g_all = math.gcd(g_all, d)
        max_dgcd = g_all
        # Also check pairwise diff GCDs (in case two clusters share a modulus)
        for i in range(min(len(diffs), 20)):
            for j in range(i + 1, min(len(diffs), 20)):
                g = math.gcd(diffs[i], diffs[j])
                if g > max_dgcd:
                    max_dgcd = g
    pair_frac = big_gcd_pairs / max(1, m * (m - 1) // 2)
    return max_tgcd.bit_length(), max_dgcd.bit_length(), pair_frac


def analyze_program(p, prog):
    n = len(prog)
    ns = len(p.seeds)
    T = set(p.targets)
    S = set(p.seeds)
    maxT = max(p.targets)
    maxB = maxT.bit_length()

    # Exact replay tracking unique values, DAG edges, register liveness
    regs = list(p.seeds) + [None] * (p.slots - ns)
    # Track node index (0..ns-1 seeds, ns..ns+n-1 instructions)
    reg_node = list(range(ns)) + [-1] * (p.slots - ns)
    step_nodes = []  # (op, a_node, b_node, val, a_val, b_val)
    val_first_node = {}
    for i, s in enumerate(p.seeds):
        if s not in val_first_node:
            val_first_node[s] = i

    unique_non_seed = set()
    recompute_cnt = 0
    ops_cnt = collections.Counter()
    overshoot_cnt = 0
    nontriv_div = 0

    for idx, (op, a, b, d) in enumerate(prog):
        va, vb = regs[a], regs[b]
        na, nb = reg_node[a], reg_node[b]
        v = va + vb if op == "+" else va - vb if op == "-" else va * vb if op == "*" else va // vb
        regs[d] = v
        node_id = ns + idx
        reg_node[d] = node_id
        step_nodes.append((op, na, nb, v, va, vb))
        ops_cnt[op] += 1
        if op == "/" and not (va == vb):
            nontriv_div += 1
        if v > maxT:
            overshoot_cnt += 1
        if v in S or v in unique_non_seed:
            recompute_cnt += 1
        else:
            unique_non_seed.add(v)
            val_first_node[v] = node_id

    # Liveness across instructions
    total_nodes = ns + n
    last_use = [-1] * total_nodes
    use_cnt = [0] * total_nodes
    for idx, (op, na, nb, v, va, vb) in enumerate(step_nodes):
        last_use[na] = idx
        last_use[nb] = idx
        use_cnt[na] += 1
        if nb != na:
            use_cnt[nb] += 1

    # Simulate exact live count at each instruction
    live = sum(1 for i in range(ns) if last_use[i] >= 0)
    peak_live = live
    steps_ge46 = 0
    steps_eq48 = 0
    die_at = collections.defaultdict(int)
    for i in range(ns):
        if last_use[i] >= 0:
            die_at[last_use[i]] += 1
    for idx in range(n):
        need = live - die_at[idx] + 1
        if need > peak_live:
            peak_live = need
        if need >= 46:
            steps_ge46 += 1
        if need >= 48:
            steps_eq48 += 1
        live -= die_at[idx]
        nid = ns + idx
        if last_use[nid] > idx:
            live += 1
            die_at[last_use[nid]] += 1

    # Dead instructions (not target and never used)
    dead_cnt = 0
    for idx, (op, na, nb, v, va, vb) in enumerate(step_nodes):
        nid = ns + idx
        if use_cnt[nid] == 0 and v not in T:
            dead_cnt += 1

    # Backward cone per target (using value-level DAG to be clean)
    # Build value -> (a_val, b_val, op) from first occurrence
    val_parents = {}
    for op, na, nb, v, va, vb in step_nodes:
        if v not in S and v not in val_parents:
            val_parents[v] = (va, vb, op)

    val_to_targets = collections.defaultdict(set)
    target_cones = {}
    for t in p.targets:
        if t in S:
            continue
        vis = set()
        st = [t]
        while st:
            u = st.pop()
            if u in vis or u in S:
                continue
            vis.add(u)
            if u in val_parents:
                pa, pb, _ = val_parents[u]
                st.append(pa)
                st.append(pb)
        target_cones[t] = vis
        for u in vis:
            val_to_targets[u].add(t)

    # Private cone size per target (nodes whose ONLY target descendant is t, excluding t itself)
    priv_per_t = []
    shared2_nodes = 0
    shared3p_nodes = 0
    priv_total_non_t = 0
    for u, tset in val_to_targets.items():
        if u in T:
            continue
        if len(tset) == 1:
            priv_total_non_t += 1
        elif len(tset) == 2:
            shared2_nodes += 1
        else:
            shared3p_nodes += 1
    for t, cone in target_cones.items():
        pr = sum(1 for u in cone if u != t and len(val_to_targets[u]) == 1)
        priv_per_t.append(pr)

    # Fanout of non-target computed values
    val_fanout = collections.Counter()
    for v, (pa, pb, _) in val_parents.items():
        val_fanout[pa] += 1
        if pb != pa:
            val_fanout[pb] += 1
    nt_vals = [v for v in val_parents if v not in T]
    fan1 = sum(1 for v in nt_vals if val_fanout[v] == 1)
    fan2 = sum(1 for v in nt_vals if val_fanout[v] == 2)
    fan3p = sum(1 for v in nt_vals if val_fanout[v] >= 3)

    # BIT-TRAJECTORY ZONES (relative to maxB!)
    # low: <= 0.35*maxB | half: (0.35..0.58]*maxB | deadzone: (0.58..0.92]*maxB | high: >0.92*maxB
    z_low = z_half = z_dead = z_high = 0
    for v in nt_vals:
        r_b = v.bit_length() / max(1, maxB)
        if r_b <= 0.35:
            z_low += 1
        elif r_b <= 0.58:
            z_half += 1
        elif r_b <= 0.92:
            z_dead += 1
        else:
            z_high += 1

    # How are targets closed?
    close_bilinear = 0   # T = P +- R where P is a product of two ~half-width nums (both operands <= 0.65*maxB)
    close_mul_direct = 0 # T = A * B
    close_tdiff = 0      # T = other_target +- delta
    close_add_small = 0  # T = high +- low (<=0.58*maxB)
    close_div = 0
    for t in p.targets:
        if t not in val_parents:
            continue
        pa, pb, op = val_parents[t]
        if op == "*":
            close_mul_direct += 1
        elif op == "/":
            close_div += 1
        else:
            if pa in T or pb in T:
                close_tdiff += 1
            big_op, sml_op = (pa, pb) if pa >= pb else (pb, pa)
            if big_op in val_parents and val_parents[big_op][2] == "*":
                ga, gb, _ = val_parents[big_op]
                if max(ga.bit_length(), gb.bit_length()) <= 0.65 * maxB:
                    close_bilinear += 1
            if sml_op.bit_length() <= 0.58 * maxB:
                close_add_small += 1

    # Check if targets use a shared final operand (like scored_0051's 82610520)
    final_op_use = collections.Counter()
    for t in p.targets:
        if t in val_parents:
            pa, pb, _ = val_parents[t]
            final_op_use[pa] += 1
            if pb != pa:
                final_op_use[pb] += 1
    shared_final_ops = sum(1 for v, c in final_op_use.items() if c >= 2)

    return {
        "n": n,
        "recompute": recompute_cnt,
        "dead": dead_cnt,
        "peak_live": peak_live,
        "pct_ge46": round(100.0 * steps_ge46 / max(1, n), 1),
        "steps_eq48": steps_eq48,
        "add": ops_cnt["+"],
        "sub": ops_cnt["-"],
        "mul": ops_cnt["*"],
        "div": ops_cnt["/"],
        "nontriv_div": nontriv_div,
        "overshoot": overshoot_cnt,
        "nt_vals": len(nt_vals),
        "fan1": fan1,
        "fan2": fan2,
        "fan3p": fan3p,
        "priv_non_t": priv_total_non_t,
        "shared2": shared2_nodes,
        "shared3p": shared3p_nodes,
        "priv_mean": round(statistics.mean(priv_per_t), 2) if priv_per_t else 0.0,
        "priv_max": max(priv_per_t) if priv_per_t else 0,
        "z_low": z_low,
        "z_half": z_half,
        "z_dead": z_dead,
        "z_high": z_high,
        "dead_ratio": round(z_dead / max(1, len(nt_vals)), 3),
        "half_ratio": round(z_half / max(1, len(nt_vals)), 3),
        "close_bilin": close_bilinear,
        "close_mul": close_mul_direct,
        "close_tdiff": close_tdiff,
        "close_div": close_div,
        "shared_final_ops": shared_final_ops,
    }


def main():
    plist = machine.load_puzzles(PUZZLES_PATH)
    fams = load_families()
    p_cur = machine.load_programs(SUB_CUR)
    p_prev = machine.load_programs(SUB_PREV)
    p_old = machine.load_programs(SUB_OLD)
    p_init = machine.load_programs(SUB_INIT)

    rows = []
    for p in plist:
        pid = p.id
        st = analyze_program(p, p_cur[pid])
        tbits = [t.bit_length() for t in p.targets]
        sbits = [s.bit_length() for s in p.seeds]
        raw_bits, mst_bits, mst_edges = mst_diff_bits(p.targets)
        tgcd_b, dgcd_b, gcd_pf = gcd_structure(p.targets)

        n_cur = len(p_cur[pid])
        n_prev = len(p_prev[pid])
        n_old = len(p_old[pid])
        n_init = len(p_init[pid])

        # Exact 48-reg random entropy floor: sum(log2(T_i)) / 12.14, bounded below by |T \ S|
        nt_non_s = sum(1 for t in p.targets if t not in set(p.seeds))
        entropy_bits = sum(math.log2(t) for t in p.targets if t > 1)
        floor48 = max(nt_non_s, int(math.ceil(entropy_bits / 12.13955)))
        bits_per_op = round(entropy_bits / max(1, n_cur), 2)
        ops_per_t = round(n_cur / max(1, len(p.targets)), 2)

        row = {
            "id": pid,
            "family": fams.get(pid, "unknown"),
            "n_seeds": len(p.seeds),
            "max_sbit": max(sbits),
            "n_targets": len(p.targets),
            "min_tbit": min(tbits),
            "med_tbit": int(statistics.median(tbits)),
            "max_tbit": max(tbits),
            "lim_bit": p.limit.bit_length(),
            "entropy_bits": round(entropy_bits, 1),
            "floor48": floor48,
            "gap48": n_cur - floor48,
            "bits_per_op": bits_per_op,
            "ops_per_t": ops_per_t,
            "raw_bits": raw_bits,
            "mst_bits": mst_bits,
            "mst_save_bits": raw_bits - mst_bits,
            "mst_diff_edges": mst_edges,
            "tgcd_b": tgcd_b,
            "dgcd_b": dgcd_b,
            "gcd_pair_frac": round(gcd_pf, 3),
            "n_init": n_init,
            "n_old": n_old,
            "n_prev": n_prev,
            "n_cur": n_cur,
            "drop_total": n_init - n_cur,
            "drop_recent": n_prev - n_cur,
            "drop_mid": n_old - n_prev,
        }
        row.update(st)
        rows.append(row)

    os.makedirs(os.path.dirname(OUT_CSV), exist_ok=True)
    with open(OUT_CSV, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    print(f"=== FORENSIC X-RAY COMPLETE: 1,000 PUZZLES | TOTAL = {sum(r['n_cur'] for r in rows):,} ===")
    print(f"Saved full per-puzzle table to {OUT_CSV}\n")

    # 1. FAMILY BREAKDOWN
    by_fam = collections.defaultdict(list)
    for r in rows:
        by_fam[r["family"]].append(r)
    print("--- 1. FAMILY BREAKDOWN AT 125,284 ---")
    hdr = f"{'Family':15s} {'N':>4s} {'CurOps':>8s} {'Floor48':>8s} {'Gap48':>7s} {'b/op':>5s} {'DropRec':>7s} {'DeadZ':>6s} {'HalfZ':>6s} {'PrivNT':>7s} {'Recomp':>6s} {'Pk48':>5s}"
    print(hdr)
    for fam, rs in sorted(by_fam.items(), key=lambda kv: -sum(x["n_cur"] for x in kv[1])):
        cur = sum(x["n_cur"] for x in rs)
        fl = sum(x["floor48"] for x in rs)
        eb = sum(x["entropy_bits"] for x in rs)
        dr = sum(x["drop_recent"] for x in rs)
        dz = sum(x["z_dead"] for x in rs)
        hz = sum(x["z_half"] for x in rs)
        pr = sum(x["priv_non_t"] for x in rs)
        rc = sum(x["recompute"] for x in rs)
        p48 = sum(1 for x in rs if x["peak_live"] >= 48)
        print(f"{fam:15s} {len(rs):4d} {cur:8,d} {fl:8,d} {cur-fl:+7,d} {eb/cur:5.2f} {-dr:+7d} {dz:6d} {hz:6d} {pr:7d} {rc:6d} {p48:5d}")

    # 2. FINE-GRAINED ARCHETYPE MATRIX: (family, n_targets, max_tbit bucket)
    print("\n--- 2. FINE-GRAINED SUB-REGIME DISTRIBUTION (ALL 1,000 PUZZLES) ---")
    by_sub = collections.defaultdict(list)
    for r in rows:
        tb = (r["max_tbit"] // 10) * 10
        ntb = r["n_targets"] if r["n_targets"] in (1, 2, 4, 8, 16, 20, 24, 30, 32) else (r["n_targets"] // 10) * 10
        by_sub[(r["family"], ntb, tb)].append(r)
    print(f"{'Fam':14s} {'nT':>3s} {'B':>3s} {'Cnt':>4s} {'SumOps':>7s} {'Min':>4s} {'Med':>5s} {'Max':>4s} {'Spread':>6s} {'b/op':>5s} {'Priv/T':>6s} {'Dead%':>6s} {'Half%':>6s} {'DropR':>6s} {'Pk48%':>6s}")
    for key, rs in sorted(by_sub.items(), key=lambda kv: -sum(x["n_cur"] for x in kv[1]))[:28]:
        fam, ntb, tb = key
        ns_l = [x["n_cur"] for x in rs]
        eb = sum(x["entropy_bits"] for x in rs)
        tot = sum(ns_l)
        pm = statistics.mean(x["priv_mean"] for x in rs)
        dp = 100.0 * sum(x["z_dead"] for x in rs) / max(1, sum(x["nt_vals"] for x in rs))
        hp = 100.0 * sum(x["z_half"] for x in rs) / max(1, sum(x["nt_vals"] for x in rs))
        dr = sum(x["drop_recent"] for x in rs)
        p48 = 100.0 * sum(1 for x in rs if x["peak_live"] >= 48) / len(rs)
        print(f"{fam:14s} {ntb:3d} {tb:3d} {len(rs):4d} {tot:7,d} {min(ns_l):4d} {statistics.median(ns_l):5.1f} {max(ns_l):4d} {max(ns_l)-min(ns_l):6d} {eb/tot:5.2f} {pm:6.2f} {dp:5.1f}% {hp:5.1f}% {-dr:+6d} {p48:5.1f}%")

    # 3. TWIN-PUZZLE ANOMALY ANALYSIS (Exact same family + n_targets + max_tbit + n_seeds!)
    print("\n--- 3. TWIN-PUZZLE ANOMALIES (IDENTICAL SPECS, HUGE COST SPREAD!) ---")
    twins = collections.defaultdict(list)
    for r in rows:
        twins[(r["family"], r["n_targets"], round(r["max_tbit"] / 5) * 5)].append(r)
    anomalies = []
    twin_excess_sum = collections.Counter()
    for key, rs in twins.items():
        if len(rs) < 5:
            continue
        ns_l = sorted(x["n_cur"] for x in rs)
        p10 = ns_l[max(0, len(ns_l) // 10)]
        p25 = ns_l[len(ns_l) // 4]
        med = statistics.median(ns_l)
        for x in rs:
            if x["n_cur"] > p10:
                twin_excess_sum[key[0]] += (x["n_cur"] - p10)
            if x["n_cur"] - p10 >= 8:
                anomalies.append((x["n_cur"] - p10, x, p10, med))
    print("Total instructions ABOVE twin-group P10 (10th percentile) by family:")
    for fam, ex in twin_excess_sum.most_common():
        print(f"  {fam:15s}: +{ex:,d} ops above own twin-group P10")
    print(f"  TOTAL ABOVE P10: +{sum(twin_excess_sum.values()):,d} ops")

    anomalies.sort(key=lambda t: -t[0])
    print("\nTop 20 Most Bloated Outliers vs Exact Twins (cur - P10):")
    for diff, x, p10, med in anomalies[:20]:
        print(
            f"  {x['id']} ({x['family']:12s} nT={x['n_targets']:2d} B={x['max_tbit']:2d} nS={x['n_seeds']}): "
            f"cur={x['n_cur']:3d} vs P10={p10:3d} (med={med:5.1f}, +{diff:2d}) | dropRec={-x['drop_recent']:+3d} | "
            f"dead={x['z_dead']:2d}({x['dead_ratio']*100:4.1f}%) half={x['z_half']:3d} | priv/T={x['priv_mean']:.2f} | pk={x['peak_live']} | bil={x['close_bilin']}"
        )

    # 4. CORRELATION CHECK INSIDE INDEPENDENT & SHARED: WHAT DISTINGUISHES SHORT TWINS FROM LONG TWINS?
    print("\n--- 4. SHORT vs LONG TWINS ANATOMY (WHAT MAKES A PUZZLE 10-15 OPS SHORTER?) ---")
    for fam in ["independent", "shared", "mixed", "multiplicative"]:
        sub = [r for r in rows if r["family"] == fam and r["max_tbit"] >= 35]
        if len(sub) < 10:
            continue
        # Compare within-twin residual (n_cur - twin_med)
        tw_med = {}
        for key, rs in twins.items():
            if key[0] == fam:
                tw_med[key] = statistics.median(x["n_cur"] for x in rs)
        good = []
        bad = []
        for r in sub:
            key = (r["family"], r["n_targets"], round(r["max_tbit"] / 5) * 5)
            res = r["n_cur"] - tw_med.get(key, r["n_cur"])
            if res <= -3:
                good.append(r)
            elif res >= 3:
                bad.append(r)
        if good and bad:
            def avg(lst, k): return statistics.mean(x[k] for x in lst)
            print(f"  [{fam:14s}] SHORT (<=med-3, n={len(good):2d}) vs LONG (>=med+3, n={len(bad):2d}):")
            print(f"    avg_n: {avg(good,'n_cur'):.1f} vs {avg(bad,'n_cur'):.1f} | dropRec: {avg(good,'drop_recent'):.1f} vs {avg(bad,'drop_recent'):.1f}")
            print(f"    dead_ratio: {avg(good,'dead_ratio')*100:.1f}% vs {avg(bad,'dead_ratio')*100:.1f}% | half_ratio: {avg(good,'half_ratio')*100:.1f}% vs {avg(bad,'half_ratio')*100:.1f}%")
            print(f"    priv_non_t: {avg(good,'priv_non_t'):.1f} vs {avg(bad,'priv_non_t'):.1f} | shared3p: {avg(good,'shared3p'):.1f} vs {avg(bad,'shared3p'):.1f}")
            print(f"    fan1: {avg(good,'fan1'):.1f} vs {avg(bad,'fan1'):.1f} | fan3p: {avg(good,'fan3p'):.1f} vs {avg(bad,'fan3p'):.1f} | close_bilin: {avg(good,'close_bilin'):.1f} vs {avg(bad,'close_bilin'):.1f}")
            print(f"    peak_live: {avg(good,'peak_live'):.1f} vs {avg(bad,'peak_live'):.1f} | pct_ge46: {avg(good,'pct_ge46'):.1f}% vs {avg(bad,'pct_ge46'):.1f}% | overshoot: {avg(good,'overshoot'):.2f} vs {avg(bad,'overshoot'):.2f}")

    # 5. REGISTER WALL, RECOMPUTATION, DEAD CODE, AND UNEXPLOITED STRUCTURE
    print("\n--- 5. HARDWARE & STRUCTURAL DIAGNOSTICS ACROSS ALL 1,000 PUZZLES ---")
    recomp_p = [r for r in rows if r["recompute"] > 0]
    dead_p = [r for r in rows if r["dead"] > 0]
    pk48_p = [r for r in rows if r["peak_live"] >= 48]
    pk46_p = [r for r in rows if r["peak_live"] >= 46]
    pk_lt40 = [r for r in rows if r["peak_live"] < 40]
    print(f"  Recomputation tax > 0 : {len(recomp_p)} puzzles (total recompute ops = {sum(r['recompute'] for r in recomp_p)})")
    if recomp_p:
        for r in sorted(recomp_p, key=lambda x: -x["recompute"])[:10]:
            print(f"    {r['id']} ({r['family']}): len={r['n_cur']} recomp={r['recompute']} pk={r['peak_live']}")
    print(f"  Dead instructions > 0 : {len(dead_p)} puzzles")
    print(f"  Peak live == 48       : {len(pk48_p)} puzzles (sum ops = {sum(r['n_cur'] for r in pk48_p):,})")
    print(f"  Peak live >= 46       : {len(pk46_p)} puzzles (sum ops = {sum(r['n_cur'] for r in pk46_p):,})")
    print(f"  Peak live < 40 (slack): {len(pk_lt40)} puzzles (sum ops = {sum(r['n_cur'] for r in pk_lt40):,})")

    # 6. UNEXPLOITED MST TARGET-DIFF & HIDDEN GCD CHECK
    print("\n--- 6. UNEXPLOITED TARGET-DIFF (MST) & HIDDEN GCD CHECK ---")
    # Puzzles where MST saves >= 15% of total target bits AND close_tdiff is low!
    mst_opps = []
    for r in rows:
        if r["raw_bits"] >= 200:
            pct = 100.0 * r["mst_save_bits"] / r["raw_bits"]
            if pct >= 10.0:
                mst_opps.append((pct, r["mst_save_bits"], r))
    mst_opps.sort(key=lambda x: -x[1])
    print(f"  Puzzles where Target-Diff MST saves >= 10% of target bits: {len(mst_opps)}")
    for pct, sb, r in mst_opps[:12]:
        print(f"    {r['id']} ({r['family']:12s} nT={r['n_targets']:2d} B={r['max_tbit']:2d}): MST saves {sb:4d} bits ({pct:4.1f}%, {r['mst_diff_edges']} edges) | cur_close_tdiff={r['close_tdiff']} | n={r['n_cur']}")

    # High-deadzone independent puzzles that got ZERO drop in Su-YongAn!
    unrebuilt_ind = [r for r in rows if r["family"] == "independent" and r["drop_recent"] == 0 and r["max_tbit"] >= 35]
    rebuilt_ind = [r for r in rows if r["family"] == "independent" and r["drop_recent"] >= 5 and r["max_tbit"] >= 35]
    print(f"\n--- 7. INDEPENDENT PUZZLES (B>=35): UNREBUILT (dropRec==0) vs REBUILT (dropRec>=5) ---")
    print(f"  Unrebuilt count={len(unrebuilt_ind)}, sum_ops={sum(r['n_cur'] for r in unrebuilt_ind):,}, avg_b/op={sum(r['entropy_bits'] for r in unrebuilt_ind)/max(1,sum(r['n_cur'] for r in unrebuilt_ind)):.2f}, avg_dead%={100*sum(r['z_dead'] for r in unrebuilt_ind)/max(1,sum(r['nt_vals'] for r in unrebuilt_ind)):.1f}%, avg_half%={100*sum(r['z_half'] for r in unrebuilt_ind)/max(1,sum(r['nt_vals'] for r in unrebuilt_ind)):.1f}%")
    print(f"  Rebuilt   count={len(rebuilt_ind)}, sum_ops={sum(r['n_cur'] for r in rebuilt_ind):,}, avg_b/op={sum(r['entropy_bits'] for r in rebuilt_ind)/max(1,sum(r['n_cur'] for r in rebuilt_ind)):.2f}, avg_dead%={100*sum(r['z_dead'] for r in rebuilt_ind)/max(1,sum(r['nt_vals'] for r in rebuilt_ind)):.1f}%, avg_half%={100*sum(r['z_half'] for r in rebuilt_ind)/max(1,sum(r['nt_vals'] for r in rebuilt_ind)):.1f}%")

    # Also check ALL 1,000 puzzles by ops/target & bits/op worst offenders
    print("\n--- 8. WORST BITS/OP EFFICIENCY PUZZLES (n_cur >= 80) ---")
    eff = [r for r in rows if r["n_cur"] >= 80]
    eff.sort(key=lambda r: r["bits_per_op"])
    for r in eff[:15]:
        print(f"  {r['id']} ({r['family']:14s} nT={r['n_targets']:2d} B={r['max_tbit']:2d} nS={r['n_seeds']}): cur={r['n_cur']:3d} fl48={r['floor48']:3d} gap={r['gap48']:+3d} b/op={r['bits_per_op']:4.2f} dead%={r['dead_ratio']*100:4.1f}% half%={r['half_ratio']*100:4.1f}% pk={r['peak_live']} dropR={-r['drop_recent']:+3d}")


if __name__ == "__main__":
    main()
