"""地区清单匹配工具包（Agent 1 的专属确定性 Skill · 组长负责）

规则写死在代码里，不交给模型猜：
1. 只看 employee["service_region"]（员工服务地区），绝不看 client_hq_region（客户总部）。
2. 参考日期取 employee["onboarding_date"]（入职日期）；同一地区内按 effective_from 升序，
   取「生效日 <= 参考日期」的最新一版（生效日当天即算新版）。
3. 找不到就报找不到：地区无版本 / 日期早于该地区首版 / 日期非法 →
   status="unresolved"，message 固定为「待区域确认」，绝不套用邻区或总部地区清单。
"""
from __future__ import annotations

from datetime import date
from typing import Any

UNRESOLVED_MESSAGE = "待区域确认"


def _parse_iso_date(value: Any) -> date | None:
    """把 'YYYY-MM-DD' 解析成 date；非法或缺失返回 None。"""
    if not isinstance(value, str):
        return None
    try:
        d = date.fromisoformat(value)
        return d if value == d.isoformat() else None
    except ValueError:
        return None


def _unresolved(
    *,
    region: str | None,
    reference_date: Any,
    reason: str,
    evidence: dict[str, Any],
) -> dict[str, Any]:
    return {
        "status": "unresolved",
        "region": region,
        "reference_date": reference_date,
        "version": None,
        "effective_from": None,
        "items": [],
        "reason": reason,
        "message": UNRESOLVED_MESSAGE,
        "evidence": evidence,
    }


def match_checklist(checklists: dict[str, Any], employee: dict[str, Any]) -> dict[str, Any]:
    """按「服务地区 + 入职日期」选出唯一适用的清单版本。

    参数:
        checklists: data/region_checklists.json 的完整内容（含 checklist_versions）
        employee:   一条员工档案（至少含 emp_code / service_region / onboarding_date）

    返回:
        ok:        {"status":"ok", "region", "reference_date", "version", "effective_from",
                    "release_note", "items", "evidence"}
        unresolved:{"status":"unresolved", "version": None, "items": [],
                    "reason", "message":"待区域确认", "evidence", ...}
    """
    region = employee.get("service_region")
    reference_raw = employee.get("onboarding_date")
    evidence: dict[str, Any] = {
        "rule": "service_region + onboarding_date>=effective_from -> 取最新一版",
        # 总部所在地只用于事后对照，不参与任何判断
        "ignored_client_hq_region": employee.get("client_hq_region"),
    }

    if not region:
        return _unresolved(
            region=None,
            reference_date=reference_raw,
            reason="missing_service_region",
            evidence=evidence,
        )

    reference = _parse_iso_date(reference_raw)
    if reference is None:
        return _unresolved(
            region=region,
            reference_date=reference_raw,
            reason="invalid_onboarding_date",
            evidence=evidence,
        )

    all_versions = checklists.get("checklist_versions", [])
    region_versions = [v for v in all_versions if v.get("region") == region]

    parsed: list[tuple[date, dict[str, Any]]] = []
    for version in region_versions:
        effective = _parse_iso_date(version.get("effective_from"))
        if effective is None:
            # 同区存在脏日期时无法证明哪版最新
            evidence.setdefault("invalid_effective_from", []).append(version.get("version"))
            continue
        parsed.append((effective, version))

    if evidence.get("invalid_effective_from"):
        return _unresolved(region=region, reference_date=reference_raw,
                           reason="invalid_effective_from", evidence=evidence)
    if not parsed:
        evidence["available_regions"] = sorted({v.get("region") for v in all_versions if v.get("region")})
        return _unresolved(
            region=region,
            reference_date=reference.isoformat(),
            reason="region_not_in_checklist_table",
            evidence=evidence,
        )

    parsed.sort(key=lambda pair: (pair[0], str(pair[1].get("version", ""))))
    evidence["candidates"] = [v.get("version") for _, v in parsed]

    eligible = [(eff, v) for eff, v in parsed if eff <= reference]
    if not eligible:
        evidence["earliest_effective_from"] = parsed[0][0].isoformat()
        return _unresolved(
            region=region,
            reference_date=reference.isoformat(),
            reason="before_first_version",
            evidence=evidence,
        )

    start, chosen = eligible[-1]
    if (not chosen.get("version") or sum(d == start for d, _ in eligible) != 1
            or sum(v.get("version") == chosen["version"] for v in all_versions) != 1):
        return _unresolved(region=region, reference_date=reference_raw,
                           reason="ambiguous_version", evidence=evidence)
    return {
        "status": "ok",
        "region": region,
        "reference_date": reference.isoformat(),
        "version": chosen.get("version"),
        "effective_from": chosen.get("effective_from"),
        "release_note": chosen.get("release_note", ""),
        "items": chosen.get("items", []),
        "evidence": {
            **evidence,
            "matched_by": (
                f"region={region}, effective_from={chosen.get('effective_from')} "
                f"<= onboarding_date={reference.isoformat()}"
            ),
            "eligible_versions": [v.get("version") for _, v in eligible],
        },
    }
