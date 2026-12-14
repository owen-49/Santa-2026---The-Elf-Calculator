"""Generate the self-contained server notebook ElfCalculator_pipeline.ipynb."""
import json
import os

import nbformat as nbf

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "ElfCalculator_pipeline.ipynb")

cells = []


def md(text):
    cells.append(nbf.v4.new_markdown_cell(text.strip("\n")))


def code(text):
    cells.append(nbf.v4.new_code_cell(text.strip("\n")))


# ------------------------------------------------------------------ intro
md(r"""
# Santa 2026 — The Elf Calculator · 服务器长跑流水线

一键执行：**公开池刷新 → 合并基线 → 编译公开引擎 → mega 种子 → 长战役 → 逐题合并 → 精确复验 → 生成 submission.csv**。

## 运行要求
- Linux / macOS，Python ≥ 3.9，C++17/20 编译器（`g++` 或 `clang++`）。
- Kaggle API 凭证：`~/.kaggle/kaggle.json`，或环境变量 `KAGGLE_USERNAME` + `KAGGLE_KEY`。
- 竞赛数据 `puzzles.csv` 放在本 notebook 同目录（需先在竞赛页接受规则；若缺失，下面的单元格会尝试用 API 下载）。

## 使用
1. 按需修改第 1 个代码单元的 `CFG`（线程数、每题预算、轮数）。
2. `Run All`（或用 papermill 后台跑：`papermill ElfCalculator_pipeline.ipynb out.ipynb`）。
3. 运行中会不断刷新 `elf_out/submission.csv`；结束前最后一个单元做全量复验。
4. 中断后重跑是安全的：`elf_out/` 里的合并结果和改进记录会作为断点续跑（`CFG["resume"]`）。
5. 若同目录存在已有的 `submission.csv`，会自动作为种子基线合并（验证后逐题取更短）；可用 `ELF_SEED_SUB` 指定其他路径。

## 产物
```
elf_out/merged_best.csv     逐题最短的已验证公开程序（基线）
elf_out/improvements.jsonl  每一条被接受的改进（来源、长度变化）
elf_out/submission.csv      最终提交文件（id,program）
elf_out/build/              编译出的引擎
elf_data/<slug>/            下载的公开数据集
```
""")

# ------------------------------------------------------------------ config
code(r'''
import os, sys, json, csv, glob, math, shutil, subprocess, tempfile, time, random, re, uuid, threading
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

SMOKE = os.environ.get("ELF_SMOKE", "0") == "1"

CFG = {
    # 目录（可用环境变量覆盖，便于在本机/服务器不同布局下运行）
    "root": Path.cwd(),
    "data_dir": Path(os.environ.get("ELF_DATA_DIR",
        str(Path.cwd() / "elf_data" if (Path.cwd() / "elf_data").exists() or not (Path.cwd() / "data").exists()
            else Path.cwd() / "data"))),
    "out_dir": Path(os.environ.get("ELF_OUT_DIR", str(Path.cwd() / "elf_out"))),
    # 并行进程数：服务器上通常设为 CPU 核数
    "jobs": int(os.environ.get("ELF_JOBS", str(os.cpu_count() or 8))),
    # 是否联网刷新公开数据集 / 是否编译引擎 / 是否断点续跑
    "download": os.environ.get("ELF_NO_DOWNLOAD", "0") != "1",
    "build_engines": True,
    "resume": True,
    # 可选：把已有的 submission.csv 作为基线合并进本次运行（验证后取更短者）
    "seed_submission": os.environ.get("ELF_SEED_SUB", "submission.csv"),
    # 公开数据集（社区 Apache-2.0/CC0；每天更新约 4 次）
    "datasets": [
        "ishankarnick/santa-2026-frontier-programs",
        "zhurunda/santa-2026-verified-frontier-programs",
        "georgymamarin/santa-2026-two-program-lineages",
        "alexchilton/santa-2026-rudolph-programs",
        "goodpjw2008/santa-2026-dag-lns-programs",
        "sefacicek46/santa-2026-hyperwalk-programs-127988",
        "raunakdey07/santa-2026-solver",
        "rosswade/santa-2026-elf-calculator-proved",
        "konbu17/santa-2026-elf-calculator-programs",
        "kmmmvs/santa-2026-improver-programs",
        "sefacicek46/santa-2026-verified-excess0-lineages-pool",
        "evgendvorkin/santa-2026-arithmetic-program-atlas",
        "pablodiegoo/santa-2026-puzzle-structure-atlas",
        "boruikang/santa-2026-leaderboard-and-baseline-intel",
    ],
    # 战役预算
    "campaign": {
        "mega_trials": 48,        # mega-LNS 每题 trials
        "mega_width": 20,
        "mega_delta": 2,
        "mega_count": 4,
        "hw_time": 240,           # seeded hyperwalk 每题秒数
        "rb_time": 240,           # rb_wrs 每题秒数
        "tri_time": 180,          # triwalk 每题秒数（可选）
        "hot_days": 2.0,          # days_since_move < hot_days → 热门题
        "warm_days": 7.0,
        "rounds": 1,              # 战役轮数（每轮重跑三种引擎）
        "max_ids": None,          # 只跑前 N 题（调试用）
        "run_lns": True,          # 若 src/lns.cpp 存在，跑自研引擎
        "use_hot_only": False,    # True = 只跑 hot 题（低核数/短会话推荐）
    },
}

# ---- 按 CPU 核数自动选择战役档位（ELF_PROFILE=server/mid/small/off 可覆盖）----
_PROFILE = os.environ.get("ELF_PROFILE", "")
if not _PROFILE:
    _cpus = os.cpu_count() or 4
    _PROFILE = "server" if _cpus >= 16 else ("mid" if _cpus >= 8 else "small")
if _PROFILE == "server":
    CFG["campaign"].update(hw_time=300, rb_time=300, tri_time=0, rounds=3, use_hot_only=False)
elif _PROFILE == "mid":
    CFG["campaign"].update(hw_time=180, rb_time=180, tri_time=0, rounds=2, use_hot_only=False)
elif _PROFILE == "small":
    CFG["campaign"].update(hw_time=90, rb_time=90, tri_time=0, rounds=1, use_hot_only=True)
print("campaign profile:", _PROFILE)

# ---- 冒烟测试覆盖（ELF_SMOKE=1 时只跑 12 题、每题 5 秒）----
if SMOKE:
    CFG["campaign"].update(hw_time=5, rb_time=5, tri_time=5, rounds=1, max_ids=12)

CD = CFG["campaign"]
for p in [CFG["data_dir"], CFG["out_dir"], CFG["out_dir"] / "build", CFG["out_dir"] / "tmp"]:
    p.mkdir(parents=True, exist_ok=True)

print("root     :", CFG["root"])
print("data_dir :", CFG["data_dir"])
print("out_dir  :", CFG["out_dir"])
print("jobs     :", CFG["jobs"], "| download:", CFG["download"], "| smoke:", SMOKE)
''')

# ------------------------------------------------------------------ setup
code(r'''
# ============================ 运行环境配置与自检 ============================
# 自动检查/安装 Python 依赖，检查 C++20 编译器、Kaggle 凭证、内存/磁盘，并给出建议。
import platform, sys, re


def _out(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True).stdout.strip()
    except Exception as e:
        return "<%s>" % e


_v = sys.version_info
print("Python: %d.%d.%d | %s" % (_v.major, _v.minor, _v.micro, platform.platform()))
if (_v.major, _v.minor) < (3, 8):
    print("!! Python 过旧：kaggle 2.x 需要 >=3.8，建议 3.10/3.11。")
    print("   conda create -n elf python=3.11 -y && conda activate elf")
    print("   pip install kaggle papermill nbclient ipykernel")
    print("   或用下一个单元一键创建（export ELF_SETUP=1）")
print("CPU cores:", os.cpu_count(), "| cwd:", Path.cwd())
try:
    _mem = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1e9
    print("RAM: %.1f GB" % _mem)
except Exception:
    pass
try:
    _du = shutil.disk_usage(Path.cwd())
    print("disk free: %.1f GB" % (_du.free / 1e9))
except Exception:
    pass

# ---- Python 依赖：kaggle ----
try:
    import kaggle  # noqa: F401
    print("kaggle: installed")
except Exception:
    print("kaggle: 未安装，正在 pip install ...")
    try:
        _r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "kaggle"],
                            capture_output=True, text=True)
        print("pip:", ((_r.stderr or _r.stdout).strip()[-300:]))
    except Exception as e:
        print("pip install failed:", e)

# ---- Kaggle 命令行（兼容旧版包：没有 python -m kaggle 时用 console script）----
KAGGLE_CLI = shutil.which("kaggle")
_kok = False
if KAGGLE_CLI:
    _r = subprocess.run([KAGGLE_CLI, "--version"], capture_output=True, text=True)
    _kok = _r.returncode == 0
if not _kok:
    _r = subprocess.run([sys.executable, "-m", "kaggle", "--version"], capture_output=True, text=True)
    _kok = _r.returncode == 0
    if _kok:
        KAGGLE_CLI = None
print("kaggle CLI:", ("console " + KAGGLE_CLI) if KAGGLE_CLI else
      ("python -m kaggle" if _kok else "NOT WORKING"))
if not _kok:
    print("!! kaggle 命令行不可用（旧版包/安装不完整）。可 pip install -U kaggle，")
    print("   或直接拷贝已有 data/ 目录并设置 ELF_NO_DOWNLOAD=1 跳过下载。")

# ---- Kaggle 凭证 ----
_cred = Path.home() / ".kaggle" / "kaggle.json"
_has_env = bool(os.environ.get("KAGGLE_KEY") or os.environ.get("KAGGLE_API_TOKEN"))
print("kaggle.json:", _cred.exists(), "| env token:", _has_env)
if not (_cred.exists() or _has_env):
    print("!! 没有 Kaggle 凭证：把 kaggle.json 放到 ~/.kaggle/（chmod 600），")
    print("   或 export KAGGLE_USERNAME=... KAGGLE_KEY=...")
    print("   （只影响下载；已有数据集时设 ELF_NO_DOWNLOAD=1 即可）")

# ---- C++20 编译器 ----
CXX = None
for _cand in ["g++", "clang++", "x86_64-conda-linux-gnu-g++", "c++"]:
    _w = shutil.which(_cand)
    if _w:
        CXX = _w
        break
CXX_OK = False
if CXX:
    _vout = _out([CXX, "--version"])
    print("compiler:", CXX, "|", (_vout.splitlines()[0] if _vout else ""))
    if "clang" in _vout.lower():
        _m = re.search(r"clang version (\d+)", _vout)
        CXX_OK = bool(_m) and int(_m.group(1)) >= 12
    else:
        _m = re.search(r"(\d+)\.\d+\.\d+", _vout)
        if not _m:
            _m = re.search(r"\((?:GCC|G\+\+)\)\s*(\d+)", _vout)
        CXX_OK = bool(_m) and int(_m.group(1)) >= 11
else:
    print("compiler: 未找到")
if not CXX_OK:
    print("!! 编译器不满足 C++20（需 g++>=11 或 clang>=12），引擎将无法编译。")
    print("   可选：conda install -y -c conda-forge gxx_linux-64   或   apt-get install -y g++-12")
else:
    print("C++20 compiler: OK")

print("")
print("建议 CFG['jobs'] =", max(1, os.cpu_count() or 1), "（当前 %d）" % CFG["jobs"])
''')

# ------------------------------------------------------------------ optional env
code(r'''
# ============================ 可选：一键创建 Python 3.11 环境 ============================
# 仅当 shell 里设置了 ELF_SETUP=1 时执行；创建 conda 环境 "elf" 并注册 Jupyter kernel。
# 完成后：Kernel -> Change kernel -> Python (elf)，然后从第一个单元重跑。
if os.environ.get("ELF_SETUP") == "1":
    _conda = shutil.which("conda")
    if not _conda:
        print("未找到 conda；请手动创建 Python>=3.10 环境。")
    else:
        print("creating conda env 'elf' (python 3.11) ...")
        _cmds = [
            [_conda, "create", "-y", "-n", "elf", "python=3.11"],
            [_conda, "run", "-n", "elf", "pip", "install", "-q", "kaggle", "papermill", "nbclient", "ipykernel"],
            [_conda, "run", "-n", "elf", "conda", "install", "-y", "-q", "-c", "conda-forge", "gxx_linux-64"],
            [_conda, "run", "-n", "elf", "python", "-m", "ipykernel", "install", "--user",
             "--name", "elf", "--display-name", "Python (elf)"],
        ]
        for _cmd in _cmds:
            _r = subprocess.run(_cmd, capture_output=True, text=True)
            print("$", " ".join(_cmd), "->", _r.returncode)
            if _r.returncode != 0:
                print((_r.stderr or _r.stdout)[-400:])
        print("完成。请切换 Kernel 到 'Python (elf)' 后从第一个单元重跑。")
else:
    print("跳过环境创建（设置 ELF_SETUP=1 可自动创建 Python 3.11 的 conda 环境 'elf'）。")
''')

# ------------------------------------------------------------------ download
code(r'''
# 下载/刷新公开数据集与竞赛数据
def kaggle_args(args):
    if globals().get("KAGGLE_CLI"):
        return [KAGGLE_CLI] + args
    return [sys.executable, "-m", "kaggle"] + args


def kaggle_download_dataset(slug, dest):
    dest.mkdir(parents=True, exist_ok=True)
    cmd = kaggle_args(["datasets", "download", "-d", slug, "-p", str(dest), "--unzip", "-q"])
    r = subprocess.run(cmd, capture_output=True, text=True)
    return r.returncode == 0, (r.stderr or r.stdout).strip()[-200:]

if CFG["download"]:
    for slug in CFG["datasets"]:
        dest = CFG["data_dir"] / slug.replace("/", "_")
        ok, msg = kaggle_download_dataset(slug, dest)
        print(("OK   " if ok else "FAIL "), slug, "" if ok else msg)

def _find_puzzles():
    """在常见位置查找 puzzles.csv（支持 ELF_PUZZLES 环境变量与 Kaggle 挂载）。"""
    cands = []
    envp = os.environ.get("ELF_PUZZLES", "")
    if envp:
        cands.append(Path(envp))
    cands += [CFG["root"] / "puzzles.csv", Path.cwd() / "puzzles.csv"]
    cands += [Path(x) for x in glob.glob("/kaggle/input/*/puzzles.csv")]
    for c in cands:
        try:
            if c.exists():
                return c
        except OSError:
            pass
    return None


PZ_PATH = _find_puzzles()
if PZ_PATH is None:
    print("puzzles.csv 不存在，尝试从竞赛下载（需先接受竞赛规则）...")
    r = subprocess.run(kaggle_args(["competitions", "download", "-c", "santa-2026",
                                    "-f", "puzzles.csv", "-p", str(CFG["root"]), "--force"]),
                       capture_output=True, text=True)
    print((r.stdout or "")[-300:], (r.stderr or "")[-300:])
    PZ_PATH = CFG["root"] / "puzzles.csv"
print("puzzles.csv:", PZ_PATH.exists(), PZ_PATH)
if not PZ_PATH.exists():
    raise SystemExit(
        "puzzles.csv 缺失。请任选其一：\n"
        "  1) 把 puzzles.csv 放到 notebook 工作目录（先运行 import os; print(os.getcwd()) 查看）；\n"
        "  2) 设置环境变量 ELF_PUZZLES=/绝对路径/puzzles.csv 后重启 kernel 重跑；\n"
        "  3) 在 Kaggle 竞赛页接受规则后，用 `kaggle competitions download -c santa-2026 -f puzzles.csv -p <目录>` 下载。"
    )
''')

# ------------------------------------------------------------------ verifier
code(r'''
# ============================ Layer 1：精确裁判 ============================
NREG, MAX_INSTR, MAX_CELL = 48, 4096, 131072


class Invalid(Exception):
    pass


def verify_program(starts, targets, limit, prog, check_bytes=True):
    """完全按官方规则回放；返回 (ok, info)。"""
    info = {"n_instr": len(prog), "ok": False}
    try:
        if check_bytes:
            cell = json.dumps(prog, separators=(",", ":"))
            if len(cell.encode("utf-8")) > MAX_CELL:
                raise Invalid("cell too large")
        if len(prog) > MAX_INSTR:
            raise Invalid("too many instructions")
        regs = [None] * NREG
        for i, v in enumerate(starts):
            if not (1 <= v <= limit):
                raise Invalid("start out of range")
            regs[i] = v
        remaining = set(targets) - {v for v in regs if v is not None}
        if not remaining:
            info["ok"] = True
            return True, info
        for step, ins in enumerate(prog):
            if not (isinstance(ins, (list, tuple)) and len(ins) == 4):
                raise Invalid(f"step {step}: malformed")
            op, i, j, d = ins
            if op not in ("+", "-", "*", "/"):
                raise Invalid(f"step {step}: bad op")
            if not all(isinstance(x, int) for x in (i, j, d)):
                raise Invalid(f"step {step}: non-int index")
            if not (0 <= i < NREG and 0 <= j < NREG and 0 <= d < NREG):
                raise Invalid(f"step {step}: index range")
            a, b = regs[i], regs[j]
            if a is None or b is None:
                raise Invalid(f"step {step}: undefined source")
            if op == "+":
                r = a + b
            elif op == "-":
                if not a > b:
                    raise Invalid(f"step {step}: subtraction not positive")
                r = a - b
            elif op == "*":
                r = a * b
            else:
                if a % b != 0:
                    raise Invalid(f"step {step}: division not exact")
                r = a // b
            if r <= 0:
                raise Invalid(f"step {step}: non-positive")
            if r > limit:
                raise Invalid(f"step {step}: over limit")
            regs[d] = r
            remaining.discard(r)
        if remaining:
            raise Invalid(f"targets missing ({len(remaining)})")
        info["ok"] = True
        return True, info
    except Invalid as e:
        info["error"] = str(e)
        return False, info


def load_puzzles(path):
    out = {}
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            out[r["id"]] = {
                "starting_values": json.loads(r["starting_values"]),
                "targets": json.loads(r["targets"]),
                "value_limit": int(r["value_limit"]),
            }
    return out


def verify_file(sub_path, puzzles):
    rows = list(csv.DictReader(open(sub_path, newline="")))
    seen, total, errors = set(), 0, []
    for r in rows:
        pid = r["id"]
        if pid in seen:
            errors.append((pid, "duplicate"))
            continue
        seen.add(pid)
        if pid not in puzzles:
            errors.append((pid, "unknown id"))
            continue
        prog = json.loads(r["program"])
        total += len(prog)
        ok, info = verify_program(puzzles[pid]["starting_values"], puzzles[pid]["targets"],
                                  puzzles[pid]["value_limit"], prog)
        if not ok:
            errors.append((pid, info.get("error")))
    missing = set(puzzles) - seen
    return {"total": total, "errors": errors, "missing": sorted(missing), "rows": len(rows)}


def write_submission(path, best):
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "program"])
        for pid in sorted(best):
            w.writerow([pid, json.dumps(best[pid], separators=(",", ":"))])


print("referee ready")
''')

# ------------------------------------------------------------------ pool merge
code(r'''
# ============================ Layer 2：公开池合并 ============================
def scan_programs(data_dir, puzzles, alt_cap=24):
    """扫描 data_dir 下所有 CSV，逐题保留最短合法程序；同时收集备选程序（变体池）。"""
    best, alts, seen = {}, {}, {}
    files = sorted(glob.glob(str(Path(data_dir) / "**" / "*.csv"), recursive=True))
    n_valid = n_files = 0
    for path in files:
        try:
            with open(path, newline="") as f:
                rd = csv.DictReader(f)
                fields = rd.fieldnames or []
                low = {x.lower(): x for x in fields}
                idc = low.get("id") or low.get("puzzle_id")
                pc = low.get("program")
                if not idc or not pc:
                    continue
                used = False
                for r in rd:
                    pid = (r.get(idc) or "").strip()
                    if pid not in puzzles:
                        continue
                    try:
                        prog = json.loads(r[pc])
                    except Exception:
                        continue
                    if not isinstance(prog, list) or not prog:
                        continue
                    canon = json.dumps(prog, separators=(",", ":"))
                    s = seen.setdefault(pid, set())
                    if canon in s:
                        continue
                    ok, _ = verify_program(puzzles[pid]["starting_values"], puzzles[pid]["targets"],
                                           puzzles[pid]["value_limit"], prog)
                    if not ok:
                        continue
                    s.add(canon)
                    n_valid += 1
                    used = True
                    L = len(prog)
                    cur = best.get(pid)
                    if cur is None or L < len(cur):
                        best[pid] = prog
                        cur = prog
                    al = alts.setdefault(pid, [])
                    if len(al) < alt_cap and L <= len(cur) + 20:
                        al.append(prog)
                if used:
                    n_files += 1
        except Exception:
            continue
    print(f"scanned {n_files} program files, {n_valid} valid programs, "
          f"{len(best)} puzzles covered")
    return best, alts


puzzles = load_puzzles(PZ_PATH)
BASE_PATH = CFG["out_dir"] / "merged_best.csv"

if CFG["resume"] and BASE_PATH.exists():
    best = {}
    for r in csv.DictReader(open(BASE_PATH, newline="")):
        best[r["id"]] = json.loads(r["program"])
    bad = []
    for pid, prog in list(best.items()):
        if pid not in puzzles:
            del best[pid]
            continue
        ok, _ = verify_program(puzzles[pid]["starting_values"], puzzles[pid]["targets"],
                               puzzles[pid]["value_limit"], prog)
        if not ok:
            bad.append(pid)
            del best[pid]
    print("resumed base:", len(best), "puzzles,", sum(len(v) for v in best.values()),
          "instructions | dropped invalid:", len(bad))
    scanned, alts = scan_programs(CFG["data_dir"], puzzles)
    n_new = 0
    for pid, prog in scanned.items():
        cur = best.get(pid)
        if cur is None or len(prog) < len(cur):
            best[pid] = prog
            n_new += 1
    print("merged from refreshed public pool:", n_new)
else:
    best, alts = scan_programs(CFG["data_dir"], puzzles)

# 可选：合并已有提交作为基线
seed_path = CFG.get("seed_submission")
if seed_path:
    sp = Path(seed_path)
    if not sp.is_absolute():
        sp = CFG["root"] / sp
    if sp.exists():
        n_seed = 0
        with open(sp, newline="") as f:
            for row in csv.DictReader(f):
                pid = row.get("id")
                if pid not in puzzles:
                    continue
                try:
                    prog = json.loads(row["program"])
                except Exception:
                    continue
                cur = best.get(pid)
                if cur is not None and len(prog) >= len(cur):
                    continue
                ok, _ = verify_program(puzzles[pid]["starting_values"], puzzles[pid]["targets"],
                                       puzzles[pid]["value_limit"], prog)
                if ok:
                    best[pid] = prog
                    n_seed += 1
        print("seed submission merged:", n_seed, "->", sp)
    else:
        print("seed submission not found:", sp)

missing = set(puzzles) - set(best)
print("base total:", sum(len(v) for v in best.values()), "| missing:", len(missing))
if missing:
    print("!! 缺少题目的程序，请检查数据集下载：", sorted(missing)[:5])
write_submission(CFG["out_dir"] / "merged_best.csv", best)
# 基线检查点：即使后续战役被中断，也已有可提交文件
write_submission(CFG["out_dir"] / "submission.csv", best)
print("base checkpoint ->", CFG["out_dir"] / "submission.csv")

# 供 hyperwalk --variants 使用的备选程序池（限制在热门集，控制体积）
VARIANT_PATH = CFG["out_dir"] / "variants.pfmt"
''')

# ------------------------------------------------------------------ engines
code(r'''
# ============================ Layer 3：编译公开引擎 ============================
def find_src(name):
    hits = glob.glob(str(Path(CFG["data_dir"]) / "**" / name), recursive=True)
    return Path(hits[0]) if hits else None


BITSH = """#include <algorithm>
#include <array>
#include <cassert>
#include <cctype>
#include <chrono>
#include <climits>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <functional>
#include <iostream>
#include <map>
#include <memory>
#include <numeric>
#include <queue>
#include <random>
#include <set>
#include <sstream>
#include <string>
#include <tuple>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>
"""

ENGINES = {}
BUILD_DIR = CFG["out_dir"] / "build"


def build_engine(name, src, patch_bits=False):
    if CXX is None or src is None:
        print("skip", name, "(no compiler or source)")
        return None
    src = Path(src)
    work = src
    if patch_bits:
        txt = src.read_text()
        if "#include <bits/stdc++.h>" in txt:
            work = BUILD_DIR / (name + "_src.cpp")
            work.write_text(txt.replace("#include <bits/stdc++.h>", BITSH, 1))
    out = BUILD_DIR / name
    try:
        if out.exists() and src is not None and out.stat().st_mtime >= Path(src).stat().st_mtime:
            print("cached   ", name)
            return out
    except OSError:
        pass
    cmd = [CXX, "-O3", "-march=native", "-std=c++20", str(work), "-o", str(out), "-pthread"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print("build FAIL", name, (r.stderr or "")[-300:])
        return None
    print("build OK  ", name)
    return out


if CFG["build_engines"]:
    ENGINE_SPECS = {
        "hyperwalk": ("hyperwalk.cpp", False),
        "mega_lns": ("mega_lns.cpp", False),
        "rb_wrs": ("rb_wrs.cpp", False),
        "triwalk": ("triwalk.cpp", True),
    }
    for name, (fname, patch) in ENGINE_SPECS.items():
        src = find_src(fname)
        eng = build_engine(name, src, patch)
        if eng:
            ENGINES[name] = eng

# 自研引擎（如果本目录带 src/lns.cpp）
LNS_BIN = None
LNS_SRC = CFG["root"] / "src" / "lns.cpp"
if CFG["campaign"].get("run_lns") and LNS_SRC.exists() and CXX:
    out = BUILD_DIR / "lns"
    if out.exists() and out.stat().st_mtime >= LNS_SRC.stat().st_mtime:
        LNS_BIN = out
        print("cached    lns (ours)")
    else:
        r = subprocess.run([CXX, "-O3", "-march=native", "-std=c++20", "-pthread",
                            str(LNS_SRC), "-o", str(out)], capture_output=True, text=True)
    if out.exists():
        LNS_BIN = out
    if LNS_BIN:
        pass
    else:
        print("build FAIL lns")

print("engines:", sorted(ENGINES), "| ours:", bool(LNS_BIN))
''')

# ------------------------------------------------------------------ campaign utils
code(r'''
# ============================ 战役工具 ============================
def write_pfmt(path, ids, progs):
    with open(path, "w") as out:
        for pid in ids:
            p = puzzles[pid]
            prog = progs[pid]
            out.write(f"P {pid} {len(p['starting_values'])} " +
                      " ".join(map(str, p["starting_values"])) + "\n")
            out.write(f"{len(p['targets'])} " + " ".join(map(str, p["targets"])) + "\n")
            out.write(f"{p['value_limit']} 48 {len(prog)}\n")
            for ins in prog:
                out.write(f"{ins[0]} {ins[1]} {ins[2]} {ins[3]}\n")


def parse_r_blocks(text):
    out = {}
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        parts = lines[i].split()
        if len(parts) >= 4 and parts[0] == "R":
            try:
                pid, new_len = parts[1], int(parts[3])
                prog = []
                for _ in range(new_len):
                    i += 1
                    q = lines[i].split()
                    prog.append([q[0], int(q[1]), int(q[2]), int(q[3])])
                out[pid] = prog
            except Exception:
                pass
        i += 1
    return out


def run_engine(name, ids, time_s, extra_args=None, seed=1):
    """分块并行运行一个引擎；返回 {pid: program}（只保留通过裁判且更短的）。"""
    if name not in ENGINES or not ids:
        return {}
    extra_args = list(extra_args or [])
    ids = [i for i in ids if i in puzzles]
    if not ids:
        return {}
    jobs = max(1, min(CFG["jobs"], len(ids)))
    chunks = [ids[i::jobs] for i in range(jobs)]
    results, lock = {}, threading.Lock()

    def work(idx_chunk):
        cidx, chunk = idx_chunk
        pf = CFG["out_dir"] / "tmp" / f"{name}_{uuid.uuid4().hex}.pfmt"
        write_pfmt(pf, chunk, best)
        cmd = [str(ENGINES[name]), "--time", str(time_s)] + extra_args
        print(f"[{name}] chunk {cidx} start: {len(chunk)} puzzles x {time_s}s", flush=True)
        _t0 = time.time()
        with open(pf) as fin:
            r = subprocess.run(cmd, stdin=fin, capture_output=True, text=True)
        try:
            pf.unlink()
        except OSError:
            pass
        got = parse_r_blocks(r.stdout)
        print(f"[{name}] chunk {cidx} done in {time.time() - _t0:.0f}s, "
              f"{len(got)} improved", flush=True)
        with lock:
            for pid, prog in got.items():
                if pid in puzzles:
                    results[pid] = prog

    with ThreadPoolExecutor(max_workers=jobs) as ex:
        list(ex.map(work, list(enumerate(chunks))))
    return results


def accept(results, source):
    """验证并接受更短的程序；返回 (n_improved, gain)。"""
    n = gain = 0
    with open(CFG["out_dir"] / "improvements.jsonl", "a") as log:
        for pid, prog in results.items():
            if pid not in puzzles:
                continue
            cur = best.get(pid)
            if cur is not None and len(prog) >= len(cur):
                continue
            ok, _ = verify_program(puzzles[pid]["starting_values"], puzzles[pid]["targets"],
                                   puzzles[pid]["value_limit"], prog)
            if not ok:
                continue
            gain += (len(cur) if cur else 0) - len(prog)
            best[pid] = prog
            n += 1
            log.write(json.dumps({"id": pid, "source": source, "old": len(cur) if cur else None,
                                  "new": len(prog)}) + "\n")
    return n, gain


def checkpoint(tag=""):
    write_submission(CFG["out_dir"] / "submission.csv", best)
    tot = sum(len(v) for v in best.values())
    print(f"[checkpoint {tag}] total={tot}")
    return tot


print("campaign utils ready")
''')

# ------------------------------------------------------------------ hotwarm
code(r'''
# ============================ 热门题定位 ============================
hot, warm = [], []
stats_files = glob.glob(str(Path(CFG["data_dir"]) / "**" / "puzzle_stats.csv"), recursive=True)
if stats_files:
    with open(stats_files[0], newline="") as f:
        for r in csv.DictReader(f):
            pid = r.get("id")
            if pid not in puzzles:
                continue
            try:
                d = float(r.get("days_since_move", 999))
            except Exception:
                d = 999.0
            if d < CD["hot_days"]:
                hot.append(pid)
            elif d < CD["warm_days"]:
                warm.append(pid)
    print("puzzle_stats:", stats_files[0])
else:
    print("未找到 puzzle_stats.csv，热门集退化为全部题目")

ALL_IDS = [pid for pid in puzzles if pid in best]
if not hot and not warm:
    hot = list(ALL_IDS)
HOT = sorted(set(hot))
HOTWARM = sorted(set(hot) | set(warm))
if CD.get("max_ids"):
    HOT = HOT[:CD["max_ids"]]
    HOTWARM = HOTWARM[:CD["max_ids"]]
print("hot:", len(HOT), "| hot+warm:", len(HOTWARM), "| all:", len(ALL_IDS))
(CFG["out_dir"] / "hot_ids.txt").write_text("\n".join(HOT))
(CFG["out_dir"] / "hotwarm_ids.txt").write_text("\n".join(HOTWARM))
# 本轮战役实际使用的题目集合（低核数/短会话建议 use_hot_only=True）
RUN_IDS = HOT if CD.get("use_hot_only") else HOTWARM
print("campaign set:", "hot" if CD.get("use_hot_only") else "hot+warm", "=", len(RUN_IDS), "puzzles")
''')

# ------------------------------------------------------------------ variants
code(r'''
# 构建变体池（供 hyperwalk --variants 交叉），限制在 hotwarm 且每题最多 10 个
VARIANT_PATH = CFG["out_dir"] / "variants.pfmt"
if "hyperwalk" in ENGINES:
    n_blocks = 0
    with open(VARIANT_PATH, "w") as out:
        for pid in RUN_IDS:
            p = puzzles[pid]
            for prog in alts.get(pid, [])[:10]:
                out.write(f"P {pid} {len(p['starting_values'])} " +
                          " ".join(map(str, p["starting_values"])) + "\n")
                out.write(f"{len(p['targets'])} " + " ".join(map(str, p["targets"])) + "\n")
                out.write(f"{p['value_limit']} 48 {len(prog)}\n")
                for ins in prog:
                    out.write(f"{ins[0]} {ins[1]} {ins[2]} {ins[3]}\n")
                n_blocks += 1
    print("variants blocks:", n_blocks, "->", VARIANT_PATH)
else:
    print("hyperwalk 不可用，跳过变体池")
''')

# ------------------------------------------------------------------ mega seeds
code(r'''
# ============================ mega-LNS 种子 ============================
def run_mega(ids, trials, width, delta, count, seed=29):
    if "mega_lns" not in ENGINES or not ids:
        return []
    ids = [i for i in ids if i in puzzles]
    jobs = max(1, min(CFG["jobs"], len(ids)))
    chunks = [ids[i::jobs] for i in range(jobs)]
    vlines, lock = [], threading.Lock()

    def work(idx_chunk):
        cidx, chunk = idx_chunk
        pf = CFG["out_dir"] / "tmp" / f"mega_{uuid.uuid4().hex}.pfmt"
        write_pfmt(pf, chunk, best)
        cmd = [str(ENGINES["mega_lns"]), str(trials), str(width), str(delta), str(count), str(seed)]
        print(f"[mega_lns] chunk {cidx} start: {len(chunk)} puzzles", flush=True)
        _t0 = time.time()
        with open(pf) as fin:
            r = subprocess.run(cmd, stdin=fin, capture_output=True, text=True)
        try:
            pf.unlink()
        except OSError:
            pass
        lines = [ln for ln in r.stdout.splitlines() if ln.startswith("V ")]
        print(f"[mega_lns] chunk {cidx} done in {time.time() - _t0:.0f}s, {len(lines)} V-lines",
              flush=True)
        with lock:
            vlines.extend(lines)

    with ThreadPoolExecutor(max_workers=jobs) as ex:
        list(ex.map(work, list(enumerate(chunks))))
    return vlines


SEED_PATH = CFG["out_dir"] / "mega_seeds_top2.txt"
if "mega_lns" in ENGINES:
    vlines = run_mega(RUN_IDS if RUN_IDS else ALL_IDS,
                      CD["mega_trials"], CD["mega_width"], CD["mega_delta"], CD["mega_count"])
    per = {}
    for ln in vlines:
        parts = ln.split()
        if len(parts) < 7:
            continue
        pid = parts[1]
        try:
            delta_v, chg = int(parts[4]), int(parts[5])
        except Exception:
            continue
        per.setdefault(pid, []).append((delta_v, -chg, ln))
    picked = []
    for pid, rows in per.items():
        rows.sort(key=lambda x: (x[0], x[1]))
        picked.extend(r[2] for r in rows[:2])
    SEED_PATH.write_text("\n".join(picked) + ("\n" if picked else ""))
    print("mega seeds:", len(picked), "for", len(per), "puzzles ->", SEED_PATH)
else:
    print("mega_lns 不可用，跳过种子")
''')

# ------------------------------------------------------------------ campaigns
code(r'''
# ============================ 长战役 ============================
# 每一轮：seeded hyperwalk（hot+warm）→ rb_wrs（hot）→ triwalk（hot）→ 自研 LNS（hot）
# 每条结果都会先过裁判，只有更短才接受；每轮结束写一次 submission 检查点。

def run_ours(ids, time_s):
    if not LNS_BIN or not ids:
        return {}
    ids_file = CFG["out_dir"] / "lns_ids.txt"
    ids_file.write_text("\n".join(ids))
    cur_csv = CFG["out_dir"] / "current_best.csv"
    write_submission(cur_csv, best)
    out_csv = CFG["out_dir"] / "tmp" / f"lns_{uuid.uuid4().hex}.csv"
    cmd = [str(LNS_BIN), "--puzzles", str(PZ_PATH), "--sub", str(cur_csv),
           "--out", str(out_csv), "--time", str(time_s), "--threads", str(CFG["jobs"]),
           "--ids", str(ids_file)]
    subprocess.run(cmd, capture_output=True, text=True)
    got = {}
    if out_csv.exists():
        with open(out_csv, newline="") as f:
            for row in csv.DictReader(f):
                try:
                    got[row["id"]] = json.loads(row["program"])
                except Exception:
                    continue
        try:
            out_csv.unlink()
        except OSError:
            pass
    return got


history = []
_jobs = max(1, CFG["jobs"])
print("estimated wall time per round: hyperwalk %.0f min, rb_wrs %.0f min, triwalk %.0f min"
      % (len(RUN_IDS) * CD["hw_time"] / _jobs / 60,
         len(HOT) * CD["rb_time"] / _jobs / 60,
         len(HOT) * CD.get("tri_time", 0) / _jobs / 60))
for rnd in range(int(CD["rounds"])):
    print(f"\n===== round {rnd + 1}/{CD['rounds']} =====")

    # 1) seeded hyperwalk
    if "hyperwalk" in ENGINES and RUN_IDS:
        args = []
        if SEED_PATH.exists() and SEED_PATH.stat().st_size > 0:
            args += ["--seed-sets", str(SEED_PATH)]
        if VARIANT_PATH.exists() and VARIANT_PATH.stat().st_size > 0:
            args += ["--variants", str(VARIANT_PATH)]
        args += ["--sched-tries", "40", "--sched-iters", "200000"]
        res = run_engine("hyperwalk", RUN_IDS, CD["hw_time"], args, seed=101 + rnd)
        n, g = accept(res, f"hyperwalk_r{rnd}")
        print(f"hyperwalk: improved={n} gain={g}")

    # 2) rb_wrs
    if "rb_wrs" in ENGINES and HOT:
        res = run_engine("rb_wrs", HOT, CD["rb_time"],
                         ["--seed", str(7 + rnd), "--maxk", "10", "--beam", "32"])
        n, g = accept(res, f"rb_wrs_r{rnd}")
        print(f"rb_wrs: improved={n} gain={g}")

    # 3) triwalk（可选，较慢）
    if "triwalk" in ENGINES and HOT and CD.get("tri_time", 0) > 0:
        res = run_engine("triwalk", HOT, CD["tri_time"],
                         ["--cap", "2", "--T", "0.2", "--rb", "0.85", "--deep", "0.4"])
        n, g = accept(res, f"triwalk_r{rnd}")
        print(f"triwalk: improved={n} gain={g}")

    # 4) 自研 LNS
    if LNS_BIN and HOT:
        res = run_ours(HOT, CD.get("lns_time", 60))
        n, g = accept(res, f"lns_r{rnd}")
        print(f"ours: improved={n} gain={g}")

    history.append(checkpoint(f"round{rnd + 1}"))
''')

# ------------------------------------------------------------------ final
code(r'''
# ============================ 最终合并 + 全量复验 ============================
FINAL = CFG["out_dir"] / "submission.csv"
write_submission(FINAL, best)
chk = verify_file(FINAL, puzzles)
print(f"submission: {FINAL}")
print(f"rows={chk['rows']} total={chk['total']} errors={len(chk['errors'])} missing={len(chk['missing'])}")
if chk["errors"]:
    print("first errors:", chk["errors"][:5])
if chk["missing"]:
    print("missing:", chk["missing"][:5])

# 排行榜情报（若下载了 boruikang 数据集）
snaps = glob.glob(str(Path(CFG["data_dir"]) / "**" / "frontier_analysis_snapshot.json"), recursive=True)
if snaps:
    try:
        k = json.load(open(snaps[0])).get("kpis", {})
        print("\nLB snapshot:", json.load(open(snaps[0])).get("generated_utc"))
        for key in ["top1_score", "top10_score", "gold_cutoff_score", "top100_score",
                    "silver_cutoff_score", "bronze_cutoff_score"]:
            print(f"  {key}: {k.get(key)}")
    except Exception as e:
        print("snapshot read failed:", e)
''')

# ------------------------------------------------------------------ notes
md(r"""
## 说明与调参

**时间预算与自动档位**：notebook 会按 CPU 核数自动选择战役档位（可用 `ELF_PROFILE=server/mid/small/off` 覆盖）：

| 档位 | 条件 | 配置 | 单轮时长（约） |
|---|---|---|---|
| server | ≥16 核 | hot+warm，300s/题，3 轮 | 1.5 小时/轮 |
| mid | 8–15 核 | hot+warm，180s/题，2 轮 | 1.5 小时/轮 |
| small | <8 核（如 Kaggle 4 vCPU） | 仅 hot，90s/题，1 轮 | 1.5~2 小时 |

基线合并后会**立即写一次 `elf_out/submission.csv`**，即使战役被中断也有可提交文件；
战役结果只在整轮结束后写检查点，请让单轮时长留出余量。

**已验证的负结果（别重复投入）**：
- 对已饱和程序的深度 ≤5 局部重综合、后缀重规划、多起点近优程序重跑：0 收益；
- mega-LNS 值集单独跑（不接 hyperwalk 种子）：几乎 0；
- 跨程序 helper 导入（单/双 helper + 精确成本）在 1000 题上全 0。

**最稳定的收益来源**：每几小时重跑本 notebook（或只跑前两个单元 + 下载单元）刷新公开池，
逐题合并通常降 1~10 步。

**合法性**：所有程序在进入 `submission.csv` 前都经过精确裁判；最终文件还会整体回放一次
（行数、ID 完整性、每条程序）。公开引擎与数据集均为 Apache-2.0/CC0，请保留出处说明。
""")

# ------------------------------------------------------------------ write
nb = nbf.v4.new_notebook()
nb["cells"] = cells
nb["metadata"] = {
    "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
    "language_info": {"name": "python", "version": "3.10"},
}
with open(OUT, "w") as f:
    nbf.write(nb, f)
print("wrote", OUT, "cells:", len(cells))
