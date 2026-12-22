# Santa 2026 — The Elf Calculator · 项目进度总览

_整理日期：2026-12-22（本地数据快照截至 2026-12-14；排行榜快照 2026-12-14 01:02 UTC）_

---

## 0. 一句话总结

围绕 Kaggle 优化赛 **Santa 2026 – The Elf Calculator**（截止 2027-01-28，$50k 奖池），
我们搭建了一套「**公开池自动刷新 + 多引擎搜索战役 + 精确裁判兜底**」的流水线，
把 1000 道题的总指令数从官方基线 **1,490,379** 压到 **124,475**（约 12 倍），
全部 1000 个程序通过严格复验，并完成了本地、Kaggle Notebook、AutoDL 服务器三种部署形态。

---

## 1. 赛题与评分模型

- 1000 道题；每题给定若干起始值（放在寄存器 0..n-1）、一组目标数与 `value_limit`。
- 最多 48 个寄存器；指令 `["op", i, j, d]`，`op ∈ {+,-,*,/}`；先读后写、允许别名与重复源；
  - 减法要求 `a > b`；除法要求整除；结果必须为正整数且 ≤ `value_limit`。
- 目标值只需在**任意时刻的任意寄存器**出现一次即可（覆盖后仍有效）。
- **分数 = 所有程序指令数之和，越低越好**；每条指令都计数（包括重复值指令与目标覆盖后的指令）。
- 每题限制：≤ 4096 条指令、≤ 128 KiB 的 JSON 单元格。
- 提交格式：UTF-8 CSV，两列 `id,program`，覆盖 `scored_0001`..`scored_1000`。

核心推论：每条指令最多产生 1 个新目标 → 全量下界约 27k；但目标为 1e14~1e18 的"随机感"大数，
真正可达到的水平在 ~125 步/题，依赖大量共享中间值。

---

## 2. 成绩与里程碑

| 里程碑 | 总指令数 | 说明 |
|---|---:|---|
| 官方 `sample_submission.csv` | 1,490,379 | 提供的基线（单题最多 2,873） |
| 公开结构图谱种子 | 131,946 | 已验证的确定性基线 |
| 全公开池逐题合并（首次） | 124,832 | 1000/1000 精确复验通过，约 11.9× |
| 首轮战役 + 刷新 | 124,831 → 124,818 | seeded hyperwalk 缩短 scored_0160（169→168）；公开池刷新 |
| 长战役 + 刷新 | 124,818 → 124,815 | seeded hyperwalk 缩短 scored_0475（175→174）；公开池刷新 |
| 公开前沿大更新（2026-12-14） | 124,496 | 195 题变短，单次 **-319**（124,815 → 124,496） |
| **当前提交（`submission.csv`）** | **124,475** | 再刷新 **-21**（14 题变短）；1000/1000 复验通过 |

**进度曲线**：1,490,379 → 131,946 → 124,832 → 124,815 → 124,496 → **124,475**。

### 排行榜参考（2026-12-14 01:02 UTC 快照）

| 档位 | 分数 | 与本提交（124,475）差距 |
|---|---:|---:|
| top1 | 120,300 | +4,175 |
| top10 截止 | 122,698 | +1,777 |
| 金牌线（20 名） | 123,306 | +1,169 |
| 前 50 | 123,879 | +596 |
| 前 100 | 124,281 | +194 |
| **银牌线（263 名）** | **124,469** | **+6（差 6 步）** |
| **铜牌线（527 名）** | **124,480** | **-5（已越过）** |

> 注：榜单每日变动；top1 曾从 122,322 跳到 120,800/120,300，提示头部有结构性新方法。
> 公开前沿同样在快速更新（本周期 3 天内 124,832 → 124,475）。

---

## 3. 时间线（工作记录）

| 阶段 | 内容与结论 |
|---|---|
| 数据画像与逆向 | 统计目标位数/汉明重量/因子结构；测试「短表达式」「共享原子」「m·aᵢ·aⱼ+e」等生成器假设。结论：结构真实（共享基/原子因子存在），但重构成本不低于现配方，不可廉价恢复。 |
| Layer 1 | Python 精确裁判 + C++ 复刻；验证 131,946 步图谱种子全部合法；与官方示例对齐。 |
| Layer 2 | 全公开池逐题合并（pool.py）：124,832；后续刷新到 124,819→124,475。 |
| Layer 3（自研） | C++20 值级 DAG-LNS（重推导、共享 helper 删除与消费者不动点修复、两步/三步深重建、重定向、GCD 共享、SA 接受、贪心链下降、48 寄存器调度、不变量校验）。 |
| Layer 3（公开组合） | 经授权编译 hyperwalk / mega_lns / rb_wrs / triwalk / co_beam，形成种子流水线与多配置战役。 |
| 战役实验 | 大量实验，确认公开前沿是强局部最优；仅 seeded hyperwalk 在两个题上各挤出 1 步。 |
| 负结果验证 | 深度 ≤5 局部重合成、跨程序 helper 导入（单/双 helper、精确成本，全 1000 题 0 收益）、mega 值集单跑、变体交叉、rb_wrs/triwalk 热门题长跑 —— 均无显著收益。 |
| 自动化 | `refresh.py`（刷新+合并+复验+历史+锁）、`daily_check.py`（报告+榜单差距）、`campaign.py`（并行战役+复验）、`merge_final.py`、`server_round.sh`、`build_server_engines.sh`。 |
| 服务端与 Notebook | 生成自包含 `ElfCalculator_pipeline.ipynb`（15 单元，可断点续跑、自动档位、环境自检、路径发现）；Kaggle 上已实跑通（Python 3.13 / g++ 13.3 / 4 vCPU，基线 124,502）；AutoDL 服务器部署（数据与提交已同步、g++ 16.2.0 与 kaggle CLI 已装、凭证待修正、新脚本待同步）。 |

---

## 4. 最终方案架构

```
┌─────────────────────────────────────────────────────────────────────┐
│ 公开数据集（14 个，社区 Apache-2.0/CC0，每日约更新 4 次）            │
│  ishankarnick / zhurunda / georgymamarin / alexchilton /           │
│  goodpjw2008 / sefacicek46 / raunakdey07 / rosswade / konbu17 /     │
│  kmmmvs / evgendvorkin / pablodiegoo / boruikang 等                 │
└───────────────┬─────────────────────────────────────────────────────┘
                │ ① py/refresh.py（下载→合并→复验→仅变好才更新）
                ▼
     best_solutions/merged_best.csv（公开池逐题最短，当前 124,475）
                │
   ② 战役：mega 种子 → seeded hyperwalk → rb_wrs → (triwalk / 自研 LNS)
                │  py/campaign.py、py/server_round.sh、Notebook
                ▼
   best_solutions/current_best.csv → 合并输出 CSV
                │
   ③ py/merge_final.py + py/refresh.py：逐题取最短 + 1000/1000 精确回放
                ▼
          submission.csv（当前 124,475）
```

### 4.1 Layer 1：精确裁判

- `py/verify.py`（Python）与 `src/elfcore.hpp`（C++）：实现全部规则（48 寄存器、起始寄存器映射、
  读后写别名、减法有序、整除、正数、`value_limit`、4096 指令、128 KiB 单元格、目标覆盖持久）。
- 历史验证：图谱种子 131,946 步、全部公开程序池（11k+ 程序）、每次战役输出与最终提交。
- 交叉验证：Python 裁判与 C++ 复刻各回放一遍最终提交（`schedule ok=999, bad=1` 仅指我们
  的重调度器对 scored_0450（含 1 条合法重复值指令）无法重排，程序本身合法）。

### 4.2 Layer 2：基线构造与公开池合并

- `py/pool.py`：扫描 `data/**/*.csv`，逐条验证并逐题保留最短合法程序 → `merged_best.csv`。
- `py/construct.py`：从零构造的确定性基线（1 的构造、1/2 步闭包、二进制法回退、线性扫描寄存器分配），
  作为兜底与验证用途（示例：scored_0001 构造出 2100 步，而前沿为 216 步）。

### 4.3 Layer 3：搜索引擎

**自研 C++20 引擎**（`src/lns.cpp` + `src/elfcore.hpp`，pthread 并行）：

- 表示：值级 DAG（每个不同值一个节点：`(value, op, 源值1, 源值2, 位置)`）；成本 = 非起始节点数。
- 动作：重推导（禁用原操作数）、删共享 helper 并原地修复所有消费者（不动点）、两步深重建、
  操作数重定向、GCD 因子共享、三步深重建（1-op 可达哈希表）。
- 防环：前向污染集（taint）；任何替换不得依赖被删值。
- 接受：严格变短；等长小概率；变长 SA（T=0.25）；删除后贪心链下降；偏离最优 >6 步回滚。
- 调度：位置键 Kahn 拓扑序 + 线性扫描寄存器分配（last-use 释放）；调度失败拒绝改进。
- 不变量：调度前校验每节点 `a op b == value`；最终由 C++ 裁判回放。

**公开 Apache-2.0 引擎组合**（`bin/` 与 `bin_server/`）：

| 引擎 | 角色 |
|---|---|
| `hyperwalk` | 值集合退火 + 深重建 + 精确 48 寄存器调度；当前主力 |
| `mega_lns` | 撕裂目标簇/hub 重综合出候选值集，作为 hyperwalk 种子 |
| `rb_wrs` | 保留主干、联合重综合 K 个目标（共享因子/余数/差值） |
| `triwalk` | 值集合退火（三元组闭包） |
| `co_beam` | 从零构造的 backward beam 合成器（留作参考，未用于冲刺） |

种子流水线：`mega_lns` → 每题取最优 2 个值集 → `hyperwalk --seed-sets`。

### 4.4 编排与自动化

| 脚本 | 作用 |
|---|---|
| `py/verify.py` | 精确裁判（单文件/整文件/库函数） |
| `py/pool.py` | 公开池逐题合并，写 `merged_best.csv` / `merge_report.csv` / `merge_summary.json` |
| `py/merge_final.py` | 基线 + 多个输出池逐题取最短 + 全量复验 + 写提交 CSV |
| `py/pfmt.py` | 社区 pfmt 文本块转换 |
| `py/campaign.py` | 分块并行运行引擎（hyperwalk/triwalk/rb_wrs/mega_lns），解析 R/V 输出并逐题复验 |
| `py/refresh.py` | 定时刷新：下载 14 数据集 → pool → 合并当前提交与全部战役输出 → 全量复验 → 仅变好才替换（备份、历史、锁） |
| `py/daily_check.py` | 日常检查：提交回放、24h 刷新收益、榜单差距、剩余天数 |
| `py/altpool.py` / `py/recombine_probe.py` | 跨程序重组实验（收集 11,141 个备选程序；单/双 helper 导入精确评估） |
| `py/build_server_engines.sh` | 服务器端编译 5 个引擎（自动探测 C++20 编译器，triwalk 自动打补丁） |
| `py/server_round.sh` | 服务器端一轮完整战役（refresh → mega 种子 → hyperwalk → rb_wrs → 可选 triwalk/LNS → 合并复验） |
| `py/make_notebook.py` | 生成自包含 Notebook（正本 + code-only 版） |
| `ElfCalculator_pipeline.ipynb` | 自包含长跑 Notebook（15 单元；自动档位/环境自检/断点续跑/进度打印） |
| `ElfCalculator_pipeline_codeonly.ipynb` | 纯代码 12 单元版本（避免 Markdown 被误跑） |

### 4.5 Notebook 自动档位

| 档位 | 条件 | 配置 | 单轮约 |
|---|---|---|---|
| server | ≥16 核 | hot+warm 324 题，300s/题，3 轮 | 1.5 h/轮 |
| mid | 8–15 核 | hot+warm，180s/题，2 轮 | 1.5 h/轮 |
| small | <8 核（如 Kaggle 4 vCPU） | 仅 hot 182 题，90s/题，1 轮 | 1.5~2.5 h |

可用 `ELF_PROFILE=server/mid/small/off` 覆盖；环境变量：`ELF_JOBS`、`ELF_DATA_DIR`、
`ELF_OUT_DIR`、`ELF_NO_DOWNLOAD`、`ELF_SEED_SUB`、`ELF_PUZZLES`、`ELF_SETUP`、`ELF_SMOKE`。

---

## 5. 实验记录与结果

### 5.1 有收益的尝试

| 项目 | 结果 |
|---|---|
| 全公开池逐题合并（多次刷新） | 131,946 → 124,832 → 124,815 → 124,496 → **124,475** |
| seeded hyperwalk（mega 值集作种子） | scored_0160 169→168；scored_0475 175→174 |
| 公开池刷新（2026-12-14） | 单次 -319（195 题变短），随后再 -21（14 题） |

### 5.2 战役汇总表

| 战役 | 预算 | 题数 | 改进 | 收益 |
|---|---|---:|---:|---:|
| hyperwalk 默认配置 | 8s/题，12 线程 | 1000 | 0 | 0 |
| triwalk（cap2/T0.2/rb0.85/deep0.4） | 60s/题，热门集 | 157 | 0（解析 bug 丢结果；后重跑 30s 亦 0） | 0 |
| mega-LNS 值集 | 24 trials 全量 | 952 题有种子 | 0 更短；340 个等长种子 | — |
| mega-LNS 值集 | 200 trials 热门集 | 157 | 0 更短；199 个等长种子 | — |
| seeded hyperwalk（mega 种子） | 90s/题，热门集 | 157 | 1 | -1（scored_0160） |
| triwalk（修正解析） | 30s/题，热门集 | 157 | 0 | 0 |
| seeded hyperwalk（全部有种子题） | 20s/题 | 952 | 1 | -1（同题） |
| rb_wrs（联合重建） | 60s/题，热门集 | 127 | 0 | 0 |
| seeded hyperwalk（新前沿） | 120s/题，hot+warm | 218 | 0 | 0 |
| 自研 deep3 LNS | 30s/题，热门集 | 12 | 0 | 0 |
| 跨程序重组探针（单/双 helper） | 精确成本，全量 | 1000 | **0** | 0 |
| rb_wrs 长跑 | 240s/题，热门集 | 127 | 0 | 0 |
| seeded hyperwalk 长跑 | 240s/题，热门集 | 127 | 1 | -1（scored_0475） |
| hyperwalk 变体交叉（11,141 备选程序） | 240s/题，hot+warm | 218 | 0 | 0 |
| 公开池刷新（多轮） | 下载+合并 | 1000 | 大量 | -13 → -319 → -21 |

### 5.3 负结果（避免重复投入）

- 深度 ≤5 的局部重合成 / 后缀重规划 / 多起点近优程序重跑：0 收益；
- mega-LNS 值集单独跑（不接 hyperwalk 种子）：几乎 0；
- 跨程序 helper 导入（单/双 helper + 共享 cone + 精确剪枝成本）在 1000 题上全 0；
- rb_wrs / triwalk / 变体交叉在热门题上的长时运行：0；
- 生成器结构逆向：原子/共享基真实存在，但重构成本不低于现配方，不可廉价利用。

---

## 6. 文件结构与说明

```
Santa 2026 - The Elf Calculator/
├── submission.csv                 ★ 最终提交（124,475，1000/1000 复验通过）
├── puzzles.csv / practice_puzzles.csv / sample_submission.csv   赛题数据
├── README.md / CREDITS.md
├── docs/
│   ├── REPORT.md                  方法与结果报告（_较早版本_）
│   ├── RESUME.md                  交接与运行手册
│   └── PROGRESS.md                本文件
├── py/                            全部 Python/Shell 工具（见 4.4）
├── src/
│   ├── elfcore.hpp                解析/模拟/裁判/调度（C++20 复刻）
│   └── lns.cpp                    自研值级 DAG-LNS 引擎
├── bin/                           本机（macOS）编译的引擎（public + lns）
├── bin_server/                    为服务器编译的引擎（auto-detect g++；含 triwalk patched 源）
├── best_solutions/
│   ├── merged_best.csv            公开池逐题合并（当前 124,475）
│   ├── current_best.csv           池 + 提交 + 战役输出合并（战役 base）
│   ├── refresh_history.jsonl      刷新历史（含榜单快照）
│   ├── alt_pool.jsonl             11,141 个备选程序（重组实验用）
│   ├── mega_seeds_top2.txt        mega 种子（1893 条）
│   ├── round_*.csv / hw_seeded_*.csv / rb_*.csv / triwalk_*.csv  战役输出
│   └── backups/                   旧提交备份
├── data/                          14 个公开数据集（约 115 MB）+ 变体池 variants_all.pfmt
├── logs/                          refresh.log / daily.log / round_*.log
├── elf_out/                       Notebook/本机运行产物（merged_best、submission、build）
├── exp/                           实验脚本（MITM 原型、调度自测等，非生产）
├── ElfCalculator_pipeline.ipynb          自包含长跑 Notebook（15 单元）
└── ElfCalculator_pipeline_codeonly.ipynb 纯代码版（12 单元）
```

---

## 7. 运行手册

### 7.1 Kaggle Notebook（推荐，零配置）

1. Create → Notebook → `File → Import Notebook` 上传最新的 `ElfCalculator_pipeline.ipynb`（或 code-only 版）。
2. `Add Data → Competitions → Santa 2026`（可选；不挂载时 Notebook 会自动用 Kaggle 内置凭证下载 `puzzles.csv`）。
3. **Run All**。自检应显示：Python 3.13、C++20 OK、`campaign profile: small`（4 vCPU → 仅 hot 182 题 × 90s × 1 轮，约 1.5~2.5 小时）。
   流程：下载 14 数据集 → 合并基线（立即写 `elf_out/submission.csv` 检查点）→ 编译引擎 → mega 种子 → 战役 → 合并复验。
4. 完成后下载 `/kaggle/working/elf_out/submission.csv` 提交。
5. 也可 `Save Version → Save & Run All (Commit)` 无人值守（注意单次运行时限）。

实测记录（2026-12-14）：14 个数据集 + puzzles.csv 全部下载成功；4 个引擎编译成功；基线 124,502（略旧于本地 124,475）。

### 7.2 AutoDL 服务器 CLI

```bash
cd "/Santa 2026 - The Elf Calculator"
# 依赖：Python 3.10 于 /root/miniconda3/bin/python3；g++ 16.2.0（conda-forge gxx_linux-64）
# 1) 刷新（需要有效 ~/.config/kaggle/kaggle.json 或 --no-download 用缓存）
/root/miniconda3/bin/python3 -I py/refresh.py
# 2) 日常检查
/root/miniconda3/bin/python3 -I py/daily_check.py
# 3) 编译引擎（一次）
bash py/build_server_engines.sh
# 4) 跑一轮战役（32 核约 1.5 小时）
JOBS=$(nproc) HW_TIME=300 RB_TIME=300 TRI_TIME=0 LNS_TIME=0 bash py/server_round.sh
```

crontab（服务器）：

```cron
SHELL=/bin/bash
PATH=/root/miniconda3/bin:/usr/local/bin:/usr/bin:/bin
0 */6 * * * cd "/Santa 2026 - The Elf Calculator" && /root/miniconda3/bin/python3 -I py/refresh.py >> logs/cron.log 2>&1
0 9 * * *   cd "/Santa 2026 - The Elf Calculator" && /root/miniconda3/bin/python3 -I py/daily_check.py >> logs/daily_cron.log 2>&1
0 1 * * *   cd "/Santa 2026 - The Elf Calculator" && JOBS=$(nproc) HW_TIME=300 RB_TIME=300 bash py/server_round.sh >> logs/round_cron.log 2>&1
```

### 7.3 本地 macOS 自动化

```cron
0 */6 * * * cd "/Users/owen/Desktop/Santa 2026 - The Elf Calculator" && /Users/owen/miniforge3/envs/synthid/bin/python3 -I py/refresh.py >> "/Users/owen/Desktop/Santa 2026 - The Elf Calculator/logs/cron.log" 2>&1
0 9 * * *  cd "/Users/owen/Desktop/Santa 2026 - The Elf Calculator" && /Users/owen/miniforge3/envs/synthid/bin/python3 -I py/daily_check.py >> "/Users/owen/Desktop/Santa 2026 - The Elf Calculator/logs/daily_cron.log" 2>&1
```

macOS 注意：项目在 `~/Desktop` 下，需要给 `/usr/sbin/cron` 授予「完全磁盘访问权限」，否则访问报 `Operation not permitted`；Mac 休眠时 cron 不执行。也可把项目移出 Desktop 或用 launchd。

### 7.4 日常检查命令

```bash
python3 -I py/verify.py submission.csv puzzles.csv      # 全量复验
python3 -I py/daily_check.py                            # 提交/24h收益/榜单差距/剩余天数
tail -3 best_solutions/refresh_history.jsonl            # 刷新历史
```

---

## 8. 部署现状与待办

### 已完成

- 本地（macOS）：全部代码、数据、提交、历史；refresh/daily_check/round 均验证通过。
- Kaggle Notebook：已实际跑通（下载、编译、合并、战役）；基线 124,502（当次数据快照）；4 引擎编译成功。
- AutoDL 服务器：
  - 项目目录 `/Santa 2026 - The Elf Calculator`，已同步 `data/`、`best_solutions/`、`puzzles.csv`、`submission.csv`（124,475）；
  - `refresh.py --no-download` 实测通过（11~15 秒，0 错误）；`daily_check.py` 正常；
  - 已安装 conda-forge `gxx_linux-64`（GCC 16.2.0，支持 C++20）；
  - 已安装 `kaggle 1.7.4.5` 到 `/root/miniconda3`（Python 3.10）。

### 待办（按优先级）

1. **修正服务器 Kaggle 凭证**：上次运行报 `KeyError: 'username'`，说明 `/root/.config/kaggle/kaggle.json`
   内容缺失/为空。需写入真实的 `{"username": "...", "key": "..."}`（同时放一份到 `~/.kaggle/kaggle.json`，
   `chmod 600`），再用 `/root/miniconda3/bin/kaggle datasets list -s "santa 2026"` 验证；然后运行
   `python3 -I py/refresh.py`（不带 `--no-download`）看 `downloads: 14 ok`。
2. **同步新脚本到服务器**：`py/build_server_engines.sh`、`py/server_round.sh`、`py/refresh.py`、
   `py/daily_check.py` 在服务器上尚缺失（服务器 `py/` 是较早快照）。从 Mac `rsync/scp` 过去。
3. **在服务器编译并跑一轮战役**：`bash py/build_server_engines.sh` → `bash py/server_round.sh`（32 核约 1.5 小时）。
4. **挂 cron**（第 7.2 节）：刷新每 6 小时、检查每天 9 点、战役每天 1 点。
5. **Kaggle 路线**：用最新 notebook `Run All`（约 2.5 小时），下载 `elf_out/submission.csv`，与本地/服务器结果取短合并。
6. **目标**：银牌线 124,469（差 6 步，快照值）→ 一次有效刷新或一轮战役即可跨过；前 100（124,281，差 194 步）需持续数天运行。
7. **情报监控**（可选）：关注新数据集/新引擎；top1 从 122,322 跳到 120,300 提示头部出现新方法，若公开即可吸收。

---

## 9. 经验与坑（已解决）

| 问题 | 原因与解决 |
|---|---|
| Kaggle `ConcurrencyViolation` 保存 notebook 报错 | 同一 notebook 多标签页/旧草稿序列冲突；关掉其他标签页硬刷新或复制为新 notebook；与提交文件无关 |
| 运行 notebook 报 `invalid character in identifier`（中文行） | Markdown 说明单元被当代码执行；改回 Markdown 或用 `ElfCalculator_pipeline_codeonly.ipynb` |
| `puzzles.csv 缺失` 的 SystemExit | 工作目录没有 puzzles.csv 且竞赛 API 下载失败；notebook 现自动搜索 `ELF_PUZZLES`/cwd/`/kaggle/input/*/puzzles.csv`，并给出三种修复提示 |
| Kaggle 4 vCPU 默认预算约 11 小时 | 改自动档位：<8 核用 small（hot 182 题 × 90s × 1 轮 ≈ 2 小时）；基线合并后立即写检查点 |
| 服务器 `/root/miniconda3/bin/python3` 版本误判 | shell 是 Python 3.10；notebook 内核是 3.7（不同环境）。refresh/daily_check 为纯标准库，3.7+ 可跑 |
| `kaggle` 报 `No module named kaggle.__main__` / `KeyError: 'username'` | kaggle 1.7.4.5 没有 `python -m` 入口且只认 console `kaggle`；配置目录是 `/root/.config/kaggle/`；`refresh.py` 已改为自动查找解释器同目录的 `kaggle`，并修正凭证文件即可 |
| conda 清华镜像 403（anaconda/pkgs/main） | 镜像停服 Anaconda 默认频道；改用 `--override-channels -c conda-forge`，或改 `channel_alias` 为 BFSU/官方 |
| 系统 g++ 5.4 无法编译 C++20 引擎 | `conda install -y --override-channels -c conda-forge gxx_linux-64` → GCC 16.2.0；`build_server_engines.sh` 自动探测 |
| `kmmvs/santa-2026-improver-programs` 下载失败 | 数据集已无权限/私有；刷新脚本自动使用缓存数据继续 |
| C++ 重调度器对 scored_0450 报 `schedule fail` | 该程序含 1 条合法重复值指令，重排压力 >48 寄存器；程序本身经精确裁判回放合法（规则允许重复值指令） |
| 战役结果丢失 | 旧版 campaign.py 把 triwalk 输出误当 mega 值集丢弃（已修）；战役结果只在整轮结束写检查点（已加基线检查点） |

---

## 10. 已知局限

- 公开程序已处于强局部最优：我们的 LNS、rb_wrs、triwalk、跨程序重组等在该前沿上收益接近 0；
- 与头部（120,300）的 4,175 步差距需要结构性新方法，当前只能等其公开后通过刷新吸收；
- 战役边际收益约 1 步 / 85 分钟（12 核），远低于刷新收益；
- 生成器结构（共享基/原子）真实存在但不可廉价利用（社区实验与我们的探针一致）。

---

## 11. 出处与许可

公开程序池、结构分析与引擎均为 Kaggle Santa 2026 社区的 Apache-2.0 / CC0 作品，
主要作者包括：ozertuu、Ertuğrul Özer（asteriospanoras）、goodpjw2008、alexchilton、
sefacicek46、raunakdey07、rosswade、georgymamarin、ishankarnick、pablodiegoo、
konbu17、kmmvs、dennis6886、zhurunda、sidhaarthshree、boruikang、nevska、evgendvorkin 等
（详见各数据集 README 与 `CREDITS.md`）。
本项目自有代码：`src/elfcore.hpp`、`src/lns.cpp` 与 `py/` 流水线、两份 Notebook 及脚本文档。
