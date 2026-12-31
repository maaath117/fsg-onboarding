# -*- coding: utf-8 -*-
"""
可选：用本地 Ollama 把结构化结果改写成大白话草稿（真实的本地 LLM 调用，不需要密钥）。

原则：模型只负责「把确定性结果说成人话」，不负责算差异，也不得下「可以入职」之类的结论。
"""
from __future__ import annotations

import json
import os
import urllib.request
from typing import Any, Dict

DEFAULT_HOST = "http://localhost:11434"
DEFAULT_MODEL = "qwen3.5:4b"

SYSTEM_PROMPT = (
    "你是人事外包服务团队的内部助理。你的任务只是把一份「变更影响」结构化结果改写成给服务顾问看的大白话草稿。\n"
    "硬性要求：\n"
    "1. 只能使用输入里给出的条目，不得增删或推测任何材料项；每条都要保留条目编号和依据版本号。\n"
    "2. 必须区分「需追加」「不再要求」「条目调整」「保持不变」四类。\n"
    "3. 禁止输出「可以入职」「不能入职」「用工是否合法」等结论；禁止声称已经通知员工。\n"
    "4. 用简体中文，使用短句列表。\n"
    "5. 每一条都必须严格按这个格式写：[条目编号] 材料名称（必填/选填）—— 依据版本 XXX。条目编号和依据版本号一个都不能省略。"
)


def _compact(impact: Dict[str, Any]) -> Dict[str, Any]:
    """只把模型需要的字段喂进去，减少噪声。"""
    out = {}
    for group in ("added", "removed", "changed", "unchanged"):
        out[group] = [
            {"item_id": i["item_id"], "item_name": i["item_name"], "required": i.get("required"),
             "quantity": i.get("quantity"), "format": i.get("format"),
             "action": i["action"], "basis_version": i["basis_version"]}
            for i in impact.get(group, [])
        ]
    return out


def make_ollama_summarizer(model: str = None, host: str = None, timeout: int = 180):
    """返回一个 callable(result) -> str，供 ChangeImpactAgent(llm_summarizer=...) 使用。"""
    model = model or os.environ.get("OLLAMA_MODEL", DEFAULT_MODEL)
    host = (host or os.environ.get("OLLAMA_HOST", DEFAULT_HOST)).rstrip("/")

    def summarize(result: Dict[str, Any]) -> str:
        # qwen3 系列默认带「思考」模式，小模型会把输出预算全花在思考上导致正文为空，
        # 因此显式关闭 think，并给足输出长度。
        payload = {
            "model": model,
            "stream": False,
            "think": False,
            "options": {"num_predict": 800, "temperature": 0.2},
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": json.dumps(_compact(result.get("impact") or {}), ensure_ascii=False)},
            ],
        }
        req = urllib.request.Request(
            f"{host}/api/chat",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        text = body.get("message", {}).get("content", "").strip()
        if not text:
            raise RuntimeError("Ollama 返回了空内容")
        return text

    return summarize
