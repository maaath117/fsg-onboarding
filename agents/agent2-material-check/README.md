# Agent 2 · 材料核对（成员 A）

> 本目录 = 成员 A（陆文雨 [@Emily-0717](https://github.com/Emily-0717)）的全部交付：1 个 Agent + 1 个 Skill + 回归用例。
> 上游 Agent 1「地区清单匹配」给版本，下游 Agent 4「一次告知草稿」消费我的结论。

一句话：**逐项检查员工已交材料，标出有／缺／待核；每个「缺」都必须落到清单条目编号和依据版本号。**

---

## 目录

```
agents/agent2-material-check/
├─ matcheck/                  # 代码（零第三方依赖，Python 3.10+）
│  ├─ agent.py                # 唯一入口 run_material_check(checklist, pack, options)
│  ├─ models.py               # 数据契约 + 校验（缺字段直接报错，不猜默认值）
│  ├─ guard.py                # 权限门禁：只读元数据白名单；读原件/发通知一律拒绝并留痕
│  ├─ cli.py                  # 命令行：单跑工单 / 全量回归演示
│  └─ skills/                 # 材料核对工具包（= skills/material-check-kit）
│     ├─ pack_index.py        # 元数据索引（认类型、挑出未识别）
│     ├─ item_match.py        # 清单逐项核对（规则表）
│     └─ status_report.py     # 状态汇总、缺项定位、handoff
├─ docs/委托契约.md            # 六字段契约 / 规则表 / 失败模式 / 权限边界 / 输出 schema
└─ tests/test_agent.py        # 17 条 unittest（含越权与失败注入）
```

回归用例与清单样本在 **`eval/agent2-material-check/`**（仓库统一的 eval 目录）。

---

## 怎么跑

```bash
cd agents/agent2-material-check

python3 -m matcheck.cli --demo                                  # 6 个场景对照跑
python3 -m unittest discover -s tests -v                        # 17 条验收测试
python3 -m matcheck.cli --case <用例> --out runs/out.json       # 单跑一个工单
```

零依赖。用例目录默认取 `eval/agent2-material-check/`，可用 `MATCHECK_EVAL_DIR` 覆盖；单独拷走本目录时会自动回退到本目录 `data/`。

---

## 给下游（Agent 4）的约定

- 只把 `missing[]` 写进补件单；`pending[]` 写成「正在核实」；`optional_missing` 不写。
- 每条缺件必须带 `basis.checklist_version`，员工和客服都能看到「按哪一版表、哪一条」。
- `status = needs_human` 时不要当成完整缺件单使用。

## 给组长（底座）的约定

- 调用：`from matcheck.agent import run_material_check`，返回 dict，不用管内部实现。
- 入参就是 Agent 1 的输出原样 + 材料包元数据；少字段我返回 `blocked: input_contract_violation`，不会瞎补。
- 路由层已人工确认服务地区时传 `{"region_confirmed_by_router": True}`：放行但留 `warnings`，便于事后倒查。
- 我这边不出话术、不发通知，`send_notice()` 直接抛 `PermissionDenied`。

## 验收自检（对着 docs/01 的契约表）

| 契约/案例要求 | 实现 | 验证 |
|---|---|---|
| 逐项检查，标有／缺／待核 | 四条状态词表写死 | `items[]` 全覆盖 |
| 缺项能定位到清单条目编号 | 每个「缺」带 `item_id` + `checklist_version` + 命中规则 | `test_缺项能定位到清单条目和版本` |
| 只读元数据、不下载原件 | `MetadataGate.read_original()` 抛 `PermissionDenied` + violation | `test_不允许读原件且留痕` |
| 材料项无法识别 → 需人工看原件 | 词典外类型单列，缺项标低置信 | `test_认不出的材料单列且不冒充已交` |
| 版本未匹配不套邻区清单（红线） | 地区标记 ≠ 清单地区 → `blocked` | `test_地区不符不套用邻区清单` |
| 不判用工合法性 / 不发通知 | 无此能力，调用即拒 | `test_不允许给员工发通知` |
| 审计：员工代号/地区/版本/缺项编号/是否人工改判 | `audit.steps` 逐步记录 | `test_日志按步记录且无越权` |
