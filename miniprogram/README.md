# 香蕉成熟度检测 · 微信小程序

**端侧推理**：选图 / 拍照后在手机本机用微信小程序 AI 推理能力（`wx.createInferenceSession`）跑 YOLOv8n ONNX 模型。
模型（约 12.65 MB）**不放代码包**：首次打开时下载一次到本机缓存（`wx.env.USER_DATA_PATH/banana_model.onnx`），之后直接读本地文件，**离线可用、不再连服务器**；`utils/detector.js` 的 `MODEL_VERSION`（当前 `716ba4dd2655`，与 `Serve_API/model_meta.json` 一致）不匹配时会自动重新下载。

纯原生小程序（WXML / WXSS / JS），无第三方依赖，不需要 npm 构建。

## 目录

```
miniprogram/
├─ app.js / app.json / app.wxss    全局配置：开发者工具走 127.0.0.1:8000，真机默认 API_LAN（电脑局域网 IP）
├─ project.config.json             正式 AppID（wx178df0bfcd55b619），urlCheck: false
├─ sitemap.json
├─ images/sample.png               示例图片（来自数据集 test_001.png，416×416）
├─ utils/detector.js               端侧推理：模型缓存/下载、加载 session、letterbox 前处理、YOLO 后处理 + 逐类 NMS
└─ pages/
   ├─ index/                       首页：模型状态 + 选图 / 示例 + 画布 + 结果列表 + 可选远程服务
   └─ modelinfo/                   「本机模型说明」页
```

## 模型从哪来（为什么不放包里）

- 小程序官方限制：**单个分包 / 主包不能超过 2 MB**（开 `bigPackageSizeSupport` 预览上限也只放宽到 4 MB）；12.65 MB 的 ONNX 放不进分包。
- 开发者工具默认 `ignoreDevUnusedFiles: true`（预览 / 真机调试过滤无依赖文件），没人静态引用的 `.onnx` 在预览包里还会被直接过滤掉，真机就报 `no such file or directory`。
- 因此按官方推荐做法：把模型放服务器，首次打开 `wx.downloadFile` 下载到 `USER_DATA_PATH`，`wx.createInferenceSession` 只接受**本地文件系统路径**。

"single source of truth" 仍是 `Serve_API/model.onnx`；`Serve_API` 新增 `GET /model.onnx` 提供下载。

### 下载顺序（`utils/detector.js`）

1. 本机缓存 `banana_model.onnx` 存在（>1 MB）且缓存的版本号等于 `MODEL_VERSION` → 直接 `createInferenceSession(本地路径)`，不联网；
2. 不存在、版本过期或损坏（加载失败会自动 unlink）→ 依次尝试：
   - `{apiBase}/model.onnx`，即页面顶部「服务地址」对应的电脑局域网服务（真机默认 `http://172.22.196.37:8000`，开发者工具 `http://127.0.0.1:8000`；换 Wi-Fi/热点后改地址并保存）；
   - `https://cdn.jsdelivr.net/gh/mcqtcy/BananaVision_Lab@main/Serve_API/model.onnx`（公网兜底，开发版/预览不校验域名时可用）；
   - `https://raw.githubusercontent.com/mcqtcy/BananaVision_Lab/main/Serve_API/model.onnx`（公网兜底）。
3. `wx.downloadFile` 成功 → `copyFile`（失败退 `saveFile`）到 `USER_DATA_PATH` → `createInferenceSession` → 写入版本号。
4. 全部失败时首页显示每一步的报错（URL + errMsg），方便判断是网络、域名校验还是保存失败。

下载后模型常驻用户目录，下次打开秒过；只有清空小程序缓存或 `MODEL_VERSION` 升级时才会重新下载。

## 导入 / 预览

1. 微信开发者工具 → 导入项目 → 目录选 `BananaVision_Lab/miniprogram`（`project.config.json` 已填正式 AppID）。
2. 详情 → 本地设置：保持勾选「不校验合法域名、web-view（业务域名）、TLS 版本以及 HTTPS 证书」（`urlCheck: false`），否则预览时 `http://192.168.x.x:8000` 和公网 CDN 都会报 `url not in domain list`。
3. 点「编译」→ 首页顶部显示「正在加载本机模型（首次需下载约 12 MB…）…」，下载完成变绿「本机模型就绪 · 离线可用（YOLOv8n ONNX）」。
4. 手机上点工具栏「预览」扫码（开发版）；或用正式 AppID 上传体验版。
5. 「用示例图片」→「开始检测」：画框 + 「未熟 90.2%」，结果下方写「端侧推理（本机）」。可在飞行模式下再点一次确认离线可用。

> 开发者工具**模拟器不支持** `wx.createInferenceSession`（报「开发者工具暂时不支持本机 AI 推理，请在真机上运行」）。模拟器里会自动切换到远程服务（需启动 `Serve_API` 并连 `127.0.0.1:8000`），这只用于模拟器看效果；端侧推理要在手机上验证。

## 正式发布 / 体验版注意

- 体验版 / 正式版会强制校验合法域名：需在小程序后台「开发管理 → 开发设置 → 服务器域名 → downloadFile 合法域名」加入实际使用的 HTTPS 域名（备案要求以微信后台为准）；`http://<局域网 IP>` 不能配置，正式版无法走电脑下载，**首次下载需走 HTTPS 域名**（如自家服务器 / CDN）。
- 正式版建议在 `utils/detector.js` 的 `MODEL_URLS` 里换成自己的 HTTPS 地址，并在后台配置该域名。
- 开发版「预览」在开发者工具勾选不校验域名后，可直接用电脑 `http://<局域网 IP>:8000/model.onnx` 或 CDN 兜底。

## 端侧推理流程（与后端一致）

1. 前处理：letterbox 到 416×416、`#727272` 灰底、`/255` 归一化、NCHW float32。
2. `session.run({ images: { type: 'float32', data, shape: [1,3,416,416] } })`，取 `output0 [1,8,3549]`（416/8=52、26、13 → 52²+26²+13²=3549）。
3. 后处理：4 类置信度取最大且 ≥ 0.25，去 letterbox、裁到原图，逐类 NMS（IoU 0.45），按置信度降序。
4. `canvas type="2d"`：按原图比例画图，再把 `bbox_xyxy` 按 `画布宽 / 原图宽` 还原画框，左上角贴「标签 + 置信度」色条（未熟绿 / 成熟黄 / 过熟橙 / 腐烂棕），下方列明细并显示推理耗时。

JS 后处理逻辑沿用上一版与后端对照过的实现；后端用新模型（版本 `716ba4dd2655`）实测 `images/sample.png` 输出为 `unripe 0.9294，bbox [1.0, 0.0, 416.0, 356.0]`。本轮换模型后未在微信开发者工具重跑端侧推理对照。

## 可选：远程服务（降级模式）

模拟器或模型未下载且无网络时，可点首页「改用远程服务（可选）」：启动 `Serve_API`（8000 端口，默认监听 `0.0.0.0`），填服务地址，用 `wx.uploadFile`（`name: 'file'`）上传到 `{apiBase}/predict`，返回 JSON 与端侧输出字段一致：

```json
{
  "filename": "sample.png",
  "image_size": [416, 416],
  "backend": "onnxruntime",
  "num_detections": 1,
  "detections": [
    { "class_id": 1, "class_name": "ripe", "confidence": 0.87, "bbox_xyxy": [x1, y1, x2, y2] }
  ],
  "inference_ms": 35.6
}
```

非 200 显示错误条：`400` 图片无法解析、`415` 类型不支持、`413` 请求体超限、`422` 缺 file 字段、`503` 服务不可用。

## 排查

| 现象 | 处理 |
|---|---|
| `url not in domain list` | 开发者工具「详情 → 本地设置」勾选不校验合法域名；或后台配置 downloadFile 合法域名 |
| 模型下载全失败 | 看首页红色错误里的每个 URL：局域网 IP 不通就先让手机和电脑连同一 Wi-Fi/热点，用手机浏览器打开 `http://<电脑IP>:8000/health` 验证；或靠公网 CDN 兜底 |
| 开发者工具里报「不支持本机 AI 推理」 | 模拟器限制，正常；用手机「预览」扫码测 |
| 一直显示「正在加载本机模型…」 | 30 秒超时后切下一个地址；检查 `Serve_API` 是否启动、`/model.onnx` 是否 200 |

## 当前范围

- 只做单图单次检测：不做多图、历史记录、结果分享、登录。
- 首次模型下载需联网（约 12 MB）；下载后离线推理。
