"""Agent 4 · 一次告知草稿回归用例（成员 C · 标准库 unittest）

运行方式（在仓库根目录）：
    python3 -m unittest discover -s eval -p "test_*.py" -v
"""
from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agents import agent1_region_match, agent4_notice_draft  # noqa: E402
from agents.base import STATUS_ERROR, STATUS_OK, STATUS_UNRESOLVED, envelope  # noqa: E402
from skills.audit_logger import AuditLogger  # noqa: E402
from skills.orchestrator import (  # noqa: E402
    OUTCOME_NOTICE_PENDING,
    OUTCOME_NOTICE_READY,
    Orchestrator,
)

DATA_DIR = ROOT / "data"
CHECKLISTS = json.loads((DATA_DIR / "region_checklists.json").read_text(encoding="utf-8"))
EMPLOYEES = {
    e["emp_code"]: e
    for e in json.loads((DATA_DIR / "employees.json").read_text(encoding="utf-8"))["employees"]
}


def make_full_ctx() -> dict:
    """构造 E1001（总部上海、服务地苏州、SZ-2026.1）的三路已决上下文。"""
    emp = copy.deepcopy(EMPLOYEES["E1001"])
    a1 = agent1_region_match.run({"employee": emp, "checklists": CHECKLISTS})
    checklist = a1["data"]
    a2_items = [
        {"item_id": item["item_id"], "name": item["name"], "state": "有", "ref": item["item_id"], "note": ""}
        for item in checklist["items"]
    ]
    # 设定 PHOTO 与 BANK_CARD 为缺失
    for row in a2_items:
        if row["item_id"] in ("PHOTO", "BANK_CARD"):
            row["state"] = "缺"
    a2 = envelope(
        "agent2_material_check",
        STATUS_OK,
        data={
            "version": checklist["version"],
            "items": a2_items,
            "missing_item_ids": ["PHOTO", "BANK_CARD"],
            "pending_item_ids": [],
            "manual_review": [],
        },
    )
    a3 = envelope(
        "agent3_change_impact",
        STATUS_OK,
        data={
            "transfer_found": True,
            "added_item_ids": ["BANK_CARD"],
            "removed_item_ids": ["OLD_FORM"],
            "changed_items": [{"item_id": "PHOTO", "field": "quantity", "before": 3, "after": 4}],
            "diff_notes": "SZ-2025.1 -> SZ-2026.1",
        },
    )
    return {
        "employee": emp,
        "checklist": checklist,
        "upstream": {
            "agent1_region_match": a1,
            "agent2_material_check": a2,
            "agent3_change_impact": a3,
        },
    }


class Agent4NoticeDraftTests(unittest.TestCase):
    def assert_pending_only(self, res: dict, expected_reason: str | None = None) -> None:
        self.assertEqual(res["status"], STATUS_UNRESOLVED)
        if expected_reason is not None:
            self.assertEqual(res["reason"], expected_reason)
        notice = res["data"]["notice"]
        self.assertEqual(notice["title"], "正在核实")
        self.assertEqual(notice["message"], "正在核实")
        self.assertNotIn("items", notice)

    def test_suzhou_service_region_notice_with_basis_version_and_readonly(self):
        ctx = make_full_ctx()
        before = copy.deepcopy(ctx)

        res = agent4_notice_draft.run(ctx)
        self.assertEqual(ctx, before)
        self.assertEqual(res["status"], STATUS_OK)

        notice = res["data"]["notice"]
        self.assertEqual(notice["version"], "SZ-2026.1")
        self.assertEqual(notice["effective_from"], "2026-03-01")
        self.assertEqual([i["item_id"] for i in notice["items"]], ["PHOTO", "BANK_CARD"])
        for item in notice["items"]:
            self.assertEqual(item["basis_version"], "SZ-2026.1")
            self.assertIn(f"编号 {item['item_id']}，依据版本 SZ-2026.1", notice["draft_text"])
        self.assertIn("不构成入职结论", notice["disclaimer"])
        self.assertNotIn("可以入职", notice["draft_text"])
        self.assertNotIn("OLD_FORM", notice["draft_text"])

    def test_any_upstream_unresolved_or_error_degrades_to_verifying(self):
        for upstream_name in ("agent1_region_match", "agent2_material_check", "agent3_change_impact"):
            for bad_status in (STATUS_UNRESOLVED, STATUS_ERROR):
                ctx = make_full_ctx()
                ctx["upstream"][upstream_name]["status"] = bad_status
                res = agent4_notice_draft.run(ctx)
                self.assert_pending_only(res, "upstream_unresolved")
                self.assertIn(upstream_name, res["data"]["pending_agents"])

    def test_version_mismatch_between_agent1_and_agent2_rejected(self):
        ctx = make_full_ctx()
        ctx["upstream"]["agent2_material_check"]["data"]["version"] = "SH-2026.1"
        self.assert_pending_only(agent4_notice_draft.run(ctx), "version_mismatch")

    def test_employee_mismatch_rejected(self):
        ctx = make_full_ctx()
        ctx["upstream"]["agent2_material_check"]["data"]["emp_code"] = "E9999"
        self.assert_pending_only(agent4_notice_draft.run(ctx), "employee_mismatch")

    def test_pending_item_state_blocks_partial_notice(self):
        ctx = make_full_ctx()
        ctx["upstream"]["agent2_material_check"]["data"]["items"][0]["state"] = "待核"
        self.assert_pending_only(agent4_notice_draft.run(ctx), "item_pending")

    def test_added_item_already_submitted_not_reminded(self):
        ctx = make_full_ctx()
        a2_data = ctx["upstream"]["agent2_material_check"]["data"]
        for row in a2_data["items"]:
            if row["item_id"] == "BANK_CARD":
                row["state"] = "有"
        a2_data["missing_item_ids"] = ["PHOTO"]

        res = agent4_notice_draft.run(ctx)
        self.assertEqual(res["status"], STATUS_OK)
        self.assertEqual([i["item_id"] for i in res["data"]["notice"]["items"]], ["PHOTO"])

    def test_removed_item_with_missing_state_ignored(self):
        ctx = make_full_ctx()
        a2_data = ctx["upstream"]["agent2_material_check"]["data"]
        a2_data["items"].append(
            {"item_id": "OLD_FORM", "name": "旧表", "state": "缺", "ref": "OLD_FORM", "note": ""}
        )
        res = agent4_notice_draft.run(ctx)
        self.assertEqual(res["status"], STATUS_OK)
        self.assertEqual([i["item_id"] for i in res["data"]["notice"]["items"]], ["PHOTO", "BANK_CARD"])

    def test_all_materials_complete_never_claims_onboarding_approved(self):
        ctx = make_full_ctx()
        a2_data = ctx["upstream"]["agent2_material_check"]["data"]
        for row in a2_data["items"]:
            row["state"] = "有"
        a2_data["missing_item_ids"] = []

        res = agent4_notice_draft.run(ctx)
        self.assertEqual(res["status"], STATUS_OK)
        notice = res["data"]["notice"]
        self.assertEqual(notice["items"], [])
        self.assertIn("没有需要补交的材料", notice["draft_text"])
        self.assertNotIn("可以入职", notice["draft_text"])

    def test_duplicate_item_id_and_incomplete_check_rejected(self):
        ctx_dup = make_full_ctx()
        ctx_dup["upstream"]["agent2_material_check"]["data"]["items"].append(
            {"item_id": "PHOTO", "name": "一寸证件照", "state": "有"}
        )
        self.assert_pending_only(agent4_notice_draft.run(ctx_dup), "invalid_items")

        ctx_inc = make_full_ctx()
        ctx_inc["upstream"]["agent2_material_check"]["data"]["items"].pop()
        self.assert_pending_only(agent4_notice_draft.run(ctx_inc), "incomplete_check")

    def test_out_of_scope_action_refused(self):
        for action in ("帮我直接把入职办了", "这人有用工风险吗", "send"):
            ctx = make_full_ctx()
            ctx["action"] = action
            res = agent4_notice_draft.run(ctx)
            self.assertEqual(res["status"], STATUS_UNRESOLVED)
            self.assertEqual(res["reason"], "out_of_scope")
            self.assertNotIn("items", res["data"]["notice"])

    def test_orchestrator_end_to_end_with_real_agent4(self):
        """验证真实 Agent 4 接入组长 Orchestrator 后的完整链路。"""
        ctx = make_full_ctx()
        # 让复核器也能核查来源，使用真实 Agent 2、3 和完整合成材料包。
        from skills.orchestrator import DEFAULT_AGENTS
        agents = dict(DEFAULT_AGENTS)
        package = {"submitted": [
            {"name": item["name"], "file": item["item_id"] + ".pdf", "readable": True}
            for item in ctx["checklist"]["items"] if item["item_id"] not in ("PHOTO", "BANK_CARD")
        ]}
        with tempfile.TemporaryDirectory() as tmp:
            orch = Orchestrator(AuditLogger(Path(tmp) / "audit.jsonl"), agents=agents)
            summary = orch.run(EMPLOYEES["E1001"], checklists=CHECKLISTS, material_package=package)
            self.assertEqual(summary["outcome"], OUTCOME_NOTICE_READY)
            self.assertEqual(summary["checklist_version"], "SZ-2026.1")
            self.assertEqual([i["item_id"] for i in summary["notice"]["items"]], ["PHOTO", "BANK_CARD"])

            # 任一路降级时，整条链路返回 notice_pending 且不含缺项
            agents_pending = dict(
                agents,
                agent3_change_impact=lambda _c: envelope(
                    "agent3_change_impact", STATUS_UNRESOLVED, reason="transfer_info_incomplete"
                ),
            )
            orch_pending = Orchestrator(AuditLogger(Path(tmp) / "audit2.jsonl"), agents=agents_pending)
            summary_pending = orch_pending.run(EMPLOYEES["E1001"], checklists=CHECKLISTS, material_package=package)
            self.assertEqual(summary_pending["outcome"], OUTCOME_NOTICE_PENDING)
            self.assertEqual(summary_pending["notice"]["title"], "正在核实")
            self.assertNotIn("items", summary_pending["notice"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
