# 推理接口（Python / Java 双实现）

同一套接口契约，两份互不引用的实现：

| | `Serve_API/` | `Serve_API_Java/` |
|---|---|---|
| 语言 | Python 3 | Java 21（`com.sun.net.httpserver`） |
| 端口 | 8000 | 8081 |
| 推理方式 | 加载 `model.onnx`，用 ONNX Runtime 推理 | **不加载模型**，把请求转发给 Python 后端 |
| 依赖 | FastAPI、uvicorn、onnxruntime、pillow、numpy | 无第三方依赖（JDK 自带 HTTP 能力） |
| 额外能力 | 自带中文试用页 `/` | 请求日志落 CSV、按状态码计数、后端存活探测缓存 3 秒 |

两者可以只跑其一，也可以一起跑（Java 在 8081 转发到 8000）。**写两份的目的不是冗余，而是验证同一份接口契约能否被两种技术栈各自实现，并对比行为差异。**

## 接口一览

### `GET /health`

**Python 返回**

```json
{
  "status": "ok",
  "backend": "onnxruntime",
  "model": "model.onnx",
  "classes": { "0": "unripe", "1": "ripe", "2": "overripe", "3": "rotten" }
}
```

**Java 返回**：服务自身状态，并附带 Python 后端是否在线。探测结果缓存 3 秒——避免每次健康检查都同步等一次网络往返（实测首次探测 334ms，缓存后降到毫秒级）。

### `POST /predict`

请求：`multipart/form-data`，字段名 **`file`**，内容为 jpg / png 图片。

**成功响应（200）**

```json
{
  "filename": "banana_01.jpg",
  "image_size": [1280, 960],
  "backend": "onnxruntime",
  "num_detections": 1,
  "detections": [
    {
      "class_id": 1,
      "class_name": "ripe",
      "confidence": 0.9412,
      "bbox_xyxy": [312.5, 208.0, 901.3, 780.6]
    }
  ],
  "inference_ms": 46.8
}
```

字段说明：

| 字段 | 说明 |
|---|---|
| `bbox_xyxy` | **原图坐标**（不是 640×640 的模型输入坐标），已按 letterbox 的缩放与 padding 还原 |
| `inference_ms` | 端到端耗时，含解码、预处理、推理、NMS |
| `detections` | 按置信度降序；无目标时为空数组，`num_detections` 为 0 |

预处理用的是 **letterbox**：等比缩放到 640 并补边，同时记录缩放比与填充偏移，推理结束后把框还原回原图坐标。直接 resize 会改变长宽比，让目标变形，是这个场景下最常见的错误。

## 错误码

| 码 | 场景 | 出现在 |
|---|---|---|
| `400` | 图片无法解析（不是图片、已损坏、格式不支持） | 两端 |
| `404` | 路径不存在 | Java |
| `405` | 方法与路径不匹配（如用 GET 请求 `/predict`） | Java |
| `413` | 请求体过大，超出限制 | Java |
| `500` | 内部错误（Python 侧推理异常） | 两端 |
| `502` | Java 代理层转发失败 | Java |
| `503` | Python 后端不可达 | Java |
| `504` | Python 后端超时 | Java |

错误响应统一为 `{"error": "<可读原因>"}`。

**为什么 Java 侧要区分 502 / 503 / 504**：这三种失败对调用方意味着完全不同的处置——502 是代理层自身问题，503 是后端没起来（该去看进程），504 是后端卡住了（该去看推理耗时）。混成一个 500 会让排障从"看一眼状态码"变成"翻日志猜"。

## 一致性校验

`Train_Pipeline/` 里导出了 ONNX 与 PyTorch 两条推理路径，校验方法：

1. 取同一张图，分别走 PyTorch 与 ONNX Runtime；
2. 比对**类别 id** 与**框坐标**（还原到原图坐标后）；
3. 判定标准：类别一致，且框的 IoU > 0.95 视为一致。

这样做的目的不是"证明模型准"，而是**证明导出没坏**——ONNX 转换时算子替换、输入尺寸写错、NMS 参数差异都会让结果悄悄偏移，而文件本身不会报错。

## 已知限制

- 测试集只有 4 张，`mAP50 = 0.622`、`rotten` 类 `AP50 = 0` **只能说明链路跑通，不能作为模型效果结论**；
- Java 版不持有模型，Python 后端停掉它就只剩 `/health` 可用——这是刻意的取舍，用来验证"服务代理层"与"推理层"的边界；
- `/predict` 只接受单张图，不支持 batch。
