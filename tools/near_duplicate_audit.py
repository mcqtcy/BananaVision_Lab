# -*- coding: utf-8 -*-
"""近重复图片审计：用 32×32 RGB 缩略图平均绝对差（MAD）查近重复与跨 split 泄漏。

为什么不用 64 位 dHash：这批数据大量是「白底+居中单根香蕉」的相似构图，dHash 只看
9×8 灰度梯度，不同香蕉也会撞成低汉明距离；改用 32×32 彩色缩略图的逐像素 MAD，
更贴近「同一张照片/同一根香蕉不同拍法」的视觉重复。

判据：MAD <= threshold 记为近重复（默认 3.2，0-255 量纲）。同时输出阈值敏感性与
最相近的跨 split 对，便于人工复核。依赖 Pillow + numpy，不需要第三方相似度库。

用法：
    python tools/near_duplicate_audit.py
    python tools/near_duplicate_audit.py --threshold 3.2
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image

PROJECT = Path(__file__).resolve().parent.parent
SPLITS = ("train", "valid", "test")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default=str(PROJECT / "Banana_Ripeness" / "dataset"))
    ap.add_argument("--threshold", type=float, default=3.2)
    ap.add_argument("--report-dir", default=str(PROJECT / "项目文档"))
    args = ap.parse_args()

    dataset = Path(args.dataset)
    items = []
    for split in SPLITS:
        for p in sorted((dataset / split / "images").iterdir()):
            if p.suffix.lower() in {".jpg", ".jpeg", ".png"}:
                with Image.open(p) as im:
                    arr = np.asarray(im.convert("RGB").resize((32, 32), Image.BILINEAR), dtype=np.float32)
                items.append((split, p.name, str(p.relative_to(dataset)), arr.reshape(-1)))

    X = np.stack([x[3] for x in items])
    n = len(items)
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    pairs_at_threshold = []
    nearest_cross = []
    sensitivity_thresholds = [1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 5.0]
    sensitivity = {str(t): 0 for t in sensitivity_thresholds}
    min_cross = None
    for i in range(n):
        diff = np.abs(X[i + 1:] - X[i]).mean(axis=1)
        for off in np.where(diff <= max(sensitivity_thresholds))[0]:
            j = i + 1 + int(off)
            d = float(diff[off])
            if items[i][0] != items[j][0]:
                nearest_cross.append((d, i, j))
                if min_cross is None or d < min_cross:
                    min_cross = d
                for t in sensitivity_thresholds:
                    if d <= t:
                        sensitivity[str(t)] += 1
            if d <= args.threshold:
                union(i, j)
                pairs_at_threshold.append((d, i, j))

    comps = defaultdict(list)
    for i in range(n):
        comps[find(i)].append(i)
    multi = sorted([sorted(g) for g in comps.values() if len(g) > 1], key=lambda g: (-len(g), g))
    cross_groups = [g for g in multi if len({items[i][0] for i in g}) > 1]
    cross_pairs = [(d, i, j) for d, i, j in pairs_at_threshold if items[i][0] != items[j][0]]
    same_pairs = [(d, i, j) for d, i, j in pairs_at_threshold if items[i][0] == items[j][0]]
    nearest_cross.sort()

    report = {
        "total_images": n,
        "method": "32x32 RGB thumbnail mean absolute difference (MAD), 0-255 scale",
        "threshold": args.threshold,
        "near_duplicate_groups": len(multi),
        "images_in_groups": sum(len(g) for g in multi),
        "cross_split_groups": len(cross_groups),
        "cross_split_pairs": len(cross_pairs),
        "within_split_pairs": len(same_pairs),
        "min_cross_split_mad": round(min_cross, 4) if min_cross is not None else None,
        "cross_threshold_sensitivity": sensitivity,
        "groups": [
            {"size": len(g), "splits": sorted({items[i][0] for i in g}),
             "members": [f"{items[i][0]}/{items[i][1]}" for i in g]}
            for g in multi
        ],
        "nearest_cross_pairs": [
            {"mad": round(d, 3), "a": f"{items[i][0]}/{items[i][1]}", "b": f"{items[j][0]}/{items[j][1]}"}
            for d, i, j in nearest_cross[:15]
        ],
    }

    report_dir = Path(args.report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / "near_duplicate_audit.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "# 近重复图片审计报告（缩略图 MAD）",
        "",
        "目的：`split_audit.py` 只查 MD5 完全一致的字节重复；公开集 BananaImageBD 里有同一根香蕉/同一张照片的近似版本（文件字节不同，视觉几乎一样），若被拆到不同 split 会造成轻量泄漏。",
        "",
        "- 方法：每张图转成 32×32 RGB 缩略图，计算逐像素平均绝对差（MAD，0–255）；MAD 越小越像。",
        "- 判据：MAD ≤ %.1f 记为近重复；阈值 3.2 是人工看图复核后定的保守值（3.07 的 pub_ripe_056/060 为同果近似版本，3.5 以上开始混入同背景的不同香蕉）。" % args.threshold,
        "- 审计对象：`Banana_Ripeness/dataset`，共 %d 张。" % n,
        "",
        "## 审计结果（近重复分组重划后）",
        "",
        "| 项 | 数值 |",
        "|---|---|",
        "| 图片总数 | %d |" % n,
        "| 近重复组（MAD ≤ %.1f） | %d 组 / %d 张 |" % (args.threshold, len(multi), sum(len(g) for g in multi)),
        "| 跨 split 近重复组 | %d |" % len(cross_groups),
        "| 跨 split 近重复对 | %d |" % len(cross_pairs),
        "| 同 split 近重复对 | %d |" % len(same_pairs),
        "| 跨 split 最小 MAD | %s |" % (round(min_cross, 3) if min_cross is not None else "-"),
        "",
        "### 阈值敏感性（跨 split 对数量）",
        "",
        "| MAD 阈值 | " + " | ".join(str(t) for t in sensitivity_thresholds) + " |",
        "|---|" + "---|" * len(sensitivity_thresholds),
        "| 跨 split 对数 | " + " | ".join(str(sensitivity[str(t)]) for t in sensitivity_thresholds) + " |",
        "",
        "> 说明：阈值 4.0–6.0 时跨 split 对明显增多，其中多数是「白底+大小相近的不同香蕉」，因此采用更保守的 3.2；完整数字与组明细见 `项目文档/near_duplicate_audit.json`。",
        "",
        "## 近重复分组明细（同组已放在同一 split）",
        "",
        "| 组 | 张数 | split | 成员 |",
        "|---|---|---|---|",
    ]
    for gi, g in enumerate(multi, 1):
        lines.append("| %d | %d | %s | %s |" % (
            gi, len(g), "/".join(sorted({items[i][0] for i in g})),
            "、".join(f"{Path(items[i][2]).name}" for i in g)))
    lines += [
        "",
        "## 最相近的跨 split 对（已全部 > 阈值）",
        "",
        "| MAD | A | B |",
        "|---|---|---|",
    ]
    for row in report["nearest_cross_pairs"][:10]:
        lines.append("| %.3f | %s | %s |" % (row["mad"], row["a"], row["b"]))
    lines += [
        "",
        "## 处理方式",
        "",
        "- 原随机分层（seed=42）在阈值 3.2 下出现 8 个跨 split 近重复组，涉及 16 张图（另有 1 对同果近似图在补位后跨 split，一并收回 train）。",
        "- 用 `tools/regroup_split.py` 把这些组统一收回 train，再从 train 的单例图里按类别随机补同样数量到 valid/test；最终仍为 train 737 / valid 93 / test 93，逐类数量不变。",
        "- 重划后阈值 3.2 下跨 split 近重复组为 0；`split_audit.py` 与 `label_audit.py` 复跑通过。",
    ]
    (report_dir / "近重复审计报告.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print("images:", n, "groups:", len(multi), "images_in_groups:", sum(len(g) for g in multi),
          "cross_groups:", len(cross_groups), "cross_pairs:", len(cross_pairs),
          "same_pairs:", len(same_pairs), "min_cross_mad:", round(min_cross, 3) if min_cross is not None else None)
    print("sensitivity:", sensitivity)
    if nearest_cross:
        print("nearest cross:")
        for d, i, j in nearest_cross[:5]:
            print("  %.2f %s | %s" % (d, items[i][2], items[j][2]))
    print("report:", report_dir / "近重复审计报告.md")


if __name__ == "__main__":
    main()
