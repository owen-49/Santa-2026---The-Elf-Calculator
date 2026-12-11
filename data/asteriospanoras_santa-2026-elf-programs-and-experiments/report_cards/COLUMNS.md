# Data dictionary

All three tables are computed only from the dataset files (puzzles.csv, best_programs.csv, frontier_events.csv, public_lineage.csv).
"Program" below always means the shortest public program of the puzzle (best_programs.csv). Registers can be overwritten, so every
instruction creates a new *value instance*; "used by" means read before that register is overwritten. Positions are 0-based.

## puzzle_program_features.csv (1,000 rows, one per puzzle; `id` joins to puzzle_leaderboard.csv)
| column | meaning |
|---|---|
| id | puzzle id |
| instructions | length of the shortest public program (equals best_instructions) |
| n_starts, n_targets, targets_to_build | start values, targets, targets that are not start values (distinct values) |
| referee_valid | 1 if elf_tools/verify.py `check` accepts the program (all 1,000 do) |
| n_add, n_sub, n_mul, n_div | instruction counts per operator |
| share_add, share_sub, share_mul, share_div | the same as a share of `instructions` |
| distinct_values | distinct result values over all instructions |
| value_depth | longest dependency chain (start values = depth 0, each instruction = 1 + max depth of its two inputs) |
| max_live_registers | peak number of registers holding a value that is still read by a later instruction (state before each instruction). 48 = all registers busy at some moment. Targets themselves need not be kept, only appear once |
| registers_touched | distinct registers named anywhere in the program or holding a start value |
| register_headroom | 48 - max_live_registers |
| instr_before_first_target | number of instructions before the first instruction whose result is a target (0 = first instruction already is one) |
| share_before_first_target | that number / instructions |
| hub_values | non-target value instances read by >= 3 later instructions (start values are not counted) |
| overshoot_instr, overshoot_share | instructions whose result is larger than the largest target |
| duplicate_recomputations | instructions whose result already existed earlier (as a start value or an earlier result) |
| targets_by_mul / targets_by_addsub / targets_by_div | operator of the first instruction that produces each built target |
| last_is_target | 1 if the final instruction produces a target |
| dead_instr, dead_share | instructions not needed by any target (not in the dependency cone of any first target production) |
| helper_instr | needed instructions that do not produce a target for the first time |
| helper_per_target | helper_instr / built targets |
| mean_uses_per_value | average number of later instructions reading each instruction's result |
| max_value_bits, max_target_bits, limit_bits | bit length of the largest computed value, largest target, value_limit |
| value_depth_per_target | value_depth / targets_to_build |

## target_table.csv (26,902 rows, one per puzzle x target)
| column | meaning |
|---|---|
| id, target | puzzle id; target value (exact integer, may exceed 2^53: read as text if your tool uses floats) |
| target_bits | bit length of the target |
| is_start_value | 1 if the target is already a start value (position -1, no instruction needed; 4 rows) |
| position | 0-based index of the first instruction producing the target |
| order_among_targets | rank in the order the targets first appear (1 = first) |
| op, instruction | operator and the instruction as JSON `[op,a,b,dest]` |
| depth | dependency depth of that instruction |
| uses_later | how many later instructions read that value instance |
| cone_size | instructions in the full dependency cone of this target (including itself) |
| exclusive_cone | cone instructions that lie in no other target's cone (including the target instruction if it is not itself an input of another target). 0 means the target is only a stepping stone for other targets |

## puzzle_leaderboard.csv (31 columns; built by build_tables.py)
| column | meaning |
|---|---|
| id | puzzle id |
| size_class | by best_instructions: `<100`, `100-149`, `150-249`, `>=250` |
| best_instructions | length of the shortest public program |
| start_instructions | length at the first recorded event (`old_len` of the first event), or best_instructions if no event. It is the first length we saw, not the original baseline of the competition |
| saved, saved_pct | start_instructions - best_instructions, and as percent of start_instructions |
| n_starts, n_targets | counts from puzzles.csv |
| targets_to_build | distinct targets that are not start values |
| instr_per_target | best_instructions / n_targets |
| peer_median_ipt | median instr_per_target of OTHER puzzles with the same n_starts and n_targets within +-2 (needs >= 5 peers, else empty) |
| cost_vs_peers | instr_per_target / peer_median_ipt (>1 = costlier than similar puzzles) |
| counting_floor | simple counting lower bound: every built target needs an instruction, plus the instructions needed to grow the largest start value (squaring per step) up to the smallest built target. Valid but very loose |
| above_floor_ratio | best_instructions / counting_floor (large because the floor is loose, not because programs are wasteful) |
| max_target_bits, min_target_bits | bit length of largest / smallest target |
| value_limit_digits | decimal digits of value_limit |
| n_improvements | number of recorded frontier events for the puzzle |
| n_first_seen_authors | distinct (cleaned) authors among its events |
| first_improved_utc, last_improved_utc | first / last event time (UTC) |
| idle_days | days from the last event to the last event of the whole log (2026-12-03 03:32 UTC); empty if no event |
| temperature | `hot` idle <= 2 d, `warm` <= 7 d, `cold` > 7 d, `untouched` no event |
| first_seen_by | author of the LAST event on the puzzle = who first appeared with the current length |
| first_seen_notebook | notebook named in that event |
| carried_by | source string in best_programs.csv (who carries the shortest program in the dataset) |
| untimed_saving | instructions by which best_programs.csv is shorter than the last recorded event (improvement without a timestamp) |
| share_of_total_pct | best_instructions / sum over all puzzles, in percent |
| rank_shortest | rank by best_instructions, 1 = shortest (ties share the minimum rank) |
| rank_saved | rank by `saved`, 1 = largest |
| rank_cost_vs_peers | rank by cost_vs_peers, 1 = costliest relative to peers; empty if no peers |

### Limits to keep in mind
* **First-seen credit is not authorship.** `first_seen_by` is who first showed the current length in a public source; the idea may be older, copied or merged. Do not read it as invention.
* **Events are sparse after 30 Nov.** The log has 6,014 events from 2026-11-19 to 2026-12-03; late improvements are under-recorded, so `idle_days` and `temperature` overstate coldness and `untimed_saving` collects the rest.
* **The counting floor is loose** (it only counts targets and the squaring growth); never read `above_floor_ratio` as potential saving.
* The program features describe one program per puzzle, not the puzzle's intrinsic structure: other equally short programs would give other values.
* Public programs are trimmed: in this snapshot dead_instr = 0 and last_is_target = 1 for all 1,000, so those two columns carry no information here (kept for future snapshots).
