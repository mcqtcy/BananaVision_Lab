# -*- coding: utf-8 -*-
"""水平镜像审计：用 64×64 RGB 缩略图与水平翻转图的 MAD，查精确镜像对是否跨 split。

背景：近重复审计（32×32 MAD）对水平翻转不敏感，公开集 BananaImageBD 里有
原图与水平翻转图成对出现的情况；如果一对镜像图分别落在 train 和 test/valid，
测试集会出现同源泄漏。这里把每张图与所有图的水平翻转图按 MAD <= threshold 配对，
再用并查集分组，输出跨 split 的对、涉及图片和报告。

用法：
    python tools/mirror_audit.py
    python tools/mirror_audit.py --threshold 3.2 --out-dir 项目文档
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from datetime import date
from pathlib import Path

import numpy as np
from PIL import Image

PROJECT = Path(__file__).resolve().parent.parent
SPLITS = ("train", "valid", "test")


def load_rows(manifest_path: Path):
    with manifest_path.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default=str(PROJECT / "Banana_Ripeness" / "dataset"))
    ap.add_argument("--manifest", default=str(PROJECT / "Banana_Ripeness" / "dataset_manifest.csv"))
    ap.add_argument("--threshold", type=float, default=3.2)
    ap.add_argument("--out-dir", default=str(PROJECT / "项目文档"))
    args = ap.parse_args()

    dataset = Path(args.dataset)
    rows = load_rows(Path(args.manifest))
    n = len(rows)

    arrs = []
    for r in rows:
        with Image.open(dataset / r["image"]) as im:
            arrs.append(np.asarray(
                im.convert("RGB").resize((64, 64), Image.BILINEAR), dtype=np.float32
            ).reshape(-1))
    X = np.stack(arrs)
    FX = np.stack([x.reshape(64, 64, 3)[:, ::-1, :].reshape(-1) for x in X])

    pairs = []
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

    for i in range(n):
        d = np.abs(X[i + 1:] - FX[i]).mean(axis=1)
        for off in np.where(d <= args.threshold)[0]:
            j = i + 1 + int(off)
            pairs.append((i, j, float(d[off])))
            union(i, j)

    comps = defaultdict(list)
    for i in range(n):
        comps[find(i)].append(i)
    groups = [sorted(g) for g in comps.values() if len(g) > 1]
    cross_pairs = [(i, j, d) for i, j, d in pairs if rows[i]["split"] != rows[j]["split"]]
    cross_groups = [g for g in groups if len({rows[i]["split"] for i in g}) > 1]
    polluted = {}
    for sp in ("valid", "test"):
        polluted[sp] = sorted({
            rows[i]["image"].split("/")[-1]
            for g in cross_groups for i in g if rows[i]["split"] == sp
        })
    min_cross = min((d for _, _, d in cross_pairs), default=None)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_json = out_dir / "horizontal_mirror_audit.json"
    out_md = out_dir / "水平镜像审计报告.md"
    payload = {
        "date": date.today().isoformat(),
        "images": n,
        "method": "64x64 RGB + horizontal flip, MAD <= threshold, union-find groups",
        "threshold": args.threshold,
        "mirror_pairs": len(pairs),
        "mirror_groups": len(groups),
        "cross_split_pairs": len(cross_pairs),
        "cross_split_groups": len(cross_groups),
        "min_cross_mad": round(min_cross, 4) if min_cross is not None else None,
        "polluted": polluted,
        "cross_details": [
            {
                "a": rows[i]["image"], "a_split": rows[i]["split"],
                "b": rows[j]["image"], "b_split": rows[j]["split"],
                "mad": round(d, 4),
            }
            for i, j, d in sorted(cross_pairs, key=lambda t: t[2])
        ],
        "groups": [
            [{"image": rows[i]["image"], "split": rows[i]["split"]} for i in g]
            for g in groups
        ],
    }
    out_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    L = [
        "# 水平镜像审计报告",
        "",
        f"- 数据：`Banana_Ripeness/dataset`，{n} 张；manifest：`Banana_Ripeness/dataset_manifest.csv`",
        f"- 方法：64×64 RGB 原图与水平翻转图逐像素 MAD，阈值 {args.threshold}，并查集分组",
        f"- 水平镜像对：**{len(pairs)} 对**；镜像组：**{len(groups)} 组**",
        f"- 跨 split 镜像对：**{len(cross_pairs)} 对**；跨 split 镜像组：**{len(cross_groups)} 组**",
        f"- 跨 split 最小 MAD：`{min_cross:.3f}`" if min_cross is not None else "- 跨 split 最小 MAD：`-`",
        f"- 受污染图片：valid {len(polluted['valid'])} 张，test {len(polluted['test'])} 张",
        "",
        "## 跨 split 镜像对",
        "",
    ]
    if cross_pairs:
        L += ["| train/test 侧 A | A split | B | B split | MAD |", "|---|---|---|---|---:|"]
        for i, j, d in sorted(cross_pairs, key=lambda t: t[2]):
            L.append(f"| {rows[i]['image']} | {rows[i]['split']} | {rows[j]['image']} | {rows[j]['split']} | {d:.3f} |")
    else:
        L.append("无。所有水平镜像对都在同一个 split 内。")
    L += [
        "",
        "## 说明",
        "",
        "- 同一 split 内的镜像对不构成 train/test 泄漏；审计只把跨 split 对列为问题。",
        "- 该脚本只做审计和报告，不改数据；重划由 `tools/regroup_split.py` 完成（它同时合并近重复组与水平镜像组）。",
        "- 报告与 JSON 均由脚本生成，重跑可复现。",
    ]
    out_md.write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"图片 {n} 张 | 水平镜像对 {len(pairs)} 对 / {len(groups)} 组 | 跨 split 对 {len(cross_pairs)} 对 | 跨 split 组 {len(cross_groups)} 组")
    print("报告:", out_md)
    print("JSON:", out_json)


if __name__ == "__main__":
    main()