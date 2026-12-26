# tests/api · 接口自动化测试

对**运行中**的 Python 推理服务（`Serve_API/`，默认 `http://127.0.0.1:8000`）发真实 HTTP 请求，
不走函数内调用。`tests/pytest/` 是离线单测（CI 里跑的就是它），这里是服务起来之后跑的接口层用例。

## 跑法

```bash
# 1) 启动服务（任选其一）
启动.bat 3
python Serve_API/main.py

# 2) 另开终端执行（需要 pytest、requests、pillow）
python -m pytest tests/api -v
```

- 改地址：`BANANA_API_BASE=http://127.0.0.1:8000 python -m pytest tests/api -v`
- 服务没起时整个文件会被 skip，不会报一堆连接错误。
- `tests/api` 不在 CI 的 `tests/pytest` 路径里，CI 不需要装 fastapi/onnxruntime。

## 17 条用例（15 个测试函数，含 2 组参数化）

| 分组 | 用例 | 预期 |
|---|---|---|
| 服务状态 | `GET /health` | 200，`status=ok`，`backend` 为 onnxruntime/ultralytics，四类映射固定 |
| 服务状态 | `GET /` | 200，`text/html`，页面标题「香蕉成熟度检测」 |
| 契约 | `GET /openapi.json` | `/predict` 为 multipart、`file` 字段 required 且为 binary，声明 422 |
| 正常推理 | `POST /predict`（image/png） | 200，`image_size` 与真实图一致，`num_detections==len(detections)`，类别/置信度/框合理且按置信度降序 |
| 正常推理 | `POST /predict`（octet-stream） | 200，与 image/png 同样出框 |
| 坐标还原 | 1100×700 画布贴 360×360 香蕉图 | `image_size=[1100,700]`；框与「单图推理框换算到画布」的预期框 IoU>0.7 且坐标超出原图 416 的边（证明 letterbox 的缩放与 padding 被还原回原图） |
| 异常 | Content-Type = `text/plain` / `application/json` | 415，`error` 提示只支持图片上传 |
| 异常 | 非图片字节（image/png、octet-stream） | 400，`{"error": "图片无法解析"}` |
| 异常 | 0 字节文件 | 400，同上 |
| 异常 | 不携带请求体 POST /predict（缺 file） | 422，`detail[0].loc == ["body","file"]`、`type == "missing"` |
| 异常 | GET /predict、POST /health | 405，`Allow` 头含 POST |
| 异常 | GET /nope | 404，`detail` 字段 |
| 并发 | 6 并发（3 次 /health + 3 次 /predict） | 全部 200，单次请求间结构不串 |

Postman 集合在 `测试/postman/`，与这套用例同源：9 条请求，导入后配环境即可点运行。
