"""Agent 3 · 变更影响（成员 B 负责 —— 占位实现，待成员 B 替换本文件）

委托契约：agents/contracts.py → CONTRACTS["agent3_change_impact"]
专属 Skill：成员 B 自己实现的「变更影响工具包」

你要做的（题目原文）：
    检查员工调动记录，判断是否需要追加或取消某些材料。
    权限：只读调动记录；写变更影响项。
    验收：调动前后差异逐条列清。
    失败行为：调动信息不全 → 标「先核实调动生效日」。

输入 ctx = {employee, checklist, transfers, checklists}
    checklist: Agent 1 锁定的目标（调动后）版本
    transfers: data/transfer_records.json["transfers"].get(emp_code, [])
    checklists: 地区清单版本表全表（用于找调动前地区的版本做差）
"""
from __future__ import annotations

from typing import Any

from agents.base import STATUS_UNRESOLVED, envelope

AGENT_NAME = "agent3_change_impact"


def run(ctx: dict[str, Any]) -> dict[str, Any]:
    """TODO(成员 B)：替换为真实实现，保持返回统一结果信封。"""
    _ = ctx

    return envelope(
        AGENT_NAME,
        STATUS_UNRESOLVED,
        reason="not_implemented",
        evidence={
            "owner": "成员 B",
            "todo": "校验调动记录完整性（effective_date/confirmed），比对调动前后清单版本，输出 added_item_ids / removed_item_ids / changed_items",
            "interface": "docs/03-接口与数据约定.md#agent3_change_impact",
        },
    )
