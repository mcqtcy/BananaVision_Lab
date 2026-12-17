# 香蕉成熟度检测 · 微信小程序

默认**端侧推理**：选图 / 拍照后，直接在手机本机用微信小程序 AI 推理能力（`wx.createInferenceSession`）加载 `pkgmodel/model.onnx`（YOLOv8n）推理，不需要连任何服务器，离线可用。
纯原生小程序（WXML / WXSS / JS），无第三方依赖，不需要 npm 构建。

## 目录

```
miniprogram/
├─ app.js / app.json / app.wxss    全局配置；app.json 声明分包 pkgmodel
├─ project.config.json             测试号 AppID，已关闭域名校验（urlCheck: false）
├─ sitemap.json
├─ images/sample.png               示例图片（来自数据集 test_001.png，416×416）
├─ utils/detector.js               端侧推理：加载 session、letterbox 前处理、YOLO 后处理 + 逐类 NMS
├─ pages/index/                    首页：模型状态 + 选图 / 示例 + 画布 + 结果列表 + 可选远程服务
└─ pkgmodel/                       分包（约 12.3 MB）
   ├─ model.onnx                   训练导出的 YOLOv8n ONNX（输入 images [1,3,640,640]，输出 output0 [1,8,8400]）
   └─ pages/modelinfo/             「本机模型说明」页
```

## 端侧推理流程（默认）

1. 打开页面即加载模型：`wx.loadSubpackage('pkgmodel')` → `wx.createInferenceSession({ model: 'pkgmodel/model.onnx', precisionLevel: 0, typicalShape: { images: [1,3,640,640] } })`；若分包路径不被支持，自动把模型复制到 `wx.env.USER_DATA_PATH` 再加载。需要基础库 2.30.0 及以上。
2. 前处理（与 `Serve_API/main.py` 一致）：等比缩放到 640×640 内、居中贴在 `#727272` 灰底（letterbox）、`/255` 归一化、HWC→NCHW float32。
3. `session.run({ images: { type: 'float32', data, shape: [1,3,640,640] } })`，取 `output0`。
4. 后处理（与 `Serve_API/main.py` 一致）：8400 个候选里按 4 类置信度取最大且 ≥ 0.25，框坐标去 letterbox（减 padding 再除 scale）并裁到原图范围，逐类 NMS（IoU 0.45），按置信度降序。
5. 画布 `canvas type="2d"`：先按原图比例画图，再把 `bbox_xyxy` 乘以 `画布宽 / 原图宽` 画框，左上角贴「标签 + 置信度」色条（未熟绿 / 成熟黄 / 过熟橙 / 腐烂棕），下方列明细，并显示推理耗时。

JS 后处理已用 `images/sample.png` 的模型输出与后端接口对照：两边都是 `unripe 0.902，bbox [0, 26.1, 416, 391.7]`。

## 在微信开发者工具里打开

1. 微信开发者工具 → 导入项目 → 目录选 `BananaVision_Lab/miniprogram` → AppID 选「测试号」（`project.config.json` 已填测试号 AppID）。
2. 点「编译」，首页顶部应显示「本机模型就绪 · 离线可用（YOLOv8n ONNX）」。
3. 点「用示例图片」或「选择图片」，再点「开始检测」。
4. 手机上体验：点工具栏「预览」生成二维码，微信扫码（开发版）。开发版不需要上传代码，「测试号不支持上传」属于平台限制，不影响预览。

## 可选：远程服务（降级模式）

模拟器或旧版微信不支持本机推理时，可点首页「改用远程服务（可选）」：启动 `Serve_API`（8000 端口，默认监听 `0.0.0.0`），填服务地址（开发者工具 `http://127.0.0.1:8000`，真机填电脑局域网 IP，如 `http://172.22.196.37:8000`），保存后用 `wx.uploadFile`（`name: 'file'`）上传到 `{apiBase}/predict`，返回 JSON 与端侧输出的字段一致：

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

非 200 时显示错误条：`HTTP 400` 图片无法解析、`415` 类型不支持、`413` 请求体超限、`422` 缺 file 字段、`503` 服务不可用。

远程模式排查：手机浏览器直接打开 `http://<电脑局域网IP>:8000/health`，能返回 `{"status":"ok"}` 说明网络和防火墙都通；打不开则是热点 / 防火墙隔离，换一个共同的 Wi-Fi 再试。

## 当前范围

- 只做单图单次检测：不做多图、历史记录、结果分享、登录。
- 示例图片先复制到用户数据目录再读取（`wx.getFileSystemManager().copyFile`）。
- 测试号不能上传代码、不能生成体验版；正式发布需要注册自己的小程序 AppID，并把远程接口换成 HTTPS 备案域名（端侧推理不需要接口域名）。
