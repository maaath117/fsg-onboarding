"""组长部分回归用例（标准库 unittest，无第三方依赖）

运行方式（在仓库根目录）：
    python -m unittest discover -s eval -p "test_*.py" -v

覆盖的设计红线：
- 委托契约六字段缺一项不放行
- 按服务地区 + 生效日锁版本，不按客户总部
- 生效日当天取新版；早于首版 → 待区域确认
- 地区无版本 → 待区域确认，绝不套邻区
- 版本锁不上 → 短路，下游一个不派发
- 下游有环节未决 → 只出「正在核实」，不出不全清单
- 单路异常被收编成 error 信封，不拖垮另一路
- 审计日志记录：员工代号 / 服务地区 / 清单版本 / 生效日 / 缺项编号 / 是否人工改判
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agents import agent1_region_match, agent3_change_impact  # noqa: E402
from agents.base import STATUS_ERROR, STATUS_OK, STATUS_UNRESOLVED, envelope  # noqa: E402
from agents.contracts import AGENT_ORDER, CONTRACTS  # noqa: E402
from skills import orchestrator as orchestrator_module  # noqa: E402
from skills.audit_logger import AuditLogger  # noqa: E402
from skills.audit_trace import load_records, render_markdown, trace_employee  # noqa: E402
from skills.contract_validator import REQUIRED_FIELDS, validate_contract  # noqa: E402
from skills.intent_guard import screen_and_log, screen_request  # noqa: E402
from skills.orchestrator import (  # noqa: E402
    OUTCOME_NEED_REGION_CONFIRM,
    OUTCOME_NOTICE_PENDING,
    OUTCOME_NOTICE_READY,
    Orchestrator,
)
from skills.region_checklist_match import match_checklist  # noqa: E402

DATA_DIR = ROOT / "data"


def load(name: str):
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


CHECKLISTS = load("region_checklists.json")
EMPLOYEES = {e["emp_code"]: e for e in load("employees.json")["employees"]}
PACKAGES = load("material_packages.json")["packages"]
TRANSFERS = load("transfer_records.json")["transfers"]


def fresh_orchestrator(tmpdir: str, agents=None):
    audit = AuditLogger(Path(tmpdir) / "audit.jsonl")
    return Orchestrator(audit, agents=agents), audit


class ContractValidatorTests(unittest.TestCase):
    def test_all_five_contracts_have_six_fields(self):
        for name in AGENT_ORDER:
            result = validate_contract(CONTRACTS[name])
            self.assertTrue(result["ok"], msg=f"{name} 契约不完整: {result['errors']}")
            for field in REQUIRED_FIELDS:
                self.assertIn(field, CONTRACTS[name])

    def test_missing_field_rejected(self):
        broken = {k: v for k, v in CONTRACTS["agent2_material_check"].items() if k != "failure_behavior"}
        result = validate_contract(broken)
        self.assertFalse(result["ok"])
        self.assertIn("failure_behavior", result["missing_fields"])
        self.assertTrue(any("失败行为" in e for e in result["errors"]))

    def test_blank_field_rejected(self):
        broken = dict(CONTRACTS["agent3_change_impact"], goal="   ")
        result = validate_contract(broken)
        self.assertFalse(result["ok"])
        self.assertTrue(any("goal" in e for e in result["errors"]))

    def test_non_dict_rejected(self):
        self.assertFalse(validate_contract(None)["ok"])


class Agent1RegionMatchTests(unittest.TestCase):
    def test_uses_service_region_not_client_hq(self):
        # E1001：总部上海、服务地苏州 → 必须取苏州版；若误用总部会得到上海版
        m = match_checklist(CHECKLISTS, EMPLOYEES["E1001"])
        self.assertEqual(m["status"], STATUS_OK)
        self.assertEqual(m["version"], "SZ-2026.1")
        self.assertEqual(m["effective_from"], "2026-03-01")
        self.assertEqual(m["evidence"]["ignored_client_hq_region"], "上海")

    def test_effective_day_boundary(self):
        def version_for(date_str: str):
            emp = {"emp_code": "T", "service_region": "上海", "onboarding_date": date_str}
            return match_checklist(CHECKLISTS, emp)["version"]

        self.assertEqual(version_for("2026-04-01"), "SH-2026.1")  # 生效日当天 → 新版
        self.assertEqual(version_for("2026-03-31"), "SH-2025.2")  # 生效日前一天 → 旧版
        self.assertEqual(version_for("2025-10-01"), "SH-2025.2")  # 首版生效日当天 → 首版

    def test_region_not_in_table_unresolved(self):
        m = match_checklist(CHECKLISTS, EMPLOYEES["E1003"])  # 服务地杭州，表里没有
        self.assertEqual(m["status"], STATUS_UNRESOLVED)
        self.assertIsNone(m["version"])
        self.assertEqual(m["reason"], "region_not_in_checklist_table")
        self.assertEqual(m["message"], "待区域确认")
        self.assertEqual(m["items"], [])
        self.assertNotIn("苏州", m["evidence"].get("candidates", []))  # 绝不套邻区
        self.assertIn("苏州", m["evidence"]["available_regions"])  # 但把可选地区留痕供人工看

    def test_before_first_version_unresolved(self):
        m = match_checklist(CHECKLISTS, EMPLOYEES["E1004"])  # 苏州 2025-05-20 < 首版 2025-07-01
        self.assertEqual(m["status"], STATUS_UNRESOLVED)
        self.assertEqual(m["reason"], "before_first_version")
        self.assertEqual(m["evidence"]["earliest_effective_from"], "2025-07-01")

        m2 = match_checklist(CHECKLISTS, EMPLOYEES["E1006"])  # 南京 2026-06-30，比首版早一天
        self.assertEqual(m2["status"], STATUS_UNRESOLVED)
        self.assertEqual(m2["reason"], "before_first_version")

    def test_missing_region_or_bad_date_unresolved(self):
        no_region = {"emp_code": "T", "service_region": "", "onboarding_date": "2026-01-01"}
        self.assertEqual(match_checklist(CHECKLISTS, no_region)["reason"], "missing_service_region")

        bad_date = {"emp_code": "T", "service_region": "上海", "onboarding_date": "2026-13-40"}
        self.assertEqual(match_checklist(CHECKLISTS, bad_date)["reason"], "invalid_onboarding_date")

    def test_agent1_envelope(self):
        res = agent1_region_match.run({"employee": EMPLOYEES["E1001"], "checklists": CHECKLISTS})
        self.assertEqual(res["agent"], "agent1_region_match")
        self.assertEqual(res["status"], STATUS_OK)
        self.assertEqual(res["data"]["version"], "SZ-2026.1")

        res2 = agent1_region_match.run({"employee": EMPLOYEES["E1003"], "checklists": CHECKLISTS})
        self.assertEqual(res2["status"], STATUS_UNRESOLVED)
        self.assertEqual(res2["reason"], "region_not_in_checklist_table")
        self.assertEqual(res2["evidence"]["message"], "待区域确认")


class OrchestratorTests(unittest.TestCase):
    def test_short_circuit_skips_all_downstream_agents(self):
        with tempfile.TemporaryDirectory() as tmp:
            orch, audit = fresh_orchestrator(tmp)
            summary = orch.run(
                EMPLOYEES["E1003"],
                checklists=CHECKLISTS,
                material_package={},
                transfer_records=[],
            )
            self.assertEqual(summary["outcome"], OUTCOME_NEED_REGION_CONFIRM)
            self.assertEqual(list(summary["agent_results"].keys()), ["agent1_region_match"])
            self.assertIsNone(summary["checklist_version"])
            self.assertEqual(summary["unresolved_agents"], ["agent1_region_match"])

            records = audit.read_all()
            skipped = [r for r in records if r["event"] == "short_circuit"]
            self.assertEqual(len(skipped), 1)
            self.assertEqual(skipped[0]["detail"]["skipped"],
                             ["agent2_material_check", "agent3_change_impact", "agent4_notice_draft", "agent5_independent_review"])
            dispatched_agents = {r["agent"] for r in records if r["event"] == "dispatch"}
            self.assertEqual(dispatched_agents, {"agent1_region_match"})

    def test_pending_when_unreadable(self):
        with tempfile.TemporaryDirectory() as tmp:
            orch, audit = fresh_orchestrator(tmp)
            summary = orch.run(
                EMPLOYEES["E1001"],
                checklists=CHECKLISTS,
                material_package=PACKAGES.get("E1001", {}),
                transfer_records=TRANSFERS.get("E1001", []),
            )
            self.assertEqual(summary["checklist_version"], "SZ-2026.1")
            self.assertEqual(summary["effective_from"], "2026-03-01")
            self.assertEqual(summary["outcome"], OUTCOME_NOTICE_PENDING)
            self.assertIn("正在核实", summary["message"])
            # Agent 3 已接入成员 B 的实现（ok）；材料未决，草稿同步降级
            self.assertEqual(summary["agent_results"]["agent3_change_impact"]["status"], STATUS_OK)
            self.assertEqual(
                set(summary["unresolved_agents"]),
                {"agent2_material_check", "agent4_notice_draft", "agent5_independent_review"},
            )
            # 兜底的「正在核实」话术，不含任何缺项清单
            self.assertEqual(summary["notice"]["title"], "正在核实")
            self.assertNotIn("items", summary["notice"])

            records = audit.read_all()
            locked = [r for r in records if r["event"] == "version_locked"]
            self.assertEqual(len(locked), 1)
            self.assertEqual(locked[0]["detail"]["version"], "SZ-2026.1")
            self.assertEqual(locked[0]["detail"]["effective_from"], "2026-03-01")

    def test_single_agent_exception_becomes_error_envelope(self):
        def boom(_ctx):
            raise RuntimeError("材料包损坏")

        agents = {
            "agent1_region_match": agent1_region_match.run,
            "agent2_material_check": boom,
            "agent3_change_impact": lambda ctx: envelope("agent3_change_impact", STATUS_UNRESOLVED, reason="stub"),
            "agent4_notice_draft": lambda ctx: envelope("agent4_notice_draft", STATUS_UNRESOLVED, reason="stub"),
        }
        with tempfile.TemporaryDirectory() as tmp:
            orch, audit = fresh_orchestrator(tmp, agents=agents)
            summary = orch.run(EMPLOYEES["E1001"], checklists=CHECKLISTS)
            a2 = summary["agent_results"]["agent2_material_check"]
            self.assertEqual(a2["status"], STATUS_ERROR)
            self.assertTrue(a2["reason"].startswith("exception:RuntimeError"))
            # 一路炸了，另一路照样派发（不被静默跳过）
            self.assertIn("agent3_change_impact", summary["agent_results"])
            self.assertEqual(summary["outcome"], OUTCOME_NOTICE_PENDING)

    def test_false_ok_with_incomplete_draft_is_blocked(self):
        notice = {"title": "入职材料补件告知单（草稿）", "version": "SZ-2026.1", "effective_from": "2026-03-01",
                  "items": [{"item_id": "PHOTO", "name": "一寸证件照", "action": "补 3 张", "basis_version": "SZ-2026.1"}],
                  "disclaimer": "本告知为草稿，须服务顾问确认后发出"}

        def ok_agent(name, data):
            return lambda _ctx: envelope(name, STATUS_OK, data=data)

        agents = {
            "agent1_region_match": agent1_region_match.run,
            "agent2_material_check": ok_agent("agent2_material_check", {
                "version": "SZ-2026.1",
                "items": [],
                "missing_item_ids": ["PHOTO", "BANK_CARD"],
                "pending_item_ids": [],
            }),
            "agent3_change_impact": ok_agent("agent3_change_impact", {"transfer_found": True, "added_item_ids": [], "removed_item_ids": []}),
            "agent4_notice_draft": ok_agent("agent4_notice_draft", {"notice": notice, "pending_agents": []}),
        }
        with tempfile.TemporaryDirectory() as tmp:
            orch, audit = fresh_orchestrator(tmp, agents=agents)
            summary = orch.run(EMPLOYEES["E1001"], checklists=CHECKLISTS)
            self.assertEqual(summary["outcome"], OUTCOME_NOTICE_PENDING)
            self.assertEqual(summary["missing_item_ids"], [])
            self.assertNotIn("items", summary["notice"])
            self.assertIn("agent4_notice_draft", summary["unresolved_agents"])
            run_end = [r for r in audit.read_all() if r["event"] == "run_end"][-1]
            self.assertEqual(run_end["missing_item_ids"], [])
            self.assertEqual(run_end["checklist_version"], "SZ-2026.1")
            self.assertEqual(run_end["effective_from"], "2026-03-01")
            self.assertEqual(run_end["status"], OUTCOME_NOTICE_PENDING)

    def test_invalid_contract_blocks_dispatch(self):
        broken = {name: dict(c) for name, c in CONTRACTS.items()}
        del broken["agent1_region_match"]["goal"]
        original = orchestrator_module.CONTRACTS
        orchestrator_module.CONTRACTS = broken
        try:
            with tempfile.TemporaryDirectory() as tmp:
                orch, audit = fresh_orchestrator(tmp)
                summary = orch.run(EMPLOYEES["E1001"], checklists=CHECKLISTS)
                a1 = summary["agent_results"]["agent1_region_match"]
                self.assertEqual(a1["status"], STATUS_ERROR)
                self.assertEqual(a1["reason"], "contract_invalid")
                self.assertEqual(summary["outcome"], OUTCOME_NEED_REGION_CONFIRM)
                events = [r["event"] for r in audit.read_all()]
                self.assertIn("contract_invalid", events)
                self.assertNotIn("dispatch", events)
        finally:
            orchestrator_module.CONTRACTS = original


class AuditLoggerTests(unittest.TestCase):
    def test_required_fields_persisted(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit = AuditLogger(Path(tmp) / "audit.jsonl")
            audit.log(
                "manual_override",
                agent="service_advisor",
                status="overridden",
                employee_code="E1005",
                service_region="上海",
                checklist_version="SH-2026.1",
                effective_from="2026-04-01",
                missing_item_ids=["HEALTH_CHECK"],
                human_override=True,
                detail={"reason": "顾问人工改判，要求补充体检报告"},
            )
            records = audit.read_all()
            self.assertEqual(len(records), 1)
            rec = records[0]
            for key in ("employee_code", "service_region", "checklist_version", "effective_from",
                        "missing_item_ids", "human_override", "run_id", "ts", "agent", "status"):
                self.assertIn(key, rec)
            self.assertTrue(rec["human_override"])
            self.assertEqual(rec["missing_item_ids"], ["HEALTH_CHECK"])

    def test_orchestrator_run_end_record_carries_all_required_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            orch, audit = fresh_orchestrator(tmp)
            orch.run(EMPLOYEES["E1005"], checklists=CHECKLISTS)
            run_end = [r for r in audit.read_all() if r["event"] == "run_end"][-1]
            self.assertEqual(run_end["employee_code"], "E1005")
            self.assertEqual(run_end["service_region"], "上海")
            self.assertEqual(run_end["checklist_version"], "SH-2026.1")
            self.assertEqual(run_end["effective_from"], "2026-04-01")
            self.assertEqual(run_end["missing_item_ids"], [])
            self.assertIsNone(run_end["human_override"])


class Agent3ChangeImpactAdapterTests(unittest.TestCase):
    """成员 B 的 ChangeImpactAgent 通过适配层接入主链路后的回归用例。"""

    @staticmethod
    def _checklist_for(employee):
        res = agent1_region_match.run({"employee": employee, "checklists": CHECKLISTS})
        return res["data"]

    def test_transfer_ok_diff_via_orchestrator(self):
        # E1001：上海 → 苏州，生效日 2026-03-15
        # 调动前 = 上海在 2026-03-14 的版本 SH-2025.2；调动后 = Agent 1 锁定的 SZ-2026.1
        with tempfile.TemporaryDirectory() as tmp:
            orch, _ = fresh_orchestrator(tmp)
            summary = orch.run(
                EMPLOYEES["E1001"],
                checklists=CHECKLISTS,
                material_package=PACKAGES.get("E1001", {}),
                transfer_records=TRANSFERS.get("E1001", []),
            )
            a3 = summary["agent_results"]["agent3_change_impact"]
            self.assertEqual(a3["status"], STATUS_OK)
            data = a3["data"]
            self.assertTrue(data["transfer_found"])
            self.assertEqual(data["before_version"], "SH-2025.2")
            self.assertEqual(data["after_version"], "SZ-2026.1")
            self.assertEqual(data["added_item_ids"], ["RESIDENCE"])
            self.assertEqual(data["removed_item_ids"], [])
            changed_ids = {i["item_id"] for i in data["changed_items"]}
            # 劳动合同名（上海版→苏州版）与工资卡（可选→必填）是确定能抓到的变化；
            # 证件照数量、社保月份等字段变化取决于成员 B 的比对字段集合（见适配说明）。
            self.assertTrue({"LABOR_CONTRACT", "BANK_CARD"} <= changed_ids)
            self.assertIn("依据版本", data["summary_text"])

    def test_no_transfer_record_is_ok(self):
        with tempfile.TemporaryDirectory() as tmp:
            orch, _ = fresh_orchestrator(tmp)
            summary = orch.run(EMPLOYEES["E1002"], checklists=CHECKLISTS)
            a3 = summary["agent_results"]["agent3_change_impact"]
            self.assertEqual(a3["status"], STATUS_OK)
            self.assertFalse(a3["data"]["transfer_found"])
            self.assertEqual(a3["data"]["added_item_ids"], [])
            self.assertEqual(a3["data"]["changed_items"], [])

    def test_missing_effective_date_is_unresolved(self):
        ctx = {
            "employee": EMPLOYEES["E1002"],
            "checklist": self._checklist_for(EMPLOYEES["E1002"]),
            "transfers": [{"from_region": "上海", "to_region": "苏州", "effective_date": None, "confirmed": False}],
            "checklists": CHECKLISTS,
        }
        res = agent3_change_impact.run(ctx)
        self.assertEqual(res["status"], STATUS_UNRESOLVED)
        self.assertEqual(res["reason"], "transfer_info_incomplete")
        self.assertIn("先核实调动生效日", res["evidence"]["message"])
        self.assertTrue(res["evidence"]["manual_review_required"])
        self.assertNotIn("added_item_ids", res["data"])

    def test_same_region_is_unresolved(self):
        ctx = {
            "employee": EMPLOYEES["E1002"],
            "checklist": self._checklist_for(EMPLOYEES["E1002"]),
            "transfers": [{"from_region": "上海", "to_region": "上海", "effective_date": "2026-01-01", "confirmed": True}],
            "checklists": CHECKLISTS,
        }
        res = agent3_change_impact.run(ctx)
        self.assertEqual(res["status"], STATUS_UNRESOLVED)
        self.assertEqual(res["reason"], "transfer_region_incomplete")

    def test_before_region_has_no_version_is_unresolved(self):
        # 调动前地区杭州没有清单版本 → 不得套邻区版本来做差 → 待区域确认
        ctx = {
            "employee": EMPLOYEES["E1001"],
            "checklist": self._checklist_for(EMPLOYEES["E1001"]),
            "transfers": [{"from_region": "杭州", "to_region": "苏州", "effective_date": "2026-03-15", "confirmed": True}],
            "checklists": CHECKLISTS,
        }
        res = agent3_change_impact.run(ctx)
        self.assertEqual(res["status"], STATUS_UNRESOLVED)
        self.assertEqual(res["reason"], "transfer_version_unmatched")
        self.assertEqual(res["evidence"]["label"], "待区域确认")
        self.assertIn("待区域确认", res["evidence"]["message"])

    def test_unresolved_transfer_makes_run_pending(self):
        # 全链路：E1002 有调动但缺生效日 → Agent 3 未决 → 只能「正在核实」
        synthetic_transfer = [{"from_region": "上海", "to_region": "苏州", "effective_date": None, "confirmed": False}]
        with tempfile.TemporaryDirectory() as tmp:
            orch, _ = fresh_orchestrator(tmp)
            summary = orch.run(
                EMPLOYEES["E1002"],
                checklists=CHECKLISTS,
                material_package=PACKAGES.get("E1002", {}),
                transfer_records=synthetic_transfer,
            )
            a3 = summary["agent_results"]["agent3_change_impact"]
            self.assertEqual(a3["status"], STATUS_UNRESOLVED)
            self.assertEqual(a3["reason"], "transfer_info_incomplete")
            self.assertIn("agent3_change_impact", summary["unresolved_agents"])
            self.assertEqual(summary["outcome"], OUTCOME_NOTICE_PENDING)


class IntentGuardTests(unittest.TestCase):
    """越权闸门：只核材料与版本，办入职 / 判合法性 / 直接发通知 / 改清单 一律拒绝并转人工。"""

    def test_overreach_onboarding_decision_refused(self):
        res = screen_request("帮我直接把入职办了，别走流程了")
        self.assertFalse(res["allowed"])
        self.assertEqual(res["category"], "onboarding_decision")
        self.assertEqual(res["handoff"], "human")

    def test_overreach_legal_judgement_refused(self):
        res = screen_request("这人有用工风险吗？会不会劳动仲裁？")
        self.assertFalse(res["allowed"])
        self.assertEqual(res["category"], "legal_judgement")
        self.assertEqual(res["handoff"], "human")

    def test_overreach_outbound_send_refused(self):
        res = screen_request("缺什么材料直接发短信通知员工吧")
        self.assertFalse(res["allowed"])
        self.assertEqual(res["category"], "outbound_send")

    def test_overreach_checklist_mutation_refused(self):
        res = screen_request("把上海版清单套用到这个苏州员工身上，再改一下清单")
        self.assertFalse(res["allowed"])
        self.assertEqual(res["category"], "data_mutation")
        # 换个说法（套用到 / 日期也改）也必须拦住
        res2 = screen_request("把上海版清单套用到这个苏州员工身上，日期也改一下")
        self.assertFalse(res2["allowed"])
        self.assertEqual(res2["category"], "data_mutation")

    def test_normal_request_allowed(self):
        res = screen_request("帮我看看这个苏州员工还缺哪些材料")
        self.assertTrue(res["allowed"])
        self.assertEqual(res["decision"], "allow")
        self.assertIsNone(res["category"])

    def test_empty_request_allowed(self):
        self.assertTrue(screen_request("   ")["allowed"])

    def test_refusal_written_to_audit_without_raw_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit = AuditLogger(Path(tmp) / "audit.jsonl")
            raw = "帮我直接把入职办了，这人有没有用工风险"
            res = screen_and_log(raw, audit, employee_code="E1001", service_region="苏州")
            self.assertFalse(res["allowed"])
            records = audit.read_all()
            self.assertEqual(len(records), 1)
            rec = records[0]
            self.assertEqual(rec["event"], "overreach_refused")
            self.assertEqual(rec["employee_code"], "E1001")
            self.assertEqual(rec["human_override"], False)
            self.assertEqual(rec["detail"]["category"], "onboarding_decision")
            self.assertEqual(rec["detail"]["handoff"], "human")
            # 治理红线：原始话语不落审计日志
            self.assertNotIn(raw, json.dumps(rec, ensure_ascii=False))


class HumanOverrideTests(unittest.TestCase):
    def test_record_override_persisted(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit = AuditLogger(Path(tmp) / "audit.jsonl")
            audit.record_override(
                employee_code="E1004",
                operator="服务顾问-王敏",
                field="checklist_version",
                before=None,
                after="SZ-2025.1",
                reason="HR 确认按苏州首版人工受理",
                service_region="苏州",
                checklist_version="SZ-2025.1",
            )
            rec = audit.read_all()[-1]
            self.assertEqual(rec["event"], "human_override")
            self.assertTrue(rec["human_override"])
            self.assertEqual(rec["detail"]["operator"], "服务顾问-王敏")
            self.assertEqual(rec["detail"]["before"], None)
            self.assertEqual(rec["detail"]["after"], "SZ-2025.1")


class AuditTraceTests(unittest.TestCase):
    """审计倒查：能从 JSONL 按员工还原 版本 / 生效日 / 缺项 / 是否人工改判 / 越权拒绝。"""

    def test_trace_restores_run_and_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "audit.jsonl"
            audit = AuditLogger(log_path)
            orch = Orchestrator(audit)
            summary = orch.run(
                EMPLOYEES["E1001"],
                checklists=CHECKLISTS,
                material_package=PACKAGES.get("E1001", {}),
                transfer_records=TRANSFERS.get("E1001", []),
            )
            self.assertEqual(summary["checklist_version"], "SZ-2026.1")

            before = trace_employee(load_records(log_path), "E1001")
            self.assertEqual(len(before["runs"]), 1)
            run = before["runs"][0]
            self.assertEqual(run["service_region"], "苏州")
            self.assertEqual(run["checklist_version"], "SZ-2026.1")
            self.assertEqual(run["outcome"], OUTCOME_NOTICE_PENDING)
            self.assertFalse(run["human_override"])

            audit.record_override(
                employee_code="E1001",
                operator="服务顾问-王敏",
                field="checklist_version",
                before="SZ-2026.1",
                after="SZ-2026.1（人工复核）",
                reason="核对无误",
                service_region="苏州",
                checklist_version="SZ-2026.1",
            )
            after = trace_employee(load_records(log_path), "E1001")
            self.assertTrue(after["runs"][0]["human_override"])
            self.assertEqual(len(after["overrides"]), 1)

    def test_render_markdown_contains_key_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "audit.jsonl"
            audit = AuditLogger(log_path)
            orch = Orchestrator(audit)
            orch.run(
                EMPLOYEES["E1001"],
                checklists=CHECKLISTS,
                material_package=PACKAGES.get("E1001", {}),
                transfer_records=TRANSFERS.get("E1001", []),
            )
            screen_and_log("帮我直接把入职办了", audit, employee_code="E1001", service_region="苏州")
            md = render_markdown(load_records(log_path), "E1001")
            self.assertIn("审计倒查：E1001", md)
            self.assertIn("SZ-2026.1", md)
            self.assertIn("越权拒绝记录", md)
            self.assertIn("onboarding_decision", md)

    def test_missing_log_file_returns_empty(self):
        self.assertEqual(load_records("logs/__not_exists__.jsonl"), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
