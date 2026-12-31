"""Skill 1 · 材料包元数据索引

输入：MetadataGate 裁剪后的元数据（只有 file_id / doc_type / pages /
      uploaded_at / source_template / readable 六个字段）
输出：{doc_type: [材料元数据...]} 索引 + 未识别材料清单

为什么单独做成一个 skill：
  「按文档类型建索引」和「逐条对清单」是两件事，失败方式也不同——索引阶段
  会遇到词典里没有的类型（要靠人看原件），核对阶段只会遇到有／缺／待核。
  混在一起写，未识别材料就会被悄悄算成「缺」，员工白补一次件。
"""

from __future__ import annotations

from ..guard import KNOWN_DOC_TYPES


def index_pack(metadata: dict) -> tuple[dict[str, list[dict]], list[dict]]:
    index: dict[str, list[dict]] = {}
    unrecognized: list[dict] = []

    for raw in metadata.get("items", []):
        doc_type = raw.get("doc_type", "")
        if doc_type in KNOWN_DOC_TYPES:
            index.setdefault(doc_type, []).append(raw)
        else:
            unrecognized.append(
                {
                    "file_id": raw.get("file_id"),
                    "doc_type": doc_type or "(空)",
                    "pages": raw.get("pages"),
                    "reason": "文档类型不在本 agent 词典内，需人工看原件后再定",
                }
            )

    # 同一类型内部按上传时间排一下，让「取最近一份」这类判断可复现
    for doc_type, metas in index.items():
        metas.sort(key=lambda m: (m.get("uploaded_at", ""), m.get("file_id", "")))

    return index, unrecognized
