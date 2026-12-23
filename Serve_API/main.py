# -*- coding: utf-8 -*-
r"""香蕉成熟度检测 · FastAPI 推理服务
启动：
    启动.bat
    或: python main.py（依赖装在当前 Python 环境即可）
接口：
    GET  /health    健康检查（含模型信息与模型版本）
    GET  /model.onnx 端侧 ONNX 模型下载（小程序首次打开缓存到本机）
    GET  /model/version 当前模型版本与输入尺寸（小程序判断缓存是否过期）
    POST /predict   上传图片 -> JSON 检测结果
    GET  /          使用说明
"""
import hashlib
import io
import json
import os
import sys
import time

_EXTLIB = os.environ.get('BANANA_EXTLIB', '')
if _EXTLIB and os.path.isdir(_EXTLIB) and _EXTLIB not in sys.path:
    sys.path.insert(0, _EXTLIB)

import numpy as np
from fastapi import FastAPI, File, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

try:
    import onnxruntime as ort
    BACKEND = 'onnxruntime'
except ImportError:
    ort = None
    BACKEND = 'ultralytics'

from PIL import Image

MODEL_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'model.onnx')
MODEL_META_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'model_meta.json')
FALLBACK_WEIGHTS = os.path.normpath(os.path.join(
    os.path.dirname(os.path.abspath(__file__)), '..', 'Banana_Ripeness', 'runs', 'banana', 'weights', 'best.pt'))
STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static')
CLASS_NAMES = {0: 'unripe', 1: 'ripe', 2: 'overripe', 3: 'rotten'}
CONF = 0.25
IOU = 0.45
INPUT_SIZE = 416
MODEL_VERSION = 'unknown'
MODEL_SHA256 = ''
MODEL_SIZE_BYTES = 0

app = FastAPI(
    title='香蕉成熟度检测 API',
    description='上传一张香蕉图片，返回成熟度检测结果。类别：未熟 / 成熟 / 过熟 / 腐烂。',
    version='1.1',
    openapi_tags=[
        {'name': '检测', 'description': '上传图片，返回检测框与置信度'},
        {'name': '服务状态', 'description': '查看服务和模型是否正常'},
    ],
    swagger_ui_parameters={'defaultModelsExpandDepth': -1, 'docExpansion': 'list'},
)

app.mount('/static', StaticFiles(directory=STATIC_DIR), name='static')

session = None
model = None


def _file_info(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest(), os.path.getsize(path)


def load_model():
    global session, model, BACKEND, MODEL_VERSION, MODEL_SHA256, MODEL_SIZE_BYTES, INPUT_SIZE
    if os.path.isfile(MODEL_PATH):
        session = ort.InferenceSession(MODEL_PATH, providers=['CPUExecutionProvider'])
        BACKEND = 'onnxruntime'
        MODEL_SHA256, MODEL_SIZE_BYTES = _file_info(MODEL_PATH)
        MODEL_VERSION = MODEL_SHA256[:12]
        shape = session.get_inputs()[0].shape
        if len(shape) == 4 and isinstance(shape[2], int):
            INPUT_SIZE = int(shape[2])
    else:
        from ultralytics import YOLO
        model = YOLO(FALLBACK_WEIGHTS)
        BACKEND = 'ultralytics'
        if os.path.isfile(FALLBACK_WEIGHTS):
            MODEL_SHA256, MODEL_SIZE_BYTES = _file_info(FALLBACK_WEIGHTS)
            MODEL_VERSION = MODEL_SHA256[:12]
        model_imgsz = getattr(model, 'ckpt', {}).get('train_args', {}).get('imgsz', INPUT_SIZE)
        if isinstance(model_imgsz, int):
            INPUT_SIZE = model_imgsz


load_model()


def preprocess(img: Image.Image, size=None):
    """letterbox 缩放 + 归一化 + NCHW（插值用 BILINEAR，与验证过的推理路径一致）"""
    if size is None:
        size = INPUT_SIZE
    w, h = img.size
    scale = min(size / w, size / h)
    nw, nh = int(w * scale), int(h * scale)
    img_r = img.resize((nw, nh), Image.BILINEAR)
    canvas = Image.new('RGB', (size, size), (114, 114, 114))
    canvas.paste(img_r, ((size - nw) // 2, (size - nh) // 2))
    x = np.asarray(canvas, dtype=np.float32) / 255.0
    x = x.transpose(2, 0, 1)[None]
    return x, scale, (size - nw) // 2, (size - nh) // 2


def postprocess(out, scale, pad_x, pad_y, orig_w, orig_h, conf_thr=CONF):
    """(1, 4+nc, N) -> 检测框列表（原图坐标）"""
    pred = out[0].transpose(1, 0)          # (N, 4+nc)
    boxes_xywh = pred[:, :4]
    scores_all = pred[:, 4:]
    cls_ids = scores_all.argmax(1)
    confs = scores_all.max(1)
    results = []
    for i in range(len(pred)):
        if confs[i] < conf_thr:
            continue
        cx, cy, w, h = boxes_xywh[i]
        # 去 letterbox：去 padding 再除 scale
        x1 = (cx - w / 2 - pad_x) / scale
        y1 = (cy - h / 2 - pad_y) / scale
        x2 = (cx + w / 2 - pad_x) / scale
        y2 = (cy + h / 2 - pad_y) / scale
        x1, x2 = max(0, x1), min(orig_w, x2)
        y1, y2 = max(0, y1), min(orig_h, y2)
        cid = int(cls_ids[i])
        results.append({
            'class_id': cid,
            'class_name': CLASS_NAMES.get(cid, str(cid)),
            'confidence': round(float(confs[i]), 4),
            'bbox_xyxy': [round(float(x1), 1), round(float(y1), 1),
                          round(float(x2), 1), round(float(y2), 1)],
        })
    results.sort(key=lambda r: -r['confidence'])
    return results


def _iou(a, b):
    """两个框的交并比（重叠面积 / 总覆盖面积）"""
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def nms(detections, iou_thr=IOU):
    """同类框去重：置信度高的先留下，和它重叠超过阈值的候选框删掉。"""
    kept = []
    for cid in sorted({d['class_id'] for d in detections}):
        pool = sorted((d for d in detections if d['class_id'] == cid),
                      key=lambda d: -d['confidence'])
        while pool:
            best = pool.pop(0)
            kept.append(best)
            pool = [d for d in pool if _iou(best['bbox_xyxy'], d['bbox_xyxy']) <= iou_thr]
    kept.sort(key=lambda d: -d['confidence'])
    return kept


@app.get('/', include_in_schema=False)
def index():
    """中文试用页：选图 -> 检测 -> 看结果"""
    return FileResponse(os.path.join(STATIC_DIR, 'index.html'))


@app.get('/health', summary='健康检查',
         description='返回服务状态、当前推理后端、模型文件和类别表。',
         tags=['服务状态'])
def health():
    return {
        'status': 'ok',
        'backend': BACKEND,
        'model': 'model.onnx' if BACKEND == 'onnxruntime' else FALLBACK_WEIGHTS,
        'model_version': MODEL_VERSION,
        'input_size': INPUT_SIZE,
        'model_size_bytes': MODEL_SIZE_BYTES,
        'classes': CLASS_NAMES,
    }


@app.get('/model/version', summary='当前模型版本',
         description='返回模型版本号（SHA-256 前 12 位）、输入尺寸与字节数，小程序用它判断本地缓存是否需要更新。',
         tags=['服务状态'])
def model_version():
    return {
        'model_version': MODEL_VERSION,
        'sha256': MODEL_SHA256,
        'input_size': INPUT_SIZE,
        'size_bytes': MODEL_SIZE_BYTES,
        'backend': BACKEND,
    }


@app.api_route('/model.onnx', methods=['GET', 'HEAD'], summary='下载端侧推理模型',
         description='返回训练导出的 YOLOv8n ONNX 模型（当前为 416×416 输入，约 12 MB），供小程序首次打开时下载到本机缓存、之后离线推理。',
         tags=['服务状态'])
def model_file():
    headers = {
        'ETag': '"%s"' % MODEL_VERSION,
        'X-Model-Version': MODEL_VERSION,
        'Cache-Control': 'no-cache',
    }
    return FileResponse(MODEL_PATH, media_type='application/octet-stream', filename='model.onnx', headers=headers)


ALLOWED_CONTENT_TYPES = ('image/', 'application/octet-stream')


@app.post('/predict', summary='上传图片，检测成熟度',
          description='上传一张香蕉图片（jpg / png），返回每个目标的类别、置信度和原图坐标框。',
          tags=['检测'])
async def predict(file: UploadFile = File(..., description='香蕉图片文件')):
    t0 = time.time()
    ctype = (file.content_type or '').split(';')[0].strip().lower()
    if ctype and not any(ctype.startswith(p) for p in ALLOWED_CONTENT_TYPES):
        return JSONResponse(status_code=415, content={'error': '不支持的Content-Type，仅支持图片上传'})
    try:
        raw = await file.read()
        img = Image.open(io.BytesIO(raw)).convert('RGB')
    except Exception:
        return JSONResponse(status_code=400, content={'error': '图片无法解析'})

    orig_w, orig_h = img.size
    if BACKEND == 'onnxruntime':
        x, scale, px, py = preprocess(img)
        out = session.run(None, {session.get_inputs()[0].name: x})[0]
        boxes = nms(postprocess(out, scale, px, py, orig_w, orig_h))
    else:
        res = model.predict(img, conf=CONF, iou=IOU, verbose=False)[0]
        boxes = []
        for b in res.boxes:
            cid = int(b.cls[0])
            x1, y1, x2, y2 = [round(float(v), 1) for v in b.xyxy[0]]
            boxes.append({'class_id': cid, 'class_name': CLASS_NAMES.get(cid, str(cid)),
                          'confidence': round(float(b.conf[0]), 4),
                          'bbox_xyxy': [x1, y1, x2, y2]})
        boxes.sort(key=lambda r: -r['confidence'])

    return {
        'filename': file.filename,
        'image_size': [orig_w, orig_h],
        'backend': BACKEND,
        'model_version': MODEL_VERSION,
        'num_detections': len(boxes),
        'detections': boxes,
        'inference_ms': round((time.time() - t0) * 1000, 1),
    }


if __name__ == '__main__':
    import uvicorn
    # 默认监听 0.0.0.0，手机预览时才能通过电脑的局域网 IP 访问；只想本机用可设 API_HOST=127.0.0.1
    host = os.environ.get('API_HOST', '0.0.0.0')
    port = int(os.environ.get('API_PORT', '8000'))
    uvicorn.run(app, host=host, port=port)
