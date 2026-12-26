# -*- coding: utf-8 -*-
"""case_gen.py（大模型生成接口测试用例 + 校验）的 pytest 单元测试。

不联网：CLI 端到端用例起一个本机假模型服务返回 chat/completions JSON。
运行：
    cd BananaVision_Lab && python -m pytest tests/pytest/test_case_gen.py -v
"""
import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT / "tools"))

import case_gen as cg  # noqa: E402

GOOD = [
    {"id": "AI-01", "title": "正常图片推理", "category": "正常",
     "step": "POST /predict 上传香蕉图", "expected": "200，返回 detections 与 inference_ms"},
    {"id": "AI-02", "title": "请求体超限", "category": "边界",
     "step": "POST /predict 11MB", "expected": "413 body too large"},
    {"id": "AI-03", "title": "非图片文件", "category": "异常",
     "step": "POST /predict 上传 txt", "expected": "400 解析失败"},
    {"id": "AI-04", "title": "后端不可用", "category": "负向",
     "step": "停 Python 后 POST /predict", "expected": "503"},
]


def test_extract_json_array_handles_fence_and_prose():
    text = '这是结果：\n```json\n[{"id": "AI-01"}]\n```\n请查收'
    assert cg.extract_json_array(text) == [{"id": "AI-01"}]
    assert cg.extract_json_array('[{"a":1}]') == [{"a": 1}]
    for bad in ("", "没有数组", "[{bad json}]"):
        try:
            cg.extract_json_array(bad)
            raise AssertionError("应当抛 ValueError: %r" % bad)
        except ValueError:
            pass


def test_validate_and_evaluate():
    raw = GOOD + [
        {"id": "AI-05", "title": "缺字段", "category": "正常", "step": "x"},              # 缺 expected
        {"id": "AI-06", "title": "类别非法", "category": "其它", "step": "x", "expected": "y"},
        "not a dict",
        dict(GOOD[0]),                                                                   # 标题重复
    ]
    res = cg.evaluate(raw, existing=["正常图片推理"])
    assert res["raw_count"] == 8
    assert res["valid_count"] == 5           # 4 条初始（负向→异常归一）+ 1 条重复标题
    assert res["dup_count"] == 1
    assert res["unique_count"] == 4
    assert res["cat_counts"] == {"正常": 1, "边界": 1, "异常": 2}
    assert res["missing_cats"] == []
    assert res["covered_codes"] == ["400", "413", "503"]
    assert res["code_coverage"] == 30.0      # 3/10
    assert res["overlap_with_existing"] == ["正常图片推理"]
    assert len(res["errors"]) == 3
    # 缺类别 / 缺 400 的样本能被报出来
    res2 = cg.evaluate([GOOD[0]])
    assert res2["missing_cats"] == ["边界", "异常"]
    assert "400" in res2["uncovered_codes"]
    # 同标题预期状态码冲突：模型写 413，人工用例是 400
    res3 = cg.evaluate(GOOD, [{"title": "请求体超限", "expected": "400，empty body"}])
    assert res3["conflicts_with_existing"] == [
        {"id": "AI-02", "title": "请求体超限", "generated": "413", "manual": "400"}]
    # 能解析仓库里真实的 测试用例.md
    rows = cg.existing_cases(str(PROJECT / "测试" / "测试用例.md"))
    assert len(rows) >= 16
    by_title = {r["title"]: r for r in rows}
    assert "空请求体" in by_title and "400" in by_title["空请求体"]["expected"]


class _MockLLM(BaseHTTPRequestHandler):
    requests = []

    def log_message(self, fmt, *args):
        pass

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        type(self).requests.append({
            "path": self.path, "auth": self.headers.get("Authorization"),
            "body": json.loads(self.rfile.read(n).decode("utf-8"))})
        content = "```json\n" + json.dumps(GOOD, ensure_ascii=False) + "\n```"
        out = json.dumps({"choices": [{"message": {"content": content}}]}, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)


def test_cli_end_to_end_with_mock_model(tmp_path):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _MockLLM)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        contract = tmp_path / "contract.md"
        contract.write_text("# 接口\n\nGET /health\nPOST /predict\n错误码 400 413 503\n", encoding="utf-8")
        existing = tmp_path / "cases.md"
        existing.write_text("| TC-01 | 正常图片推理 | GET /health |\n| TC-02 | 其它 | x |\n", encoding="utf-8")
        out, rep = tmp_path / "out.json", tmp_path / "report.md"
        env = dict(os.environ, CASE_GEN_API_KEY="test-key",
                   CASE_GEN_BASE_URL="http://127.0.0.1:%d/v1" % port, CASE_GEN_MODEL="mock-gen")
        p = subprocess.run(
            [sys.executable, str(PROJECT / "tools" / "case_gen.py"),
             "--contract", str(contract), "--existing", str(existing), "--num", "4",
             "--out", str(out), "--report", str(rep)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
        assert p.returncode == 0, p.stderr + p.stdout
        data = json.loads(out.read_text(encoding="utf-8"))
        assert data["meta"]["model"] == "mock-gen"
        assert data["evaluation"]["unique_count"] == 4
        assert data["evaluation"]["covered_codes"] == ["400", "413", "503"]
        assert "30.0%" in rep.read_text(encoding="utf-8")
        req = _MockLLM.requests[-1]
        assert req["path"] == "/v1/chat/completions"
        assert req["auth"] == "Bearer test-key"
        assert req["body"]["model"] == "mock-gen"
        assert "接口契约" in req["body"]["messages"][1]["content"]
    finally:
        srv.shutdown()
        srv.server_close()
