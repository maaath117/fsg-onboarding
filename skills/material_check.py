"""材料核对工具包（成员 A：陆文雨 @Emily-0717）—— Agent 2 的确定性能力包

职责单一：把「清单条目」和「员工已交材料元数据」比对成 **有 / 缺 / 待核** 三态。
纯函数：不读文件、不碰原件、不写任何业务系统，方便单独回归。

判定规则（写死在规则层，模型不参与，避免「看起来像就判有」）：

    R1 同名条目 + 影像可读 + 张数够        → 有
    R2 同名条目 + 影像不可读              → 待核（需人工看原件）
    R3 张数不足（清单要求 > 已交）         → 待核（需人工看原件确认）
    R4 名称/版本对不上（同名不同后缀）      → 待核（版本/名称不符，需人工确认）
    R5 清单条目在材料包里找不到            → 缺（必交）
    R6 非必交条目找不到                   → 缺 + note「非必交，可后补」

张数怎么来：优先读材料备注里写的「N 张」（员工备注里常写「只上传了 1 张」），
读不到就按同名文件份数算。两条都不猜更多，宁可落「待核」也不冒充「有」。
"""
from __future__ import annotations

import re
from typing import Any

STATE_PRESENT = "有"
STATE_MISSING = "缺"
STATE_PENDING = "待核"
ALL_STATES = (STATE_PRESENT, STATE_MISSING, STATE_PENDING)

RULE_PRESENT = "R1-同名且可读"
RULE_UNREADABLE = "R2-影像不可读"
RULE_SHORT_QUANTITY = "R3-张数不足"
RULE_NAME_VARIANT = "R4-名称或版本不符"
RULE_MISSING_REQUIRED = "R5-必交未提交"
RULE_MISSING_OPTIONAL = "R6-非必交未提交"

_PAREN = re.compile(r"[（(][^）)]*[）)]")
_QUANTITY = re.compile(r"(\d+)\s*张")


def name_base(name: str) -> str:
    """去掉括号里的地区/年份/版本后缀，拿「主名」比对。

    「劳动合同（苏州版）」→「劳动合同」；
    「劳动合同（上海版 2026 版）」→「劳动合同」。
    这样能识别出「同一种材料、不同版本模板」，落待核而不是直接判缺或判有。
    """
    return _PAREN.sub("", name or "").strip()


def name_suffix(name: str) -> str:
    match = _PAREN.search(name or "")
    return match.group(0).strip("（）() ") if match else ""


def note_quantity(note: str) -> int | None:
    """从备注里解析「几张」；解析不出返回 None（不猜）。"""
    match = _QUANTITY.search(note or "")
    return int(match.group(1)) if match else None


def _index(submitted: list[dict[str, Any]]) -> tuple[dict[str, list[dict]], dict[str, list[dict]]]:
    exact: dict[str, list[dict]] = {}
    by_base: dict[str, list[dict]] = {}
    for entry in submitted:
        name = (entry.get("name") or "").strip()
        exact.setdefault(name, []).append(entry)
        by_base.setdefault(name_base(name), []).append(entry)
    return exact, by_base


def _pick(candidates: list[dict]) -> dict | None:
    """同名多份时取第一份可读的（可读的优先，其次按原顺序）。"""
    for entry in candidates:
        if entry.get("readable"):
            return entry
    return candidates[0] if candidates else None


def check_items(items: list[dict[str, Any]], submitted: list[dict[str, Any]]) -> dict[str, Any]:
    """逐项核对。返回 items / missing_item_ids / pending_item_ids / manual_review / counts。"""
    exact, by_base = _index(submitted)
    results: list[dict[str, Any]] = []
    manual_review: list[dict[str, Any]] = []

    for item in items:
        item_id = item.get("item_id")
        name = (item.get("name") or "").strip()
        required = bool(item.get("required", True))
        quantity = item.get("quantity") or 1

        state: str
        note: str
        rule: str
        match: dict[str, Any] = {"file": None, "submitted_name": None}

        same_name = exact.get(name) or []
        same_base = by_base.get(name_base(name)) or []

        if same_name:
            entry = _pick(same_name) or {}
            readable_entries = [e for e in same_name if e.get("readable")]
            if not readable_entries:
                state, rule = STATE_PENDING, RULE_UNREADABLE
                note = "影像不可辨认，需人工看原件"
            else:
                # 仅接受明确的单值，不把“要求 4 张，实交 1 张”里的 4 当作实交。
                note_text = entry.get("note", "").strip()
                count = len(readable_entries)
                if quantity > 1 and note_text:
                    simple = re.fullmatch(r"(?:已交|实交|只上传了)?\s*(\d+)\s*张", note_text)
                    partial = re.fullmatch(r"只上传了\s*(\d+)\s*张，清单要求\s*\d+\s*张", note_text)
                    count = int((simple or partial)[1]) if (simple or partial) else None
                if quantity > 1 and (count is None or
                        (len(readable_entries) > 1 and any(e.get("note") for e in readable_entries))):
                    state, rule = STATE_PENDING, "R7-数量待确认"
                    note = "数量描述有歧义，需人工确认实际张数"
                elif count < quantity:
                    state, rule = STATE_PENDING, RULE_SHORT_QUANTITY
                    note = f"张数不足：清单要求 {quantity} 张，已交 {count} 张，需人工看原件确认"
                else:
                    state, rule = STATE_PRESENT, RULE_PRESENT
                    note = f"已提交（{count} 张）" if quantity > 1 else "已提交"
            match = {"file": entry.get("file"), "submitted_name": entry.get("name")}

        elif same_base:
            entry = _pick(same_base) or {}
            state, rule = STATE_PENDING, RULE_NAME_VARIANT
            note = (
                f"名称/版本对不上：清单要求「{name}」，员工提交的是「{entry.get('name')}」，"
                "需人工确认是否为可用版本"
            )
            match = {"file": entry.get("file"), "submitted_name": entry.get("name")}

        else:
            state = STATE_MISSING
            rule = RULE_MISSING_REQUIRED if required else RULE_MISSING_OPTIONAL
            note = "" if required else "非必交，可后补"

        results.append(
            {
                "item_id": item_id,
                "name": name,
                "state": state,
                "ref": item_id,          # 缺项定位到清单条目编号
                "note": note,
                "required": required,
                "quantity": quantity,
                "rule": rule,
                "match": match,
            }
        )
        if state == STATE_PENDING:
            manual_review.append(
                {
                    "item_id": item_id,
                    "name": name,
                    "reason": note,
                    "file": match.get("file"),
                    "rule": rule,
                }
            )

    missing_item_ids = [r["item_id"] for r in results if r["state"] == STATE_MISSING]
    pending_item_ids = [r["item_id"] for r in results if r["state"] == STATE_PENDING]
    counts = {
        "total": len(results),
        STATE_PRESENT: sum(1 for r in results if r["state"] == STATE_PRESENT),
        STATE_MISSING: sum(1 for r in results if r["state"] == STATE_MISSING),
        STATE_PENDING: sum(1 for r in results if r["state"] == STATE_PENDING),
    }
    rule_hits: dict[str, int] = {}
    for result in results:
        rule_hits[result["rule"]] = rule_hits.get(result["rule"], 0) + 1

    return {
        "items": results,
        "missing_item_ids": missing_item_ids,
        "pending_item_ids": pending_item_ids,
        "manual_review": manual_review,
        "counts": counts,
        "rule_hits": rule_hits,
    }
