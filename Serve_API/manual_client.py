# -*- coding: utf-8 -*-
"""手工联调客户端：服务启动后运行，验证 /health 与 /predict。

用法：python manual_client.py
可用环境变量 API_BASE 覆盖地址，默认 http://127.0.0.1:8000。
只依赖标准库，不需要额外安装 requests。
"""
import glob
import json
import os
import sys
import urllib.request

BASE = os.environ.get("API_BASE", "http://127.0.0.1:8000").rstrip("/")


def _get_json(path, timeout=10):
    with urllib.request.urlopen(BASE + path, timeout=timeout) as r:
        return r.status, json.loads(r.read().decode("utf-8"))


def _post_image(path, timeout=30):
    boundary = "----BananaVisionBoundary"
    with open(path, "rb") as f:
        content = f.read()
    body = (
        ("--%s\r\n" % boundary).encode()
        + ('Content-Disposition: form-data; name="file"; filename="%s"\r\n' % os.path.basename(path)).encode()
        + b"Content-Type: image/png\r\n\r\n"
        + content
        + ("\r\n--%s--\r\n" % boundary).encode()
    )
    req = urllib.request.Request(
        BASE + "/predict", data=body,
        headers={"Content-Type": "multipart/form-data; boundary=%s" % boundary},
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, json.loads(r.read().decode("utf-8"))


def main():
    status, health = _get_json("/health")
    print("HEALTH:", status, json.dumps(health, ensure_ascii=False))

    test_img_dir = os.path.normpath(os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "..", "Banana_Ripeness", "dataset", "test", "images"))
    imgs = sorted(glob.glob(os.path.join(test_img_dir, "*.png")))
    if not imgs:
        print("没有测试图片")
        return 1

    for p in imgs[:3]:
        status, d = _post_image(p)
        det = d["detections"][0] if d["num_detections"] else None
        print("PREDICT:", status, os.path.basename(p),
              "->", det["class_name"] if det else "无检出",
              "conf=%s" % det["confidence"] if det else "",
              "time=%sms" % d["inference_ms"])
    print("CLIENT OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
