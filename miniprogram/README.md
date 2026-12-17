# 香蕉成熟度检测 · 微信小程序

调用 `Serve_API/` 里的 FastAPI 推理服务（`POST /predict`），实现「选图 / 拍照 → 上传检测 → 画框显示 4 类成熟度」。
纯原生小程序（WXML / WXSS / JS），无第三方依赖，不需要 npm 构建。

## 目录

```
miniprogram/
├─ app.js / app.json / app.wxss    全局配置：开发者工具默认 http://127.0.0.1:8000，真机默认 API_LAN（电脑局域网 IP）
├─ project.config.json             测试号 AppID，已关闭域名校验（urlCheck: false）
├─ sitemap.json
├─ images/sample.png               示例图片（来自数据集 test_001.png，416×416）
└─ pages/index/
   ├─ index.wxml / index.wxss      一个页面：服务状态 + 选图 / 示例 + 画布 + 结果列表
   └─ index.js                     checkHealth / chooseImage / useSample / detect / draw
```

## 运行前

1. 启动推理服务（端口 8000）：

   ```bash
   启动.bat 3                       # 或在 BananaVision_Lab 根目录：python Serve_API/main.py
   ```

2. 浏览器打开 http://127.0.0.1:8000/health 确认返回 `{"status": "ok", ...}`。

## 在微信开发者工具里打开

1. 打开微信开发者工具，导入项目，目录选 `BananaVision_Lab/miniprogram`。
2. AppID 选「测试号」（`project.config.json` 已写 `touristappid`，首次登录需要用自己的微信扫码）。
3. 如果提示域名不合规：右上角「详情 → 本地设置」勾选「不校验合法域名、web-view（业务域名）、TLS 版本以及 HTTPS 证书」。`project.config.json` 已带 `urlCheck: false`，正常不用再勾。
4. 点「用示例图片」或「选择图片」，再点「开始检测」。

## 页面上的三个动作

| 动作 | 请求 | 说明 |
|---|---|---|
| 查服务状态 | `GET {apiBase}/health` | 成功显示「服务正常 · 推理后端 onnxruntime / ultralytics」；失败提示先启动服务 |
| 选图 / 示例 | 本地操作 | 选完读取图片宽高，按 340px 宽等比算出画布高度 |
| 开始检测 | `wx.uploadFile` → `POST {apiBase}/predict`，`name: 'file'` | 解析返回 JSON，绘制检测框并在下方列明细 |

页面顶部可以改「服务地址」并保存（存到本地缓存），重连后按新地址检查健康状态。

## 返回字段与页面映射

`POST /predict` 返回字段（与 `项目文档/接口契约.md` 一致）：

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

- `class_name` 映射页面标签：`unripe` 未熟 / `ripe` 成熟 / `overripe` 过熟 / `rotten` 腐烂；每个类别一种框线颜色（绿 / 黄 / 橙 / 棕）。
- 画布用 `canvas type="2d"`：先按原图比例画出图片，再把 `bbox_xyxy` 乘以 `画布宽 / 原图宽` 画框，左上角贴「标签 + 置信度」色条。
- 非 200 时页面显示错误条：`HTTP 400` 图片无法解析、`415` 类型不支持、`413` 请求体超限、`422` 缺 file 字段、`503` 服务不可用；`fail` 回调显示「请求没发出去」。

## 真机预览

手机上访问不到 `127.0.0.1`（那是手机自己）。后端默认已监听 `0.0.0.0:8000`（可用环境变量 `API_HOST=127.0.0.1` 改回仅本机）；`app.js` 里 `API_LAN` 是给真机用的电脑局域网 IP（当前为 `http://172.22.196.37:8000`），开发者工具里仍走 `127.0.0.1`。

真机步骤：手机和电脑连同一个 Wi-Fi / 热点 → 电脑启动 8000 服务（Windows 防火墙弹窗时允许「专用 / 公用网络」访问）→ 开发者工具点「预览」用微信扫码。换网络后 IP 变了：改 `app.js` 的 `API_LAN`，或在页面顶部把服务地址改成新的 `http://<电脑局域网IP>:8000` 并保存（会存进本地缓存）。

排查：手机浏览器直接打开 `http://<电脑局域网IP>:8000/health`，能返回 `{"status":"ok"}` 说明网络和防火墙都通，问题在小程序地址；打不开则是热点 / 防火墙隔离，换一个共同的 Wi-Fi 再试。真机只能在开发版 / 体验版里关闭域名校验，正式版需要 HTTPS 和已备案域名。

## 当前范围

- 只做单图单次检测：不做多图、历史记录、结果分享、登录。
- 示例图片先复制到用户数据目录再上传（`wx.getFileSystemManager().copyFile`），因为 `wx.uploadFile` 需要真实文件路径。
