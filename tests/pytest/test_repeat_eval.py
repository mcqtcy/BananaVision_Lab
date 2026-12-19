# -*- coding: utf-8 -*-
"""repeat_eval 的纯逻辑测试（不需要 torch/ultralytics）。

运行：python -m pytest tests/pytest/test_repeat_eval.py -q
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Train_Pipeline"))

import repeat_eval as R  # noqa: E402


def _fake_samples(n_per_cls=26, n_cls=4):
    out = []
    for c in range(n_cls):
        for i in range(n_per_cls):
            out.append(("train/images/img_%d_%02d.png" % (c, i), c))
    return out


def test_make_folds_is_strict_partition():
    samples = _fake_samples()
    folds = R.make_folds(samples, k=5, seed=0)
    ok, problems = R.check_folds(folds, samples)
    assert ok, problems
    assert len(folds) == 5
    sizes = sorted(len(f["test"]) for f in folds)
    assert sizes == [20, 21, 21, 21, 21]
    for f in folds:
        assert len(f["test"]) + len(f["train"]) == len(samples)


def test_make_folds_stratified_by_class():
    samples = _fake_samples()
    folds = R.make_folds(samples, k=5, seed=0)
    cls_of = dict(samples)
    per_fold_total = [len(f["test"]) for f in folds]
    for c in range(4):
        counts = [sum(1 for n in f["test"] if cls_of[n] == c) for f in folds]
        assert sum(counts) == 26
        # 每类 26 张分到 5 折，每折 5 或 6 张，相差不超过 1
        assert max(counts) - min(counts) <= 1
    assert sum(per_fold_total) == 104


def test_make_folds_deterministic_and_seed_sensitive():
    samples = _fake_samples()
    f1 = R.make_folds(samples, k=5, seed=0)
    f2 = R.make_folds(samples, k=5, seed=0)
    f3 = R.make_folds(samples, k=5, seed=1)
    assert f1 == f2
    assert f1 != f3


def test_make_folds_rejects_bad_k():
    samples = _fake_samples(n_per_cls=1, n_cls=2)
    for bad in (1, 0, 5):
        try:
            R.make_folds(samples, k=bad, seed=0)
            raise AssertionError("k=%r 应当报错" % bad)
        except ValueError:
            pass


def test_aggregate_mean_std_min_max():
    agg = R.aggregate([0.5, 0.6, 0.7])
    assert agg["n"] == 3
    assert agg["mean"] == 0.6
    assert agg["min"] == 0.5 and agg["max"] == 0.7
    assert abs(agg["std"] - 0.0816) < 1e-4  # 总体标准差 sqrt(0.02/3)
    single = R.aggregate([0.622])
    assert single["std"] == 0.0 and single["mean"] == 0.622


def test_check_folds_detects_leak_and_overlap():
    samples = _fake_samples(n_per_cls=2, n_cls=2)  # 4 张
    folds = R.make_folds(samples, k=2, seed=0)
    # 人为把 test 复制进 train，应被 check_folds 抓到重叠/并集不对
    bad = [{"fold": 1, "test": folds[0]["test"], "train": folds[0]["train"] + folds[0]["test"][:1]}]
    ok, problems = R.check_folds(bad, samples)
    assert not ok and problems


def test_materialize_fold_writes_files_and_yaml(tmp_path):
    ds = tmp_path / "dataset"
    for split in ("train", "valid", "test"):
        (ds / split / "images").mkdir(parents=True)
        (ds / split / "labels").mkdir(parents=True)
    samples = [("train/images/a.png", 0), ("train/images/b.png", 1),
               ("valid/images/c.png", 2), ("test/images/d.png", 3)]
    for rel, c in samples:
        (ds / rel).write_bytes(b"img")
        lbl = rel.replace("/images/", "/labels/").rsplit(".", 1)[0] + ".txt"
        (ds / lbl).write_text("%d 0.5 0.5 0.4 0.4\n" % c, encoding="utf-8")

    fold_dir = tmp_path / "fold1"
    yaml_path = R.materialize_fold(ds, fold_dir, [s[0] for s in samples[:3]], [samples[3][0]])
    assert yaml_path.exists()
    assert len(list((fold_dir / "train" / "images").iterdir())) == 3
    assert len(list((fold_dir / "train" / "labels").iterdir())) == 3
    assert len(list((fold_dir / "val" / "images").iterdir())) == 1
    assert (fold_dir / "val" / "labels" / "d.txt").read_text(encoding="utf-8").startswith("3 ")
    yaml_text = yaml_path.read_text(encoding="utf-8")
    assert "train: train/images" in yaml_text and "val: val/images" in yaml_text
    assert "0: unripe" in yaml_text and "3: rotten" in yaml_text
