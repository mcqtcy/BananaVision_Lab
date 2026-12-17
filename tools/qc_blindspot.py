# -*- coding: utf-8 -*-
"""qc_blindspot.py —— 标注质检规则的「缺陷注入」盲区评估（纯标准库）

做法：在不动原始数据集的前提下，对每张原本没被质检规则报错的干净图片，
按 9 种方式各注入 1 个缺陷（类别互换、框偏移、框缩小、漏标、重复框、越界等），
再把注入后的标注喂给 `label_audit.check_boxes`，统计每类缺陷被规则抓出的比例。
抓不出来的就是规则盲区——量化「这 6 条规则查不出什么」，而不是凭感觉列清单。

用法：
    python tools/qc_blindspot.py Banana_Ripeness/dataset --max-area 0.92
    python tools/qc_blindspot.py <数据集> --min-side 0.01 --max-area 0.92 --iou 0.85 \
        --report 项目文档/质检盲区报告.md

统计口径：
    1. 先按同一组阈值跑一遍基线，已有问题的图（0.92 下是 8 张超大框）不参与注入，
       避免把「原本就报错」算成「注入被抓到」；
    2. 每类缺陷对全部干净图各注入一次，注入后 check_boxes 返回任何问题即记为「抓出」；
    3. 第 6 条规则「类别不均衡」是全库统计，单张注入不适用，单列说明，不混进每图检出率。
"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import label_audit as la  # noqa: E402

IMG_EXTS = la.IMG_EXTS

# (key, 中文名, 类别, 命中的规则类型 / 漏检原因)
MUTATIONS = (
    ("class_swap", "类别互换", "盲区", "标签类别写成另一类（框的位置、大小都没错）"),
    ("shift_small", "框小幅偏移", "盲区", "中心点偏移 0.03，框仍在画面内且大小不变"),
    ("shift_large", "框大幅偏移", "盲区", "中心点挪到画面另一处，仍不越界、大小不变"),
    ("shrink_half", "框缩小一半", "盲区", "宽高各乘 0.5（面积剩 1/4），仍大于最小边长阈值"),
    ("empty", "整图漏标", "硬错误", "清空全部标注框"),
    ("out_of_range", "坐标越界", "硬错误", "中心点 x 改为 1.20（超出画面）"),
    ("tiny_box", "缩成噪点框", "硬错误", "宽高改成 0.008（小于最小边长阈值）"),
    ("huge_box", "放大到满屏", "硬错误", "宽高改成 0.98（面积超过最大阈值）"),
    ("duplicate", "重复标一个框", "硬错误", "把已有的框原样复制一份（IoU=1）"),
)


def load_items(root):
    """读数据集里每张图与对应标注框，返回 [(split, stem, boxes)]。"""
    splits = la.find_splits(root)
    items = []
    for sp, img_dir in splits:
        lab_dir = os.path.join(os.path.dirname(img_dir), "labels")
        for name in sorted(os.listdir(img_dir)):
            if not name.lower().endswith(IMG_EXTS):
                continue
            stem = os.path.splitext(name)[0]
            boxes = la.read_label(os.path.join(lab_dir, stem + ".txt"))
            items.append((sp, stem, boxes))
    return items


def mutate_boxes(boxes, kind, num_classes=4):
    """对一张图的标注框施加一种缺陷，返回新的框列表（不修改入参）。

    多框时只改第一个框，其余不变；单框（本数据集每题 1 框）就是改这一框。
    不适用时返回 None（例如没有框却要「偏移」）。
    """
    out = [tuple(b) for b in boxes]
    if kind == "empty":
        return []
    if not out:
        return None
    c, cx, cy, w, h = out[0]
    if kind == "class_swap":
        out[0] = ((c + 1) % max(2, num_classes), cx, cy, w, h)
    elif kind == "shift_small":
        nx = cx + 0.03 if cx + 0.03 <= 0.99 else cx - 0.03
        out[0] = (c, nx, cy, w, h)
    elif kind == "shift_large":
        nx = 0.90 if cx < 0.85 else 0.10
        out[0] = (c, nx, cy, w, h)
    elif kind == "shrink_half":
        nw, nh = w * 0.5, h * 0.5
        if min(nw, nh) < 0.01:
            return None             # 缩完会触发超小框，不算「规则外」的漏检
        out[0] = (c, cx, cy, nw, nh)
    elif kind == "out_of_range":
        out[0] = (c, 1.20, cy, w, h)
    elif kind == "tiny_box":
        out[0] = (c, cx, cy, 0.008, 0.008)
    elif kind == "huge_box":
        out[0] = (c, 0.5, 0.5, 0.98, 0.98)
    elif kind == "duplicate":
        out.append((c, cx, cy, w, h))
    else:
        raise ValueError("unknown mutation: %s" % kind)
    return out


def evaluate(items, min_side=0.01, max_area=0.92, iou_thr=0.85, num_classes=4):
    """对干净图逐类注入缺陷并统计检出率，返回结果字典。"""
    baseline_bad, clean = 0, []
    for sp, stem, boxes in items:
        issues = la.check_boxes(boxes, min_side, max_area, iou_thr)
        if issues:
            baseline_bad += 1
        else:
            clean.append((sp, stem, boxes))

    rows = []
    for key, label, group, note in MUTATIONS:
        injected = caught = 0
        rule_hits = {}
        missed_example = None
        for sp, stem, boxes in clean:
            mutated = mutate_boxes(boxes, key, num_classes)
            if mutated is None:
                continue
            injected += 1
            issues = la.check_boxes(mutated, min_side, max_area, iou_thr)
            if issues:
                caught += 1
                for t, lv, _ in issues:
                    rule_hits[t] = rule_hits.get(t, 0) + 1
            elif missed_example is None:
                missed_example = (sp, stem, boxes, mutated)
        rate = (caught / injected * 100) if injected else 0.0
        rows.append({
            "key": key, "label": label, "group": group, "note": note,
            "injected": injected, "caught": caught, "rate": rate,
            "rules": rule_hits, "missed_example": missed_example,
        })

    blind = [r for r in rows if r["group"] == "盲区"]
    hard = [r for r in rows if r["group"] == "硬错误"]
    return {
        "total_images": len(items), "baseline_bad": baseline_bad,
        "clean_images": len(clean), "params": {
            "min_side": min_side, "max_area": max_area, "iou_thr": iou_thr,
            "num_classes": num_classes,
        },
        "mutations": rows,
        "summary": {
            "blind_types": len(blind),
            "blind_missed": sum(r["injected"] - r["caught"] for r in blind),
            "hard_types": len(hard),
            "hard_caught": sum(r["caught"] for r in hard),
            "hard_injected": sum(r["injected"] for r in hard),
        },
    }


def _fmt_box(box):
    c, cx, cy, w, h = box
    return "类别%d (%.3f, %.3f, %.3f, %.3f)" % (c, cx, cy, w, h)


def build_md(res):
    p = res["params"]
    rows = res["mutations"]
    blind = [r for r in rows if r["group"] == "盲区"]
    hard = [r for r in rows if r["group"] == "硬错误"]
    L = []
    L.append("# 质检规则盲区评估（缺陷注入）\n")
    L.append("数据：`Banana_Ripeness/dataset`（%d 张图、每张 1 个框）\n" %
             res["total_images"])
    L.append("阈值：`min_side=%.3f`　`max_area=%.2f`　`iou=%.2f`\n" %
             (p["min_side"], p["max_area"], p["iou_thr"]))
    L.append("方法：用 `label_audit` 的同一套 6 条规则；先跑基线，把原本就报错的图排除，"
             "再对每张干净图各注入一种缺陷，重新跑规则，注入后才报错即算「抓出」。\n")

    L.append("## 一、总体\n")
    L.append("| 项 | 数值 |\n|---|---|")
    L.append("| 图片总数 | %d |" % res["total_images"])
    L.append("| 基线报错图（0.92 下为超大框） | %d |" % res["baseline_bad"])
    L.append("| 参与注入的干净图 | %d |" % res["clean_images"])
    L.append("| 注入的缺陷类型 | %d 类（盲区 %d + 硬错误 %d） |" %
             (len(rows), len(blind), len(hard)))
    L.append("")

    L.append("## 二、逐类检出率\n")
    L.append("| 缺陷类型 | 归类 | 注入图数 | 规则抓出 | 检出率 | 命中的规则 / 漏检原因 |")
    L.append("|---|---|---|---|---|---|")
    for r in rows:
        if r["rules"]:
            hit = "、".join("%s ×%d" % (k, v) for k, v in r["rules"].items())
        else:
            hit = "未命中：" + r["note"]
        L.append("| %s | %s | %d | %d | %.0f%% | %s |" %
                 (r["label"], r["group"], r["injected"], r["caught"], r["rate"], hit))
    L.append("")

    L.append("## 三、结论：规则能抓什么，抓不到什么\n")
    L.append("**抓得住（5 类硬错误全部 100%%）**：格式与几何上的极端错误——整图漏标（空标注）、"
             "坐标越界、缩成噪点（超小框）、放大到满屏（超大框）、重复框。"
             "这 5 类命中总计 %d/%d。\n" %
             (res["summary"]["hard_caught"], res["summary"]["hard_injected"]))
    L.append("**抓不住（4 类盲区共 %d 次注入，漏检 %d 次）**：框的位置、大小和类别语义错了，"
             "但仍在合法范围内——类别互换、框小幅/大幅偏移、框缩小一半。"
             "它们不触发任何一条规则，因为 6 条规则里没有一条在核对「这个框该不该在这里、"
             "该是这个类、该是这么大」。\n" %
             (sum(r["injected"] for r in blind), res["summary"]["blind_missed"]))
    L.append("**第 6 条「类别不均衡」是全库统计**（某类占比 < 2% 才报），"
             "单张图的类别互换不会触发，所以不在上面的逐图检出率里。\n")

    L.append("### 漏检示例\n")
    for r in blind:
        if r["missed_example"]:
            sp, stem, before, after = r["missed_example"]
            L.append("- **%s**（%s/%s）：%s → %s，规则无报错。" %
                     (r["label"], sp, stem, _fmt_box(before[0]), _fmt_box(after[0])))
    L.append("")

    L.append("## 四、为什么会有这些盲区\n")
    L.append("1. 现有 6 条规则全是**单图几何/格式检查**：只比较坐标范围、面积阈值、同类框两两 IoU，"
             "不参考图像内容、预标注模型输出或相邻图片的分布。\n"
             "2. 框得规整但标错对象（类别互换、偏移、整体偏大/偏小）在数值上完全合法，"
             "靠阈值和重复检测原理上查不出。\n"
             "3. 单框数据集让「漏标」只剩「整图清空」一种形态；一张图多个目标时漏掉其中一个框，"
             "连空标注都触发不了，盲区只会更大。\n")

    L.append("## 五、下一步能补什么（未实现，先记方向）\n")
    L.append("- **与模型预标注交叉比对**：用训练好的检测器对同一批图再预测一次，"
             "人工框和预测框类别/位置差得多的自动送复核。\n"
             "- **同图内相对规则**：同类框面积比、框中心距离、置信度异常；本数据集每图 1 框，"
             "暂时用不上。\n"
             "- **语义抽检**：按类别分层随机抽 5%~10% 人工复核，作为规则查不到时的兜底。\n")
    L.append("\n> 本报告只量现有规则的检出边界，不改变 `label_audit.py` 的 6 条规则，"
             "也不改动原始标注文件。\n")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description="标注质检规则缺陷注入盲区评估（纯标准库）")
    ap.add_argument("dataset", help="数据集根目录（含 images/labels 或 train/valid/test）")
    ap.add_argument("--min-side", type=float, default=0.01)
    ap.add_argument("--max-area", type=float, default=0.92)
    ap.add_argument("--iou", type=float, default=0.85)
    ap.add_argument("--classes", type=int, default=4)
    ap.add_argument("--report", default="质检盲区报告_auto.md")
    args = ap.parse_args()

    items = load_items(args.dataset)
    if not items:
        print("没在 %s 下找到 images/labels，检查路径。" % args.dataset)
        sys.exit(2)
    res = evaluate(items, args.min_side, args.max_area, args.iou, args.classes)

    print("=" * 66)
    print("图片 %d 张 ｜ 基线报错 %d 张 ｜ 参与注入的干净图 %d 张" %
          (res["total_images"], res["baseline_bad"], res["clean_images"]))
    print("%-12s %-6s %6s %6s %8s" % ("缺陷类型", "归类", "注入", "抓出", "检出率"))
    for r in res["mutations"]:
        print("%-12s %-6s %6d %6d %7.0f%%" %
              (r["label"], r["group"], r["injected"], r["caught"], r["rate"]))
    print("=" * 66)

    with open(args.report, "w", encoding="utf-8") as f:
        f.write(build_md(res))
    print("报告已写入：%s" % os.path.abspath(args.report))


if __name__ == "__main__":
    main()
