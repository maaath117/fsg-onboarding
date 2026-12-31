# Agent 4 一次告知草稿

负责人：潘睿祺（学号 `f25080124`）  
角色：成员 C

## 功能说明

汇总前三路（地区清单匹配、材料核对、变更影响）的只读结果，进行一致性校验、缺项合并去重与版本标注，生成面向员工的一次性补件告知草稿。

模块遵守以下权限与失败边界：

- 只读前三路结果，不修改上游状态，不读取材料原件。
- 只生成草稿，不直接发送通知、不办理入职、不判断用工合法性。
- 任一路未决、缺失、报错，或存在版本/地区/员工/批次不一致时，告知正文仅输出「正在核实」，不输出部分缺项。
- 每条缺项均附带清单条目编号与依据版本号；已提交材料与调动取消材料不催交。

## 目录结构

### 主仓库联调实现（Python 3.10+ 标准库）

- `agents/agent4_notice_draft.py`：Agent 4 入口，遵循 `docs/03-接口与数据约定.md` 统一结果信封，直接接入 `skills/orchestrator.py`。
- `skills/notice_draft.py`：一次告知草稿工具包，负责上下文校验、缺项合并与草稿渲染。
- `eval/test_agent4_notice_draft.py`：单元测试与编排器集成测试。

### 独立演示与本地调试实现（Node.js + 单页 HTML）

- `skills/notice-draft/skill.js`：JS 版确定性校验与渲染逻辑，同时支持原生三路快照格式及主仓库 `docs/03` 信封格式。
- `agents/notice-draft/agent4.js`：JS 版 Agent 4 入口与命令行调用封装。
- `agents/notice-draft/template.html`、`build.js`、`Agent4.html`：单页演示界面模板、构建脚本及可直接用浏览器打开的静态成品页。
- `data/notice-draft/scenarios.js`、`0.json`–`7.json`：8 组教学合成样例。
- `eval/notice-draft/test.js`、`page-test.js`：Node 单元测试与页面逻辑校验脚本。

## 输入与输出

### Python 联调接口（`agents/agent4_notice_draft.py`）

- 输入：`ctx = { employee, checklist, upstream }`，其中 `upstream` 包含 `agent1_region_match`、`agent2_material_check`、`agent3_change_impact` 三路信封。
- 输出：统一结果信封 `{ agent, status, data, reason, evidence }`。
  - `status = "ok"`：`data.notice` 包含 `title`、`version`、`effective_from`、`items`（每项含 `item_id`、`name`、`action`、`basis_version`）、`draft_text`、`disclaimer`。
  - `status = "unresolved"`：`data.notice` 仅包含 `title: "正在核实"`、`message: "正在核实"` 与 `pending_agents`，不含 `items`。

### JS 接口（`agents/notice-draft/agent4.js`）

- 输入：包含 `action: "draft"` 以及 `route`、`materials`、`changes` 三路对象的 JSON（也兼容上述 Python 信封结构）。
- 输出：`{ status, draft, rows, review, audit }`，其中 `status` 为 `draft` / `pending` / `refused`；仅 `draft` 字段面向员工展示，`audit` 仅用于内部排错与日志记录。

## 处理流程

1. 检查输入合法性与动作权限（非 `draft` 动作拒绝并转人工）。
2. 检查三路状态是否全部就绪，任一路未决或失败即停止并输出「正在核实」。
3. 校验三路的员工代号、批次、服务地区、清单版本及生效日一致性（生效日当天适用新版本，早于生效日则拦截）。
4. 校验调动新增项属于当前目录、取消项不在当前目录，且当前目录中每一项在材料核对结果中均有明确状态（`有` 或 `缺`）。
5. 按当前目录顺序筛选状态为 `缺` 的条目，标注编号与依据版本号并渲染草稿；无缺项时仅说明本轮无待补材料，不输出入职结论。

## 运行与测试

在仓库根目录执行：

```bash
# Python 联调演示与回归测试（需 Python 3.10+）
python3 run_demo.py
python3 -m unittest discover -s eval -p "test_*.py" -v

# JS 模块命令行调用、重新构建与测试（需 Node.js 18+）
node agents/notice-draft/agent4.js data/notice-draft/0.json
node agents/notice-draft/build.js
node --test eval/notice-draft/test.js
node eval/notice-draft/page-test.js
```

修改 `skills/notice-draft/skill.js`、`agents/notice-draft/agent4.js`、`data/notice-draft/scenarios.js` 或 `agents/notice-draft/template.html` 后，运行 `node agents/notice-draft/build.js` 即可同步更新 `Agent4.html` 与 `data/notice-draft/0.json`–`7.json`。

## 联调说明

- 当前仓库 `main` 分支中，Agent 1 与底座编排器已就绪；Agent 2（成员 A）与 Agent 3（成员 B）在主分支仍为占位实现，独立分支中的字段命名与 `docs/03-接口与数据约定.md` 存在少量差异，合入主分支后需共同核对一次全链路 `notice_ready` 输出。
- 所有员工、地区、版本及材料条目均为教学合成数据。
