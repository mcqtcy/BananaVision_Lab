# -*- coding: utf-8 -*-
"""端到端流水线单测（纯标准库 + pytest）。

覆盖：六个阶段都跑通、日报里每个数字都有出处、造一个假数字会被护栏拦住、
指标口径与已知数字一致、连跑两次结果一致（幂等）。
"""
import importlib.util
import json
import sys
from pathlib import Path

PIPE_PATH = Path(__file__).resolve().parents[2] / "分析" / "流水线" / "pipeline.py"
spec = importlib.util.spec_from_file_location("banana_pipeline", PIPE_PATH)
pipeline = importlib.util.module_from_spec(spec)
sys.modules["banana_pipeline"] = pipeline
spec.loader.exec_module(pipeline)


def _evidence():
    return json.loads(pipeline.EVIDENCE_PATH.read_text(encoding="utf-8"))


def test_full_pipeline_runs_and_verifies():
    assert pipeline.run() == 0
    assert pipeline.REPORT_PATH.exists()
    assert pipeline.EVIDENCE_PATH.exists()
    assert pipeline.TRACE_PATH.exists()


def test_trace_has_six_stages_all_ok():
    pipeline.run()
    rows = [json.loads(l) for l in pipeline.TRACE_PATH.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert [r["stage"] for r in rows] == ["采集", "清洗", "入库", "指标", "日报", "核数"]
    assert all(r["ok"] for r in rows)
    assert rows[-1]["detail"]["unsupported"] == []


def test_report_numbers_all_have_evidence():
    pipeline.run()
    text = pipeline.REPORT_PATH.read_text(encoding="utf-8")
    unsupported, checked = pipeline.stage_verify(text, _evidence())
    assert unsupported == []
    assert checked > 0


def test_fabricated_number_is_blocked():
    pipeline.run()
    text = pipeline.REPORT_PATH.read_text(encoding="utf-8")
    tampered = text + "\n| 误报率 | 3.1% |\n"
    unsupported, _ = pipeline.stage_verify(tampered, _evidence())
    assert "3.1" in unsupported      # 流水线的数字正则不含 %，裸数字即命中


def test_evidence_matches_known_numbers():
    pipeline.run()
    ev = _evidence()
    assert ev["图片数"] == "923"
    assert ev["框数"] == "923"
    assert ev["阈值 0.8 命中"] == "22"
    assert ev["阈值 0.92 命中"] == "2"
    assert ev["阈值 0.95 命中"] == "0"
    assert ev["unripe 平均面积"] == "0.345"
    assert ev["rotten 平均面积"] == "0.671"
    assert ev["质检问题图数"] == "0"


def test_pipeline_is_idempotent():
    pipeline.run()
    first = _evidence()
    pipeline.run()
    assert _evidence() == first
