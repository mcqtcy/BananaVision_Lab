# -*- coding: utf-8 -*-
"""模型评估报告生成器
用法：
    python evaluate.py --weights <best.pt> --split test
输出（output/ 目录）：
    评估报告.txt        汇总指标 + 每类 AP
    metrics.json        机器可读指标（可被部署接口做健康检查）
    混淆矩阵 / PR 曲线    ultralytics 自动生成的图
"""
import argparse
import json
import os
import time
from pathlib import Path

from ultralytics import YOLO

BASE_DIR = Path(__file__).resolve().parent
_DATA_LOCAL = BASE_DIR.parent / 'Banana_Ripeness' / 'data_local.yaml'
DATA_YAML = _DATA_LOCAL if _DATA_LOCAL.is_file() else BASE_DIR.parent / 'Banana_Ripeness' / 'data.yaml'
DEFAULT_WEIGHTS = BASE_DIR.parent / 'Banana_Ripeness' / 'runs' / 'banana' / 'weights' / 'best.pt'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--weights', type=str, default=str(DEFAULT_WEIGHTS))
    ap.add_argument('--split', type=str, default='test', choices=['train', 'valid', 'test'])
    ap.add_argument('--conf', type=float, default=0.25)
    ap.add_argument('--iou', type=float, default=0.45)
    args = ap.parse_args()

    out_dir = BASE_DIR / 'output'
    out_dir.mkdir(exist_ok=True)

    model = YOLO(args.weights)
    names = model.names

    t0 = time.time()
    metrics = model.val(
        data=str(DATA_YAML), split=args.split, conf=args.conf, iou=args.iou,
        device='cpu', workers=0, plots=True, save_json=True,
        project=str(out_dir), name='val_' + args.split, exist_ok=True,
    )
    cost = time.time() - t0

    box = metrics.box
    lines = []
    lines.append('===== 香蕉成熟度检测 · 模型评估报告 =====')
    lines.append('权重: %s' % args.weights)
    lines.append('评估集: %s   置信度=%.2f  IoU=%.2f  用时 %.1fs' % (args.split, args.conf, args.iou, cost))
    lines.append('')
    lines.append('[总体]')
    lines.append('  mAP50     = %.4f' % box.map50)
    lines.append('  mAP50-95  = %.4f' % box.map)
    p_all = box.p.mean() if box.p is not None and len(box.p) else 0.0
    r_all = box.r.mean() if box.r is not None and len(box.r) else 0.0
    lines.append('  Precision = %.4f' % p_all)
    lines.append('  Recall    = %.4f' % r_all)
    lines.append('')
    lines.append('[每类 AP50 / AP50-95]')
    per_class = {}
    for i, cid in enumerate(box.ap_class_index):
        nm = names[int(cid)]
        ap50 = float(box.ap50[i]) if box.ap50 is not None else 0.0
        ap = float(box.ap[i]) if box.ap is not None else 0.0
        p = float(box.p[i]) if box.p is not None and i < len(box.p) else 0.0
        r = float(box.r[i]) if box.r is not None and i < len(box.r) else 0.0
        per_class[nm] = {'ap50': round(ap50, 4), 'ap50_95': round(ap, 4),
                         'precision': round(p, 4), 'recall': round(r, 4)}
        lines.append('  %-10s AP50=%.4f  AP50-95=%.4f  P=%.4f  R=%.4f' % (nm, ap50, ap, p, r))

    report = '\n'.join(lines)
    (out_dir / '评估报告.txt').write_text(report, encoding='utf-8')
    (out_dir / 'metrics.json').write_text(json.dumps({
        'weights': args.weights, 'split': args.split,
        'map50': round(float(box.map50), 4), 'map50_95': round(float(box.map), 4),
        'per_class': per_class, 'cost_sec': round(cost, 1),
    }, ensure_ascii=False, indent=2), encoding='utf-8')

    print(report)
    print('\n图表目录:', out_dir / ('val_' + args.split))
    print('JSON 指标:', out_dir / 'metrics.json')


if __name__ == '__main__':
    main()
