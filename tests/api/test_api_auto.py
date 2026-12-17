# -*- coding: utf-8 -*-
"""Python 推理服务（Serve_API/，8000）接口自动化测试。

跑之前先启动服务：
    python Serve_API/main.py        # 或 启动.bat 3
    python -m pytest tests/api -v   # 需要 requests、pillow；服务没起会整体 skip

被测对象是运行中的服务，不是函数内调用：请求真实经过 FastAPI 路由、multipart 解析、
Pydantic 校验与 JSONResponse。可答题用数据集里的 test_001.png；letterbox 用例把这张图
贴到 1040×520 画布上，校验框坐标被换算回原图尺寸而不是停在 letterbox 输入空间。
"""
import io
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
import requests
from PIL import Image

BASE = os.environ.get("BANANA_API_BASE", "http://127.0.0.1:8000").rstrip("/")
PROJECT = Path(__file__).resolve().parents[2]
IMAGE_DIR = PROJECT / "Banana_Ripeness" / "dataset" / "test" / "images"
SAMPLES = sorted(IMAGE_DIR.glob("*.png"))

CLASS_NAMES = {"0": "unripe", "1": "ripe", "2": "overripe", "3": "rotten"}
TIMEOUT = 10


def _ping():
    try:
        return requests.get(BASE + "/health", timeout=3)
    except requests.RequestException:
        return None


_pong = _ping()
if _pong is None:
    pytest.skip(
        "推理服务未启动（%s/health 连不上）：先跑 python Serve_API/main.py，再执行 tests/api" % BASE,
        allow_module_level=True,
    )
if not SAMPLES:
    pytest.skip("找不到测试图片：%s" % IMAGE_DIR, allow_module_level=True)


def _upload(path, content_type="image/png", filename=None):
    name = filename or path.name
    with open(path, "rb") as f:
        return requests.post(BASE + "/predict",
                             files={"file": (name, f, content_type)}, timeout=60)


def _upload_bytes(raw, filename="sample.png", content_type="image/png"):
    return requests.post(BASE + "/predict",
                         files={"file": (filename, raw, content_type)}, timeout=60)


def _assert_boxes_sane(detections, width, height):
    """每个检测框：类别合法、置信度在 (0,1]、框为原图坐标且在画面内、按置信度降序。"""
    confs = []
    for det in detections:
        assert set(det) == {"class_id", "class_name", "confidence", "bbox_xyxy"}
        assert det["class_name"] == CLASS_NAMES[str(det["class_id"])]
        assert 0 < det["confidence"] <= 1
        confs.append(det["confidence"])
        x1, y1, x2, y2 = det["bbox_xyxy"]
        assert 0 <= x1 < x2 <= width, det
        assert 0 <= y1 < y2 <= height, det
    assert confs == sorted(confs, reverse=True)


def _iou(a, b):
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


# ---------- 服务状态与文档 ----------

def test_health_reports_backend_and_classes():
    r = requests.get(BASE + "/health", timeout=TIMEOUT)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/json")
    d = r.json()
    assert d["status"] == "ok"
    assert d["backend"] in ("onnxruntime", "ultralytics")
    assert d["model"]
    assert d["classes"] == CLASS_NAMES          # JSON 把 int 键序列化成了字符串


def test_index_page_is_served():
    r = requests.get(BASE + "/", timeout=TIMEOUT)
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]
    assert "香蕉成熟度检测" in r.text


def test_openapi_declares_upload_contract():
    r = requests.get(BASE + "/openapi.json", timeout=TIMEOUT)
    assert r.status_code == 200
    doc = r.json()
    assert "/health" in doc["paths"] and "/predict" in doc["paths"]
    assert "get" in doc["paths"]["/health"] and "post" in doc["paths"]["/predict"]

    post = doc["paths"]["/predict"]["post"]
    media = post["requestBody"]["content"]["multipart/form-data"]
    ref = media["schema"]["$ref"].split("/")[-1]
    schema = doc["components"]["schemas"][ref]
    assert schema["properties"]["file"]["format"] == "binary"
    assert schema["required"] == ["file"]
    assert "422" in post["responses"]


# ---------- 正常推理 ----------

def test_predict_sample_image():
    sample = SAMPLES[0]
    w, h = Image.open(sample).size
    r = _upload(sample)
    assert r.status_code == 200
    d = r.json()
    assert d["filename"] == sample.name
    assert d["image_size"] == [w, h]
    assert d["backend"] == requests.get(BASE + "/health", timeout=TIMEOUT).json()["backend"]
    assert isinstance(d["inference_ms"], (int, float)) and d["inference_ms"] > 0
    assert d["num_detections"] == len(d["detections"]) >= 1
    _assert_boxes_sane(d["detections"], w, h)


def test_octet_stream_image_is_accepted():
    """application/octet-stream 与 image/* 同样放行。"""
    r = _upload(SAMPLES[0], content_type="application/octet-stream", filename="sample.bin")
    assert r.status_code == 200
    d = r.json()
    w, h = Image.open(SAMPLES[0]).size
    assert d["num_detections"] == len(d["detections"]) >= 1
    _assert_boxes_sane(d["detections"], w, h)


def test_letterbox_restores_bbox_to_original_canvas(tmp_path):
    """把 416×416 的图贴到 1040×520 灰画布上：返回的框应是 1040×520 原图坐标。

    如果忘了去 padding、或把框留在 640×640 的输入空间，IoU 会接近 0。
    """
    src = Image.open(SAMPLES[0]).convert("RGB")
    canvas = Image.new("RGB", (1040, 520), (200, 200, 200))
    canvas.paste(src.resize((320, 320)), (120, 90))
    out = tmp_path / "canvas.png"
    canvas.save(out)

    r = _upload(out)
    assert r.status_code == 200
    d = r.json()
    assert d["image_size"] == [1040, 520]
    assert d["num_detections"] == len(d["detections"]) >= 1
    _assert_boxes_sane(d["detections"], 1040, 520)

    pasted = (120, 90, 440, 410)
    assert _iou(d["detections"][0]["bbox_xyxy"], pasted) > 0.6, d["detections"][0]
    # 贴图区右下已超出原图 416 的边：坐标必须落在原图画布上，而不是被裁回 416
    assert max(max(x["bbox_xyxy"][2], x["bbox_xyxy"][3]) for x in d["detections"]) > 416


# ---------- 异常与契约 ----------

@pytest.mark.parametrize("content_type", ["text/plain", "application/json"])
def test_unsupported_content_type_returns_415(content_type):
    r = _upload(SAMPLES[0], content_type=content_type, filename="no-img.txt")
    assert r.status_code == 415
    assert "Content-Type" in r.json()["error"]


@pytest.mark.parametrize("content_type", ["image/png", "application/octet-stream"])
def test_unparseable_bytes_return_400(content_type):
    r = _upload_bytes(b"this is not an image", filename="fake.png", content_type=content_type)
    assert r.status_code == 400
    assert r.json() == {"error": "图片无法解析"}


def test_empty_file_returns_400():
    r = _upload_bytes(b"", filename="empty.png", content_type="image/png")
    assert r.status_code == 400
    assert r.json() == {"error": "图片无法解析"}


def test_missing_file_field_returns_422():
    r = requests.post(BASE + "/predict", timeout=TIMEOUT)
    assert r.status_code == 422
    detail = r.json()["detail"][0]
    assert detail["loc"] == ["body", "file"]
    assert detail["type"] == "missing"


def test_wrong_method_returns_405():
    r = requests.get(BASE + "/predict", timeout=TIMEOUT)
    assert r.status_code == 405
    assert "POST" in r.headers.get("allow", "")
    r2 = requests.post(BASE + "/health", timeout=TIMEOUT)
    assert r2.status_code == 405


def test_unknown_path_returns_404():
    r = requests.get(BASE + "/nope", timeout=TIMEOUT)
    assert r.status_code == 404
    assert "detail" in r.json()


# ---------- 并发 ----------

def test_concurrent_requests_are_isolated():
    def hit(i):
        if i % 2:
            r = requests.get(BASE + "/health", timeout=TIMEOUT)
            return "health", r.status_code, r.json()
        sample = SAMPLES[i % len(SAMPLES)]
        r = _upload(sample)
        return "predict", r.status_code, r.json()

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(hit, range(6)))

    assert [code for _, code, _ in results] == [200] * 6
    for kind, _, body in results:
        if kind == "health":
            assert body["status"] == "ok"
        else:
            assert body["num_detections"] == len(body["detections"])
            w, h = body["image_size"]
            _assert_boxes_sane(body["detections"], w, h)
