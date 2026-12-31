"""成员 D · Agent 5 的契约、隔离、决策和失效保护。"""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from agents import agent5_independent_review as review
from agents.base import envelope
from agents.contracts import AGENT_ORDER, CONTRACTS
from run_agent5_drill import drill
from skills.audit_logger import AuditLogger
from skills.orchestrator import DEFAULT_AGENTS, Orchestrator
from workbench import ROOT, load, project, replay, run, fingerprint

A5 = review.AGENT_NAME


class IndependentReviewTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "runs.jsonl"
        self.cases = load(ROOT / "data", examples=True)

    def execute(self, fn, code="E1007"):
        return Orchestrator(AuditLogger(self.path), {**DEFAULT_AGENTS, A5: fn}).run(**self.cases[code])

    def blocked(self, s):
        self.assertEqual(s["outcome"], "notice_pending")
        self.assertIn(A5, s["unresolved_agents"])
        self.assertFalse(s["requested_item_ids"])
        self.assertNotIn("items", s["notice"])
        self.assertNotIn("draft_text", s["agent_results"]["agent4_notice_draft"]["data"]["notice"])

    def test_contract_and_order(self):
        self.assertEqual(AGENT_ORDER[-1], A5)
        self.assertEqual(CONTRACTS[A5]["owner"], "成员 D")
        self.assertEqual(CONTRACTS[A5]["maintainer"], "何炎锋")
        s = run(self.cases["E1007"], self.path)
        self.assertEqual(tuple(s["agent_results"]), AGENT_ORDER)
        self.assertTrue(s["agent_results"][A5]["data"]["approved"])

    def test_fault_injection_controls_and_all_twelve_faults(self):
        self.assertEqual(len(drill()), 12)

    def test_reviewer_failure_never_releases_candidate(self):
        def broken(ctx):
            raise RuntimeError("error")
        self.blocked(self.execute(broken))

    def test_unbound_approval(self):
        for data in ({}, {"approved": True, "version": "SH-2026.1", "requested_ids": []},
                     {"approved": True, "version": "SZ-2026.1", "requested_ids": []}):
            self.blocked(self.execute(lambda _: envelope(A5, "ok", data=data)))

    def test_missing_contract(self):
        with patch.dict(CONTRACTS, {A5: {}}):
            s = self.execute(review.run)
        self.blocked(s)
        self.assertEqual(s["agent_results"][A5]["reason"], "contract_invalid")

    def test_pending_supplies_only_status(self):
        inputs = []
        def observer(ctx):
            inputs.append(ctx)
            return review.run(ctx)
        self.blocked(self.execute(observer, "E1001"))
        self.assertEqual(set(inputs[0]), {"upstream"})
        self.assertTrue(all(set(r) == {"status"} for r in inputs[0]["upstream"].values()))

    def test_audit_binds_release_to_reviewer(self):
        s = run(self.cases["E1002"], self.path)
        events = [r for r in AuditLogger(self.path).read_all() if r["agent"] == A5]
        self.assertEqual([e["event"] for e in events], ["dispatch", "agent_result", "release_check"])
        self.assertEqual(events[-1]["detail"]["requested_ids"], s["requested_item_ids"])
        self.assertNotIn("draft_text", str(events))

    def test_no_mutation(self):
        saved = []
        def observer(ctx):
            before = deepcopy(ctx)
            r = review.run(ctx)
            saved.append(ctx == before)
            return r
        self.execute(observer)
        self.assertEqual(saved, [True])

    def test_previous_receipt_rechecked(self):
        c = self.cases["E1007"]
        result = project(run(c, self.path))
        legacy = dict(result, steps=[dict(status=s["status"], reason=s["reason"]) for s in result["steps"][:4]])
        receipt = dict(code="E1007", version="SZ-2026.1", source=fingerprint(c), counts={}, result=legacy)
        self.assertEqual(replay(self.cases, receipt, self.path)["outcome"], "notice_ready")
        legacy["draft"] += "unexpected"
        with self.assertRaises(ValueError):
            replay(self.cases, receipt, self.path)
