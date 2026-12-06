# Serve_API —— 香蕉成熟度检测（FastAPI 部署）

作品链第三环：把训练好的模型做成 HTTP 接口，任何人发一张图就能拿到检测结果。
配合 AutoLabel_Tool（标注质检）与 Train_Pipeline（训练评估）构成「标注 → 训练 → 部署」完整闭环。

## 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/` | 使用说明 |
| GET | `/health` | 健康检查：后端类型、模型、类别表 |
| POST | `/predict` | 上传图片（multipart/form-data，字段名 `file`），返回 JSON 检测结果 |

## 启动

双击 `启动服务.bat`，服务在 http://127.0.0.1:8000 启动。
另开一个命令行运行 `test_client.py` 验证：

```bat
set PYTHONPATH=D:\Pythonproject\_pylibs
"C:\Users\j\.conda\envs\Fruit_env\python.exe" test_client.py
```

浏览器访问 http://127.0.0.1:8000/docs 有自动生成的 Swagger 界面，可以直接传图测试。

## 返回示例

```json
{
  "filename": "test_001.png",
  "image_size": [1040, 780],
  "backend": "onnxruntime",
  "num_detections": 1,
  "detections": [
    {"class_id": 1, "class_name": "ripe", "confidence": 0.93,
     "bbox_xyxy": [52.0, 84.1, 988.0, 696.2]}
  ],
  "inference_ms": 24.3
}
```

## 技术要点（面试可讲）

1. **双后端自动切换**：优先加载 ONNX（onnxruntime，无 torch 依赖、启动快）；没有 ONNX 时自动退回 ultralytics。健康检查接口会报告当前用的哪个后端。
2. **letterbox 预处理**：等比缩放 + 灰边填充到 640×640，保持目标长宽比不变形；后处理时反向去 padding、除回 scale，把框映射回原图坐标。
3. **归一化坐标换算**：模型输出是 0~1 相对坐标，乘回缩放后的尺寸再减 padding，最后 clamp 到图片边界，保证框不出界。
4. **服务不装重依赖**：onnxruntime、fastapi 都装在 `D:\Pythonproject\_pylibs`（PYTHONPATH 注入），不动系统环境，删文件夹就干净卸载。

## 演示动线（90 秒）

1. 双击 `启动服务.bat`，等出现 `Uvicorn running on http://127.0.0.1:8000`。
2. 浏览器打开 http://127.0.0.1:8000/docs，点 `/predict` → Try it out → 上传一张香蕉图 → Execute。
3. 展示 JSON 结果里的 class_name 和 confidence。
4. 收尾：「标注是我用工具做的，模型是我训的，这条链路从数据到接口都跑通了。」

## 面试话术

1. 「部署我选 ONNX + onnxruntime，把 torch 从服务里摘掉，启动从十几秒降到一秒内，依赖也小得多。」
2. 「预处理用 letterbox 而不是直接 resize，是因为香蕉是长条形目标，直接压扁会让模型看到训练时没见过的形变。」
3. 「接口返回里带 inference_ms，是为了在线上监控延迟；超时了可以直接告警。」
