# 扩增数据集测试集评估（2026-12-23，近重复重划后）

- 数据：`Banana_Ripeness/dataset`（923 张），train 737 / valid 93 / test 93（16 张图因近重复分组重划调整了 split，逐类数量不变）
- 模型：YOLOv8n，CPU，imgsz=416，batch=16，seed=42，AdamW（Ultralytics auto）
- 训练：`train_expanded.py` 本轮 10 轮（此前 15 轮，因 CPU 每轮约 100 秒调成 10 轮）；取 `runs/banana/weights/best.pt`（第 10 轮，验证 mAP50-95 最高）
- 权重：`Banana_Ripeness/runs/banana/weights/best.pt`
- ONNX：`Serve_API/model.onnx`，版本 `b5c04e9025af`，输入 `[1,3,416,416]`、输出 `[1,8,3549]`
- 原始 JSON：`Train_Pipeline/output/expanded_test_report.json`、`Train_Pipeline/output/metrics.json`

## 测试集总体（93 张）

| 指标 | 值 |
|---|---:|
| Precision | 0.8902 |
| Recall | 0.8096 |
| mAP50 | 0.8717 |
| mAP50-95 | 0.8083 |

## 逐类

| 类别 | 测试张数 | AP50 | AP50-95 |
|---|---:|---:|---:|
| unripe | 44 | 0.9518 | 0.9275 |
| ripe | 23 | 0.9115 | 0.8414 |
| overripe | 23 | 0.8912 | 0.8311 |
| rotten | 3 | 0.7323 | 0.6330 |

## 边界

- 本轮评估的 test 与首轮（mAP50 0.8840 / mAP50-95 0.7704）不是同一套图片：首轮随机划分存在 8 个跨 split 近重复组，重划后 16 张图换了位置，且修了 6 个整图框。**两套数字不能直接对比**，扩增带来的提升看消融报告（`Train_Pipeline/output/data_expansion_ablation.md`）。
- `rotten` 只有 26 张，测试集仅 3 张，AP50 0.73 置信区间很宽；调参/选模型时不要把该类的单次值当作稳定能力。
- 训练用 10 轮而不是 15 轮，原因是 CPU 上每轮约 100 秒；权重和曲线都保存在 `runs/banana/`。