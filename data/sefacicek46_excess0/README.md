# Santa 2026: Verified Diverse `excess=0/1` Alternative Lineages Pool (LB 125,282)

- **Total Verified Distinct Lineages:** `551` (`300` at `excess=0` equal-length + `251` at `excess=1`) across `363` puzzles.
- **Reference Frontier:** `125,282` instructions (100% exact-integer replayed, `<= 48` registers).
- **Deduplication:** Strict intermediate value-set diversity filter (`value_overlap < 0.98`).

## Files
1. `verified_lineages.csv` — Tabular format with `id, family, best_len, prog_len, excess, value_overlap, peak_live, source, program`.
2. `verified_lineages.jsonl` — Plug-and-play JSONL stream for `triwalk` / LNS multi-seed lineage runners.
3. `lineage_summary_by_puzzle.csv` — Per-puzzle lineage availability & minimum overlap index.

Licensed under Apache-2.0 with full credit to the Santa 2026 open frontier community (`goodpjw2008`, `Su-YongAn`, `ozertuu`, `asteriospanoras`, `dennis6886`, `ishankarnick`, `alexchilton`, `viktorbarbarich`).
