"""Exhaustive finite-state checks and exact minimum demo selection. No external inputs."""
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

from workbench import ROOT, compile_case, load, run


def demand(condition, witness):
    if not condition:
        raise AssertionError(witness)


def subsets(table, path):
    """Independent oracle: full names, exact quantities, no ambiguous input."""
    results = []
    for policy in table["checklist_versions"]:
        items = policy["items"]
        checked = 0
        for bits in product([False, True], repeat=len(items)):
            case = dict(employee=dict(emp_code="TEST", service_region=policy["region"],
                                      onboarding_date=policy["effective_from"], client_hq_region="异地总部"),
                        transfer_records=[], checklists=table, material_package={"submitted": [
                            dict(file=i["item_id"] + ".pdf", name=i["name"], readable=True,
                                 note=str(i["quantity"]) + " 张" if i["quantity"] > 1 else "")
                            for i, present in zip(items, bits) if present]})
            expected = [i["item_id"] for i, present in zip(items, bits) if not present and i["required"]]
            s = run(case, path)
            demand(s["outcome"] == "notice_ready" and s["checklist_version"] == policy["version"]
                   and s["requested_item_ids"] == expected
                   and all(r["basis_version"] == policy["version"] for r in s["notice"]["items"]),
                   (policy["version"], bits, expected, s))
            checked += 1
        results.append((policy["version"], checked))
    return results


def minimum_cover(candidates):
    """0/1 DP. Keep the shortest then least-click solution for each achieved risk mask."""
    features = sorted(set().union(*(r[2] for r in candidates)))
    masks = [sum(1 << features.index(f) for f in sub) for _, _, sub in candidates]
    best = {0: (0, 0, ())}
    for i, mask in enumerate(masks):
        for seen, (size, edits, path) in list(best.items()):
            plan = (size + 1, edits + len(candidates[i][1]), path + (i,))
            if seen | mask not in best or plan < best[seen | mask]:
                best[seen | mask] = plan
    return [candidates[i] for i in best[(1 << len(features)) - 1][2]]


def inspect_case(case, path):
    entry = compile_case(case, path)
    rows = entry["rows"]
    for key, result in entry["states"].items():
        counts = {k: int(n) for k, n in zip(entry["controls"], key.split(",")) if n != "-1"}
        features = set()
        outcome = result["status"]
        unresolved = [r for r in rows if r["state"] == "待核" and r["item_id"] not in counts]
        code = entry["code"]
        if code in ("E1003", "E1004", "E1006"):
            demand(outcome == "need_region_confirm" and len(result["steps"]) == 1, (code, key))
            features.add("地区未覆盖" if code == "E1003" else "早于首版")
        elif unresolved or code == "E1009":
            demand(outcome == "notice_pending", (code, key))
            if code == "E1009":
                features.add("调动未确认")
            if unresolved:
                features.add("未决拦截")
                features.update(r["rule"].split("-")[1] for r in unresolved)
        else:
            target = [r["item_id"] for r in rows if r["required"] and r["state"] != "有"
                      and counts.get(r["item_id"], 0) < r["quantity"]]
            demand(outcome == "notice_ready" and result["ids"] == target, (code, key))
            if not target:
                features.add("必交齐备")
            if any(not r["required"] and r["state"] == "缺" for r in rows):
                features.add("选交不催")
            if code == "E1001" and 0 < counts.get("PHOTO", 0) < 4:
                gap = 4 - counts["PHOTO"]
                demand(f"照片 {gap} 张" in result["draft"], (code, key))
                features.add("按差额补照片")
            if len(target) > 1:
                features.add("一次列齐")
            if entry["origin"]:
                features.add("跨区出稿")
            if counts.get("RESIDENCE") == 1:
                features.add("已补不再催")
        if entry["effective"] == entry["day"]:
            features.add("生效日切版")
        if outcome != "notice_ready":
            demand(result["draft"] is None and not result["ids"], (code, key))
        yield code, counts, features


def main():
    cases = load(ROOT / "data", True)
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "events.jsonl"
        rows = subsets(cases["E1001"]["checklists"], path)
        states = [r for case in cases.values() for r in inspect_case(case, path)]
    selected = minimum_cover(states)
    print("# 合成回归矩阵与最短演示路径\n")
    print("运行 `python3 verify_matrix.py` 可重算。所有样本均为教学合成数据。\n")
    print("## 清单子集核验\n\n| 版本 | 通过组合 |\n| --- | ---: |")
    for version, n in rows:
        print(f"| {version} | {n} |")
    print(f"\n共 {sum(n for _, n in rows)} 种。逐项枚举足量可读和未提交两种输入，"
          "逐案核对生效日版本、必交缺项顺序和逐条依据。未穷举自由文本、模糊程度或真实业务异常。")
    print(f"\n## 在 {len(states)} 个复核状态中选出 {len(selected)} 个演示状态\n")
    print("覆盖目标来自下表中出现的全部标签。按状态数最少、人工设置最少的顺序求解。"
          "每行从初核独立开始，未列出的项目保留初核结果。\n")
    print("| 案例 | 操作 | 可观察行为 |\n| --- | --- | --- |")
    for code, counts, features in selected:
        print("|", code, "|", "、".join(f"{k} = {v}" for k, v in counts.items()) or "初核",
              "|", "、".join(sorted(features)), "|")
    print("\n用位掩码表示已覆盖标签，每增加一个候选状态，分别考虑选或不选，"
          "对相同覆盖集合只保留代价最小的路径。最优性仅针对当前标签、候选和上述代价定义。")


if __name__ == "__main__":
    main()
