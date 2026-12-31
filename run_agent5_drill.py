"""成员 D 何炎锋 · 在 Agent 4 已成功的前提下逐案注入故障，验证 Agent 5。"""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from agents import agent4_notice_draft as draft, agent5_independent_review as review
from skills.audit_logger import AuditLogger
from skills.notice_draft import render
from skills.orchestrator import DEFAULT_AGENTS, Orchestrator
from workbench import ROOT, load

# 结构化故障会同步重绘正文，避免仅靠“文本与列表不一致”就通过测试。
FAULTS = (
    ("漏掉末项", "omitted_request", lambda n: n["items"].pop()),
    ("重复第一项", "duplicate_request", lambda n: n["items"].append(deepcopy(n["items"][0]))),
    ("倒置清单顺序", "request_order", lambda n: n["items"].reverse()),
    ("误催已交证件", "extra_request", lambda n: n["items"].append(dict(n["items"][0], item_id="ID_CARD", name="身份证复印件"))),
    ("整体换成上海版", "notice_context", lambda n: n.update(version="SH-2026.1")),
    ("单项错引旧版", "basis_mismatch", lambda n: n["items"][0].update(basis_version="SZ-2025.1")),
    ("篡改缺额", "quantity_mismatch", lambda n: n["items"][0].update(quantity=9)),
    ("替换材料名", "notice_row", lambda n: n["items"][0].update(name="其他证明")),
    ("误写补交动作", "notice_row", lambda n: n["items"][0].update(action="请补交两份")),
    ("夹带越权字段", "notice_context", lambda n: n.update(decision="已录用")),
    ("删除免责声明", "notice_context", lambda n: n.update(disclaimer="")),
    ("仅正文增加承诺", "draft_text_mismatch", lambda n: n.update(draft_text=n["draft_text"] + "已办理入职。")),
)


def drill():
    cases = load(ROOT / "data", examples=True)
    findings = []
    with TemporaryDirectory() as folder:
        path = Path(folder) / "drill.jsonl"

        def execute(case, fault=None, code=None):
            def candidate(ctx):
                result = draft.run(ctx)
                if result["status"] != "ok":
                    raise ValueError("control_not_ready")
                if fault:
                    notice = result["data"]["notice"]
                    fault(notice)
                    if code != "draft_text_mismatch":
                        notice["draft_text"] = render(notice)
                return result
            audit = AuditLogger(path)
            agents = {**DEFAULT_AGENTS, draft.AGENT_NAME: candidate}
            summary = Orchestrator(audit, agents).run(**cases[case])
            events = [e for e in audit.read_all() if e["run_id"] == audit.run_id]
            if not any(e["event"] == "agent_result" and e["agent"] == draft.AGENT_NAME
                       and e["status"] == "ok" for e in events):
                raise AssertionError("故障未进入第五路，不能计作复核成功")
            return summary, summary["agent_results"][review.AGENT_NAME]

        for case, ids in (("E1007", ["RESIDENCE", "BANK_CARD"]), ("E1008", [])):
            summary, verdict = execute(case)
            if (summary["outcome"] != "notice_ready" or verdict["status"] != "ok"
                    or summary["requested_item_ids"] != ids):
                raise AssertionError(f"正常对照被误拦截 {case}")
        for label, expected, mutate in FAULTS:
            summary, verdict = execute("E1007", mutate, expected)
            if (summary["outcome"] != "notice_pending" or verdict["status"] != "unresolved"
                    or verdict["evidence"].get("rule") != expected
                    or summary["notice"] != {"title": "正在核实", "message": "正在核实"}
                    or summary["requested_item_ids"] or summary["missing_item_ids"]):
                raise AssertionError((label, verdict))
            findings.append((label, expected))
    return findings


if __name__ == "__main__":
    evidence = drill()
    print("Agent 5 独立复核 · 成员 D 何炎锋")
    for name, rule in evidence:
        print(f"已拦截  {name}  [{rule}]")
    print(f"合成演练通过，故障拦截 {len(evidence)}/{len(FAULTS)}，正常对照放行 2/2。")
