# -*- coding: utf-8 -*-
"""qc_blindspot.py（质检缺陷注入盲区评估）的 pytest 单元测试。

运行：
    cd BananaVision_Lab && python -m pytest tests/pytest/test_blindspot.py -v
"""
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT / "tools"))

import qc_blindspot as qb  # noqa: E402

BOX = (0, 0.5, 0.5, 0.4, 0.4)


@pytest.fixture
def mini_clean(tmp_path):
    """4 张图各 1 个干净框（类别 0~3，面积 0.16，远小于 0.92）。"""
    img_dir = tmp_path / "images"
    lab_dir = tmp_path / "labels"
    img_dir.mkdir()
    lab_dir.mkdir()
    for c in range(4):
        (img_dir / ("img_%d.jpg" % c)).write_bytes(b"jpg")
        (lab_dir / ("img_%d.txt" % c)).write_text(
            "%d 0.5 0.5 0.4 0.4\n" % c, encoding="utf-8")
    return tmp_path


def test_mutate_boxes_values_and_no_side_effect():
    boxes = [(2, 0.5, 0.5, 0.4, 0.4)]
    assert qb.mutate_boxes(boxes, "class_swap") == [(3, 0.5, 0.5, 0.4, 0.4)]
    assert qb.mutate_boxes([(3, 0.5, 0.5, 0.4, 0.4)], "class_swap")[0][0] == 0
    assert qb.mutate_boxes(boxes, "shift_small")[0][1] == pytest.approx(0.53)
    assert qb.mutate_boxes(boxes, "shift_large")[0][1] == 0.90
    assert qb.mutate_boxes(boxes, "shrink_half") == [(2, 0.5, 0.5, 0.2, 0.2)]
    assert qb.mutate_boxes(boxes, "empty") == []
    assert qb.mutate_boxes(boxes, "out_of_range")[0][1] == 1.2
    assert qb.mutate_boxes(boxes, "tiny_box") == [(2, 0.5, 0.5, 0.008, 0.008)]
    assert qb.mutate_boxes(boxes, "huge_box") == [(2, 0.5, 0.5, 0.98, 0.98)]
    assert len(qb.mutate_boxes(boxes, "duplicate")) == 2
    assert qb.mutate_boxes([], "shift_small") is None
    assert boxes == [(2, 0.5, 0.5, 0.4, 0.4)]      # 入参未被修改


def test_evaluate_blindspots_vs_hard_errors(mini_clean):
    items = qb.load_items(str(mini_clean))
    res = qb.evaluate(items, min_side=0.01, max_area=0.92, iou_thr=0.85)
    assert res["total_images"] == 4
    assert res["baseline_bad"] == 0
    assert res["clean_images"] == 4
    rows = {r["key"]: r for r in res["mutations"]}
    assert len(rows) == 9
    for k in ("class_swap", "shift_small", "shift_large", "shrink_half"):
        assert rows[k]["group"] == "盲区"
        assert rows[k]["injected"] == 4 and rows[k]["caught"] == 0
        assert rows[k]["rate"] == 0.0
    for k in ("empty", "out_of_range", "tiny_box", "huge_box", "duplicate"):
        assert rows[k]["group"] == "硬错误"
        assert rows[k]["injected"] == 4 and rows[k]["caught"] == 4
        assert rows[k]["rate"] == 100.0


def test_baseline_flagged_images_excluded(mini_clean):
    (mini_clean / "images" / "img_huge.jpg").write_bytes(b"jpg")
    (mini_clean / "labels" / "img_huge.txt").write_text(
        "0 0.5 0.5 0.97 0.97\n", encoding="utf-8")
    items = qb.load_items(str(mini_clean))
    res = qb.evaluate(items, max_area=0.92)
    assert res["total_images"] == 5
    assert res["baseline_bad"] == 1          # 0.9409 > 0.92，基线已报超大框
    assert res["clean_images"] == 4
    for r in res["mutations"]:
        assert r["injected"] == 4            # 问题图不参与注入


def test_report_content_and_cli(mini_clean):
    report = mini_clean / "blindspot.md"
    p = subprocess.run(
        [sys.executable, str(PROJECT / "tools" / "qc_blindspot.py"),
         str(mini_clean), "--max-area", "0.92", "--report", str(report)],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert p.returncode == 0, p.stderr
    text = report.read_text(encoding="utf-8")
    assert "质检规则盲区评估" in text
    assert "| 类别互换 | 盲区 | 4 | 0 | 0% |" in text
    assert "| 重复标一个框 | 硬错误 | 4 | 4 | 100% |" in text
    assert "漏检示例" in text
