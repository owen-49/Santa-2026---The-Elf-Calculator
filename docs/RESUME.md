# RESUME — 明天从这里继续

## 服务器挂机：用 ElfCalculator_pipeline.ipynb

项目根目录的 `ElfCalculator_pipeline.ipynb` 是自包含长跑流水线（公开池刷新 → 合并 →
编译 hyperwalk/mega_lns/rb_wrs/triwalk/自研 LNS → mega 种子 → 长战役 → 逐题合并 →
全量复验 → submission.csv），可 `Run All` 或 papermill 后台跑：

```bash
pip install kaggle
# 凭证：~/.kaggle/kaggle.json 或 KAGGLE_USERNAME/KAGGLE_KEY
papermill ElfCalculator_pipeline.ipynb run_$(date +%F).ipynb
```

关键配置在第一个代码单元：`jobs`（设为服务器核数）、`campaign.hw_time/rb_time/tri_time`
（每题预算）、`campaign.rounds`、`datasets`。`ELF_SMOKE=1` 可先做 12 题 × 5 秒的冒烟测试；
`ELF_NO_DOWNLOAD=1` 跳过联网；`ELF_DATA_DIR`/`ELF_OUT_DIR`/`ELF_JOBS` 可覆盖路径与核数。
重跑是安全的，会校验断点基线并把新下载的公开程序合并进来。

## A. 自动刷新（cron，最高性价比）

```bash
python3 -I py/refresh.py                 # 下载 14 个数据集 -> 合并 -> 复验 -> 仅变好才更新 submission.csv
python3 -I py/refresh.py --no-download   # 只用缓存数据
python3 -I py/refresh.py --force         # 忽略 6 小时锁
```

cron 示例（每 6 小时）：

```
0 */6 * * * cd "/Users/owen/Desktop/Santa 2026 - The Elf Calculator" && /usr/bin/python3 -I py/refresh.py >> logs/cron.log 2>&1
```

每次运行约 40 秒；历史写入 `best_solutions/refresh_history.jsonl`（含 pool/候选/提交总分、改进数、榜单快照）。

### 日常检查（每天 09:00）

```bash
python3 -I py/daily_check.py           # 提交复验 + 24h 刷新收益 + 榜单差距 + 剩余天数
python3 -I py/daily_check.py --no-verify   # 快速版（跳过回放）
```

输出追加到 `logs/daily.log`。cron：

```
0 9 * * * cd "/Users/owen/Desktop/Santa 2026 - The Elf Calculator" && /Users/owen/miniforge3/envs/synthid/bin/python3 -I py/daily_check.py >> logs/daily_cron.log 2>&1
```

### 服务器部署（refresh 为纯 Python，3.7+ 可跑）

1. 把 `py/`、`data/`（约 115 MB）、`puzzles.csv`、最新 `submission.csv`、`best_solutions/` 拷到服务器项目目录；
2. 测试：`python3 -I py/refresh.py --no-download && python3 -I py/daily_check.py`；
3. crontab（服务器时区）：

```
0 */6 * * * cd "/root/autodl-tmp/Santa 2026 - The Elf Calculator" && python3 -I py/refresh.py --no-download >> logs/cron.log 2>&1
0 9 * * * cd "/root/autodl-tmp/Santa 2026 - The Elf Calculator" && python3 -I py/daily_check.py >> logs/daily_cron.log 2>&1
```

4. 若要在服务器上自动下载新数据集：装好 Python 3.11 的 `elf` 环境与新版 kaggle、放好
   `~/.kaggle/kaggle.json`，然后用该解释器运行 refresh（去掉 `--no-download`）：
   `/root/miniconda3/envs/elf/bin/python3 -I py/refresh.py`。

## B1. 纯命令行战役（不使用 notebook）

```bash
# 1) 安装 C++20 编译器（服务器系统 g++ 5.4 太旧时）
conda install -y --override-channels -c conda-forge gxx_linux-64

# 2) 编译 5 个引擎到 bin_server/（自动探测 C++20 编译器，triwalk 自动打补丁）
bash py/build_server_engines.sh

# 3) 跑一轮：refresh 基线 -> mega 种子 -> seeded hyperwalk -> rb_wrs -> 合并复验
JOBS=$(nproc) HW_TIME=300 RB_TIME=300 TRI_TIME=0 LNS_TIME=0 bash py/server_round.sh
```

可调环境变量：`JOBS`、`HW_TIME`、`RB_TIME`、`TRI_TIME`、`LNS_TIME`、
`IDS`（默认 `data/hotwarm_ids.txt`）、`HOT_IDS`（默认 `data/hot_ids.txt`）、`BIN_DIR`、`PYTHON`。
每轮的日志在 `logs/round_<时间戳>.log`，结束后自动写检查点与 `submission.csv`。

夜间 cron（可选）：

```
0 1 * * * cd "/Santa 2026 - The Elf Calculator" && JOBS=$(nproc) HW_TIME=300 RB_TIME=300 bash py/server_round.sh >> logs/round_cron.log 2>&1
```

## B2. 战役档位（notebook 自动选择）

| 档位 | 触发 | 配置 | 单轮约 |
|---|---|---|---|
| server | ≥16 核 | hot+warm，300s，3 轮 | 1.5 h/轮 |
| mid | 8–15 核 | hot+warm，180s，2 轮 | 1.5 h/轮 |
| small | <8 核 | 仅 hot，90s，1 轮 | 1.5~2 h |

`ELF_PROFILE=server/mid/small/off` 可手动覆盖。服务器夜间跑 server 档（约 4.5 小时 3 轮），
跑完把 `elf_out/submission.csv` 拷回本地，作为 `ELF_SEED_SUB` 或 `--extra` 合并。

_最后更新：2026-12-14（基线 124,496）_

## 当前状态

- **submission.csv = 124,815 步**，1000/1000 题通过严格复验（`python3 -I py/verify.py submission.csv puzzles.csv`）。
- 公开池（逐题合并的最短公开程序）：124,817；我们额外的两处改进：scored_0160（169→168）、scored_0475（175→174）。
- 排行榜快照（2026-12-10 15:02 UTC）：top1 122,322；前10 123,272；金牌线 123,642；前100 124,647；
  银牌线 124,806；铜牌线 124,818。**我们距银牌 9 步。**
- 所有后台引擎已停止，无残留进程。

## 明天第一步（最高性价比）

刷新公开池（数据集每日约更新 4 次，每次常降 1~10 步）：

```bash
cd "/Users/owen/Desktop/Santa 2026 - The Elf Calculator"
for d in ishankarnick/santa-2026-frontier-programs zhurunda/santa-2026-verified-frontier-programs \
         georgymamarin/santa-2026-two-program-lineages alexchilton/santa-2026-rudolph-programs \
         goodpjw2008/santa-2026-dag-lns-programs sefacicek46/santa-2026-hyperwalk-programs-127988; do
  name=$(echo $d | tr '/' '_'); rm -rf data/$name; mkdir -p data/$name
  python3 -m kaggle datasets download -d "$d" -p data/$name --unzip -q
done
python3 -I py/pool.py
python3 -I py/merge_final.py --out submission.csv \
    --extra best_solutions/hw_seeded_hot3.csv best_solutions/hw_seeded_all.csv best_solutions/hw_seeded_hot.csv
python3 -I py/verify.py submission.csv puzzles.csv
```

## 长战役（后台，约 1~1.5 小时）

```bash
# 种子已持久化：best_solutions/mega_seeds_top2.txt
python3 -I py/campaign.py --engine hyperwalk --time 300 --jobs 12 \
    --ids data/hotwarm_ids.txt --seed-sets best_solutions/mega_seeds_top2.txt \
    --engine-args "--variants data/variants_all.pfmt --sched-tries 48 --sched-iters 260000" \
    --tag hwday2 --out best_solutions/hw_day2.csv

# 备选：rb_wrs 联合重建
python3 -I py/campaign.py --engine rb_wrs --bin bin/rb_wrs --time 300 --jobs 12 \
    --ids data/hot_ids.txt --engine-args "--seed 11 --maxk 10 --beam 32" \
    --tag rbday2 --out best_solutions/rb_day2.csv
```

跑完把输出加入 merge 的 `--extra` 再复验。

## 已验证的结论（别重复踩坑）

- 8s 全量 hyperwalk、60/240s 热门题 triwalk/rb_wrs、变体交叉、mega 值集种子：几乎全部 0；
  长战役平均约 1 步/85 分钟。
- 跨程序重组原型（单/双 helper 导入 + 精确成本）在全部 1000 题上 **0 收益**（`py/recombine_probe.py`、
  `py/altpool.py`，结果已写入 `docs/REPORT.md`）。
- 公开前沿处于强局部墙；要冲前 20（差 ~1,170 步）需要远超单程序局部搜索的方法/算力。

## 关键文件

- `submission.csv` — 提交文件（id,program，已验证）
- `py/verify.py` — 精确裁判；`py/pool.py` — 公开池合并；`py/campaign.py` — 引擎并行战役；
  `py/merge_final.py` — 合并 + 生成提交
- `src/lns.cpp`、`src/elfcore.hpp` — 自研 DAG-LNS（含深度三步重建）
- `best_solutions/` — 历史改进与种子；`docs/REPORT.md` — 完整结果与负结果记录
- `data/hot_ids.txt`（<2 天有移动的题）、`data/hotwarm_ids.txt`（<7 天）— 优先搜索集
