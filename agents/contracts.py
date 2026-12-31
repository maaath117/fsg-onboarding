"""五路委托契约（六字段齐全）—— 组长定的"派活说明书"

每个 agent 一份契约，必须写全六项，少一项委托契约校验器就不放行：
    goal               目标：让他干什么
    context            上下文：给他多少信息、用哪些输入
    permissions        权限：能读什么、能写什么、绝不能碰什么
    expected_output    预期输出：产出的格式与关键字段
    completion_criteria 完成标准：怎么算干完、怎么验收
    failure_behavior   失败行为：干不了的时候怎么办（不许硬猜）

契约与 docs/01-开题与分工.md、docs/03-接口与数据约定.md 保持同步。
"""
from __future__ import annotations

from typing import Any

AGENT_ORDER: tuple[str, ...] = (
    "agent1_region_match",
    "agent2_material_check",
    "agent3_change_impact",
    "agent4_notice_draft",
    "agent5_independent_review",
)

CONTRACTS: dict[str, dict[str, Any]] = {
    "agent1_region_match": {
        "owner": "组长",
        "goal": "按员工的服务地区和入职日期，从地区清单版本表中找出唯一适用的清单版本；找不到就转人工，不猜。",
        "context": (
            "输入 ctx = {employee, checklists}。"
            "employee 含 emp_code / service_region / onboarding_date / client_hq_region（总部仅作对照，不参与判断）；"
            "checklists 为 data/region_checklists.json 全表。"
        ),
        "permissions": [
            "只读：员工档案",
            "只读：地区清单版本表",
            "可写：版本标记与命中依据（版本号、生效日、候选版本）",
            "禁止：修改清单、套用非服务地区的版本、给出任何入职结论",
        ],
        "expected_output": {
            "status": "ok | unresolved",
            "data": {
                "region": "服务地区",
                "reference_date": "选版本用的参考日期（入职日期）",
                "version": "命中的版本号，如 SZ-2026.1；unresolved 时为 null",
                "effective_from": "该版本生效日",
                "items": "该版本的材料条目列表",
            },
            "reason": "unresolved 时的原因码",
            "evidence": "命中规则与被考虑过的候选版本",
        },
        "completion_criteria": "版本号、服务地区、生效日三者一致；同一输入结果唯一且可复算；evidence 能说明为什么是这一版。",
        "failure_behavior": (
            "服务地区为空 / 日期非法 / 该地区无版本 / 日期早于该地区首版 → "
            "status=unresolved，message=「待区域确认」，绝不套用邻区或总部清单，也不进入下游。"
        ),
    },
    "agent2_material_check": {
        "owner": "成员 A",
        "goal": "对照已锁定的清单版本，逐项检查员工已交材料，给出 有 / 缺 / 待核 三态。",
        "context": (
            "输入 ctx = {employee, checklist, material_package}。"
            "checklist 为 Agent 1 的 data（含 version / effective_from / items）；"
            "material_package 为该员工的已交材料元数据（submitted 列表）。"
        ),
        "permissions": [
            "只读：材料包元数据（文件名、材料名、readable、备注）",
            "可写：每项材料状态与对应条目编号",
            "禁止：下载/打开原件、改动清单、判断材料是否合规以外的结论",
        ],
        "expected_output": {
            "status": "ok | unresolved",
            "data": {
                "version": "本次核对依据的清单版本号",
                "items": "逐项列表：item_id / name / state(有|缺|待核) / ref(清单条目编号) / note",
                "missing_item_ids": "缺项 item_id 列表",
                "pending_item_ids": "待核 item_id 列表",
                "manual_review": "需人工看原件的材料说明",
            },
        },
        "completion_criteria": "每个清单条目都有确定状态；缺项能定位到 item_id；三态无遗漏、无自造条目。",
        "failure_behavior": (
            "材料项无法识别/影像不可辨认 → 该项标「待核（需人工看原件）」，不得判「有」；"
            "存在待核项时整路 status=unresolved，交调度器决定降级。"
        ),
    },
    "agent3_change_impact": {
        "owner": "成员 B",
        "goal": "检查员工调动记录，对照调动前后两版清单，判断需要追加或取消哪些材料。",
        "context": (
            "输入 ctx = {employee, checklist, transfers, checklists}。"
            "checklist 为 Agent 1 为本次服务地区锁定的版本；transfers 为该员工调动记录列表；"
            "checklists 为地区清单版本表（用于找调动前地区的版本做差）。"
        ),
        "permissions": [
            "只读：调动记录",
            "只读：地区清单版本表（新旧两版条目）",
            "可写：变更影响项（追加 / 取消 / 字段变更）",
            "禁止：修改调动记录、直接改材料清单、判断员工去留或合法性",
        ],
        "expected_output": {
            "status": "ok | unresolved",
            "data": {
                "transfer_found": "是否存在有效调动记录（bool）",
                "added_item_ids": "调动后新增需补的材料 item_id",
                "removed_item_ids": "调动后不再需要的材料 item_id",
                "changed_items": "同一 item_id 的数量/格式/名称变化",
                "diff_notes": "差异说明",
            },
        },
        "completion_criteria": "调动前后差异逐条列清；每个差异能指到具体 item_id；同 item_id 才比字段变化。",
        "failure_behavior": (
            "调动记录缺生效日 / 未确认 / 关键字段不全 → status=unresolved，标「先核实调动生效日」，不自行推断差异。"
        ),
    },
    "agent4_notice_draft": {
        "owner": "成员 C",
        "goal": "把缺项与依据合成一张给员工的大白话补件单草稿；任一路未决时只出「正在核实」。",
        "context": (
            "输入 ctx = {employee, checklist, upstream}。"
            "upstream 含前三路完整结果（agent1/agent2/agent3，每路带 status）。"
        ),
        "permissions": [
            "只读：前三路结果与清单版本信息",
            "可写：告知草稿（仅草稿）",
            "禁止：发送消息/短信/邮件、替员工预约、给出入职或资格结论",
        ],
        "expected_output": {
            "status": "ok | unresolved",
            "data": {
                "notice": {
                    "title": "标题（补件告知草稿 / 正在核实）",
                    "version": "依据的清单版本号",
                    "effective_from": "该版本生效日",
                    "items": "逐条缺项：item_id / 材料名 / 怎么补 / 依据版本号",
                    "disclaimer": "本告知为草稿，须服务顾问确认后发出",
                },
                "pending_agents": "未决的环节（unresolved 时）",
            },
        },
        "completion_criteria": "一次列齐全部缺项；每条注明依据版本号；不含任何越权承诺；未决时绝不会拼出「看似完整」的清单。",
        "failure_behavior": (
            "前三路任一 status != ok → status=unresolved，只输出「正在核实」话术（说明哪些环节还在核实），绝不列缺项清单。"
        ),
    },
    "agent5_independent_review": {
        "owner": "成员 D",
        "maintainer": "何炎锋",
        "goal": "独立复算应催材料，拦截错版、漏项、误催、差额错误和正文不一致。",
        "context": "只读 employee、checklists、material_package、transfers、review 与前四路 upstream。",
        "permissions": [
            "只读清单、材料元数据、调动记录、顾问核数和候选草稿",
            "只写内部复核判定、依据版本、条目编号和规则码",
            "禁止读取原件、修改上游结果、对外发送或作入职结论",
        ],
        "expected_output": {
            "status": "ok | unresolved | error",
            "data": {"approved": "是否允许顾问预览", "version": "依据版本", "requested_ids": "复算的必交缺项"},
            "evidence": "规则码与核验条目数，不携带正文或原件",
        },
        "completion_criteria": "四路均已决，地区版本、材料覆盖、调动差异、数量及正文全部一致。",
        "failure_behavior": "未决、异常、契约缺失或复核失败均禁止出稿，员工侧仅显示正在核实。",
    },
}
