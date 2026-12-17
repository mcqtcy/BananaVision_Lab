# 测试/postman · Postman 集合

`BananaVision_API.postman_collection.json`（4 个文件夹、9 条请求，每条带断言脚本）
与 `BananaVision_Local.postman_environment.json`（`base_url`、`image_path` 两个变量）。

## 用

1. 启动 Python 推理服务：`启动.bat 3` 或 `python Serve_API/main.py`（默认 8000 端口）。
2. Postman → Import → 两个 JSON 都导入 → 右上角环境选「BananaVision 本地推理服务（8000）」。
3. 左侧集合 → Run collection，或在每条请求上点 Send。

- `image_path` 的默认值是相对仓库根目录的路径；如果 Postman 提示找不到文件，把它改成自己机器上的绝对路径即可。
- 集合覆盖正常路径与 404/405/422 契约；415、400 这类需要专门 Content-Type 或伪造字节的用例在 `tests/api/test_api_auto.py` 里，用 pytest 跑。
