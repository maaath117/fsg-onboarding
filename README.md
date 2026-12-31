# 一次告知 · 跨区域入职材料复核工作台

**教学案例 #21 · 上海外服 · 人事管理**　｜　五个规则型 Agent，八个核心 Skill，独立复核与离线回放

员工从上海调往苏州，原来交过的两张照片还够吗？工资卡从选交变成必交了吗？顾问先按服务地和入职日期锁定清单，在内部核实模糊材料，再给出一张有版本依据的补件草稿。

**直接体验**　下载后双击 [一次告知工作台.html](一次告知工作台.html)。单文件可离线打开，无需账号、密钥、服务器或安装依赖。GitHub 文件预览不执行页面脚本。所有地区规则、日期、材料、员工与复核均为教学合成，切勿录入真实资料。

![E1001 的工作台初核界面](docs/workbench.png)

## Agent 5 如何发现一份看起来正确的错单

**成员 D · 何炎锋** 负责出稿前的独立复核。即使 Agent 4 返回成功、条目与正文相互吻合，仍可能整张单子都用了错误版本。Agent 5 从清单、材料元数据、调动记录和人工核数重新推导应补集合，并逐字核对草稿。未决或校验失败时，工作台只保留内部原因，禁止下载不完整的草稿。

运行 `python3 run_agent5_drill.py` 可复现 **12 个故障全部拦截、2 个正常对照全部放行** 的合成演练。可直接查看 [何炎锋的技术分工与答辩演示](docs/07-成员D何炎锋与Agent5.md)、[复核算法](skills/review.py) 和 [专项测试](eval/test_agent5_independent_review.py)。

## 现场走一遍 E1001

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
- `workbench.py` 遍历每案允许的人工操作组合，实际运行五个 Agent，再生成 HTML。浏览器只回放预计算结果。修改合成数据后需重新生成。
- 自定义演练可复制 `data/` 中四个主 JSON 文件至新目录，然后执行 `python3 workbench.py --data 新目录 --out 新演练.html`。回放对应回执时也要传相同的 `--data 新目录`。自定义模式不追加三个示例。
- `verify_matrix.py` 在五版清单上穷举 448 个足量可读或缺失的组合，再独立检查 92 个复核状态。用集合覆盖动态规划从当前状态选出 [7 个演示状态](docs/05-回归矩阵.md)，覆盖所定义的演示标签。

## 编排与治理

```mermaid
flowchart LR
    A[Agent 1 地区与生效日] -->|唯一命中| L[锁定清单]
    A -->|未命中或冲突| H[待区域确认]
    L --> B[Agent 2 材料核对]
    L --> C[Agent 3 调动影响]
    B --> R[受限人工核数]
    R --> D[Agent 4 一次告知]
    C --> D
    D --> V[Agent 5 独立复核 · 何炎锋]
    V -->|完整一致| N[顾问草稿]
    V -->|未决或不一致| P[正在核实]
```

| 角色 | 入口与实现 |
| --- | --- |
| 组长 马天航 | Agent 1 与地区匹配，编排、契约校验、审计日志三项底座，另含权限闸门与审计倒查 |
| 成员 A 陆文雨 | Agent 2、材料元数据校验与三态核对，基于 [PR #3](https://github.com/maaath117/fsg-onboarding/pull/3) |
| 成员 B 陈嘉烨 | Agent 3、变更影响工具，保留主线数量和格式比较，新增调动记录一致性检查 |
| 成员 C 潘睿祺 | [PR #2](https://github.com/maaath117/fsg-onboarding/pull/2) 提供 Python 草稿核对与独立 JS 演示。集成版补充必交筛选和核实差额 |
| 成员 D [何炎锋](https://github.com/yengh350-dev) | **[Agent 5 独立复核与质量评估](agents/agent5_independent_review.py)**，负责跨版本证据核对、草稿放行、故障注入、回执重算与工作台联调 |

[项目简介与成员分工](docs/04-项目简介与成员分工明细.md) · [案例原文](docs/02-案例原文.md) · [数据字典](data/README.md) · [接口](docs/03-接口与数据约定.md) · [设计决策与答辩](docs/06-设计决策与答辩.md) · [回归矩阵](docs/05-回归矩阵.md)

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
