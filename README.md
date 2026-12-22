# Santa 2026 — The Elf Calculator Solver

A complete, validated pipeline for the Kaggle *Santa 2026 — The Elf Calculator*
optimization competition. The score is the total number of arithmetic
instructions across 1,000 puzzles; lower is better.

## Layout

```
py/
  verify.py       exact referee (Layer 1): 48 registers, exact division,
                  positivity, value_limit, 4096-instruction and cell limits
  pool.py         scans every public program CSV under data/, re-verifies each
                  program and keeps the shortest valid one per puzzle
  pfmt.py         converts puzzles + programs to the community pfmt format
  campaign.py     parallel engine runner; validates and merges engine output
  merge_final.py  per-puzzle best-of merge + full re-verification + submission
src/
  elfcore.hpp     our C++20 core: parser, simulator, exact verifier, value-DAG
                  register scheduler (position-priority Kahn + linear-scan)
  lns.cpp         our DAG-level Large Neighborhood Search optimizer (SA):
                  rewrite / delete-and-repair / deep rebuild / retarget / GCD
                  sharing, cycle-safe via taint sets, 48-register check on wins
bin/              compiled engines (ours + public Apache-2.0 portfolio)
best_solutions/   merged program pools and campaign outputs
data/             public datasets (programs, atlas, structure analysis)
submission.csv    final verified submission
```

## Server notebook

`ElfCalculator_pipeline.ipynb` is a self-contained long-run pipeline (refresh public
pools -> compile public engines + our LNS -> mega seeds -> long campaigns -> per-puzzle
merge -> full replay -> submission.csv), resumable and configurable. See `docs/RESUME.md`.
Full project history, results and operations manual: `docs/PROGRESS.md`.

## Pipeline

1. **Baseline** — merge every public program pool (`py/pool.py`), re-verify all
   1,000 programs with the exact referee. Current merged baseline: 124,817
   instructions (the public frontier is 124,833; the live LB top-10 cutoff
   is 123,272).
2. **Campaigns** — run search engines in parallel over all puzzles
   (`py/campaign.py`), 12 threads, per-puzzle time budget; every returned
   program is re-verified before it can replace the baseline.
3. **Merge** — `py/merge_final.py` writes the per-puzzle best-of set and a
   drop-in `submission.csv`, then `py/verify.py` replays the whole file.

## Exact referee rules implemented

- 48 registers; starting values occupy registers `0..n-1`; all others undefined.
- `+ - * /`, operands read before the destination is written, aliasing allowed.
- Subtraction only when the first operand is larger; division only when exact.
- Every result is a positive integer `<= value_limit`.
- Targets count as covered when they appear in any register at any time.
- 4,096 instructions and 128 KiB per program cell.

## Engines

- `src/lns.cpp` — original implementation: a value DAG (one node per distinct
  value) is edited by delete/rewrite/rebuild moves; replacements must not depend
  on the removed value (taint set), and every improvement is scheduled into 48
  registers and replayed before it is kept.
- Public Apache-2.0 engines from the Kaggle community (credited below) are used
  as an additional search portfolio: `hyperwalk`, `mega_lns`, `triwalk`.

## Credits

Public program pools and engines are Apache-2.0 / CC0 work by the Kaggle Santa
2026 community, including (non-exhaustively): ozertuu, Ertuğrul Özer,
goodpjw2008, alexchilton, sefacicek46, raunakdey07, rosswade, georgymamarin,
ishankarnick, pablodiegoo, asteriospanoras, konbu17, kmmmvs and others credited
inside the downloaded datasets. See `data/*/README.md` and `CREDITS.md` files.
