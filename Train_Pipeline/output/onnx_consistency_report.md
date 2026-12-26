# PyTorch vs ONNX 一致性校验报告

- 权重：`Banana_Ripeness/runs/banana/weights/best.pt`；ONNX：`Serve_API/model.onnx`
- 模型版本：`716ba4dd2655`；输入尺寸：416×416；测试集：`Banana_Ripeness/dataset/test/images`（93 张）
- 比较对象：同一张图分别走 Ultralytics `.predict(imgsz=416, conf=0.25, iou=0.45)` 与 Serve_API 同款 ONNX 前后处理，取置信度最高的检测框。

| 指标 | 数值 |
|---|---|
| 测试图片数 | 93 |
| 双方都检出 | 93 |
| 仅 PyTorch 检出 / 仅 ONNX 检出 | 0 / 0 |
| 第一框类别一致率 | 93/93 = 100.0% |
| 第一框 IoU 均值 / 中位数 | 0.9994 / 0.9996 |
| IoU ≥ 0.90 占比 | 100.0% |
| 置信度绝对差均值 / 最大 | 0.0008 / 0.0139 |

## 不一致样例（最多 10 条）

| 图片 | PyTorch | ONNX | 类别一致 | IoU | 置信度差 |
|---|---|---|---|---|---|
| 无 | - | - | - | - | - |
