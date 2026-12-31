# 变更影响工具包

> 负责人：成员 B 陈嘉烨 ｜ 对应 Agent：Agent 3 变更影响（[`agents/member_b/`](../../agents/member_b/)）

## 能力

调动前版本 vs 调动后版本做差：新增项、取消项、条目调整、不变项。纯函数，不调模型，结果可复现。

## 签名

```python
from skills.change_impact import diff_checklists, ChecklistFormatError

impact = diff_checklists(before_version, after_version)
```

**输入**：两个清单版本，结构相同：

```json
{
  "version_no": "SH-2026Q4",
  "region": "上海",
  "effective_from": "2026-10-01",
  "effective_to": null,
  "items": [
    {"item_id": "M01", "item_name": "身份证复印件", "required": true, "quantity": 1, "format": "正反面复印件 1 份"}
  ]
}
```

**输出**（以上海版 SH-2026Q4 → 苏州版 SZ-2026Q4 为例，数组内容有省略）：

```json
{
  "before_version_no": "SH-2026Q4",
  "after_version_no": "SZ-2026Q4",
  "added":     [{"item_id": "M13", "item_name": "原单位离职证明", "required": true, "action": "需追加", "basis_version": "SZ-2026Q4"}],
  "removed":   [{"item_id": "SH-M04", "item_name": "上海社保转移接续信息表", "required": true, "action": "不再要求", "basis_version": "SH-2026Q4"}],
  "changed":   [{"item_id": "M07", "changes": [{"field": "required", "before": true, "after": false}], "action": "不再强制（原为必填，现为可选）", "basis_version": "SZ-2026Q4"}],
  "unchanged": [{"item_id": "M01", "action": "保持不变", "basis_version": "SZ-2026Q4"}],
  "counts": {"added": 3, "removed": 2, "changed": 1, "unchanged": 4}
}
```

## 规则

- 以 `item_id` 为键比对；只在新版里的是「需追加」，只在旧版里的是「不再要求」（表示新地区清单不再要求，**不代表删除员工已交的原件**）。
- 两版都有的条目逐字段比对 `item_name`、`required`、`quantity`（份数 / 张数）、`format`（格式要求），有差异进 `changed`，否则进 `unchanged`。`quantity` / `format` 是可选字段，两个版本都没有时视为不变。
- `changed` 条目的 `changes` 列出每个变化的字段及前后值；`action` 是对应的大白话，如「份数调整（2 → 4）；格式调整（「纸质 2 张」→「纸质 4 张」）」。
- 每一条输出都带 `basis_version`（依据版本号）。
- 输入结构不合法（缺版本号、缺条目编号、编号重复）抛 `ChecklistFormatError`。
