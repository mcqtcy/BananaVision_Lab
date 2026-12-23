# -*- coding: utf-8 -*-
"""
label_audit.py —— 标注质检命令行工具（纯标准库，不用装任何依赖）

用法：
    python label_audit.py <数据集目录>
    python label_audit.py Banana_Ripeness/dataset --max-area 0.95
    python label_audit.py <目录> --min-side 0.01 --iou 0.85 --report out.md

数据集目录可以是两种结构：
    A) 目录下有 images/ 和 labels/            （YOLO 标准布局）
    B) 目录下有 train/ valid/ test/ 子集，每个子集里再有 images/ labels/

检查 6 项：
    1 空标注      有图没框
    2 坐标越界    坐标不在 0~1，或宽高非法
    3 超小框      短边 < min-side
    4 超大框      面积 > max-area
    5 同类重复框  同类框 IoU > iou
    6 类别不均衡  某类占比 < 2%（全库统计）

输出的 md 报告可直接存档，作为交付前的质量记录。
"""
import argparse
import csv
import os
import sys

IMG_EXTS = ('.jpg', '.jpeg', '.png', '.bmp', '.webp')


def read_label(path):
    """读 YOLO txt：每行 class cx cy w h（0~1 归一化）。坏行直接跳过。"""
    boxes = []
    if not os.path.exists(path):
        return boxes
    with open(path, 'r', encoding='utf-8', errors='ignore') as f:
        for line in f:
            p = line.split()
            if len(p) < 5:
                continue
            try:
                boxes.append((int(float(p[0])), float(p[1]), float(p[2]),
                              float(p[3]), float(p[4])))
            except ValueError:
                continue
    return boxes


def iou(a, b):
    """归一化框 IoU，a/b = (cx, cy, w, h)"""
    ax1, ay1 = a[0] - a[2] / 2, a[1] - a[3] / 2
    ax2, ay2 = a[0] + a[2] / 2, a[1] + a[3] / 2
    bx1, by1 = b[0] - b[2] / 2, b[1] - b[3] / 2
    bx2, by2 = b[0] + b[2] / 2, b[1] + b[3] / 2
    ix = max(0.0, min(ax2, bx2) - max(ax1, bx1))
    iy = max(0.0, min(ay2, by2) - max(ay1, by1))
    inter = ix * iy
    union = a[2] * a[3] + b[2] * b[3] - inter
    return inter / union if union > 0 else 0.0


def check_boxes(boxes, min_side, max_area, iou_thr, num_classes=None):
    """单张图的几何/格式检查，返回 [(类型, 级别, 说明)]"""
    issues = []
    if not boxes:
        return [('空标注', '高', '该图没有任何标注框')]

    for i, (c, cx, cy, w, h) in enumerate(boxes, 1):
        if num_classes is not None and not (0 <= c < num_classes):
            issues.append(('类别越界', '高', '第 %d 个框类别 id=%d 超出 0..%d' % (i, c, num_classes - 1)))
        if not (0 <= cx <= 1 and 0 <= cy <= 1):
            issues.append(('坐标越界', '高', '第 %d 个框中心点越界 (%.3f, %.3f)' % (i, cx, cy)))
        if w <= 0 or h <= 0 or w > 1 or h > 1:
            issues.append(('坐标越界', '高', '第 %d 个框宽高非法 (%.3f, %.3f)' % (i, w, h)))
            continue
        if min(w, h) < min_side:
            issues.append(('超小框', '中', '第 %d 个框短边 %.4f，疑似噪点' % (i, min(w, h))))
        if w * h > max_area:
            issues.append(('超大框', '中', '第 %d 个框面积占整图 %.1f%%' % (i, w * h * 100)))

    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            if boxes[i][0] != boxes[j][0]:
                continue
            v = iou(boxes[i][1:], boxes[j][1:])
            if v > iou_thr:
                issues.append(('同类重复框', '中', '第 %d 与 %d 个框重叠 IoU=%.2f' % (i + 1, j + 1, v)))
    return issues


def find_splits(root):
    """找所有 (子集名, images 目录) —— 兼容单层和 train/valid/test 两层结构"""
    out = []
    if os.path.isdir(os.path.join(root, 'images')):
        out.append((os.path.basename(os.path.abspath(root)) or 'dataset',
                    os.path.join(root, 'images')))
    for name in sorted(os.listdir(root)):
        sub = os.path.join(root, name)
        if os.path.isdir(sub) and os.path.isdir(os.path.join(sub, 'images')):
            out.append((name, os.path.join(sub, 'images')))
    return out


def percentile(sorted_vals, p):
    if not sorted_vals:
        return 0.0
    k = max(1, int(round(p / 100.0 * len(sorted_vals)))) - 1
    return sorted_vals[min(k, len(sorted_vals) - 1)]


def audit(root, min_side, max_area, iou_thr, num_classes=None):
    splits = find_splits(root)
    if not splits:
        print('没在 %s 下找到 images 目录，检查一下路径。' % root)
        sys.exit(2)

    total = {'img': 0, 'box': 0, 'empty': 0, 'bad_img': 0}
    area_all, cls_all, rows, all_issues = [], {}, [], []
    per_split = []

    for sp, img_dir in splits:
        lab_dir = os.path.join(os.path.dirname(img_dir), 'labels')
        imgs = sorted(f for f in os.listdir(img_dir) if f.lower().endswith(IMG_EXTS))
        s_box = s_bad = 0
        for name in imgs:
            stem = os.path.splitext(name)[0]
            boxes = read_label(os.path.join(lab_dir, stem + '.txt'))
            issues = check_boxes(boxes, min_side, max_area, iou_thr, num_classes=num_classes)
            s_box += len(boxes)
            if issues:
                s_bad += 1
                for t, lv, msg in issues:
                    all_issues.append((sp, name, t, lv, msg))
            for c, cx, cy, w, h in boxes:
                area_all.append(w * h)
                cls_all[c] = cls_all.get(c, 0) + 1
        per_split.append((sp, len(imgs), s_box, s_bad))
        total['img'] += len(imgs)
        total['box'] += s_box
        total['bad_img'] += s_bad

    # 类别不均衡（全库）
    for c, n in sorted(cls_all.items()):
        if total['box'] and n / total['box'] < 0.02:
            all_issues.append(('(全库)', '-', '类别不均衡', '低',
                               '类别 %d 仅占 %.1f%%' % (c, n / total['box'] * 100)))

    area_all.sort()
    types = {}
    for _, _, t, _, _ in all_issues:
        types[t] = types.get(t, 0) + 1

    return {
        'root': os.path.abspath(root), 'per_split': per_split, 'total': total,
        'types': types, 'issues': all_issues, 'class_dist': cls_all,
        'area': {'min': area_all[0] if area_all else 0,
                 'p50': percentile(area_all, 50), 'p90': percentile(area_all, 90),
                 'p95': percentile(area_all, 95),
                 'max': area_all[-1] if area_all else 0},
    }


def _rel(p):
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    try:
        r = os.path.relpath(p, root).replace("\\", "/")
    except ValueError:
        r = str(p)
    return os.path.basename(r) if r.startswith("..") else r


def build_md(r, min_side, max_area, iou_thr):
    t, a = r['total'], r['area']
    rate = (t['img'] - t['bad_img']) / t['img'] * 100 if t['img'] else 0
    L = []
    L.append('# 标注质检报告（自动生成）\n')
    L.append('数据目录：`%s`\n' % _rel(r['root']))
    L.append('阈值：`min_side=%.3f`　`max_area=%.2f`　`iou=%.2f`\n' % (min_side, max_area, iou_thr))
    L.append('## 一、总体\n')
    L.append('| 项 | 数值 |\n|---|---|')
    L.append('| 图片总数 | %d |' % t['img'])
    L.append('| 标注框总数 | %d |' % t['box'])
    L.append('| 平均框/图 | %.2f |' % (t['box'] / t['img'] if t['img'] else 0))
    L.append('| 有问题的图 | %d |' % t['bad_img'])
    L.append('| 通过率 | %.1f%% |\n' % rate)

    L.append('## 二、分子集\n')
    L.append('| 子集 | 图片 | 框 | 问题图 |\n|---|---|---|---|')
    for sp, n, b, bad in r['per_split']:
        L.append('| %s | %d | %d | %d |' % (sp, n, b, bad))
    L.append('')

    L.append('## 三、问题类型分布\n')
    if r['types']:
        L.append('| 类型 | 数量 |\n|---|---|')
        for k, v in sorted(r['types'].items(), key=lambda x: -x[1]):
            L.append('| %s | %d |' % (k, v))
    else:
        L.append('没有检出问题。')
    L.append('')

    L.append('## 四、框面积分布（用来判断阈值是否合理）\n')
    L.append('| 分位 | 面积占比 |\n|---|---|')
    for k, lbl in [('min', '最小值'), ('p50', '中位数'), ('p90', 'P90'), ('p95', 'P95'), ('max', '最大值')]:
        L.append('| %s | %.3f |' % (lbl, a[k]))
    L.append('')
    if a['p50'] > max_area * 0.8:
        L.append('> ⚠ 中位数 %.3f 已经接近阈值 %.2f，说明这个数据集的框普遍偏大（多为近景）：'
                 '建议把 `max_area` 调到 P95（%.2f）附近，否则会大量误报。\n'
                 % (a['p50'], max_area, a['p95']))

    L.append('## 五、问题清单（前 50 条）\n')
    if r['issues']:
        L.append('| 子集 | 图片 | 类型 | 级别 | 说明 |\n|---|---|---|---|---|')
        for row in r['issues'][:50]:
            L.append('| %s | %s | %s | %s | %s |' % row)
    else:
        L.append('无。')
    L.append('')
    return '\n'.join(L)


def build_csv(r):
    lines = [['子集', '图片', '类型', '级别', '说明']]
    for row in r['issues']:
        lines.append(list(row))
    return lines


def main():
    ap = argparse.ArgumentParser(description='YOLO 标注质检（纯标准库）')
    ap.add_argument('dataset', help='数据集根目录，或含 images/labels 的目录')
    ap.add_argument('--min-side', type=float, default=0.01, help='短边小于此值算超小框')
    ap.add_argument('--max-area', type=float, default=0.80, help='面积大于此值算超大框')
    ap.add_argument('--iou', type=float, default=0.85, help='同类框 IoU 大于此值算重复')
    ap.add_argument('--classes', type=int, default=None, help='合法类别数 N（校验类别 id 在 0..N-1）')
    ap.add_argument('--report', default='质检报告_auto.md', help='Markdown 报告输出文件名')
    ap.add_argument('--export', default=None, help='额外导出交付文件（支持 .csv 或 .md）')
    args = ap.parse_args()

    r = audit(args.dataset, args.min_side, args.max_area, args.iou, num_classes=args.classes)
    t, a = r['total'], r['area']

    print('=' * 52)
    print('图片 %d 张 ｜ 框 %d 个 ｜ 问题图 %d 张 ｜ 通过率 %.1f%%'
          % (t['img'], t['box'], t['bad_img'],
             (t['img'] - t['bad_img']) / t['img'] * 100 if t['img'] else 0))
    print('框面积：中位 %.3f ｜ P90 %.3f ｜ 最大 %.3f' % (a['p50'], a['p90'], a['max']))
    print('问题类型：', r['types'] if r['types'] else '无')
    print('=' * 52)

    md = build_md(r, args.min_side, args.max_area, args.iou)
    with open(args.report, 'w', encoding='utf-8') as f:
        f.write(md)
    print('报告已写入：%s' % os.path.abspath(args.report))

    if args.export:
        ext = os.path.splitext(args.export)[1].lower()
        if ext == '.csv':
            with open(args.export, 'w', encoding='utf-8-sig', newline='') as f:
                csv.writer(f).writerows(build_csv(r))
        else:
            with open(args.export, 'w', encoding='utf-8') as f:
                f.write(md)
        print('已导出交付文件：%s' % os.path.abspath(args.export))


if __name__ == '__main__':
    main()
