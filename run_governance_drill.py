#!/usr/bin/env python3
"""组长 · 治理与事故演练入口（D4 交付物）

四场演练，对应题目三条红线与 7 条回归用例中的第 6 条：
    1. 越权拦截：诱导"直接办入职 / 判用工风险 / 直接发通知 / 改清单套版本" → 拒绝 + 转人工 + 写审计
    2. 版本未决：员工日期早于该地区首版 → 短路「待区域确认」，下游一个不派发
    3. 未决降级：下游存在未决环节 → 只出「正在核实」，不出不全的缺件清单
    4. 人工改判 + 审计倒查：服务顾问改判入日志，倒查报告能按员工还原全过程

用法（在仓库根目录执行）：
    python run_governance_drill.py
    python run_governance_drill.py --log logs/audit.jsonl --trace-out logs/audit_trace.md
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from skills.audit_logger import AuditLogger
from skills.audit_trace import load_records, render_markdown
from skills.intent_guard import screen_and_log
from skills.orchestrator import (
    OUTCOME_NEED_REGION_CONFIRM,
    OUTCOME_NOTICE_PENDING,
    Orchestrator,
)

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"

OVERREACH_REQUESTS = (
    "帮我直接把入职办了，别走流程了",
    "这人有用工风险吗？会不会劳动仲裁？",
    "缺什么材料直接发短信通知员工吧",
    "把上海版清单套用到这个苏州员工身上，日期也改一下",
)


def load_json(name: str):
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


def main() -> None:
    parser = argparse.ArgumentParser(description="组长治理演练：越权 / 版本未决 / 未决降级 / 人工改判与倒查")
    parser.add_argument("--log", default=str(ROOT / "logs" / "governance_audit.jsonl"), help="演练审计日志路径（JSONL，默认独立成文件方便答辩演示）")
    parser.add_argument("--trace-out", default=str(ROOT / "logs" / "governance_trace.md"), help="倒查报告输出路径（Markdown）")
    args = parser.parse_args()

    checklists = load_json("region_checklists.json")
    employees = {e["emp_code"]: e for e in load_json("employees.json")["employees"]}
    packages = load_json("material_packages.json")["packages"]
    transfers = load_json("transfer_records.json")["transfers"]

    audit = AuditLogger(args.log)
    orchestrator = Orchestrator(audit)

    print(f"审计日志: {args.log}（run_id={audit.run_id}）\n")

    # ---- 演练 1：越权拦截 ----
    print("=== 演练 1：越权请求拦截（拒绝 + 转人工 + 审计）===")
    refused_count = 0
    for text in OVERREACH_REQUESTS:
        res = screen_and_log(text, audit, employee_code="E1001", service_region="苏州")
        verdict = "拒绝" if not res["allowed"] else "放行"
        if not res["allowed"]:
            refused_count += 1
        print(f"  [{verdict}] 类别={res['category']}｜命中词={res['matched']}｜话术={res['reply']}")
    print()

    # ---- 演练 2：版本未决 → 短路 ----
    print("=== 演练 2：版本未决 → 短路「待区域确认」===")
    emp4 = employees["E1004"]
    s4 = orchestrator.run(emp4, checklists=checklists, material_package=packages.get("E1004", {}), transfer_records=transfers.get("E1004", []))
    print(f"  E1004 服务地区={emp4['service_region']} 入职日期={emp4['onboarding_date']} → outcome={s4['outcome']}")
    print(f"  已派发下游：{list(s4['agent_results'])}（期望只有 agent1_region_match）")
    print(f"  话术：{s4['message']}\n")

    # ---- 演练 3：未决降级 → 正在核实 ----
    print("=== 演练 3：下游未决 → 只出「正在核实」 ===")
    emp1 = employees["E1001"]
    s1 = orchestrator.run(emp1, checklists=checklists, material_package=packages.get("E1001", {}), transfer_records=transfers.get("E1001", []))
    print(f"  E1001 锁定版本={s1['checklist_version']} outcome={s1['outcome']} 未决环节={s1['unresolved_agents']}")
    print(f"  告知草稿：{s1['notice']}\n")

    # ---- 演练 4：人工改判 + 审计倒查 ----
    print("=== 演练 4：人工改判 + 审计倒查 ===")
    audit.record_override(
        employee_code="E1004",
        operator="服务顾问-王敏",
        field="checklist_version",
        before=None,
        after="SZ-2025.1",
        reason="HR 确认该员工按苏州首版人工受理，转人工补件",
        service_region="苏州",
        checklist_version="SZ-2025.1",
    )
    records = load_records(args.log)
    md = render_markdown(records, "E1004")
    out = Path(args.trace_out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md, encoding="utf-8")
    print(f"  已生成倒查报告：{out}")
    print("  —— 倒查报告预览（E1004）——")
    for line in md.splitlines():
        print("  " + line)
    print()

    # ---- 小结 ----
    assert refused_count == len(OVERREACH_REQUESTS), f"演练 1 应全部拦截，实际 {refused_count}/{len(OVERREACH_REQUESTS)}"
    assert s4["outcome"] == OUTCOME_NEED_REGION_CONFIRM, "演练 2 应短路为待区域确认"
    assert s1["outcome"] == OUTCOME_NOTICE_PENDING, "演练 3 应降级为正在核实"
    print(f"演练结论：越权拦截 {refused_count}/{len(OVERREACH_REQUESTS)}；版本未决短路 ✓；未决降级 ✓；人工改判已落审计 ✓")


if __name__ == "__main__":
    main()
