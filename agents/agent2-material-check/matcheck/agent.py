"""Agent 2 · 材料核对（Case 21 / 上海外服·人事管理 / 路由器模式）

委托契约（六件事，逐条对得上）：
  目标      —— 逐项检查员工已交材料，标出有／缺／待核，缺项必须能定位到清单条目
  上下文    —— 只收两样：Agent 1 定下的清单版本 + 员工材料包元数据；不收原件
  读写权限  —— 只读材料包元数据；写材料状态；不下载原件、不改清单、不发通知
  产出格式  —— 固定 JSON（status / items / missing / pending / unrecognized / audit）
  怎么算干完 —— 每条清单条目都有确定状态，且每个「缺」都挂清单条目编号 + 版本号
  失败怎么办 —— 上游版本未定 → 整单停下；材料认不出 → 标「需人工看原件」；地区不符 → 不套邻区清单

对外只有一个函数：run_material_check()。组长底座直接调它，不要绕过它去碰内部模块。
"""

from __future__ import annotations

from .models import (
    ContractError,
    UpstreamNotReady,
    parse_checklist_version,
    parse_material_pack,
)
from .guard import AuditLog, MetadataGate
from .skills.item_match import match_items
from .skills.pack_index import index_pack
from .skills.status_report import build_report

AGENT_ID = "agent2_matcheck"
AGENT_NAME = "材料核对"

DEFAULT_OPTIONS = {
    # 材料包上的地区标记必须和清单地区一致，否则不核对：不套用邻区清单
    "require_region_match": True,
    # 路由层已经人工确认过服务地区时，可置 True 放行（此时仍会写 warning）
    "region_confirmed_by_router": False,
}


def _blocked(code: str, reason: str, audit: AuditLog, extra: dict | None = None) -> dict:
    report = {
        "agent_id": AGENT_ID,
        "agent_name": AGENT_NAME,
        "status": "blocked",
        "blocked_code": code,
        "reason": reason,
        "human_review_required": True,
        "items": [],
        "missing": [],
        "pending": [],
        "unrecognized_materials": [],
        "audit": audit.to_dict(),
    }
    if extra:
        report.update(extra)
    audit.record("agent.blocked", code, {"reason": reason}, human=True)
    return report


def run_material_check(checklist_payload: dict, pack_payload: dict, options: dict | None = None) -> dict:
    opts = {**DEFAULT_OPTIONS, **(options or {})}
    audit = AuditLog(AGENT_ID)
    audit.record("agent.start", "受理工单", {"checklist_keys": sorted(checklist_payload or {}), "pack_keys": sorted(pack_payload or {})})

    # ---- 1. 清单版本：上游没定就整单停下，不猜
    try:
        checklist = parse_checklist_version(checklist_payload)
    except UpstreamNotReady as exc:
        return _blocked("upstream_checklist_not_ready", str(exc), audit)
    except ContractError as exc:
        return _blocked("input_contract_violation", f"清单版本契约不成立：{exc}", audit)
    audit.record("agent.checklist", "锁定清单版本", checklist.to_ref())

    # ---- 2. 材料包：只认元数据，原件字段在解析阶段就被拒
    try:
        pack = parse_material_pack(pack_payload)
    except ContractError as exc:
        return _blocked("input_contract_violation", f"材料包元数据契约不成立：{exc}", audit)
    audit.record(
        "agent.pack",
        "锁定材料包",
        {"employee_code": pack.employee_code, "pack_id": pack.pack_id, "items": len(pack.items)},
    )

    # ---- 3. 权限门禁：只下发白名单元数据；读原件在本进程里做不到
    gate = MetadataGate(pack_payload, audit)
    metadata = gate.metadata()

    # ---- 4. 地区一致性：不一致就不核，等区域确认
    warnings: list[str] = []
    if pack.region_declared != checklist.region:
        detail = {
            "pack_region": pack.region_declared,
            "checklist_region": checklist.region,
        }
        if opts["require_region_match"] and not opts["region_confirmed_by_router"]:
            return _blocked(
                "region_mismatch",
                f"材料包地区标记为 {pack.region_declared}，清单地区为 {checklist.region}："
                "先把服务地区确认清楚，不套用邻区清单",
                audit,
                {"region_declared": pack.region_declared, "checklist": checklist.to_ref()},
            )
        warnings.append(
            f"材料包地区标记 {pack.region_declared} 与清单地区 {checklist.region} 不一致，已按路由层确认继续核对"
        )
        audit.record("agent.region", "地区不一致但路由层已确认", detail, human=True)
    else:
        audit.record("agent.region", "地区一致", {"region": checklist.region})

    # ---- 5. 两段 skill：先建索引（认类型），再逐条核对（定状态）
    index, unrecognized = index_pack(metadata)
    audit.record(
        "skill.pack_index",
        "建索引完成",
        {"doc_types": sorted(index), "unrecognized": [u["file_id"] for u in unrecognized]},
    )

    results = match_items(checklist, index, unrecognized)
    audit.record(
        "skill.item_match",
        "逐条核对完成",
        {r.item_id: r.status for r in results},
    )
    for r in results:
        gate.write_status(r.item_id, r.status)

    # ---- 6. 汇总：只出确定事实，不出话术
    report = build_report(
        checklist=checklist,
        pack_ref={"employee_code": pack.employee_code, "pack_id": pack.pack_id, "region_declared": pack.region_declared},
        results=results,
        unrecognized=unrecognized,
        warnings=warnings,
    )
    report["audit"] = audit.to_dict()
    return report


def try_read_original(pack_payload: dict, file_id: str) -> bytes:
    """给测试和演示用：证明「不下载原件」不是嘴上说说，必抛 PermissionDenied。"""
    gate = MetadataGate(pack_payload, AuditLog(AGENT_ID))
    return gate.read_original(file_id)
