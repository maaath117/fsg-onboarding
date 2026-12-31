# 材料核对工具包（skill）

> 归属：成员 A（陆文雨 @Emily-0717）　对应 Agent：**Agent 2 材料核对**
> 类型：**确定性能力包**（规则判定，不交给模型拍板）

## 一句话

给定「已选定的清单版本」和「员工材料包元数据」，逐条输出 **有 / 缺 / 待核**，每个「缺」都挂清单条目编号 + 依据版本号。

## 输入 → 输出签名

| | 内容 |
|---|---|
| 输入 1 | `checklist_version`：`region`、`version_id`、`effective_from`、`effective_to`、`items[]`（`item_id` / `name` / `doc_type` / `required`） |
| 输入 2 | `material_pack_meta`：`employee_code`、`pack_id`、`region_declared`、`items[]`（`file_id` / `doc_type` / `pages` / `uploaded_at` / `source_template` / `readable`）——**只读元数据，不含原件** |
| 输出 | `{status, summary, items[], missing[], pending[], unrecognized_materials[], warnings[], human_review_required, audit}` |

完整字段约束见 [`agents/agent2-material-check/docs/委托契约.md`](../../agents/agent2-material-check/docs/委托契约.md)。

## 为什么必须是确定性能力（不能全交给模型）

1. **可追责**：缺件必须能指回清单条目编号，模型自由发挥就丢了这个锚点。
2. **不许猜**：认不出的材料只能标「需人工看原件」，模型倾向"看起来像就判有"。
3. **可回归**：规则改了要能跑测试对比，模型改提示词无法验收。

## 判定规则（写死在规则层）

| 情形 | 输出 |
|---|---|
| 必交项无同类型材料 | `缺`（挂条目编号） |
| 非必交项无同类型材料 | `可选未交`（不进补件单） |
| 可读 + 模板版本 = 当前清单版本 | `有` |
| 全部不可读 | `待核` → 需人工看原件 |
| 模板版本 ≠ 当前清单版本（旧地区旧表） | `待核` |
| 未标注模板版本 | `待核` |
| 词典外材料类型 | 单列 `unrecognized_materials`，相关缺项标 `low_confidence` |
| 材料包地区 ≠ 清单地区 | `blocked: region_mismatch`，**不套邻区清单** |
| 上游清单版本未定 | `blocked: upstream_checklist_not_ready`，整单停 |

## 实现与测试位置（单一实现，不复制）

- 实现：`agents/agent2-material-check/matcheck/skills/`（`pack_index.py` / `item_match.py` / `status_report.py`）
- 调用入口：`agents/agent2-material-check/matcheck/agent.py::run_material_check`
- 回归用例：`eval/agent2-material-check/`
- 测试：`cd agents/agent2-material-check && python3 -m unittest discover -s tests -v`（17 条）

## 边界

不下载原件、不做 OCR、不判用工合法性、不发通知、不改清单、不自己选清单版本（版本由 Agent 1 定，本 skill 只消费并在每条依据里写回版本号）。
