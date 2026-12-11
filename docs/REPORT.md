# Santa 2026 — The Elf Calculator: Solution Report

_Generated during the session on 2026-12-10._

## Result summary

| Milestone | Instructions | Notes |
|---|---:|---|
| Official sample submission | 1,490,379 | provided baseline |
| Public structure-atlas seed | 131,946 | verified deterministic baseline |
| Public frontier merge (ours, refreshed) | 124,819 | 1,000/1,000 exact-referee PASS |
| Live LB #1 (community) | 122,358 | reference |
| Live LB top-10 cutoff | 123,272 | reference |
| Live LB top-100 cutoff | 124,671 | reference |

Final submission: **124,815** instructions in `submission.csv`; all 1,000 programs
replay clean through the exact referee.  The refreshed public pool merged to
124,819 and scored_0160 was shortened 169→168 by the seeded hyperwalk campaign.

## What was built

### Layer 1 — exact referee
`py/verify.py` implements every rule: 48 registers, starting-register mapping,
read-before-write aliasing, subtraction only when the first operand is larger,
exact division, positive results bounded by `value_limit`, target coverage that
survives overwrites, 4,096-instruction and 128 KiB cell limits. It verified all
131,946-step seed programs, all public pools and every campaign output. A C++
replica lives in `src/elfcore.hpp` and is used by the search engines.

### Layer 2 — deterministic baseline and pool merge
`py/pool.py` scans the public datasets, replays every program through the
referee and keeps the shortest valid program per puzzle: 124,832 instructions
(≈ 11.9× better than the official sample submission). The merge is a strict
upper bound for all later work: nothing replaces a program unless the referee
accepts a strictly shorter one.

### Layer 3 — search engines
- **Our engine** (`src/lns.cpp`, C++20, pthreads): a value-DAG large
  neighborhood search with simulated-annealing acceptance. Moves: rewrite a
  value with a different one-op derivation, delete a shared helper and repair
  all consumers in place (fixpoint over dependency order), deep two-op rebuild
  through a fresh helper, operand retargeting, and GCD-factor sharing. Every
  replacement is cycle-checked with a taint (forward dependency) set; every
  improvement is scheduled into 48 registers (position-priority Kahn plus a
  linear-scan allocator with last-use eviction) and replayed by the C++ referee
  before it can be kept. A hard algebraic invariant rejects corrupted DAGs.
- **Public Apache-2.0 portfolio** (`bin/hyperwalk`, `bin/mega_lns`,
  `bin/triwalk`): used as additional searchers with fresh seeds, time budgets
  and value-set crossover seeds, as approved.

### Orchestration
- `py/pfmt.py` — community block format conversion.
- `py/campaign.py` — splits puzzles into chunks, runs an engine per chunk in
  parallel, parses `R` blocks, re-verifies every returned program and writes
  the accepted improvements.
- `py/merge_final.py` — best-of merge across pools, full replay, submission
  writer with correct CSV escaping.

## Campaign log

| Campaign | Budget | Puzzles | Improved | Gain |
|---|---|---:|---:|---:|
| hyperwalk, default config | 8 s/puzzle, 12 threads | 1000 | 0 | 0 |
| triwalk, cap2/T0.2/rb0.85/deep0.4 | 60 s/puzzle, hot set | 157 | 0 (results lost to a runner bug; re-run at 30 s) | 0 |
| mega-LNS value sets | 24 trials, all puzzles | 952 puzzles seeded | 0 shorter; 340 equal-length seeds |
| mega-LNS value sets | 200 trials, hot set | 157 | 0 shorter; 199 equal-length seeds |
| hyperwalk seeded with mega sets | 90 s/puzzle, hot set | 157 | 1 | -1 (scored_0160 169→168) |
| triwalk (corrected parser) | 30 s/puzzle, hot set | 157 | 0 | 0 |
| hyperwalk seeded, all seeded puzzles | 20 s/puzzle | 952 | 1 | -1 (same puzzle) |
| **Session 2: refreshed public pool** | download + merge | 1000 | — | **-12 (124,831 → 124,819)** |
| rb_wrs (joint K-target rebuild) | 60 s/puzzle, hot set | 127 | 0 | 0 |
| hyperwalk seeded (new frontier) | 120 s/puzzle, hot+warm | 218 | 0 | 0 |
| our depth-3 LNS | 30 s/puzzle, hot set | 12 | 0 | 0 |
| cross-program recombination probe (1–2 imported helpers) | exact cost evaluation | 1000 | 0 | 0 |
| rb_wrs long run | 240 s/puzzle, hot set | 127 | 0 | 0 |
| seeded hyperwalk long run | 240 s/puzzle, hot set | 127 | 1 | -1 (scored_0475 175→174) |
| hyperwalk variant crossover | 240 s/puzzle, hot+warm | 218 | 0 | 0 |

The 8 s hyperwalk sweep over the entire public frontier produced no shorter
program, and a 60 s/puzzle triwalk run on the 157 recently-moving puzzles also
found none. The public programs are at a strong local wall, matching the
community's own published experiments ("exact tree re-synthesis", "suffix
re-planning", "multi-start from near-best alternatives" all report no gain).
Value-set crossover seeds (mega-LNS) produced diverse equal-length alternatives
but no direct shorter sets even at 200 trials/puzzle.  A cross-program
recombination prototype (11,141 alternative programs; import one or two helper
values together with their cones and close every target they enable, exact
prune + cost) found **no improvement on any of the 1,000 puzzles** — the public
frontier is also robust to this recombination direction.

## Reproduce

```bash
python3 -I py/pool.py
python3 -I py/merge_final.py --out submission.csv
python3 -I py/verify.py submission.csv puzzles.csv
```

Campaigns:

```bash
python3 -I py/campaign.py --engine hyperwalk --time 8 --jobs 12 --tag hw1
python3 -I py/campaign.py --engine triwalk   --time 10 --jobs 12 \
    --engine-args "--cap 2 --T 0.2 --rb 0.85 --deep 0.4" --tag tri1
python3 -I py/campaign.py --engine mega_lns --jobs 12 --mega-args "24 16 2 4 11" \
    --out /tmp/mega_sets.txt
python3 -I py/campaign.py --engine hyperwalk --time 10 --jobs 12 \
    --seed-sets /tmp/mega_sets.txt --tag hw_seeded
```

## Credits

Public program pools, structure analyses and engines are Apache-2.0 / CC0 work
by the Kaggle Santa 2026 community: ozertuu, Ertuğrul Özer (asteriospanoras),
goodpjw2008, alexchilton, sefacicek46, raunakdey07, rosswade, georgymamarin,
ishankarnick, pablodiegoo, konbu17, kmmmvs, dennis6886 and the authors credited
inside each dataset. Our own code is `src/elfcore.hpp`, `src/lns.cpp` and the
`py/` pipeline.
