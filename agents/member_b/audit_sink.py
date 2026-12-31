# -*- coding: utf-8 -*-
"""
审计记录落点（对接组长的「审计日志器」）。
Agent 3 只负责把「输入 / 决定 / 命中规则 / 输出」按约定格式吐出来，日志器本身由组长实现。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List


class MemoryAuditSink:
    """把审计记录存在内存里，测试和演示用。"""

    def __init__(self) -> None:
        self.records: List[Dict[str, Any]] = []

    def __call__(self, record: Dict[str, Any]) -> None:
        self.records.append(record)


class JsonlAuditSink:
    """按行追加写入 JSONL 文件，每条审计记录一行，方便事后倒查。"""

    def __init__(self, path: str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def __call__(self, record: Dict[str, Any]) -> None:
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
