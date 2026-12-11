# Credits and licenses

This project uses public datasets and engines from the Kaggle **Santa 2026 —
The Elf Calculator** community. All are Apache-2.0 or CC0; the licenses travel
with the downloaded files under `data/<dataset>/`.

## Engines (compiled into `bin/`, used as an additional search portfolio)

- **hyperwalk**, **mega_lns**, **co_beam**, **rb_wrs** — sefacicek46,
  *Santa 2026 HYPERWALK Programs & C++20 Engine*, Apache-2.0.
- **triwalk** — goodpjw2008, *Santa 2026 DAG-LNS programs*, Apache-2.0.
  (Only the `#include <bits/stdc++.h>` line was replaced with standard headers
  so it compiles with Apple clang.)
- **mega-LNS** lineage and runner scripts by the same authors.

## Program pools and structure analyses merged into the baseline

ozertuu, Ertuğrul Özer (asteriospanoras), goodpjw2008, alexchilton,
sefacicek46, raunakdey07, rosswade, georgymamarin, ishankarnick,
pablodiegoo (Puzzle Structure Atlas), konbu17, kmmmvs, dennis6886,
sidhaarthshree, zhurunda, boruikang, nevska, evgendvorkin and the authors
credited inside each dataset's README.

## Original code in this repository

- `src/elfcore.hpp`, `src/lns.cpp` — our C++20 verifier, scheduler and
  value-DAG large neighborhood search.
- `py/` — the orchestration, merge, campaign and reporting pipeline.

The competition submission is assembled from verified programs; credit for the
programs themselves belongs to the community authors above as well as to this
pipeline's own engines.
