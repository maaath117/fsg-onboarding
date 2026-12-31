"""成员 D 何炎锋 · Agent 5 独立复核工具包。复算时不调用草稿生成器。"""
from __future__ import annotations

import re
from datetime import date, timedelta
from copy import deepcopy


class ReviewMismatch(ValueError):
    """仅携带预定义的内部规则码，避免将材料内容写入审计。"""


def require(ok, reason):
    if not ok:
        raise ReviewMismatch(reason)


def review_materials(result, review, employee, catalog, audit, context):
    """Apply a scoped decision on pending or absent evidence, never change source records."""
    if review is None:
        return result
    require(result["status"] == "ok" or
            (result["status"] == "unresolved" and result.get("reason") == "unreadable_items"),
            "review_unavailable")
    data = result["data"]
    require(review["employee"] == employee["emp_code"] and review["version"] == catalog["version"]
            and review["as_of"] == employee["onboarding_date"], "review_context")
    require(re.fullmatch(r"[A-Za-z0-9_-]{1,24}", review["operator"]), "operator")
    counts = review["counts"]
    editable = {r["item_id"] for r in data["items"] if r["state"] != "有" and r["required"]}
    require(isinstance(counts, dict) and counts.keys() <= editable and counts, "review_scope")
    updated = deepcopy(result)
    out = updated["data"]
    for r in out["items"]:
        if r["item_id"] not in counts:
            continue
        n = counts[r["item_id"]]
        require(type(n) is int and 0 <= n <= r["quantity"], "review_quantity")
        r.update(verified=n, state="有" if n == r["quantity"] else "缺",
                 rule="H1-人工核数", note=f"人工确认 {n} / {r['quantity']}")
    for k, state in (("missing", "缺"), ("pending", "待核")):
        out[k + "_item_ids"] = [r["item_id"] for r in out["items"] if r["state"] == state]
    out["manual_review"] = [r for r in out["manual_review"] if r["item_id"] not in counts]
    out["counts"] = dict(total=len(out["items"]), **{
        s: sum(r["state"] == s for r in out["items"]) for s in ("有", "缺", "待核")})
    if not out["pending_item_ids"]:
        updated.update(status="ok", reason=None)
    updated["evidence"] = {"original_status": result["status"], "reviewed": list(counts),
                           "manual_review_required": bool(out["pending_item_ids"])}
    audit.log("human_override", agent="human", status=updated["status"], human_override=True,
              detail={"operator": review["operator"], "field": "verified_quantity",
                      "before": {r["item_id"]: r["state"] for r in data["items"] if r["item_id"] in counts},
                      "after": counts, "reason": "顾问复核有效份数"}, **context)
    return updated


def verify_route(employee, table, lock):
    """Re-select by effective interval independently of router sorting."""
    region, ref = employee["service_region"], employee["onboarding_date"]
    versions = table["checklist_versions"]
    valid = [v for v in versions if v["region"] == region and
             date.fromisoformat(v["effective_from"]) <= date.fromisoformat(ref)]
    latest = max(v["effective_from"] for v in valid)
    winners = [v for v in valid if v["effective_from"] == latest]
    require(len(winners) == 1 and lock["reference_date"] == ref and
            all(lock[k] == winners[0][k] for k in ("region", "version", "effective_from", "items"))
            and sum(v["version"] == lock["version"] for v in versions) == 1, "lock_conflict")


def verify_notice(employee, table, lock, package, transfers, materials, impact, notice, review):
    """Recompute target set from source evidence, independently of Agent 4's filtering."""
    require(bool(employee["emp_code"]) and bool(lock["items"]), "empty_case")
    require(all(materials[k] == lock[k] for k in ("version", "region", "effective_from")), "context")
    require(not materials.get("manual_review"), "manual_review_pending")
    for result in (materials, impact):
        for key in ("employee_code", "emp_code"):
            require(result.get(key, employee["emp_code"]) == employee["emp_code"], "employee_conflict")
    require(impact["transfer_found"] is bool(transfers) and len(transfers) <= 1, "transfer_count")
    ids = [i["item_id"] for i in lock["items"]]
    if transfers:
        t, = transfers
        day = date.fromisoformat(t["effective_date"])
        require(t["confirmed"] is True and t.get("status", "confirmed") == "confirmed"
                and t.get("employee_id", employee["emp_code"]) == employee["emp_code"]
                and day <= date.fromisoformat(lock["reference_date"])
                and t["to_region"] == lock["region"] != t["from_region"]
                and impact["after_version"] == lock["version"]
                and impact["transfer_date"] == t["effective_date"], "transfer_mismatch")
        before = next(v for v in table["checklist_versions"] if v["version"] == impact["before_version"])
        prev = (day - timedelta(days=1)).isoformat()
        verify_route({"service_region": t["from_region"], "onboarding_date": prev}, table,
                     dict(before, reference_date=prev))
        old = {i["item_id"]: i for i in before["items"]}
        require(set(impact["added_item_ids"]) == set(ids) - old.keys()
                and set(impact["removed_item_ids"]) == old.keys() - set(ids), "impact_difference")
        changed = {i["item_id"] for i in lock["items"] if i["item_id"] in old and
                   any(i[k] != old[i["item_id"]][k] for k in ("name", "quantity", "required", "format"))}
        require(changed == {r["item_id"] for r in impact["changed_items"]}, "changed_rows")
    else:
        require(not any(impact[k] for k in ("removed_item_ids", "added_item_ids", "changed_items")), "spurious_change")
    rows = materials["items"]
    require(len(ids) == len(set(ids)) and [r["item_id"] for r in rows] == ids, "incomplete")
    missing = [r["item_id"] for r in rows if r["state"] == "缺"]
    require(missing == materials["missing_item_ids"] and not materials["pending_item_ids"], "inconsistent")
    submitted = package["submitted"]
    # 一次建索引，避免清单和证据逐对扫描。仅接收元数据字段。
    by_name = {}
    seen_files = set()
    for x in submitted:
        file_id = x["file"].strip()
        require(file_id and file_id not in seen_files and type(x["readable"]) is bool, "invalid_attachment")
        seen_files.add(file_id)
        by_name.setdefault(x["name"].strip(), []).append(x)
    allowed_names = {i["name"].strip() for i in lock["items"]}
    # A previously submitted variant must not be relabelled as an absence.
    require(all(x["name"].strip() in allowed_names or
                any(r["item_id"] in (review or {}).get("counts", {}) and
                    r["match"]["submitted_name"] == x["name"] for r in rows)
                for x in submitted), "unsupported_evidence")
    overrides = review["counts"] if review else {}
    expected = []
    for item, row in zip(lock["items"], rows):
        key = item["item_id"]
        require(all(row[k] == item[k] for k in ("name", "quantity", "required"))
                and row["ref"] == key and row["state"] in ("有", "缺"), "bad_row")
        quantity = item["quantity"]
        if key in overrides:
            count = overrides[key]
            require(row["verified"] == count, "wrong_count")
        else:
            same = by_name.get(item["name"].strip(), [])
            readable = [x for x in same if x["readable"] is True]
            require(not same or readable, "illegible")
            count = len(readable)
            if quantity > 1 and readable and readable[0].get("note"):
                digits = re.findall(r"(\d+)\s*张", readable[0]["note"])
                require(len(readable) == len(digits) == 1, "ambiguous_count")
                count = int(digits[0])
            require(not same or count >= quantity, "unverified_shortfall")
        require((row["state"] == "有") == (count >= quantity), "state_disagrees")
        if count < quantity and item["required"]:
            expected.append((key, item["name"], quantity - count, item["format"]))
    # Strict output schema. A free-form payload cannot smuggle a conclusion past the gate.
    require(set(notice) == {"draft_text", "title", "version", "effective_from", "region", "items", "disclaimer"}
            and all(notice[k] == lock[k] for k in ("version", "effective_from", "region"))
            and notice["title"] == ("入职材料补件告知单（草稿）" if expected else "材料核对记录（草稿）")
            and notice["disclaimer"] == "仅供服务顾问复核，未发送，不构成入职结论。", "notice_context")
    # 分开诊断重复、缺漏、误催与排序问题。用来源数据重建正文，避免生成与复核共用渲染器。
    ids = [key for key, _, _, _ in expected]
    actual = [row["item_id"] for row in notice["items"]]
    require(len(set(actual)) == len(actual), "duplicate_request")
    require(set(ids) <= set(actual), "omitted_request")
    require(set(actual) <= set(ids), "extra_request")
    require(actual == ids, "request_order")
    version = lock["version"]
    lines = [notice["title"],
             "您好！我们已按{}服务地区清单 {}（{} 生效）核对材料。".format(
                 lock["region"], version, lock["effective_from"]),
             f"请一次补齐以下 {len(ids)} 项材料。" if ids else "本次没有需要补交的材料。"]
    for index, (row, (key, name, gap, fmt)) in enumerate(zip(notice["items"], expected), 1):
        action = "请补交纸质照片 %d 张" % gap if key == "PHOTO" else f"请补交{fmt}"
        require(type(row.get("quantity")) is int and row["quantity"] == gap, "quantity_mismatch")
        require(row.get("basis_version") == version, "basis_mismatch")
        require(row == dict(item_id=key, name=name, quantity=gap, action=action,
                            basis_version=version), "notice_row")
        lines.append(f"{index}. {name}（编号 {key}，依据版本 {version}）— {action}")
    require(notice["draft_text"] == "\n".join([*lines, notice["disclaimer"]]), "draft_text_mismatch")
    return ids
