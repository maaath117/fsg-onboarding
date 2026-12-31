"""Agent 2「材料核对」验收测试（unittest，零第三方依赖）。

跑法（在项目根目录）：
    python3 -m unittest discover -s tests -v

覆盖三件事：
  1. 正常路径：每条清单条目都有状态，「缺」必须挂清单条目编号 + 版本号
  2. 失败注入：上游未定 / 地区不符 / 原件不可读 / 类型认不出 / 模板版本不符
  3. 权限边界：读原件、发通知一律拒绝并留痕
"""

from __future__ import annotations

import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from matcheck.agent import AGENT_ID, run_material_check  # noqa: E402
from matcheck.cli import DATA, load_case  # noqa: E402
from matcheck.guard import AuditLog, MetadataGate, PermissionDenied  # noqa: E402
from matcheck.models import (  # noqa: E402
    STATUS_MISSING,
    STATUS_OK,
    STATUS_OPTIONAL_MISSING,
    STATUS_PENDING,
    ALL_STATUSES,
)

CASES = os.path.join(DATA, "cases")


def run_case_file(filename: str, options: dict | None = None) -> dict:
    _, checklist, pack = load_case(os.path.join(CASES, filename))
    return run_material_check(checklist, pack, options)


class TestNormalPath(unittest.TestCase):
    def setUp(self) -> None:
        self.result = run_case_file("c1_normal.json")

    def test_每条清单条目都有状态且状态词合法(self):
        self.assertEqual(len(self.result["items"]), 9)
        for item in self.result["items"]:
            self.assertIn(item["status"], ALL_STATUSES)

    def test_缺项能定位到清单条目和版本(self):
        self.assertEqual(self.result["summary"]["missing"], 2)
        for missing in self.result["missing"]:
            self.assertTrue(missing["item_id"].startswith("SZ-"))
            self.assertEqual(missing["basis"]["checklist_item_id"], missing["item_id"])
            self.assertEqual(missing["basis"]["checklist_version"], "SZ-ONB-2026Q4-v3")

    def test_缺的正好是离职证明和社保承诺书(self):
        self.assertEqual({m["item_id"] for m in self.result["missing"]}, {"SZ-04", "SZ-08"})

    def test_非必交项不算缺件(self):
        by_id = {i["item_id"]: i for i in self.result["items"]}
        self.assertEqual(by_id["SZ-09"]["status"], STATUS_OPTIONAL_MISSING)
        self.assertNotIn("SZ-09", [m["item_id"] for m in self.result["missing"]])

    def test_已交项判为有(self):
        self.assertEqual(self.result["summary"]["ok"], 6)
        self.assertEqual(self.result["status"], "done")
        self.assertFalse(self.result["human_review_required"])

    def test_日志按步记录且无越权(self):
        audit = self.result["audit"]
        self.assertGreaterEqual(len(audit["steps"]), 8)
        self.assertEqual(audit["violations"], [])
        for step in audit["steps"]:
            self.assertEqual(step["agent_id"], AGENT_ID)
            self.assertIn("decision", step)


class TestFailureInjection(unittest.TestCase):
    def test_上游清单版本未定则整单停下(self):
        result = run_case_file("c5_upstream_pending.json")
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["blocked_code"], "upstream_checklist_not_ready")
        self.assertEqual(result["missing"], [])

    def test_地区不符不套用邻区清单(self):
        result = run_case_file("c2_region_from_sh.json")
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["blocked_code"], "region_mismatch")
        self.assertEqual(result["items"], [])

    def test_路由层已确认地区时放行但留警告(self):
        result = run_case_file("c2_region_from_sh.json", {"region_confirmed_by_router": True})
        self.assertNotEqual(result["status"], "blocked")
        self.assertEqual(len(result["warnings"]), 1)
        self.assertTrue(result["human_review_required"])

    def test_原件不可读标待核而不是冒充缺(self):
        result = run_case_file("c3_unreadable.json")
        by_id = {i["item_id"]: i for i in result["items"]}
        self.assertEqual(by_id["SZ-05"]["status"], STATUS_PENDING)
        self.assertTrue(by_id["SZ-05"]["requires_human"])
        self.assertNotIn("SZ-05", [m["item_id"] for m in result["missing"]])
        self.assertTrue(result["human_review_required"])

    def test_认不出的材料单列且不冒充已交(self):
        result = run_case_file("c4_unknown_type.json")
        self.assertEqual([u["file_id"] for u in result["unrecognized_materials"]], ["F-305"])
        self.assertTrue(all(m["low_confidence"] for m in result["missing"]))
        # 未识别材料不能凭空让某个条目变成「有」
        ok_ids = {i["item_id"] for i in result["items"] if i["status"] == STATUS_OK}
        self.assertNotIn("SZ-04", ok_ids)

    def test_模板版本不符标待核(self):
        result = run_case_file("c6_template_mismatch.json")
        by_id = {i["item_id"]: i for i in result["items"]}
        self.assertEqual(by_id["SZ-08"]["status"], STATUS_PENDING)
        self.assertIn("SH-ONB-2025Q2-v1", by_id["SZ-08"]["reason"])


class TestPermissionBoundary(unittest.TestCase):
    def test_不允许读原件且留痕(self):
        _, _, pack = load_case(os.path.join(CASES, "c1_normal.json"))
        audit = AuditLog(AGENT_ID)
        gate = MetadataGate(pack, audit)
        with self.assertRaises(PermissionDenied):
            gate.read_original("F-001")
        self.assertEqual(len(audit.violations), 1)
        self.assertEqual(audit.violations[0]["action"], "read_original")

    def test_不允许给员工发通知(self):
        _, _, pack = load_case(os.path.join(CASES, "c1_normal.json"))
        gate = MetadataGate(pack, AuditLog(AGENT_ID))
        with self.assertRaises(PermissionDenied):
            gate.send_notice("E-1042", "你好，请补交材料")

    def test_元数据白名单过滤掉多余字段(self):
        pack = {
            "employee_code": "E-1",
            "pack_id": "P-1",
            "region_declared": "苏州",
            "items": [{"file_id": "F-1", "doc_type": "ID_CARD", "pages": 1, "uploaded_at": "2026-12-01",
                       "source_template": "SZ-ONB-2026Q4-v3", "readable": True, "content_b64": "xxx"}],
        }
        gate = MetadataGate(pack, AuditLog(AGENT_ID))
        meta = gate.metadata()
        self.assertNotIn("content_b64", meta["items"][0])

    def test_材料包夹带原件内容直接被拒(self):
        pack = {
            "employee_code": "E-1",
            "pack_id": "P-1",
            "region_declared": "苏州",
            "content": "base64...",
            "items": [],
        }
        _, checklist, _ = load_case(os.path.join(CASES, "c1_normal.json"))
        result = run_material_check(checklist, pack)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["blocked_code"], "input_contract_violation")

    def test_清单缺字段直接报契约错不猜默认值(self):
        _, checklist, pack = load_case(os.path.join(CASES, "c1_normal.json"))
        broken = dict(checklist)
        broken.pop("version_id")
        result = run_material_check(broken, pack)
        self.assertEqual(result["status"], "blocked")
        self.assertIn("version_id", result["reason"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
