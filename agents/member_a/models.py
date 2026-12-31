"""Agent 2 的输入契约校验（成员 A）。

只认两样东西，别的都给不进来：
  checklist   —— Agent 1 锁定的清单版本（version / region / effective_from / items）
  package     —— 员工材料包 **元数据**（submitted 列表）

原则：
  * 字段缺失 → 抛 ContractError（外层转成 error 信封），不补默认值
  * 出现原件/影像内容字段 → 直接拒收（本 agent 只读元数据，不下载原件）
"""
from __future__ import annotations

from typing import Any

# 材料包元数据允许的字段（多出来的字段会被门禁裁掉，只有这些能进比对逻辑）
ALLOWED_META_FIELDS = ("file", "name", "readable", "note")

# 一旦出现这些字段，说明上游把原件/影像塞进来了 —— 本 agent 无权读，直接拒收
FORBIDDEN_CONTENT_FIELDS = (
    "content",
    "content_b64",
    "bytes",
    "raw_bytes",
    "base64",
    "image",
    "image_url",
    "preview_url",
    "ocr_text",
    "path",
    "local_path",
)


class ContractError(ValueError):
    """输入契约不成立：字段缺失、类型不对、夹带原件内容。"""


def _require(payload: dict, key: str, kind, where: str) -> Any:
    if key not in payload:
        raise ContractError(f"{where} 缺少必填字段 {key}")
    value = payload[key]
    if kind is bool:
        if not isinstance(value, bool):
            raise ContractError(f"{where}.{key} 必须是布尔值，收到 {value!r}")
        return value
    if not isinstance(value, kind):
        raise ContractError(f"{where}.{key} 类型不对：期望 {kind.__name__}，收到 {type(value).__name__}")
    return value


def parse_checklist(payload: Any) -> dict[str, Any]:
    """校验并规整 Agent 1 的清单数据。"""
    if not isinstance(payload, dict):
        raise ContractError("checklist 必须是对象（Agent 1 的 data）")

    version = _require(payload, "version", str, "checklist")
    if not version.strip():
        raise ContractError("checklist.version 不能为空")
    region = str(payload.get("region") or "")
    effective_from = str(payload.get("effective_from") or "")

    items = _require(payload, "items", list, "checklist")
    if not items:
        raise ContractError("checklist.items 为空：没有条目就没法逐项核对")

    seen: set[str] = set()
    normalized: list[dict[str, Any]] = []
    for index, raw in enumerate(items):
        where = f"checklist.items[{index}]"
        if not isinstance(raw, dict):
            raise ContractError(f"{where} 必须是对象")
        item_id = _require(raw, "item_id", str, where)
        if not item_id.strip():
            raise ContractError(f"{where}.item_id 不能为空")
        if item_id in seen:
            raise ContractError(f"清单条目编号重复：{item_id}")
        if (type(raw.get("quantity")) is not int or raw["quantity"] < 1
                or type(raw.get("required")) is not bool):
            raise ContractError("数量和必交标记无效")
        seen.add(item_id)
        name = _require(raw, "name", str, where)
        if not name.strip() or any(x["name"].strip() == name.strip() for x in normalized):
            raise ContractError("清单名称为空或重复")
        normalized.append(
            {
                "item_id": item_id,
                "name": name,
                "quantity": raw.get("quantity") or 1,
                "required": raw.get("required", True),
                "format": raw.get("format"),
            }
        )

    return {
        "version": version,
        "region": region,
        "effective_from": effective_from,
        "items": normalized,
    }


def parse_package(payload: Any) -> dict[str, Any]:
    """校验材料包元数据，并把非白名单字段裁掉（原件内容一律拒收）。"""
    if not isinstance(payload, dict):
        raise ContractError("material_package 必须是对象")

    hit = [k for k in FORBIDDEN_CONTENT_FIELDS if k in payload]
    if hit:
        raise ContractError(f"材料包不允许携带原件/影像内容字段：{sorted(hit)}")

    submitted_raw = _require(payload, "submitted", list, "material_package")
    submitted: list[dict[str, Any]] = []
    for index, raw in enumerate(submitted_raw):
        where = f"material_package.submitted[{index}]"
        if not isinstance(raw, dict):
            raise ContractError(f"{where} 必须是对象")
        entry_hit = [k for k in FORBIDDEN_CONTENT_FIELDS if k in raw]
        if entry_hit:
            raise ContractError(f"{where} 携带原件/影像内容字段：{sorted(entry_hit)}")
        name = _require(raw, "name", str, where)
        file = _require(raw, "file", str, where)
        if not file.strip() or any(x["file"] == file.strip() for x in submitted):
            raise ContractError("附件编号为空或重复")
        if not name.strip() or not isinstance(raw.get("note", ""), str):
            raise ContractError("材料名称或备注异常")
        submitted.append(
            {
                "file": file.strip(),
                "name": name,
                "readable": _require(raw, "readable", bool, where),
                "note": raw.get("note") or "",
            }
        )

    return {"submitted": submitted}
