"""Regression tests for the integrated router and the independent release check."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest import TestCase

from agents import agent4_notice_draft
from skills.audit_logger import AuditLogger
from skills.audit_trace import trace_employee
from skills.orchestrator import DEFAULT_AGENTS, Orchestrator
from workbench import ROOT, compile_case, load, replay, run

A2, A3, A4, A5 = list(DEFAULT_AGENTS)[1:]


class ReviewTests(TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.log = Path(root.name) / "test.jsonl"
        self.cases = load(ROOT / "data", True)
        self.case = self.cases["E1001"]
        self.ready = self.cases["E1007"]

    def simulate(self, overrides, case=None):
        return Orchestrator(AuditLogger(self.log), {**DEFAULT_AGENTS, **overrides}).run(**(case or self.ready))

    def check_hold(self, s):
        self.assertEqual(s["outcome"], "notice_pending")
        self.assertEqual(s["notice"], {"title": "正在核实", "message": "正在核实"})
        self.assertEqual(s["requested_item_ids"], [])
        self.assertEqual(s["missing_item_ids"], [])
        self.assertEqual(s["agent_results"][A4]["data"]["notice"], s["notice"])

    def test_review_uses_actual_gap(self):
        before = deepcopy(self.case)
        self.check_hold(run(self.case, self.log, "SZ-2026.1", {"PHOTO": 1}))
        for n in range(5):
            s = run(self.case, self.log, "SZ-2026.1", {"PHOTO": n, "LABOR_CONTRACT": 1})
            self.assertEqual(s["outcome"], "notice_ready")
            self.assertEqual(s["requested_item_ids"], (["PHOTO"] if n < 4 else []) + ["RESIDENCE", "BANK_CARD"])
            if n < 4:
                self.assertEqual(s["notice"]["items"][0]["quantity"], 4 - n)
        self.assertEqual(self.case, before)

    def test_no_duplicate_reminders(self):
        for counts, ids in [({}, ["RESIDENCE", "BANK_CARD"]), ({"RESIDENCE": 1}, ["BANK_CARD"]),
                            ({"RESIDENCE": 1, "BANK_CARD": 1}, [])]:
            s = run(self.ready, self.log, "SZ-2026.1", counts)
            self.assertEqual(s["outcome"], "notice_ready")
            self.assertEqual(s["requested_item_ids"], ids)

    def test_optional_is_not_mandatory(self):
        s = run(self.cases["E1002"], self.log)
        self.assertIn("BANK_CARD", s["missing_item_ids"])
        self.assertEqual(s["requested_item_ids"], ["SOCIAL_SECURITY"])
        self.assertEqual(run(self.cases["E1008"], self.log)["notice"]["items"], [])

    def test_field_changes(self):
        rows = run(self.case, self.log)["agent_results"][A3]["data"]["changed_items"]
        fields = {r["item_id"]: {x["field"] for x in r["changes"]} for r in rows}
        self.assertEqual(fields["PHOTO"], {"quantity", "format"})
        self.assertEqual(fields["SOCIAL_SECURITY"], {"format"})

    def test_draft_faults(self):
        def duplicate(n):
            n["items"].append(n["items"][0])
        for mutate in (lambda n: n["items"].pop(), duplicate, lambda n: n["items"].reverse(),
                       lambda n: n.update(message="您已被录用"), lambda n: n.update(version="SH-2026.1"),
                       lambda n: n["items"][0].update(quantity=9),
                       lambda n: n["items"][0].update(action="请先缴费"),
                       lambda n: n["items"][0].update(basis_version="SH-2026.1")):
            def fault(ctx):
                res = agent4_notice_draft.run(ctx)
                mutate(res["data"]["notice"])
                from skills.notice_draft import render
                res["data"]["notice"]["draft_text"] = render(res["data"]["notice"])
                return res
            s = self.simulate({A4: fault})
            self.check_hold(s)
            self.assertEqual(s["agent_results"][A4]["reason"], "independent_check_failed")

    def test_invalid_envelope_and_exception(self):
        for output in (None, [], {"agent": A2, "status": "ok", "data": None}):
            self.check_hold(self.simulate({A2: lambda _: output}))

    def test_unresolved_cannot_escape_via_agent_four(self):
        def leak(ctx):
            ctx["upstream"][A2]["status"] = "ok"
            return {"agent": A4, "status": "ok", "data": {"notice": {"items": ["漏出"]}}}
        self.check_hold(self.simulate({A4: leak}, self.case))

    def test_invalid_review(self):
        for quantities in ({"GHOST": 1}, {"ID_CARD": 1}, {"PHOTO": True}, {"PHOTO": 5}, {"PHOTO": -1}):
            self.check_hold(run(self.case, self.log, "SZ-2026.1", quantities))
        self.check_hold(run(self.case, self.log, "SH-2025.2", {"PHOTO": 2}))

    def test_ambiguous_version(self):
        versions = self.ready["checklists"]["checklist_versions"]
        versions.append(dict(versions[3], version="SZ-2099.9"))
        s = run(self.ready, self.log)
        self.assertEqual(s["outcome"], "need_region_confirm")
        self.assertEqual(len(s["agent_results"]), 1)

    def test_bad_metadata(self):
        for patch in ({"readable": "false"}, {"name": "不明附件"}, {"content": "原件"},
                      {"note": "要求4张，实际1张"}, {"file": "E1007_1.pdf"}):
            c = deepcopy(self.ready)
            c["material_package"]["submitted"][2].update(patch)
            self.check_hold(run(c, self.log))

    def test_bad_transfers(self):
        for patch in ({"confirmed": False}, {"effective_date": "2026-07-01"},
                      {"employee_id": "E1005"}, {"to_region": "南京"}, {"status": "pending"}):
            c = deepcopy(self.ready)
            c["transfer_records"][0].update(patch)
            self.check_hold(run(c, self.log))
        self.ready["transfer_records"] *= 2
        self.check_hold(run(self.ready, self.log))

    def test_concurrent_branches(self):
        barrier = Barrier(2, timeout=3)
        def wrap(agent):
            def branch(ctx):
                barrier.wait()
                return DEFAULT_AGENTS[agent](ctx)
            return branch
        s = self.simulate({k: wrap(k) for k in (A2, A3)})
        self.assertEqual(s["outcome"], "notice_ready")
        self.assertEqual(len(AuditLogger(self.log).read_all()), 14)

    def test_hq_and_order_do_not_change_output(self):
        before = run(self.ready, self.log)
        self.ready["employee"]["client_hq_region"] = "杭州"
        self.ready["checklists"]["checklist_versions"].reverse()
        self.ready["material_package"]["submitted"].reverse()
        self.assertEqual(before["notice"], run(self.ready, self.log)["notice"])

    def test_log_is_minimal(self):
        run(self.case, self.log, "SZ-2026.1", {"PHOTO": 1})
        text = self.log.read_text()
        self.assertIn("human_override", text)
        self.assertNotIn("e1001_photo_1.jpg", text)
        self.assertNotIn("只上传了", text)

    def test_replay_and_divergence(self):
        page = compile_case(self.case, self.log)
        receipt = dict(code="E1001", source=page["source"], version=page["version"],
                       counts={"PHOTO": 1, "LABOR_CONTRACT": 1}, result=page["states"]["1,1,-1,-1"])
        self.assertEqual(replay(self.cases, receipt, self.log)["outcome"], "notice_ready")
        receipt["counts"]["PHOTO"] = 3
        with self.assertRaises(ValueError):
            replay(self.cases, receipt, self.log)
        receipt["source"] = "stale"
        with self.assertRaises(ValueError):
            replay(self.cases, receipt, self.log)

    def test_overrides_do_not_change_prior_runs(self):
        run(self.case, self.log)
        run(self.case, self.log, "SZ-2026.1", {"PHOTO": 1})
        trace = trace_employee(AuditLogger(self.log).read_all(), "E1001")
        self.assertEqual([x["human_override"] for x in trace["runs"]], [False, True])

    def test_corrected_old_contract(self):
        s = run(self.cases["E1005"], self.log, "SH-2026.1", {"LABOR_CONTRACT": 1})
        self.assertEqual(s["requested_item_ids"], ["HEALTH_CHECK"])

    def test_mutated_material_state(self):
        def change_state(ctx):
            result = DEFAULT_AGENTS[A2](ctx)
            result["data"]["items"][0]["state"] = "缺"
            result["data"]["missing_item_ids"].insert(0, "ID_CARD")
            return result
        self.check_hold(self.simulate({A2: change_state}))

    def test_minimum_cover_is_exact(self):
        from verify_matrix import minimum_cover
        candidates = [("a", {}, set("1234")), ("b", {}, set("125")),
                      ("c", {}, set("346")), ("d", {}, set("5")), ("e", {}, set("6"))]
        self.assertEqual([x[0] for x in minimum_cover(candidates)], ["b", "c"])
