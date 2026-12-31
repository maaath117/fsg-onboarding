"""一次告知草稿工具包（成员 C 负责）

确定性能力：
- 校验前三路结果状态与上下文一致性（员工、地区、版本、生效日）
- 缺项合并与按当前清单顺序去重
- 排除已提交项与调动取消项，不将新增项默认判为缺失
- 每条缺项强制标注清单条目编号与依据版本号
- 任一路未决或数据不一致时降级为「正在核实」，不输出部分清单
"""
from __future__ import annotations

from datetime import date
from typing import Any

from agents.base import STATUS_OK

UPSTREAM_ORDER: tuple[str, ...] = (
    "agent1_region_match",
    "agent2_material_check",
    "agent3_change_impact",
)

DRAFT_TITLE = "入职材料补件告知单（草稿）"
PENDING_TITLE = "正在核实"
PENDING_MESSAGE = "正在核实"
DRAFT_DISCLAIMER = "本告知为草稿，须服务顾问确认后发出；不构成入职结论"
REFUSED_MESSAGE = "仅支持生成入职材料补件告知草稿，不办理入职、不判断用工合法性、不直接发送通知。"


class NoticeDraftError(ValueError):
    """一次告知校验异常，携带机器可读的错误码与未决环节列表。"""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        pending_agents: list[str] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.pending_agents = list(pending_agents or [])


def _is_valid_iso_date(value: Any) -> bool:
    if not isinstance(value, str) or len(value) != 10:
        return False
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return False
    return parsed.isoformat() == value


def _non_empty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _unique_id_list(values: Any, code: str, field_name: str) -> list[str]:
    if not isinstance(values, list):
        raise NoticeDraftError(code, f"{field_name} 必须为列表")
    seen: set[str] = set()
    result: list[str] = []
    for item in values:
        if not _non_empty_str(item):
            raise NoticeDraftError(code, f"{field_name} 包含无效条目编号")
        if item in seen:
            raise NoticeDraftError(code, f"{field_name} 包含重复条目编号: {item}")
        seen.add(item)
        result.append(item)
    return result


def build_pending_notice(pending_agents: list[str]) -> dict[str, Any]:
    """未决降级话术：只返回「正在核实」，绝不包含缺项列表。"""
    return {
        "title": PENDING_TITLE,
        "message": PENDING_MESSAGE,
        "pending_agents": list(pending_agents),
    }


def _format_item_action(
    checklist_item: dict[str, Any],
    changed_info: list[dict[str, Any]],
) -> str:
    fmt = checklist_item.get("format")
    qty = checklist_item.get("quantity")
    parts: list[str] = []
    if _non_empty_str(fmt):
        parts.append(f"请补交（{fmt.strip()}）")
    elif isinstance(qty, int) and qty > 0:
        parts.append(f"请补交 {qty} 份")
    else:
        parts.append("请补交该项材料")

    if changed_info:
        notes = [
            f"{c.get('field')}由 {c.get('before')} 变更为 {c.get('after')}"
            for c in changed_info
            if _non_empty_str(c.get("field"))
        ]
        if notes:
            parts.append("调动变更：" + "；".join(notes))

    return "；".join(parts)


def reconcile_upstream(ctx: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """校验前三路结果并按当前清单顺序生成去重后的缺项列表。

    返回 (checklist_meta, missing_items)。任一路未决或存在数据不一致时抛出 NoticeDraftError。
    """
    if not isinstance(ctx, dict):
        raise NoticeDraftError("invalid_input", "输入上下文必须为字典")

    # 权限边界：若显式传入非 draft 动作（如办理入职、用工风险判断、发送通知），直接拒绝
    if "action" in ctx and ctx["action"] is not None:
        if ctx["action"] != "draft":
            raise NoticeDraftError("out_of_scope", REFUSED_MESSAGE)

    employee = ctx.get("employee")
    checklist = ctx.get("checklist")
    upstream = ctx.get("upstream")

    if not isinstance(employee, dict) or not isinstance(upstream, dict):
        raise NoticeDraftError("invalid_input", "缺少员工档案或上游结果", pending_agents=list(UPSTREAM_ORDER))

    # 任一路未决或失败时必须停止生成补件单，避免向员工发出不完整清单
    pending_agents: list[str] = []
    for name in UPSTREAM_ORDER:
        env = upstream.get(name)
        if not isinstance(env, dict) or env.get("status") != STATUS_OK:
            pending_agents.append(name)
    if pending_agents:
        raise NoticeDraftError(
            "upstream_unresolved",
            f"存在未决上游环节: {', '.join(pending_agents)}",
            pending_agents=pending_agents,
        )

    a1_data = upstream["agent1_region_match"].get("data")
    a2_data = upstream["agent2_material_check"].get("data")
    a3_data = upstream["agent3_change_impact"].get("data")
    if not all(isinstance(d, dict) for d in (a1_data, a2_data, a3_data)):
        raise NoticeDraftError("invalid_input", "上游结果 data 结构不完整")

    if not isinstance(checklist, dict):
        checklist = a1_data

    # 校验 Agent 1 清单版本与生效日（生效日当天即适用新版本，但生效日不得晚于参考日期）
    region = checklist.get("region")
    version = checklist.get("version")
    effective_from = checklist.get("effective_from")
    reference_date = checklist.get("reference_date") or employee.get("onboarding_date")

    if not (_non_empty_str(region) and _non_empty_str(version)):
        raise NoticeDraftError("invalid_checklist", "清单缺少地区或版本号", pending_agents=["agent1_region_match"])
    if not _is_valid_iso_date(effective_from):
        raise NoticeDraftError("bad_date", "清单生效日格式无效", pending_agents=["agent1_region_match"])
    if reference_date is not None:
        if not _is_valid_iso_date(reference_date) or effective_from > reference_date:
            raise NoticeDraftError(
                "bad_date",
                "清单生效日晚于参考日期或参考日期无效",
                pending_agents=["agent1_region_match"],
            )

    # 防止跨地区/总部混用与 Agent 1 结果不一致
    emp_region = employee.get("service_region")
    if _non_empty_str(emp_region) and emp_region != region:
        raise NoticeDraftError("region_mismatch", "清单地区与员工服务地区不一致", pending_agents=["agent1_region_match"])
    if _non_empty_str(a1_data.get("version")) and a1_data["version"] != version:
        raise NoticeDraftError("version_mismatch", "Agent 1 版本号与上下文清单不一致", pending_agents=["agent1_region_match"])
    if _non_empty_str(a1_data.get("region")) and a1_data["region"] != region:
        raise NoticeDraftError("region_mismatch", "Agent 1 地区与上下文清单不一致", pending_agents=["agent1_region_match"])

    # 校验当前版本清单目录（非空且 item_id 唯一）
    raw_catalog = checklist.get("items")
    if not isinstance(raw_catalog, list) or not raw_catalog:
        raise NoticeDraftError("invalid_checklist", "当前清单条目为空", pending_agents=["agent1_region_match"])

    catalog_items: list[dict[str, Any]] = []
    catalog_ids: set[str] = set()
    for entry in raw_catalog:
        if not isinstance(entry, dict) or not _non_empty_str(entry.get("item_id")) or not _non_empty_str(entry.get("name")):
            raise NoticeDraftError("invalid_checklist", "清单条目缺少 item_id 或 name", pending_agents=["agent1_region_match"])
        item_id = entry["item_id"]
        if item_id in catalog_ids:
            raise NoticeDraftError("invalid_checklist", f"清单存在重复条目编号: {item_id}", pending_agents=["agent1_region_match"])
        catalog_ids.add(item_id)
        catalog_items.append(entry)

    # 校验员工编号与批次一致性（如果上游显式携带了员工号或批次号）
    emp_code = employee.get("emp_code")
    for agent_name, data_part in (("agent2_material_check", a2_data), ("agent3_change_impact", a3_data)):
        part_emp = data_part.get("employee_code") or data_part.get("emp_code")
        if _non_empty_str(emp_code) and _non_empty_str(part_emp) and part_emp != emp_code:
            raise NoticeDraftError("employee_mismatch", f"{agent_name} 员工代号不一致", pending_agents=[agent_name])

    # 校验 Agent 2 版本号与待核项
    a2_version = a2_data.get("version")
    if a2_version != version:
        raise NoticeDraftError("version_mismatch", "材料核对版本与已锁定清单版本不一致", pending_agents=["agent2_material_check"])

    pending_ids = a2_data.get("pending_item_ids") or []
    manual_review = a2_data.get("manual_review") or []
    if not isinstance(pending_ids, list) or not isinstance(manual_review, list):
        raise NoticeDraftError("invalid_items", "材料核对待核列表格式错误", pending_agents=["agent2_material_check"])
    if pending_ids or manual_review:
        raise NoticeDraftError("item_pending", "存在待人工核验原件的材料项", pending_agents=["agent2_material_check"])

    # 校验 Agent 3 调动变更差异
    a3_version = a3_data.get("version") or a3_data.get("target_version")
    if _non_empty_str(a3_version) and a3_version != version:
        raise NoticeDraftError("version_mismatch", "变更影响目标版本与已锁定版本不一致", pending_agents=["agent3_change_impact"])

    added_ids = set(_unique_id_list(a3_data.get("added_item_ids", []), "bad_change", "added_item_ids"))
    removed_ids = set(_unique_id_list(a3_data.get("removed_item_ids", []), "bad_change", "removed_item_ids"))

    # 调动新增项必须属于当前生效清单，调动取消项不得出现在当前清单中
    if not added_ids.issubset(catalog_ids) or not removed_ids.isdisjoint(catalog_ids):
        raise NoticeDraftError("change_conflict", "调动增减条目与当前清单目录冲突", pending_agents=["agent3_change_impact"])

    changed_by_id: dict[str, list[dict[str, Any]]] = {}
    raw_changed = a3_data.get("changed_items", [])
    if not isinstance(raw_changed, list):
        raise NoticeDraftError("bad_change", "changed_items 必须为列表", pending_agents=["agent3_change_impact"])
    for ch in raw_changed:
        if isinstance(ch, dict) and _non_empty_str(ch.get("item_id")):
            changed_by_id.setdefault(ch["item_id"], []).append(ch)

    # 校验 Agent 2 逐项核对结果：仅允许「有」「缺」，不得有重复、未知或遗漏条目
    raw_a2_items = a2_data.get("items")
    if not isinstance(raw_a2_items, list):
        raise NoticeDraftError("invalid_items", "材料核对缺少逐项 items 列表", pending_agents=["agent2_material_check"])

    states: dict[str, str] = {}
    for item in raw_a2_items:
        if not isinstance(item, dict) or not _non_empty_str(item.get("item_id")):
            raise NoticeDraftError("invalid_items", "材料核对条目缺少 item_id", pending_agents=["agent2_material_check"])
        item_id = item["item_id"]
        if item_id in states:
            raise NoticeDraftError("invalid_items", f"材料核对存在重复条目: {item_id}", pending_agents=["agent2_material_check"])
        if item_id not in catalog_ids and item_id not in removed_ids:
            raise NoticeDraftError("unknown_item", f"出现不在当前清单或取消列表中的条目: {item_id}", pending_agents=["agent2_material_check"])
        state = item.get("state")
        if state not in ("有", "缺"):
            raise NoticeDraftError("item_pending", f"条目 {item_id} 状态未确认: {state!r}", pending_agents=["agent2_material_check"])
        states[item_id] = state

    missing_coverage = [entry["item_id"] for entry in catalog_items if entry["item_id"] not in states]
    if missing_coverage:
        raise NoticeDraftError(
            "incomplete_check",
            f"当前清单存在未核对条目: {', '.join(missing_coverage)}",
            pending_agents=["agent2_material_check"],
        )

    # 仅按当前清单顺序筛选状态为「缺」的条目：
    # - 调动新增项如果员工已提交（状态为「有」），不重复催交
    # - 调动取消项不在当前清单中，即使历史状态为「缺」也不催交
    missing_items: list[dict[str, Any]] = []
    for entry in catalog_items:
        item_id = entry["item_id"]
        if states[item_id] != "缺":
            continue
        missing_items.append(
            {
                "item_id": item_id,
                "name": entry["name"],
                "action": _format_item_action(entry, changed_by_id.get(item_id, [])),
                "basis_version": version,
                "is_transfer_added": item_id in added_ids,
            }
        )

    # 若 Agent 2 同时提供了 missing_item_ids，核对其与有效缺项一致（排除已取消项）
    if "missing_item_ids" in a2_data and a2_data["missing_item_ids"] is not None:
        declared = set(_unique_id_list(a2_data["missing_item_ids"], "invalid_items", "missing_item_ids"))
        effective_declared = declared - removed_ids
        computed = {row["item_id"] for row in missing_items}
        if effective_declared != computed:
            raise NoticeDraftError(
                "invalid_items",
                "材料核对 missing_item_ids 与逐项状态不一致",
                pending_agents=["agent2_material_check"],
            )

    checklist_meta = {
        "region": region,
        "version": version,
        "effective_from": effective_from,
    }
    return checklist_meta, missing_items


def render_notice(checklist_meta: dict[str, Any], missing_items: list[dict[str, Any]]) -> dict[str, Any]:
    """将已校验的缺项明细渲染为结构化告知草稿与大白话正文。"""
    region = checklist_meta["region"]
    version = checklist_meta["version"]
    effective_from = checklist_meta["effective_from"]
    header = f"{region}服务地区清单 {version}（{effective_from} 生效）"

    if not missing_items:
        draft_text = (
            f"您好！按{header}核对，本轮没有需要补交的材料。\n"
            f"（{DRAFT_DISCLAIMER}）"
        )
    else:
        lines = [f"您好！按{header}核对，请一次补齐以下 {len(missing_items)} 项材料："]
        for idx, item in enumerate(missing_items, start=1):
            lines.append(
                f"{idx}. {item['name']}（编号 {item['item_id']}，依据版本 {item['basis_version']}）— {item['action']}"
            )
        lines.append("如已补交，请联系服务顾问核对，避免重复提交。")
        lines.append(f"（{DRAFT_DISCLAIMER}）")
        draft_text = "\n".join(lines)

    return {
        "title": DRAFT_TITLE,
        "version": version,
        "effective_from": effective_from,
        "items": missing_items,
        "draft_text": draft_text,
        "disclaimer": DRAFT_DISCLAIMER,
    }
