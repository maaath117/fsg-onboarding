"""Agent 3 · 变更影响（成员 B 陈嘉烨 @Fr4nk-ciuu 实现，组长加适配层接入主链路）

- 成员 B 的原实现：`agents/member_b/agent.py`（ChangeImpactAgent）
  与 `skills/change_impact/`（diff_checklists，确定性做差）
- 本文件是「适配层」：把调度器传进来的 ctx 转成他需要的输入 → 调他的 Agent 3 →
  再把结果转成统一信封（status / data / reason / evidence）。
  成员 B 的代码一行没改，接口差异全部在这里抹平。

字段/状态对照（成员 B ↔ 本仓库）：
    清单版本： version_no ← version，item_name ← name，required 同名（另外透传 quantity / format）
    调动记录： transfer_id / employee_id / from_region / to_region / effective_date /
               transfer_type / status（由 confirmed 推出 confirmed / pending）
    状态码：   OK → ok；PENDING_TRANSFER_DATE / PENDING_REGION / PENDING_VERSION / FAILED → unresolved
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from agents.base import STATUS_ERROR, STATUS_OK, STATUS_UNRESOLVED, envelope
from agents.member_b.agent import ChangeImpactAgent
from skills.region_checklist_match import match_checklist

AGENT_NAME = "agent3_change_impact"


def _no_version(_region: str, _lookup_date: str) -> None:
    """成员 B 的 agent 在需要自己解析版本时用的 resolver。

    适配层总是尽量直接给两版清单；只有「调动前版本没匹配上」才会走到它，
    返回 None 让成员 B 按「待区域确认」处理（不套邻区）。
    """
    return None


_AGENT = ChangeImpactAgent(version_resolver=_no_version)

# 成员 B 状态码 → (统一信封 reason, 原因标签)
_UNRESOLVED_REASONS: dict[str, tuple[str, str]] = {
    "PENDING_TRANSFER_DATE": ("transfer_info_incomplete", "先核实调动生效日"),
    "PENDING_REGION": ("transfer_region_incomplete", "先核实调动地区"),
    "PENDING_VERSION": ("transfer_version_unmatched", "待区域确认"),
    "FAILED": ("change_impact_failed", "变更影响计算失败"),
}


def _parse_iso(value: Any) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return None


def _to_member_b_version(checklist: dict[str, Any]) -> dict[str, Any]:
    """本仓库的清单版本 dict → 成员 B 的 schema。"""
    items = []
    for seq, item in enumerate(checklist.get("items") or [], start=1):
        items.append(
            {
                "item_id": item.get("item_id"),
                "item_name": item.get("name", ""),
                "required": item.get("required"),
                "quantity": item.get("quantity"),
                "format": item.get("format"),
                "seq": seq,
            }
        )
    return {
        "version_no": checklist.get("version"),
        "region": checklist.get("region"),
        "effective_from": checklist.get("effective_from"),
        "items": items,
    }


def _before_version(checklists: dict[str, Any], transfer: dict[str, Any]) -> dict[str, Any] | None:
    """调动前版本 = 原服务地区在「调动生效日前一天」的版本（复用组长的匹配 skill 取）。"""
    effective = _parse_iso(transfer.get("effective_date"))
    from_region = transfer.get("from_region")
    if effective is None or not from_region:
        return None  # 缺日期 / 缺地区：交给成员 B 的 agent 给出对应 PENDING
    probe = match_checklist(
        checklists,
        {
            "service_region": from_region,
            "onboarding_date": (effective - timedelta(days=1)).isoformat(),
        },
    )
    if probe["status"] != "ok":
        return None  # 调动前地区没版本 → 成员 B 的 agent 会报 PENDING_VERSION（待区域确认）
    return _to_member_b_version(probe)


def _to_transfer_record(employee: dict[str, Any], transfer: dict[str, Any], index: int) -> dict[str, Any]:
    """本仓库调动记录 → 成员 B 的 transfer_record（只放他允许读的字段）。"""
    status = transfer.get("status")
    if status is None:
        status = "confirmed" if transfer.get("confirmed") else "pending"
    return {
        "transfer_id": transfer.get("transfer_id") or f"{employee.get('emp_code') or 'E'}-T{index + 1}",
        "employee_id": employee.get("emp_code"),
        "from_region": transfer.get("from_region"),
        "to_region": transfer.get("to_region"),
        "effective_date": transfer.get("effective_date"),
        "transfer_type": transfer.get("transfer_type") or "跨区域调动",
        "status": status,
    }


def run(ctx: dict[str, Any]) -> dict[str, Any]:
    """ctx = {employee, checklist, transfers, checklists}，返回统一结果信封。"""
    employee = ctx.get("employee") or {}
    checklist = ctx.get("checklist") or {}
    transfers = ctx.get("transfers") or []
    checklists = ctx.get("checklists") or {}

    # 防御：正常调度下 Agent 1 必须已锁版本，锁不上会被调度器短路，不会走到这里
    if not checklist.get("version"):
        return envelope(
            AGENT_NAME,
            STATUS_UNRESOLVED,
            reason="checklist_missing",
            evidence={"message": "待区域确认"},
        )

    # 没有调动记录 = 不需要变更影响（不是失败）
    if not transfers:
        return envelope(
            AGENT_NAME,
            STATUS_OK,
            data={
                "transfer_found": False,
                "added_item_ids": [],
                "removed_item_ids": [],
                "changed_items": [],
                "diff_notes": "无调动记录，无需变更",
            },
            evidence={"rule_hit": "R3-无调动记录"},
        )

    if not isinstance(transfers, list) or len(transfers) != 1:
        return envelope(AGENT_NAME, STATUS_UNRESOLVED, reason="transfer_chain_review",
                        evidence={"message": "多次调动需核实完整时间线", "manual_review_required": True})
    transfer = transfers[0]
    day = _parse_iso(transfer.get("effective_date"))
    ref = _parse_iso(employee.get("onboarding_date"))
    if day and (not ref or day > ref or day.isoformat() != transfer["effective_date"]
                or transfer.get("confirmed") is not True
                or transfer.get("status", "confirmed") != "confirmed"
                or transfer.get("to_region") != checklist["region"]
                or transfer.get("employee_id", employee["emp_code"]) != employee["emp_code"]):
        return envelope(AGENT_NAME, STATUS_UNRESOLVED, reason="transfer_conflict",
                        evidence={"message": "请核对调动归属、确认状态、目标地区与日期", "manual_review_required": True})
    record = _to_transfer_record(employee, transfer, 0)
    after_version = _to_member_b_version(checklist)
    before_version = _before_version(checklists, transfer)

    try:
        raw = _AGENT.run(record, before_version=before_version, after_version=after_version)
    except Exception as exc:  # 成员 B 的 agent 抛异常 → 收编为 error 信封
        return envelope(
            AGENT_NAME,
            STATUS_ERROR,
            reason=f"exception:{type(exc).__name__}",
            evidence={"error": str(exc)},
        )

    b_status = raw.get("status")
    extra_evidence: dict[str, Any] = {
        "status_member_b": b_status,
        "rule_hit": raw.get("rule_hit"),
        "message": raw.get("message"),
        "manual_review_required": raw.get("manual_review_required"),
        "boundary": raw.get("boundary"),
    }

    if b_status == "OK":
        impact = raw.get("impact") or {}
        data = {
            "transfer_found": True,
            "transfer_date": transfer["effective_date"],
            "before_version": raw.get("before_version_no"),
            "after_version": raw.get("after_version_no"),
            "added_item_ids": [i["item_id"] for i in impact.get("added", [])],
            "removed_item_ids": [i["item_id"] for i in impact.get("removed", [])],
            "changed_items": [
                {
                    "item_id": i.get("item_id"),
                    "name": i.get("item_name"),
                    "action": i.get("action"),
                    "changes": i.get("changes", []),
                    "basis_version": i.get("basis_version"),
                }
                for i in impact.get("changed", [])
            ],
            "unchanged_item_ids": [i["item_id"] for i in impact.get("unchanged", [])],
            "diff_notes": raw.get("message"),
            "summary_text": raw.get("summary_text"),
        }
        return envelope(AGENT_NAME, STATUS_OK, data=data, evidence=extra_evidence)

    reason, label = _UNRESOLVED_REASONS.get(b_status, ("change_impact_unresolved", "变更影响未决"))
    evidence = {**extra_evidence, "label": label}
    for key in ("pending_side", "pending_region", "pending_date", "missing_field"):
        if raw.get(key) is not None:
            evidence[key] = raw.get(key)
    return envelope(
        AGENT_NAME,
        STATUS_UNRESOLVED,
        data={"transfer_found": True},
        reason=reason,
        evidence=evidence,
    )
