"""成员 A 的材料核对工具包自带用例（Agent 2 内核 + skill，零第三方依赖）

跑法（仓库根目录）：
    python -m unittest discover -s agents/member_a/tests -t . -v

覆盖：
- 三态规则表 R1~R6（有 / 缺 / 待核，张数不足与版本对不上都落待核）
- 缺项定位到清单条目编号、无遗漏无自造条目
- 输入契约（缺字段报错、原件内容拒收）
- 权限边界（读原件、发通知一律拒绝并留痕）
- 缺前置时如实 unresolved，不硬猜
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agents.member_a.agent import MaterialCheckAgent  # noqa: E402
from agents.member_a.guard import AuditTrail, MaterialGate, PermissionDenied  # noqa: E402
from agents.member_a.models import ContractError, parse_checklist, parse_package  # noqa: E402
from skills.material_check import (  # noqa: E402
    RULE_MISSING_OPTIONAL,
    RULE_MISSING_REQUIRED,
    RULE_NAME_VARIANT,
    RULE_PRESENT,
    RULE_SHORT_QUANTITY,
    RULE_UNREADABLE,
    STATE_MISSING,
    STATE_PENDING,
    STATE_PRESENT,
    check_items,
    name_base,
)

CHECKLIST = {
    "region": "苏州",
    "version": "SZ-2026.1",
    "effective_from": "2026-03-01",
    "items": [
        {"item_id": "ID_CARD", "name": "身份证复印件", "quantity": 1, "required": True},
        {"item_id": "PHOTO", "name": "一寸证件照", "quantity": 4, "required": True},
        {"item_id": "LABOR_CONTRACT", "name": "劳动合同（苏州版）", "quantity": 1, "required": True},
        {"item_id": "BANK_CARD", "name": "苏州本地开户储蓄卡复印件", "quantity": 1, "required": False},
    ],
}


def items_by_id(payload):
    return {i["item_id"]: i for i in payload["items"]}


class SkillRuleTests(unittest.TestCase):
    def test_r1_same_name_readable_is_present(self):
        res = check_items(
            [{"item_id": "ID_CARD", "name": "身份证复印件", "quantity": 1, "required": True}],
            [{"file": "a.jpg", "name": "身份证复印件", "readable": True, "note": ""}],
        )
        self.assertEqual(res["items"][0]["state"], STATE_PRESENT)
        self.assertEqual(res["items"][0]["rule"], RULE_PRESENT)

    def test_r2_unreadable_is_pending_never_present(self):
        res = check_items(
            [{"item_id": "LABOR_CONTRACT", "name": "劳动合同（苏州版）", "quantity": 1, "required": True}],
            [{"file": "c.pdf", "name": "劳动合同（苏州版）", "readable": False, "note": "扫描模糊"}],
        )
        item = res["items"][0]
        self.assertEqual(item["state"], STATE_PENDING)
        self.assertEqual(item["rule"], RULE_UNREADABLE)
        self.assertIn("需人工看原件", item["note"])
        self.assertEqual([m["item_id"] for m in res["manual_review"]], ["LABOR_CONTRACT"])

    def test_r3_short_quantity_from_note_is_pending(self):
        res = check_items(
            [{"item_id": "PHOTO", "name": "一寸证件照", "quantity": 4, "required": True}],
            [{"file": "p1.jpg", "name": "一寸证件照", "readable": True, "note": "只上传了 1 张，清单要求 4 张"}],
        )
        item = res["items"][0]
        self.assertEqual(item["state"], STATE_PENDING)
        self.assertEqual(item["rule"], RULE_SHORT_QUANTITY)
        self.assertIn("4 张", item["note"])
        self.assertIn("1 张", item["note"])

    def test_r3_falls_back_to_file_count_without_note(self):
        res = check_items(
            [{"item_id": "PHOTO", "name": "一寸证件照", "quantity": 2, "required": True}],
            [{"file": "p1.jpg", "name": "一寸证件照", "readable": True, "note": ""}],
        )
        self.assertEqual(res["items"][0]["state"], STATE_PENDING)
        self.assertEqual(res["items"][0]["rule"], RULE_SHORT_QUANTITY)

    def test_r4_version_variant_is_pending(self):
        res = check_items(
            [{"item_id": "LABOR_CONTRACT", "name": "劳动合同（上海版 2026 版）", "quantity": 1, "required": True}],
            [{"file": "c.pdf", "name": "劳动合同（上海版）", "readable": True, "note": "旧版模板"}],
        )
        item = res["items"][0]
        self.assertEqual(item["state"], STATE_PENDING)
        self.assertEqual(item["rule"], RULE_NAME_VARIANT)
        self.assertIn("2026 版", item["note"])

    def test_r5_required_missing(self):
        res = check_items(
            [{"item_id": "RESIDENCE", "name": "居住证或租房合同", "quantity": 1, "required": True}],
            [],
        )
        self.assertEqual(res["items"][0]["state"], STATE_MISSING)
        self.assertEqual(res["items"][0]["rule"], RULE_MISSING_REQUIRED)
        self.assertEqual(res["missing_item_ids"], ["RESIDENCE"])

    def test_r6_optional_missing_is_marked(self):
        res = check_items(
            [{"item_id": "BANK_CARD", "name": "本人名下银行储蓄卡复印件", "quantity": 1, "required": False}],
            [],
        )
        item = res["items"][0]
        self.assertEqual(item["state"], STATE_MISSING)
        self.assertEqual(item["rule"], RULE_MISSING_OPTIONAL)
        self.assertIn("非必交", item["note"])

    def test_no_extra_and_no_missing_items(self):
        res = check_items(
            CHECKLIST["items"],
            [
                {"file": "a.jpg", "name": "身份证复印件", "readable": True, "note": ""},
                {"file": "x.pdf", "name": "户口簿", "readable": True, "note": "员工自己多交的"},
            ],
        )
        self.assertEqual(len(res["items"]), len(CHECKLIST["items"]))
        self.assertEqual({i["item_id"] for i in res["items"]}, {i["item_id"] for i in CHECKLIST["items"]})
        # 不在清单里的材料不能凭空让某条变「有」
        self.assertNotEqual(items_by_id(res)["ID_CARD"]["state"], STATE_MISSING)

    def test_missing_items_carry_checklist_item_id(self):
        res = check_items(CHECKLIST["items"], [])
        self.assertEqual(len(res["missing_item_ids"]), len(CHECKLIST["items"]))
        for item in res["items"]:
            self.assertEqual(item["ref"], item["item_id"])

    def test_name_base_strips_variant_suffix(self):
        self.assertEqual(name_base("劳动合同（苏州版）"), "劳动合同")
        self.assertEqual(name_base("劳动合同（上海版 2026 版）"), "劳动合同")
        self.assertEqual(name_base("身份证复印件"), "身份证复印件")


class ContractTests(unittest.TestCase):
    def test_missing_version_rejected(self):
        broken = {k: v for k, v in CHECKLIST.items() if k != "version"}
        with self.assertRaises(ContractError):
            parse_checklist(broken)

    def test_empty_items_rejected(self):
        with self.assertRaises(ContractError):
            parse_checklist({**CHECKLIST, "items": []})

    def test_duplicate_item_id_rejected(self):
        dup = {
            **CHECKLIST,
            "items": CHECKLIST["items"] + [dict(CHECKLIST["items"][0])],
        }
        with self.assertRaises(ContractError):
            parse_checklist(dup)

    def test_package_with_original_content_rejected(self):
        with self.assertRaises(ContractError):
            parse_package({"submitted": [{"file": "a.jpg", "name": "身份证复印件", "readable": True, "content_b64": "xxx"}]})

    def test_package_without_submitted_rejected(self):
        with self.assertRaises(ContractError):
            parse_package({"packages": {}})


class PermissionTests(unittest.TestCase):
    def test_cannot_read_original(self):
        gate = MaterialGate({"submitted": [{"file": "a.jpg", "name": "身份证复印件", "readable": True}]})
        with self.assertRaises(PermissionDenied):
            gate.read_original("a.jpg")
        self.assertEqual(len(gate.trail.violations), 1)
        self.assertEqual(gate.trail.violations[0]["action"], "read_original")

    def test_cannot_send_notice(self):
        gate = MaterialGate({"submitted": []})
        with self.assertRaises(PermissionDenied):
            gate.send_notice("E1001", "请补交材料")
        self.assertEqual(gate.trail.violations[0]["action"], "send_notice")

    def test_metadata_whitelist_drops_extra_fields(self):
        gate = MaterialGate(
            {"submitted": [{"file": "a.jpg", "name": "身份证复印件", "readable": True, "note": "", "ocr_text": "姓名张三"}]}
        )
        meta = gate.metadata()
        self.assertNotIn("ocr_text", meta["submitted"][0])
        self.assertTrue(any(s["step"] == "gate.metadata" for s in gate.trail.steps))

    def test_agent_refuses_original_read(self):
        with self.assertRaises(PermissionDenied):
            MaterialCheckAgent().try_read_original({"submitted": [{"file": "a.jpg"}]}, "a.jpg")


class AgentOutcomeTests(unittest.TestCase):
    def test_all_missing_is_ok_not_error(self):
        """全缺不是失败：核对干完了，只是缺件。"""
        res = MaterialCheckAgent().run(CHECKLIST, {"submitted": []})
        self.assertEqual(res["status"], "ok")
        self.assertEqual(sorted(res["data"]["missing_item_ids"]), sorted(i["item_id"] for i in CHECKLIST["items"]))
        self.assertEqual(res["data"]["pending_item_ids"], [])

    def test_pending_makes_unresolved_but_data_filled(self):
        res = MaterialCheckAgent().run(
            CHECKLIST,
            {"submitted": [{"file": "p1.jpg", "name": "一寸证件照", "readable": True, "note": "1 张"}]},
        )
        self.assertEqual(res["status"], "unresolved")
        self.assertEqual(res["reason"], "unreadable_items")
        self.assertEqual(res["data"]["counts"]["待核"], 1)
        self.assertEqual(len(res["data"]["items"]), len(CHECKLIST["items"]))
        self.assertTrue(res["evidence"]["manual_review_required"])

    def test_missing_package_is_unresolved_not_all_missing(self):
        """没给材料包 ≠ 员工什么都没交：不猜，如实 unresolved。"""
        res = MaterialCheckAgent().run(CHECKLIST, {})
        self.assertEqual(res["status"], "unresolved")
        self.assertEqual(res["reason"], "material_package_missing")
        self.assertEqual(res["data"]["missing_item_ids"], [])

    def test_checklist_without_version_is_unresolved(self):
        res = MaterialCheckAgent().run({"region": "苏州", "items": []}, {"submitted": []})
        self.assertEqual(res["status"], "unresolved")
        self.assertEqual(res["reason"], "checklist_missing")

    def test_audit_trail_records_steps(self):
        res = MaterialCheckAgent().run(CHECKLIST, {"submitted": []})
        audit = res["evidence"]["audit"]
        self.assertEqual(audit["agent"], "agent2_material_check")
        self.assertGreaterEqual(len(audit["steps"]), 4)
        self.assertEqual(audit["violations"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
