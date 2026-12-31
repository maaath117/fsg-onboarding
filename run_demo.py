#!/usr/bin/env python3
"""完整联调入口：跑 6 个合成员工，看路由 / 短路 / 降级 / 审计日志。

用法（在仓库根目录执行）：
    python run_demo.py
    python run_demo.py --log logs/audit.jsonl
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from agents.agent5_independent_review import AGENT_NAME as REVIEWER, OWNER
from skills.audit_logger import AuditLogger
from skills.orchestrator import Orchestrator

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"

STATUS_TEXT = {"ok": "ok", "unresolved": "unresolved", "error": "error"}


def load_json(name: str):
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


def main() -> None:
    parser = argparse.ArgumentParser(description="跨区域材料核对与一次告知")
    parser.add_argument("--log", default=str(ROOT / "logs" / "audit.jsonl"), help="审计日志输出路径（JSONL）")
    args = parser.parse_args()

    checklists = load_json("region_checklists.json")
    employees = load_json("employees.json")["employees"]
    packages = load_json("material_packages.json")["packages"]
    transfers = load_json("transfer_records.json")["transfers"]

    print(f"审计日志: {args.log}\n")

    rows = []
    for emp in employees:
        code = emp["emp_code"]
        summary = Orchestrator(AuditLogger(args.log)).run(
            emp,
            checklists=checklists,
            material_package=packages.get(code, {}),
            transfer_records=transfers.get(code, []),
        )
        rows.append(summary)

        print(
            f"=== {code} | 服务地区={emp['service_region']} | 客户总部={emp['client_hq_region']} "
            f"| 入职日期={emp['onboarding_date']} ==="
        )
        for agent_name, res in summary["agent_results"].items():
            reason = f"  reason={res.get('reason')}" if res.get("reason") else ""
            if agent_name == REVIEWER:
                reason += f"  Agent 5 · {OWNER} · {res.get('evidence', {}).get('rule', '未通过')}"
            print(f"  {agent_name:<24} {STATUS_TEXT.get(res['status'], res['status']):<12}{reason}")
        if summary["checklist_version"]:
            print(f"  锁定版本: {summary['checklist_version']}（生效日 {summary['effective_from']}）")
        else:
            print("  锁定版本: —")
        print(f"  → {summary['outcome']}: {summary['message']}\n")

    print("=" * 86)
    print(f"{'员工':<8}{'服务地区':<10}{'入职日期':<14}{'锁定版本':<14}{'结果'}")
    print("-" * 86)
    for s in rows:
        print(
            f"{s['employee_code']:<10}{s['service_region']:<12}{s['onboarding_date']:<16}"
            f"{(s['checklist_version'] or '—'):<16}{s['outcome']}"
        )

    results_path = ROOT / "logs" / "demo_results.json"
    results_path.parent.mkdir(exist_ok=True)
    results_path.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n完整结果已写入 {results_path}")


if __name__ == "__main__":
    main()
