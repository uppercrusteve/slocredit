#!/usr/bin/env python
"""slocredit: 离线、确定性的 SLO 错误预算与多窗口燃烧率告警规划算术。

子命令：
  budget  给定 SLO 目标、统计窗口与 good/total 事件，算错误预算消耗、剩余、burn rate 与预计耗尽时间
  burn    给定 SLO 目标与预算窗口，生成 3 条多窗口多燃烧率告警的阈值/耗尽时间规划表

纯标准库、不联网、不调用模型、不解析 Prometheus。只做给定输入下的算术，不替代真实监控与事故判断。
"""

from __future__ import annotations

import argparse
import json
import math
import sys

__version__ = "0.1.0"
# Google SRE Workbook 风格的三档多窗口多燃烧率启发式（非任何厂商产品规则）。
# (name, burn_rate, long_window_hours, short_window_hours, severity)
DEFAULT_RULES = (
    ("fast_burn", 14.4, 1.0, 5.0 / 60.0, "PAGE"),
    ("medium_burn", 6.0, 6.0, 0.5, "PAGE"),
    ("slow_burn", 1.0, 72.0, 6.0, "TICKET"),
)
ASSUMPTIONS = [
    "只做给定目标/窗口/事件数下的确定性算术；不拉取监控数据、不评估 SLI 是否真实反映用户体验",
    "错误预算 = total × (1 - target)；good/total 是同一统计窗口内的请求/事件（或分钟）口径，target 用百分数",
    "burn rate = 当前错误率 / 允许错误率；在整段窗口上等于预算已消耗比例（1x 意味着刚好按预算上限花完）",
    "耗尽时间 = 剩余可坏事件数 / 当前平均每小时坏事件数；假设当前速率恒定，只作规划提示，不预测未来",
]


class InputError(ValueError):
    pass


def _check_target_window(target: float, window: float):
    if not math.isfinite(target) or not (0.0 < target < 100.0):
        raise InputError("target 必须在 (0, 100) 内（百分数，如 99.9）")
    if not math.isfinite(window) or window <= 0:
        raise InputError("window 必须为正数（天）")


def budget(
    target: float, window: float, good: float, total: float, unit: str = "events"
) -> dict:
    """给定目标、窗口天数与 good/total，返回错误预算与燃烧率指标。"""
    _check_target_window(target, window)
    for name, val in (("good", good), ("total", total)):
        if not math.isfinite(val) or val < 0:
            raise InputError(f"{name} 必须是非负有限数")
    if total <= 0:
        raise InputError("total 必须为正数")
    if good > total:
        raise InputError("good 不能大于 total")
    if not unit.strip():
        raise InputError("unit 不能为空")
    slo = target / 100.0
    budget_fraction = 1.0 - slo
    bad = total - good
    error_ratio = bad / total
    allowed_bad = total * budget_fraction
    sli_pct = good / total * 100.0
    burn_rate = error_ratio / budget_fraction
    consumed_pct = burn_rate * 100.0
    remaining_bad = allowed_bad - bad
    remaining_pct = 100.0 - consumed_pct
    exhausted = consumed_pct >= 100.0 - 1e-12
    slo_met = sli_pct >= target - 1e-12
    window_hours = window * 24.0
    if remaining_bad <= 0:
        hours_to_exhaustion = 0.0
    elif bad == 0:
        hours_to_exhaustion = None
    else:
        hours_to_exhaustion = remaining_bad / (bad / window_hours)
    return {
        "tool": "slocredit",
        "version": __version__,
        "command": "budget",
        "inputs": {
            "target": target,
            "window_days": window,
            "good": good,
            "total": total,
            "unit": unit,
        },
        "sli_pct": sli_pct,
        "error_ratio": error_ratio,
        "bad": bad,
        "allowed_bad": allowed_bad,
        "remaining_bad": remaining_bad,
        "burn_rate": burn_rate,
        "consumed_pct": consumed_pct,
        "remaining_pct": remaining_pct,
        "exhausted": exhausted,
        "slo_met": slo_met,
        "status": "EXHAUSTED" if exhausted else "HEALTHY",
        "hours_to_exhaustion_at_current_rate": hours_to_exhaustion,
        "window_hours": window_hours,
        "assumptions": ASSUMPTIONS,
    }


def burn_plan(target: float, window: float, unit: str = "events") -> dict:
    """计算 3 条多窗口多燃烧率告警的阈值、消耗预算比例与耗尽时间。"""
    _check_target_window(target, window)
    if not unit.strip():
        raise InputError("unit 不能为空")
    slo = target / 100.0
    budget_fraction = 1.0 - slo
    window_hours = window * 24.0
    allowed_bad_time_minutes = window_hours * 60.0 * budget_fraction
    alerts = []
    for name, rate, long_h, short_h, severity in DEFAULT_RULES:
        threshold = rate * budget_fraction
        consumed_pct = rate * long_h / window_hours * 100.0
        exhaust_h = window_hours / rate
        alerts.append(
            {
                "name": name,
                "burn_rate": rate,
                "long_window_hours": long_h,
                "short_window_hours": short_h,
                "error_ratio_threshold": threshold,
                "error_ratio_threshold_pct": threshold * 100.0,
                "budget_consumed_pct_if_sustained_for_long_window": consumed_pct,
                "time_to_exhaust_full_budget_hours": exhaust_h,
                "severity": severity,
            }
        )
    return {
        "tool": "slocredit",
        "version": __version__,
        "command": "burn",
        "inputs": {"target": target, "window_days": window, "unit": unit},
        "budget_fraction": budget_fraction,
        "budget_fraction_pct": budget_fraction * 100.0,
        "window_hours": window_hours,
        "allowed_bad_time_minutes": allowed_bad_time_minutes,
        "alerts": alerts,
        "assumptions": ASSUMPTIONS,
    }


def _pct(x, digits=4) -> str:
    return f"{x:.{digits}f}%"


def format_budget(r: dict) -> str:
    i = r["inputs"]
    unit = i["unit"]
    lines = [
        f"slocredit · SLO 错误预算 | {r['status']}",
        f"目标 {i['target']:g}%（{i['window_days']:g} 天）| good/total = {i['good']:g}/{i['total']:g} {unit} | 达成 SLI {_pct(r['sli_pct'])}",
        f"坏事件 {r['bad']:g} {unit}（错误率 {_pct(r['error_ratio'] * 100)}）| 允许坏 {r['allowed_bad']:.4f} {unit}",
        f"预算已用 {r['consumed_pct']:.2f}%（burn rate {r['burn_rate']:.4f}x）| 剩余 {r['remaining_bad']:.4f} {unit}（{r['remaining_pct']:.2f}%）",
        f"SLO 达标: {'是' if r['slo_met'] else '否'} | 预算耗尽: {'是' if r['exhausted'] else '否'}",
    ]
    h = r["hours_to_exhaustion_at_current_rate"]
    if h is None:
        lines.append("当前没有坏事件；按当前速率不会耗尽预算。")
    elif h == 0.0:
        lines.append("预算已耗尽（或超过）；当前速率下预计耗尽时间为 0 小时。")
    else:
        lines.append(
            f"按当前平均速率（假设恒定）预计还可撑 {h:.2f} 小时（约 {h / 24.0:.2f} 天）耗尽全部预算。"
        )
    lines.append(
        "边界: 只算给定事件数；不评估 SLI 口径、流量波动、延迟长尾或告警噪声。"
    )
    return "\n".join(lines)


def format_burn(r: dict) -> str:
    i = r["inputs"]
    lines = [
        f"slocredit · 多窗口燃烧率告警规划 | 目标 {i['target']:g}% / 窗口 {i['window_days']:g} 天",
        f"错误预算比例 {r['budget_fraction_pct']:.4f}%（约 {r['allowed_bad_time_minutes']:.2f} 分钟/{i['window_days']:g} 天）",
        "",
        "档位            burn   长窗 / 短窗        错误率阈值    长窗耗尽预算    耗尽全部预算    级别",
    ]
    for a in r["alerts"]:
        lh = (
            f"{a['long_window_hours']:g}h"
            if a["long_window_hours"] >= 1
            else f"{a['long_window_hours'] * 60:g}m"
        )
        sh = (
            f"{a['short_window_hours']:g}h"
            if a["short_window_hours"] >= 1
            else f"{a['short_window_hours'] * 60:g}m"
        )
        eh = f"{a['time_to_exhaust_full_budget_hours']:.1f}h"
        lines.append(
            f"{a['name']:<14} {a['burn_rate']:>5.1f}x  {lh:>5} / {sh:<5}  {a['error_ratio_threshold_pct']:>9.4f}%  "
            f"{a['budget_consumed_pct_if_sustained_for_long_window']:>11.2f}%  {eh:>12}  {a['severity']}"
        )
    lines += [
        "",
        "边界: 规划启发式，不是 Prometheus/Alertmanager 配置，也不保证与任何厂商模板一致；请按真实流量与噪声调参并演练。",
    ]
    return "\n".join(lines)


def build_parser():
    p = argparse.ArgumentParser(
        prog="slocredit",
        description="离线 SLO 错误预算与多窗口燃烧率告警规划算术（确定性、标准库）。",
    )
    p.add_argument("--version", action="version", version=f"slocredit {__version__}")
    sub = p.add_subparsers(dest="command", required=True)
    b = sub.add_parser(
        "budget", help="按 good/total 事件与 SLO 目标计算错误预算消耗/剩余/burn rate"
    )
    b.add_argument(
        "--target", type=float, required=True, help="SLO 目标百分数，如 99.9"
    )
    b.add_argument("--window", type=float, default=30.0, help="统计窗口天数（默认 30）")
    b.add_argument(
        "--good", type=float, required=True, help="窗口内 good 事件数（或好分钟数）"
    )
    b.add_argument(
        "--total", type=float, required=True, help="窗口内 total 事件数（或总分钟数）"
    )
    b.add_argument(
        "--unit",
        default="events",
        help="显示单位（默认 events；可为 requests、minutes 等，仅展示）",
    )
    b.add_argument("--json", action="store_true")
    a = sub.add_parser("burn", help="生成多窗口多燃烧率告警的阈值与耗尽时间规划")
    a.add_argument(
        "--target", type=float, required=True, help="SLO 目标百分数，如 99.9"
    )
    a.add_argument("--window", type=float, default=30.0, help="预算窗口天数（默认 30）")
    a.add_argument("--unit", default="events", help="显示单位（默认 events）")
    a.add_argument("--json", action="store_true")
    return p


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass
    args = build_parser().parse_args(argv)
    try:
        if args.command == "budget":
            res = budget(args.target, args.window, args.good, args.total, args.unit)
            print(
                json.dumps(res, ensure_ascii=False, indent=2)
                if args.json
                else format_budget(res)
            )
        else:
            res = burn_plan(args.target, args.window, args.unit)
            print(
                json.dumps(res, ensure_ascii=False, indent=2)
                if args.json
                else format_burn(res)
            )
    except InputError as e:
        print(f"slocredit: 输入错误: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
