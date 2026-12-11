"""Convert puzzles.csv + a program CSV into the community 'pfmt' text format.

P <id> <n_start> <starts...>
<n_targets> <targets...>
<limit> <registers> <n_instr>
<op> <a> <b> <d>        (repeated)
"""
import csv
import json
import sys


def load_puzzles(path):
    out = {}
    for r in csv.DictReader(open(path, newline="")):
        out[r["id"]] = {
            "starts": json.loads(r["starting_values"]),
            "targets": json.loads(r["targets"]),
            "limit": int(r["value_limit"]),
            "registers": int(r["registers"]),
        }
    return out


def load_programs(path):
    out = {}
    rd = csv.DictReader(open(path, newline=""))
    for r in rd:
        out[r["id"]] = json.loads(r["program"])
    return out


def emit(puzzles, progs, ids, out):
    for pid in ids:
        p = puzzles[pid]
        prog = progs[pid]
        out.write(f"P {pid} {len(p['starts'])} " + " ".join(map(str, p["starts"])) + "\n")
        out.write(f"{len(p['targets'])} " + " ".join(map(str, p["targets"])) + "\n")
        out.write(f"{p['limit']} {p['registers']} {len(prog)}\n")
        for ins in prog:
            out.write(f"{ins[0]} {ins[1]} {ins[2]} {ins[3]}\n")


if __name__ == "__main__":
    if len(sys.argv) < 5:
        print("usage: pfmt.py puzzles.csv programs.csv ids.txt|- out.pfmt")
        sys.exit(1)
    puzzles = load_puzzles(sys.argv[1])
    progs = load_programs(sys.argv[2])
    ids_arg = sys.argv[3]
    if ids_arg == "-":
        ids = [i for i in puzzles if i in progs]
    else:
        ids = [x.strip() for x in open(ids_arg) if x.strip()]
    with open(sys.argv[4], "w") as out:
        emit(puzzles, progs, ids, out)
    print(f"wrote {len(ids)} puzzles")
