---
name: 一次告知 · 跨区域入职材料核对
description: 服务顾问在同一页查看清单版本、材料状态和告知草稿。
colors:
  ink: "#183633"
  muted: "#536c68"
  line: "#dce6e2"
  accent: "#12695c"
  wash: "#e6f4ed"
  gold: "#88500b"
  amber: "#fff2d6"
  bg: "#f3f6f5"
  paper: "#ffffff"
  header: "#103936"
  hover: "#0a554a"
  missing: "#a13e2b"
  missing-bg: "#fceee9"
  pending: "#405b78"
  pending-bg: "#eaf0f6"
  neutral: "#566864"
  neutral-bg: "#eef2f1"
  done: "#11604e"
typography:
  headline: {fontSize: "28px", fontWeight: 700, lineHeight: 1.35, letterSpacing: "-0.02em"}
  title: {fontSize: "17px", fontWeight: 700}
  body: {fontFamily: 'system-ui, "PingFang SC", "Microsoft YaHei", sans-serif', fontSize: "14px", lineHeight: 1.55}
  label: {fontSize: "12px", fontWeight: 600}
rounded: {tag: "6px", control: "8px", panel: "14px"}
spacing: {control: "8px", stack: "16px", columns: "20px", panel: "21px"}
components:
  button-primary: {backgroundColor: "{colors.accent}", textColor: "{colors.paper}", rounded: "{rounded.control}", padding: "8px 12px"}
  button-primary-hover: {backgroundColor: "{colors.hover}"}
  button-secondary: {backgroundColor: "{colors.paper}", textColor: "{colors.ink}", rounded: "{rounded.control}", padding: "8px 12px"}
  button-plain: {textColor: "{colors.accent}", padding: "6px"}
  button-help: {textColor: "{colors.paper}", padding: "6px 12px"}
  search: {rounded: "{rounded.control}", padding: "8px 12px 8px 35px"}
  tab-active: {textColor: "{colors.accent}", padding: "17px 0 14px"}
  chip-done: {backgroundColor: "{colors.wash}", textColor: "{colors.done}", rounded: "{rounded.tag}", typography: "{typography.label}"}
  chip-review: {backgroundColor: "{colors.amber}", textColor: "{colors.gold}", rounded: "{rounded.tag}"}
  chip-missing: {backgroundColor: "{colors.missing-bg}", textColor: "{colors.missing}", rounded: "{rounded.tag}"}
  chip-pending: {backgroundColor: "{colors.pending-bg}", textColor: "{colors.pending}", rounded: "{rounded.tag}"}
  chip-neutral: {backgroundColor: "{colors.neutral-bg}", textColor: "{colors.neutral}", rounded: "{rounded.tag}"}
  draft: {backgroundColor: "{colors.paper}", rounded: "{rounded.panel}", padding: "{spacing.panel}"}
---

# 一次告知 · 材料核对工作台

## Overview

沿用成员 C 草稿页的深青色顶栏、白底面板和虚线分隔。服务顾问从队列选人后，可以对照员工代号下方的地区、版本和生效日，逐项查看材料状态。

- 材料行把名称和核对说明放在左侧，状态文字靠右。
- 草稿区随核对结果显示暂缓原因或可下载正文。

## Colors

深青色标出主要操作与当前页签，浅绿色衬托已选案例。状态标签用绿色表示已交，琥珀色表示待核，砖红色表示缺件，蓝灰色表示案例待确认，灰色表示选交或暂缓出具。

## Typography

中文优先使用系统字体，数字等宽排列。员工代号最醒目，调动路线略小。材料名用半粗体，下一行以灰绿色小字解释数量或待核原因。

## Layout

桌面内容最宽 1740px，左侧队列宽 246px，中间清单占余宽，右栏占工作区的 31%，最窄 306px。宽度降至 1180px 时，队列和右栏分别缩至 212px 和 295px。降至 1040px 时，顶部下拉框替代队列，右栏宽 310px。降至 780px 时，清单、草稿和进度依次纵排，材料行隐藏文件图标。

## Elevation & Depth

浅灰绿底和细边框区分白色面板。只有弹窗使用投影和半透明遮罩。

## Shapes

面板圆角大于按钮和标签。材料行用直线分隔，处理进度用圆形节点与竖线串联。

## Components

- **队列与页签**　队列可搜索和筛选。当前页签以粗体和底部短线标明，键盘焦点有琥珀色外框。
- **材料行**　点整行查看详情。可复核时，顾问选择有效数量并确认，系统重新核对。
- **告知草稿**　待核实期间，文件夹插图下方显示原因和下一步操作。草稿就绪后，虚线之间呈现正文，底部提供下载按钮。复核后的背景短暂变绿，系统启用减少动态效果时取消动画。

## Do's and Don'ts

- **保留** 状态文字，让顾问能区分“待核”和“缺件”。
- **不要** 在“正在核实”的草稿区列出尚未确认的补件明细。
