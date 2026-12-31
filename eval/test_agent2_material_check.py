"""Agent 2 材料核对 · 主链路回归用例（成员 A：陆文雨 @Emily-0717）

跑法（仓库根目录）：
    python -m unittest discover -s eval -p "test_*.py" -v

覆盖：
- 统一信封形状（agent / status / data / reason / evidence，状态只允许 ok|unresolved|error）
- 三态对齐 docs/03 的 data 约定；缺项能定位到 item_id；无遗漏、无自造条目
- 待核 → 整路 unresolved（reason=unreadable_items），但 data 照常回填
- 缺前置（清单版本未锁 / 材料包元数据没给）→ unresolved，不硬猜成「全缺」
- 契约不合法 / 夹带原件 → error 信封，不拖垮 Agent 3
- 权限边界：读原件、发通知一律拒绝
- 与组长的调度器联调：E1001 一路未决 → 只出「正在核实」，不列缺项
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

from agents import agent1_region_match, agent2_material_check  # noqa: E402
from agents.base import ALL_STATUSES, STATUS_ERROR, STATUS_OK, STATUS_UNRESOLVED  # noqa: E402
from agents.member_a.guard import PermissionDenied  # noqa: E402
from skills.audit_logger import AuditLogger  # noqa: E402
from skills.orchestrator import OUTCOME_NOTICE_PENDING, Orchestrator  # noqa: E402

DATA_DIR = ROOT / "data"


def load(name: str):
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


CHECKLISTS = load("region_checklists.json")
EMPLOYEES = {e["emp_code"]: e for e in load("employees.json")["employees"]}
PACKAGES = load("material_packages.json")["packages"]
TRANSFERS = load("transfer_records.json")["transfers"]


def checklist_for(emp_code: str) -> dict:
    return agent1_region_match.run({"employee": EMPLOYEES[emp_code], "checklists": CHECKLISTS})["data"]


def run_for(emp_code: str, package=None) -> dict:
    return agent2_material_check.run(
        {
            "employee": EMPLOYEES[emp_code],
            "checklist": checklist_for(emp_code),
            "material_package": PACKAGES[emp_code] if package is None else package,
        }
    )


class EnvelopeTests(unittest.TestCase):
    def test_envelope_shape(self):
        res = run_for("E1002")
        self.assertEqual(set(res), {"agent", "status", "data", "reason", "evidence"})
        self.assertEqual(res["agent"], "agent2_material_check")
        self.assertIn(res["status"], ALL_STATUSES)

    def test_data_fields_follow_docs03(self):
        data = run_for("E1002")["data"]
        for key in ("version", "items", "missing_item_ids", "pending_item_ids", "manual_review"):
            self.assertIn(key, data)
        self.assertEqual(data["version"], "SH-2025.2")
        for item in data["items"]:
            self.assertEqual(set(item) >= {"item_id", "name", "state", "ref", "note"}, True)
            self.assertIn(item["state"], ("有", "缺", "待核"))


class ThreeStateTests(unittest.TestCase):
    def test_e1001_counts_and_reason(self):
        # E1001：苏州版；身份证/学历/社保 有；证件照张数不足 + 劳动合同扫描糊 → 待核；居住证/工资卡 缺
        res = run_for("E1001")
        self.assertEqual(res["status"], STATUS_UNRESOLVED)
        self.assertEqual(res["reason"], "unreadable_items")
        self.assertEqual(res["data"]["counts"], {"total": 7, "有": 3, "缺": 2, "待核": 2})

    def test_e1001_data_still_filled_when_unresolved(self):
        res = run_for("E1001")
        self.assertEqual(len(res["data"]["items"]), 7)
        self.assertTrue(res["data"]["missing_item_ids"])
        self.assertTrue(res["data"]["pending_item_ids"])
        self.assertTrue(res["evidence"]["manual_review_required"])

    def test_e1001_missing_items_are_exact(self):
        self.assertEqual(sorted(run_for("E1001")["data"]["missing_item_ids"]), ["BANK_CARD", "RESIDENCE"])

    def test_e1001_photo_quantity_gap_is_pending_not_present(self):
        items = {i["item_id"]: i for i in run_for("E1001")["data"]["items"]}
        self.assertEqual(items["PHOTO"]["state"], "待核")
        self.assertIn("4 张", items["PHOTO"]["note"])
        self.assertIn("需人工看原件", items["PHOTO"]["note"])

    def test_e1001_unreadable_contract_is_pending(self):
        items = {i["item_id"]: i for i in run_for("E1001")["data"]["items"]}
        self.assertEqual(items["LABOR_CONTRACT"]["state"], "待核")
        self.assertEqual(items["LABOR_CONTRACT"]["rule"], "R2-影像不可读")

    def test_e1002_all_clear_is_ok(self):
        res = run_for("E1002")
        self.assertEqual(res["status"], STATUS_OK)
        self.assertIsNone(res["reason"])
        self.assertEqual(res["data"]["pending_item_ids"], [])
        self.assertEqual(sorted(res["data"]["missing_item_ids"]), ["BANK_CARD", "SOCIAL_SECURITY"])

    def test_e1002_optional_item_marked(self):
        items = {i["item_id"]: i for i in run_for("E1002")["data"]["items"]}
        self.assertIn("非必交", items["BANK_CARD"]["note"])
        self.assertEqual(items["SOCIAL_SECURITY"]["note"], "")

    def test_e1005_old_template_is_pending(self):
        # E1005：SH-2026.1 要求「劳动合同（上海版 2026 版）」，员工交的是旧版「劳动合同（上海版）」
        res = run_for("E1005")
        self.assertEqual(res["status"], STATUS_UNRESOLVED)
        items = {i["item_id"]: i for i in res["data"]["items"]}
        self.assertEqual(items["LABOR_CONTRACT"]["state"], "待核")
        self.assertEqual(items["LABOR_CONTRACT"]["rule"], "R4-名称或版本不符")
        self.assertIn("2026 版", items["LABOR_CONTRACT"]["note"])

    def test_e1005_new_required_item_is_missing(self):
        items = {i["item_id"]: i for i in run_for("E1005")["data"]["items"]}
        self.assertEqual(items["HEALTH_CHECK"]["state"], "缺")

    def test_every_checklist_item_covered_once(self):
        for code in ("E1001", "E1002", "E1005"):
            data = run_for(code)["data"]
            checklist_ids = [i["item_id"] for i in checklist_for(code)["items"]]
            result_ids = [i["item_id"] for i in data["items"]]
            self.assertEqual(result_ids, checklist_ids, msg=f"{code} 条目遗漏或自造")

    def test_missing_items_locate_to_item_id(self):
        res = run_for("E1001")
        checklist_ids = {i["item_id"] for i in checklist_for("E1001")["items"]}
        for item in res["data"]["items"]:
            self.assertEqual(item["ref"], item["item_id"])
            self.assertIn(item["ref"], checklist_ids)
        for m in res["data"]["manual_review"]:
            self.assertIn(m["item_id"], checklist_ids)


class PreconditionTests(unittest.TestCase):
    def test_missing_package_is_unresolved_not_all_missing(self):
        res = run_for("E1002", package={})
        self.assertEqual(res["status"], STATUS_UNRESOLVED)
        self.assertEqual(res["reason"], "material_package_missing")
        self.assertEqual(res["data"]["missing_item_ids"], [])

    def test_missing_version_is_unresolved(self):
        res = agent2_material_check.run(
            {"employee": EMPLOYEES["E1002"], "checklist": {"items": []}, "material_package": PACKAGES["E1002"]}
        )
        self.assertEqual(res["status"], STATUS_UNRESOLVED)
        self.assertEqual(res["reason"], "checklist_missing")

    def test_broken_checklist_is_error(self):
        broken = dict(checklist_for("E1002"))
        broken["items"] = [{"item_id": "ID_CARD"}]  # 缺 name
        res = agent2_material_check.run(
            {"employee": EMPLOYEES["E1002"], "checklist": broken, "material_package": PACKAGES["E1002"]}
        )
        self.assertEqual(res["status"], STATUS_ERROR)
        self.assertEqual(res["reason"], "contract_invalid")

    def test_package_with_original_content_is_error(self):
        bad = {"submitted": [{"file": "a.jpg", "name": "身份证复印件", "readable": True, "content": "base64..."}]}
        res = run_for("E1002", package=bad)
        self.assertEqual(res["status"], STATUS_ERROR)
        self.assertEqual(res["reason"], "contract_invalid")


class PermissionTests(unittest.TestCase):
    def test_agent_denies_reading_original(self):
        from agents.member_a.agent import MaterialCheckAgent

        # 正常核对路径不碰原件（不抛异常）
        self.assertEqual(run_for("E1001")["status"], STATUS_UNRESOLVED)
        # 越权入口直接拒绝
        with self.assertRaises(PermissionDenied):
            MaterialCheckAgent().try_read_original(PACKAGES["E1001"], "e1001_id_front.jpg")

    def test_evidence_declares_permission_boundary(self):
        evidence = run_for("E1002")["evidence"]
        self.assertEqual(evidence["permission"]["read_scope"], ["material_package_metadata"])
        self.assertIn("item_state", evidence["permission"]["write_scope"])
        self.assertIn("download_original", evidence["permission"]["denied"])
        self.assertIn("不下载原件", evidence["boundary"])


class OrchestratorIntegrationTests(unittest.TestCase):
    def test_e1001_pending_only_says_verifying(self):
        with tempfile.TemporaryDirectory() as tmp:
            orch = Orchestrator(AuditLogger(Path(tmp) / "audit.jsonl"))
            summary = orch.run(
                EMPLOYEES["E1001"],
                checklists=CHECKLISTS,
                material_package=PACKAGES["E1001"],
                transfer_records=TRANSFERS.get("E1001", []),
            )
            a2 = summary["agent_results"]["agent2_material_check"]
            self.assertEqual(a2["status"], STATUS_UNRESOLVED)
            self.assertEqual(a2["reason"], "unreadable_items")
            self.assertEqual(summary["outcome"], OUTCOME_NOTICE_PENDING)
            self.assertIn("agent2_material_check", summary["unresolved_agents"])
            # 未决时告知只出「正在核实」，不列任何缺项
            self.assertEqual(summary["notice"]["title"], "正在核实")
            self.assertNotIn("items", summary["notice"])

    def test_e1002_missing_ids_reach_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            orch = Orchestrator(AuditLogger(Path(tmp) / "audit.jsonl"))
            summary = orch.run(EMPLOYEES["E1002"], checklists=CHECKLISTS, material_package=PACKAGES["E1002"])
            self.assertEqual(summary["agent_results"]["agent2_material_check"]["status"], STATUS_OK)
            self.assertEqual(sorted(summary["missing_item_ids"]), ["BANK_CARD", "SOCIAL_SECURITY"])

    def test_audit_log_records_agent2_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit = AuditLogger(Path(tmp) / "audit.jsonl")
            Orchestrator(audit).run(EMPLOYEES["E1001"], checklists=CHECKLISTS, material_package=PACKAGES["E1001"])
            records = [r for r in audit.read_all() if r["agent"] == "agent2_material_check" and r["event"] == "agent_result"]
            self.assertEqual(len(records), 1)
            self.assertEqual(records[0]["status"], STATUS_UNRESOLVED)


if __name__ == "__main__":
    unittest.main(verbosity=2)
