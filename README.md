# fsg-onboarding · 跨区域入职材料一次告知

> 综合智能体系统课程项目 · 案例 **#21**（上海外服 · 人事管理）· 路由器编排 · Agent 与 Skill 全自研 · Python 3.10+（标准库）

员工从上海调到苏州，系统不能拿上海的清单催他补材料：按「**员工服务地区 + 生效日**」锁定清单版本，并行核对后**一次列齐**缺项，每条注明依据版本号；拿不准落人工。只核材料与版本，**不办入职、不判用工合法性**。

## 选题信息

| 项 | 内容 |
|---|---|
| 案例编号 | #21（id: `fsg-onboarding`） |
| 案例集 | 上海外服 · 人事管理 |
| 编排模式 | 路由器（先判地区/版本，未匹配即短路落人工） |
| 难度 · 周期 | ★★ · 4-5 天 |
| 交付物 | 地区清单版本表与生效日规则 · 一次告知单模板 · 跨区域调动回归用例 · 4 个 Agent + 7 个自研 Skill 清单 |

> 案例企业、数据、阈值均为教学合成素材，不代表任何真实企业或行业规则。

## 系统架构

```mermaid
flowchart LR
  IN[员工档案 / 材料包 / 调动记录] --> A1

  A1[Agent 1 地区清单匹配<br/>组长] -->|找不到匹配版本| H[待区域确认 · 人工]
  VER[(地区清单版本表)] --> A1
  A1 -->|锁定版本 vX| A2[Agent 2 材料核对<br/>成员 A]
  A1 -->|锁定版本 vX| A3[Agent 3 变更影响<br/>成员 B]
  A2 --> A4[Agent 4 一次告知草稿<br/>成员 C]
  A3 --> A4
  A4 -->|任一路未决| W[只出「正在核实」]
  A4 -->|全部就绪| OUT[补件告知草稿 → 服务顾问确认后发出]

  BASE[编排底座：编排调度 / 契约校验 / 审计日志] -.-> A1 & A2 & A3 & A4
```

## 团队成员

| 姓名 | GitHub | 角色 |
|---|---|---|
| 马天航 | [@maaath117](https://github.com/maaath117) | 组长 · 底座 + Agent 1 地区清单匹配 |
| 陈嘉烨 | [@Fr4nk-ciuu](https://github.com/Fr4nk-ciuu) | 成员 B · Agent 3 变更影响（已合并接入，含 quantity/format 扩展） |
| 陆文雨 | [@Emily-0717](https://github.com/Emily-0717) | 成员 A · Agent 2 材料核对（已合并接入） |
| 潘睿祺 | [@panruiqi81](https://github.com/panruiqi81) | 成员 C · Agent 4 一次告知草稿（PR #2 待接入） |
| 何炎锋 | [@yengh350-dev](https://github.com/yengh350-dev) | 待认领 |

## 四人分工与 7 个自研 Skill

| 角色 | 负责 Agent | 专属 Skill | 底座 Skill |
|---|---|---|---|
| **组长**（马天航） | Agent 1 地区清单匹配 | 地区清单匹配工具包 | 编排调度器 · 委托契约校验器 · 审计日志器 · 权限闸门（越权拦截） · 审计倒查 |
| 成员 A | Agent 2 材料核对 | 材料核对工具包 | — |
| 成员 B | Agent 3 变更影响 | 变更影响工具包 | — |
| 成员 C | Agent 4 一次告知草稿 | 一次告知草稿工具包 | — |

每人 1 个 Agent + 1 个 Skill（组长另加底座 Skill：编排 / 契约 / 审计 / 权限闸门 / 倒查），接口与验收标准见 [docs/01-开题与分工.md](docs/01-开题与分工.md)。

## 目录结构

```
fsg-onboarding/
├─ run_demo.py     组长部分联调入口（跑 6 个合成员工）
├─ run_governance_drill.py  治理演练（越权拦截 / 版本未决短路 / 未决降级 / 人工改判 + 审计倒查）
├─ docs/           01 开题与分工 · 02 案例原文 · 03 接口与数据约定
├─ agents/         4 个 Agent（agent1/2/3 已实现；agent4 占位待成员 C 转 Python 接入）+ contracts.py 四路契约
├─ skills/         7 个自研 skill + 组长底座（orchestrator / contract_validator / audit_logger / intent_guard / audit_trace / region_checklist_match）
├─ data/           合成数据 + README 数据字典（清单版本表 / 员工 / 材料包 / 调动记录）
├─ eval/           回归用例（test_lead.py 组长部分 34 条）
└─ logs/           运行期审计日志 audit.jsonl（已 .gitignore）
```

## 设计红线（答辩必守）

- 按**服务地区 + 生效日**锁版本，不按客户总部所在地
- 版本未匹配 → 标「待区域确认」，**不套用邻区/总部清单**
- **任一路未决 → 只出「正在核实」**，不出不全的缺项清单
- 只出草稿：不发正式通知、不自动入职、不判断用工合法性
- 审计日志按 Agent 记录：员工代号 / 服务地区 / 清单版本 / 地区表生效日 / 缺项编号 / 是否人工改判

## 协作约定

- **分支**：`main` 保持可演示；每人用 `feat/<角色>-<skill>` 分支开发，PR 合入
- **提交信息**：`<type>(<scope>): 说明`，如 `feat(skill/region-match): 按地区+生效日选版本`
- **接口先行**：动手前对齐委托契约六字段（目标 / 上下文 / 权限 / 预期输出 / 完成标准 / 失败行为）
- **数据自造**：统一使用 `data/` 下的合成数据，谁都不许等「官方材料」
- **目录边界**：每人只改自己负责的目录；跨目录改动先开 Issue

## 进度

- [x] 选题确定与开题分工
- [x] 数据 schema + 四路委托契约（六字段）+ 接口约定（`docs/03-接口与数据约定.md`）
- [x] 组长部分：底座三件套（编排调度器 / 委托契约校验器 / 审计日志器）+ Agent 1 地区清单匹配
- [x] 组长治理层：权限闸门 `skills/intent_guard.py`（越权拒绝 + 审计）+ 人工改判记录 `AuditLogger.record_override` + 审计倒查 `skills/audit_trace.py`
- [x] 成员 B：Agent 3 变更影响（`agents/member_b/` + `skills/change_impact/`，已合并；组长在 `agents/agent3_change_impact.py` 加适配层接入）
- [x] 成员 A：Agent 2 材料核对（`agents/agent2_material_check.py` → `agents/member_a/` + `skills/material_check.py`，PR #3 已接入）
- [x] 成员 B：Agent 3 比对字段扩展 quantity / format（`feat/member-b-compare-fields` 已接入，自测 33 条）
- [ ] 成员 C：Agent 4 一次告知草稿（替换 `agents/agent4_notice_draft.py`）
- [ ] 全链路 `notice_ready` + 回归用例补全
- [x] 治理演练（越权 / 版本错 / 未决项）+ 审计倒查演示（`run_governance_drill.py`）
- [ ] 文档与答辩

## 快速开始

技术选型：**Python 3.10+，仅标准库**（零第三方依赖，clone 即跑）。在仓库根目录执行：

```bash
python run_demo.py                                              # 跑 6 个合成员工：路由 / 短路 / 降级 / 审计日志
python run_governance_drill.py                                  # 治理演练：越权拦截 / 版本未决 / 未决降级 / 人工改判 + 倒查
python -m skills.audit_trace logs/audit.jsonl --employee E1001  # 按员工倒查审计日志（可选 --out 写 Markdown）
python -m unittest discover -s eval -p "test_*.py" -v           # 主链路回归用例（56 条 = 组长 34 + Agent2 22）
python -m unittest discover -s agents/member_a/tests -t . -v    # 成员 A 材料核对自测（24 条）
python -m unittest discover -s agents/member_b/tests -t . -v    # 成员 B 变更影响自测（33 条）
```

当前状态：Agent 1 / 2 / 3 已真实实现；Agent 4 还是占位（成员 C 的 PR #2 目前是 Node.js 版，待转 Python 接入）。所以能锁上版本的员工目前走到「正在核实」，锁不上的员工直接短路为「待区域确认」——这是设计好的安全行为，不是 bug。
