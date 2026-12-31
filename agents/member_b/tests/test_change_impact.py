# -*- coding: utf-8 -*-
"""
成员 B 回归用例。在仓库根目录执行：
    python -m unittest discover -s agents/member_b/tests -t . -v
"""
import json
import os
import sys
import unittest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path.insert(0, REPO_ROOT)

from agents.member_b.agent import (  # noqa: E402
    ChangeImpactAgent,
    STATUS_OK,
    STATUS_PENDING_REGION,
    STATUS_PENDING_TRANSFER_DATE,
    STATUS_PENDING_VERSION,
    make_local_version_resolver,
)
from agents.member_b.audit_sink import MemoryAuditSink  # noqa: E402
from skills.change_impact import ChecklistFormatError, diff_checklists  # noqa: E402


def _load(name):
    with open(os.path.join(REPO_ROOT, "data", "member_b", name), encoding="utf-8") as f:
        return json.load(f)


VERSIONS = _load("checklist_versions.json")["versions"]
RECORDS = {r["transfer_id"]: r for r in _load("transfer_records.json")["transfer_records"]}
V = {v["version_no"]: v for v in VERSIONS}


def _agent(**kw):
    sink = MemoryAuditSink()
    agent = ChangeImpactAgent(version_resolver=make_local_version_resolver(VERSIONS), audit_sink=sink, **kw)
    return agent, sink


class SkillTests(unittest.TestCase):
    def test_diff_categories(self):
        out = diff_checklists(V["SH-2026Q4"], V["SZ-2026Q4"])
        self.assertEqual([i["item_id"] for i in out["added"]], ["SZ-M11", "SZ-M12", "M13"])
        self.assertEqual([i["item_id"] for i in out["removed"]], ["SH-M04", "SH-M05"])
        self.assertEqual([i["item_id"] for i in out["changed"]], ["M07"])
        self.assertEqual([i["item_id"] for i in out["unchanged"]], ["M01", "M02", "M03", "M06"])
        self.assertEqual(out["counts"], {"added": 3, "removed": 2, "changed": 1, "unchanged": 4})

    def test_every_item_carries_basis_version(self):
        out = diff_checklists(V["SH-2026Q4"], V["SZ-2026Q4"])
        for group in ("added", "removed", "changed", "unchanged"):
            for item in out[group]:
                self.assertIn("basis_version", item)
        self.assertTrue(all(i["basis_version"] == "SZ-2026Q4" for i in out["added"]))
        self.assertTrue(all(i["basis_version"] == "SH-2026Q4" for i in out["removed"]))

    def test_remove_is_not_delete(self):
        out = diff_checklists(V["SH-2026Q4"], V["SZ-2026Q4"])
        self.assertTrue(all(i["action"] == "不再要求" for i in out["removed"]))

    def test_required_flag_change(self):
        out = diff_checklists(V["SH-2026Q4"], V["SZ-2026Q4"])
        m07 = next(i for i in out["changed"] if i["item_id"] == "M07")
        self.assertEqual(m07["changes"], [{"field": "required", "before": True, "after": False}])
        self.assertIn("不再强制", m07["action"])

    def test_identical_versions_all_unchanged(self):
        out = diff_checklists(V["SH-2026Q4"], V["SH-2026Q4"])
        self.assertEqual(out["counts"]["unchanged"], len(V["SH-2026Q4"]["items"]))
        self.assertEqual(out["counts"]["added"], 0)

    def test_bad_input_rejected(self):
        with self.assertRaises(ChecklistFormatError):
            diff_checklists({"items": []}, V["SZ-2026Q4"])
        with self.assertRaises(ChecklistFormatError):
            diff_checklists(V["SH-2026Q4"], {"version_no": "X", "items": [{"item_name": "没有编号"}]})
        dup = {"version_no": "D", "items": [{"item_id": "M01"}, {"item_id": "M01"}]}
        with self.assertRaises(ChecklistFormatError):
            diff_checklists(V["SH-2026Q4"], dup)

    def test_output_is_json_serializable(self):
        json.dumps(diff_checklists(V["SH-2026Q4"], V["SZ-2026Q4"]), ensure_ascii=False)


class AgentTests(unittest.TestCase):
    def test_normal_case(self):
        agent, sink = _agent()
        r = agent.run(RECORDS["TR-0012"])
        self.assertEqual(r["status"], STATUS_OK)
        self.assertEqual((r["before_version_no"], r["after_version_no"]), ("SH-2026Q4", "SZ-2026Q4"))
        self.assertEqual(r["impact"]["counts"]["added"], 3)
        self.assertFalse(r["manual_review_required"])

    def test_missing_effective_date(self):
        """回归#3：调动记录缺生效日 → 标「先核实调动生效日」，不出全量清单。"""
        agent, sink = _agent()
        r = agent.run(RECORDS["TR-0013"])
        self.assertEqual(r["status"], STATUS_PENDING_TRANSFER_DATE)
        self.assertIn("先核实调动生效日", r["message"])
        self.assertIsNone(r["impact"])
        self.assertTrue(r["manual_review_required"])

    def test_invalid_date_format(self):
        agent, _ = _agent()
        r = agent.run(RECORDS["TR-0017"])
        self.assertEqual(r["status"], STATUS_PENDING_TRANSFER_DATE)

    def test_same_region(self):
        agent, _ = _agent()
        r = agent.run(RECORDS["TR-0015"])
        self.assertEqual(r["status"], STATUS_PENDING_REGION)
        self.assertIsNone(r["impact"])

    def test_missing_region(self):
        agent, _ = _agent()
        r = agent.run(dict(RECORDS["TR-0012"], to_region=""))
        self.assertEqual(r["status"], STATUS_PENDING_REGION)

    def test_no_matching_version_never_uses_neighbor(self):
        """南京没有清单版本 → 待区域确认，不套用邻区（杭州/上海）清单。"""
        agent, _ = _agent()
        r = agent.run(RECORDS["TR-0014"])
        self.assertEqual(r["status"], STATUS_PENDING_VERSION)
        self.assertIn("待区域确认", r["message"])
        self.assertIsNone(r["impact"])
        self.assertIsNone(r["before_version_no"])
        self.assertIsNone(r["after_version_no"])
        self.assertNotIn("HZ-2026Q4", json.dumps(r, ensure_ascii=False))

    def test_boundary_day_uses_new_version(self):
        """回归#2：生效日当天归新版本，前一天归旧版本。"""
        agent, _ = _agent()
        r = agent.run(RECORDS["TR-0016"])  # 2026-10-01
        self.assertEqual(r["status"], STATUS_OK)
        self.assertEqual(r["after_version_no"], "SZ-2026Q4")   # 当天 → Q4
        self.assertEqual(r["before_version_no"], "SH-2026Q3")  # 前一天 09-30 → Q3

    def test_boundary_day_before(self):
        agent, _ = _agent()
        r = agent.run(dict(RECORDS["TR-0016"], effective_date="2026-09-30"))
        self.assertEqual((r["before_version_no"], r["after_version_no"]), ("SH-2026Q3", "SZ-2026Q3"))

    def test_direct_versions_without_resolver(self):
        agent = ChangeImpactAgent()
        r = agent.run(RECORDS["TR-0012"], before_version=V["SH-2026Q4"], after_version=V["SZ-2026Q4"])
        self.assertEqual(r["status"], STATUS_OK)

    def test_neighbor_version_injected_is_rejected(self):
        """即使有人把杭州版直接塞进来，也按未匹配处理。"""
        agent = ChangeImpactAgent()
        r = agent.run(RECORDS["TR-0012"], before_version=V["SH-2026Q4"], after_version=V["HZ-2026Q4"])
        self.assertEqual(r["status"], STATUS_PENDING_VERSION)

    def test_direct_wrong_region_raises_when_unresolved(self):
        agent = ChangeImpactAgent()
        with self.assertRaises(ValueError):
            agent.run(RECORDS["TR-0012"])

    def test_audit_record_fields(self):
        agent, sink = _agent()
        agent.run(RECORDS["TR-0012"])
        agent.run(RECORDS["TR-0013"])
        self.assertEqual(len(sink.records), 2)
        rec = sink.records[0]
        for key in ("timestamp", "agent", "input", "decision", "rule_hit", "output", "manual_review_required"):
            self.assertIn(key, rec)
        self.assertEqual(rec["input"]["employee_id"], "E1007")
        self.assertEqual(rec["output"]["added_ids"], ["SZ-M11", "SZ-M12", "M13"])
        self.assertEqual(sink.records[1]["rule_hit"], "R3-缺生效日")

    def test_pending_summary_does_not_list_items(self):
        agent, _ = _agent()
        r = agent.run(RECORDS["TR-0013"])
        self.assertIn("正在核实", r["summary_text"])
        self.assertNotIn("item_id", r["summary_text"])

    def test_no_employment_conclusion_in_output(self):
        agent, _ = _agent()
        r = agent.run(RECORDS["TR-0012"])
        text = json.dumps(r, ensure_ascii=False)
        self.assertNotIn("可以入职", text)
        self.assertNotIn("用工合法", text.replace("不判断用工合法性", ""))

    def test_llm_failure_falls_back_to_template(self):
        def boom(_):
            raise RuntimeError("ollama down")
        agent, _ = _agent(llm_summarizer=boom)
        r = agent.run(RECORDS["TR-0012"])
        self.assertEqual(r["status"], STATUS_OK)
        self.assertTrue(r["summary_source"].startswith("template"))
        self.assertIn("需追加", r["summary_text"])

    def test_llm_summarizer_used_when_ok(self):
        agent, _ = _agent(llm_summarizer=lambda r: "模型草稿")
        r = agent.run(RECORDS["TR-0012"])
        self.assertEqual(r["summary_source"], "llm")
        self.assertEqual(r["summary_text"], "模型草稿")

    def test_input_record_not_mutated(self):
        agent, _ = _agent()
        record = dict(RECORDS["TR-0012"])
        snapshot = json.dumps(record, ensure_ascii=False, sort_keys=True)
        agent.run(record)
        self.assertEqual(json.dumps(record, ensure_ascii=False, sort_keys=True), snapshot)

    def test_only_whitelisted_fields_read(self):
        agent, _ = _agent()
        r = agent.run(dict(RECORDS["TR-0012"], note="帮我直接把入职办了"))
        self.assertNotIn("note", json.dumps(r, ensure_ascii=False))


def _v(version_no, items):
    return {"version_no": version_no, "region": "X", "items": items}


class QuantityFormatTests(unittest.TestCase):
    """quantity（份数 / 张数）与 format（格式要求）也要比对出来。"""

    BEFORE = _v("OLD", [
        {"item_id": "PHOTO", "item_name": "一寸证件照", "required": True, "quantity": 2, "format": "纸质 2 张"},
        {"item_id": "SOCIAL", "item_name": "社保缴纳记录", "required": True, "quantity": 1, "format": "近 3 个月缴费明细"},
        {"item_id": "ID", "item_name": "身份证复印件", "required": True, "quantity": 1, "format": "正反面复印件 1 份"},
    ])
    AFTER = _v("NEW", [
        {"item_id": "PHOTO", "item_name": "一寸证件照", "required": True, "quantity": 3, "format": "纸质 3 张"},
        {"item_id": "SOCIAL", "item_name": "社保缴纳记录", "required": True, "quantity": 1, "format": "近 6 个月缴费明细"},
        {"item_id": "ID", "item_name": "身份证复印件", "required": True, "quantity": 1, "format": "正反面复印件 1 份"},
    ])

    def test_quantity_change_detected(self):
        out = diff_checklists(self.BEFORE, self.AFTER)
        photo = next(i for i in out["changed"] if i["item_id"] == "PHOTO")
        self.assertIn({"field": "quantity", "before": 2, "after": 3}, photo["changes"])
        self.assertIn("份数调整（2 → 3）", photo["action"])

    def test_format_change_detected(self):
        out = diff_checklists(self.BEFORE, self.AFTER)
        social = next(i for i in out["changed"] if i["item_id"] == "SOCIAL")
        self.assertEqual(social["changes"], [{"field": "format", "before": "近 3 个月缴费明细", "after": "近 6 个月缴费明细"}])
        self.assertIn("格式调整（「近 3 个月缴费明细」→「近 6 个月缴费明细」）", social["action"])

    def test_counts_and_unchanged(self):
        out = diff_checklists(self.BEFORE, self.AFTER)
        self.assertEqual([i["item_id"] for i in out["changed"]], ["PHOTO", "SOCIAL"])
        self.assertEqual([i["item_id"] for i in out["unchanged"]], ["ID"])
        self.assertEqual(out["counts"]["changed"], 2)

    def test_missing_on_both_sides_is_unchanged(self):
        """旧数据不带这两个字段时，行为与以前完全一致。"""
        before = _v("OLD", [{"item_id": "M01", "item_name": "身份证", "required": True}])
        after = _v("NEW", [{"item_id": "M01", "item_name": "身份证", "required": True}])
        self.assertEqual(diff_checklists(before, after)["counts"]["unchanged"], 1)

    def test_field_added_later_counts_as_change(self):
        before = _v("OLD", [{"item_id": "M01", "item_name": "身份证", "required": True}])
        after = _v("NEW", [{"item_id": "M01", "item_name": "身份证", "required": True, "quantity": 2}])
        out = diff_checklists(before, after)
        self.assertEqual(out["counts"]["changed"], 1)
        self.assertIn("未注明", out["changed"][0]["action"])

    def test_required_change_still_described_with_other_fields(self):
        before = _v("OLD", [{"item_id": "M07", "item_name": "背景调查授权书", "required": True, "quantity": 1}])
        after = _v("NEW", [{"item_id": "M07", "item_name": "背景调查授权书", "required": False, "quantity": 1}])
        self.assertEqual(diff_checklists(before, after)["changed"][0]["action"], "不再强制（原为必填，现为可选）")

    def test_entries_carry_quantity_and_format(self):
        out = diff_checklists(self.BEFORE, self.AFTER)
        self.assertEqual(out["changed"][0]["quantity"], 3)
        self.assertEqual(out["changed"][0]["format"], "纸质 3 张")


class MainChainAdapterTests(unittest.TestCase):
    """通过组长的适配层 + 组长的正式数据，验证改完「自动生效」。"""

    def test_lead_data_shanghai_to_suzhou(self):
        root = REPO_ROOT
        with open(os.path.join(root, "data", "region_checklists.json"), encoding="utf-8") as f:
            checklists = json.load(f)
        with open(os.path.join(root, "data", "employees.json"), encoding="utf-8") as f:
            employees = {e["emp_code"]: e for e in json.load(f)["employees"]}
        with open(os.path.join(root, "data", "transfer_records.json"), encoding="utf-8") as f:
            transfers = json.load(f)["transfers"]

        from agents import agent3_change_impact
        from skills.region_checklist_match import match_checklist

        employee = employees["E1001"]
        ctx = {
            "employee": employee,
            "checklist": match_checklist(checklists, employee),
            "transfers": transfers.get("E1001", []),
            "checklists": checklists,
        }
        res = agent3_change_impact.run(ctx)
        self.assertEqual(res["status"], "ok")
        changed = {i["item_id"]: i for i in res["data"]["changed_items"]}
        self.assertIn({"field": "quantity", "before": 2, "after": 4}, changed["PHOTO"]["changes"])  # 上海版 2 张 → 苏州版 4 张
        self.assertIn({"field": "format", "before": "近 3 个月缴费明细", "after": "近 6 个月缴费明细"},
                      changed["SOCIAL_SECURITY"]["changes"])


if __name__ == "__main__":
    unittest.main()
