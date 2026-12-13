# Santa 2026 Solver: programs and source

Referee-checked programs for all 1,000 puzzles of the Kaggle competition *Santa 2026 - The Elf Calculator*, plus the C++ and Python source of a from-scratch solver and optimizer.

| File | Total instructions | Contents |
|---|---|---|
| `frontier_programs.csv` | **124,546** | `id,program`: best-of merge of public Apache 2.0 program collections, re-verified. A drop-in `submission.csv`. |
| `elf_solver_programs.csv` | 169,463 | `id,program`: produced only by the from-scratch solver and optimizers in this dataset |
| `program_lengths.csv` | | per-puzzle lengths of both files, number of targets, mean target size and value_limit in bits |
| `elf_solver.cpp` | | backward beam-search solver with a shared value pool and LRU register eviction; the backward search stops when it meets forward tables of values one or two instructions from the pool (a meet-in-the-middle finish) |
| `elf_lns.cpp` | | destroy-and-rebuild (LNS) optimizer for existing programs |
| `elf_helper_elim.cpp` | | helper-elimination pass: removes an intermediate value by re-deriving all its users from other values |
| `santa2026_elf_solver.py` | | Python utility: exact referee, embedded solver, multi-config runner, merge and submission helpers |

Every program in both CSVs has been replayed with an exact referee (48 registers, exact division, values in 1..value_limit, at most 4,096 instructions, every target produced). Invalid programs: 0.

## Quick start

```python
import pandas as pd
pd.read_csv('/kaggle/input/santa-2026-solver/frontier_programs.csv').to_csv('submission.csv', index=False)
```

## Credits

`frontier_programs.csv` comes mostly from ozertuu's dataset *santa-2026-verified-programs* (Apache 2.0), which aggregates programs from Su-YongAn, goodpjw2008, Elias T.-H. Shieh, Catalyst, Hillside Collective, alex chilton, Jemin Morabiya, Asterios Panoras and others, all credited in ozertuu's notebook. Shorter programs for 27 puzzles come from the output of goodpjw2008's notebook *Santa 2026 | Triwalk Live Annealing* (LB 125,232, 125,231, 125,214 and 125,213 versions). scored_0281 comes from the Hillside Collective dataset *hillside-santa-2026-frontier* (R66). scored_0527 (195) was shortened by this dataset's author with the triwalk engine. scored_0408 (goodpjw2008, Triwalk LB 125,135) and scored_0986 (Hillside Collective, Hillside Open Frontier Verified) were picked up via dennis6886's notebook *Santa 2026 · 125,133-step public program merge* (Apache 2.0). Shorter programs for 66 puzzles come from eldlabl0's notebook *Santa likes Elfs* (Apache 2.0; its verified `submission.csv` bank, 124,833 total). Shorter programs for 165 puzzles come from zhurunda's dataset *santa-2026-verified-frontier-programs* (verified `submission.csv`, 124,546 total), shared through the notebook *Santa 2026 | 48-Register Wall & Live-Range Atlas* (Apache 2.0). The solver, optimizers, referee and `elf_solver_programs.csv` are original work.

License: Apache 2.0.
