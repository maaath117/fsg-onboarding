"""Agent 2 · 材料核对（成员 A：陆文雨 @Emily-0717 实现）

委托契约：`agents/contracts.py → CONTRACTS["agent2_material_check"]`
接口约定：`docs/03-接口与数据约定.md#agent2_material_check`

本文件是**入口 + 统一信封**：把调度器传进来的 ctx 收成内核需要的两个入参，
调 `agents/member_a/agent.py`，再统一包成 `envelope(agent, status, data, reason, evidence)`。

分层（避免目录名带连字符导致 import 不了）：
    agents/agent2_material_check.py   本文件：入口 + 信封 + 异常收编
    agents/member_a/agent.py          Agent 2 内核（契约校验 / 权限门禁 / 结论）
    agents/member_a/models.py         输入契约校验（缺字段报错、原件内容拒收）
    agents/member_a/guard.py          权限门禁 + 执行留痕
    skills/material_check.py          材料核对工具包（有/缺/待核 规则表）

ctx = {employee, checklist, material_package}
    checklist        = Agent 1 的 data（region / version / effective_from / items）
    material_package = data/material_packages.json["packages"][emp_code]（只有元数据：file/name/readable/note）
"""
from __future__ import annotations

from typing import Any

from agents.base import STATUS_ERROR, STATUS_OK, STATUS_UNRESOLVED, envelope
from agents.member_a.agent import MaterialCheckAgent
from agents.member_a.models import ContractError

AGENT_NAME = "agent2_material_check"

_AGENT = MaterialCheckAgent(AGENT_NAME)

# 内核状态 → 统一信封状态（只允许 docs/03 规定的三个值）
_STATUS_MAP = {"ok": STATUS_OK, "unresolved": STATUS_UNRESOLVED}


def run(ctx: dict[str, Any]) -> dict[str, Any]:
    """跑一次材料核对，永远返回统一结果信封，不向上抛异常。"""
    ctx = ctx or {}
    checklist = ctx.get("checklist") or {}
    material_package = ctx.get("material_package") or {}
    employee = ctx.get("employee") or {}

    try:
        raw = _AGENT.run(checklist, material_package, employee)
    except ContractError as exc:
        # 契约不合法：不硬猜、不带病往下跑，交调度器收编
        return envelope(
            AGENT_NAME,
            STATUS_ERROR,
            reason="contract_invalid",
            evidence={
                "error": str(exc),
                "interface": "docs/03-接口与数据约定.md#agent2_material_check",
            },
        )
    except Exception as exc:  # noqa: BLE001 —— 单路异常必须被收编，不拖垮 Agent 3/4
        return envelope(
            AGENT_NAME,
            STATUS_ERROR,
            reason=f"exception:{type(exc).__name__}",
            evidence={"error": str(exc)},
        )

    status = _STATUS_MAP.get(raw.get("status"), STATUS_ERROR)
    return envelope(
        AGENT_NAME,
        status,
        data=raw.get("data") or {},
        reason=raw.get("reason"),
        evidence=raw.get("evidence") or {},
    )
