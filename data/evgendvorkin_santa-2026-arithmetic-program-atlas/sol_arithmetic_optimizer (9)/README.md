# SOL Arithmetic Optimizer

Experimental, independently authored arithmetic-program optimizer for Santa 2026. The Atlas portfolio contains 125,250 instructions from public-source programs; the optimizer is separate and did not produce the imported frontier improvement. No better competition score is claimed.

## Methods

- `sol_tape.cpp`: deletion and suffix repair on physical registers.
- `window_exact.cpp`: bounded replacement of short instruction windows with at most two operations, preserving live-out values and targets. Not a global optimality proof.
- `lineage_pool.py`: independently implemented diverse seed selector. It replays donor programs and greedily maximizes the minimum Jaccard distance between non-target intermediate-value sets, penalized by excess instruction count. Optional donor tapes up to five instructions longer are retained; alternatives with identical value fingerprints are skipped. Inspiration: GoodPJW's documented alternate-lineage approach; no external solver code is included.
- `graph_cut.py`: independent fixed-order SSA joint cut, rewire every direct consumer of a deleted helper using previously computed values, prune dead branches, and reallocate registers by exact last use. It does not insert new helper values or reorder nodes, so its coverage is limited. Inspired by the documented shared-helper joint-cut idea in the supplied research archive, independently implemented.
- `reorder_cut.py`: joint helper removal using alternative operand pairs from anywhere in the graph, exact cycle rejection, target-closure pruning and bounded pressure-aware topological scheduling. Does not introduce new numerical values; not an exhaustive scheduler.
- `shared_helper.py`: bounded two-helper resynthesis. For two single-consumer non-target helpers, derive a common new numerical value by intersecting inverse arithmetic recipes, synthesize it from the shared prefix, rewire both consumers, prune dead nodes and allocate registers. Fixed order, one recipe per inverse value and at most four construction candidates; incomplete search. Synthetic 4→3 passed.
- `cone_resynth.py`: independently implemented exclusive-cone resynthesis, motivated by the supplied exclusive-cone / DAG research. Finds removable, possibly noncontiguous SSA ancestors of any root, uses inverse root recipes and forward pair enumeration over earlier historical values, inserts a new helper and reallocates registers globally in fixed topological order. Unlike a physical-window search, historical values may need their lifetimes extended. One representative per numerical anchor, bounded candidates and time; no depth-3 or greater synthesis. Synthetic noncontiguous 4→3 control passed.
- `replay.py`: independent Python integer interpreter.
- `run.py`: compiles two C++ engines and runs all six search engines from the best tape and optionally selected alternative tapes, accepts only a strict validated improvement, independently replays the complete result before export.
- `focus.json`: 24 heuristic priority puzzles, with locally measured donor diversity.
- `test_report.json`: historical Shared Helper pilot plus Cone Resynthesis tests: 30-task focused pilot (9,328,547 operand pairs), 1,000-task bounded sweep (58,082,018 pairs, 7,906 roots examined of 15,451 eligible; 345 task time limits hit), zero matching helpers and zero accepted frontier savings. All six engines ran on two real tasks (12 runs), all synthetic controls passed, complete output replay passed at 125,250. No exhaustive or performance superiority claim.

## Run (Linux, Python 3, g++ C++20)

Extract into a writable directory. Use an empty output directory, official puzzles.csv and a valid submission.

```bash
python run.py --puzzles /path/puzzles.csv --submission /path/submission.csv --out ./sol_output --seconds 1
```

To optimize from verified alternative programs, supply available permitted historical CSV banks:

```bash
python run.py --puzzles /path/puzzles.csv --submission /path/submission.csv --out ./sol_donors --seconds 1 --donors /path/older.csv /path/other.csv --variants 4 --max-extra 5
```

The ZIP contains no donor tapes: provide them separately. Without donors, only the input tape is searched. `--ids` selects specific puzzles, `--all` selects the full bank. The runner is single-pass, not a parallel or checkpointed production scheduler. The input is never overwritten. Longer budgets do not guarantee gains. `optimization_report.json` reports accepted strict improvements separately from seed-level reductions.

## Attribution

Public program provenance is documented separately in improvements.json. The public portfolio was collected from supplied frontier banks, including Asterios Panoras; source labels credit Ertuğrul Özer, jindata and goodpjw2008. Exclusive-cone and DAG-search inspiration: the supplied Asterios Panoras Elf Programs and Experiments archive (`resynth.py`, `dag4.py`, `dag5.py`); our implementation uses the existing SOL SSA decoder and allocator and does not copy their code. Their published deeper search is not implemented here. Original per-puzzle authorship and source-program redistribution permissions remain unverified. This package contains only independently authored optimization code; no Triwalk, Atakan or Wang Jakie source is included.

The separate reorder pilot checked 29,514 assignments on 24 tasks; all were cyclic. The integrated four-engine pilot found no accepted frontier gain.
