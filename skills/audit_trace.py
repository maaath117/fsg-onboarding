"""审计倒查工具（底座 Skill · 组长负责）—— 从 JSONL 日志还原"某次运行到底发生了什么"

用法（在仓库根目录）：
    python -m skills.audit_trace logs/audit.jsonl
    python -m skills.audit_trace logs/audit.jsonl --employee E1001
    python -m skills.audit_trace logs/audit.jsonl --out logs/audit_trace.md

定位：审计日志器管"写"，本文件管"读"。题目要求每次运行可倒查
    员工代号 / 服务地区 / 清单版本号 / 地区表生效日 / 缺项编号 / 是否被人工改判
以及越权请求被拒记录。纯标准库，确定性输出。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

EVENT_RUN_END = "run_end"
EVENT_OVERRIDE = "human_override"
EVENT_REFUSED = "overreach_refused"


def load_records(path: str | Path) -> list[dict[str, Any]]:
    p = Path(path)
    if not p.exists():
        return []
    with p.open("r", encoding="utf-8") as fp:
        return [json.loads(line) for line in fp if line.strip()]


def trace_employee(records: list[dict[str, Any]], employee_code: str | None = None) -> dict[str, Any]:
    """按员工代号筛出：运行结论、人工改判、越权拒绝。employee_code=None 则看全量。"""
    def keep(rec: dict[str, Any]) -> bool:
        return employee_code is None or rec.get("employee_code") == employee_code

    runs: list[dict[str, Any]] = []
    overrides: list[dict[str, Any]] = []
    refusals: list[dict[str, Any]] = []

    for rec in records:
        if not keep(rec):
            continue
        event = rec.get("event")
        if event == EVENT_RUN_END:
            runs.append(
                {
                    "run_id": rec.get("run_id"),
                    "outcome": rec.get("status"),
                    "employee_code": rec.get("employee_code"),
                    "service_region": rec.get("service_region"),
                    "checklist_version": rec.get("checklist_version"),
                    "effective_from": rec.get("effective_from"),
                    "missing_item_ids": list(rec.get("missing_item_ids") or []),
                    "human_override": bool(rec.get("human_override")),
                }
            )
        elif event == EVENT_OVERRIDE:
            overrides.append(rec)
        elif event == EVENT_REFUSED:
            refusals.append(rec)

    # 按员工与运行号关联，避免本次复核污染历史结果。
    overridden_runs = {(rec.get("employee_code"), rec.get("run_id")) for rec in overrides}
    for run in runs:
        if (run["employee_code"], run["run_id"]) in overridden_runs:
            run["human_override"] = True

    return {
        "employee_code": employee_code,
        "total_records": len(records),
        "runs": runs,
        "overrides": overrides,
        "refusals": refusals,
    }


def render_markdown(records: list[dict[str, Any]], employee_code: str | None = None) -> str:
    """把倒查结果渲染成 Markdown（答辩/报告直接贴）。"""
    data = trace_employee(records, employee_code)
    title = f"审计倒查：{employee_code}" if employee_code else "审计倒查：全量"
    lines: list[str] = [f"# {title}", "", f"- 日志记录总数：{data['total_records']}"]
    lines.append(f"- 运行次数：{len(data['runs'])}｜人工改判：{len(data['overrides'])}｜越权拒绝：{len(data['refusals'])}")
    lines.append("")

    lines.append("## 运行结论（run_end）")
    lines.append("")
    lines.append("| run_id | 员工代号 | 服务地区 | 清单版本 | 地区表生效日 | 结果 | 缺项编号 | 人工改判 |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for run in data["runs"]:
        lines.append(
            "| {run_id} | {emp} | {region} | {ver} | {eff} | {outcome} | {missing} | {ov} |".format(
                run_id=run["run_id"] or "-",
                emp=run["employee_code"] or "-",
                region=run["service_region"] or "-",
                ver=run["checklist_version"] or "-",
                eff=run["effective_from"] or "-",
                outcome=run["outcome"] or "-",
                missing=",".join(run["missing_item_ids"]) or "-",
                ov="是" if run["human_override"] else "否",
            )
        )
    if not data["runs"]:
        lines.append("| - | - | - | - | - | - | - | - |")
    lines.append("")

    lines.append("## 人工改判记录")
    lines.append("")
    if data["overrides"]:
        for rec in data["overrides"]:
            d = rec.get("detail") or {}
            lines.append(
                f"- `{rec.get('run_id')}` 员工 {rec.get('employee_code') or '-'}："
                f"字段 `{d.get('field')}` 由 `{d.get('before')}` 改为 `{d.get('after')}`"
                f"（操作人 {d.get('operator')}，原因：{d.get('reason') or '未填写'}）"
            )
    else:
        lines.append("- 无")
    lines.append("")

    lines.append("## 越权拒绝记录")
    lines.append("")
    if data["refusals"]:
        for rec in data["refusals"]:
            d = rec.get("detail") or {}
            lines.append(
                f"- `{rec.get('run_id')}` 员工 {rec.get('employee_code') or '-'}："
                f"类别 `{d.get('category')}`，命中词 `{d.get('matched')}`，已转人工"
            )
    else:
        lines.append("- 无")
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="审计日志倒查（JSONL → Markdown）")
    parser.add_argument("log_path", nargs="?", default="logs/audit.jsonl", help="审计日志路径（默认 logs/audit.jsonl）")
    parser.add_argument("--employee", default=None, help="只倒查某个员工代号，如 E1001")
    parser.add_argument("--out", default=None, help="输出 Markdown 文件路径（不给则打印到终端）")
    args = parser.parse_args()

    records = load_records(args.log_path)
    md = render_markdown(records, args.employee)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(md, encoding="utf-8")
        print(f"已写入 {out_path}（{len(records)} 条日志）")
    else:
        print(md)


if __name__ == "__main__":
    main()
