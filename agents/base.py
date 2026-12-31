"""Agent 通用约定：统一结果信封（envelope）。

所有 Agent 的 run(ctx) 都返回同一个信封结构，调度器只认这三个 status：
    "ok"          干完了，data 里是结构化产出
    "unresolved"  自己按契约判不了/缺前置，不硬猜（交给调度器决定降级或转人工）
    "error"       抛异常或契约不合法（由调度器兜底，不拖垮其他路）
"""
from __future__ import annotations

from typing import Any

STATUS_OK = "ok"
STATUS_UNRESOLVED = "unresolved"
STATUS_ERROR = "error"

ALL_STATUSES = (STATUS_OK, STATUS_UNRESOLVED, STATUS_ERROR)


def envelope(
    agent: str,
    status: str,
    *,
    data: dict[str, Any] | None = None,
    reason: str | None = None,
    evidence: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """构造统一结果信封。status 不是合法值直接报错，避免下游拿到脏状态。"""
    if status not in ALL_STATUSES:
        raise ValueError(f"非法 status: {status!r}")
    return {
        "agent": agent,
        "status": status,
        "data": data or {},
        "reason": reason,
        "evidence": evidence or {},
    }
