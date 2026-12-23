# -*- coding: utf-8 -*-
"""label_audit.py 核心质检逻辑的 pytest 单元测试（不依赖运行中的服务与第三方库）。

运行：
    cd BananaVision_Lab && python -m pytest tests/pytest/test_label_audit.py -v

用到的 pytest 特性（对齐测试开发岗工具链）：
    参数化（parametrize）、fixture 临时目录、skipif 条件跳过、raises 断言
"""
import sys
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT / "tools"))

import label_audit as la  # noqa: E402


# ---------- fixture：临时搭建一个最小 YOLO 数据集 ----------

@pytest.fixture
def mini_dataset(tmp_path):
    """两张图：一张正常标注、一张含越界坐标，返回数据集根目录。"""
    (tmp_path / "images").mkdir()
    (tmp_path / "labels").mkdir()
    (tmp_path / "images" / "img_ok.png").write_bytes(b"png")
    (tmp_path / "labels" / "img_ok.txt").write_text(
        "0 0.5 0.5 0.3 0.3\n", encoding="utf-8")
    (tmp_path / "images" / "img_bad.png").write_bytes(b"png")
    (tmp_path / "labels" / "img_bad.txt").write_text(
        "0 1.5 0.5 0.3 0.3\n1 0.2 0.2 0.9 0.95\n", encoding="utf-8")
    return tmp_path


# ---------- iou 几何计算：参数化覆盖典型区间 ----------

@pytest.mark.parametrize("a,b,expected", [
    # 完全重合 → 1.0
    ((0.5, 0.5, 0.4, 0.4), (0.5, 0.5, 0.4, 0.4), 1.0),
    # 完全不相交 → 0.0
    ((0.2, 0.2, 0.1, 0.1), (0.8, 0.8, 0.1, 0.1), 0.0),
    # 边缘相接（不重叠）→ 0.0
    ((0.0, 0.0, 0.5, 1.0), (0.5, 0.0, 0.5, 1.0), 0.0),
    # 半重叠（两个 0.5×0.5 框偏移 0.25）→ 交 0.25/并 0.75 = 1/3
    ((0.25, 0.5, 0.5, 0.5), (0.5, 0.5, 0.5, 0.5), 1 / 3),
])
def test_iou_parametrized(a, b, expected):
    assert la.iou(a, b) == pytest.approx(expected, abs=1e-6)


def test_iou_zero_area_box():
    """宽高为 0 的框：并集为 0，应返回 0 而不是除零报错。"""
    assert la.iou((0.5, 0.5, 0.0, 0.0), (0.5, 0.5, 0.4, 0.4)) == 0.0


# ---------- check_boxes 六条规则 ----------

def test_check_boxes_empty_annotation():
    issues = la.check_boxes([], min_side=0.01, max_area=0.92, iou_thr=0.85)
    assert issues == [("空标注", "高", "该图没有任何标注框")]


def test_check_boxes_out_of_range_center():
    issues = la.check_boxes([(0, 1.5, 0.5, 0.3, 0.3)], 0.01, 0.92, 0.85)
    kinds = {k for k, _, _ in issues}
    assert "坐标越界" in kinds


def test_check_boxes_oversized_area():
    issues = la.check_boxes([(0, 0.5, 0.5, 0.98, 0.99)], 0.01, 0.92, 0.85)
    kinds = {k for k, _, _ in issues}
    assert "超大框" in kinds


def test_check_boxes_tiny_box():
    issues = la.check_boxes([(0, 0.5, 0.5, 0.005, 0.005)], 0.01, 0.92, 0.85)
    kinds = {k for k, _, _ in issues}
    assert "超小框" in kinds


def test_check_boxes_duplicate_same_class():
    a = (0, 0.5, 0.5, 0.4, 0.4)
    issues = la.check_boxes([a, a], 0.01, 0.92, 0.85)
    kinds = {k for k, _, _ in issues}
    assert "同类重复框" in kinds


def test_check_boxes_no_false_positive_on_good_box():
    issues = la.check_boxes([(1, 0.5, 0.5, 0.3, 0.3)], 0.01, 0.92, 0.85)
    assert issues == []


@pytest.mark.parametrize("cls_id,nc,expect_violation", [
    (3, 4, False),   # 合法上界
    (4, 4, True),    # 刚好越界
    (9, 4, True),    # 明显越界
])
def test_check_boxes_class_id_range(cls_id, nc, expect_violation):
    """--classes 校验：D-003 修复后的类别 id 越界检测。"""
    issues = la.check_boxes([(cls_id, 0.5, 0.5, 0.3, 0.3)], 0.01, 0.92, 0.85,
                            num_classes=nc)
    violated = any(k == "类别越界" for k, _, _ in issues)
    assert violated is expect_violation


# ---------- read_label 容错 ----------

def test_read_label_skips_bad_lines(tmp_path):
    f = tmp_path / "x.txt"
    f.write_text("0 0.5 0.5 0.3 0.3\n坏行\n1 0.2\n\n0 0.1 0.1 0.2 0.2\n",
                 encoding="utf-8")
    boxes = la.read_label(str(f))
    assert len(boxes) == 2
    assert boxes[0][0] == 0 and boxes[1][0] == 0


def test_read_label_missing_file(tmp_path):
    assert la.read_label(str(tmp_path / "nope.txt")) == []


# ---------- audit 全流程：临时数据集上跑通并检出问题 ----------

def test_audit_full_flow_on_mini_dataset(mini_dataset):
    r = la.audit(str(mini_dataset), 0.01, 0.92, 0.85, num_classes=4)
    assert r["total"]["img"] == 2
    assert r["total"]["box"] == 3
    assert r["total"]["bad_img"] == 1          # 只有 img_bad 有问题
    types = {k: v for k, v in r["types"].items()}
    assert types.get("坐标越界") == 1           # 中心点 1.5 越界
    assert "超大框" not in types              # 0.9×0.95=0.855 低于阈值 0.92，不应误报


def test_audit_oversize_threshold_alignment(mini_dataset):
    """0.9×0.95=0.855 低于阈值 0.92，不应误报超大框——阈值口径一致性。"""
    r = la.audit(str(mini_dataset), 0.01, 0.92, 0.85, num_classes=4)
    assert "超大框" not in r["types"]


def test_audit_exit_when_no_images(tmp_path, capsys):
    """空目录应退出码 2 并提示。"""
    with pytest.raises(SystemExit) as e:
        la.audit(str(tmp_path), 0.01, 0.92, 0.85)
    assert e.value.code == 2


# ---------- 真实数据集：仅在数据在位时运行 ----------

REAL = PROJECT / "Banana_Ripeness" / "dataset"

@pytest.mark.skipif(not REAL.exists(), reason="真实数据集不在本机")
def test_audit_real_dataset_baseline():
    r = la.audit(str(REAL), 0.01, 0.92, 0.85, num_classes=4)
    assert r["total"]["img"] == 923
    # 0.92 阈值下只剩 2 张贴边特写（香蕉确实占 94.2%，人工复核保留）
    assert r["total"]["bad_img"] == 2
    assert r["total"]["box"] == r["total"]["img"]  # 每图一框
    # 采用 0.95 作为交接阈值：整图框已收紧，贴边特写不再误报，通过率 100%
    r95 = la.audit(str(REAL), 0.01, 0.95, 0.85, num_classes=4)
    assert r95["total"]["bad_img"] == 0
