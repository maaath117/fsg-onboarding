"""Skill 2 · 清单逐项核对

输入：某一版清单的条目 + Skill 1 的索引与未识别材料
输出：逐条 ItemResult（有／缺／待核／可选未交），每条都挂清单条目编号

规则表（写死在代码里，模型不参与判断，避免「模型说交了就算交了」）：

  情形                                        状态      说明
  ───────────────────────────────────────────────────────────────
  必交项 + 包里无同类型材料                     缺        挂清单条目编号
  非必交项 + 包里无同类型材料                   可选未交  不进补件单
  有同类型材料 + 可读 + 模板版本与当前清单一致    有        可取
  有同类型材料 + 全部不可读                      待核      需人工看原件
  有同类型材料 + 模板版本对不上（旧地区/旧版本）   待核      需人工确认能否用
  有同类型材料 + 未标注模板版本                  待核      需人工确认
  包内有词典外的材料类型                         —        单列未识别；相关「缺」项标低置信

「模板版本」核的是材料本体用哪张表填的（上海旧表 vs 苏州新表），
和 Agent 1 核的「清单版本该用哪一版」不是一回事，避免职责打架。
"""

from __future__ import annotations

from ..guard import KNOWN_DOC_TYPES
from ..models import (
    STATUS_MISSING,
    STATUS_OK,
    STATUS_OPTIONAL_MISSING,
    STATUS_PENDING,
    ChecklistVersion,
    ItemResult,
)


def _template_note(metas: list[dict], version_id: str) -> str:
    """返回空字符串表示模板版本没问题，否则返回待核原因。"""
    templates = {m.get("source_template", "") for m in metas}
    if not templates:
        return "材料未标注模板版本，人工确认后才算齐"
    if templates == {version_id}:
        return ""
    shown = "、".join(sorted(t for t in templates if t)) or "(未标注)"
    return f"提交的是 {shown} 模板，与当前清单 {version_id} 不符，人工确认能否用"


def match_items(
    checklist: ChecklistVersion,
    index: dict[str, list[dict]],
    unrecognized: list[dict],
) -> list[ItemResult]:
    results: list[ItemResult] = []
    version_id = checklist.version_id
    has_unrecognized = bool(unrecognized)

    for item in checklist.items:
        metas = index.get(item.doc_type, [])
        basis = {
            "checklist_item_id": item.item_id,
            "checklist_version": version_id,
            "checklist_region": checklist.region,
            "rule": "",
        }

        if not metas:
            status = STATUS_MISSING if item.required else STATUS_OPTIONAL_MISSING
            result = ItemResult(
                item_id=item.item_id,
                name=item.name,
                doc_type=item.doc_type,
                required=item.required,
                status=status,
                reason=(
                    f"材料包内没有任何「{KNOWN_DOC_TYPES.get(item.doc_type, item.doc_type)}」类材料"
                    if item.required
                    else "该条目非必交，本次未提交"
                ),
                low_confidence=item.required and has_unrecognized,
                basis={**basis, "rule": "无同类型材料"},
            )
            if result.low_confidence:
                result.reason += f"；包内有 {len(unrecognized)} 份未识别材料，补件前请人工看原件确认"
            results.append(result)
            continue

        readable = [m for m in metas if m.get("readable")]
        if not readable:
            results.append(
                ItemResult(
                    item_id=item.item_id,
                    name=item.name,
                    doc_type=item.doc_type,
                    required=item.required,
                    status=STATUS_PENDING,
                    matched_file_ids=[m["file_id"] for m in metas],
                    reason="原件不可读（扫描模糊或文件损坏），需人工看原件",
                    requires_human=True,
                    basis={**basis, "rule": "全部不可读"},
                )
            )
            continue

        note = _template_note(readable, version_id)
        if note:
            results.append(
                ItemResult(
                    item_id=item.item_id,
                    name=item.name,
                    doc_type=item.doc_type,
                    required=item.required,
                    status=STATUS_PENDING,
                    matched_file_ids=[m["file_id"] for m in readable],
                    reason=note,
                    requires_human=True,
                    basis={**basis, "rule": "模板版本不符"},
                )
            )
            continue

        extra = f"（同类型共 {len(readable)} 份，取最近一份）" if len(readable) > 1 else ""
        results.append(
            ItemResult(
                item_id=item.item_id,
                name=item.name,
                doc_type=item.doc_type,
                required=item.required,
                status=STATUS_OK,
                matched_file_ids=[m["file_id"] for m in readable],
                reason=f"已提交，可读，模板版本一致{extra}",
                basis={**basis, "rule": "可读且模板版本一致"},
            )
        )

    return results
