"""Agent 2 · 材料核对（成员 A 负责 —— 占位实现，待成员 A 替换本文件）

委托契约：agents/contracts.py → CONTRACTS["agent2_material_check"]
专属 Skill：成员 A 自己实现的「材料核对工具包」

你要做的（题目原文）：
    逐项检查员工已交材料，标出 有 / 缺 / 待核。
    权限：只读材料包元数据；写材料状态；不下载原件。
    验收：缺项能定位到清单条目。
    失败行为：材料项无法识别 → 标「需人工看原件」（该项待核，不得判「有」）。

输入 ctx = {employee, checklist, material_package}
    checklist: Agent 1 的 data（region / version / effective_from / items）
    material_package: data/material_packages.json["packages"][emp_code]
"""
from __future__ import annotations

from typing import Any

from agents.base import STATUS_UNRESOLVED, envelope

AGENT_NAME = "agent2_material_check"


def run(ctx: dict[str, Any]) -> dict[str, Any]:
    """TODO(成员 A)：替换为真实实现，保持返回统一结果信封。"""
    _ = ctx  # 占位，不读取输入

    # 占位实现：还没写，所以如实报 unresolved，绝不假装"核对完了"
    return envelope(
        AGENT_NAME,
        STATUS_UNRESOLVED,
        reason="not_implemented",
        evidence={
            "owner": "成员 A",
            "todo": "对照 checklist.items 逐项核对 material_package.submitted，输出 items / missing_item_ids / pending_item_ids",
            "interface": "docs/03-接口与数据约定.md#agent2_material_check",
        },
    )
