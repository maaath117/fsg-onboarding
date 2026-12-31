# eval/agent2-material-check · Agent 2 回归用例

> 归属：成员 A　对应 Agent 2「材料核对」
> 跑法：`cd agents/agent2-material-check && python3 -m matcheck.cli --demo`

每个用例自包含：`case_title` + `checklist`（清单名，指向 `checklists/`）+ `pack`（材料包元数据）。

| 用例 | 场景 | 期望 |
|---|---|---|
| `c1_normal` | 苏州本地入职：6 份已交，2 份必交件没交，1 份非必交没交 | `done`；缺 `SZ-04`（离职证明）、`SZ-08`（社保承诺书）；`SZ-09` 为「可选未交」，不进补件单 |
| `c2_region_from_sh` | 员工材料包地区标记仍是上海，清单已锁苏州 | `blocked: region_mismatch`，**不套用邻区清单**；路由层确认地区后放行并留 warning |
| `c3_unreadable` | 体检报告扫描件糊了 | `SZ-05` 判 `待核`（需人工看原件），**不判「有」也不判「缺」** |
| `c4_unknown_type` | 材料包里混了一份户口簿（词典外类型） | 单列 `unrecognized_materials`；两条缺项标 `low_confidence` |
| `c5_upstream_pending` | Agent 1 输出「待区域确认」（苏州 2026Q4 v4 未下发） | `blocked: upstream_checklist_not_ready`，不出任何缺件结论 |
| `c6_template_mismatch` | 苏州员工拿上海旧表（`SH-ONB-2025Q2-v1`）填的社保承诺书 | `SZ-08` 判 `待核`，原因写明模板版本不符 |

## 与 docs/01 第 5 节建议用例的对应

| docs/01 建议用例 | 我的覆盖 |
|---|---|
| #3 调动记录缺生效日 → 标「先核实调动生效日」 | `c5`（上游版本未定时整单停，属同一类"前置未决"） |
| #4 材料项模糊 → 标「需人工看原件」，不得判「有」 | `c3` 原件不可读、`c4` 类型认不出 |
| #1 总部上海、员工苏州 → 取苏州版 | 属 Agent 1 的用例；我这边对应 `c2`（材料包地区与清单地区不一致时拦截） |
| #5 四路未决 → 只出「正在核实」 | 由 Agent 4 出话术；我提供 `human_review_required` 与 `pending[]` 作为判定依据 |

新增覆盖：`c6` 旧模板材料（跨区域调动最常踩的坑）、`c1` 非必交项不挤牙膏。

## 清单样本

- `checklists/sz_2026q4.json`：苏州 2026Q4 v3（9 条，含 1 条非必交），模拟 Agent 1 的输出格式
- `checklists/sh_2025q2.json`：上海已停用旧清单（反例素材，用于解释"按旧地区旧表填"的长什么样）
