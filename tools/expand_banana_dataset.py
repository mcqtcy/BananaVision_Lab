"""合并自采 104 张与 Mendeley BananaImageBD 公开检测集 819 张，生成四类 YOLO 数据集。

公开数据：Ferdaus et al. 2024, BananaImageBD, DOI 10.17632/ptfscwtnyz.2, CC BY 4.0。
目录: Green/Semi-ripe -> unripe(0), Ripe -> ripe(1), Overripe -> overripe(2)。
公开图片只有文件夹级类别，没有 bbox，本脚本用 Lab 颜色分割 + 背景色差兜底自动生成单框。
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import shutil
from collections import Counter, defaultdict
from pathlib import Path

import cv2
import numpy as np

CLASS_NAMES = {0: "unripe", 1: "ripe", 2: "overripe", 3: "rotten"}
PUBLIC_MAP = {
    "Green": (0, "pub_green"),
    "Semi-ripe": (0, "pub_semi"),
    "Ripe": (1, "pub_ripe"),
    "Overripe": (2, "pub_overripe"),
}
SPLITS = ("train", "valid", "test")
SEED = 42


def md5_of(path: Path) -> str:
    return hashlib.md5(path.read_bytes()).hexdigest()


def components_bbox(mask: np.ndarray, width: int, height: int):
    kernel_open = np.ones((3, 3), np.uint8)
    kernel_close = np.ones((9, 9), np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel_open)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel_close)
    count, _, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    if count <= 1:
        return None
    comps = [
        (int(stats[i, 4]), int(stats[i, 0]), int(stats[i, 1]), int(stats[i, 2]), int(stats[i, 3]))
        for i in range(1, count)
    ]
    largest = max(c[0] for c in comps)
    keep = []
    for area, x, y, w, h in comps:
        if area < max(60, 0.04 * largest):
            continue
        if w > 0.97 * width and h > 0.97 * height and area > 0.5 * width * height:
            continue
        touches = x <= 1 or y <= 1 or x + w >= width - 1 or y + h >= height - 1
        if touches and area > 0.5 * width * height:
            continue
        keep.append((x, y, x + w, y + h))
    if not keep:
        return None
    return (
        min(k[0] for k in keep),
        min(k[1] for k in keep),
        max(k[2] for k in keep),
        max(k[3] for k in keep),
    )


def read_image(path: Path):
    """读取图片，兼容 Windows 下含中文的绝对路径（cv2.imread 对非 ASCII 路径会返回 None）。"""
    data = np.fromfile(str(path), dtype=np.uint8)
    return cv2.imdecode(data, cv2.IMREAD_COLOR)


def auto_bbox(image_path: Path):
    img = read_image(image_path)
    if img is None:
        raise ValueError(f"无法读取图片: {image_path}")
    height, width = img.shape[:2]
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB).astype(np.float32)
    lightness = lab[:, :, 0]
    a = lab[:, :, 1] - 128
    b = lab[:, :, 2] - 128
    chroma = np.sqrt(a * a + b * b)
    mask = ((chroma > 13) | (lightness < 115)).astype(np.uint8) * 255
    box = components_bbox(mask, width, height)
    fallback = False
    if box is None:
        border = np.concatenate(
            [
                lab[:3].reshape(-1, 3),
                lab[-3:].reshape(-1, 3),
                lab[:, :3].reshape(-1, 3),
                lab[:, -3:].reshape(-1, 3),
            ],
            axis=0,
        )
        bg = np.median(border, axis=0)
        delta = np.sqrt(((lab - bg) ** 2).sum(axis=2))
        mask = (delta > 18).astype(np.uint8) * 255
        box = components_bbox(mask, width, height)
        fallback = True
    if box is None:
        raise ValueError(f"自动框失败: {image_path}")
    return box, width, height, fallback


def box_to_yolo(cls: int, box, width: int, height: int) -> str:
    x1, y1, x2, y2 = box
    cx = ((x1 + x2) / 2) / width
    cy = ((y1 + y2) / 2) / height
    bw = (x2 - x1) / width
    bh = (y2 - y1) / height
    return f"{cls} {cx:.6f} {cy:.6f} {bw:.6f} {bh:.6f}"


def collect_original(original_root: Path, seen: dict):
    items = []
    for split in SPLITS:
        image_dir = original_root / split / "images"
        if not image_dir.exists():
            continue
        for image_path in sorted(image_dir.iterdir()):
            if image_path.suffix.lower() not in {".png", ".jpg", ".jpeg"}:
                continue
            digest = md5_of(image_path)
            if digest in seen:
                continue
            label_path = original_root / split / "labels" / f"{image_path.stem}.txt"
            if not label_path.exists():
                continue
            lines = [x.strip() for x in label_path.read_text(encoding="utf-8").splitlines() if x.strip()]
            if not lines:
                continue
            cls = int(lines[0].split()[0])
            seen[digest] = image_path
            items.append(
                {
                    "cls": cls,
                    "source": "original_104",
                    "source_class": CLASS_NAMES[cls],
                    "image": image_path,
                    "ext": image_path.suffix.lower(),
                    "label_lines": lines,
                    "auto_fallback": "",
                    "original_split": split,
                }
            )
    return items


def collect_public(public_root: Path, seen: dict):
    items = []
    skipped = []
    for folder, (cls, prefix) in PUBLIC_MAP.items():
        folder_path = public_root / folder
        image_files = sorted(
            p for p in folder_path.iterdir() if p.suffix.lower() in {".jpg", ".jpeg"}
        )
        for index, image_path in enumerate(image_files, start=1):
            digest = md5_of(image_path)
            if digest in seen:
                skipped.append((str(image_path), str(seen[digest])))
                continue
            seen[digest] = image_path
            box, width, height, fallback = auto_bbox(image_path)
            items.append(
                {
                    "cls": cls,
                    "source": "mendeley_bananaImageBD",
                    "source_class": folder,
                    "image": image_path,
                    "ext": ".jpg",
                    "label_lines": [box_to_yolo(cls, box, width, height)],
                    "auto_fallback": "yes" if fallback else "no",
                    "new_name": f"{prefix}_{index:03d}.jpg",
                    "box": box,
                }
            )
    return items, skipped


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-root", required=True)
    parser.add_argument("--public-root", required=True)
    parser.add_argument("--output-root", required=True)
    parser.add_argument("--manifest", required=True)
    args = parser.parse_args()

    original_root = Path(args.original_root)
    public_root = Path(args.public_root)
    output_root = Path(args.output_root)

    seen = {}
    original_items = collect_original(original_root, seen)
    public_items, skipped = collect_public(public_root, seen)
    all_items = original_items + public_items
    print(f"original={len(original_items)} public={len(public_items)} skipped_dup={len(skipped)} total={len(all_items)}")

    rng = random.Random(SEED)
    by_cls = defaultdict(list)
    for item in all_items:
        by_cls[item["cls"]].append(item)

    split_items = {split: [] for split in SPLITS}
    for cls in sorted(CLASS_NAMES):
        group = by_cls[cls]
        rng.shuffle(group)
        valid_n = max(1, round(len(group) * 0.1))
        test_n = max(1, round(len(group) * 0.1))
        split_items["valid"].extend(group[:valid_n])
        split_items["test"].extend(group[valid_n : valid_n + test_n])
        split_items["train"].extend(group[valid_n + test_n :])

    if output_root.exists():
        for path in sorted(output_root.rglob("*"), key=lambda p: len(p.parts), reverse=True):
            if path.is_file():
                path.unlink()
            elif path.is_dir():
                path.rmdir()
        output_root.rmdir()
    for split in SPLITS:
        (output_root / split / "images").mkdir(parents=True)
        (output_root / split / "labels").mkdir(parents=True)

    rows = []
    for split in SPLITS:
        for index, item in enumerate(sorted(split_items[split], key=lambda x: (x["cls"], x["image"].name))):
            if "new_name" in item:
                filename = item["new_name"]
            else:
                filename = item["image"].name
            target_image = output_root / split / "images" / filename
            target_label = output_root / split / "labels" / f"{Path(filename).stem}.txt"
            if target_image.exists():
                raise ValueError(f"文件名冲突: {target_image}")
            shutil.copy2(item["image"], target_image)
            target_label.write_text("\n".join(item["label_lines"]) + "\n", encoding="utf-8")
            rows.append(
                {
                    "split": split,
                    "image": f"{split}/images/{filename}",
                    "label": f"{split}/labels/{target_label.name}",
                    "class_id": item["cls"],
                    "class_name": CLASS_NAMES[item["cls"]],
                    "source": item["source"],
                    "source_class": item["source_class"],
                    "source_file": item["image"].name,
                    "md5": md5_of(item["image"]),
                    "auto_fallback": item["auto_fallback"],
                }
            )

    manifest_path = Path(args.manifest)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    with manifest_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    print("split/class counts:")
    for split in SPLITS:
        counter = Counter(r["class_name"] for r in rows if r["split"] == split)
        print(f"  {split}: total={sum(counter.values())} " + " ".join(f"{CLASS_NAMES[c]}={counter[CLASS_NAMES[c]]}" for c in sorted(CLASS_NAMES)))
    print("source counts:", Counter(r["source"] for r in rows))
    print(f"manifest: {manifest_path}")


if __name__ == "__main__":
    main()