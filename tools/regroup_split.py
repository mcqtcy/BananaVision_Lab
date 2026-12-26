# -*- coding: utf-8 -*-
"""近重复 + 水平镜像分组重划：把缩略图几乎相同或互为水平镜像的图片放进同一个 split。
 
背景：公开集 BananaImageBD 里有连拍/同果不同照片，MD5 不同但内容几乎一样；
原随机分层划分把它们拆到了 train 和 test/valid。近重复审计只看 32×32 MAD，对水平翻转不敏感，
所以另用 64×64 RGB 原图与水平翻转图的 MAD <= mirror_threshold 找镜像对；两类边一起做并查集分组，
跨 split 的整组收回 train，再从 train 的「单例图」里按类别随机补到 valid/test，
保持原 737/93/93 的划分与逐类数量不变。

用法：
    python tools/regroup_split.py            # 近重复阈值 3.0 + 水平镜像阈值 3.2
    python tools/regroup_split.py --dry-run  # 只看会怎么动，不移动文件
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import shutil
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from PIL import Image

PROJECT = Path(__file__).resolve().parent.parent
SPLITS = ("train", "valid", "test")
CLASS_NAMES = {0: "unripe", 1: "ripe", 2: "overripe", 3: "rotten"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default=str(PROJECT / "Banana_Ripeness" / "dataset"))
    ap.add_argument("--manifest", default=str(PROJECT / "Banana_Ripeness" / "dataset_manifest.csv"))
    ap.add_argument("--threshold", type=float, default=3.0)
    ap.add_argument("--mirror-threshold", type=float, default=3.2)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    dataset = Path(args.dataset)
    manifest_path = Path(args.manifest)
    with manifest_path.open(encoding="utf-8-sig") as f:
        fieldnames = f.readline().strip().split(",")
        f.seek(0)
        rows = list(csv.DictReader(f))
    for r in rows:
        r["class_id"] = int(r["class_id"])

    # 1) 32x32 缩略图
    thumbs = []
    for r in rows:
        with Image.open(dataset / r["image"]) as im:
            thumbs.append(np.asarray(im.convert("RGB").resize((32, 32), Image.BILINEAR), dtype=np.float32).reshape(-1))
    X = np.stack(thumbs)
    n = len(rows)

    # 2) 并查集：MAD <= threshold 连边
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

    edge_count = 0
    for i in range(n):
        diff = np.abs(X[i + 1:] - X[i]).mean(axis=1)
        for off in np.where(diff <= args.threshold)[0]:
            union(i, i + 1 + int(off))
            edge_count += 1

    # 2b) 水平镜像边：64×64 RGB 原图与水平翻转图的 MAD <= mirror_threshold
    thumbs64 = []
    for r in rows:
        with Image.open(dataset / r["image"]) as im:
            thumbs64.append(np.asarray(im.convert("RGB").resize((64, 64), Image.BILINEAR), dtype=np.float32).reshape(-1))
    X64 = np.stack(thumbs64)
    F64 = np.stack([x.reshape(64, 64, 3)[:, ::-1, :].reshape(-1) for x in X64])
    mirror_edges = 0
    mirror_pair_list = []
    for i in range(n):
        diff = np.abs(X64[i + 1:] - F64[i]).mean(axis=1)
        for off in np.where(diff <= args.mirror_threshold)[0]:
            j = i + 1 + int(off)
            union(i, j)
            mirror_edges += 1
            mirror_pair_list.append((i, j))

    comps = defaultdict(list)
    for i in range(n):
        comps[find(i)].append(i)
    multi = [sorted(g) for g in comps.values() if len(g) > 1]
    group_of = {}
    for gi, g in enumerate(multi):
        for idx in g:
            group_of[idx] = gi

    # 3) 近重复组：跨 split 的整组归 train；同 split 的保持不动
    old_split = [r["split"] for r in rows]
    old_counts = {sp: Counter(rows[i]["class_id"] for i in range(n) if old_split[i] == sp) for sp in SPLITS}
    targets = {sp: dict(old_counts[sp]) for sp in SPLITS}
    new_split = list(old_split)
    for g in multi:
        splits_in_group = {old_split[i] for i in g}
        if len(splits_in_group) > 1:
            dest = "train" if "train" in splits_in_group else Counter(old_split[i] for i in g).most_common(1)[0][0]
            for i in g:
                new_split[i] = dest

    # 4) 保持每个 split/class 数量不变：从 train 的单例里随机移到缺额的 valid/test
    rng = random.Random(args.seed)
    moved = []
    for sp in ("valid", "test"):
        for cls in sorted(CLASS_NAMES):
            cur = sum(1 for i in range(n) if new_split[i] == sp and rows[i]["class_id"] == cls)
            need = targets[sp].get(cls, 0) - cur
            if need <= 0:
                continue
            cands = [
                i for i in range(n)
                if new_split[i] == "train" and rows[i]["class_id"] == cls and i not in group_of
            ]
            rng.shuffle(cands)
            if len(cands) < need:
                raise RuntimeError(f"{sp}/{CLASS_NAMES[cls]} 需要 {need} 张，但 train 单例只有 {len(cands)} 张")
            for i in cands[:need]:
                moved.append((i, sp))
                new_split[i] = sp

    # 5) 校验：无任何近重复/镜像组跨 split；每个 split/class 数量与原来一致
    for gi, g in enumerate(multi):
        assert len({new_split[i] for i in g}) == 1, f"分组 {gi} 仍跨 split"
    for sp in SPLITS:
        for cls in CLASS_NAMES:
            got = sum(1 for i in range(n) if new_split[i] == sp and rows[i]["class_id"] == cls)
            assert got == targets[sp].get(cls, 0), (sp, cls, got, targets[sp].get(cls, 0))

    changes = []
    for i, (r, old, new) in enumerate(zip(rows, old_split, new_split)):
        if old != new:
            changes.append({
                "image": r["image"].split("/")[-1],
                "class_name": r["class_name"],
                "from": old,
                "to": new,
                "reason": "近重复/水平镜像组统一" if i in group_of else "补齐 valid/test 类别数量",
                "group": group_of.get(i),
            })
    for i, sp in moved:
        assert new_split[i] == sp

    print(f"图片 {n} 张 | 近重复阈值 MAD<={args.threshold} | 水平镜像阈值 MAD<={args.mirror_threshold}（{mirror_edges} 对） | 分组 {len(multi)} 组 / {sum(len(g) for g in multi)} 张 | 跨 split 变动 {len(changes)} 张")
    for g in multi:
        tag = "跨split" if len({old_split[i] for i in g}) > 1 else "同split"
        print(" ", tag, [f"{rows[i]['image'].split('/')[-1]}({old_split[i]})" for i in g])
    print("变动:")
    for c in changes:
        print(f"  {c['image']}: {c['from']} -> {c['to']} ({c['reason']})")

    if args.dry_run:
        return

    # 6) 移动图片与标签，更新 manifest
    for i, (r, old, new) in enumerate(zip(rows, old_split, new_split)):
        if old == new:
            continue
        filename = Path(r["image"]).name
        old_img = dataset / old / "images" / filename
        new_img = dataset / new / "images" / filename
        old_lab = dataset / old / "labels" / f"{Path(filename).stem}.txt"
        new_lab = dataset / new / "labels" / f"{Path(filename).stem}.txt"
        if new_img.exists() or new_lab.exists():
            raise FileExistsError(f"目标已存在: {new_img} / {new_lab}")
        shutil.move(str(old_img), str(new_img))
        shutil.move(str(old_lab), str(new_lab))
        r["split"] = new
        r["image"] = f"{new}/images/{filename}"
        r["label"] = f"{new}/labels/{new_lab.name}"

    with manifest_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    log_path = PROJECT / "项目文档" / "近重复分组变更.json"
    log_path.write_text(json.dumps({
        "threshold": args.threshold,
        "mirror_threshold": args.mirror_threshold,
        "mirror_pairs": mirror_edges,
        "groups": len(multi),
        "changes": changes,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    for sp in SPLITS:
        counter = Counter(r["class_name"] for r in rows if r["split"] == sp)
        print(f"  {sp}: total={sum(counter.values())} " + " ".join(f"{CLASS_NAMES[c]}={counter[CLASS_NAMES[c]]}" for c in sorted(CLASS_NAMES)))
    print("manifest 已更新:", manifest_path)
    print("变更记录:", log_path)


if __name__ == "__main__":
    main()