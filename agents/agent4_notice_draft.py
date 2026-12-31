"""Agent 4 · 一次告知草稿（成员 C 负责 —— 占位实现，待成员 C 替换本文件）

委托契约：agents/contracts.py → CONTRACTS["agent4_notice_draft"]
专属 Skill：成员 C 自己实现的「一次告知草稿工具包」

你要做的（题目原文）：
    把缺项和依据合成一张给员工的大白话补件单。
    权限：只读前三路结果；写告知草稿；不发消息。
    验收：一次列齐，每条注明依据版本。
    失败行为：任一路未决 → 只出「正在核实」，不列不全清单。

输入 ctx = {employee, checklist, upstream}
    checklist: Agent 1 的 data（version / effective_from / items）
    upstream: {"agent1_region_match": 信封, "agent2_material_check": 信封, "agent3_change_impact": 信封}
"""
from __future__ import annotations

from typing import Any

from agents.base import STATUS_UNRESOLVED, envelope

AGENT_NAME = "agent4_notice_draft"


def run(ctx: dict[str, Any]) -> dict[str, Any]:
    """TODO(成员 C)：替换为真实实现，保持返回统一结果信封。"""
    _ = ctx

    return envelope(
        AGENT_NAME,
        STATUS_UNRESOLVED,
        reason="not_implemented",
        evidence={
            "owner": "成员 C",
            "todo": "读取 upstream 三路状态：全 ok → 汇总缺项与变更、每条带依据版本号生成补件单草稿；任一路非 ok → 只出「正在核实」",
            "interface": "docs/03-接口与数据约定.md#agent4_notice_draft",
        },
    )
