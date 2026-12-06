# -*- coding: utf-8 -*-
"""模型导出：best.pt -> ONNX（部署接口用），并做一致性校验
用法：
    python export_onnx.py
校验内容：
    同一张图，ultralytics 推理 vs onnxruntime 推理，对比框数量与类别
"""
import time
from pathlib import Path

import numpy as np
from ultralytics import YOLO

BASE_DIR = Path(__file__).resolve().parent
PROJECT = BASE_DIR.parent
WEIGHTS = PROJECT / 'Banana_Ripeness' / 'runs' / 'banana' / 'weights' / 'best.pt'
OUT = PROJECT / 'Serve_API' / 'model.onnx'
SAMPLE = PROJECT / 'Banana_Ripeness' / 'dataset' / 'test' / 'images'


def main():
    OUT.parent.mkdir(parents=True, exist_ok=True)
    model = YOLO(str(WEIGHTS))

    t0 = time.time()
    path = model.export(format='onnx', imgsz=640, device='cpu', simplify=True)
    print('导出完成: %s (%.1fs)' % (path, time.time() - t0))

    # 移动到 Serve_API/model.onnx
    import shutil
    if OUT.exists():
        OUT.unlink()
    shutil.move(str(path), str(OUT))
    print('已放置:', OUT, '大小 %.1f MB' % (OUT.stat().st_size / 1e6))

    # ---- 一致性校验（letterbox 预处理 + NMS，与 Serve_API/main.py 同逻辑） ----
    import onnxruntime as ort
    import cv2
    imgs = sorted(SAMPLE.glob('*.png'))
    if not imgs:
        print('无测试图，跳过校验'); return
    img_path = str(imgs[0])
    img = cv2.imread(img_path)
    img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)   # 模型输入是 RGB，cv2 默认 BGR，必须转
    ih0, iw0 = img.shape[:2]

    r1 = model.predict(img_path, conf=0.25, verbose=False)[0]
    boxes1 = sorted([(int(b.cls[0]), round(float(b.conf[0]), 2)) for b in r1.boxes])

    # letterbox 到 640x640
    size = 640
    scale = min(size / iw0, size / ih0)
    nw, nh = int(iw0 * scale), int(ih0 * scale)
    img_r = cv2.resize(img, (nw, nh))
    canvas = np.full((size, size, 3), 114, dtype=np.uint8)
    px, py = (size - nw) // 2, (size - nh) // 2
    canvas[py:py + nh, px:px + nw] = img_r
    x = (canvas.astype(np.float32) / 255.0).transpose(2, 0, 1)[None]

    sess = ort.InferenceSession(str(OUT), providers=['CPUExecutionProvider'])
    out = sess.run(None, {sess.get_inputs()[0].name: x})[0]   # (1, 4+nc, N)
    pred = out[0].transpose(1, 0)                              # (N, 4+nc)
    boxes_xywh = pred[:, :4]
    scores_all = pred[:, 4:]
    cls_ids = scores_all.argmax(1)
    confs = scores_all.max(1)
    keep_idx = np.where(confs > 0.25)[0]

    # NMS
    cand = []
    for i in keep_idx:
        cx, cy, w, h = boxes_xywh[i]
        x1 = (cx - w / 2 - px) / scale; y1 = (cy - h / 2 - py) / scale
        x2 = (cx + w / 2 - px) / scale; y2 = (cy + h / 2 - py) / scale
        cand.append((int(cls_ids[i]), float(confs[i]), [x1, y1, x2, y2]))
    # 简易 NMS：同类按置信度降序，IoU>0.45 去除
    def iou(a, b):
        ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
        ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
        iw, ih = max(0, ix2 - ix1), max(0, iy2 - iy1)
        inter = iw * ih
        ua = (a[2]-a[0])*(a[3]-a[1]) + (b[2]-b[0])*(b[3]-b[1]) - inter
        return inter / ua if ua > 0 else 0
    cand.sort(key=lambda t: -t[1])
    final = []
    for c in cand:
        if all(c[0] != f[0] or iou(c[2], f[2]) <= 0.45 for f in final):
            final.append(c)
    boxes2 = sorted([(c[0], round(c[1], 2)) for c in final])

    print('ultralytics: %s' % boxes1)
    print('onnxruntime: %s' % boxes2)
    same_cls = {c for c, _ in boxes1} == {c for c, _ in boxes2}
    print('类别一致:', 'PASS' if same_cls else 'FAIL')


if __name__ == '__main__':
    main()
