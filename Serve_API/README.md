# Serve_API — 推理服务（Python / FastAPI）

加载 `model.onnx`，对外提供 HTTP 接口。与 `Serve_API_Java` 相互独立，可单独运行。

## 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/` | 使用说明 |
| GET | `/health` | 健康检查：推理后端、模型路径、模型版本 `model_version`、输入尺寸 `input_size`、模型大小与类别表 |
| GET | `/model/version` | 当前模型版本（`model_version`、`sha256`、`input_size`、`size_bytes`、`backend`），用于确认端侧缓存是否过期 |
| GET | `/model.onnx` | 下载端侧 ONNX 模型（约 12.65 MB，416×416 输入，版本 `716ba4dd2655`），带 `ETag` / `X-Model-Version`，小程序首次打开时缓存到本机、之后离线推理 |
| POST | `/predict` | 上传图片（`multipart/form-data`，字段名 `file`），返回 JSON 检测结果（含 `model_version`） |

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
  "filename": "sample.png",
  "image_size": [416, 416],
  "backend": "onnxruntime",
  "model_version": "716ba4dd2655",
  "num_detections": 1,
  "detections": [
    {"class_id": 0, "class_name": "unripe", "confidence": 0.9294,
     "bbox_xyxy": [1.0, 0.0, 416.0, 356.0]}
  ],
  "inference_ms": 20.1
}
```

## 实现说明

1. **双后端切换**：优先使用 ONNX Runtime（无需 torch，启动快）；ONNX 不可用时回退到 ultralytics。`/health` 会返回当前实际使用的后端。
2. **letterbox 预处理**：等比缩放后灰边填充至 416×416（读取 ONNX 输入 shape，换模型也自动跟随），保持长宽比；后处理反向去除 padding、除以缩放比，将框映射回原图坐标。
3. **坐标换算**：模型输出 `(1, 8, 3549)` 里前 4 通道是 416 输入空间下的 `cx,cy,w,h`（像素），减去 padding、除以缩放比后换回原图，最后裁剪到图像边界，保证框不越界。
4. **模型版本与缓存**：`model_version` 取 `model.onnx` 的 sha256 前 12 位，写入 `/health`、`/model/version`、`/predict` 与模型下载响应头；小程序端 `utils/detector.js` 以同一个版本号匹配本地缓存，不匹配就重新下载。
5. **依赖**：onnxruntime、fastapi、uvicorn、pillow、numpy 装在当前 Python 环境；没有 onnxruntime 时尝试回退 ultralytics。

## 局限

- 单进程服务，无鉴权、无限流；
- 输入不做格式校验之外的尺寸限制，超大图会拖慢推理；
- `inference_ms` 为单次耗时，不含排队时间。
