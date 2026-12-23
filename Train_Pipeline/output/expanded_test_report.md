# 扩增数据集测试集评估（2026-12-23）

- 数据：`Banana_Ripeness/dataset`，train 737 / valid 93 / test 93
- 模型：YOLOv8n，CPU，imgsz=416，batch=16，seed=42，AdamW（Ultralytics auto）
- 训练：计划 15 轮，实际跑到第 10 轮后停止（第 9 轮 mAP50 0.8997、第 10 轮 mAP50 0.8950，验证集已进入平台期，取当前 `best.pt`）
- 权重：`Banana_Ripeness/runs/banana/weights/best.pt`
- 原始 JSON：`Train_Pipeline/output/expanded_test_report.json`

## 测试集总体（93 张）

| 指标 | 值 |
|---|---:|
| Precision | 0.7774 |
| Recall | 0.9123 |
| mAP50 | 0.8840 |
| mAP50-95 | 0.7704 |

## 逐类

| 类别 | 测试张数 | AP50 | AP50-95 |
|---|---:|---:|---:|
| unripe | 44 | 0.9698 | 0.8833 |
| ripe | 23 | 0.9479 | 0.8082 |
| overripe | 23 | 0.8981 | 0.8082 |
| rotten | 3 | 0.7200 | 0.5820 |

## 边界

- `rotten` 只有 26 张，测试集仅 3 张，AP50 0.72 的置信区间很宽；调参/选模型时不要把该类的单次值当作稳定能力。
- 训练用 10/15 轮而不是 15 轮，原因是 CPU 上每轮约 100 秒，第 10 轮后验证指标已基本持平；权重和曲线都保存在 `runs/banana/`。
- 公开数据自动框存在几像素贴边误差，测试集的 0.884 反映的是“自动框 + 抽查”标签体系下的结果，不能当成人工精标上限。
- 旧版 104 张的 5 折结果（mAP50 1.0000、mAP50-95 0.8386）是旧数据、旧划分的历史记录，不可与新测试集直接对比。