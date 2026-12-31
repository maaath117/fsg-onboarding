# 成员 A · Agent 2 材料核对

> 负责人：陆文雨 [@Emily-0717](https://github.com/Emily-0717)
> 委托契约：`agents/contracts.py → CONTRACTS["agent2_material_check"]`
> 接口约定：`docs/03-接口与数据约定.md#agent2_material_check`

一句话：对照 Agent 1 锁定的清单版本，逐项检查员工已交材料，给出 **有 / 缺 / 待核**；每个「缺」都能定位到清单条目编号，拿不准就落「待核·需人工看原件」。

## 文件分层

```
agents/agent2_material_check.py   入口 + 统一信封（调度器只认这个文件）
agents/member_a/agent.py          内核：契约校验 → 权限门禁 → 调 skill → 结论
agents/member_a/models.py         输入契约：缺字段报错、夹带原件内容直接拒收
agents/member_a/guard.py          权限门禁：只读元数据白名单；读原件/发通知 → PermissionDenied + 留痕
agents/member_a/tests/            本内核与 skill 的自带用例（24 条）
skills/material_check.py         材料核对工具包：R1~R6 规则表，纯函数
eval/test_agent2_material_check.py 主链路回归用例（22 条）
```

> 目录名不能带连字符，否则 `import` 不了——所以内核放在 `agents/member_a/`（与成员 B 的 `agents/member_b/` 一致），带连字符的旧目录已废弃。

## 判定规则（写在规则层，模型不参与）

| 规则 | 情形 | 结论 |
|---|---|---|
| R1 | 同名条目 + 影像可读 + 张数够 | 有 |
| R2 | 同名条目 + 影像不可读 | 待核（需人工看原件） |
| R3 | 张数不足（清单要求 > 已交） | 待核（需人工看原件确认） |
| R4 | 名称/版本对不上（同名不同后缀） | 待核（如旧版劳动合同模板） |
| R5 | 清单条目在材料包里找不到（必交） | 缺 |
| R6 | 同上但非必交 | 缺 + note「非必交，可后补」 |

- 张数优先读材料备注里的「N 张」，读不到就数同名文件份数；两条都不猜更多，宁可待核也不冒充「有」。
- 名称比对：先精确同名；不同名再去掉括号后缀比主名（「劳动合同（苏州版）」↔「劳动合同（上海版）」→ 待核 R4），不靠模糊相似度硬猜。

## 状态映射（docs/03 的三个状态）

| 情况 | 信封 status | reason |
|---|---|---|
| 每条都有确定状态，无待核 | `ok` | `null` |
| 存在任一「待核」 | `unresolved` | `unreadable_items`（data 照常回填） |
| 清单版本没锁上 | `unresolved` | `checklist_missing` |
| 没拿到材料包元数据 | `unresolved` | `material_package_missing`（**不猜成「全缺」**） |
| 输入契约不合法 / 夹带原件 / 异常 | `error` | `contract_invalid` / `exception:<类型>` |

## 跑法

```bash
# 仓库根目录
python -m unittest discover -s eval -p "test_*.py" -v            # 主链路 45 条（含组长 23 条）
python -m unittest discover -s agents/member_a/tests -t . -v     # 我这部分 24 条
python run_demo.py                                               # 6 个员工的整链路演示
```

## 验收自检

| 契约要求 | 实现 | 验证用例 |
|---|---|---|
| 三态无遗漏、无自造条目 | items 按清单顺序逐条产出，`ref = item_id` | `test_every_checklist_item_covered_once` |
| 缺项能定位到清单条目 | `missing_item_ids` + 每条 `ref` | `test_missing_items_locate_to_item_id` |
| 影像不可辨认不得判「有」 | R2/R3/R4 一律待核 | `test_e1001_unreadable_contract_is_pending` |
| 存在待核 → 整路 unresolved | 保持 data 回填，交调度器降级 | `test_e1001_data_still_filled_when_unresolved` |
| 只读元数据、不下载原件 | `MaterialGate.read_original()` 拒绝并留痕 | `test_agent_denies_reading_original` |
| 不发通知、不出入职结论 | 无该能力，`send_notice()` 抛 PermissionDenied | `test_cannot_send_notice`（自带用例） |
| 一路未决不拖垮另一路 | 异常收编成 error 信封 | `test_broken_checklist_is_error` |

## 边界（不做什么）

- 不下载/打开原件、不做 OCR、不判断材料真伪
- 不改清单、不选清单版本（版本由 Agent 1 锁定，本 agent 只消费并写进 data）
- 不发通知、不出入职或用工合法性结论（话术与发送是 Agent 4 + 服务顾问的事）

## 已知边界 / 可扩展

- `format` 字段（如「近 6 个月缴费明细」）目前只作为清单信息透传，没有逐字比对——这类判断要靠人看原件；如果后续要做，建议单独加「格式规则表」，不塞进当前三态。
- 材料名靠员工自己填写，写法千奇百怪时只能落「待核」，这是有意的：宁可多转人工，也不替员工认领材料。
