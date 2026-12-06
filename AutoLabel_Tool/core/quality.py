# -*- coding: utf-8 -*-
"""
标注质量检查核心模块
--------------------------------
输入：YOLO 格式标注（每行: class_id cx cy w h，均为 0~1 归一化）
输出：问题列表 + 统计信息

检查项（数据标注公司的真实质检口径）：
  1. 空标注        —— 有图无框，疑似漏标
  2. 超小框        —— 边长 < min_side，多为误标噪点
  3. 超大框        —— 面积 > max_area，多为框选过界
  4. 坐标越界      —— 坐标超出 0~1，文件损坏
  5. 重复标注      —— 同类框 IoU > iou_thr，重复劳动
  6. 类别不均衡    —— 某类占比 < 2%，需补充采样
"""
import os

IMG_EXTS = ('.jpg', '.jpeg', '.png', '.bmp', '.webp')


def read_label(label_path):
    """读取 YOLO txt，返回 [(cls, cx, cy, w, h), ...]"""
    boxes = []
    if not os.path.exists(label_path):
        return boxes
    with open(label_path, 'r', encoding='utf-8', errors='ignore') as f:
        for line in f:
            parts = line.strip().split()
            if len(parts) < 5:
                continue
            try:
                boxes.append((int(float(parts[0])),
                              float(parts[1]), float(parts[2]),
                              float(parts[3]), float(parts[4])))
            except ValueError:
                continue
    return boxes


def write_label(label_path, boxes):
    """写回 YOLO txt（保留 6 位小数）"""
    with open(label_path, 'w', encoding='utf-8') as f:
        for c, cx, cy, w, h in boxes:
            f.write('%d %.6f %.6f %.6f %.6f\n' % (c, cx, cy, w, h))


def iou(a, b):
    """两个归一化框的 IoU，a/b = (cx, cy, w, h)"""
    ax1, ay1 = a[0] - a[2] / 2, a[1] - a[3] / 2
    ax2, ay2 = a[0] + a[2] / 2, a[1] + a[3] / 2
    bx1, by1 = b[0] - b[2] / 2, b[1] - b[3] / 2
    bx2, by2 = b[0] + b[2] / 2, b[1] + b[3] / 2
    ix = max(0.0, min(ax2, bx2) - max(ax1, bx1))
    iy = max(0.0, min(ay2, by2) - max(ay1, by1))
    inter = ix * iy
    union = a[2] * a[3] + b[2] * b[3] - inter
    return inter / union if union > 0 else 0.0


def check_image(img_name, boxes, min_side=0.01, max_area=0.80, iou_thr=0.85):
    """单张图的质检，返回问题列表 [{'type':..,'level':..,'msg':..,'box':idx}]"""
    issues = []
    if not boxes:
        issues.append({'type': '空标注', 'level': '高', 'msg': '该图没有任何标注框', 'box': -1})
        return issues

    for i, (c, cx, cy, w, h) in enumerate(boxes):
        if not (0 <= cx <= 1 and 0 <= cy <= 1):
            issues.append({'type': '坐标越界', 'level': '高',
                           'msg': '第%d个框中心点越界 (%.3f,%.3f)' % (i + 1, cx, cy), 'box': i})
        if w <= 0 or h <= 0 or w > 1 or h > 1:
            issues.append({'type': '坐标越界', 'level': '高',
                           'msg': '第%d个框宽高非法 (%.3f,%.3f)' % (i + 1, w, h), 'box': i})
            continue
        if min(w, h) < min_side:
            issues.append({'type': '超小框', 'level': '中',
                           'msg': '第%d个框过小 (%.4f)，疑似噪点' % (i + 1, min(w, h)), 'box': i})
        if w * h > max_area:
            issues.append({'type': '超大框', 'level': '中',
                           'msg': '第%d个框面积 %.0f%%，疑似过界' % (i + 1, w * h * 100), 'box': i})

    # 同类重复框
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            if boxes[i][0] != boxes[j][0]:
                continue
            v = iou(boxes[i][1:], boxes[j][1:])
            if v > iou_thr:
                issues.append({'type': '重复标注', 'level': '中',
                               'msg': '第%d与第%d个框同类重叠 IoU=%.2f' % (i + 1, j + 1, v), 'box': j})
    return issues


def scan_dataset(images_dir, min_side=0.01, max_area=0.80, iou_thr=0.85):
    """
    扫描整个数据集
    约定：images_dir 下放图片，同级 labels_dir 放同名 .txt
    返回 dict：
      images:  [{name, boxes, issues, has_label}]
      summary: {total, with_label, empty, issue_imgs, boxes, class_count}
      class_dist: {cls_id: 框数}
      issues_flat: [{image, type, level, msg}]
    """
    images_dir = os.path.abspath(images_dir)
    # 自动推断 labels 目录
    parent = os.path.dirname(images_dir)
    cand = os.path.join(parent, 'labels')
    if os.path.isdir(cand):
        labels_dir = cand
    else:
        labels_dir = images_dir.replace('images', 'labels')
        if not os.path.isdir(labels_dir):
            labels_dir = images_dir

    files = sorted([f for f in os.listdir(images_dir) if f.lower().endswith(IMG_EXTS)])
    images, issues_flat, class_dist = [], [], {}
    total_boxes = 0

    for name in files:
        stem = os.path.splitext(name)[0]
        lp = os.path.join(labels_dir, stem + '.txt')
        boxes = read_label(lp)
        issues = check_image(name, boxes, min_side, max_area, iou_thr)
        images.append({'name': name, 'stem': stem, 'boxes': boxes,
                       'issues': issues, 'has_label': os.path.exists(lp)})
        total_boxes += len(boxes)
        for b in boxes:
            class_dist[b[0]] = class_dist.get(b[0], 0) + 1
        for it in issues:
            issues_flat.append({'image': name, 'type': it['type'],
                                'level': it['level'], 'msg': it['msg']})

    n = len(files)
    empty_cnt = sum(1 for x in images if not x['boxes'])
    issue_cnt = sum(1 for x in images if x['issues'])

    # 类别不均衡
    if total_boxes > 0:
        for cid, cnt in sorted(class_dist.items()):
            ratio = cnt / total_boxes
            if ratio < 0.02:
                issues_flat.append({'image': '(全局)', 'type': '类别不均衡', 'level': '低',
                                    'msg': '类别 %d 仅占 %.1f%%，建议补充采样' % (cid, ratio * 100)})

    summary = {
        'total': n,
        'with_label': sum(1 for x in images if x['has_label']),
        'empty': empty_cnt,
        'issue_imgs': issue_cnt,
        'boxes': total_boxes,
        'class_count': len(class_dist),
        'avg_boxes': round(total_boxes / n, 2) if n else 0,
        'pass_rate': round((n - issue_cnt) / n * 100, 1) if n else 0.0,
    }
    return {'images': images, 'summary': summary,
            'class_dist': class_dist, 'issues_flat': issues_flat,
            'labels_dir': labels_dir}
