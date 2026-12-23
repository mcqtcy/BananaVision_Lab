# -*- coding: utf-8 -*-
"""用原 104 张人工标注图验证公开集自动框算法（expand_banana_dataset.auto_bbox）。

做法：从当前数据集的 dataset_manifest.csv 里筛出 source=original_104 的 104 张图，
以当前人工复核后的标注框为参照，跑一遍自动框，统计 IoU、命中率与失败样例。

用法：
    python tools/validate_autobox.py
    python tools/validate_autobox.py --iou-thr 0.5 --report-dir 项目文档
"""
from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT / "tools"))

from expand_banana_dataset import auto_bbox  # noqa: E402

CLASS_NAMES = {0: "unripe", 1: "ripe", 2: "overripe", 3: "rotten"}


def iou_xyxy(a, b):
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def yolo_to_xyxy(parts, width, height):
    cls = int(parts[0])
    cx, cy, bw, bh = map(float, parts[1:5])
    return cls, (
        (cx - bw / 2) * width,
        (cy - bh / 2) * height,
        (cx + bw / 2) * width,
        (cy + bh / 2) * height,
    )


def summarize(values):
    if not values:
        return {}
    return {
        "n": len(values),
        "mean": round(statistics.mean(values), 4),
        "median": round(statistics.median(values), 4),
        "min": round(min(values), 4),
        "max": round(max(values), 4),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default=str(PROJECT / "Banana_Ripeness" / "dataset"))
    ap.add_argument("--iou-thr", type=float, default=0.5)
    ap.add_argument("--report-dir", default=str(PROJECT / "项目文档"))
    args = ap.parse_args()

    dataset = Path(args.dataset)
    manifest = PROJECT / "Banana_Ripeness" / "dataset_manifest.csv"
    rows = []
    with open(manifest, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if r["source"] == "original_104":
                rows.append(r)

    results = []
    for r in rows:
        image_path = dataset / r["image"]
        label_path = dataset / r["label"]
        with Image.open(image_path) as im:
            width, height = im.size
        cls, ref = yolo_to_xyxy(label_path.read_text(encoding="utf-8").split(), width, height)
        try:
            (x1, y1, x2, y2), _, _, fallback = auto_bbox(image_path)
            pred = (float(x1), float(y1), float(x2), float(y2))
            score = round(iou_xyxy(pred, ref), 4)
            error = ""
        except Exception as exc:  # 自动框失败按 IoU=0 计入
            pred = None
            fallback = False
            score = 0.0
            error = str(exc)
        results.append(
            {
                "split": r["split"],
                "image": r["image"],
                "name": Path(r["image"]).name,
                "class_id": cls,
                "class_name": CLASS_NAMES[cls],
                "iou": score,
                "fallback": bool(fallback),
                "error": error,
                "ref_xyxy": [round(v, 1) for v in ref],
                "pred_xyxy": [round(v, 1) for v in pred] if pred else None,
            }
        )

    all_iou = [x["iou"] for x in results]
    by_class = defaultdict(list)
    for x in results:
        by_class[x["class_name"]].append(x["iou"])
    ok = [x for x in results if x["iou"] >= args.iou_thr]
    failed = sorted([x for x in results if x["iou"] < args.iou_thr], key=lambda x: x["iou"])

    summary = {
        "total": len(results),
        "iou_threshold": args.iou_thr,
        "overall": summarize(all_iou),
        "ge_0_5": sum(v >= 0.5 for v in all_iou),
        "ge_0_7": sum(v >= 0.7 for v in all_iou),
        "ge_0_8": sum(v >= 0.8 for v in all_iou),
        "fallback_count": sum(1 for x in results if x["fallback"]),
        "error_count": sum(1 for x in results if x["error"]),
        "by_class": {k: summarize(v) for k, v in by_class.items()},
    }

    report_dir = Path(args.report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / "autobox_validation.json").write_text(
        json.dumps({"summary": summary, "results": results}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # 失败样例 + 命中样例拼图（每格 240px，红=人工参照，绿=自动框）
    picks = failed[:8]
    picks += [x for x in results if x["iou"] >= 0.8][:4]
    picks = picks[:12]
    if picks:
        cell = 240
        cols = 4
        rows_n = (len(picks) + cols - 1) // cols
        sheet = Image.new("RGB", (cell * cols, cell * rows_n), (245, 245, 245))
        for i, item in enumerate(picks):
            img = Image.open(dataset / item["image"]).convert("RGB")
            iw, ih = img.size
            img = img.resize((cell, cell))
            d = ImageDraw.Draw(img)
            sx, sy = cell / iw, cell / ih
            rx1, ry1, rx2, ry2 = item["ref_xyxy"]
            d.rectangle([rx1 * sx, ry1 * sy, rx2 * sx, ry2 * sy], outline=(255, 0, 0), width=3)
            if item["pred_xyxy"]:
                px1, py1, px2, py2 = item["pred_xyxy"]
                d.rectangle([px1 * sx, py1 * sy, px2 * sx, py2 * sy], outline=(0, 200, 0), width=3)
            d.rectangle([0, 0, cell, 18], fill=(0, 0, 0))
            d.text((3, 3), "%s IoU=%.2f" % (item["name"], item["iou"]), fill=(255, 255, 0))
            sheet.paste(img, ((i % cols) * cell, (i // cols) * cell))
        sheet.save(report_dir / "自动框验证_样例.jpg", quality=90)

    lines = [
        "# 自动框算法验证报告（原 104 张人工标注参照）",
        "",
        "验证对象：`tools/expand_banana_dataset.py` 的 `auto_bbox()`（Lab 颜色分割 + 背景色差兜底）。",
        "参照真值：原 104 张自采图当前人工复核后的标注框；IoU 为框级交并比（类别不参与）。",
        "",
        "## 总体结果",
        "",
        "| 指标 | 数值 |",
        "|---|---|",
        "| 验证图片数 | %d |" % summary["total"],
        "| IoU 均值 | %.4f |" % summary["overall"]["mean"],
        "| IoU 中位数 | %.4f |" % summary["overall"]["median"],
        "| IoU >= 0.70 | %d / %d (%.1f%%) |" % (summary["ge_0_7"], summary["total"], 100 * summary["ge_0_7"] / summary["total"]),
        "| IoU >= 0.50 | %d / %d (%.1f%%) |" % (summary["ge_0_5"], summary["total"], 100 * summary["ge_0_5"] / summary["total"]),
        "| 走背景色差兜底 | %d 张 |" % summary["fallback_count"],
        "| 自动框异常 | %d 张 |" % summary["error_count"],
        "",
        "## 分类别",
        "",
        "| 类别 | 张数 | IoU 均值 | IoU 中位数 | IoU >= 0.70 |",
        "|---|---|---|---|---|",
    ]
    for cname in ("unripe", "ripe", "overripe", "rotten"):
        s = summary["by_class"].get(cname)
        if not s:
            continue
        n_ok = sum(1 for v in by_class[cname] if v >= 0.7)
        lines.append("| %s | %d | %.4f | %.4f | %d |" % (cname, s["n"], s["mean"], s["median"], n_ok))
    lines += [
        "",
        "## 低 IoU 样例（IoU < %.2f，最多列 12 条）" % args.iou_thr,
        "",
        "| 图片 | 类别 | IoU | 说明 |",
        "|---|---|---|---|",
    ]
    for x in failed[:12]:
        lines.append("| %s | %s | %.3f | %s |" % (x["name"], x["class_name"], x["iou"], x["error"] or ("走兜底" if x["fallback"] else "Lab 分割")))
    lines += [
        "",
        "## 结论与适用边界",
        "",
        "- 自动框算法是为白底、单根香蕉的公开检测集（BananaImageBD）设计的；原 104 张自采图包含紫色背景、逆光、贴边特写和较暗场景，分布差异大，本报告用于量化其跨背景泛化边界。",
        "- 公开集 819 张已逐张生成框并做面积分布/叠加图抽查；本验证说明该自动框不能直接当作复杂背景下的通用标注器，换数据源时需要重新标定或人工复核。",
        "- 红框=人工参照，绿框=自动框；失败样例拼图见 `项目文档/自动框验证_样例.jpg`。",
    ]
    (report_dir / "自动框验证报告.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("总体:", json.dumps(summary["overall"], ensure_ascii=False))
    print("IoU>=0.7: %d/%d, >=0.5: %d/%d, 兜底: %d, 异常: %d" % (
        summary["ge_0_7"], summary["total"], summary["ge_0_5"], summary["total"],
        summary["fallback_count"], summary["error_count"]))
    for cname in ("unripe", "ripe", "overripe", "rotten"):
        s = summary["by_class"].get(cname)
        if s:
            print(" ", cname, s)
    print("低 IoU 前 10:")
    for x in failed[:10]:
        print(" ", x["name"], x["class_name"], x["iou"], "fallback" if x["fallback"] else "", x["error"])
    print("报告:", report_dir / "自动框验证报告.md")


if __name__ == "__main__":
    main()