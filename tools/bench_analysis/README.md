# 台架测试数据分析与可视化（`tools/bench_analysis/`）

面向电机/电驱台架的遥测数据（扭矩、转速、电流、温度）做**判定 + 出图 + 出报告**：读 CSV 或生成固定种子的合成工况，按 4 条阈值规则逐样本判定、汇总命中区间与峰值，`matplotlib` 画四联图，输出 Markdown + JSON 报告。Python 3.10+，依赖 `matplotlib`（pytest 用于自测）。

## 快速开始

```bash
pip install matplotlib pytest        # 首次运行先装依赖（或 pip install -r requirements.txt）
cd tools/bench_analysis
# 合成 60 s 工况（seed 固定，注入 4 类异常）→ 报告 + 四联图 + JSON
python bench_analysis.py --simulate \
  --out reports/2026-12-19_report.md --json reports/2026-12-19_report.json \
  --charts reports/2026-12-19_chart.png
# 真实数据：同名列 CSV（time_s, rpm_cmd, rpm, torque_nm, current_a, temp_c），有命中时退出码 1
python bench_analysis.py --csv data/run.csv --strict --out report.md --charts chart.png
```

## 判定规则（阈值写在 `bench_analysis.py` 顶部常量，换项目需标定）

| 规则 | 判据 | 说明 |
|---|---|---|
| R1 超温 | `temp_c > 85 °C` | 绕组温度上限 |
| R2 过流 | `current_a > 12 A` | 母线电流尖峰 |
| R3 转速跟踪超差 | 稳态且 `rpm_cmd >= 500 rpm` 时 `\|rpm - rpm_cmd\| / rpm_cmd > 5%` | 稳态定义为相邻采样命令转速变化 ≤ 2 rpm，升速斜坡与低速段不计 |
| R4 转矩过载 | `\|torque_nm\| > 6 N·m` | 正负方向都判 |
| 数据完整性 | 非空、时间为有限值且严格递增、采样间隔 ≤ 0.1 s、无 NaN/Inf | 不通过时在报告首部列出原因 |

## 2026-12-19 实测（`--simulate`，seed=20261219，3001 样本 / 60 s / 50 Hz）

| 规则 | 命中样本 | 命中区间 (s) | 峰值 |
|---|---|---|---|
| R1 超温 | 151 | 27.00 – 30.00 | 90.25 °C |
| R2 过流 | 41 | 39.60 – 40.40 | 15.307 A |
| R3 转速跟踪超差 | 151 | 52.00 – 55.00 | 12.948 % |
| R4 转矩过载 | 26 | 43.00 – 43.50 | 7.03 N·m |

- 注入 4 类异常全部被对应规则命中，命中区间与注入窗口一致；关闭注入的同一工况 4 条规则 0 命中（稳态跟踪误差峰值 2.28%、峰值电流 8.435 A、峰值转矩 1.274 N·m、峰值温度 43.03 °C），不误报。
- 产出：`reports/2026-12-19_report.md`、`2026-12-19_report.json`、`2026-12-19_chart.png`（四联图：转速跟踪 / 转矩 / 电流 / 温度，命中区间浅红底、阈值虚线）。
- 离线自测 11 条：`python -m pytest tests -q`（含阈值边界、稳态/低速/斜坡判定、完整性缺口与非单调、CSV 读写与缺列、CLI 退出码与 PNG 校验）。

## 边界

- `--simulate` 是合成工况，只验证「读取 → 判定 → 出图 → 报告」链路，**不代表任何真实电机或台架实测结果**；
- 不接 HIL、不读 CAN、不控制台架、不出控制指令；
- 阈值是通用示例值（85 °C / 12 A / 6 N·m / 5 %），真实项目按电机规格重新标定。
