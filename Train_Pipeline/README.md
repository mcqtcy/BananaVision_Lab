# Train_Pipeline —— YOLOv8 训练、评估与模型导出

作品链第二环：从标注数据到可部署模型。配合 AutoLabel_Tool（标注质检）与 Serve_API（部署上线）构成完整闭环。

## 三个脚本

| 脚本 | 作用 | 亮点 |
|---|---|---|
| `train.py` | 训练 YOLOv8 检测模型 | 命令行可调超参、显式数据增强配置（HSV/旋转/马赛克等 11 项）、固定随机种子可复现、早停防过拟合 |
| `evaluate.py` | 生成评估报告 | 总体 mAP + 每类 AP/P/R，输出 txt 报告与 metrics.json（部署接口可做健康检查），自动出混淆矩阵/PR 曲线 |
| `export_onnx.py` | 导出 ONNX 并校验 | 导出后用 onnxruntime 复算，与 ultralytics 结果比对，保证部署不掉点 |

## 运行

```bat
cd /d D:\Pythonproject\Train_Pipeline
"C:\Users\j\.conda\envs\Fruit_env\python.exe" train.py --epochs 50
"C:\Users\j\.conda\envs\Fruit_env\python.exe" evaluate.py --split test
"C:\Users\j\.conda\envs\Fruit_env\python.exe" export_onnx.py
```

## 实测结果

- 训练：50 轮（CPU），训练+验证约 30 分钟，最佳权重 `runs/banana/weights/best.pt`
- 验证集指标：mAP50 = 0.995，mAP50-95 = 0.846，Precision ≈ 0.70，Recall = 1.0
- 4 类别：unripe / ripe / overripe / rotten（每类 24 张训练样本）
- ONNX 导出成功，onnxruntime 与 ultralytics 推理类别一致

## 数据增强配置的取舍（面试可讲）

| 参数 | 值 | 为什么 |
|---|---|---|
| hsv_h=0.015 | 色调抖动很小 | 香蕉靠黄绿区分成熟度，色调动大了类别边界就乱了 |
| flipud=0 / fliplr=0.5 | 只左右翻 | 上下翻转的香蕉不符合真实分布 |
| mosaic=1.0 | 全开 | 整个数据集才 104 张（训练 96 + 验证 4 + 测试 4），拼图增广是主力 |
| mixup=0.1 | 轻微 | 防过拟合，开大了小目标会糊 |
| patience=20 | 早停 | 数据集小，20 轮无提升基本到头了，再训就是过拟合 |

## 面试话术

1. 「数据集一共 104 张，训练的只有 96 张，所以我把增强当主要正则手段：马赛克全开、色调严格限制，因为成熟度本来就是靠颜色区分的。」
2. 「导出 ONNX 后我会做一致性校验，同一张图比对 ultralytics 和 onnxruntime 的输出，避免格式转换掉点。」
3. 「评估报告除了 mAP 还输出每类 AP——四个类别里哪一类混淆严重，直接决定下一步补数据补哪类。」
