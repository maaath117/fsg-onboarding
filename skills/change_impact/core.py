# -*- coding: utf-8 -*-
"""
变更影响工具包（Skill）· 负责人：成员 B 陈嘉烨

确定性能力：把「调动前版本」和「调动后版本」两版入职材料清单做差，
输出 新增项 / 取消项 / 属性变更项 / 不变项。纯函数、不调模型、结果可复现。

输入  → 结构化清单版本 × 2（调动前版本、调动后版本）
输出  → 变更影响所需输出（每一条都带「依据版本号」）
"""
from __future__ import annotations

from typing import Any, Dict, List

# 比对「共有条目」时关注哪些字段
#   item_name  材料名称          required  是否必填
#   quantity   份数 / 张数       format    格式要求（如「近 6 个月缴费明细」「纸质 3 张」）
# 两个版本都没有该字段（None == None）视为不变，所以旧数据不带这两个字段也能直接用。
ITEM_FIELDS_TO_COMPARE = ("item_name", "required", "quantity", "format")

# 每类差异对应的动作说明（「取消」只表示新地区清单不再要求，不代表删除员工已交原件）
ACTION_ADD = "需追加"
ACTION_REMOVE = "不再要求"


class ChecklistFormatError(ValueError):
    """清单版本结构不合法时抛出。"""


def _require_version(version: Any, name: str) -> None:
    """校验单个清单版本的结构，不合法直接报错，绝不带着脏数据往下算。"""
    if not isinstance(version, dict):
        raise ChecklistFormatError(f"{name} 必须是对象（dict），实际是 {type(version).__name__}")
    if not version.get("version_no"):
        raise ChecklistFormatError(f"{name} 缺少 version_no（版本号）")
    items = version.get("items")
    if not isinstance(items, list):
        raise ChecklistFormatError(f"{name} 缺少 items 列表")
    seen = set()
    for idx, item in enumerate(items):
        if not isinstance(item, dict) or not item.get("item_id"):
            raise ChecklistFormatError(f"{name}.items[{idx}] 缺少 item_id（清单条目编号）")
        if item["item_id"] in seen:
            raise ChecklistFormatError(f"{name} 存在重复条目编号 {item['item_id']}")
        seen.add(item["item_id"])


def _entry(item: Dict[str, Any], basis_version: str, action: str) -> Dict[str, Any]:
    """把清单条目整理成带「依据版本号」的输出条目。"""
    return {
        "item_id": item["item_id"],
        "item_name": item.get("item_name", ""),
        "required": item.get("required"),
        "quantity": item.get("quantity"),
        "format": item.get("format"),
        "seq": item.get("seq"),
        "action": action,
        "basis_version": basis_version,
    }


def _fmt(value: Any) -> str:
    """把字段值写成人话，用于动作说明。"""
    if value is None or (isinstance(value, str) and not value.strip()):
        return "未注明"
    if isinstance(value, bool):
        return "必填" if value else "可选"
    return str(value)


def _describe(change: Dict[str, Any]) -> str:
    """把单个字段的变化写成一句描述。只陈述清单层面的差异，不下任何「能不能入职」的结论。"""
    field, old, new = change["field"], change["before"], change["after"]
    if field == "required":
        if old is False and new is True:
            return "需追加（原为可选，现为必填）"
        if old is True and new is False:
            return "不再强制（原为必填，现为可选）"
        return f"必填性调整（{_fmt(old)} → {_fmt(new)}）"
    if field == "quantity":
        return f"份数调整（{_fmt(old)} → {_fmt(new)}）"
    if field == "format":
        return f"格式调整（「{_fmt(old)}」→「{_fmt(new)}」）"
    return f"名称调整（「{_fmt(old)}」→「{_fmt(new)}」）"


def _diff_shared_item(item_id: str, before: Dict[str, Any], after: Dict[str, Any]) -> Dict[str, Any]:
    """共有条目：逐字段比对，得出「属性变更」或「不变」。"""
    changes: List[Dict[str, Any]] = []
    for field in ITEM_FIELDS_TO_COMPARE:
        if before.get(field) != after.get(field):
            changes.append({"field": field, "before": before.get(field), "after": after.get(field)})

    entry = {
        "item_id": item_id,
        "item_name": after.get("item_name", ""),
        "required": after.get("required"),
        "quantity": after.get("quantity"),
        "format": after.get("format"),
        "changes": changes,
        "basis_version": after.get("_basis_version", ""),
        "action": "",
    }
    if not changes:
        entry["action"] = "保持不变"
        return entry

    # 有几个字段变了就写几句，用「；」连起来（如「份数调整（2 → 3）；格式调整（…）」）
    entry["action"] = "；".join(_describe(change) for change in changes)
    return entry


def diff_checklists(before: Dict[str, Any], after: Dict[str, Any]) -> Dict[str, Any]:
    """调动前版本 vs 调动后版本做差。

    参数:
        before: 调动前（原服务地区）的清单版本，形如
                {"version_no": "SH-2026Q4", "region": "上海",
                 "effective_from": "2026-10-01", "items": [{"item_id": "M01", "item_name": "...", "required": True}]}
        after:  调动后（新服务地区）的清单版本，结构同上。

    返回:
        {"before_version_no", "after_version_no", "before_region", "after_region",
         "added": [...], "removed": [...], "changed": [...], "unchanged": [...],
         "counts": {"added", "removed", "changed", "unchanged"}}
        每个条目都带 basis_version（依据版本号）和 action（动作说明）。
    """
    _require_version(before, "调动前版本")
    _require_version(after, "调动后版本")

    before_map = {item["item_id"]: item for item in before["items"]}
    after_map = {item["item_id"]: item for item in after["items"]}

    added = [_entry(item, after["version_no"], ACTION_ADD)
             for item_id, item in after_map.items() if item_id not in before_map]
    removed = [_entry(item, before["version_no"], ACTION_REMOVE)
               for item_id, item in before_map.items() if item_id not in after_map]

    changed: List[Dict[str, Any]] = []
    unchanged: List[Dict[str, Any]] = []
    for item_id, after_item in after_map.items():
        before_item = before_map.get(item_id)
        if before_item is None:
            continue
        after_item = dict(after_item, _basis_version=after["version_no"])
        entry = _diff_shared_item(item_id, before_item, after_item)
        (changed if entry["changes"] else unchanged).append(entry)

    return {
        "before_version_no": before["version_no"],
        "after_version_no": after["version_no"],
        "before_region": before.get("region"),
        "after_region": after.get("region"),
        "added": added,
        "removed": removed,
        "changed": changed,
        "unchanged": unchanged,
        "counts": {
            "added": len(added),
            "removed": len(removed),
            "changed": len(changed),
            "unchanged": len(unchanged),
        },
    }
