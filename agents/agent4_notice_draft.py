"""Agent 4 · 一次告知草稿（成员 C · 潘睿祺）

委托契约：agents/contracts.py -> CONTRACTS["agent4_notice_draft"]
专属 Skill：skills/notice_draft.py
"""
from __future__ import annotations

from typing import Any

from agents.base import STATUS_OK, STATUS_UNRESOLVED, envelope
from skills.notice_draft import (
    NoticeDraftError,
    REFUSED_MESSAGE,
    build_pending_notice,
    reconcile_upstream,
    render_notice,
)

AGENT_NAME = "agent4_notice_draft"


def hold(reason, pending=()):
    return envelope(AGENT_NAME, "unresolved", reason=reason,
                    data={"notice": {"title": "正在核实", "message": "正在核实"},
                          "pending_agents": list(pending)})


def run(ctx: dict[str, Any]) -> dict[str, Any]:
    """读取前三路结果并生成一次告知草稿；任一路未决或数据不一致时只出「正在核实」。"""
    try:
        checklist_meta, missing_items = reconcile_upstream(ctx)
    except NoticeDraftError as err:
        if err.code == "out_of_scope":
            return envelope(
                AGENT_NAME,
                STATUS_UNRESOLVED,
                data={
                    "notice": {
                        "title": "转人工处理",
                        "message": REFUSED_MESSAGE,
                        "pending_agents": [AGENT_NAME],
                    },
                    "pending_agents": [AGENT_NAME],
                },
                reason="out_of_scope",
                evidence={"detail": str(err)},
            )

        pending_agents = err.pending_agents or [AGENT_NAME]
        return envelope(
            AGENT_NAME,
            STATUS_UNRESOLVED,
            data={
                "notice": build_pending_notice(pending_agents),
                "pending_agents": pending_agents,
            },
            reason=err.code,
            evidence={"detail": str(err), "pending_agents": pending_agents},
        )

    notice = render_notice(checklist_meta, missing_items)
    return envelope(
        AGENT_NAME,
        STATUS_OK,
        data={
            "notice": notice,
            "pending_agents": [],
        },
        evidence={
            "version": checklist_meta["version"],
            "effective_from": checklist_meta["effective_from"],
            "missing_count": len(missing_items),
            "missing_item_ids": [item["item_id"] for item in missing_items],
        },
    )
