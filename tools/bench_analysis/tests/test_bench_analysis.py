# -*- coding: utf-8 -*-
"""bench_analysis 离线自测：合成工况判定、阈值边界、完整性、CSV、报告/图表与退出码。"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bench_analysis as b  # noqa: E402


def mk(t, cmd, rpm, torque=1.0, current=3.0, temp=40.0):
    return {"time_s": t, "rpm_cmd": cmd, "rpm": rpm, "torque_nm": torque, "current_a": current, "temp_c": temp}


def by_id(rules):
    return {r["id"]: r for r in rules}


def test_simulate_is_deterministic_and_well_formed():
    a = b.simulate(seed=7, duration=6.0)
    c = b.simulate(seed=7, duration=6.0)
    d = b.simulate(seed=8, duration=6.0)
    assert a == c and a != d
    assert len(a) == int(round(6.0 / 0.02)) + 1
    assert set(a[0]) == set(b.COLUMNS)
    assert all(r["rpm_cmd"] >= 0 and r["temp_c"] > 0 and r["current_a"] >= 0 for r in a)


def test_injected_simulation_hits_each_rule_only_inside_its_window():
    rows = b.simulate(seed=20261219, inject=True)
    rules = by_id(b.evaluate_rules(rows))
    windows = {"R1": (26.9, 30.1), "R2": (39.5, 40.5), "R3": (51.9, 55.1), "R4": (42.9, 43.6)}
    for rid, (lo, hi) in windows.items():
        rule = rules[rid]
        assert rule["hits"] > 0 and rule["passed"] is False, rid
        assert lo <= rule["first_time"] and rule["last_time"] <= hi, (rid, rule["first_time"], rule["last_time"])
        assert rule["peak"] is not None


def test_healthy_simulation_has_zero_hits():
    rows = b.simulate(seed=20261219, inject=False)
    rules = b.evaluate_rules(rows)
    assert all(r["passed"] for r in rules), [(r["id"], r["hits"]) for r in rules]
    metrics = b.key_metrics(rows)
    assert metrics["samples"] == 3001 and metrics["rate_hz"] == 50.0
    assert metrics["steady_tracking_err_max_pct"] < b.TRACK_LIMIT * 100
    assert metrics["peak_temp_c"] < b.TEMP_LIMIT and metrics["peak_current_a"] < b.CURRENT_LIMIT


def test_rule_threshold_edges():
    rows = [
        mk(0.00, 1000, 1000, 1.0, 1.0, 84.99),
        mk(0.02, 1000, 1000, 1.0, 1.0, 85.00),
        mk(0.04, 1000, 1000, 1.0, 1.0, 85.01),
        mk(0.06, 1000, 1000, 6.0, 12.0, 50.0),
        mk(0.08, 1000, 1000, 6.01, 12.01, 50.0),
    ]
    rules = by_id(b.evaluate_rules(rows))
    assert rules["R1"]["hits"] == 1 and rules["R1"]["first_time"] == 0.04 and rules["R1"]["peak"] == 85.01
    assert rules["R2"]["hits"] == 1 and rules["R2"]["peak"] == 12.01
    assert rules["R4"]["hits"] == 1 and rules["R4"]["peak"] == 6.01
    assert rules["R3"]["hits"] == 0


def test_tracking_rule_needs_steady_platform_and_min_command():
    # 稳态 1000 rpm 掉到 900（-10%）→ 命中
    rows = [mk(i * 0.02, 1000, 900) for i in range(6)]
    r3 = by_id(b.evaluate_rules(rows))["R3"]
    assert r3["hits"] == 5  # 第 1 个样本没有前序，不算稳态
    assert r3["peak"] == pytest.approx(10.0)
    # 低于 500 rpm 不计
    low = [mk(i * 0.02, 300, 150) for i in range(4)]
    assert by_id(b.evaluate_rules(low))["R3"]["hits"] == 0
    # 命令转速在变化（升速斜坡）不计稳态
    ramp = [mk(0.00, 1000, 800), mk(0.02, 1020, 800), mk(0.04, 1040, 800), mk(0.06, 1060, 800)]
    assert by_id(b.evaluate_rules(ramp))["R3"]["hits"] == 0
    # 命中边界：恰好 5% 不算，超过才算
    edge = [mk(0.00, 1000, 1000), mk(0.02, 1000, 950), mk(0.04, 1000, 949.9)]
    assert by_id(b.evaluate_rules(edge))["R3"]["hits"] == 1


def test_integrity_flags_gap_non_monotonic_and_nan():
    assert b.check_integrity([mk(i * 0.02, 1000, 1000) for i in range(5)])["ok"] is True
    gap = [mk(0.0, 1, 1), mk(0.02, 1, 1), mk(0.5, 1, 1)]
    res = b.check_integrity(gap)
    assert res["ok"] is False and any("缺口" in s for s in res["issues"])
    dup = [mk(0.0, 1, 1), mk(0.02, 1, 1), mk(0.02, 1, 1)]
    assert any("非递增" in s for s in b.check_integrity(dup)["issues"])
    bad = [mk(0.0, 1, 1, temp=float("nan"))]
    assert any("非有限值" in s for s in b.check_integrity(bad)["issues"])
    assert b.check_integrity([])["ok"] is False


def test_csv_roundtrip_and_error_cases(tmp_path):
    rows = b.simulate(seed=3, duration=2.0, inject=False)
    path = tmp_path / "bench.csv"
    b.write_csv(rows, str(path))
    loaded = b.load_csv(str(path))
    assert len(loaded) == len(rows) and loaded[0]["rpm"] == pytest.approx(rows[0]["rpm"])
    assert loaded[-1]["temp_c"] == pytest.approx(rows[-1]["temp_c"])
    missing = tmp_path / "missing.csv"
    missing.write_text("time_s,rpm\n0,1\n", encoding="utf-8")
    with pytest.raises(ValueError):
        b.load_csv(str(missing))
    broken = tmp_path / "broken.csv"
    broken.write_text(",".join(b.COLUMNS) + "\n0,abc,1,1,1,1\n", encoding="utf-8")
    with pytest.raises(ValueError):
        b.load_csv(str(broken))
    empty = tmp_path / "empty.csv"
    empty.write_text(",".join(b.COLUMNS) + "\n", encoding="utf-8")
    with pytest.raises(ValueError):
        b.load_csv(str(empty))


def test_report_lists_every_rule_intervals_and_boundary_note():
    rows = b.simulate(seed=5, duration=60.0, inject=True)
    rules = b.evaluate_rules(rows)
    report = b.render_report("合成工况", rows, b.check_integrity(rows), rules, b.key_metrics(rows), "chart.png")
    assert "## 规则结果" in report and "## 异常区间" in report and "## 边界" in report
    for name in ("超温", "过流", "转速跟踪超差", "转矩过载"):
        assert name in report
    assert "合成" in report and "不代表真实电机" in report
    assert "![台架四联图](chart.png)" in report
    # 健康数据：无异常区间段
    clean = b.simulate(seed=5, duration=60.0, inject=False)
    report2 = b.render_report("健康", clean, b.check_integrity(clean), b.evaluate_rules(clean), b.key_metrics(clean), "-")
    assert "## 异常区间" not in report2 and "规则命中：0 / 4 条" in report2


def test_cli_simulate_generates_report_chart_json_and_strict_exit(tmp_path):
    out_md, out_json, chart = tmp_path / "rep.md", tmp_path / "rep.json", tmp_path / "chart.png"
    code = b.main(["--simulate", "--out", str(out_md), "--json", str(out_json), "--charts", str(chart)])
    assert code == 0
    data = json.loads(out_json.read_text(encoding="utf-8"))
    assert len(data["rules"]) == 4 and all(r["hits"] > 0 for r in data["rules"])
    assert data["integrity"]["ok"] is True and data["metrics"]["samples"] == 3001
    text = out_md.read_text(encoding="utf-8")
    assert "# 台架测试数据分析报告" in text and "chart.png" in text
    png = chart.read_bytes()
    assert png[:8] == b"\x89PNG\r\n\x1a\n" and len(png) > 5000
    assert b.main(["--simulate", "--strict", "--out", str(out_md)]) == 1


def test_cli_csv_mode_clean_data_passes_strict(tmp_path):
    rows = b.simulate(seed=11, duration=8.0, inject=False)
    csv_path = tmp_path / "in.csv"
    b.write_csv(rows, str(csv_path))
    code = b.main(["--csv", str(csv_path), "--strict", "--out", str(tmp_path / "r.md")])
    assert code == 0


def test_cli_without_source_or_with_bad_csv_returns_2(tmp_path):
    assert b.main([]) == 2
    bad = tmp_path / "bad.csv"
    bad.write_text("x,y\n1,2\n", encoding="utf-8")
    assert b.main(["--csv", str(bad)]) == 2
    assert b.main(["--csv", str(tmp_path / "nope.csv")]) == 2
