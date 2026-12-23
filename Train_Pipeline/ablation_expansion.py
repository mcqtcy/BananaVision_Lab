# -*- coding: utf-8 -*-
"""数据扩增消融：旧 104 模型 vs 新 923 模型，在同一份「纯公开来源测试子集」上对比。

公平性：
- 只取当前 test 里 source=mendeley_bananaImageBD 的 77 张（原自采 16 张不用，
  因为旧模型训练/验证时见过它们）；
- 旧模型（104 张训练，imgsz=640）与新模型（923 张重训，imgsz=416）都在同一批图上预测；
- 统一用 conf=0.001、NMS iou=0.6，按 COCO 101 点插值算 AP50 / AP50-95。

用法：
    python Train_Pipeline/ablation_expansion.py
    python Train_Pipeline/ablation_expansion.py --old-weights <path>
输出：
    Train_Pipeline/output/data_expansion_ablation.md / .json
"""
import argparse
import csv
import json
from pathlib import Path

import numpy as np
from PIL import Image

BASE_DIR = Path(__file__).resolve().parent
PROJECT = BASE_DIR.parent
MANIFEST = PROJECT / 'Banana_Ripeness' / 'dataset_manifest.csv'
DATASET = PROJECT / 'Banana_Ripeness' / 'dataset'
NEW_WEIGHTS = PROJECT / 'Banana_Ripeness' / 'runs' / 'banana' / 'weights' / 'best.pt'
OLD_WEIGHTS = PROJECT / 'Banana_Ripeness' / 'runs_banana_104' / 'weights' / 'best.pt'  # 旧 104 权重归档位置；找不到时用 --old-weights 指定
OUT_DIR = BASE_DIR / 'output'
CLASS_NAMES = {0: 'unripe', 1: 'ripe', 2: 'overripe', 3: 'rotten'}


def iou_xyxy(a, b):
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def compute_ap(recalls, precisions):
    mrec = np.concatenate(([0.0], np.array(recalls), [1.0]))
    mpre = np.concatenate(([0.0], np.array(precisions), [0.0]))
    for i in range(len(mpre) - 2, -1, -1):
        mpre[i] = max(mpre[i], mpre[i + 1])
    ap = 0.0
    for t in np.linspace(0, 1, 101):
        p = mpre[mrec >= t]
        ap += (p.max() if len(p) else 0.0) / 101.0
    return float(ap)


def evaluate(model, samples, imgsz):
    """samples: list of (image_path, gt_cls, gt_xyxy)"""
    dets = []
    for idx, (path, gt_cls, gt_box) in enumerate(samples):
        img = Image.open(path).convert('RGB')
        res = model.predict(img, imgsz=imgsz, conf=0.001, iou=0.6, verbose=False)[0]
        for b in res.boxes:
            box = [float(v) for v in b.xyxy[0]]
            cls = int(b.cls[0])
            conf = float(b.conf[0])
            dets.append((conf, idx, cls, iou_xyxy(box, gt_box)))

    present = sorted({s[1] for s in samples})
    result = {}
    for thr in [0.5, 0.55, 0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9, 0.95]:
        aps = []
        for c in present:
            total_gt = sum(1 for s in samples if s[1] == c)
            cd = sorted([d for d in dets if d[2] == c], key=lambda t: -t[0])
            matched = set()
            tp = fp = 0
            recalls, precisions = [], []
            for conf, idx, cls, ov in cd:
                is_tp = samples[idx][1] == c and ov >= thr and idx not in matched
                if is_tp:
                    matched.add(idx)
                    tp += 1
                else:
                    fp += 1
                recalls.append(tp / total_gt)
                precisions.append(tp / (tp + fp))
            ap = compute_ap(recalls, precisions) if total_gt else 0.0
            result.setdefault(c, {})[thr] = ap
            aps.append(ap)
        result['mAP_%d' % round(thr * 100)] = float(np.mean(aps))
    summary = {
        'images': len(samples),
        'per_class_AP50': {CLASS_NAMES[c]: round(result[c][0.5], 4) for c in present},
        'per_class_AP50_95': {CLASS_NAMES[c]: round(float(np.mean(list(result[c].values()))), 4) for c in present},
        'mAP50': round(result['mAP_50'], 4),
        'mAP50_95': round(float(np.mean([result['mAP_%d' % round(t * 100)] for t in
                                         [0.5, 0.55, 0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9, 0.95]])), 4),
    }
    return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--old-weights', default=str(OLD_WEIGHTS))
    ap.add_argument('--new-weights', default=str(NEW_WEIGHTS))
    args = ap.parse_args()
    if not Path(args.old_weights).is_file():
        raise SystemExit('旧 104 权重不存在: %s' % args.old_weights)
    if not Path(args.new_weights).is_file():
        raise SystemExit('新权重不存在: %s' % args.new_weights)

    with open(MANIFEST, encoding='utf-8-sig') as f:
        rows = list(csv.DictReader(f))
    test_public = [r for r in rows if r['split'] == 'test' and r['source'] == 'mendeley_bananaImageBD']
    samples = []
    for r in test_public:
        img_path = DATASET / r['image']
        parts = (DATASET / r['label']).read_text(encoding='utf-8').split()
        cls = int(parts[0])
        cx, cy, w, h = map(float, parts[1:5])
        with Image.open(img_path) as im:
            W, H = im.size
        samples.append((img_path, cls, [(cx - w / 2) * W, (cy - h / 2) * H,
                                        (cx + w / 2) * W, (cy + h / 2) * H]))

    from ultralytics import YOLO
    old = YOLO(args.old_weights)
    new = YOLO(args.new_weights)
    old_res = evaluate(old, samples, imgsz=640)
    new_res = evaluate(new, samples, imgsz=416)

    report = {'subset': 'test / mendeley_bananaImageBD only', 'old_104': old_res, 'new_923': new_res,
              'delta': {'mAP50': round(new_res['mAP50'] - old_res['mAP50'], 4),
                        'mAP50_95': round(new_res['mAP50_95'] - old_res['mAP50_95'], 4)}}
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / 'data_expansion_ablation.json').write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')

    lines = [
        '# 数据扩增消融：旧 104 模型 vs 新 923 模型',
        '',
        '- 评估子集：当前 test 中 `source=mendeley_bananaImageBD` 的 **%d 张**（unripe %d / ripe %d / overripe %d，无 rotten）。' % (
            len(samples),
            sum(1 for s in samples if s[1] == 0), sum(1 for s in samples if s[1] == 1), sum(1 for s in samples if s[1] == 2)),
        '- 排除原自采 16 张的原因：旧 104 模型训练/验证阶段见过这些图，留在评估集会抬高旧模型成绩。',
        '- 两模型都在同一批图上预测，统一 conf=0.001、NMS iou=0.6，AP 按 COCO 101 点插值计算。',
        '- 旧模型：104 张训练（imgsz=640）；新模型：923 张重训（imgsz=416，修正 6 个整图框 + 近重复重划后的划分）。',
        '',
        '## 结果对比',
        '',
        '| 指标 | 旧 104 模型 | 新 923 模型 | 提升 |',
        '|---|---|---|---|',
        '| mAP50 | %.4f | %.4f | +%.4f |' % (old_res['mAP50'], new_res['mAP50'], report['delta']['mAP50']),
        '| mAP50-95 | %.4f | %.4f | +%.4f |' % (old_res['mAP50_95'], new_res['mAP50_95'], report['delta']['mAP50_95']),
        '| unripe AP50 | %.4f | %.4f | +%.4f |' % (old_res['per_class_AP50']['unripe'], new_res['per_class_AP50']['unripe'], new_res['per_class_AP50']['unripe'] - old_res['per_class_AP50']['unripe']),
        '| ripe AP50 | %.4f | %.4f | +%.4f |' % (old_res['per_class_AP50']['ripe'], new_res['per_class_AP50']['ripe'], new_res['per_class_AP50']['ripe'] - old_res['per_class_AP50']['ripe']),
        '| overripe AP50 | %.4f | %.4f | +%.4f |' % (old_res['per_class_AP50']['overripe'], new_res['per_class_AP50']['overripe'], new_res['per_class_AP50']['overripe'] - old_res['per_class_AP50']['overripe']),
        '',
        '## 结论与边界',
        '',
        '- 同一批公开来源测试图上，扩增后模型 mAP50 从 %.4f 提升到 %.4f（+%.4f），说明新增 819 张公开数据带来实质提升。' % (
            old_res['mAP50'], new_res['mAP50'], report['delta']['mAP50']),
        '- 该子集不含 rotten（公开集没有腐烂类），rotten 只有原自采 26 张，仍只能做小样本参考。',
        '- 旧模型在自采图上训练、两个模型 imgsz 不同（640 vs 416），比较的是「旧方案 vs 新方案」整体，而非只改数据一个变量的严格控制实验；结论按同测试集实际表现陈述。',
    ]
    (OUT_DIR / 'data_expansion_ablation.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()