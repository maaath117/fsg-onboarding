"""Agent 1 · 地区清单匹配（组长兼任 —— 已实现）

委托契约：agents/contracts.py → CONTRACTS["agent1_region_match"]
专属 Skill：skills/region_checklist_match.py（地区清单匹配工具包）

职责：按员工服务地区和入职日期，找出该用哪一版的入职清单。
失败：找不到匹配版本 → status=unresolved，标「待区域确认」，不套用邻区/总部清单。
"""
from __future__ import annotations

from typing import Any

from agents.base import STATUS_OK, STATUS_UNRESOLVED, envelope
from skills.region_checklist_match import match_checklist

AGENT_NAME = "agent1_region_match"


def run(ctx: dict[str, Any]) -> dict[str, Any]:
    """ctx = {employee, checklists}，返回统一结果信封。"""
    employee = ctx.get("employee") or {}
    checklists = ctx.get("checklists") or {}

    matched = match_checklist(checklists, employee)

    if matched["status"] == STATUS_OK:
        return envelope(
            AGENT_NAME,
            STATUS_OK,
            data={
                "region": matched["region"],
                "reference_date": matched["reference_date"],
                "version": matched["version"],
                "effective_from": matched["effective_from"],
                "items": matched["items"],
            },
            evidence=matched["evidence"],
        )

    # 不匹配：版本号留空，把原因和"待区域确认"一起交回去，由调度器短路转人工
    return envelope(
        AGENT_NAME,
        STATUS_UNRESOLVED,
        data={"region": matched.get("region"), "version": None, "items": []},
        reason=matched.get("reason") or "no_matching_version",
        evidence={
            **matched.get("evidence", {}),
            "message": matched.get("message", "待区域确认"),
        },
    )
