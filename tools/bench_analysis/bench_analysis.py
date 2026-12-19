#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""电机/电驱台架测试数据分析与可视化（Python + pytest + matplotlib）。

输入：CSV，列 time_s, rpm_cmd, rpm, torque_nm, current_a, temp_c（或 --simulate 生成固定种子的
      60 s 合成台架工况，注入 4 类异常：超温、过流、转速跟踪超差、转矩过载）。
处理：数据完整性检查 -> 4 条判据逐样本判定 + 区间/峰值汇总 -> matplotlib 四联图 -> Markdown + JSON 报告。
说明：合成数据只用于验证分析/判定/出图链路，不代表任何真实电机或台架实测结果。
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import random
import sys

COLUMNS = ("time_s", "rpm_cmd", "rpm", "torque_nm", "current_a", "temp_c")

# 判据阈值（可按项目标定）
TEMP_LIMIT = 85.0        # °C
CURRENT_LIMIT = 12.0     # A
TORQUE_LIMIT = 6.0       # N·m
TRACK_MIN_RPM = 500.0    # 低于此转速不计跟踪误差
TRACK_LIMIT = 0.05       # 5%
STEADY_MAX_STEP = 2.0    # 相邻采样命令转速变化 <= 2 rpm 视为稳态平台
MAX_GAP_S = 0.1          # 采样间隔上限


# ------------------------------------------------------------------ 合成台架数据

def _command_profile(t: float) -> float:
    """60 s 工况：多段升速 + 平台，平台段用于稳态跟踪与超温/过流观测。"""
    points = [
        (0.0, 0.0), (4.0, 3000.0), (14.0, 3000.0), (18.0, 6000.0), (33.0, 6000.0),
        (37.0, 2000.0), (46.0, 2000.0), (50.0, 5000.0), (60.0, 5000.0),
    ]
    for (t0, v0), (t1, v1) in zip(points, points[1:]):
        if t0 <= t <= t1:
            return v0 + (v1 - v0) * (t - t0) / (t1 - t0) if t1 > t0 else v1
    return points[-1][1]


def simulate(seed: int = 20261219, duration: float = 60.0, dt: float = 0.02, inject: bool = True):
    """生成固定种子的台架工况；inject=True 时在 4 个窗口注入 4 类异常。"""
    rng = random.Random(seed)
    steps = int(round(duration / dt))
    rows = []
    rpm_actual = 0.0
    temp = 30.0
    for i in range(steps + 1):
        t = round(i * dt, 3)
        rpm_cmd = _command_profile(t)
        # 一阶跟随（tau=0.08 s）+ 测速噪声
        tau = 0.08
        rpm_actual += (rpm_cmd - rpm_actual) * min(1.0, dt / tau)
        rpm = rpm_actual + rng.gauss(0.0, 12.0)
        # 负载转矩 = 摩擦 + 惯量项；电流 = 转矩 / kt + 噪声
        if i == 0:
            dcmd = 0.0
        else:
            dcmd = (rpm_cmd - rows[-1]["rpm_cmd"]) / dt
        # 对斜坡段的起点做平滑，避免折线拐点处加速度尖峰
        accel = max(-900.0, min(900.0, dcmd))
        torque = 0.35 + 0.00010 * max(rpm_cmd, 0.0) + 0.00040 * accel + rng.gauss(0.0, 0.03)
        current = max(0.0, torque / 0.15 + rng.gauss(0.0, 0.08))
        # 温度：I^2 发热 - 散热
        temp += (0.02 * current * current - 0.0427 * (temp - 30.0)) * dt
        row = {
            "time_s": t, "rpm_cmd": round(rpm_cmd, 2), "rpm": round(rpm, 1),
            "torque_nm": round(torque, 3), "current_a": round(current, 3), "temp_c": round(temp, 2),
        }
        # 采样后对注入窗口叠加异常（保证判据能读到超限值）
        if inject:
            if 27.0 <= t <= 30.0:          # A1 超温：+48 °C 阶跃（冷却回路故障）
                row["temp_c"] = round(row["temp_c"] + 48.0, 2)
            elif 39.6 <= t <= 40.4:        # A2 过流：母线电流尖峰 15 A
                row["current_a"] = round(15.0 + rng.gauss(0.0, 0.1), 3)
            elif 52.0 <= t <= 55.0:        # A3 转速跟踪超差：实际转速掉 12%
                row["rpm"] = round(row["rpm"] * 0.88, 1)
            elif 43.0 <= t <= 43.5:        # A4 转矩过载：+6.4 N·m 冲击
                row["torque_nm"] = round(row["torque_nm"] + 6.4, 3)
        rows.append(row)
    return rows


# ------------------------------------------------------------------ CSV 读写

def write_csv(rows, path: str) -> None:
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(COLUMNS))
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row[key] for key in COLUMNS})


def load_csv(path: str):
    rows = []
    with open(path, encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        missing = [c for c in COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError("CSV 缺少列：%s" % ", ".join(missing))
        for lineno, raw in enumerate(reader, 2):
            try:
                rows.append({key: float(raw[key]) for key in COLUMNS})
            except (TypeError, ValueError):
                raise ValueError("CSV 第 %d 行无法解析为数值" % lineno)
    if not rows:
        raise ValueError("CSV 没有数据行")
    return rows


# ------------------------------------------------------------------ 判定

def check_integrity(rows) -> dict:
    """采样完整性：非空、时间单调、无缺口、无 NaN/Inf。"""
    issues = []
    if not rows:
        return {"ok": False, "issues": ["无数据行"]}
    for i, row in enumerate(rows):
        for key in COLUMNS:
            value = row.get(key)
            if value is None or not math.isfinite(float(value)):
                issues.append("第 %d 行 %s 非有限值" % (i, key))
                break
        if len(issues) >= 5:
            break
    gaps = 0
    for prev, cur in zip(rows, rows[1:]):
        dt = cur["time_s"] - prev["time_s"]
        if dt <= 0:
            issues.append("时间非递增：t=%.3f 之后为 %.3f" % (prev["time_s"], cur["time_s"]))
            break
        if dt > MAX_GAP_S:
            gaps += 1
    if gaps:
        issues.append("存在 %d 处采样缺口（间隔 > %.2f s）" % (gaps, MAX_GAP_S))
    return {"ok": not issues, "issues": issues[:8]}


def steady_flags(rows):
    flags = [False] * len(rows)
    for i in range(1, len(rows)):
        flags[i] = abs(rows[i]["rpm_cmd"] - rows[i - 1]["rpm_cmd"]) <= STEADY_MAX_STEP
    return flags


def _rule_meta():
    return (
        {"id": "R1", "name": "超温", "criterion": "temp_c > %.0f °C" % TEMP_LIMIT, "unit": "°C"},
        {"id": "R2", "name": "过流", "criterion": "current_a > %.0f A" % CURRENT_LIMIT, "unit": "A"},
        {"id": "R3", "name": "转速跟踪超差",
         "criterion": "稳态且 rpm_cmd >= %.0f rpm 时 |rpm-rpm_cmd|/rpm_cmd > %.0f%%" % (TRACK_MIN_RPM, TRACK_LIMIT * 100),
         "unit": "%"},
        {"id": "R4", "name": "转矩过载", "criterion": "|torque_nm| > %.0f N·m" % TORQUE_LIMIT, "unit": "N·m"},
    )


def evaluate_rules(rows):
    """返回每条规则的命中样本数、首末时间与峰值；passed=True 表示零命中。"""
    steady = steady_flags(rows)
    meta = _rule_meta()
    hits = {
        "R1": [(i, r["temp_c"]) for i, r in enumerate(rows) if r["temp_c"] > TEMP_LIMIT],
        "R2": [(i, r["current_a"]) for i, r in enumerate(rows) if r["current_a"] > CURRENT_LIMIT],
        "R3": [(i, abs(r["rpm"] - r["rpm_cmd"]) / r["rpm_cmd"] * 100.0)
               for i, r in enumerate(rows)
               if steady[i] and r["rpm_cmd"] >= TRACK_MIN_RPM
               and abs(r["rpm"] - r["rpm_cmd"]) / r["rpm_cmd"] > TRACK_LIMIT],
        "R4": [(i, r["torque_nm"]) for i, r in enumerate(rows) if abs(r["torque_nm"]) > TORQUE_LIMIT],
    }
    results = []
    for item in meta:
        rid = item["id"]
        found = hits[rid]
        times = [rows[i]["time_s"] for i, _ in found]
        peak = max((value for _, value in found), default=None)
        results.append(dict(item, hits=len(found),
                            first_time=times[0] if times else None,
                            last_time=times[-1] if times else None,
                            peak=round(peak, 3) if peak is not None else None,
                            passed=not found))
    return results


def key_metrics(rows):
    steady = steady_flags(rows)
    peak_rpm = max(r["rpm"] for r in rows)
    peak_cmd = max(r["rpm_cmd"] for r in rows)
    errors = [abs(r["rpm"] - r["rpm_cmd"]) / r["rpm_cmd"] * 100.0 for i, r in enumerate(rows)
              if steady[i] and r["rpm_cmd"] >= TRACK_MIN_RPM]
    return {
        "samples": len(rows),
        "duration_s": round(rows[-1]["time_s"] - rows[0]["time_s"], 2),
        "rate_hz": round((len(rows) - 1) / (rows[-1]["time_s"] - rows[0]["time_s"]), 1)
        if rows[-1]["time_s"] > rows[0]["time_s"] else None,
        "peak_rpm_cmd": round(peak_cmd, 1),
        "peak_rpm": round(peak_rpm, 1),
        "steady_tracking_err_max_pct": round(max(errors), 2) if errors else 0.0,
        "steady_samples": len(errors),
        "peak_torque_nm": round(max(abs(r["torque_nm"]) for r in rows), 3),
        "peak_current_a": round(max(r["current_a"] for r in rows), 3),
        "peak_temp_c": round(max(r["temp_c"] for r in rows), 2),
        "temp_start_c": round(rows[0]["temp_c"], 2),
    }


# ------------------------------------------------------------------ 出图

def plot_charts(rows, rules, out_png: str):
    """四联图：转速跟踪 / 转矩 / 电流 / 温度，命中区间用浅红底标出。"""
    os.environ.setdefault("MPLBACKEND", "Agg")
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    times = [r["time_s"] for r in rows]
    fig, axes = plt.subplots(4, 1, figsize=(11, 8.5), sharex=True)
    panels = [
        ("Speed tracking [rpm]", [("rpm_cmd", "command", "--"), ("rpm", "actual", "-")], None),
        ("Torque [N.m]", [("torque_nm", "torque", "-")], [("R4", TORQUE_LIMIT), ("R4", -TORQUE_LIMIT)]),
        ("Current [A]", [("current_a", "current", "-")], [("R2", CURRENT_LIMIT)]),
        ("Temperature [C]", [("temp_c", "winding temp", "-")], [("R1", TEMP_LIMIT)]),
    ]
    by_id = {rule["id"]: rule for rule in rules}
    for ax, (title, series, limits) in zip(axes, panels):
        for key, label, style in series:
            ax.plot(times, [r[key] for r in rows], style, linewidth=1.0, label=label)
        for rule_id, value in limits or []:
            ax.axhline(value, color="#c0392b", linestyle=":", linewidth=1.0, label="limit %.1f" % value)
        for rule_id in {rid for rid, _ in (limits or [])} | ({"R3"} if "Speed" in title else set()):
            rule = by_id.get(rule_id)
            if rule and rule["hits"]:
                ax.axvspan(rule["first_time"], rule["last_time"], color="#e74c3c", alpha=0.15)
        ax.set_title(title, fontsize=9, loc="left")
        ax.grid(True, alpha=0.3)
        ax.legend(loc="upper right", fontsize=7, ncol=3)
        ax.tick_params(labelsize=8)
    axes[-1].set_xlabel("time [s]", fontsize=9)
    fig.suptitle("Motor bench telemetry - rule evaluation (synthetic demo data)", fontsize=11)
    fig.tight_layout(rect=(0, 0, 1, 0.97))
    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
    fig.savefig(out_png, dpi=110)
    plt.close(fig)
    return out_png


# ------------------------------------------------------------------ 报告

def render_report(source: str, rows, integrity, rules, metrics, chart_name: str) -> str:
    failed = [r for r in rules if not r["passed"]]
    lines = [
        "# 台架测试数据分析报告", "",
        "- 数据来源：%s" % source,
        "- 样本数：%d，时长：%.2f s，平均采样率：%s Hz" % (metrics["samples"], metrics["duration_s"], metrics["rate_hz"]),
        "- 数据完整性：%s" % ("通过" if integrity["ok"] else "不通过（%s）" % "；".join(integrity["issues"])),
        "- 规则命中：%d / %d 条（%s）" % (len(failed), len(rules), "、".join(r["name"] for r in failed) or "无"),
        "",
        "## 关键指标", "",
        "| 指标 | 数值 |", "|---|---|",
        "| 命令转速峰值 | %.1f rpm |" % metrics["peak_rpm_cmd"],
        "| 实际转速峰值 | %.1f rpm |" % metrics["peak_rpm"],
        "| 稳态跟踪误差峰值 | %.2f %%（稳态样本 %d 个） |" % (metrics["steady_tracking_err_max_pct"], metrics["steady_samples"]),
        "| 峰值转矩（绝对值） | %.3f N·m |" % metrics["peak_torque_nm"],
        "| 峰值电流 | %.3f A |" % metrics["peak_current_a"],
        "| 峰值温度 | %.2f °C（起始 %.2f °C） |" % (metrics["peak_temp_c"], metrics["temp_start_c"]),
        "",
        "## 规则结果", "",
        "| 规则 | 判据 | 命中样本 | 首次 / 末次命中 (s) | 峰值 | 结论 |", "|---|---|---|---|---|---|",
    ]
    for r in rules:
        span = "%.2f / %.2f" % (r["first_time"], r["last_time"]) if r["hits"] else "-"
        peak = "%s %s" % (r["peak"], r["unit"]) if r["peak"] is not None else "-"
        criterion = r["criterion"].replace("|", "\\|")
        lines.append("| %s %s | %s | %d | %s | %s | %s |" % (
            r["id"], r["name"], criterion, r["hits"], span, peak, "❌ 超限" if not r["passed"] else "✅ 通过"))
    lines += ["", "## 图表", "", "![台架四联图](%s)" % chart_name, ""]
    intervals = [r for r in rules if r["hits"]]
    if intervals:
        lines += ["## 异常区间", ""]
        for r in intervals:
            lines.append("- **%s %s**：%.2f s – %.2f s，共 %d 个采样点，峰值 %s %s" % (
                r["id"], r["name"], r["first_time"], r["last_time"], r["hits"], r["peak"], r["unit"]))
        lines.append("")
    lines += [
        "## 边界", "",
        "- 判据阈值写在 `bench_analysis.py` 顶部常量（85 °C / 12 A / 6 N·m / 5 % / 500 rpm / 2 rpm 稳态），换项目需重新标定；",
        "- `--simulate` 为固定种子合成工况，用于验证分析链路，不代表真实电机或台架实测；真实台架数据用 `--csv` 读入同名列；",
        "- 只做数据分析与规则判定，不做 HIL / CAN 采集、不控制台架。",
    ]
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ CLI

def build_parser():
    parser = argparse.ArgumentParser(description="电机台架测试数据分析与可视化")
    parser.add_argument("--csv", help="输入 CSV（列：%s）" % ",".join(COLUMNS))
    parser.add_argument("--simulate", action="store_true", help="使用固定种子的合成台架工况")
    parser.add_argument("--seed", type=int, default=20261219)
    parser.add_argument("--out", help="Markdown 报告路径")
    parser.add_argument("--json", dest="json_out", help="JSON 结果路径")
    parser.add_argument("--charts", help="四联图 PNG 路径")
    parser.add_argument("--strict", action="store_true", help="有规则命中时退出码 1")
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if not args.csv and not args.simulate:
        print("请指定 --csv 或 --simulate", file=sys.stderr)
        return 2
    try:
        if args.csv:
            rows = load_csv(args.csv)
            source = "CSV：%s" % os.path.basename(args.csv)
        else:
            rows = simulate(seed=args.seed)
            source = "合成台架工况（seed=%d，含 4 类注入异常）" % args.seed
    except (OSError, ValueError) as exc:
        print("读取失败：%s" % exc, file=sys.stderr)
        return 2
    integrity = check_integrity(rows)
    rules = evaluate_rules(rows)
    metrics = key_metrics(rows)
    chart_name = os.path.basename(args.charts) if args.charts else ""
    if args.charts:
        plot_charts(rows, rules, args.charts)
    report = render_report(source, rows, integrity, rules, metrics, chart_name or "-")
    if args.out:
        with open(args.out, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(report)
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"source": source, "integrity": integrity, "metrics": metrics,
                       "rules": rules}, fh, ensure_ascii=False, indent=2)
    failed = [r for r in rules if not r["passed"]]
    print("样本 %d，规则命中 %d/%d：%s" % (len(rows), len(failed), len(rules), "、".join(r["name"] for r in failed) or "无"))
    return 1 if (args.strict and failed) else 0


if __name__ == "__main__":
    sys.exit(main())
