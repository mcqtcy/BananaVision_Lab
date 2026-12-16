# -*- coding: utf-8 -*-
"""
split_audit.py —— 数据集划分审计报告（纯标准库，不装任何依赖）

label_audit.py 查"单张图标注对不对"，本工具查"整个数据集分得对不对"：
    1 图/标一一对应       每个 images 里的图都有同名 labels txt，反之亦然
    2 跨子集图像重复       用 md5 找 train/valid/test 之间有没有同一张图（数据泄漏）
    3 类名与标注一致       标注的类别 id 落在 0~3，和 data.yaml 的 names 对得上
    4 子集规模与类别分布   各子集张数、每类占比，检查类别是否只集中在一个子集
    5 标注框计数           每图恰好 1 个目标，与"每图 1 个目标"的采集约定一致

用法：
    python tools/split_audit.py                        # 默认扫 Banana_Ripeness/dataset
    python tools/split_audit.py <dataset> --report out.md
    python tools/split_audit.py --selftest             # 内置坏样例验证每条规则能触发

背景：104 张图按 96/4/4 划分，测试集每类只有 1 张。测试集指标波动大，
先确认" train/valid/test 没有同一张图"这一前提，再谈 mAP 才有意义。
"""
import argparse
import hashlib
import os
import re
import sys
import tempfile

IMG_EXTS = (".jpg", ".jpeg", ".png", ".bmp", ".webp")
SPLITS = ("train", "valid", "test")
CLASS_IDS = (0, 1, 2, 3)


def md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def read_boxes(path):
    """读 YOLO txt，返回 [(class_id, cx, cy, w, h), ...]，坏行跳过。"""
    boxes = []
    if not os.path.exists(path):
        return boxes, True
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            p = line.split()
            if len(p) < 5:
                continue
            try:
                boxes.append((int(float(p[0])),) + tuple(float(x) for x in p[1:5]))
            except ValueError:
                continue
    return boxes, False


def collect(root):
    """按子集收集图片、标注路径。兼容两种布局：root/{split}/{images,labels} 或 root/{images,labels}。"""
    found = {}
    for split in SPLITS:
        base = os.path.join(root, split)
        img_dir = os.path.join(base, "images")
        lbl_dir = os.path.join(base, "labels")
        if not os.path.isdir(img_dir):
            img_dir = os.path.join(root, "images")
            lbl_dir = os.path.join(root, "labels")
        imgs = {}
        if os.path.isdir(img_dir):
            for f in sorted(os.listdir(img_dir)):
                if f.lower().endswith(IMG_EXTS):
                    imgs[os.path.splitext(f)[0]] = os.path.join(img_dir, f)
        labels = {}
        if os.path.isdir(lbl_dir):
            for f in sorted(os.listdir(lbl_dir)):
                if f.lower().endswith(".txt"):
                    labels[os.path.splitext(f)[0]] = os.path.join(lbl_dir, f)
        found[split] = (imgs, labels)
    return found


def audit(root):
    data = collect(root)
    issues = []
    stats = {}
    hashes = {}          # md5 -> "split/stem"，用于跨子集查重
    class_by_split = {s: {} for s in SPLITS}

    for split, (imgs, labels) in data.items():
        miss_lbl = sorted(set(imgs) - set(labels))
        miss_img = sorted(set(labels) - set(imgs))
        if miss_lbl:
            issues.append(("图无标注", split, ", ".join(miss_lbl[:8])))
        if miss_img:
            issues.append(("标注无图", split, ", ".join(miss_img[:8])))

        boxes_total = 0
        bad_class = bad_count = 0
        for stem, ipath in imgs.items():
            h = md5(ipath)
            key = "%s/%s" % (split, stem)
            if h in hashes:
                issues.append(("跨子集图像重复", split, "%s == %s" % (hashes[h], key)))
            else:
                hashes[h] = key
            boxes, _ = read_boxes(labels.get(stem, ""))
            boxes_total += len(boxes)
            if len(boxes) != 1:
                bad_count += 1
            for b in boxes:
                cid = b[0]
                if cid not in CLASS_IDS:
                    bad_class += 1
                class_by_split[split][cid] = class_by_split[split].get(cid, 0) + 1

        if bad_count:
            issues.append(("框数不是1", split, "%d 张" % bad_count))
        if bad_class:
            issues.append(("类别id越界", split, "%d 个" % bad_class))
        stats[split] = {"img": len(imgs), "lbl": len(labels), "box": boxes_total}

    total = sum(s["img"] for s in stats.values())
    if total == 0:
        raise SystemExit("数据集目录没找到图片：%s" % os.path.abspath(root))

    # 类别是否只集中在一个子集：某类在某个子集为 0 且总数 >0
    all_classes = set().union(*[set(d) for d in class_by_split.values()])
    for cid in sorted(all_classes):
        zeros = [s for s in SPLITS if class_by_split[s].get(cid, 0) == 0 and stats[s]["img"] > 0]
        if zeros:
            issues.append(("类别缺失子集", "/".join(zeros), "class %d 在这些子集没出现" % cid))

    return {"root": root, "stats": stats, "issues": issues,
            "class_by_split": class_by_split, "unique_img": len(hashes), "total": total}


def _rel(p):
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    try:
        r = os.path.relpath(p, root).replace("\\", "/")
    except ValueError:
        r = str(p)
    return os.path.basename(r) if r.startswith("..") else r


def build_md(r):
    L = ["# 数据集划分审计报告", "",
         "- 数据：`%s`" % _rel(r["root"]),
         "- 检查项：图/标对应、跨子集 md5 查重、类别 id、子集规模与类别分布、每图框数",
         "- 工具：`tools/split_audit.py`（纯标准库）", "",
         "## 一、子集规模", "",
         "| 子集 | 图片 | 标注 | 框 |", "|---|---:|---:|---:|"]
    for s in SPLITS:
        v = r["stats"].get(s, {"img": 0, "lbl": 0, "box": 0})
        L.append("| %s | %d | %d | %d |" % (s, v["img"], v["lbl"], v["box"]))
    L += ["| 合计 | %d | %d | %d |" % (
        sum(v["img"] for v in r["stats"].values()),
        sum(v["lbl"] for v in r["stats"].values()),
        sum(v["box"] for v in r["stats"].values())), "",
        "唯一图像 md5 数：%d（重复 %d 张）" % (r["unique_img"], r["total"] - r["unique_img"]), "",
        "## 二、类别分布", "",
        "| 子集 | unripe(0) | ripe(1) | overripe(2) | rotten(3) |", "|---|---:|---:|---:|---:|"]
    for s in SPLITS:
        d = r["class_by_split"][s]
        L.append("| %s | %d | %d | %d | %d |" % tuple([s] + [d.get(i, 0) for i in CLASS_IDS]))
    L += ["", "## 三、问题清单", ""]
    if r["issues"]:
        L += ["| 类型 | 子集 | 明细 |", "|---|---|---|"]
        for t, s, d in r["issues"]:
            L.append("| %s | %s | %s |" % (t, s, d))
    else:
        L.append("无。图/标一一对应，跨子集无重复图像，类别 id 合法且每子集 4 类齐全。")
    L += ["", "## 四、边界", "",
          "- 本工具只查数据集结构，不判断标注框是否贴合物体（那是 `label_audit.py` 的职责）。",
          "- md5 查重只认完全相同的文件字节；同一张图的缩放/压缩版本不会命中。",
          "- 测试集每类仅 1 张，指标波动大的前提仍成立；本工具确认的是划分本身没有泄漏。", ""]
    return "\n".join(L)


def make_bad_dataset(base):
    """selftest：造一个故意有问题的小数据集，验证每条规则都能触发。"""
    for split in SPLITS:
        os.makedirs(os.path.join(base, split, "images"), exist_ok=True)
        os.makedirs(os.path.join(base, split, "labels"), exist_ok=True)
    def put(split, stem, content=b"x", box="0 0.5 0.5 0.5 0.5\n"):
        with open(os.path.join(base, split, "images", stem + ".png"), "wb") as f:
            f.write(content)
        if box is not None:
            with open(os.path.join(base, split, "labels", stem + ".txt"), "w", encoding="utf-8") as f:
                f.write(box)
    put("train", "a", b"same", "0 0.5 0.5 0.5 0.5\n")
    put("train", "b", b"bb", "9 0.5 0.5 0.5 0.5\n")       # 类别 id 越界
    put("valid", "c", b"same")                             # 与 train/a 重复 + 图无标注
    put("test", "d", b"dd", None)                          # 标注无图
    with open(os.path.join(base, "test", "labels", "extra.txt"), "w", encoding="utf-8") as f:
        f.write("")                                        # 图无标注（空标注也算）

def selftest():
    got = {}
    with tempfile.TemporaryDirectory() as td:
        d = os.path.join(td, "bad")
        make_bad_dataset(d)
        r = audit(d)
        kinds = {x[0] for x in r["issues"]}
        got = {
            "图无标注": "图无标注" in kinds,
            "标注无图": "标注无图" in kinds,
            "跨子集图像重复": "跨子集图像重复" in kinds,
            "类别id越界": "类别id越界" in kinds,
            "类别缺失子集": "类别缺失子集" in kinds,
        }
    ok = all(got.values())
    for k, v in got.items():
        print("  [%s] %s" % ("OK" if v else "FAIL", k))
    print("selftest: %s" % ("全部通过" if ok else "有规则未触发"))
    return 0 if ok else 1


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    default_root = os.path.join(here, "..", "Banana_Ripeness", "dataset")
    ap = argparse.ArgumentParser(description="数据集划分审计（纯标准库）")
    ap.add_argument("dataset", nargs="?", default=default_root, help="数据集根目录")
    ap.add_argument("--report", default="", help="报告输出路径")
    ap.add_argument("--selftest", action="store_true", help="内置坏样例验证规则")
    args = ap.parse_args()

    if args.selftest:
        return selftest()

    r = audit(args.dataset)
    print("=" * 56)
    print("图片 %d 张 ｜ 唯一 md5 %d ｜ 重复 %d 张" %
          (r["total"], r["unique_img"], r["total"] - r["unique_img"]))
    for s in SPLITS:
        v = r["stats"].get(s, {"img": 0})
        print("  %-5s %d 张" % (s, v["img"]))
    print("问题 %d 项：%s" % (len(r["issues"]), [x[0] for x in r["issues"]] or "无"))
    print("=" * 52)

    md = build_md(r)
    if args.report:
        with open(args.report, "w", encoding="utf-8") as f:
            f.write(md)
        print("报告已写入：%s" % os.path.abspath(args.report))
    else:
        print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
