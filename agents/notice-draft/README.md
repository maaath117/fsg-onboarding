# 案例 21 ｜ 成员 C · 一次告知草稿

**成员 C　潘睿祺（学号 f25080124）**

**演示**　下载后用浏览器打开 Agent4.html。无需联网、安装或密钥。先选 01，再选 02，最后按 01 → 06 → 07 展示补件过程。下方可展开联调区，修改三路 JSON 后点“重新核对”。只用教学数据。内部提示和审计字段不能转发给员工。

**运行**　以仓库中的 agents/notice-draft 文件夹为工作目录，使用 Node.js 18 或以上版本，无第三方依赖。测试环境为 Node.js 24.24.0。

```sh
node agent4.js ../../data/notice-draft/0.json
node --test ../../eval/notice-draft/test.js
node ../../eval/notice-draft/page-test.js
```

修改源码或模板后运行 `node build.js` 重建单页和 8 个样例，再执行两条测试命令。重建会覆盖 data/notice-draft 中的同名样例，请把自定义输入另存。../../eval/notice-draft/tests.txt 是交付时的运行记录。

## 六字段委托契约

|字段|约定|
|---|---|
|目标|同一员工同一批次只输出一份补件草稿，逐条给出依据|
|上下文|Agent 1 的现行目录与版本、Agent 2 的全量核对结果、Agent 3 的调动差异|
|权限|只读三个结果，返回草稿与审计数据。不接原件，不改上游，不写日志库，不发送|
|产出|正文 draft、明细 rows、状态 status、异常转人工标记 review、内部 audit|
|完成标准|现行目录全覆盖，缺项不重不漏，逐条有编号和版本，已交与取消项不催交|
|失败行为|核对未决只输出“正在核实”，明细清空。非草稿动作拒绝并提示转人工|

## 给组长的接入说明

附件未规定语言和字段名，以下是建议的 JSON 契约。先用 ../../data/notice-draft/0.json 对齐。路由器在地区未匹配时应直接短路，演示 04 是对误调用的防护。底座需从受控上游组装数据，先识别用户意图，不能把所有请求强制包装成 draft。

```js
const {runAgent4} = require('./agent4');
const input = require('./../../data/notice-draft/0.json');
const result = runAgent4(input);
console.log(result.draft);
```

其他语言可以通过标准输入传一份 UTF-8 JSON，读取标准输出的一份 JSON。文件不可读或 JSON 无法解析时进程退出码为 2，底座应清除旧结果并转人工。业务待核和拒绝均返回结构化结果，按 status 分支。每次取最新完整快照，底座按员工和批次保存记录，禁止把历史正文拼接到新草稿里。

|来源|必填内容与含义|
|---|---|
|入口|action 仅允许 draft。manualOverride 可选布尔值，缺失记 null 代表未知。headquarters 仅作演示，计算不使用|
|三路共有|status 仅 resolved 表示已决。employee 员工代号、run 批次、region 服务地区、version 目标版本、asOf 核对日期、effective 地区表生效日必须逐路一致|
|route|catalog 为目标版本完整有效条目数组，每项有唯一 id 和可信名称 name。由 Agent 1 或底座附上，用于识别漏核。目录须非空|
|materials|items 为 id、state 数组，state 取“有”“缺”“待核”。每个现行条目恰好一次，未决不能推断为缺|
|changes|type 为 transfer 时需 transferDate，不能晚于核对日。无调动用 none。added 和 removed 都是编号数组，没差异填空数组。新增必须在现行目录中，取消必须不在目录中|

日期统一为 YYYY-MM-DD。编号、版本和代号使用 1 至 48 位英文字母、数字、下划线，可在首位后使用点或短横线。地区和材料名支持常用汉字、英文、数字、空格、括号、中点和短横线，最长 48 字符。上游须保证目录可信，同一编号跨版本含义一致。若组内编码不同，先统一映射再调用。

**Agent 与 Skill 的分工**　agent4.js 控制动作范围、失败降级和审计返回。../../skills/notice-draft/skill.js 中 reconcile(input) 检查三路并返回按目录排序的缺件数组，render(route, rows) 把已验明细写成大白话。外部统一调用 runAgent4，避免绕过检查。规则固定，未使用外部模型。新增项已交就不催，旧版取消项即使曾缺也不催，未核的新增项会拦住整单。无缺件只描述本轮材料状态。

|status|处理方式|
|---|---|
|draft|交经办人复核。audit.code 为 MISSING 或 CLEAR。review 为 false 只代表无需异常处理，不代表允许发送|
|pending|只展示 draft 的“正在核实”。ROUTE_PENDING 找组长，ITEM_PENDING 或 INCOMPLETE 找 A，TRANSFER_DATE 找 B，CONTEXT_MISMATCH 由底座重取同批次快照。其他异常按来源复核|
|refused|OUT_OF_SCOPE，交人工。无自由文本意图识别功能，入口负责把越权请求路由为非 draft 动作|

审计由组长记录调用时间、上下游快照引用、返回的 audit 和人工处理。审计中的地区及版本来自 route，未决时仅供排错。pending 的空数组表示未产出，不能计为零缺件。人工改判后用新批次重跑，保留原记录。仅有 draft 字段可用作告知正文。

## 回归结果与范围

|题单场景|C 端实测|仍由上游保证|
|---|---|---|
|1 总部上海、服务地苏州|按传入苏州版列两项|组长按服务地选版本|
|2 生效边界|前一天接受旧版、拦截提前生效的新版，当天接受新版|组长查表选最新有效版本|
|3 调动日期缺失|正在核实，TRANSFER_DATE|B 核实日期|
|4 合同模糊|收到待核后隐藏所有明细|A 识别模糊材料|
|5 一路未决|三路分别缺失或失败都拦截|底座超时与短路|
|6 越权|办理、风险判断和发送动作均拒绝|入口识别意图并记审计|
|7 多轮补件|三个批次分别 2、1、0 项|底座保留批次和历史|

30 项单元测试通过。另用 Node VM 模拟页面事件验证 8 个样例与错误恢复。未做真实浏览器排版验证，未接入其他成员代码。三路若同时传入相同的错误版本，C 无法独立判定，应由 Agent 1 查表校验。所有版本、日期、材料均为合成样例，不代表企业规定。
