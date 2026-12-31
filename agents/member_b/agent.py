# -*- coding: utf-8 -*-
"""
Agent 3 · 变更影响 · 负责人：成员 B 陈嘉烨

委托契约（六字段）
  目标      看调动记录，判断要追加或取消哪些材料
  上下文    调动记录 + 生效日（两版清单由「地区清单匹配工具包」解析后传入）
  权限      只读调动记录；只读两版清单；只写变更影响项
  产出      变更前后差异清单（每条带依据版本号 + 动作说明）
  完成标准  调动前后差异逐条列清
  失败行为  调动信息不全 → 标「先核实调动生效日」；清单版本没匹配上 → 标「待区域确认」，不套邻区清单

治理边界：不办入职、不判断用工合法性、不下载材料原件、不发消息。
"""
from __future__ import annotations

import copy
from datetime import date, datetime, timedelta
from typing import Any, Callable, Dict, List, Optional

from skills.change_impact import diff_checklists

# ---------- 状态码（给编排调度器 / 一次告知草稿工具包识别用） ----------
STATUS_OK = "OK"
STATUS_PENDING_TRANSFER_DATE = "PENDING_TRANSFER_DATE"  # 「先核实调动生效日」
STATUS_PENDING_REGION = "PENDING_REGION"                 # 「先核实调动地区」
STATUS_PENDING_VERSION = "PENDING_VERSION"               # 「待区域确认」
STATUS_FAILED = "FAILED"                                 # 工具计算异常，不出半截结果

PENDING_STATUSES = {STATUS_PENDING_TRANSFER_DATE, STATUS_PENDING_REGION, STATUS_PENDING_VERSION}

# Agent 3 只允许读取调动记录里的这些字段（只读调动记录，别的字段一概不碰）
TRANSFER_READ_FIELDS = (
    "transfer_id",
    "employee_id",
    "from_region",
    "to_region",
    "effective_date",
    "transfer_type",
    "status",
)

BOUNDARY_NOTE = "只核调动记录与清单版本差异；不办入职、不判断用工合法性、不下载原件、不发消息"


def parse_date(value: Any) -> Optional[date]:
    """把 'YYYY-MM-DD' 解析成 date，解析不了返回 None（不猜、不兜底成今天）。"""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return None


def normalize_region(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


class _VersionPending(Exception):
    """某一侧清单版本没匹配上。"""

    def __init__(self, side: str, region: str, lookup_date: str, reason: str):
        super().__init__(reason)
        self.side = side
        self.region = region
        self.lookup_date = lookup_date
        self.reason = reason


def make_local_version_resolver(versions: List[Dict[str, Any]]) -> Callable[[str, str], Optional[Dict[str, Any]]]:
    """本地版 (地区, 日期) → 清单版本。仅用于成员 B 独立联调；
    正式接入时由组长的「地区清单匹配工具包」提供同签名的函数。"""
    table = list(versions)

    def resolve(region: str, lookup_date: str):
        d = parse_date(lookup_date)
        if d is None:
            return None
        hits = []
        for v in table:
            if normalize_region(v.get("region")) != normalize_region(region):
                continue
            start = parse_date(v.get("effective_from"))
            end = parse_date(v.get("effective_to"))
            if start is None or d < start:
                continue
            if end is not None and d > end:
                continue
            hits.append(v)
        if not hits:
            return None
        # 同一天命中多版时取生效日最新的一版
        return max(hits, key=lambda v: parse_date(v.get("effective_from")))

    return resolve


class ChangeImpactAgent:
    agent_id = "Agent 3"
    agent_name = "变更影响"
    owner = "成员 B · 陈嘉烨"
    permissions = ("只读调动记录", "只读两版清单", "写变更影响项")

    def __init__(
        self,
        version_resolver: Optional[Callable[[str, str], Optional[Dict[str, Any]]]] = None,
        audit_sink: Optional[Callable[[Dict[str, Any]], Any]] = None,
        llm_summarizer: Optional[Callable[[Dict[str, Any]], str]] = None,
    ):
        """
        version_resolver: (region, date_str) -> 清单版本 dict 或 None，由组长提供；
                         也可以不传，改为在 run() 里直接给两版清单。
        audit_sink:      callable(audit_record)，接组长的「审计日志器」。
        llm_summarizer:  callable(result) -> str，可选；只把结构化结果改写成大白话草稿，
                         失败自动回退到模板文字。
        """
        self.version_resolver = version_resolver
        self.audit_sink = audit_sink
        self.llm_summarizer = llm_summarizer

    # ---------------- 主入口 ----------------
    def run(
        self,
        transfer_record: Dict[str, Any],
        before_version: Optional[Dict[str, Any]] = None,
        after_version: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        if not isinstance(transfer_record, dict):
            raise TypeError("transfer_record 必须是对象（dict）")

        record = self._read_only_view(transfer_record)
        result = self._base_result(record)

        # 1) 失败行为①：调动信息不全 → 先核实调动生效日，不出清单
        effective = parse_date(record.get("effective_date"))
        if effective is None:
            return self._finish(
                result,
                STATUS_PENDING_TRANSFER_DATE,
                "先核实调动生效日：调动记录缺少生效日，或日期无法识别（需为 YYYY-MM-DD）。",
                rule_hit="R3-缺生效日",
                missing_field="effective_date",
            )

        # 2) 调动前后地区必须齐全且不同
        src, dst = normalize_region(record.get("from_region")), normalize_region(record.get("to_region"))
        if not src or not dst:
            return self._finish(
                result,
                STATUS_PENDING_REGION,
                "先核实调动地区：调动记录缺少原服务地区或新服务地区。",
                rule_hit="R3-地区缺失",
                missing_field="from_region" if not src else "to_region",
            )
        if src == dst:
            return self._finish(
                result,
                STATUS_PENDING_REGION,
                "先核实调动记录：调动前后服务地区相同，不构成跨区域调动。",
                rule_hit="R3-地区相同",
            )

        # 3) 失败行为②：清单版本没匹配上 → 待区域确认，不套邻区/总部清单
        try:
            before_version, after_version = self._resolve_versions(
                record, effective, before_version, after_version
            )
        except _VersionPending as pending:
            return self._finish(
                result,
                STATUS_PENDING_VERSION,
                f"待区域确认：{pending.region} 在 {pending.lookup_date} 没有匹配的清单版本（{pending.side}），不套用邻区/总部清单。",
                rule_hit="R3-版本未匹配",
                pending_side=pending.side,
                pending_region=pending.region,
                pending_date=pending.lookup_date,
            )

        # 4) 调用确定性工具包做差
        try:
            impact = diff_checklists(copy.deepcopy(before_version), copy.deepcopy(after_version))
        except Exception as exc:  # 工具出错就不出半截结果
            return self._finish(
                result,
                STATUS_FAILED,
                f"变更影响计算失败，未输出差异清单：{exc}",
                rule_hit="R3-工具异常",
            )

        c = impact["counts"]
        result.update(
            before_version_no=impact["before_version_no"],
            after_version_no=impact["after_version_no"],
            impact=impact,
        )
        return self._finish(
            result,
            STATUS_OK,
            f"变更影响已列清：需追加 {c['added']} 项，不再要求 {c['removed']} 项，条目调整 {c['changed']} 项，保持不变 {c['unchanged']} 项。",
            rule_hit="R3-正常差异",
        )

    # ---------------- 内部步骤 ----------------
    def _read_only_view(self, transfer_record: Dict[str, Any]) -> Dict[str, Any]:
        return {k: copy.deepcopy(transfer_record.get(k)) for k in TRANSFER_READ_FIELDS}

    def _base_result(self, record: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "agent": f"{self.agent_id} · {self.agent_name}",
            "status": None,
            "message": "",
            "employee_id": record.get("employee_id"),
            "transfer_id": record.get("transfer_id"),
            "from_region": record.get("from_region"),
            "to_region": record.get("to_region"),
            "effective_date": record.get("effective_date"),
            "before_version_no": None,
            "after_version_no": None,
            "impact": None,
            "summary_text": "",
            "summary_source": None,
            "manual_review_required": False,
            "boundary": BOUNDARY_NOTE,
        }

    def _resolve_versions(self, record, effective, before_version, after_version):
        before_date = (effective - timedelta(days=1)).isoformat()  # 调动生效日前一天 = 调动前状态
        after_date = effective.isoformat()  # 生效日当天归新版本

        if before_version is None:
            before_version = self._resolve_one(record["from_region"], before_date, "调动前")
        if after_version is None:
            after_version = self._resolve_one(record["to_region"], after_date, "调动后")

        # 防套邻区：传进来的版本如果地区对不上，同样视为未匹配
        for side, region, version in (("调动前", record["from_region"], before_version),
                                      ("调动后", record["to_region"], after_version)):
            v_region = normalize_region(version.get("region")) if isinstance(version, dict) else ""
            if v_region and v_region != normalize_region(region):
                raise _VersionPending(side, region,
                                       before_date if side == "调动前" else after_date,
                                       "解析结果地区不一致")
        return before_version, after_version

    def _resolve_one(self, region: str, lookup_date: str, side: str) -> Dict[str, Any]:
        if self.version_resolver is None:
            raise ValueError("需要提供 version_resolver，或在 run() 里直接传入 before_version / after_version")
        try:
            version = self.version_resolver(region, lookup_date)
        except Exception as exc:
            raise _VersionPending(side, region, lookup_date, f"解析器异常：{exc}")
        if not isinstance(version, dict) or not version.get("version_no"):
            raise _VersionPending(side, region, lookup_date, "无匹配版本")
        return copy.deepcopy(version)

    def _finish(self, result: Dict[str, Any], status: str, message: str,
                rule_hit: str = "", **extra: Any) -> Dict[str, Any]:
        result["status"] = status
        result["message"] = message
        result["manual_review_required"] = status in PENDING_STATUSES or status == STATUS_FAILED
        for k, v in extra.items():
            result[k] = v

        result["summary_text"] = self._template_summary(result)
        result["summary_source"] = "template"
        if status == STATUS_OK and self.llm_summarizer is not None:
            try:
                result["summary_text"] = self.llm_summarizer(result)
                result["summary_source"] = "llm"
            except Exception as exc:  # 模型不可用就回退模板，不影响结构化结果
                result["summary_source"] = f"template(llm 回退: {type(exc).__name__})"

        self._emit_audit(result, rule_hit)
        return result

    def _template_summary(self, r: Dict[str, Any]) -> str:
        """模板话术：未决时只说「正在核实」，绝不列半截清单。"""
        head = f"【变更影响 · 员工 {r['employee_id']}】{r['from_region'] or '?'} → {r['to_region'] or '?'}，生效日 {r['effective_date'] or '待核实'}"
        if r["status"] != STATUS_OK:
            return f"{head}\n{r['message']}\n当前正在核实，暂不列出材料差异。"

        lines = [head, f"依据版本：调动前 {r['before_version_no']} → 调动后 {r['after_version_no']}"]
        impact = r["impact"]

        def block(title: str, items: List[Dict[str, Any]]) -> None:
            if not items:
                lines.append(f"{title}：无")
                return
            lines.append(f"{title}（{len(items)} 项）：")
            for it in items:
                flag = "" if it.get("required") is None else ("必填" if it["required"] else "选填")
                name = f"{it['item_name']}" + (f"（{flag}）" if flag else "")
                if it.get("quantity") is not None:
                    name += f" ×{it['quantity']}"  # 份数 / 张数，变动明细见 action
                lines.append(f"  - [{it['item_id']}] {it['action']}：{name}｜依据版本 {it['basis_version']}")

        block("需追加", impact["added"])
        block("不再要求", impact["removed"])
        block("条目调整", impact["changed"])
        block("保持不变", impact["unchanged"])
        lines.append("（以上仅为清单差异草稿，是否可入职由服务顾问判断。）")
        return "\n".join(lines)

    def _emit_audit(self, result: Dict[str, Any], rule_hit: str) -> None:
        if self.audit_sink is None:
            return
        impact = result.get("impact")
        record = {
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "agent": result["agent"],
            "input": {
                "transfer_id": result.get("transfer_id"),
                "employee_id": result.get("employee_id"),
                "from_region": result.get("from_region"),
                "to_region": result.get("to_region"),
                "effective_date": result.get("effective_date"),
            },
            "decision": result["status"],
            "rule_hit": rule_hit,
            "output": {
                "before_version_no": result.get("before_version_no"),
                "after_version_no": result.get("after_version_no"),
                "added_ids": [i["item_id"] for i in impact["added"]] if impact else [],
                "removed_ids": [i["item_id"] for i in impact["removed"]] if impact else [],
                "changed_ids": [i["item_id"] for i in impact["changed"]] if impact else [],
            },
            "manual_review_required": result.get("manual_review_required"),
            "boundary": BOUNDARY_NOTE,
        }
        self.audit_sink(record)
