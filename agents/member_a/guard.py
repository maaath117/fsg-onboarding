"""权限门禁与执行留痕（成员 A）。

委托契约里的权限写的是：
    只读：材料包元数据（文件名、材料名、readable、备注）
    可写：每项材料状态与对应条目编号
    禁止：下载/打开原件、改动清单、发消息

所以这个模块把三件事**写死**，agent 代码绕不过去：
  1. MaterialGate.metadata()  只下放元数据白名单，多出来的字段裁掉并留痕
  2. MaterialGate.read_original() / send_notice()  永远抛 PermissionDenied，并记 violation
  3. AuditTrail  按 step 记输入引用 / 决定 / 是否转人工，供审计倒查
"""
from __future__ import annotations

import datetime as _dt
from typing import Any

from agents.member_a.models import ALLOWED_META_FIELDS


class PermissionDenied(PermissionError):
    """越权动作：读原件、改清单、发消息。本 agent 没有这些能力。"""


class AuditTrail:
    """本 agent 内部的执行留痕（和组长的 logs/audit.jsonl 分开：这只属于这一路）。"""

    def __init__(self, agent_name: str) -> None:
        self.agent_name = agent_name
        self.steps: list[dict[str, Any]] = []
        self.violations: list[dict[str, Any]] = []

    @staticmethod
    def _now() -> str:
        return _dt.datetime.now(_dt.timezone(_dt.timedelta(hours=8))).isoformat(timespec="seconds")

    def record(self, step: str, decision: str, detail: dict | None = None, human: bool = False) -> None:
        self.steps.append(
            {
                "agent": self.agent_name,
                "step": step,
                "at": self._now(),
                "decision": decision,
                "detail": detail or {},
                "human_involved": human,
            }
        )

    def record_violation(self, action: str, detail: dict | None = None) -> None:
        entry = {"agent": self.agent_name, "at": self._now(), "action": action, "detail": detail or {}}
        self.violations.append(entry)
        self.steps.append({**entry, "step": "permission_denied", "decision": "拒绝并留痕", "human_involved": False})

    def to_dict(self) -> dict[str, Any]:
        return {
            "agent": self.agent_name,
            "steps": list(self.steps),
            "violations": list(self.violations),
        }


class MaterialGate:
    """材料包的唯一入口：只下元数据，原件读写全封死。"""

    def __init__(self, package: dict[str, Any], trail: AuditTrail | None = None) -> None:
        self._package = package
        self.trail = trail or AuditTrail("agent2_material_check")

    def metadata(self) -> dict[str, Any]:
        """返回白名单裁剪后的元数据。"""
        submitted = []
        for entry in self._package.get("submitted", []) or []:
            safe = {k: entry.get(k) for k in ALLOWED_META_FIELDS if k in entry}
            dropped = sorted(set(entry) - set(safe))
            if dropped:
                self.trail.record(
                    "gate.metadata",
                    "白名单裁剪",
                    {"file": entry.get("file"), "dropped": dropped},
                )
            submitted.append(safe)
        return {"submitted": submitted}

    def read_original(self, file_id: str) -> bytes:
        """读原件 → 一律拒绝。要看原件只能转人工。"""
        self.trail.record_violation("read_original", {"file": file_id})
        raise PermissionDenied(
            f"本 agent 只读材料包元数据，不允许下载/打开原件（file={file_id}）。需要看原件请转人工。"
        )

    def send_notice(self, *args: Any, **kwargs: Any) -> None:
        """发通知不在这条路上：告知草稿由 Agent 4 起草、服务顾问确认后发出。"""
        self.trail.record_violation("send_notice", {"args": [str(a) for a in args]})
        raise PermissionDenied("本 agent 无权向员工发送任何通知；只写材料状态，不发消息。")

    def write_state(self, item_id: str, state: str) -> None:
        """写材料状态是契约允许的，只落留痕，不改任何业务系统。"""
        self.trail.record("gate.write_state", "写材料状态", {"item_id": item_id, "state": state})
