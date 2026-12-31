"""Agent 2「材料核对」的数据契约。

只定义四类对象，每个字段都对应委托契约里写死的内容：

  1. ChecklistVersion —— 上游（Agent 1 地区清单匹配）交下来的清单版本
  2. MaterialPack     —— 员工材料包的【元数据】（永远不含原件内容）
  3. MaterialMeta     —— 单份材料的元数据
  4. ItemResult       —— 本 agent 输出的逐项核对结论

原则：字段缺失或类型不对一律抛 ContractError，不猜、不补默认值。
上游没给确定的清单版本时抛 UpstreamNotReady，整个 agent 停下来等人。
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Optional

# ---------------------------------------------------------------- 状态词表
# 只用这四种状态，下游（Agent 4 一次告知草稿）就不必再猜语义。
STATUS_OK = "有"
STATUS_MISSING = "缺"
STATUS_PENDING = "待核"
STATUS_OPTIONAL_MISSING = "可选未交"

ALL_STATUSES = (STATUS_OK, STATUS_MISSING, STATUS_PENDING, STATUS_OPTIONAL_MISSING)


class ContractError(ValueError):
    """契约不成立：字段缺失、类型不对、日期格式不对。"""


class UpstreamNotReady(RuntimeError):
    """上游（Agent 1）还没定下清单版本，本 agent 不允许开跑。"""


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
    if isinstance(value, str) and not value.strip():
        raise ContractError(f"{where}.{key} 不能是空字符串")
    return value


def _require_date(payload: dict, key: str, where: str) -> str:
    value = _require(payload, key, str, where)
    try:
        # 只认 YYYY-MM-DD，避免「12/31」这类写法混进版本台账对不上账
        import datetime as _dt

        _dt.date.fromisoformat(value)
    except ValueError as exc:
        raise ContractError(f"{where}.{key} 不是 YYYY-MM-DD 日期：{value!r}") from exc
    return value


# ------------------------------------------------------------ 清单版本（入）
@dataclass(frozen=True)
class ChecklistItem:
    item_id: str
    name: str
    doc_type: str
    required: bool = True
    note: str = ""


@dataclass(frozen=True)
class ChecklistVersion:
    region: str
    version_id: str
    effective_from: str
    effective_to: str
    items: tuple[ChecklistItem, ...] = field(default_factory=tuple)

    def find(self, item_id: str) -> Optional[ChecklistItem]:
        for item in self.items:
            if item.item_id == item_id:
                return item
        return None

    def to_ref(self) -> dict:
        """给下游和日志用的引用块：只带能追账的字段。"""
        return {
            "region": self.region,
            "version_id": self.version_id,
            "effective_from": self.effective_from,
            "effective_to": self.effective_to,
        }


# ------------------------------------------------------- 材料包元数据（入）
@dataclass(frozen=True)
class MaterialMeta:
    file_id: str
    doc_type: str
    pages: int
    uploaded_at: str
    source_template: str
    readable: bool

    def to_ref(self) -> dict:
        return {
            "file_id": self.file_id,
            "doc_type": self.doc_type,
            "source_template": self.source_template,
            "readable": self.readable,
        }


@dataclass(frozen=True)
class MaterialPack:
    employee_code: str
    pack_id: str
    region_declared: str
    items: tuple[MaterialMeta, ...] = field(default_factory=tuple)


# ---------------------------------------------------------------- 核对结果
@dataclass
class ItemResult:
    item_id: str
    name: str
    doc_type: str
    required: bool
    status: str
    matched_file_ids: list[str] = field(default_factory=list)
    reason: str = ""
    requires_human: bool = False
    low_confidence: bool = False
    basis: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


# ------------------------------------------------------------------- 解析器
def parse_checklist_version(payload: dict) -> ChecklistVersion:
    """解析 Agent 1 交给本 agent 的清单版本。

    上游可能还停在「待区域确认」：此时 payload 里 status != 'ready'，
    或 version_id 为空。两种情况一律 UpstreamNotReady，绝不套用邻区清单。
    """
    if not isinstance(payload, dict):
        raise ContractError("清单版本 payload 必须是对象")
    status = payload.get("status", "ready")
    if status != "ready":
        raise UpstreamNotReady(
            f"上游清单版本状态为 {status!r}（{payload.get('reason', '未说明原因')}），"
            "本 agent 不核对材料"
        )

    region = _require(payload, "region", str, "checklist")
    version_id = _require(payload, "version_id", str, "checklist")
    effective_from = _require_date(payload, "effective_from", "checklist")
    effective_to = _require_date(payload, "effective_to", "checklist")
    if effective_to < effective_from:
        raise ContractError("checklist 生效区间颠倒：effective_to 早于 effective_from")

    raw_items = _require(payload, "items", list, "checklist")
    if not raw_items:
        raise ContractError("checklist.items 为空：没有条目就没法核材料")

    items: list[ChecklistItem] = []
    seen: set[str] = set()
    for idx, raw in enumerate(raw_items):
        where = f"checklist.items[{idx}]"
        if not isinstance(raw, dict):
            raise ContractError(f"{where} 必须是对象")
        item = ChecklistItem(
            item_id=_require(raw, "item_id", str, where),
            name=_require(raw, "name", str, where),
            doc_type=_require(raw, "doc_type", str, where),
            required=raw.get("required", True),
            note=raw.get("note", ""),
        )
        if item.item_id in seen:
            raise ContractError(f"清单条目编号重复：{item.item_id}")
        seen.add(item.item_id)
        items.append(item)

    return ChecklistVersion(
        region=region,
        version_id=version_id,
        effective_from=effective_from,
        effective_to=effective_to,
        items=tuple(items),
    )


def parse_material_pack(payload: dict) -> MaterialPack:
    """解析材料包【元数据】。若上游误传了原件内容字段，直接拒绝。"""
    if not isinstance(payload, dict):
        raise ContractError("材料包 payload 必须是对象")

    forbidden = {"content", "content_b64", "raw_bytes", "ocr_text", "preview_url"}
    hit = forbidden & set(payload.keys())
    if hit:
        raise ContractError(f"材料包不允许携带原件内容字段：{sorted(hit)}")

    employee_code = _require(payload, "employee_code", str, "pack")
    pack_id = _require(payload, "pack_id", str, "pack")
    region_declared = _require(payload, "region_declared", str, "pack")

    raw_items = _require(payload, "items", list, "pack")
    items: list[MaterialMeta] = []
    seen: set[str] = set()
    for idx, raw in enumerate(raw_items):
        where = f"pack.items[{idx}]"
        if not isinstance(raw, dict):
            raise ContractError(f"{where} 必须是对象")
        item_hit = forbidden & set(raw.keys())
        if item_hit:
            raise ContractError(f"{where} 携带原件内容字段：{sorted(item_hit)}")
        file_id = _require(raw, "file_id", str, where)
        if file_id in seen:
            raise ContractError(f"材料 file_id 重复：{file_id}")
        seen.add(file_id)
        items.append(
            MaterialMeta(
                file_id=file_id,
                doc_type=_require(raw, "doc_type", str, where),
                pages=_require(raw, "pages", int, where),
                uploaded_at=_require_date(raw, "uploaded_at", where),
                source_template=raw.get("source_template", "") or "",
                readable=_require(raw, "readable", bool, where),
            )
        )

    return MaterialPack(
        employee_code=employee_code,
        pack_id=pack_id,
        region_declared=region_declared,
        items=tuple(items),
    )
