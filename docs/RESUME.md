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

_最后更新：2026-12-11 02:40 AEDT（会话暂停时）_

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
