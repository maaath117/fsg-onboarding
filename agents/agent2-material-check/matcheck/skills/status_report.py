"""Skill 3 · 状态汇总与缺项定位

输入：Skill 2 的逐条结果 + 未识别材料 + 清单版本引用
输出：给下游（Agent 4 一次告知草稿）和组长底座用的结构化结论

这一层只做「确定的事实」：数量、缺项清单、待核清单、是否必须转人工。
不写任何给员工看的话术——话术是 Agent 4 的活，本 agent 一旦写话术就越权。
"""

from __future__ import annotations

from ..models import (
    STATUS_MISSING,
    STATUS_OK,
    STATUS_OPTIONAL_MISSING,
    STATUS_PENDING,
    ChecklistVersion,
    ItemResult,
)


def build_report(
    checklist: ChecklistVersion,
    pack_ref: dict,
    results: list[ItemResult],
    unrecognized: list[dict],
    warnings: list[str] | None = None,
) -> dict:
    missing = [
        {
            "item_id": r.item_id,
            "name": r.name,
            "reason": r.reason,
            "low_confidence": r.low_confidence,
            "basis": r.basis,
        }
        for r in results
        if r.status == STATUS_MISSING
    ]
    pending = [
        {
            "item_id": r.item_id,
            "name": r.name,
            "reason": r.reason,
            "matched_file_ids": r.matched_file_ids,
            "basis": r.basis,
        }
        for r in results
        if r.status == STATUS_PENDING
    ]

    counts = {
        "total": len(results),
        "ok": sum(1 for r in results if r.status == STATUS_OK),
        "missing": sum(1 for r in results if r.status == STATUS_MISSING),
        "pending": sum(1 for r in results if r.status == STATUS_PENDING),
        "optional_missing": sum(1 for r in results if r.status == STATUS_OPTIONAL_MISSING),
    }

    needs_human = bool(pending) or bool(unrecognized) or any(r.low_confidence for r in results) or bool(warnings)
    status = "needs_human" if needs_human else "done"

    return {
        "agent_id": "agent2_matcheck",
        "agent_name": "材料核对",
        "status": status,
        "employee_code": pack_ref.get("employee_code"),
        "pack_id": pack_ref.get("pack_id"),
        "region_declared": pack_ref.get("region_declared"),
        "checklist": checklist.to_ref(),
        "summary": counts,
        "items": [r.to_dict() for r in results],
        "missing": missing,
        "pending": pending,
        "unrecognized_materials": unrecognized,
        "warnings": list(warnings or []),
        "human_review_required": needs_human,
        "handoff": {
            "to": "agent4_notice_draft",
            "可用的确定事实": {
                "清单版本": checklist.version_id,
                "服务地区": checklist.region,
                "确定缺项编号": [m["item_id"] for m in missing],
                "待核项编号": [p["item_id"] for p in pending],
            },
            "禁止": "本 agent 不出话术、不发通知；缺项以本报告条目编号为依据逐条落位",
        },
    }
