"""审计日志器（底座 Skill · 组长负责）

职责：按 agent 记录 输入 / 输出 / 决定 / 命中规则，支持事后倒查是哪个边界出了问题。
本案例要求的落盘字段（题目原文）：
    员工代号、服务地区、清单版本、地区表生效日、缺项编号、是否人工改判

为什么用 JSONL：一行一条、纯追加写，旧记录不会被改写；出事时 grep / jq 就能倒查。
注意：这里只记"结论与依据"，不记原始材料原文（治理红线：原始材料不落日志）。
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from threading import Lock

_WRITE_LOCK = Lock()


class AuditLogger:
    """一次运行一个 run_id，所有事件追加写入同一个 JSONL 文件。"""

    def __init__(self, log_path: str | Path = "logs/audit.jsonl") -> None:
        self.path = Path(log_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        self.run_id = f"{stamp}-{uuid.uuid4().hex[:6]}"

    def log(
        self,
        event: str,
        *,
        agent: str | None = None,
        status: str | None = None,
        employee_code: str | None = None,
        service_region: str | None = None,
        checklist_version: str | None = None,
        effective_from: str | None = None,
        missing_item_ids: list[str] | None = None,
        human_override: bool | None = None,
        detail: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """写一条审计事件并返回该记录。

        human_override 用三态：None=没有人工改判记录 / True=人工改判过 / False=人工确认未改判。
        """
        record: dict[str, Any] = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "run_id": self.run_id,
            "event": event,
            "agent": agent,
            "status": status,
            "employee_code": employee_code,
            "service_region": service_region,
            "checklist_version": checklist_version,
            "effective_from": effective_from,
            "missing_item_ids": list(missing_item_ids or []),
            "human_override": human_override,
            "detail": detail or {},
        }
        with _WRITE_LOCK, self.path.open("a", encoding="utf-8") as fp:
            fp.write(json.dumps(record, ensure_ascii=False) + "\n")
        return record

    def record_override(
        self,
        *,
        employee_code: str | None,
        operator: str,
        field: str,
        before: Any,
        after: Any,
        reason: str = "",
        service_region: str | None = None,
        checklist_version: str | None = None,
    ) -> dict[str, Any]:
        """记录一次人工改判（服务顾问把系统结论改掉）。

        改判是治理上最敏感的动作：谁改的、改了哪个字段、改前改后是什么、为什么改，
        全部落审计；human_override=True 便于倒查时一眼筛出。
        """
        return self.log(
            "human_override",
            agent="human",
            status="overridden",
            employee_code=employee_code,
            service_region=service_region,
            checklist_version=checklist_version,
            human_override=True,
            detail={
                "operator": operator,
                "field": field,
                "before": before,
                "after": after,
                "reason": reason,
            },
        )

    def read_all(self) -> list[dict[str, Any]]:
        """读回本文件全部记录（供演示/测试倒查用）。"""
        if not self.path.exists():
            return []
        with self.path.open("r", encoding="utf-8") as fp:
            return [json.loads(line) for line in fp if line.strip()]
