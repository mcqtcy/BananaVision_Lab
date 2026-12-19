# Serve_API — 推理服务（Python / FastAPI）

加载 `model.onnx`，对外提供 HTTP 接口。与 `Serve_API_Java` 相互独立，可单独运行。

## 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/` | 使用说明 |
| GET | `/health` | 健康检查：推理后端类型、模型路径、类别表 |
| GET | `/model.onnx` | 下载端侧 ONNX 模型（约 12.3 MB），小程序首次打开时缓存到本机、之后离线推理 |
| POST | `/predict` | 上传图片（`multipart/form-data`，字段名 `file`），返回 JSON 检测结果 |

## 启动

```bat
:: 双击 启动服务.bat，或：
python main.py
```

服务默认监听 `0.0.0.0:8000`（本机用 `http://127.0.0.1:8000`，手机真机用 `http://<电脑局域网 IP>:8000`；只想本机访问可设环境变量 `API_HOST=127.0.0.1`）。`/docs` 为自动生成的 Swagger 页面，可直接上传图片测试。

小程序（`miniprogram/`）首次打开时通过 `GET /model.onnx` 把模型下载到手机用户目录缓存（之后离线端侧推理）；真机首次下载走 `http://<电脑局域网 IP>:8000/model.onnx`，需手机与电脑同一 Wi-Fi/热点。

另开一个命令行运行客户端验证：

```bat
python manual_client.py
```

> 如服务不在默认地址，可用环境变量 `API_BASE` 覆盖，例如 `set API_BASE=http://127.0.0.1:9000`。脚本只依赖 Python 标准库，无需额外安装 `requests`。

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

## 实现说明

1. **双后端切换**：优先使用 ONNX Runtime（无需 torch，启动快）；ONNX 不可用时回退到 ultralytics。`/health` 会返回当前实际使用的后端。
2. **letterbox 预处理**：等比缩放后灰边填充至 640×640，保持长宽比；后处理反向去除 padding、除以缩放比，将框映射回原图坐标。
3. **坐标换算**：模型输出为 0–1 相对坐标，乘缩放后尺寸、减 padding，最后裁剪到图像边界，保证框不越界。
4. **依赖隔离**：onnxruntime、fastapi 等安装在独立目录并通过 `PYTHONPATH` 注入，不改动系统环境。

## 局限

- 单进程服务，无鉴权、无限流；
- 输入不做格式校验之外的尺寸限制，超大图会拖慢推理；
- `inference_ms` 为单次耗时，不含排队时间。
