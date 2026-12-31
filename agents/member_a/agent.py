"""Agent 2 内核：材料核对（成员 A：陆文雨 @Emily-0717）

分层：
    agents/agent2_material_check.py   入口 + 统一信封（给调度器）
    agents/member_a/agent.py          本文件：契约校验 → 权限门禁 → 调 skill → 结论
    skills/material_check.py          确定性比对（有/缺/待核 规则表）

状态映射（对上游调度器的约定，见 docs/03）：
    ok          全部条目都有确定状态，且没有「待核」
    unresolved  存在「待核」→ reason=unreadable_items（data 照常回填，下游/审计看得到逐项状态）
                缺前置（清单版本没锁 / 材料包元数据没给）→ reason=checklist_missing / material_package_missing
    error       由入口文件把 ContractError / 异常收编成 error 信封（本内核只抛不吞）
"""
from __future__ import annotations

from typing import Any

from agents.member_a.guard import AuditTrail, MaterialGate, PermissionDenied
from agents.member_a.models import ALLOWED_META_FIELDS, ContractError, parse_checklist, parse_package
from skills.material_check import STATE_PENDING, check_items, name_base

AGENT_NAME = "agent2_material_check"

REASON_UNREADABLE = "unreadable_items"
REASON_CHECKLIST_MISSING = "checklist_missing"
REASON_PACKAGE_MISSING = "material_package_missing"


class MaterialCheckAgent:
    """材料核对 agent。对外的确定性能力全在 skills/material_check.py，这里只做收口。"""

    def __init__(self, agent_name: str = AGENT_NAME) -> None:
        self.agent_name = agent_name

    # ---------------------------------------------------------------- 主入口
    def run(
        self,
        checklist: dict[str, Any],
        material_package: dict[str, Any],
        employee: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        trail = AuditTrail(self.agent_name)
        employee = employee or {}
        trail.record(
            "agent.start",
            "受理工单",
            {
                "employee_code": employee.get("emp_code"),
                "checklist_version": (checklist or {}).get("version"),
                "package_keys": sorted((material_package or {}).keys()),
            },
        )

        # ---- 1. 前置：清单版本必须已由 Agent 1 锁定（锁不上应由调度器短路，走到这里说明输入不完整）
        if not isinstance(checklist, dict) or not checklist.get("version"):
            return self._unresolved(
                REASON_CHECKLIST_MISSING,
                trail,
                message="清单版本未确定（待区域确认），不做材料核对",
                data={"version": None, "items": [], "missing_item_ids": [], "pending_item_ids": [], "manual_review": []},
            )

        parsed_checklist = parse_checklist(checklist)
        trail.record(
            "agent.checklist",
            "锁定清单版本",
            {
                "version": parsed_checklist["version"],
                "region": parsed_checklist["region"],
                "items": len(parsed_checklist["items"]),
            },
        )

        # ---- 2. 前置：材料包元数据必须在
        if not isinstance(material_package, dict) or "submitted" not in material_package:
            return self._unresolved(
                REASON_PACKAGE_MISSING,
                trail,
                message="没有拿到材料包元数据，无法区分「已交」和「未交」，请先核实",
                data={
                    "version": parsed_checklist["version"],
                    "items": [],
                    "missing_item_ids": [],
                    "pending_item_ids": [],
                    "manual_review": [],
                },
            )

        # ---- 3. 权限门禁：先按契约裁出元数据（夹带原件内容直接拒收），再下放白名单
        parsed_package = parse_package(material_package)
        gate = MaterialGate(parsed_package, trail)
        metadata = gate.metadata()
        trail.record(
            "agent.package",
            "读取材料包元数据",
            {"submitted": len(metadata["submitted"]), "allowed_fields": list(ALLOWED_META_FIELDS)},
        )

        # ---- 4. 调工具包做逐项比对
        known = {name_base(x["name"]) for x in parsed_checklist["items"]}
        if any(name_base(x["name"]) not in known for x in metadata["submitted"]):
            return self._unresolved("unidentified_material", trail,
                                    message="存在无法归类的附件，需人工核实", data={})
        result = check_items(parsed_checklist["items"], metadata["submitted"])
        trail.record(
            "skill.material_check",
            "逐项核对完成",
            {
                "counts": result["counts"],
                "missing": result["missing_item_ids"],
                "pending": result["pending_item_ids"],
                "rule_hits": result["rule_hits"],
            },
        )
        for item in result["items"]:
            gate.write_state(item["item_id"], item["state"])

        data = {
            "version": parsed_checklist["version"],
            "region": parsed_checklist["region"],
            "effective_from": parsed_checklist["effective_from"],
            "items": result["items"],
            "missing_item_ids": result["missing_item_ids"],
            "pending_item_ids": result["pending_item_ids"],
            "manual_review": result["manual_review"],
            "counts": result["counts"],
        }

        # ---- 5. 结论：有待核 → unresolved（不是因为出错，是因为不敢替人判断）
        evidence = {
            "version": parsed_checklist["version"],
            "region": parsed_checklist["region"],
            "counts": result["counts"],
            "rule_hits": result["rule_hits"],
            "matched_by": "name（同名精确匹配）+ name_base（去掉括号后缀后匹配）",
            "manual_review_required": bool(result["pending_item_ids"]),
            "permission": {
                "read_scope": ["material_package_metadata"],
                "write_scope": ["item_state"],
                "denied": ["download_original", "modify_checklist", "send_notice"],
            },
            "boundary": "只核材料与清单版本；不下载原件、不改清单、不发通知、不出入职或合规结论",
            "audit": trail.to_dict(),
        }

        if result["pending_item_ids"]:
            return {
                "status": "unresolved",
                "data": data,
                "reason": REASON_UNREADABLE,
                "evidence": {
                    **evidence,
                    "message": f"存在 {len(result['pending_item_ids'])} 项待核，需人工看原件后再出结论",
                    "pending_detail": result["manual_review"],
                },
            }

        return {"status": "ok", "data": data, "reason": None, "evidence": evidence}

    # ---------------------------------------------------------------- 工具
    def _unresolved(
        self,
        reason: str,
        trail: AuditTrail,
        *,
        message: str,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        trail.record("agent.unresolved", reason, {"message": message}, human=True)
        return {
            "status": "unresolved",
            "data": data,
            "reason": reason,
            "evidence": {
                "message": message,
                "manual_review_required": True,
                "boundary": "缺前置时不硬猜：不出任何缺件结论",
                "audit": trail.to_dict(),
            },
        }

    # ------------------------------------------------- 演示用：越权动作必被拒
    def try_read_original(self, material_package: dict[str, Any], file_id: str) -> bytes:
        gate = MaterialGate(material_package)
        return gate.read_original(file_id)


_DEFAULT_AGENT = MaterialCheckAgent()


def run(
    checklist: dict[str, Any],
    material_package: dict[str, Any],
    employee: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """模块级快捷入口（测试/脚本用）。契约错误会抛 ContractError。"""
    return _DEFAULT_AGENT.run(checklist, material_package, employee)


__all__ = [
    "AGENT_NAME",
    "MaterialCheckAgent",
    "REASON_CHECKLIST_MISSING",
    "REASON_PACKAGE_MISSING",
    "REASON_UNREADABLE",
    "ContractError",
    "PermissionDenied",
    "run",
]
