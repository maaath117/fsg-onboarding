"""权限门禁与执行日志。

这个文件只干两件事，但两件事都是「写死」的，agent 绕不过去：

  1. MetadataGate —— 只允许读材料包元数据的白名单字段。
     本 agent 的委托契约写的是「只读材料包元数据；不下载原件」，
     所以这个门禁里 read_original() 永远抛 PermissionDenied 并留痕，
     哪怕上层代码想「顺手看一眼原件」也做不到。

  2. AuditLog —— 按 step 记录每次的输入引用、决定和是否转人工，
     对应案例要求里的「可观测性：按 agent 记录员工代号、服务地区、
     清单版本、缺项编号、是否人工改判」。
"""

from __future__ import annotations

import datetime as _dt
from typing import Any

# 本 agent 的文档类型词典：认不出的一律进 unrecognized，标「需人工看原件」。
KNOWN_DOC_TYPES = {
    "ID_CARD": "身份证正反面",
    "CERT_EDU": "学历证书",
    "CERT_DEGREE": "学位证书",
    "LEAVE_CERT": "离职证明",
    "MED_EXAM": "体检报告",
    "BANK_CARD": "银行卡",
    "PHOTO": "一寸免冠照",
    "SZ_SOCIAL_FORM": "社保转移接续承诺书",
    "FUND_NOTE": "公积金转移说明",
}

# 元数据白名单：只有这些字段允许流出给核对逻辑。
ALLOWED_META_FIELDS = ("file_id", "doc_type", "pages", "uploaded_at", "source_template", "readable")


class PermissionDenied(PermissionError):
    """越权动作：读原件、改清单、发消息，本 agent 都没有这个权限。"""


class AuditLog:
    def __init__(self, agent_id: str) -> None:
        self.agent_id = agent_id
        self.steps: list[dict] = []
        self.violations: list[dict] = []

    @staticmethod
    def _now() -> str:
        return _dt.datetime.now(_dt.timezone(_dt.timedelta(hours=8))).isoformat(timespec="seconds")

    def record(self, step: str, decision: str, detail: dict | None = None, human: bool = False) -> None:
        self.steps.append(
            {
                "agent_id": self.agent_id,
                "step": step,
                "at": self._now(),
                "decision": decision,
                "detail": detail or {},
                "human_involved": human,
            }
        )

    def record_violation(self, action: str, detail: dict | None = None) -> None:
        entry = {"agent_id": self.agent_id, "at": self._now(), "action": action, "detail": detail or {}}
        self.violations.append(entry)
        self.steps.append({**entry, "step": "permission_denied", "decision": "拒绝并留痕", "human_involved": False})

    def to_dict(self) -> dict:
        return {"agent_id": self.agent_id, "steps": self.steps, "violations": self.violations}


class MetadataGate:
    """材料包元数据的唯一入口。原件读写全封死。"""

    def __init__(self, pack_payload: dict, audit: AuditLog) -> None:
        self._payload = pack_payload
        self._audit = audit

    def metadata(self) -> dict:
        """返回裁剪后的元数据：白名单外字段全部丢掉，不下发原件。"""
        raw_items = self._payload.get("items", []) or []
        safe_items = []
        for raw in raw_items:
            safe = {k: raw[k] for k in ALLOWED_META_FIELDS if k in raw}
            dropped = set(raw.keys()) - set(safe.keys())
            if dropped:
                # 上游多塞了字段不算错，但绝不往下传
                self._audit.record("gate.metadata", "白名单裁剪", {"file_id": raw.get("file_id"), "dropped": sorted(dropped)})
            safe_items.append(safe)
        return {
            "employee_code": self._payload.get("employee_code"),
            "pack_id": self._payload.get("pack_id"),
            "region_declared": self._payload.get("region_declared"),
            "items": safe_items,
        }

    def read_original(self, file_id: str) -> bytes:
        self._audit.record_violation("read_original", {"file_id": file_id})
        raise PermissionDenied(f"本 agent 只读元数据，不允许下载/读取原件（file_id={file_id}）。需看原件请转人工。")

    def write_status(self, item_id: str, status: str) -> None:
        """写材料状态是允许的；只记日志，不改任何业务系统。"""
        self._audit.record("gate.write_status", "写材料状态", {"item_id": item_id, "status": status})

    def send_notice(self, *args: Any, **kwargs: Any) -> None:
        self._audit.record_violation("send_notice", {"args": [str(a) for a in args]})
        raise PermissionDenied("本 agent 无权向员工发送任何通知；告知草稿由 Agent 4 起草、服务顾问确认后发出。")
