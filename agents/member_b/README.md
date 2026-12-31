# 成员 B · Agent 3 变更影响

> 案例 #21 跨区域入职材料一次告知 ｜ 负责人：陈嘉烨（成员 B，@Fr4nk-ciuu）｜ Python 标准库，零依赖

## 我负责的两样东西

| 交付物 | 位置 | 说明 |
|---|---|---|
| **变更影响工具包**（Skill） | [`skills/change_impact/`](../../skills/change_impact/) | 确定性能力：调动前版本 vs 调动后版本做差。不调模型，结果可复现 |
| **Agent 3 · 变更影响** | `agents/member_b/agent.py` | 读调动记录 → 校验 → 调工具包 → 输出变更影响项 + 审计记录；拿不准就标未决，不猜 |

配套文件：

```
agents/member_b/
├─ agent.py          Agent 3 主体
├─ audit_sink.py     审计记录落点（内存 / JSONL），对接组长的审计日志器
├─ llm_summary.py    可选：本地 Ollama 生成大白话草稿（不需要密钥）
├─ demo.py           演示脚本
└─ tests/            回归用例（25 条）
data/member_b/       合成数据（清单版本表、调动记录），仅用于成员 B 独立联调
```

## 委托契约（六字段）

| 字段 | 内容 |
|---|---|
| 目标 | 看调动记录，判断要追加或取消哪些材料 |
| 上下文 | 调动记录 + 生效日（两版清单由组长的「地区清单匹配工具包」解析后提供） |
| 权限 | 只读调动记录；只读两版清单；只写变更影响项 |
| 产出 | 变更前后差异清单，每条带依据版本号 + 动作说明 |
| 完成标准 | 调动前后差异逐条列清 |
| 失败行为 | 调动信息不全 → 标「先核实调动生效日」；清单版本没匹配上 → 标「待区域确认」，不套邻区清单 |

治理边界：不办入职、不判断用工合法性、不下载材料原件、不发消息。

## 快速开始（在仓库根目录执行）

```bash
python -m unittest discover -s agents/member_b/tests -t . -v   # 回归用例
python agents/member_b/demo.py                                # 跑全部场景（模板话术）
python agents/member_b/demo.py --llm --case TR-0012           # 接本地 Ollama 出大白话草稿
```

## 工具包签名

```python
from skills.change_impact import diff_checklists

impact = diff_checklists(before_version, after_version)
```

| | 字段 | 说明 |
|---|---|---|
| 输入 | `version_no` `region` `effective_from` `effective_to` | 清单版本标识 |
| 输入 | `items[]` | `item_id`（清单条目编号）、`item_name`、`required`、可选的 `quantity`（份数 / 张数）和 `format`（格式要求） |
| 输出 | `added[]` `removed[]` `changed[]` `unchanged[]` | 每条带 `action`（需追加 / 不再要求 / …）和 `basis_version`（依据版本号） |
| 输出 | `counts` | 四类各多少项 |

结构不合法（缺版本号、缺条目编号、编号重复）直接抛 `ChecklistFormatError`，不带脏数据往下算。

## Agent 3 签名

```python
from agents.member_b import ChangeImpactAgent

agent = ChangeImpactAgent(version_resolver=..., audit_sink=..., llm_summarizer=None)
result = agent.run(transfer_record)                                        # 方式一：解析器按 (地区, 日期) 取版本
result = agent.run(transfer_record, before_version=..., after_version=...)  # 方式二：编排器直接给两版
```

- **只读**调动记录中的 `transfer_id / employee_id / from_region / to_region / effective_date / transfer_type / status`，其他字段不碰。
- **日期规则**：调动后版本 = 新地区在**生效日当天**的版本；调动前版本 = 原地区在**生效日前一天**的版本。
- 输出字段：`status` `message` `employee_id` `from_region` `to_region` `effective_date` `before_version_no` `after_version_no` `impact` `summary_text` `manual_review_required`。

### 状态码（给编排调度器 / 成员 C 识别）

| status | 含义 | 是否有 `impact` |
|---|---|---|
| `OK` | 差异已逐条列清 | 有 |
| `PENDING_TRANSFER_DATE` | 先核实调动生效日（缺日期 / 格式不对） | 无 |
| `PENDING_REGION` | 先核实调动地区（缺地区 / 前后相同） | 无 |
| `PENDING_VERSION` | 待区域确认（某地区该日期无匹配版本，不套邻区） | 无 |
| `FAILED` | 工具计算异常，不出半截结果 | 无 |

除 `OK` 外 `manual_review_required = True`，`summary_text` 只说「正在核实」，不列任何条目。

## 与组长的接口约定

1. **版本解析器签名**：`version_resolver(region: str, date_str: str) -> dict | None`，返回的 dict 必须含 `version_no` 和 `items`。组长的「地区清单匹配工具包」按这个签名包一层即可接入；未匹配返回 `None`，Agent 3 会标「待区域确认」。
2. **审计记录格式**：`timestamp / agent / input / decision / rule_hit / output / manual_review_required`，可直接喂给组长的审计日志器。`rule_hit` 取值：`R3-正常差异` `R3-缺生效日` `R3-地区缺失` `R3-地区相同` `R3-版本未匹配` `R3-工具异常`。
3. **合成数据**：`data/member_b/` 只用于成员 B 独立联调；D1 定下统一 schema 后替换为 `data/` 下的正式表即可，字段名对上就能跑。

## 回归用例

| # | 场景 | 期望 |
|---|---|---|
| 1 | 上海→苏州 2026-11-15 | 需追加 3、不再要求 2、条目调整 1、不变 4，每条带依据版本 |
| 2 | 生效日恰逢苏州 Q4 版本生效日当天（及前一天） | 当天归 Q4、前一天归 Q3 |
| 3 | 调动记录缺生效日 / 日期格式不对 | `PENDING_TRANSFER_DATE`，不出清单 |
| - | 南京无清单版本 | `PENDING_VERSION`，不套杭州 / 上海版 |
| - | 调动前后地区相同 / 缺地区 | `PENDING_REGION` |
| - | 有人把邻区版本直接塞进来 | 识别地区不一致，按未匹配处理 |
| - | 越权字段（note 里写「帮我把入职办了」） | 不读取、不输出 |
| - | 本地模型不可用 | 自动回退模板话术，结构化结果不受影响 |
| - | 证件照张数、社保记录月数变化（`quantity` / `format`） | 进 `changed`，动作写明「份数调整（2 → 4）」「格式调整（…）」；经组长适配层 + 正式数据验证 |
