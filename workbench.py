"""Compile synthetic reviewer choices offline or replay a downloaded decision receipt."""
from __future__ import annotations

import argparse
from copy import deepcopy
from hashlib import sha256
from itertools import product
import json
from math import prod
from pathlib import Path
from tempfile import TemporaryDirectory

from skills.audit_logger import AuditLogger
from agents.agent5_independent_review import AGENT_NAME, OWNER
from skills.orchestrator import Orchestrator

ROOT = Path(__file__).resolve().parent


def load(data, examples=False):
    def read(name):
        return json.loads((data / (name + ".json")).read_text(encoding="utf-8"))
    employees = read("employees")["employees"]
    packages = read("material_packages")["packages"]
    transfers = read("transfer_records")["transfers"]
    table = read("region_checklists")
    if examples:
        emp = {e["emp_code"]: e for e in employees}
        for key, base in (("E1007", "E1001"), ("E1008", "E1002"), ("E1009", "E1001")):
            employees.append(dict(emp[base], emp_code=key, note="扩展演练"))
            packages[key] = deepcopy(packages[base])
            transfers[key] = deepcopy(transfers.get(base, []))
            if base == "E1001":
                packages[key]["submitted"][2]["note"] = "4 张"
                packages[key]["submitted"][3]["readable"] = True
            for i, entry in enumerate(packages[key]["submitted"]):
                entry["file"] = f"{key}_{i+1}.pdf"
        packages["E1008"]["submitted"].append(dict(file="E1008_5.pdf", name="社保缴纳记录", readable=True))
        transfers["E1009"][0]["confirmed"] = False
    cases = {}
    for e in employees:
        code = e["emp_code"]
        if not code or code in cases:
            raise ValueError("员工代号为空或重复")
        cases[code] = dict(employee=e, material_package=packages.get(code, {}),
                           transfer_records=transfers.get(code, []), checklists=table)
    return cases


def fingerprint(case):
    return sha256(json.dumps(case, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def run(case, log, version=None, counts=None):
    e = case["employee"]
    review = dict(operator="DESK-01", employee=e["emp_code"], as_of=e["onboarding_date"],
                  version=version, counts=counts) if counts else None
    return Orchestrator(AuditLogger(log)).run(**case, review=review)


def project(s):
    ready = s["outcome"] == "notice_ready"
    return dict(status=s["outcome"], draft=s["notice"]["draft_text"] if ready else None,
                ids=s["requested_item_ids"],
                steps=[dict(agent=name, status=r["status"], reason=r["reason"],
                            **({"owner": OWNER, "rule": r.get("evidence", {}).get("rule")}
                               if name == AGENT_NAME else {}))
                       for name, r in s["agent_results"].items()])


def compile_case(case, log):
    first = run(case, log)
    a = first["agent_results"]
    lock = a["agent1_region_match"]["data"]
    rows = a.get("agent2_material_check", {}).get("data", {}).get("items", [])
    impact = a.get("agent3_change_impact", {}).get("data", {})
    controls = {}
    for row in rows:
        if row["required"] and row["state"] != "有":
            qty = row["quantity"]
            if qty > 30:
                raise ValueError("离线演练的单项数量上限为 30")
            controls[row["item_id"]] = [-1] + (list(range(qty + 1)) if row["state"] == "待核" else [qty])
    if prod(map(len, controls.values())) > 2048:
        raise ValueError("单案超过 2048 个组合，请缩小教学样本或直接调用 Orchestrator")
    states = {}
    for values in product(*controls.values()):
        counts = {k: n for k, n in zip(controls, values) if n != -1}
        summary = run(case, log, lock["version"], counts) if counts else first
        states[",".join(map(str, values))] = project(summary)
    e = case["employee"]
    return dict(code=e["emp_code"], region=e["service_region"], hq=e["client_hq_region"],
                day=e["onboarding_date"], origin=case["transfer_records"][0].get("from_region") if case["transfer_records"] else None,
                version=lock["version"], effective=lock.get("effective_from"), rows=rows,
                impact=impact, controls=controls, states=states, source=fingerprint(case))


def build(cases, out):
    with TemporaryDirectory() as tmp:
        entries = [compile_case(c, Path(tmp) / "runs.jsonl") for c in cases.values()]
    root = ROOT / "desk"
    payload = dict(cases=entries, versions=next(iter(cases.values()))["checklists"]["checklist_versions"])
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    html = (root / "index.html").read_text(encoding="utf-8")
    html = html.replace("/*STYLE*/", (root / "style.css").read_text(encoding="utf-8"))
    html = html.replace("/*APP*/", (root / "app.js").read_text(encoding="utf-8"))
    out.write_text(html.replace("/*DATA*/", text), encoding="utf-8")
    print(f"{len(entries)} 个案例，{sum(len(x['states']) for x in entries)} 个预计算状态 → {out}")


def replay(cases, receipt, log):
    case = cases[receipt["code"]]
    if receipt["source"] != fingerprint(case):
        raise ValueError("数据快照已变化，请重新核对")
    first = run(case, log)
    if receipt["version"] != first["checklist_version"] or not isinstance(receipt["counts"], dict):
        raise ValueError("版本或数量格式不匹配")
    result = run(case, log, receipt["version"], receipt["counts"])
    actual = project(result)
    saved = receipt["result"]
    # 旧回执只有前四路的状态。先跑完五路，再对比旧格式所有字段和完整正文。
    if isinstance(saved, dict) and saved.get("steps") and "agent" not in saved["steps"][0]:
        actual = dict(actual, steps=[dict(status=r["status"], reason=r["reason"])
                                     for r in actual["steps"][:4]])
    if (actual != saved or
            any(r["reason"] == "invalid_review" for r in result["agent_results"].values())):
        raise ValueError("重新计算结果与回执不一致")
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data", type=Path, help="自定义教学数据目录，不追加扩展样例")
    p.add_argument("--out", type=Path, default=ROOT / "一次告知工作台.html")
    p.add_argument("--replay", type=Path)
    args = p.parse_args()
    cases = load(args.data or ROOT / "data", examples=not args.data)
    if args.replay:
        r = replay(cases, json.loads(args.replay.read_text(encoding="utf-8")), ROOT / "logs/replay.jsonl")
        print("重算一致", r["employee_code"], r["outcome"], project(r)["draft"] or "正在核实")
    else:
        build(cases, args.out)


if __name__ == "__main__":
    main()
