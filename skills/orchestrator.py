"""编排调度器（底座 Skill · 组长负责）—— 路由器模式 + 版本未匹配短路 + 未决降级

流程（五个 Agent，不许跳步）：
    run_start
      ├─ 校验委托契约（六字段）→ 派发 Agent 1 地区清单匹配
      │     ├─ 非 ok（找不到版本）→ 短路：待区域确认；Agent 2/3/4/5 一律不派发（skip 记审计）
      │     └─ ok → version_locked（记清单版本号 + 地区表生效日）
      │               ├─ 派发 Agent 2 材料核对（成员 A）
      │               ├─ 派发 Agent 3 变更影响（成员 B）—— 两路独立，一路失败不跳过另一路
      │               └─ 汇合 Agent 4 一次告知草稿（成员 C）
      │                   └─ Agent 5 独立复核（成员 D 何炎锋）
      │                     ├─ 五路全 ok        → notice_ready：补件告知草稿（待服务顾问确认后发出）
      │                     └─ 任一路 未决/出错 → notice_pending：只出「正在核实」，不出不全清单
      └─ run_end（写审计日志：员工代号 / 服务地区 / 清单版本 / 地区表生效日 / 缺项编号 / 是否人工改判）

为什么用"路由器"模式：先判地区、锁版本，锁不上就根本不该往下跑——越跑越是在烧 token 造错误答案。
"""
from __future__ import annotations

from typing import Any, Callable
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from skills.review import review_materials, verify_route

from agents import (
    agent1_region_match,
    agent2_material_check,
    agent3_change_impact,
    agent4_notice_draft,
    agent5_independent_review,
)
from agents.base import STATUS_ERROR, STATUS_OK, envelope
from agents.contracts import AGENT_ORDER, CONTRACTS
from skills.audit_logger import AuditLogger
from skills.contract_validator import validate_contract

# 事件名常量（审计日志里用，防止手写字符串拼错）
EVENT_RUN_START = "run_start"
EVENT_RUN_END = "run_end"
EVENT_DISPATCH = "dispatch"
EVENT_AGENT_RESULT = "agent_result"
EVENT_CONTRACT_INVALID = "contract_invalid"
EVENT_VERSION_LOCKED = "version_locked"
EVENT_SHORT_CIRCUIT = "short_circuit"

OUTCOME_NEED_REGION_CONFIRM = "need_region_confirm"
OUTCOME_NOTICE_PENDING = "notice_pending"
OUTCOME_NOTICE_READY = "notice_ready"

OUTCOME_MESSAGES: dict[str, str] = {
    OUTCOME_NEED_REGION_CONFIRM: "待区域确认（版本未确定，不进入材料核对，已转人工）",
    OUTCOME_NOTICE_PENDING: "正在核实（存在未决环节，不出具不完整的缺件清单）",
    OUTCOME_NOTICE_READY: "已生成补件告知草稿（须服务顾问确认后发出）",
}

DOWNSTREAM_AGENTS = AGENT_ORDER[1:]

DEFAULT_AGENTS: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
    agent1_region_match.AGENT_NAME: agent1_region_match.run,
    agent2_material_check.AGENT_NAME: agent2_material_check.run,
    agent3_change_impact.AGENT_NAME: agent3_change_impact.run,
    agent4_notice_draft.AGENT_NAME: agent4_notice_draft.run,
    agent5_independent_review.AGENT_NAME: agent5_independent_review.run,
}


class Orchestrator:
    """路由器式编排器。agents 参数可注入替身（测试/联调时很方便）。"""

    def __init__(
        self,
        audit: AuditLogger,
        agents: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] | None = None,
    ) -> None:
        self.audit = audit
        self.agents = dict(DEFAULT_AGENTS if agents is None else agents)

    # ------------------------------------------------------------------ 内部：单路派发
    def _dispatch(
        self,
        name: str,
        ctx: dict[str, Any],
        log_ctx: dict[str, Any],
    ) -> dict[str, Any]:
        """派活前先校验六字段契约；异常兜底成 error 信封，不拖垮其他路。"""
        check = validate_contract(CONTRACTS.get(name))
        if not check["ok"]:
            self.audit.log(
                EVENT_CONTRACT_INVALID,
                agent=name,
                status=STATUS_ERROR,
                detail={"errors": check["errors"]},
                **log_ctx,
            )
            return envelope(
                name,
                STATUS_ERROR,
                reason="contract_invalid",
                evidence={"errors": check["errors"]},
            )

        self.audit.log(EVENT_DISPATCH, agent=name, **log_ctx)

        try:
            result = self.agents[name](deepcopy(ctx))
            if (not isinstance(result, dict) or result.get("agent") != name
                    or result.get("status") not in ("ok", "unresolved", "error")
                    or not isinstance(result.get("data"), dict)
                    or not isinstance(result.get("evidence", {}), dict)):
                raise ValueError("invalid_envelope")
        except Exception as exc:  # noqa: BLE001 —— 单路异常必须被收编成信封
            result = envelope(
                name,
                STATUS_ERROR,
                reason=f"exception:{type(exc).__name__}",
                evidence={},
            )

        self.audit.log(
            EVENT_AGENT_RESULT,
            agent=name,
            status=result.get("status"),
            detail={"reason": result.get("reason")},
            missing_item_ids=(result["data"].get("missing_item_ids")
                              if name == "agent2_material_check" and
                              isinstance(result["data"].get("missing_item_ids"), list) else []),
            **log_ctx,
        )
        return result

    # ------------------------------------------------------------------ 主入口
    def run(
        self,
        employee: dict[str, Any],
        *,
        checklists: dict[str, Any],
        material_package: dict[str, Any] | None = None,
        transfer_records: list[dict[str, Any]] | None = None,
        review: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """跑一个员工的入职材料预检，返回运行摘要（dict，可直接 json.dumps）。"""
        log_ctx: dict[str, Any] = {
            "employee_code": employee.get("emp_code"),
            "service_region": employee.get("service_region"),
        }
        self.audit.log(
            EVENT_RUN_START,
            detail={"onboarding_date": employee.get("onboarding_date")},
            **log_ctx,
        )

        results: dict[str, dict[str, Any]] = {}

        # ---- 第 1 步：路由 + 版本锁定 ----
        a1 = self._dispatch(
            "agent1_region_match",
            {"employee": employee, "checklists": checklists},
            log_ctx,
        )
        if a1["status"] == STATUS_OK:
            try:
                verify_route(employee, checklists, a1["data"])
            except (TypeError, KeyError, ValueError, AttributeError):
                a1 = envelope("agent1_region_match", STATUS_ERROR, reason="lock_conflict")
        results["agent1_region_match"] = a1

        if a1["status"] != STATUS_OK:
            # 版本锁不上：短路。下游一个都不派发，绝不"先跑着看看"
            self.audit.log(
                EVENT_SHORT_CIRCUIT,
                agent="orchestrator",
                status=OUTCOME_NEED_REGION_CONFIRM,
                detail={"skipped": list(DOWNSTREAM_AGENTS), "reason": a1.get("reason")},
                **log_ctx,
            )
            summary = self._summary(
                employee,
                OUTCOME_NEED_REGION_CONFIRM,
                results=results,
                unresolved_agents=["agent1_region_match"],
                notice=None,
                missing_item_ids=[],
            )
            self._log_end(summary, log_ctx)
            return summary

        checklist: dict[str, Any] = a1["data"]
        log_ctx["checklist_version"] = checklist.get("version")
        log_ctx["effective_from"] = checklist.get("effective_from")
        self.audit.log(
            EVENT_VERSION_LOCKED,
            agent="agent1_region_match",
            status=STATUS_OK,
            detail={
                "version": checklist.get("version"),
                "effective_from": checklist.get("effective_from"),
                "reference_date": checklist.get("reference_date"),
            },
            **log_ctx,
        )

        # ---- 第 2、3 步：两路独立核对（一路失败不影响另一路）----
        package = material_package if material_package is not None else {}
        transfers = transfer_records if transfer_records is not None else []
        common = {"employee": employee, "checklist": checklist}
        with ThreadPoolExecutor(max_workers=2) as pool:
            material = pool.submit(self._dispatch, "agent2_material_check",
                                   dict(common, material_package=package), log_ctx)
            change = pool.submit(self._dispatch, "agent3_change_impact",
                                 dict(common, transfers=transfers, checklists=checklists), log_ctx)
            a2, a3 = material.result(), change.result()
        try:
            a2 = review_materials(a2, review, employee, checklist, self.audit, log_ctx)
        except (TypeError, KeyError, ValueError, AttributeError):
            a2 = envelope("agent2_material_check", STATUS_ERROR, reason="invalid_review")
        results["agent2_material_check"] = a2
        results["agent3_change_impact"] = a3
        a4 = self._dispatch("agent4_notice_draft", dict(common, upstream=results), log_ctx)
        results["agent4_notice_draft"] = a4

        # 第五路独立派发。上游未决时只传状态，避免把不完整草稿当作核验依据。
        pending = [name for name, res in results.items() if res["status"] != STATUS_OK]
        if pending:
            ctx5 = {"upstream": {k: {"status": r["status"]} for k, r in results.items()}}
        else:
            submitted = package.get("submitted") if isinstance(package, dict) else None
            metadata = [{"file": x.get("file"), "name": x.get("name"),
                         "readable": x.get("readable"), "note": x.get("note", "")}
                        for x in submitted] if isinstance(submitted, list) and all(
                            isinstance(x, dict) for x in submitted) else None
            ctx5 = dict(employee=employee, checklists=checklists, transfers=transfers,
                        material_package={"submitted": metadata}, review=review, upstream=results)
        reviewer = agent5_independent_review.AGENT_NAME
        a5 = self._dispatch(reviewer, ctx5, log_ctx)
        if a5["status"] == STATUS_OK:
            # 须明确批准且绑定同一版、同一组编号。空信封或过期结论不能放行。
            candidate = a4["data"].get("notice")
            try:
                valid = (not pending and a5["data"].get("approved") is True
                         and a5["data"]["version"] == checklist["version"] == candidate["version"]
                         and a5["data"]["requested_ids"] == [r["item_id"] for r in candidate["items"]])
            except (KeyError, TypeError):
                valid = False
            if not valid:
                a5 = agent5_independent_review.hold("invalid_review_result", "decision_mismatch")
        results[reviewer] = a5
        if pending or a5["status"] != STATUS_OK:
            reason = "upstream_unresolved" if pending else "independent_check_failed"
            a4 = agent4_notice_draft.hold(reason, pending or [reviewer])
            results["agent4_notice_draft"] = a4
        unresolved_agents = [name for name, res in results.items() if res["status"] != STATUS_OK]
        outcome = OUTCOME_NOTICE_PENDING if unresolved_agents else OUTCOME_NOTICE_READY
        notice = a4["data"]["notice"]
        missing_item_ids = [] if unresolved_agents else a2["data"]["missing_item_ids"]
        self.audit.log("release_check", agent=reviewer, status=a5["status"],
                       detail={"reason": a5.get("reason"), "rule": a5.get("evidence", {}).get("rule"),
                               "requested_ids": [i["item_id"] for i in notice.get("items", [])]}, **log_ctx)

        summary = self._summary(
            employee,
            outcome,
            results=results,
            unresolved_agents=unresolved_agents,
            notice=notice,
            missing_item_ids=missing_item_ids,
        )
        self._log_end(summary, log_ctx)
        return summary

    # ------------------------------------------------------------------ 内部：摘要与收尾日志
    @staticmethod
    def _summary(
        employee: dict[str, Any],
        outcome: str,
        *,
        results: dict[str, dict[str, Any]],
        unresolved_agents: list[str],
        notice: dict[str, Any] | None,
        missing_item_ids: list[str],
    ) -> dict[str, Any]:
        a1_data = results.get("agent1_region_match", {}).get("data", {})
        return {
            "employee_code": employee.get("emp_code"),
            "service_region": employee.get("service_region"),
            "client_hq_region": employee.get("client_hq_region"),
            "onboarding_date": employee.get("onboarding_date"),
            "outcome": outcome,
            "message": OUTCOME_MESSAGES[outcome],
            "checklist_version": a1_data.get("version"),
            "effective_from": a1_data.get("effective_from"),
            "missing_item_ids": list(missing_item_ids),
            "requested_item_ids": [i["item_id"] for i in (notice or {}).get("items", [])],
            "unresolved_agents": list(unresolved_agents),
            "notice": notice,
            "agent_results": results,
        }

    def _log_end(self, summary: dict[str, Any], log_ctx: dict[str, Any]) -> None:
        self.audit.log(
            EVENT_RUN_END,
            status=summary["outcome"],
            missing_item_ids=summary.get("missing_item_ids") or [],
            human_override=True if summary["agent_results"].get(
                "agent2_material_check", {}).get("evidence", {}).get("reviewed") else None,
            detail={
                "unresolved_agents": summary.get("unresolved_agents"),
                "checklist_version": summary.get("checklist_version"),
                "effective_from": summary.get("effective_from"),
                "message": summary.get("message"),
            },
            **log_ctx,
        )
