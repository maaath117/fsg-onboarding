![一次告知 · 跨区域入职材料复核工作台。上海与苏州之间的调动路线连接两地清单。](docs/figures/cover.webp)

# 跨区域入职材料一次告知

员工从上海调到苏州，上海清单要求两张照片，苏州清单要求四张。顾问核实已有一张有效，员工还要补几张？

**只需再补三张。** 工作台按服务地区和入职日期选版，逐项扣除已经核实的数量，把所有必交缺项和版本依据汇总到同一份草稿。遇到看不清的合同，系统先请顾问核实，避免让员工分多次补交。

[团队分工](#团队分工)　·　[业务流程](#业务流程)　·　[工作台演示](#工作台演示)　·　[复核原理](#复核原理)　·　[系统架构](#系统架构)　·　[运行命令](#如何运行和复现)

**离线体验**　下载 [一次告知工作台.html](一次告知工作台.html) 后双击打开。GitHub 文件预览页不执行脚本，请使用文件页的下载按钮。无需账号、密钥或服务器。

> 上海外服人事管理教学案例 #21。所有地区规则、员工档案和材料记录均为合成示例。请勿录入真实个人信息。

## 团队分工

| 成员 | 负责模块 | 实现与联调 |
| --- | --- | --- |
| 组长 马天航 [@maaath117](https://github.com/maaath117) | [Agent 1 地区清单匹配](agents/agent1_region_match.py) | 按服务地和生效日锁定版本，负责编排调度、委托契约、权限检查与审计倒查 |
| 成员 A 陆文雨 [@Emily-0717](https://github.com/Emily-0717) | [Agent 2 材料核对](agents/agent2_material_check.py) | 按条目核对材料元数据，区分有、缺、待核三种状态，标出需要核实的原件 |
| 成员 B 陈嘉烨 [@Fr4nk-ciuu](https://github.com/Fr4nk-ciuu) | [Agent 3 变更影响](agents/agent3_change_impact.py) | 对齐调动前后清单，识别新增、取消及名称、必交性、份数和格式变化 |
| 成员 C 潘睿祺 [@panruiqi81](https://github.com/panruiqi81) | [Agent 4 一次告知草稿](agents/agent4_notice_draft.py) | 汇总核对结果，按现行清单顺序生成带版本依据的补件草稿，提供独立 JS 演示 |
| 成员 D 何炎锋 [@yengh350-dev](https://github.com/yengh350-dev) | [Agent 5 独立复核与质量评估](agents/agent5_independent_review.py) | 从调动记录、版本和材料证据独立复算必交差额，核对条目与正文，定位跨模块错漏，负责故障注入测试及工作台回执重算联调 |

五个规则型 Agent 各对应一个业务 Skill，加上编排调度、契约校验与审计日志，共八个核心 Skill。权限检查和审计倒查另列为治理工具。详见[分工明细](docs/04-项目简介与成员分工明细.md)和[接口约定](docs/03-接口与数据约定.md)。

## 业务流程

![按服务地和入职日锁定版本，材料核对与调动比对并行，汇合出稿后独立复核。无法锁定转区域确认，未决或不一致暂停出稿，全部通过才可预览。](docs/figures/workflow.svg)

**清单发生变化，不一定需要补交。** 例如社保记录的要求从近三个月变为近六个月，系统可以发现规则变化，但无法仅凭文件名判断原件覆盖了几个月。顾问需核实原件。

| 工作台状态 | 触发条件 | 顾问下一步 |
| --- | --- | --- |
| 待区域确认 | 无法唯一锁定适用版本 | 确认服务地区和生效日，后续 Agent 暂不运行 |
| 正在核实 | 材料待核、调动未确认或复核不一致 | 查看内部原因，核实证据后重算，暂不下载草稿 |
| 顾问预览 | 五路通过，复核结论与版本、条目一致 | 核阅补件差额与依据，确认是否需要补交 |

## 工作台演示

![E1001 初核界面。顾问尚未核清证件照和合同时，工作台暂缓出稿。](docs/workbench.png)

### 从上海调往苏州 · E1001

1. 打开“版本对照”。调动前的依据为 SH-2025.2，苏州入职当日适用 SZ-2026.1。证件照由 2 张改为 4 张，社保记录从近 3 个月变成近 6 个月。切换对照表只做分析。
2. 在“材料核对”点一寸证件照，模拟确认有效数量为 1。合同还没核清，右栏只显示“正在核实”，没有下载草稿按钮。
3. 点苏州版合同，模拟确认有效数量为 1。Agent 5 复核通过后，右栏列齐三项，照片补 3 张、居住材料、本地银行卡。点“下载草稿”可核对[样件](docs/examples/E1001.txt)。
4. 模拟登记补交居住材料，观察该项退出草稿。再把照片、银行卡核齐，草稿变为无需补件。重置本案能回到初核，当前页保留操作历史。
5. 在“审计记录”导出 JSON 回执，按下方命令重算。回执示例对应第 3 步。刷新网页后操作会清除。

| 案例 | 需要验证的行为 |
| --- | --- |
| E1001 | 总部上海、服务地苏州。内部显示待核与缺件，员工草稿暂缓 |
| E1002 | 上海旧版。社保记录要补，选交银行卡不会被催 |
| E1003 / E1004 / E1006 | 无地区版本或早于首版。下游全部跳过 |
| E1005 | 上海新版生效首日。旧合同转人工，核清后再一次列齐 |
| E1007 / E1008 / E1009 | 扩展演练。跨区出稿、必交齐备、调动未确认 |

## 复核原理

在合成案例 E1007 中，员工还缺居住材料和本地银行卡复印件。演练先从草稿条目中删掉银行卡，再用删改后的列表重写正文。这时条目和正文互相吻合，生成器也返回成功。

![E1007 的故障草稿只列出居住材料。复核器依据苏州清单重算出两项，发现漏掉银行卡，返回 omitted_request 并暂停出稿。](docs/figures/review.svg)

[独立复核模块](skills/review.py) 从原始清单、提交记录与人工核数重新计算每项差额，按稳定编号对齐必交项，再逐条核对版本、数量、顺序和正文。案例中的银行卡仍有缺额，系统记录 `omitted_request`，顾问无法下载这份不完整的草稿。

运行 `python3 run_agent5_drill.py` 可复现[故障注入演练](run_agent5_drill.py)。在这组合成样例中，12 个错误样例全部被拦截，2 个正常对照均获放行。

## 系统架构

![合成 JSON 数据经 Python 编排器执行契约校验、五路处理和审计。命令行可直接运行，离线工作台回放预计算状态，导出的回执可由 Python 重新核验。](docs/figures/architecture.svg)

- **命令行**　[编排器](skills/orchestrator.py) 读取本地数据，执行五个 Agent，按次写入审计记录。
- **离线工作台**　[构建脚本](workbench.py) 为 9 个演练案例预计算 92 个状态。浏览器按顾问的操作切换状态，无需连接服务端。
- **回执重算**　导出 [JSON 回执](docs/examples/E1001.json) 后，在同一份来源数据上重新运行，核对快照与结果。回执不能证明操作者身份。

## 如何运行和复现

在本目录执行，推荐 Python 3.10+，主项目只用标准库。Windows 可用 `py -3` 替换 `python3`。

```sh
python3 run_demo.py
python3 run_governance_drill.py
python3 run_agent5_drill.py
python3 workbench.py --replay docs/examples/E1001.json
python3 -m skills.audit_trace logs/replay.jsonl --employee E1001
python3 verify_matrix.py
python3 workbench.py
```

- `run_demo.py` 实时执行原始六人，结果在 `logs/`。工作台构建器另创建三个演练副本，不改原始数据。
- `run_agent5_drill.py` 逐条列出错漏类型与命中的规则码。
- `workbench.py` 遍历每案允许的人工操作组合，实际运行五个 Agent，再生成 HTML。浏览器只回放预计算结果。修改合成数据后需重新生成。
- 自定义演练可复制 `data/` 中四个主 JSON 文件至新目录，然后执行 `python3 workbench.py --data 新目录 --out 新演练.html`。回放对应回执时也要传相同的 `--data 新目录`。自定义模式不追加三个示例。
- `verify_matrix.py` 在五版清单上穷举 448 个足量可读或缺失的组合，再独立检查 92 个复核状态。用集合覆盖动态规划从当前状态选出 [7 个演示状态](docs/05-回归矩阵.md)，覆盖所定义的演示标签。

## 测试

```sh
python3 -m unittest discover -s eval
python3 -m unittest discover -s agents/member_a/tests -t .
python3 -m unittest discover -s agents/member_b/tests -t .
node --test eval/notice-draft/test.js
node eval/notice-draft/page-test.js
```

前三组共 152 项。后两条为组员原版的可选 Node 测试，含 34 项单测及 8 个页面场景。另有可选 `node eval/browser.cjs`，需要开发机已有 Playwright 和 Chrome，从本目录运行，在 `logs/browser/` 写入截图和下载样件。持续集成配置在 `.github/workflows/regression.yml`。

**使用边界**　仅核对结构化元数据，无法从文件名判断材料真伪、实际覆盖月份或签字内容。只生成内部草稿，不办理入职、不作合法性判断、不发送正式通知。离线文件内含全部演练状态，仅供顾问演示。真实业务还需要身份认证、访问隔离、原件复核流程及可信审计存储。

## 项目资料与协作

[案例原文](docs/02-案例原文.md) · [开题与分工](docs/01-开题与分工.md) · [数据字典](data/README.md) · [设计决策与答辩](docs/06-设计决策与答辩.md) · [回归矩阵](docs/05-回归矩阵.md) · [图示源文件](docs/figures/)

材料核对沿用 [PR #3](https://github.com/maaath117/fsg-onboarding/pull/3)，草稿生成整合 [PR #2](https://github.com/maaath117/fsg-onboarding/pull/2) 的 Python 实现和独立 JavaScript 演示。综合工作台以 Python 主流程为准。

从 `feat/<角色>-<skill>` 分支提交 PR，保持 `main` 可演示。改动前对齐六字段委托契约，跨目录改动先开 Issue。提交信息使用 `<type>(<scope>): 说明`。
