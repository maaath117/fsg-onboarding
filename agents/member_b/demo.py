# -*- coding: utf-8 -*-
"""
演示脚本（在仓库根目录执行）：跑一遍成员 B 的全部回归场景。
    python agents/member_b/demo.py            # 只用模板话术
    python agents/member_b/demo.py --llm      # 额外接本地 Ollama 生成大白话草稿（不可用时自动回退模板）
    python agents/member_b/demo.py --case TR-0012
"""
import argparse
import json
import os
import sys

sys.stdout.reconfigure(encoding="utf-8")
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, REPO_ROOT)

from agents.member_b.audit_sink import JsonlAuditSink, MemoryAuditSink  # noqa: E402
from agents.member_b.agent import ChangeImpactAgent, make_local_version_resolver  # noqa: E402


def load(name):
    with open(os.path.join(REPO_ROOT, "data", "member_b", name), encoding="utf-8") as f:
        return json.load(f)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", help="只跑某一条调动记录，例如 TR-0012")
    parser.add_argument("--llm", action="store_true", help="接入本地 Ollama 生成大白话草稿")
    parser.add_argument("--audit", help="审计记录追加写入该 JSONL 文件")
    args = parser.parse_args()

    versions = load("checklist_versions.json")["versions"]
    records = load("transfer_records.json")["transfer_records"]
    sink = JsonlAuditSink(args.audit) if args.audit else MemoryAuditSink()
    llm = None
    if args.llm:
        from llm_summary import make_ollama_summarizer
        llm = make_ollama_summarizer()

    agent = ChangeImpactAgent(version_resolver=make_local_version_resolver(versions), audit_sink=sink, llm_summarizer=llm)

    for rec in records:
        if args.case and rec["transfer_id"] != args.case:
            continue
        r = agent.run(rec)
        print("=" * 72)
        print(f"{rec['transfer_id']}  场景：{rec.get('note', '')}")
        print(f"状态：{r['status']}   是否需人工介入：{r['manual_review_required']}")
        print(f"说明：{r['message']}")
        if r["impact"]:
            print(json.dumps(r["impact"]["counts"], ensure_ascii=False))
        print("-" * 72)
        print(r["summary_text"])
        print(f"（话术来源：{r['summary_source']}）")

    if args.audit:
        print(f"\n审计记录已追加到：{os.path.abspath(args.audit)}")


if __name__ == "__main__":
    main()
