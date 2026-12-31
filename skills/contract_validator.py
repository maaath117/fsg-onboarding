"""委托契约校验器（底座 Skill · 组长负责）

派活前检查委托单六字段是否写全：目标 / 上下文 / 权限 / 预期输出 / 完成标准 / 失败行为。
原则：宁可不发，也不发残缺委托——少了任何一件，后面一定扯皮。
"""
from __future__ import annotations

from typing import Any

# 六字段的英文 key 与中文名（顺序即契约表顺序）
REQUIRED_FIELDS: tuple[str, ...] = (
    "goal",
    "context",
    "permissions",
    "expected_output",
    "completion_criteria",
    "failure_behavior",
)

FIELD_LABELS: dict[str, str] = {
    "goal": "目标",
    "context": "上下文",
    "permissions": "权限",
    "expected_output": "预期输出",
    "completion_criteria": "完成标准",
    "failure_behavior": "失败行为",
}


def _is_blank(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (list, tuple, dict, set)):
        return len(value) == 0
    return False


def validate_contract(contract: Any) -> dict[str, Any]:
    """校验委托单六字段。

    返回:
        {"ok": bool, "errors": [...], "missing_fields": [...], "checked_fields": [...]}
    """
    if not isinstance(contract, dict):
        return {
            "ok": False,
            "errors": ["委托单必须是一个 dict（键为六字段）"],
            "missing_fields": list(REQUIRED_FIELDS),
            "checked_fields": list(REQUIRED_FIELDS),
        }

    errors: list[str] = []
    missing: list[str] = []

    for field in REQUIRED_FIELDS:
        label = FIELD_LABELS[field]
        if field not in contract:
            missing.append(field)
            errors.append(f"缺少字段 {field}（{label}）")
            continue
        if _is_blank(contract[field]):
            errors.append(f"字段 {field}（{label}）为空")

    return {
        "ok": not errors,
        "errors": errors,
        "missing_fields": missing,
        "checked_fields": list(REQUIRED_FIELDS),
    }
