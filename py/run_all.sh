#!/bin/bash
# Reproduce the full Santa 2026 pipeline (baseline merge -> campaigns -> submission).
set -e
cd "$(dirname "$0")/.."

echo "== 1. merge every public program pool =="
python3 -I py/pool.py

echo "== 2. campaigns (each ~12 core-minutes per 8s/puzzle) =="
python3 -I py/campaign.py --engine hyperwalk --time 8  --jobs 12 --tag hw1
python3 -I py/campaign.py --engine triwalk   --time 10 --jobs 12 \
    --engine-args "--cap 2 --T 0.2 --rb 0.85 --deep 0.4" --tag tri1 \
    --out best_solutions/triwalk_out.csv

python3 -I py/campaign.py --engine mega_lns --jobs 12 --mega-args "24 16 2 4 11" \
    --out /tmp/mega_sets.txt --tag mega1
python3 -I py/campaign.py --engine hyperwalk --time 10 --jobs 12 \
    --seed-sets /tmp/mega_sets.txt --tag hw_seeded \
    --out best_solutions/hw_seeded_out.csv

echo "== 3. final merge + verification =="
python3 -I py/merge_final.py --out submission.csv \
    --extra best_solutions/campaign_out.csv \
            best_solutions/triwalk_out.csv \
            best_solutions/hw_seeded_out.csv
python3 -I py/verify.py submission.csv puzzles.csv
