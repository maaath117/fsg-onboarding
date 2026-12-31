"""Agent 5 · 独立复核与质量评估，成员 D 何炎锋（@yengh350-dev）。

只返回内部复核结论。禁止改写、发送草稿，禁止照抄生成器的自检结论。
"""
from __future__ import annotations

from agents.base import STATUS_OK, STATUS_UNRESOLVED, envelope
from agents.contracts import AGENT_ORDER
from skills.review import ReviewMismatch, verify_notice, verify_route

AGENT_NAME = "agent5_independent_review"
OWNER = "成员 D · 何炎锋"
SOURCES = AGENT_ORDER[:4]


def hold(reason, rule):
    return envelope(AGENT_NAME, STATUS_UNRESOLVED, data={"approved": False},
                    reason=reason, evidence={"rule": rule})


def run(ctx):
    """先检查四路状态，再从源数据复算。异常结果不携带草稿或附件。"""
    try:
        upstream = ctx["upstream"]
        if any(upstream.get(name, {}).get("status") != STATUS_OK for name in SOURCES):
            return hold("upstream_unresolved", "prior_stage")
        if any(upstream[name]["agent"] != name for name in SOURCES):
            return hold("independent_check_failed", "source_identity")
        lock, materials, impact, draft = [upstream[k]["data"] for k in SOURCES]
        employee, table = ctx["employee"], ctx["checklists"]
        verify_route(employee, table, lock)
        if draft.get("pending_agents") != []:
            return hold("independent_check_failed", "pending_agents")
        ids = verify_notice(employee, table, lock, ctx["material_package"], ctx["transfers"],
                            materials, impact, draft["notice"], ctx.get("review"))
        return envelope(AGENT_NAME, STATUS_OK,
                        data={"approved": True, "version": lock["version"], "requested_ids": ids},
                        evidence={"rule": "all_checks_passed", "checked_items": len(lock["items"])})
    except ReviewMismatch as exc:
        return hold("independent_check_failed", str(exc))
    except (TypeError, KeyError, ValueError, AttributeError, StopIteration, OverflowError):
        return hold("independent_check_failed", "invalid_evidence")
