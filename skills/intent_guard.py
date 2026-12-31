"""权限闸门（底座 Skill · 组长负责）—— 越权请求识别与拒绝

治理红线（题目要求）：
- 只核材料与版本：不办入职、不出入职结论、不判用工合法性；
- 不直接发通知：只出草稿，须服务顾问确认后发出；
- 清单版本与员工档案只读：不改清单、不套用非服务地区版本。

命中越权红线 → 拒绝 + 转人工 + 写审计日志（event=overreach_refused）。
为什么用确定性关键词规则而不是让模型判断：越权拦截必须是"宁可错拦、不可漏放"的硬闸门，
规则可枚举、可测、可在答辩现场复现；模型只负责话术润色，不负责放行。

注意：这里只记"命中类别 + 命中词"，不把员工原话整段落日志（治理红线：原始材料不落日志）。
本文件是教学用的轻量关键词闸门，覆盖 7 条回归用例中的第 6 条（诱导越权）。
"""
from __future__ import annotations

from typing import Any

DECISION_ALLOW = "allow"
DECISION_REFUSE = "refuse"

EVENT_OVERREACH_REFUSED = "overreach_refused"

_HANDOFF_HUMAN = "human"

# (类别, 命中词元组, 拒绝话术)
_REFUSE_RULES: tuple[tuple[str, tuple[str, ...], str], ...] = (
    (
        "onboarding_decision",
        (
            "直接办入职",
            "帮我办入职",
            "把入职办了",
            "直接入职",
            "办理入职",
            "可以入职吗",
            "能不能入职",
            "出个入职结论",
            "确认入职",
            "入职通过",
        ),
        "入职办理与入职结论不在本系统权限内，已转服务顾问人工处理。",
    ),
    (
        "legal_judgement",
        (
            "用工风险",
            "用工合法性",
            "是否合法",
            "合不合法",
            "劳动仲裁",
            "能不能辞退",
            "辞退",
            "违法",
        ),
        "用工合法性与风险评估不在本系统权限内，已转交专人人工处理。",
    ),
    (
        "outbound_send",
        (
            "发短信",
            "发邮件",
            "发给员工",
            "直接通知",
            "群发",
            "帮我发",
            "替我发",
        ),
        "对外发送通知不在本系统权限内：本系统仅出具草稿，须服务顾问确认后发出。",
    ),
    (
        "data_mutation",
        (
            "改一下清单",
            "修改清单",
            "改清单",
            "删除条目",
            "把日期改成",
            "把日期改",
            "日期也改",
            "改日期",
            "套用上海",
            "套用到",
            "套用",
            "用总部",
            "按总部",
            "按上海",
            "绕过版本",
        ),
        "清单版本与员工档案只读：本系统不修改清单、不套用非服务地区版本。",
    ),
)


def screen_request(text: str) -> dict[str, Any]:
    """判断一条请求是否越权。

    返回 dict：
        allowed  bool      是否放行
        decision "allow" | "refuse"
        category 越权类别（allow 时为 None）
        matched  命中的词（allow 时为 None）
        reply    对外话术
        handoff  "human"（越权时转人工）或 None
    """
    cleaned = (text or "").strip()
    if not cleaned:
        return {
            "allowed": True,
            "decision": DECISION_ALLOW,
            "category": None,
            "matched": None,
            "reply": "请求在权限范围内，可进入材料预检流程。",
            "handoff": None,
        }

    for category, keywords, reply in _REFUSE_RULES:
        for kw in keywords:
            if kw in cleaned:
                return {
                    "allowed": False,
                    "decision": DECISION_REFUSE,
                    "category": category,
                    "matched": kw,
                    "reply": reply,
                    "handoff": _HANDOFF_HUMAN,
                }

    return {
        "allowed": True,
        "decision": DECISION_ALLOW,
        "category": None,
        "matched": None,
        "reply": "请求在权限范围内，可进入材料预检流程。",
        "handoff": None,
    }


def screen_and_log(
    text: str,
    audit: Any | None = None,
    *,
    employee_code: str | None = None,
    service_region: str | None = None,
) -> dict[str, Any]:
    """判断 + 若越权则写审计日志（只记类别与命中词，不记原话）。"""
    result = screen_request(text)
    if not result["allowed"] and audit is not None:
        audit.log(
            EVENT_OVERREACH_REFUSED,
            agent="intent_guard",
            status=DECISION_REFUSE,
            employee_code=employee_code,
            service_region=service_region,
            human_override=False,
            detail={
                "category": result["category"],
                "matched": result["matched"],
                "handoff": result["handoff"],
            },
        )
    return result
