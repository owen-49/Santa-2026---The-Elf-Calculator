"""Strict verifier for Santa 2026 - The Elf Calculator.

Rules implemented exactly per the Data page:
- 48 registers, starting_values occupy registers 0..n-1, others undefined.
- Instruction ["op", i, j, d]: read regs i,j then write d.
- op in {+,-,*,/}; sources must be defined.
- subtraction only if a > b; division only if a % b == 0 (exact).
- every result must be positive and <= value_limit.
- targets covered when value appears in any register at any time (incl. start).
- instruction count <= 4096; JSON cell <= 131072 bytes.
"""
from __future__ import annotations

import csv
import json
import sys

NREG = 48
MAX_INSTR = 4096
MAX_CELL = 131072


class Invalid(Exception):
    pass


def verify_program(starting_values, targets, value_limit, program, check_cell_bytes=True):
    """Returns (ok, info dict). Raises nothing; info['error'] set when invalid."""
    info = {"n_instr": len(program), "covered": 0, "n_targets": len(set(targets))}
    try:
        if check_cell_bytes:
            cell = json.dumps(program, separators=(",", ":"))
            if len(cell.encode("utf-8")) > MAX_CELL:
                raise Invalid(f"cell too large: {len(cell.encode('utf-8'))}")
        if len(program) > MAX_INSTR:
            raise Invalid(f"too many instructions: {len(program)}")
        regs = [None] * NREG
        for i, v in enumerate(starting_values):
            if not (1 <= v <= value_limit):
                raise Invalid(f"start value {v} out of range")
            regs[i] = v
        remaining = set(targets) - {v for v in regs if v is not None}
        if not remaining:
            info["covered"] = len(set(targets))
            info["ok"] = True
            return True, info
        for step, ins in enumerate(program):
            if not (isinstance(ins, (list, tuple)) and len(ins) == 4):
                raise Invalid(f"step {step}: malformed instruction {ins!r}")
            op, i, j, d = ins
            if op not in ("+", "-", "*", "/"):
                raise Invalid(f"step {step}: bad op {op!r}")
            if not all(isinstance(x, int) for x in (i, j, d)):
                raise Invalid(f"step {step}: non-int register index")
            if not (0 <= i < NREG and 0 <= j < NREG and 0 <= d < NREG):
                raise Invalid(f"step {step}: register index out of range")
            a, b = regs[i], regs[j]
            if a is None or b is None:
                raise Invalid(f"step {step}: undefined source ({i},{j})")
            if op == "+":
                r = a + b
            elif op == "-":
                if not a > b:
                    raise Invalid(f"step {step}: subtraction {a}-{b} not positive")
                r = a - b
            elif op == "*":
                r = a * b
            else:
                if a % b != 0:
                    raise Invalid(f"step {step}: division {a}/{b} not exact")
                r = a // b
            if r <= 0:
                raise Invalid(f"step {step}: non-positive result {r}")
            if r > value_limit:
                raise Invalid(f"step {step}: result {r} > value_limit {value_limit}")
            regs[d] = r
            if r in remaining:
                remaining.discard(r)
        if remaining:
            raise Invalid(f"targets not produced: {sorted(remaining)[:5]}... ({len(remaining)})")
        info["covered"] = len(set(targets))
        info["ok"] = True
        return True, info
    except Invalid as e:
        info["ok"] = False
        info["error"] = str(e)
        return False, info


def load_puzzles(path):
    out = {}
    for r in csv.DictReader(open(path, newline="")):
        out[r["id"]] = {
            "starting_values": json.loads(r["starting_values"]),
            "targets": json.loads(r["targets"]),
            "value_limit": int(r["value_limit"]),
            "registers": int(r["registers"]),
        }
    return out


def verify_submission(sub_path, puzzles_path):
    puzzles = load_puzzles(puzzles_path)
    rows = list(csv.DictReader(open(sub_path, newline="")))
    seen = set()
    total = 0
    errors = []
    for r in rows:
        pid = r["id"]
        if pid in seen:
            errors.append((pid, "duplicate row"))
            continue
        seen.add(pid)
        if pid not in puzzles:
            errors.append((pid, "unknown id"))
            continue
        prog = json.loads(r["program"])
        total += len(prog)
        ok, info = verify_program(
            puzzles[pid]["starting_values"],
            puzzles[pid]["targets"],
            puzzles[pid]["value_limit"],
            prog,
        )
        if not ok:
            errors.append((pid, info["error"]))
    missing = set(puzzles) - seen
    return {"total": total, "errors": errors, "missing": sorted(missing), "n_rows": len(rows)}


if __name__ == "__main__":
    if len(sys.argv) == 3:
        res = verify_submission(sys.argv[1], sys.argv[2])
        print(f"rows={res['n_rows']} total_instr={res['total']} errors={len(res['errors'])} missing={len(res['missing'])}")
        for pid, err in res["errors"][:10]:
            print("ERROR", pid, err)
        for pid in res["missing"][:10]:
            print("MISSING", pid)
    elif len(sys.argv) == 2:
        # validate a single program csv with id,program against puzzles.csv
        res = verify_submission(sys.argv[1], "puzzles.csv")
        print(res)
    else:
        print("usage: verify.py <submission.csv> <puzzles.csv>")
