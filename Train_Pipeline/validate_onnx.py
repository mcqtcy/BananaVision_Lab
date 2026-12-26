# -*- coding: utf-8 -*-
"""PyTorch(best.pt) 与 ONNX(model.onnx) 在 93 张测试集上的一致性校验。

校验项：第一检测框类别一致率、框 IoU、置信度绝对差；
ONNX 侧预处理/后处理与 Serve_API/main.py 保持同一套逻辑（letterbox 416 + 手动 NMS）。

用法：
    python Train_Pipeline/validate_onnx.py
输出：
    Train_Pipeline/output/onnx_consistency_report.md / .json
"""
import io
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

BASE_DIR = Path(__file__).resolve().parent
PROJECT = BASE_DIR.parent
WEIGHTS = PROJECT / 'Banana_Ripeness' / 'runs' / 'banana' / 'weights' / 'best.pt'
ONNX = PROJECT / 'Serve_API' / 'model.onnx'
META = PROJECT / 'Serve_API' / 'model_meta.json'
TEST_IMAGES = PROJECT / 'Banana_Ripeness' / 'dataset' / 'test' / 'images'
OUT_DIR = BASE_DIR / 'output'
CLASS_NAMES = {0: 'unripe', 1: 'ripe', 2: 'overripe', 3: 'rotten'}
CONF = 0.25
IOU = 0.45


def preprocess(img, size):
    w, h = img.size
    scale = min(size / w, size / h)
    nw, nh = int(w * scale), int(h * scale)
    img_r = img.resize((nw, nh), Image.BILINEAR)
    canvas = Image.new('RGB', (size, size), (114, 114, 114))
    px, py = (size - nw) // 2, (size - nh) // 2
    canvas.paste(img_r, (px, py))
    x = np.asarray(canvas, dtype=np.float32) / 255.0
    return x.transpose(2, 0, 1)[None], scale, px, py


def _iou(a, b):
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def onnx_predict(sess, img, size):
    x, scale, px, py = preprocess(img, size)
    out = sess.run(None, {sess.get_inputs()[0].name: x})[0]
    ow, oh = img.size
    pred = out[0].transpose(1, 0)
    xywh = pred[:, :4]
    scores = pred[:, 4:]
    cls_ids = scores.argmax(1)
    confs = scores.max(1)
    cands = []
    for i in range(len(pred)):
        if confs[i] < CONF:
            continue
        cx, cy, w, h = xywh[i]
        x1 = float(max(0.0, (cx - w / 2 - px) / scale))
        y1 = float(max(0.0, (cy - h / 2 - py) / scale))
        x2 = float(min(float(ow), (cx + w / 2 - px) / scale))
        y2 = float(min(float(oh), (cy + h / 2 - py) / scale))
        cands.append((int(cls_ids[i]), float(confs[i]), [x1, y1, x2, y2]))
    cands.sort(key=lambda t: -t[1])
    kept = []
    for c in cands:
        if all(c[0] != k[0] or _iou(c[2], k[2]) <= IOU for k in kept):
            kept.append(c)
    return kept


def torch_predict(model, img, size):
    res = model.predict(img, imgsz=size, conf=CONF, iou=IOU, verbose=False)[0]
    out = []
    for b in res.boxes:
        out.append((int(b.cls[0]), float(b.conf[0]), [float(v) for v in b.xyxy[0]]))
    out.sort(key=lambda t: -t[1])
    return out


def main():
    from ultralytics import YOLO
    import onnxruntime as ort

    meta = json.loads(META.read_text(encoding='utf-8')) if META.is_file() else {}
    size = int(meta.get('input_size', 416))
    model = YOLO(str(WEIGHTS))
    sess = ort.InferenceSession(str(ONNX), providers=['CPUExecutionProvider'])
    in_shape = sess.get_inputs()[0].shape
    if len(in_shape) == 4 and isinstance(in_shape[2], int) and in_shape[2] != size:
        raise SystemExit('ONNX 输入尺寸 %s 与 meta.input_size=%s 不一致' % (in_shape, size))

    images = sorted([p for p in TEST_IMAGES.iterdir() if p.suffix.lower() in {'.jpg', '.jpeg', '.png'}])
    rows = []
    for p in images:
        img = Image.open(p).convert('RGB')
        t_out = torch_predict(model, img, size)
        o_out = onnx_predict(sess, img, size)
        tb = t_out[0] if t_out else None
        ob = o_out[0] if o_out else None
        if tb and ob:
            iou = round(_iou(tb[2], ob[2]), 4)
            same_cls = tb[0] == ob[0]
            conf_diff = round(abs(tb[1] - ob[1]), 4)
        else:
            iou = 0.0
            same_cls = tb is None and ob is None
            conf_diff = 0.0
        rows.append({
            'image': p.name,
            'torch': None if tb is None else {'class': CLASS_NAMES[tb[0]], 'conf': round(tb[1], 4), 'bbox': [round(v, 1) for v in tb[2]]},
            'onnx': None if ob is None else {'class': CLASS_NAMES[ob[0]], 'conf': round(ob[1], 4), 'bbox': [round(v, 1) for v in ob[2]]},
            'class_agree': bool(same_cls),
            'box_iou': iou,
            'conf_diff': conf_diff,
            'torch_count': len(t_out),
            'onnx_count': len(o_out),
        })

    n = len(rows)
    both = [r for r in rows if r['torch'] and r['onnx']]
    agree = sum(1 for r in rows if r['class_agree'])
    ious = [r['box_iou'] for r in both]
    cdiff = [r['conf_diff'] for r in both]
    summary = {
        'input_size': size,
        'model_version': meta.get('model_version', ''),
        'test_images': n,
        'both_detected': len(both),
        'torch_only': sum(1 for r in rows if r['torch'] and not r['onnx']),
        'onnx_only': sum(1 for r in rows if r['onnx'] and not r['torch']),
        'class_agree': agree,
        'class_agree_rate': round(agree / n, 4) if n else 0,
        'mean_box_iou': round(float(np.mean(ious)), 4) if ious else 0,
        'median_box_iou': round(float(np.median(ious)), 4) if ious else 0,
        'iou_ge_0_9_rate': round(sum(1 for v in ious if v >= 0.9) / len(ious), 4) if ious else 0,
        'mean_conf_diff': round(float(np.mean(cdiff)), 4) if cdiff else 0,
        'max_conf_diff': round(float(np.max(cdiff)), 4) if cdiff else 0,
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / 'onnx_consistency_report.json').write_text(
        json.dumps({'summary': summary, 'rows': rows}, ensure_ascii=False, indent=2), encoding='utf-8')
    lines = [
        '# PyTorch vs ONNX 一致性校验报告',
        '',
        '- 权重：`Banana_Ripeness/runs/banana/weights/best.pt`；ONNX：`Serve_API/model.onnx`',
        '- 模型版本：`%s`；输入尺寸：%d×%d；测试集：`Banana_Ripeness/dataset/test/images`（%d 张）' % (
            summary['model_version'], size, size, n),
        '- 比较对象：同一张图分别走 Ultralytics `.predict(imgsz=%d, conf=0.25, iou=0.45)` 与 Serve_API 同款 ONNX 前后处理，取置信度最高的检测框。' % size,
        '',
        '| 指标 | 数值 |',
        '|---|---|',
        '| 测试图片数 | %d |' % n,
        '| 双方都检出 | %d |' % len(both),
        '| 仅 PyTorch 检出 / 仅 ONNX 检出 | %d / %d |' % (summary['torch_only'], summary['onnx_only']),
        '| 第一框类别一致率 | %d/%d = %.1f%% |' % (agree, n, 100 * summary['class_agree_rate']),
        '| 第一框 IoU 均值 / 中位数 | %.4f / %.4f |' % (summary['mean_box_iou'], summary['median_box_iou']),
        '| IoU ≥ 0.90 占比 | %.1f%% |' % (100 * summary['iou_ge_0_9_rate']),
        '| 置信度绝对差均值 / 最大 | %.4f / %.4f |' % (summary['mean_conf_diff'], summary['max_conf_diff']),
        '',
        '## 不一致样例（最多 10 条）',
        '',
        '| 图片 | PyTorch | ONNX | 类别一致 | IoU | 置信度差 |',
        '|---|---|---|---|---|---|',
    ]
    bad = [r for r in rows if not r['class_agree'] or r['box_iou'] < 0.9]
    for r in bad[:10]:
        t = r['torch']; o = r['onnx']
        lines.append('| %s | %s | %s | %s | %.3f | %.4f |' % (
            r['image'],
            '-' if not t else '%s %.3f' % (t['class'], t['conf']),
            '-' if not o else '%s %.3f' % (o['class'], o['conf']),
            '是' if r['class_agree'] else '否', r['box_iou'], r['conf_diff']))
    if not bad:
        lines.append('| 无 | - | - | - | - | - |')
    (OUT_DIR / 'onnx_consistency_report.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False))
    print('报告:', OUT_DIR / 'onnx_consistency_report.md')


if __name__ == '__main__':
    main()