"""命令行入口：单跑一个工单，或跑整套回归用例。

用法：
  python -m matcheck.cli --case data/cases/c1_normal.json --out runs/c1.json
  python -m matcheck.cli --demo            # 跑全部用例并打印对照表
  python -m matcheck.cli --checklist data/checklists/sz_2026q4.json \
      --pack data/cases/c1_normal.json  # 手动拼两个输入（--pack 取其中 pack 段）
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from .agent import run_material_check

# 目录约定：代码在本目录，回归用例与清单样本统一放在仓库的 eval/agent2-material-check/
# （可用环境变量 MATCHECK_EVAL_DIR 覆盖；单独拷走本目录时自动回退到本目录 data/）
AGENT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO_ROOT = os.path.dirname(os.path.dirname(AGENT_DIR))
_EVAL_DIR = os.environ.get("MATCHECK_EVAL_DIR") or os.path.join(REPO_ROOT, "eval", "agent2-material-check")
DATA = _EVAL_DIR if os.path.isdir(_EVAL_DIR) else os.path.join(AGENT_DIR, "data")
RUNS = os.path.join(AGENT_DIR, "runs")

CASE_ORDER = [
    ("c1_normal.json", "正常：苏州本地入职，两份必交件没交"),
    ("c2_region_from_sh.json", "材料包还是上海标记：服务地区未确认前不核对"),
    ("c3_unreadable.json", "体检报告扫描件糊了：标待核"),
    ("c4_unknown_type.json", "包里混了词典外的材料：单列未识别"),
    ("c5_upstream_pending.json", "上游清单版本待区域确认：整单停下"),
    ("c6_template_mismatch.json", "拿上海旧表填的社保承诺书：模板版本不符"),
]


def _load(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def load_case(path: str) -> tuple[str, dict, dict]:
    """用例文件自包含：case_title + checklist（清单名或内联对象）+ pack。"""
    raw = _load(path)
    ref = raw.get("checklist")
    if isinstance(ref, str):
        checklist = _load(os.path.join(DATA, "checklists", f"{ref}.json"))
    elif isinstance(ref, dict):
        checklist = ref
    else:
        raise ValueError(f"{path} 缺少 checklist 段")
    return raw.get("case_title", os.path.basename(path)), checklist, raw.get("pack", {})


def run_case(case_path: str, out_path: str | None = None, options: dict | None = None) -> tuple[str, dict]:
    title, checklist, pack = load_case(case_path)
    result = run_material_check(checklist, pack, options)
    if out_path:
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2)
    return title, result


def print_result(title: str, result: dict) -> None:
    print(f"\n=== {title}")
    print(f"  状态：{result.get('status')}   员工：{result.get('employee_code') or '-'}")
    if result.get("status") == "blocked":
        print(f"  拦截码：{result['blocked_code']}")
        print(f"  拦下原因：{result['reason']}")
        return
    cl = result["checklist"]
    s = result["summary"]
    print(f"  清单：{cl['region']} / {cl['version_id']}（生效 {cl['effective_from']} ~ {cl['effective_to']}）")
    print(f"  条目 {s['total']}：有 {s['ok']}｜缺 {s['missing']}｜待核 {s['pending']}｜可选未交 {s['optional_missing']}")
    if result["missing"]:
        print("  缺件（每条挂清单编号）：")
        for m in result["missing"]:
            flag = "（低置信）" if m["low_confidence"] else ""
            print(f"    - {m['item_id']} {m['name']}{flag}：{m['reason']}")
    if result["pending"]:
        print("  待核：")
        for p in result["pending"]:
            print(f"    - {p['item_id']} {p['name']}：{p['reason']}")
    if result["unrecognized_materials"]:
        print("  未识别材料（需人工看原件）：")
        for u in result["unrecognized_materials"]:
            print(f"    - {u['file_id']}（类型 {u['doc_type']}）：{u['reason']}")
    for w in result["warnings"]:
        print(f"  ⚠ {w}")
    print(f"  转人工：{'是' if result['human_review_required'] else '否'}   日志步数：{len(result['audit']['steps'])}")


def demo() -> int:
    os.makedirs(RUNS, exist_ok=True)
    print("Agent 2「材料核对」· 回归演示（Case 21 跨区域入职材料一次告知）")
    print("服务地区：苏州    清单：SZ-ONB-2026Q4-v3（2026-10-01 ~ 2026-12-31）")
    for filename, fallback_title in CASE_ORDER:
        case_path = os.path.join(DATA, "cases", filename)
        if not os.path.exists(case_path):
            print(f"\n=== {fallback_title}\n  用例文件缺失：{case_path}")
            continue
        out_path = os.path.join(RUNS, filename.replace(".json", ".result.json"))
        title, result = run_case(case_path, out_path)
        print_result(title, result)
    print(f"\n结构化结果已写入 {RUNS}/")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Agent 2 材料核对：逐项核对员工材料，输出缺件与待核")
    parser.add_argument("--case", help="自包含用例文件（含 checklist 与 pack）")
    parser.add_argument("--checklist", help="Agent 1 交下来的清单版本 JSON")
    parser.add_argument("--pack", help="材料包 JSON（也可直接给用例文件，自动取 pack 段）")
    parser.add_argument("--out", help="结果 JSON 输出路径")
    parser.add_argument("--demo", action="store_true", help="跑全部回归用例")
    parser.add_argument("--region-confirmed", action="store_true", help="路由层已人工确认服务地区（地区不一致时放行但留 warning）")
    args = parser.parse_args(argv)

    if args.demo:
        return demo()

    options = {"region_confirmed_by_router": bool(args.region_confirmed)}

    if args.case:
        title, result = run_case(args.case, args.out, options)
        print_result(title, result)
        return 0 if result["status"] != "blocked" else 1

    if not args.checklist or not args.pack:
        parser.print_help()
        return 2

    checklist = _load(args.checklist)
    pack_payload = _load(args.pack)
    pack = pack_payload.get("pack", pack_payload)
    result = run_material_check(checklist, pack, options)
    if args.out:
        os.makedirs(os.path.dirname(args.out), exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2)
    print_result("手动输入", result)
    return 0 if result["status"] != "blocked" else 1


if __name__ == "__main__":
    sys.exit(main())
