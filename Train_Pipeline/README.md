# Train_Pipeline — 训练、评估与模型导出

从标注数据到可部署模型的三个脚本。上游 `AutoLabel_Tool`（标注与质检），下游 `Serve_API` / `Serve_API_Java`（部署）。

> **口径提示：本目录是扩增前的旧流水线（104 张数据集、96/4/4 划分、CPU 50 轮），下面的数字是旧 104 张那套的历史记录，不能当现行指标。** 现行口径是 923 张数据集（104 自采 + 819 公开 CC BY 4.0）、train 737 / valid 93 / test 93、YOLOv8n imgsz 416 / batch 16 / seed 42 / CPU 10 轮，测试集 93 张 mAP50 0.9298、mAP50-95 0.8176（rotten 仅 3 张不作能力结论）；现行训练脚本见 `Banana_Ripeness/train_expanded.py`，详见根 README 与 [项目文档/数据扩增说明.md](../项目文档/数据扩增说明.md)。

## 三个脚本

| 脚本 | 作用 |
|---|---|
| `train.py` | 训练 YOLOv8 检测模型。超参可从命令行调整，数据增强配置显式列出（11 项），固定随机种子，带早停 |
| `evaluate.py` | 评估并生成报告。输出总体 mAP、逐类 AP/P/R，生成 txt 报告与 `metrics.json`，附混淆矩阵与 PR 曲线 |
| `export_onnx.py` | 导出 ONNX 并做一致性校验：用 onnxruntime 复算，与 ultralytics 结果比对 |

## 运行

```bat
python train.py --epochs 50
python evaluate.py --split test
python export_onnx.py
```

## 实测结果

- 训练：50 轮（CPU），训练与验证合计约 30 分钟，最佳权重 `runs/banana/weights/best.pt`
- 验证集：mAP50 = 0.995，mAP50-95 = 0.846，Precision ≈ 0.70，Recall = 1.00
- 测试集（4 张）：mAP50 = 0.622，`rotten` 类 AP50 = 0（样本过少，仅作参考）
- ONNX 导出成功，onnxruntime 与 ultralytics 推理类别一致

## 数据增强参数

| 参数 | 值 | 原因 |
|---|---|---|
| `hsv_h` | 0.015 | 成熟度主要靠黄绿色区分，色调抖动过大会破坏类别边界 |
| `flipud` / `fliplr` | 0 / 0.5 | 上下翻转不符合真实拍摄分布，左右翻转可用 |
| `mosaic` | 1.0 | 数据集仅 104 张，拼图是主要的增广手段 |
| `mixup` | 0.1 | 轻度使用防过拟合；比例过高会让小目标边缘模糊 |
| `patience` | 20 | 数据量小，连续 20 轮无提升即停止，避免过拟合 |

## 说明

- **一致性校验**：ONNX 导出后用同一张图分别跑 ultralytics 与 onnxruntime，比对类别与框坐标，避免格式转换导致精度下降。
- **逐类指标**：评估除总体 mAP 外输出每类 AP。本项目 `rotten` 类 AP50 = 0，据此定位到标注定义问题而非模型问题，处理过程见 `项目文档/质检报告.md` 第五节。
- **指标口径**：验证集与测试集各 4 张，样本量极小，数值仅用于流程验证，不代表模型实际能力。
