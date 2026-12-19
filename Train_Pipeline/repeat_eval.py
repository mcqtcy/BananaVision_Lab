# -*- coding: utf-8 -*-
"""5 折交叉验证 / 多次随机划分重复评估：把「测试集只有 4 张」的单次指标变成均值 ± 标准差。

需要带 torch + ultralytics 的 Python 环境（训练 5 个 YOLOv8n 模型，CPU 较慢，建议先用 --dry-run 看折分布）。
用法：
    python repeat_eval.py --dry-run                 # 只生成并打印 5 折划分，不训练
    python repeat_eval.py --folds 5 --epochs 30 --batch 4 --imgsz 640 --device cpu
    python repeat_eval.py --folds 5 --epochs 30 --seed 1   # 换随机种子再做一次重复实验

产物：output/repeat_eval_report.md / repeat_eval_report.json
说明：每个折都把 104 张（train96+valid4+test4 合并）按类别分层重新分 5 份，
4 份做 train、1 份做 val/test；每折训练完在留出的那一折上评估 mAP50 / mAP50-95。
"""
import argparse
import json
import os
import random
import shutil
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
ROOT = BASE_DIR.parent
DATASET = ROOT / "Banana_Ripeness" / "dataset"
DEFAULT_MODEL = ROOT / "Banana_Ripeness" / "yolov8n.pt"
OUT_DIR = BASE_DIR / "output" / "repeat_eval"
CLASS_NAMES = ["unripe", "ripe", "overripe", "rotten"]


def list_samples(dataset_dir):
    """收集 train/valid/test 三个子集全部图片，返回 [(相对路径, 类别id)]；标签缺失直接报错。"""
    dataset_dir = Path(dataset_dir)
    out = []
    for split in ("train", "valid", "test"):
        img_dir = dataset_dir / split / "images"
        lbl_dir = dataset_dir / split / "labels"
        if not img_dir.exists():
            continue
        for img in sorted(img_dir.iterdir()):
            if img.suffix.lower() not in (".jpg", ".jpeg", ".png", ".bmp"):
                continue
            lbl = lbl_dir / (img.stem + ".txt")
            if not lbl.exists():
                raise FileNotFoundError("缺少标签: %s" % lbl)
            lines = [x.strip() for x in lbl.read_text(encoding="utf-8").splitlines() if x.strip()]
            if not lines:
                raise ValueError("空标签: %s" % lbl)
            cls = int(lines[0].split()[0])
            out.append(("%s/images/%s" % (split, img.name), cls))
    if not out:
        raise ValueError("在 %s 下没找到任何图片" % dataset_dir)
    return out


def make_folds(samples, k=5, seed=0):
    """按类别分层做 k 折：每类内部用固定种子打乱后轮询发到各折，返回 [{"fold","test","train"}]。

    samples: [(相对路径, 类别id)]。test/train 里都装同一类元素（相对路径字符串）。
    """
    if k < 2:
        raise ValueError("k 至少为 2")
    if k > len(samples):
        raise ValueError("k 不能大于样本数")
    rng = random.Random(seed)
    by_cls = defaultdict(list)
    for path, cls in samples:
        by_cls[cls].append(path)
    buckets = [[] for _ in range(k)]
    for ci, cls in enumerate(sorted(by_cls)):
        names = sorted(by_cls[cls])
        rng.shuffle(names)
        offset = ci % k            # 余数分散到不同折，避免所有类多出的 1 张都堆进同一折
        for i, name in enumerate(names):
            buckets[(i + offset) % k].append(name)
    all_names = sorted(p for p, _ in samples)
    folds = []
    for i in range(k):
        test = sorted(buckets[i])
        test_set = set(test)
        folds.append({"fold": i + 1, "test": test,
                      "train": [n for n in all_names if n not in test_set]})
    return folds


def check_folds(folds, samples):
    """校验划分：互不重叠、并集为全集、每折 train+test 等于全集。返回 (ok, problems)。"""
    problems = []
    all_names = sorted(p for p, _ in samples)
    seen = []
    for f in folds:
        t, tr = set(f["test"]), set(f["train"])
        if t & tr:
            problems.append("fold %d train/test 有重叠 %d 个" % (f["fold"], len(t & tr)))
        if sorted(t | tr) != all_names:
            problems.append("fold %d 的 train∪test 不等于全集" % f["fold"])
        seen.extend(f["test"])
    if sorted(seen) != all_names:
        problems.append("各折 test 并集不等于全集（不是划分）")
    return (not problems), problems


def aggregate(values):
    """对若干折的指标做汇总：mean / pstdev / min / max（样本标准差口径用总体标准差，便于复现）。"""
    vals = [float(v) for v in values]
    if not vals:
        raise ValueError("没有可汇总的指标")
    return {"n": len(vals), "mean": round(statistics.fmean(vals), 4),
            "std": round(statistics.pstdev(vals), 4) if len(vals) > 1 else 0.0,
            "min": round(min(vals), 4), "max": round(max(vals), 4)}


def materialize_fold(dataset_dir, fold_dir, train_names, test_names, class_names=CLASS_NAMES):
    """把一折的 train/val 图片与标签复制到 fold_dir 下，并写 data.yaml。"""
    dataset_dir = Path(dataset_dir)
    fold_dir = Path(fold_dir)
    for split, names in (("train", train_names), ("val", test_names)):
        (fold_dir / split / "images").mkdir(parents=True, exist_ok=True)
        (fold_dir / split / "labels").mkdir(parents=True, exist_ok=True)
        for rel in names:
            src_img = dataset_dir / rel
            src_lbl = dataset_dir / (rel.replace("/images/", "/labels/").rsplit(".", 1)[0] + ".txt")
            shutil.copy2(src_img, fold_dir / split / "images" / src_img.name)
            shutil.copy2(src_lbl, fold_dir / split / "labels" / src_lbl.name)
    lines = ["path: %s" % fold_dir.as_posix(),
             "train: train/images", "val: val/images", "", "names:"]
    for i, n in enumerate(class_names):
        lines.append("  %d: %s" % (i, n))
    (fold_dir / "data.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return fold_dir / "data.yaml"


def train_one_fold(model_path, data_yaml, args, fold_no=1):
    """训练一折并返回留出集指标；torch/ultralytics 只在这里导入。"""
    from ultralytics import YOLO
    model = YOLO(str(model_path))
    model.train(data=str(data_yaml), epochs=args.epochs, imgsz=args.imgsz, batch=args.batch,
                device=args.device, seed=args.seed, verbose=False,
                project=str(OUT_DIR), name="fold%d_train" % fold_no, exist_ok=True)
    best = OUT_DIR / ("fold%d_train" % fold_no) / "weights" / "best.pt"
    if not best.exists():
        best = Path(model.trainer.save_dir) / "weights" / "best.pt"
    val = YOLO(str(best)).val(data=str(data_yaml), split="val", imgsz=args.imgsz,
                             batch=args.batch, device=args.device, verbose=False,
                             project=str(OUT_DIR), name="fold%d_val" % fold_no, exist_ok=True)
    try:
        best_rel = Path(best).resolve().relative_to(ROOT).as_posix()
    except ValueError:
        best_rel = str(best)
    return {"map50": float(val.box.map50), "map5095": float(val.box.map), "best_weights": best_rel}


def build_report(folds, results, header):
    p50 = aggregate([r["map50"] for r in results])
    p5095 = aggregate([r["map5095"] for r in results])
    lines = ["# %d 折重复评估报告" % len(folds), "",
             "> 每折：4 折训练、1 折留出评估；数据为 train+valid+test 合并后的全部图片按类别分层重分。", "",
             "| 参数 | 值 |", "|---|---|"]
    for k, v in header.items():
        lines.append("| %s | %s |" % (k, v))
    lines += ["", "| 折 | 留出张数 | mAP50 | mAP50-95 |", "|---|---|---|---|"]
    for f, r in zip(folds, results):
        lines.append("| fold %d | %d | %.4f | %.4f |" % (f["fold"], len(f["test"]), r["map50"], r["map5095"]))
    lines += ["", "## 汇总（均值 ± 标准差）", "",
              "- mAP50：**%.4f ± %.4f**（min %.4f，max %.4f，n=%d）" % (p50["mean"], p50["std"], p50["min"], p50["max"], p50["n"]),
              "- mAP50-95：**%.4f ± %.4f**（min %.4f，max %.4f，n=%d）" % (p5095["mean"], p5095["std"], p5095["min"], p5095["max"], p5095["n"]),
              "", "> 与单次 96/4/4 划分的测试集 4 张 0.622 对照：单次结果受「哪 4 张进了测试集」影响极大；"
                   "本报告的均值 ± 标准差才是更稳的口径，但 104 张小样本、CPU 训练轮数有限，仍只代表本数据集。", ""]
    return "\n".join(lines), {"map50": p50, "map5095": p5095, "per_fold": results}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--folds", type=int, default=5)
    ap.add_argument("--epochs", type=int, default=30)
    ap.add_argument("--batch", type=int, default=4)
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--device", default="cpu")
    ap.add_argument("--model", default=str(DEFAULT_MODEL))
    ap.add_argument("--dry-run", action="store_true", help="只生成并打印折划分，不训练")
    ap.add_argument("--resume", action="store_true", help="已有 foldN_result.json 的折跳过训练，只补缺的折")
    args = ap.parse_args()

    samples = list_samples(DATASET)
    folds = make_folds(samples, args.folds, args.seed)
    ok, problems = check_folds(folds, samples)
    print("样本 %d 张，%d 折；划分校验：%s" % (len(samples), args.folds, "通过" if ok else problems))
    by_cls_total = Counter(c for _, c in samples)
    for f in folds:
        cls = Counter(dict(samples)[n] for n in f["test"])
        print("  fold %d：留出 %d 张（各类 %s）" % (
            f["fold"], len(f["test"]),
            " ".join("%s=%d" % (CLASS_NAMES[i], cls.get(i, 0)) for i in range(len(CLASS_NAMES)))))
    if not ok:
        raise SystemExit("折划分校验失败，停止")
    if args.dry_run:
        print("dry-run 结束（未训练）。全量类别分布：", dict(sorted(by_cls_total.items())))
        return

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    results, kept_folds = [], []
    for f in folds:
        fold_dir = OUT_DIR / ("split_fold%d" % f["fold"])
        result_file = OUT_DIR / ("fold%d_result.json" % f["fold"])
        if args.resume and result_file.exists():
            r = json.loads(result_file.read_text(encoding="utf-8"))
            if r.get("epochs") == args.epochs and r.get("seed") == args.seed:
                print("fold %d 已有结果（resume 跳过训练）：mAP50 %.4f  mAP50-95 %.4f" % (
                    f["fold"], r["map50"], r["map5095"]))
                results.append(r)
                kept_folds.append(f)
                continue
        if fold_dir.exists():
            shutil.rmtree(fold_dir)
        tr_dir = OUT_DIR / ("fold%d_train" % f["fold"])
        if tr_dir.exists():
            shutil.rmtree(tr_dir)
        data_yaml = materialize_fold(DATASET, fold_dir, f["train"], f["test"])
        print("开始训练 fold %d/%d（train %d / val %d）..." % (f["fold"], args.folds, len(f["train"]), len(f["test"])))
        r = train_one_fold(args.model, data_yaml, args, fold_no=f["fold"])
        r.update({"epochs": args.epochs, "seed": args.seed, "batch": args.batch,
                  "imgsz": args.imgsz, "fold": f["fold"], "val_size": len(f["test"])})
        result_file.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
        results.append(r)
        kept_folds.append(f)
        print("  fold %d：mAP50 %.4f  mAP50-95 %.4f" % (f["fold"], r["map50"], r["map5095"]))

    header = {"folds": args.folds, "epochs": args.epochs, "batch": args.batch, "imgsz": args.imgsz,
              "seed": args.seed, "device": args.device, "model": Path(args.model).name,
              "samples": len(samples), "dataset": DATASET.relative_to(ROOT).as_posix()}
    md, summary = build_report(kept_folds, results, header)
    (BASE_DIR / "output" / "repeat_eval_report.md").write_text(md, encoding="utf-8")
    (BASE_DIR / "output" / "repeat_eval_report.json").write_text(
        json.dumps({"header": header, "summary": summary}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n" + md)
    print("报告已写入 Train_Pipeline/output/repeat_eval_report.md / .json")


if __name__ == "__main__":
    main()
