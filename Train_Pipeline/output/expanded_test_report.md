# 扩增数据集测试集评估（2026-12-26，水平镜像重划分并重训后）

- 数据：`Banana_Ripeness/dataset`（923 张），train 737 / valid 93 / test 93；水平镜像与近重复组均不跨 split，逐类数量不变（详见 `项目文档/水平镜像审计报告.md`、`项目文档/数据集划分审计报告.md`）
- 模型：YOLOv8n，CPU，imgsz=416，batch=16，seed=42，AdamW（Ultralytics auto）
- 训练：`train_expanded.py` 10 轮，取 `runs/banana/weights/best.pt`（验证 mAP50-95 最高）
- 评估：`Train_Pipeline/evaluate.py --split test`（conf=0.25、IoU=0.45，沿用上一版报告同一协议），权重与 ONNX 均在本轮重新生成
- 权重：`Banana_Ripeness/runs/banana/weights/best.pt`
- ONNX：`Serve_API/model.onnx`，版本 `716ba4dd2655`，输入 `[1,3,416,416]`、输出 `[1,8,3549]`
- 原始 JSON：`Train_Pipeline/output/expanded_test_report.json`、`Train_Pipeline/output/metrics.json`

## 测试集总体（93 张）

| 指标 | 值 |
|---|---:|
| Precision | 0.9154 |
| Recall | 0.9245 |
| mAP50 | 0.9298 |
| mAP50-95 | 0.8176 |

## 逐类

| 类别 | 测试张数 | AP50 | AP50-95 |
|---|---:|---:|---:|
| unripe | 44 | 0.9143 | 0.8651 |
| ripe | 23 | 0.9205 | 0.8210 |
| overripe | 23 | 0.8844 | 0.8348 |
| rotten | 3 | 1.0000 | 0.7495 |

## 边界

- 本轮先修了 14 对水平镜像跨 split（6 张从 valid、8 张从 test 移回 train，另从 train 单例补齐 valid/test），并重训、重导 ONNX；因此这是修复泄漏后的测试集结果，与 2026-12-23 那一版（mAP50 0.8717 / mAP50-95 0.8083）不是同一份权重，**两版数字不能直接对比**。
- `rotten` 只有 26 张，测试集仅 3 张；本轮 AP50 1.0000、AP50-95 0.7495 波动很大，只能当参考，不要把该类的单次值当作稳定能力。
- 评估脚本固定 `conf=0.25、IoU=0.45`；Ultralytics 训练末默认阈值（conf=0.001）下的 mAP 略高（mAP50 0.9604 / mAP50-95 0.8469），本报告统一采用 `evaluate.py` 口径，两者不混报。
- 扩增消融（`data_expansion_ablation.md`）是 2026-12-23 那一版模型对旧 104 模型的对照，本轮重训后未重跑消融，只作为历史参考。