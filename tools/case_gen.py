# -*- coding: utf-8 -*-
"""case_gen.py —— 用大模型根据接口契约生成测试用例，并做确定性的格式/覆盖校验（纯标准库）

流程：
    读接口契约（Markdown）+ 已有用例标题 → 拼提示词 → 调 OpenAI 兼容模型（默认非流式）
    → 从返回文本里抽 JSON 数组 → 逐条校验字段与类别 → 去重/统计错误码覆盖 → 写 JSON + 评估报告。

只用标准库（urllib / json / re）。key 读环境变量 CASE_GEN_API_KEY（或 OPENAI_API_KEY / RAG_API_KEY），
也可用 --config 指向含 api_key/base_url/model 的 JSON 文件（不要提交该文件）。

用法：
    python tools/case_gen.py --config ../ProjectQA_RAG/src/llm_config.json \
        --contract 项目文档/接口契约.md --existing 测试/测试用例.md \
        --num 12 --out 测试/AI生成测试用例.json --report 测试/AI生成测试用例评估.md

离线验证格式校验/解析（不联网）：
    python -m pytest tests/pytest/test_case_gen.py -q
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def _display_path(path):
    """报告里展示的路径：优先相对仓库根；Windows 跨盘符（仓库 C:、临时目录 D:）退化为绝对路径。"""
    try:
        return os.path.relpath(path, ROOT).replace("\\", "/")
    except ValueError:
        return str(path).replace("\\", "/")
# 契约里列出的 10 个错误码，用来算「生成用例覆盖了几个」
KNOWN_CODES = ("400", "404", "405", "413", "415", "422", "500", "502", "503", "504")
CATS = ("正常", "边界", "异常")
CAT_ALIASES = {"正常": "正常", "正向": "正常", "正例": "正常",
               "边界": "边界", "边界值": "边界", "临界": "边界",
               "异常": "异常", "负向": "异常", "负例": "异常", "错误": "异常"}
REQUIRED_FIELDS = ("id", "title", "category", "step", "expected")

SYSTEM = (
    "你是接口测试工程师。只根据用户给出的接口契约生成测试用例，不要编造契约里没有的接口。"
    "只输出一个 JSON 数组，不要任何解释文字、不要 Markdown 代码块。"
)


def load_cfg(path=None):
    """优先级：环境变量 > --config JSON > 默认值。"""
    cfg = {"api_key": "", "base_url": "https://open.bigmodel.cn/api/paas/v4",
           "model": "glm-4-flash"}
    if path:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        cfg.update({k: v for k, v in data.items() if v and not k.startswith("_")})
    cfg["api_key"] = (os.environ.get("CASE_GEN_API_KEY")
                      or os.environ.get("OPENAI_API_KEY")
                      or os.environ.get("RAG_API_KEY") or cfg["api_key"])
    cfg["base_url"] = os.environ.get("CASE_GEN_BASE_URL") or cfg["base_url"]
    cfg["model"] = os.environ.get("CASE_GEN_MODEL") or cfg["model"]
    return cfg


def existing_cases(path):
    """从 测试用例.md 的表格行里抽出已有用例：| TC-01 | 标题 | ... | 预期 |。
    返回 [{"id","title","expected"}]；预期列取表格最后一段含状态码的单元格。"""
    rows = []
    if not path or not os.path.exists(path):
        return rows
    with open(path, encoding="utf-8", errors="ignore") as f:
        for line in f:
            m = re.match(r"^\|\s*(TC-\d+)\s*\|\s*([^|]+?)\s*\|(.*)\|\s*$", line)
            if not m:
                continue
            cells = [c.strip() for c in m.group(3).split("|") if c.strip()]
            expected = ""
            for cell in cells:
                if re.search(r"\b(?:200|4\d\d|5\d\d)\b", cell):
                    expected = cell
                    break
            rows.append({"id": m.group(1), "title": m.group(2).strip(), "expected": expected})
    return rows


def existing_titles(path):
    return [r["title"] for r in existing_cases(path)]


def _primary_code(text):
    """取一段预期里第一个 3 位状态码（限定 200/4xx/5xx）。"""
    m = re.search(r"\b(200|4\d\d|5\d\d)\b", text or "")
    return m.group(1) if m else ""


def build_messages(contract_text, existing, num):
    ex = "、".join(existing[:20]) if existing else "（无）"
    user = (
        "接口契约如下：\n\n%s\n\n"
        "已有的手工用例标题（请尽量补它没覆盖到的点，不要照抄标题）：%s\n\n"
        "请生成 %d 条测试用例，覆盖正常、边界、异常三类；至少包含：正常推理、空请求体、"
        "请求体超限(413)、方法不对(405)、路径不存在(404)、后端不可用(503/502/504)、"
        "非图片文件(400)、健康检查等契约内场景。\n"
        "输出 JSON 数组，每条是对象，字段固定为：\n"
        '{"id":"AI-01","title":"简短标题","category":"正常|边界|异常",'
        '"step":"请求方法与输入（如 GET /health 或 POST /predict 11MB）","expected":"预期状态码与关键字段"}\n'
        "要求：id 连续不重复；每条 expected 写到具体状态码或关键字段；不要输出 JSON 以外的内容。"
        % (contract_text, ex, num)
    )
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]


def call_llm(messages, cfg, timeout=120):
    """非流式调用 /chat/completions，返回 content 文本。失败抛 RuntimeError（含脱敏后的原因）。"""
    key = cfg.get("api_key")
    if not key:
        raise RuntimeError("未配置 api_key（CASE_GEN_API_KEY 或 --config）")
    base = cfg["base_url"].rstrip("/")
    payload = {"model": cfg["model"], "temperature": 0.2, "messages": messages}
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    last = ""
    for attempt in range(3):
        req = urllib.request.Request(
            base + "/chat/completions", data=body, method="POST",
            headers={"Content-Type": "application/json", "Authorization": "Bearer " + key})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = json.loads(r.read().decode("utf-8"))
            return data["choices"][0]["message"]["content"]
        except urllib.error.HTTPError as e:
            code = e.code
            detail = ""
            try:
                detail = e.read().decode("utf-8", "ignore")[:200]
            except Exception:
                pass
            try:
                e.close()
            except Exception:
                pass
            last = "HTTP %s %s" % (code, detail)
            if code == 429 and attempt < 2:
                time.sleep(3 * (attempt + 1))
                continue
            break
        except Exception as e:
            last = "%s: %s" % (type(e).__name__, str(e)[:160])
            break
    raise RuntimeError("模型调用失败：%s" % last)


def extract_json_array(text):
    """从模型返回里抽第一个 JSON 数组；兼容 ```json 代码块与前后说明文字。"""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("模型返回为空")
    s = text.strip()
    s = re.sub(r"^```(?:json)?\s*", "", s)
    s = re.sub(r"\s*```\s*$", "", s)
    i, j = s.find("["), s.rfind("]")
    if i < 0 or j <= i:
        raise ValueError("返回里没有 JSON 数组（[]）")
    arr = json.loads(s[i:j + 1])
    if not isinstance(arr, list):
        raise ValueError("解析结果不是数组")
    return arr


def validate_cases(arr):
    """逐条校验字段与类别，返回 (有效用例列表, 错误说明列表)。不改入参。"""
    valid, errors = [], []
    for idx, item in enumerate(arr, 1):
        if not isinstance(item, dict):
            errors.append("第 %d 条不是对象" % idx)
            continue
        miss = [k for k in REQUIRED_FIELDS
                if k not in item or not str(item.get(k, "")).strip()]
        if miss:
            errors.append("第 %d 条缺字段：%s" % (idx, ",".join(miss)))
            continue
        cat = CAT_ALIASES.get(str(item["category"]).strip())
        if not cat:
            errors.append("第 %d 条类别非法：%s" % (idx, item["category"]))
            continue
        clean = {k: str(item[k]).strip() for k in REQUIRED_FIELDS}
        clean["category"] = cat
        valid.append(clean)
    return valid, errors


def dedupe(cases):
    """按规范化后的 title 去重（保留第一条），返回 (去重后列表, 重复条数)。"""
    seen, out = set(), []
    for c in cases:
        key = re.sub(r"\s+", "", c["title"]).lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(c)
    return out, len(cases) - len(out)


def code_coverage(cases):
    """统计用例文本覆盖了契约里 10 个错误码中的哪几个。"""
    text = "\n".join(c.get("step", "") + " " + c.get("expected", "") for c in cases)
    covered = [c for c in KNOWN_CODES if re.search(r"(?<!\d)%s(?!\d)" % c, text)]
    return covered, [c for c in KNOWN_CODES if c not in covered]


def evaluate(raw, existing=None):
    """对模型返回的原始数组做校验、去重、覆盖统计与人工用例冲突检查。

    existing 可传标题字符串列表，或 parse_existing 产出的 {"title","expected"} 列表；
    同标题时比较「生成 expected 的第一个状态码」与「人工用例 expected 的第一个状态码」，
    不一致记为冲突（只比状态码，不判语义对错）。
    """
    valid, errors = validate_cases(raw)
    uniq, dup_n = dedupe(valid)
    cat_counts = {c: sum(1 for x in uniq if x["category"] == c) for c in CATS}
    covered, uncovered = code_coverage(uniq)
    existing_rows = []
    for e in (existing or []):
        if isinstance(e, dict):
            existing_rows.append({"title": e.get("title", ""), "expected": e.get("expected", "")})
        else:
            existing_rows.append({"title": str(e), "expected": ""})
    by_title = {}
    for r in existing_rows:
        by_title.setdefault(re.sub(r"\s+", "", r["title"]).lower(), r)
    overlap, conflicts = [], []
    for c in uniq:
        r = by_title.get(re.sub(r"\s+", "", c["title"]).lower())
        if not r:
            continue
        overlap.append(c["title"])
        g, m = _primary_code(c["expected"]), _primary_code(r["expected"])
        if g and m and g != m:
            conflicts.append({"id": c["id"], "title": c["title"],
                              "generated": g, "manual": m})
    return {
        "raw_count": len(raw), "valid_count": len(valid), "dup_count": dup_n,
        "unique_count": len(uniq), "errors": errors, "cat_counts": cat_counts,
        "missing_cats": [c for c in CATS if cat_counts[c] == 0],
        "covered_codes": covered, "uncovered_codes": uncovered,
        "code_coverage": round(len(covered) / len(KNOWN_CODES) * 100, 1),
        "overlap_with_existing": overlap, "conflicts_with_existing": conflicts,
        "cases": uniq,
    }


def build_report(res, meta):
    L = ["# 大模型生成接口测试用例 · 评估报告\n"]
    L.append("模型：`%s`　生成时间：%s　要求条数：%d\n" % (meta["model"], meta["time"], meta["num"]))
    L.append("契约：`%s`　已有手工用例标题：%d 条\n" % (meta["contract"], meta["existing_n"]))
    L.append("## 一、格式与去重\n")
    L.append("| 项 | 数值 |\n|---|---|")
    L.append("| 模型返回条数 | %d |" % res["raw_count"])
    L.append("| 字段与类别合法 | %d |" % res["valid_count"])
    L.append("| 标题重复（已去重） | %d |" % res["dup_count"])
    L.append("| 有效用例 | %d |" % res["unique_count"])
    if res["errors"]:
        L.append("\n校验错误（前 10 条）：\n")
        for e in res["errors"][:10]:
            L.append("- " + e)
    L.append("")
    L.append("## 二、类别覆盖\n")
    L.append("| 类别 | 条数 |\n|---|---|")
    for c in CATS:
        L.append("| %s | %d |" % (c, res["cat_counts"][c]))
    L.append("")
    if res["missing_cats"]:
        L.append("缺失类别：%s\n" % "、".join(res["missing_cats"]))
    L.append("## 三、错误码覆盖（契约共 %d 个）\n" % len(KNOWN_CODES))
    L.append("- 已覆盖（%d 个）：%s" % (len(res["covered_codes"]),
                                 "、".join(res["covered_codes"]) or "无"))
    L.append("- 未覆盖（%d 个）：%s\n" % (len(res["uncovered_codes"]),
                                   "、".join(res["uncovered_codes"]) or "无"))
    L.append("覆盖率为 %.1f%%（只做文本匹配：用例的 step/expected 里出现该状态码即算覆盖，不代表已执行验证）。\n"
             % res["code_coverage"])
    L.append("与已有手工用例标题重复：%d 条%s\n" %
             (len(res["overlap_with_existing"]),
              "（" + "、".join(res["overlap_with_existing"][:5]) + "）" if res["overlap_with_existing"] else ""))
    conflicts = res.get("conflicts_with_existing") or []
    L.append("## 三点五、与人工用例的预期状态码冲突（自动比对）\n")
    if conflicts:
        L.append("同标题用例中，生成 expected 的首个状态码与人工用例不一致的有 **%d 条**：\n" % len(conflicts))
        L.append("| 生成编号 | 标题 | 模型 expected 状态码 | 人工用例状态码 |\n|---|---|---|---|")
        for c in conflicts:
            L.append("| %s | %s | %s | %s |" % (c["id"], c["title"], c["generated"], c["manual"]))
        L.append("\n这类条目是人工复核的第一优先级：以契约与已有实测为准，不直接采信模型输出。\n")
    else:
        L.append("同标题用例中，生成与人工的预期状态码没有冲突（仅比对首个状态码，不等于语义全对）。\n")
    L.append("## 四、生成用例清单\n")
    L.append("| 编号 | 类别 | 标题 | 步骤 | 预期 |\n|---|---|---|---|---|")
    for c in res["cases"]:
        L.append("| %s | %s | %s | %s | %s |" %
                 (c["id"], c["category"], c["title"].replace("|", "/"),
                  c["step"].replace("|", "/"), c["expected"].replace("|", "/")))
    L.append("")
    L.append("## 五、边界与说明\n")
    L.append("- 这些用例是模型根据契约文本生成的**草案**，只做了字段校验、去重和错误码文本覆盖统计，**没有逐条对服务执行**；"
             "不能把「生成 12 条」说成「验证 12 条」。")
    L.append("- 模型可能生成契约里没有的细节或重复语义（标题不同但步骤相同），需要人工复核后再并入 `测试/测试用例.md`；"
             "本次结果未改原有 20 条手工用例与实测记录。")
    L.append("- 生成质量受模型与提示词影响，只记录这一次运行，不做「比人工更好」的结论。\n")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description="用大模型按接口契约生成测试用例并校验")
    ap.add_argument("--config", default=None, help="含 api_key/base_url/model 的 JSON")
    ap.add_argument("--contract", default=os.path.join(ROOT, "项目文档", "接口契约.md"))
    ap.add_argument("--existing", default=os.path.join(ROOT, "测试", "测试用例.md"))
    ap.add_argument("--num", type=int, default=12)
    ap.add_argument("--out", default=os.path.join(ROOT, "测试", "AI生成测试用例.json"))
    ap.add_argument("--report", default=os.path.join(ROOT, "测试", "AI生成测试用例评估.md"))
    ap.add_argument("--dry-run", action="store_true", help="不调模型，只打印提示词长度")
    args = ap.parse_args()

    contract = open(args.contract, encoding="utf-8").read()
    existing_rows = existing_cases(args.existing)
    existing = [r["title"] for r in existing_rows]
    messages = build_messages(contract, existing, args.num)
    if args.dry_run:
        print("契约 %d 字，已有标题 %d 条，提示词总长 %d 字" %
              (len(contract), len(existing), sum(len(m["content"]) for m in messages)))
        return
    cfg = load_cfg(args.config)
    print("调用模型：%s（%s），要求生成 %d 条…" % (cfg["model"], cfg["base_url"], args.num))
    t0 = time.time()
    content = call_llm(messages, cfg)
    sec = round(time.time() - t0, 2)
    raw = extract_json_array(content)
    res = evaluate(raw, existing_rows)
    meta = {"model": cfg["model"], "time": time.strftime("%Y-%m-%d %H:%M:%S"),
            "num": args.num, "contract": _display_path(args.contract),
            "existing_n": len(existing), "elapsed_s": sec}

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump({"meta": meta, "evaluation": {k: v for k, v in res.items() if k != "cases"},
                   "cases": res["cases"]}, f, ensure_ascii=False, indent=2)
    with open(args.report, "w", encoding="utf-8") as f:
        f.write(build_report(res, meta))

    print("耗时 %.2fs ｜ 返回 %d ｜ 合法 %d ｜ 去重后 %d ｜ 类别 %s ｜ 错误码覆盖 %s（%.1f%%）" %
          (sec, res["raw_count"], res["valid_count"], res["unique_count"],
           res["cat_counts"], "".join(res["covered_codes"]), res["code_coverage"]))
    print("已写：%s / %s" % (args.out, args.report))


if __name__ == "__main__":
    main()
