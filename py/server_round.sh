#!/usr/bin/env bash
# One full campaign round on a server, fully CLI (no notebook).
#
#   bash py/server_round.sh
#
# Knobs (environment variables):
#   PYTHON=python3            interpreter that has kaggle (only refresh needs it)
#   BIN_DIR=bin_server        where build_server_engines.sh put the engines
#   JOBS=$(nproc)             parallel engine processes
#   HW_TIME=300               seconds per puzzle for seeded hyperwalk
#   RB_TIME=300               seconds per puzzle for rb_wrs
#   TRI_TIME=0                triwalk seconds per puzzle (0 = skip)
#   LNS_TIME=60               our LNS seconds per puzzle (0 = skip)
#   IDS=data/hotwarm_ids.txt  primary puzzle set
#   HOT_IDS=data/hot_ids.txt  hot subset for rb_wrs/triwalk
#
# The round: refresh base -> mega seeds -> seeded hyperwalk -> rb_wrs ->
# optional triwalk/our-LNS -> merge + full referee replay -> submission.csv.
set -euo pipefail
cd "$(dirname "$0")/.."

PY=${PYTHON:-python3}
BIN_DIR=${BIN_DIR:-bin_server}
JOBS=${JOBS:-$(nproc 2>/dev/null || echo 8)}
HW_TIME=${HW_TIME:-300}
RB_TIME=${RB_TIME:-300}
TRI_TIME=${TRI_TIME:-0}
LNS_TIME=${LNS_TIME:-60}
IDS=${IDS:-data/hotwarm_ids.txt}
HOT=${HOT_IDS:-data/hot_ids.txt}
STAMP=$(date +%Y%m%d_%H%M)
mkdir -p best_solutions logs
LOG="logs/round_$STAMP.log"
say() { echo "$@" | tee -a "$LOG"; }

say "=== round $STAMP | jobs=$JOBS hw=${HW_TIME}s rb=${RB_TIME}s ids=$IDS ==="
[ -f "$IDS" ] || { say "!! ids file missing: $IDS"; exit 1; }
[ -f "$HOT" ] || HOT="$IDS"

# 0) rebuild best_solutions/merged_best.csv from data/ and refresh submission
say "--- refresh base ---"
"$PY" -I py/refresh.py --no-download | tee -a "$LOG"

# current best (pool + submission + past campaigns) used as the campaign base
CUR="best_solutions/current_best.csv"
"$PY" -I py/merge_final.py --out "$CUR" --extra submission.csv \
    $(ls best_solutions/*.csv 2>/dev/null | grep -v merged_best | grep -v merge_report \
       | grep -v current_best | tr '\n' ' ') >/dev/null
CUR_TOTAL=$("$PY" -I -c "import csv,json;print(sum(len(json.loads(r['program'])) for r in csv.DictReader(open('best_solutions/current_best.csv'))))")
say "campaign base: $CUR_TOTAL instructions"

# 1) mega-LNS seeds (2 per puzzle so hyperwalk can split its budget)
SEEDS="best_solutions/seeds_$STAMP.txt"
if [ -x "$BIN_DIR/mega_lns" ]; then
    say "--- mega seeds ---"
    "$PY" -I py/campaign.py --engine mega_lns --bin "$BIN_DIR/mega_lns" \
        --mega-args "48 20 2 2 29" --jobs "$JOBS" --ids "$IDS" \
        --base "$CUR" --out "$SEEDS" 2>&1 | tee -a "$LOG" || true
fi

# 2) seeded hyperwalk
if [ -x "$BIN_DIR/hyperwalk" ]; then
    say "--- hyperwalk (seeded) ---"
    if [ -s "$SEEDS" ]; then
        "$PY" -I py/campaign.py --engine hyperwalk --bin "$BIN_DIR/hyperwalk" \
            --time "$HW_TIME" --jobs "$JOBS" --ids "$IDS" --base "$CUR" \
            --seed-sets "$SEEDS" \
            --out "best_solutions/round_hw_$STAMP.csv" 2>&1 | tee -a "$LOG"
    else
        "$PY" -I py/campaign.py --engine hyperwalk --bin "$BIN_DIR/hyperwalk" \
            --time "$HW_TIME" --jobs "$JOBS" --ids "$IDS" --base "$CUR" \
            --out "best_solutions/round_hw_$STAMP.csv" 2>&1 | tee -a "$LOG"
    fi
fi

# 3) rb_wrs (joint K-target rebuild)
if [ -x "$BIN_DIR/rb_wrs" ]; then
    say "--- rb_wrs ---"
    "$PY" -I py/campaign.py --engine rb_wrs --bin "$BIN_DIR/rb_wrs" \
        --time "$RB_TIME" --jobs "$JOBS" --ids "$HOT" --base "$CUR" \
        --engine-args "--seed $((RANDOM)) --maxk 10 --beam 32" \
        --out "best_solutions/round_rb_$STAMP.csv" 2>&1 | tee -a "$LOG"
fi

# 4) optional triwalk
if [ -x "$BIN_DIR/triwalk" ] && [ "${TRI_TIME}" -gt 0 ] 2>/dev/null; then
    say "--- triwalk ---"
    "$PY" -I py/campaign.py --engine triwalk --bin "$BIN_DIR/triwalk" \
        --time "$TRI_TIME" --jobs "$JOBS" --ids "$HOT" --base "$CUR" \
        --engine-args "--cap 2 --T 0.2 --rb 0.85 --deep 0.4" \
        --out "best_solutions/round_tw_$STAMP.csv" 2>&1 | tee -a "$LOG"
fi

# 5) optional our LNS
if [ -x "$BIN_DIR/lns" ] && [ "${LNS_TIME}" -gt 0 ] 2>/dev/null; then
    say "--- our lns ---"
    "$BIN_DIR/lns" --puzzles puzzles.csv --sub "$CUR" \
        --out "best_solutions/round_lns_$STAMP.csv" --time "$LNS_TIME" \
        --threads "$JOBS" --ids "$HOT" 2>&1 | tee -a "$LOG" || true
fi

# 6) merge everything + full referee replay
say "--- merge + verify ---"
"$PY" -I py/refresh.py --no-download 2>&1 | tee -a "$LOG"
say "=== round done ==="
