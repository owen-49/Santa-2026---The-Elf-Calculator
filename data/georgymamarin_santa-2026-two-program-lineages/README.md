# Santa 2026 | Public Frontier, Updated 4x a Day

```python
import pandas as pd; best = pd.read_csv("/kaggle/input/santa-2026-two-program-lineages/best_programs.csv")
```

**A ready submission built from the best public program per puzzle, plus a ranked list of puzzles with room to improve.** For each of the 1,000 puzzles: the shortest verified public program (~700 public notebooks and datasets, replayed under the official rules, rebuilt 4x a day), plus a ranked list of open targets, how every target is built, alternative constructions to seed a search, and the history of every public move.

Last 7 days: −616 instructions across 319 puzzles.

## What you can answer with it
- **Where should a search start?** `open_targets.csv` ranks all 1,000 puzzles by `slack` (length minus `new_targets` × the family's median length per target) and tags each one in `why`: `long_for_family`, `cold` (no recent move), `at_wall` (needs all 48 registers at once) and `has_distinct_alt`. `lower_bound` is valid but weak (it sums to 27,888 against the ~125k frontier), so rank by slack.
- **How is each target closed?** `target_anatomy.csv`, one row per target (26,898): `closing_op`, `bit_gap` = log2(larger operand) − log2(smaller), depth, and `cone_shared_helpers` = helpers in the target's transitive fan-in that also feed another target. Independent puzzles: 93% of targets close with + or −, median bit gap 20, mean 41 shared helpers per cone. Much of a cone is shared with other targets, so single-target rebuilds can miss that reuse.
- **Which other constructions exist?** `bank.csv`: up to 3 more public programs per puzzle within +2 instructions whose set of computed values differs from the frontier's (renamings and reorderings collapse to one), with `value_jaccard_to_best`, so each one is a distinct seed for LNS or crossover.
- **How do public moves happen?** `improvements.csv`: every move with both programs, `delta` and `rebuilt_share`. In the median move 63% of values are new, so most moves are rebuilds.

```python
t = pd.read_csv("/kaggle/input/santa-2026-two-program-lineages/open_targets.csv")
t[t.why.str.contains("cold") & t.why.str.contains("at_wall")].head(20)
```
Use `register_pressure.csv` to locate every step that needs all 48 registers.

## Files
| file | content |
|---|---|
| `submission.csv`, `best_programs.csv` | the frontier; length, source, sources at that length |
| `open_targets.csv`, `puzzle_stats.csv` | ranked targets; per-puzzle stats |
| `target_anatomy.csv`, `bank.csv` | per target; alternatives |
| `frontier_history.csv`, `history.csv`, `frontier_timeseries.csv` | every move; one row per version; every length at every build |
| `improvements.csv`, `replay_cases.csv` | verified program pairs, new chain depths, register peaks, benchmark split |
| `rewrite_steps.csv` | arithmetic instructions that changed in compact development examples |
| `l9_*` | the recombination proof and its follow-up |
| `sources.csv`, `CREDITS.md`, `disputed_sources.csv` | who holds the frontier, with licenses; sources kept out |
| `puzzles.csv`, `elf_verify.py` | official puzzles; the validator used for every row |

Definitions and every column: `README.md`.

## Acknowledgements
All sources are public. `sources.csv` lists each source's owner, link and license; credit them when you reuse a program. Analysis: [our notebook](https://www.kaggle.com/code/georgymamarin/santa-2026-why-the-first-target-costs-8x-more).

## Benchmark an optimizer

`replay_cases.csv` indexes observed improvements in `improvements.csv`. Give the optimizer the starting program
only. Verify its output with `elf_verify.py`, then count how often it reaches `len_after` at a fixed time budget.
Use `development` to tune and `holdout` to report results. All moves for a puzzle stay in the same split.
The benchmark covers puzzles that the public frontier improved and measures reproduction on those starts.
Use rewrite size, deepest new chain and register peaks to compare results across types of changes.
The chain depth follows the reference program's actual register dependencies. Writing a value that the starting
program already computes resets the chain. Fields computed from the shorter reference are for analysis after the
run. Only the starting program and puzzle definition go into the optimizer.

```python
import csv
import json

with open("improvements.csv", newline="") as f:
    moves = list(csv.DictReader(f))
with open("replay_cases.csv", newline="") as f:
    case = next(row for row in csv.DictReader(f) if row["split"] == "holdout")

before = moves[int(case["before_row"]) - 1]
starting_program = json.loads(before[case["before_column"]])
reference_length = int(case["len_after"])
```

Read both files from the same dataset version. References are 1-based data rows, excluding the header.

## Columns

### best_programs.csv (one row per puzzle)
| column | meaning |
|---|---|
| id | Puzzle id, as in puzzles.csv. |
| instructions | Length of the program (number of instructions); the score of this puzzle. The sum over all puzzles is the public frontier score. |
| source | owner/slug of the earliest-updated public notebook or dataset whose output holds this length. Where to find it, not proof of authorship: merges copy the same program. |
| source_type | notebook, dataset, or forum post (a program posted on the competition forum, saved as given). |
| source_updated_utc | Last update of that source on Kaggle (UTC) when it was read. |
| n_sources_at_length | How many public sources hold a program of exactly this length. 1 means a single source is ahead of everyone else on this puzzle. |
| program | Program as JSON: a list of [op, i, j, d] (op in + - * /, registers 0..47, starting values in registers 0..k-1). |

### puzzle_stats.csv (one row per puzzle)
| column | meaning |
|---|---|
| id | Puzzle id, as in puzzles.csv. |
| n_start | Number of starting values. |
| n_targets | Number of targets. |
| new_targets | Targets that are not among the starting values. Each needs at least one instruction, so this is a trivial lower bound on the length. |
| value_limit | Largest absolute value a register may hold (from puzzles.csv). |
| frontier | Length of the best public program (= instructions in best_programs.csv). |
| gap_to_trivial_bound | frontier - new_targets. An upper limit on what any program can still gain. |
| instructions_per_target | frontier / n_targets. |
| n_sources_at_length | How many public sources hold a program of the frontier length. |
| recombination_verdict | Only for the 232 puzzles of the l9 study, empty elsewhere. "no shorter splice": no program built from the values of the 22-23 Nov public lineages is shorter than their live program; "open": the bound did not reach it. |
| recombination_lower_bound | CP-SAT lower bound on the length of any splice of those lineages (= m_lower_bound in l9_summary.csv). A frontier below it was reached with new values. |
| family | Generator family of the puzzle: independent, mixed, shared, multiplicative. |
| lower_bound | Provable lower bound on the length of any program. new_targets, plus 1 when some target cannot be made by one operation from the starting values and the other targets (if new_targets instructions were enough, every operand would be such a value). |
| lb_method | new_targets or new_targets+closure: which argument gave lower_bound. Not a search. |
| gap_to_lower_bound | frontier - lower_bound: an upper limit on what any program can still gain here. |
| helpers | Instructions of the frontier program whose value is neither a start value nor a target. |
| shared_helpers | Helpers that feed two or more targets (lie in the cones of >= 2 targets). |
| max_depth | Longest path from a starting value to any value of the program. |
| max_value_share | Largest value the program computes divided by value_limit. |
| last_move_utc | Last time this puzzle's frontier got shorter, from frontier_history.csv (UTC); empty if it has not moved since tracking began. |
| moves_7d | How many times the frontier of this puzzle got shorter in the last 7 days. |
| first_seen_len | Frontier length at the first build of this dataset (24 Nov 2026 15:22 UTC), from frontier_timeseries.csv. |
| days_since_move | Days from the last move (last_move_utc) to this build; for a puzzle that never moved, days since the first build, so a lower limit on how long it has been still. |
| cold | 1 if days_since_move >= 5, else 0. |
| peak_live | Most registers holding a still-needed value at the same time in the frontier program (a value is live from its write to its last read; targets need not stay live). 48 is the limit. |
| at_wall | 1 if peak_live reaches 48, the register limit: a shorter program here may need more registers than exist, not only a better construction. |
| bank_size | Alternative programs for this puzzle in bank.csv. |

### frontier_history.csv
| column | meaning |
|---|---|
| build_utc | Time of the build that saw the new length (UTC). |
| id | Puzzle id. |
| instructions | New frontier length. |
| previous | Frontier length before; empty on the first build. |
| source | Source holding the new length (see best_programs.csv). |

### frontier_timeseries.csv (1,000 rows per build)
| column | meaning |
|---|---|
| snapshot_utc | Build time (UTC), as build_utc in history.csv. |
| id | Puzzle id. |
| instructions | Frontier length of this puzzle at that build. |

### improvements.csv (one row per public move with both programs)
| column | meaning |
|---|---|
| id | Puzzle id. |
| time_utc | Build that saw the move (UTC), as in frontier_history.csv. |
| len_before | Frontier length before the move. |
| len_after | Frontier length after the move. |
| delta | len_after - len_before (negative: instructions removed). |
| rebuilt_share | 1 - Jaccard similarity of the sets of values computed by program_before and program_after: 0 means the same values in fewer instructions, near 1 a new construction. |
| source_before | Public source of program_before. |
| source_after | Public source of program_after. |
| before_is_prev_after | 1 when program_before is the program_after of the previous row of the same puzzle; program_before is then left empty to save space (take it from that row). |
| program_before | Program as JSON: a list of [op, i, j, d] (op in + - * /, registers 0..47, starting values in registers 0..k-1). Empty when before_is_prev_after is 1. |
| program_after | Program as JSON: a list of [op, i, j, d] (op in + - * /, registers 0..47, starting values in registers 0..k-1). |

### replay_cases.csv
| column | meaning |
|---|---|
| id | Puzzle ID, as in puzzles.csv. |
| time_utc | Dataset build UTC at which the shorter public program was recorded. |
| split | development or holdout, assigned by the first eight SHA-256 hex digits of the puzzle ID modulo 5. Bucket zero is holdout. |
| before_row | 1-based data row of improvements.csv containing the starting program. |
| before_column | Column of that row containing the starting program. |
| after_row | 1-based data row of improvements.csv whose program_after is the reference. |
| len_before | Length of the starting program. |
| len_after | Length of the shorter reference program. |
| instructions_saved | len_before minus len_after. |
| old_values_removed | Distinct values written by the starting program and absent from the reference writes. |
| new_values_added | Distinct values written by the reference and absent from the starting program writes. |
| removed_value_span_before | Inclusive instruction span between the first and last writes of removed values in the starting program. Zero when no values were removed. |
| peak_live_before | Peak live registers of the starting program, as defined for puzzle_stats.csv. |
| peak_live_after | Peak live registers of the shorter reference, using the same definition. |
| deepest_new_chain | Longest consecutive chain of writes in the reference program whose results are absent from the start values and starting program writes. Follows the specific earlier write read by each register operand. |

### register_pressure.csv

Join on `id` with `submission.csv` from the same version. For each instruction take the larger of the number of
live inputs just before it and the number of surviving values plus one destination. Inputs at their last use
can share a register with the result. A target that nobody reads still needs a destination for one step.
This measures the given arithmetic order assuming free register allocation. An alternative order may need fewer
registers. The older `peak_live` field counts distinct occupied physical registers across the read and write
phases together, so it can be higher when a dying input and the destination occupy different slots.

```python
import json
import pandas as pd

pressure = pd.read_csv("register_pressure.csv")
row = pressure.nlargest(1, "longest_run_at_limit").iloc[0]
steps = [i for i, count in enumerate(json.loads(row.required_by_step), 1) if count == 48]
print(row.id, steps)
```

| column | meaning |
|---|---|
| id | Puzzle ID shared with submission.csv in this version. |
| instructions | Number of instructions in the public program. |
| peak_required | Maximum simultaneous register demand in this order. |
| first_peak | First instruction reaching the peak, numbered from one. Zero for an empty program. |
| steps_at_limit | Number of instructions requiring all 48 registers. |
| longest_run_at_limit | Longest consecutive run of instructions requiring 48 registers, or zero. |
| required_by_step | JSON array in instruction order. Each count includes reads and temporary results, allowing a last-read input to be overwritten. |

### rewrite_steps.csv
| column | meaning |
|---|---|
| id | Puzzle ID. |
| after_row | One-based improvements.csv data row. Join to replay_cases.csv in the same version. |
| side | before for the starting program, after for the shorter reference. |
| instruction | One-based instruction number in that program. |
| value | Exact integer written by the instruction. |
| op | Arithmetic operator. |
| left | Value of the first input register before execution. |
| right | Value of the second input register before execution. |

### sources.csv
| column | meaning |
|---|---|
| source | owner/slug on Kaggle. |
| source_type | notebook, dataset, or forum post (a program posted on the competition forum, saved as given). |
| owner | Kaggle user who published the source (for a forum post, the author of the post). |
| url | Link to the source on Kaggle: the notebook, the dataset or the forum post. |
| license | Licence of the source: Apache 2.0 for public notebooks; for datasets the licence the owner set on Kaggle, "see source" where it was not read; for forum posts "see source". |
| puzzles_first_at_frontier | Puzzles where this source is the earliest-updated holder of the frontier length (the one named in best_programs.csv). |
| puzzles_at_frontier | Puzzles where this source holds the frontier length at all. |
| instructions_first_at_frontier | Sum of frontier lengths over puzzles_first_at_frontier. |

### history.csv
| column | meaning |
|---|---|
| build_utc | Build time (UTC). |
| total | Sum of frontier lengths over all 1,000 puzzles: the public frontier score. |
| puzzles_changed | Puzzles whose frontier moved since the previous build. |
| files_read | Submission files read from public sources in this build. |
| sources | Sources holding the frontier somewhere (rows of sources.csv). |
| n_at_wall | Puzzles whose frontier program uses all 48 registers at once (at_wall in puzzle_stats.csv); empty for builds before 3 Dec 2026. |

### l9_summary.csv (232 rows, one per puzzle)
| column | meaning |
|---|---|
| puzzle | Puzzle id from the competition's puzzles.csv. |
| set | X: the night program shares less than 70% of its values with the old one (153 puzzles); N: 70% or more (79). |
| family | Our label for how the puzzle's targets relate: mixed, multiplicative, shared, independent. |
| live_len | Instructions in the live program (merged public pool of 23 Nov 2026). |
| old_len | Instructions in the old program (merged public pool of 22 Nov 2026). |
| night_len | Instructions in the night program that replaced it. |
| shared_values | Share of the night program's distinct values that the old program also builds. |
| verdict | Arm M: "no shorter splice" when the CP-SAT lower bound reached live_len, otherwise "open". |
| m_lower_bound | CP-SAT lower bound of arm M on the number of values, hence on the length of any splice. |
| s_passed | Arm S found an acyclic solution no longer than night_len (the control worked on this puzzle). |

### l9_lineages.json
- `about`: one-paragraph description.
- `X`, `N`: puzzle ids of each set.
- `puzzles[id]`: `family`; `old`, `night`, `live`: programs as lists of `[op, i, j, d]` (op in + - * /, registers 0..47,
  starting values in registers 0..k-1, the competition's rules); `results`: one entry per arm `A`, `M`, `S` with
  `thr` (length the arm is compared with), `lb` (CP-SAT lower bound), `status` (BOUND = bound reached thr;
  OPTIMAL/FEASIBLE = solved; ROUNDS = cycle cuts ran out), `acyclic` and `nvals` (whether a cycle-free choice of
  recipes was found and how many values it builds), `nv`/`nr` (values and recipes in the graph), `rounds`, `sec`.

## Recombination study (files l9_*)
In the night of 22 to 23 Nov 2026 a second, independent family of programs entered the public pool. For 153 puzzles
(set X) the new "night" program shares less than 70% of its values with the "old" one it replaced; set N (79 puzzles,
70% or more shared) is the control. A CP-SAT model took every value either program builds, allowed every recipe
`a op b = v` among those values, and searched for the shortest program inside that graph. Its lower bound reached the
live program's length on 228 of the 232 puzzles, so no splice of the lineages is shorter there.
Arms: A = recipes of the live program only (control of the solver); M = live + old + night (the question);
S = old + night with the solver started from the old program (must find the night length; a control that can fail).
Every arm adds all cross recipes `a op b = v` whose three numbers are values of the graph. Settings: 20 s per solve,
up to 40 rounds of lazy cycle cuts, 8 CP-SAT workers.
Limits: the graph has no bridges (values outside both programs), registers are ignored (the bound only gets weaker),
and "live" is the merged public pool of 23 Nov (130,890 instructions), not today's frontier. The frontier has since gone
below the bound on many of these puzzles, which is the point: it needed values neither lineage had.
Full analysis: section 4 of the notebook linked above.
