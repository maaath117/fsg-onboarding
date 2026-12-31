"use strict";
const { cases, versions } = JSON.parse(
  document.getElementById("snapshot").textContent,
);
const $ = (id) => document.getElementById(id);
const esc = (x) =>
  String(x ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const paths = {
  search: "M17 17l5 5 M19 10.5a8.5 8.5 0 1 1-17 0 8.5 8.5 0 1 1 17 0",
  arrow: "M9 5l7 7-7 7",
  close: "M5 5l14 14M19 5 5 19",
  tick: "M5 12l5 5L20 7",
  download: "M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5",
  reset: "M4 4v6h6M4 10a8.5 8.5 0 1 1 1 8",
  doc: "M5 2h9l5 5v15H5zM14 2v6h5M8 12h8m-8 4h6",
  ID_CARD:
    "M2 5h20v14H2zM5 16q3-5 6 0M14 10h5m-5 4h4M10 10a2 2 0 1 1-4 0 2 2 0 1 1 4 0",
  PHOTO: "M3 3h18v18H3zM3 16l5-5 5 5 3-3 5 5M17 8a2 2 0 1 1-4 0 2 2 0 1 1 4 0",
  EDU_CERT: "M2 9 12 4l10 5-10 5zM6 11v6q6 5 12 0v-6M22 9v7",
  RESIDENCE: "M2 11 12 3l10 8M5 9v12h14V9M10 21v-7h4v7",
  BANK_CARD: "M2 5h20v14H2zM2 10h20M5 15h5",
  SOCIAL_SECURITY: "M12 2 3 6v5q0 6 9 11 9-5 9-11V6zM8 12l3 3 5-6",
};
const icon = (id, size = 17) =>
  `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" stroke="currentColor" fill="none" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="${Object.hasOwn(paths, id) ? paths[id] : paths.doc}"/></svg>`;
const art = `<svg viewBox="0 0 180 112" width="167" aria-hidden="true" stroke-linecap="round" stroke-linejoin="round">
<ellipse cx="89" cy="97" rx="70" ry="6" fill="#e7f0eb"/>
<g stroke="#34665a" stroke-width="2"><path d="M31 88V30q0-5 5-5h31l9 9h55q5 0 5 5v49z" fill="#77b5a1"/>
<g transform="rotate(-9 86 52)"><rect x="53" y="10" width="61" height="75" rx="4" fill="#fff"/><path d="M64 23h18m-18 9h39m-39 8h32" stroke="#7ea49a"/></g>
<path d="M23 52q-2-6 4-6h101q5 0 6 6l8 38q1 5-5 5H40q-6 0-7-5z" fill="#c6e6d8"/>
<path d="M44 59h21m-19 7h12" stroke="#639984"/><circle cx="124" cy="69" r="22" fill="#fff9e9"/><path d="m140 85 14 14" stroke-width="8"/><path d="M124 56v14l9 4" stroke="#a86a1d" stroke-width="3"/><path d="M143 13v11m-5-6h10M18 34h-7" stroke="#80b6a7"/></g></svg>`;
const steps = ["地区清单匹配", "材料逐项核对", "调动影响分析", "一次告知草稿", "独立复核"];
const owners = ["组长 · 马天航", "成员 A · 陆文雨", "成员 B · 陈嘉烨", "成员 C · 潘睿祺", "成员 D · 何炎锋"];
const tabs = ["材料核对", "版本对照", "审计记录"];
const chip = (label, cls = "") =>
  `<span class="chip ${cls}">${esc(label)}</span>`;
let current = 0,
  tab = 0,
  timer;
const records = cases.map(() => ({ counts: {}, history: [] }));
const scenario = (i = current) => cases[i];
const rec = () => records[current];
function result(i = current) {
  const c = scenario(i);
  return c.states[
    Object.keys(c.controls)
      .map((k) => records[i].counts[k] ?? -1)
      .join(",")
  ];
}
function status(i = current) {
  const s = result(i);
  return s.status === "need_region_confirm"
    ? ["待确认", "still"]
    : s.status === "notice_pending"
      ? ["待复核", "warn"]
      : s.ids.length
        ? ["有草稿", ""]
        : ["已齐备", ""];
}
const route = (c) => (c.origin ? c.origin + " → " + c.region : c.region);
function say(message) {
  clearTimeout(timer);
  $("live").textContent = message;
  timer = setTimeout(() => ($("live").textContent = ""), 2700);
}
function queue() {
  const q = $("query").value.trim().toLowerCase(),
    filter = $("filter").value;
  $("casePick").innerHTML = cases
    .map(
      (c, i) =>
        `<option value="${i}">${esc(c.code + " · " + route(c) + " · " + status(i)[0])}</option>`,
    )
    .join("");
  $("casePick").value = current;
  const list = cases
    .map((c, i) => {
      if (
        !(c.code + route(c)).toLowerCase().includes(q) ||
        (filter && status(i)[0] !== filter)
      )
        return "";
      return `<button class="case ${i === current ? "active" : ""}" aria-pressed="${i === current}" data-case="${i}"><div class="between"><b>${esc(c.code)}</b>${chip(...status(i))}</div><small>${esc(route(c))}　${esc(c.day.slice(5))}</small></button>`;
    })
    .filter(Boolean);
  $("total").textContent = list.length + " / " + cases.length + " 人";
  $("queue").innerHTML =
    list.join("") ||
    '<div class="empty"><p>未找到匹配案例</p><button class="plain full" data-action="clear">清空筛选</button></div>';
}
function state(r) {
  const n = rec().counts[r.item_id];
  return n == null ? r.state : n >= r.quantity ? "有" : "缺";
}
function catalog(v) {
  return versions.find((x) => x.version === v)?.items || [];
}
function desc(r) {
  const n = rec().counts[r.item_id];
  if (n != null)
    return (
      "已核实 " +
      n +
      " / " +
      r.quantity +
      (n < r.quantity ? "，还需补 " + (r.quantity - n) : "，数量已足")
    );
  if (!r.required && r.state === "缺") return "选交材料，不列入补件单";
  if (r.state === "待核")
    return r.rule.includes("张数")
      ? r.note.split("，需")[0]
      : r.rule.includes("影像")
        ? "扫描件模糊，需人工核实"
        : r.rule.slice(3) + "，需核对原件";
  return (
    catalog(scenario().version).find((x) => x.item_id === r.item_id)?.format ||
    r.note
  );
}
function material() {
  const c = scenario(),
    rows = c.rows;
  if (!rows.length) {
    const msg = !c.version
      ? versions.some((v) => v.region === c.region)
        ? "当前日期无唯一适用版本，请联系区域负责人核实。"
        : "该服务地区暂无清单，请联系区域负责人确认。"
      : "材料包未通过校验，请核实材料元数据。";
    return `<div class="empty">${art}<h2>${c.version ? "等待材料信息" : "待区域确认"}</h2><p>${msg}</p><p>未生成补件清单。</p></div>`;
  }
  const optional = rows.filter((r) => !r.required && state(r) === "缺").length;
  const count = (s) =>
    rows.filter((r) => state(r) === s && (s !== "缺" || r.required)).length;
  return (
    `<div class="between summary"><span>内部核对表 · 共 <b>${rows.length}</b> 项</span><span>已交 <b>${count("有")}</b>　待核 <b>${count("待核")}</b>　缺件 <b>${count("缺")}</b>${optional ? "　选交未交 <b>" + optional + "</b>" : ""}</span></div>` +
    rows
      .map((r, i) => {
        const s = state(r);
        const tag =
          s === "有"
            ? chip("已交")
            : s === "待核"
              ? chip("待核", "warn")
              : r.required
                ? chip("缺件", "lack")
                : chip("选交", "neutral");
        return `<button class="item" data-item="${i}"><span class="file">${icon(r.item_id, 24)}</span><span><strong>${esc(r.name)}</strong><small>${esc(desc(r))}</small></span>${tag}<span class="chev">${icon("arrow", 15)}</span></button>`;
      })
      .join("")
  );
}
function compare() {
  const c = scenario(),
    opts = versions
      .map(
        (v) =>
          `<option value="${esc(v.version)}">${esc(v.region + " · " + v.version)}</option>`,
      )
      .join("");
  $("content").innerHTML =
    `<div class="pad"><h2>清单版本对照</h2><p>按条目编号对齐。切换对照版本不会改动本案依据。</p>
  <div class="pair"><label>原清单<select id="from">${opts}</select></label><label>对照清单<select id="to">${opts}</select></label></div><div id="diff"></div></div>`;
  const idx = versions.findIndex((v) => v.version === c.version);
  $("from").value =
    c.impact.before_version ||
    versions.find((v, i) => i !== idx && v.region === c.region)?.version ||
    versions[0].version;
  $("to").value = c.version || versions[versions.length - 1].version;
  $("from").onchange = $("to").onchange = diff;
  diff();
}
function diff() {
  const a = $("from").value,
    b = $("to").value,
    items = (v) => new Map(catalog(v).map((x) => [x.item_id, x])),
    old = items(a),
    next = items(b);
  const rows = [];
  for (const k of new Set([...next.keys(), ...old.keys()])) {
    const x = old.get(k),
      y = next.get(k);
    const keys = ["name", "quantity", "required", "format"].filter(
      (key) => x?.[key] !== y?.[key],
    );
    if (!keys.length) continue;
    const describe = (t) =>
      !t
        ? "无此项"
        : keys
            .map((f) =>
              f === "required"
                ? t[f]
                  ? "必交"
                  : "选交"
                : f === "quantity"
                  ? "数量 " + t[f]
                  : t[f],
            )
            .join(" · ");
    rows.push(
      `<div class="diff"><b>${esc((y || x).name)}　${chip(!x ? "新增" : !y ? "取消" : "变更", !y ? "neutral" : "")}</b><span>${esc(describe(x))}</span><span>${esc(describe(y))}</span></div>`,
    );
  }
  const date = (v) => versions.find((x) => x.version === v).effective_from;
  $("diff").innerHTML =
    `<p>${esc(date(a))} 生效　→　${esc(date(b))} 生效</p><h3>共 ${rows.length} 项差异</h3>` +
    rows.join("");
}
function audit() {
  const c = scenario(),
    s = result();
  const reasons = {
    region_not_in_checklist_table: "服务地区未收录",
    before_first_version: "早于首版生效日",
    unreadable_items: "数量、版本或清晰度待核",
    transfer_conflict: "调动信息与确认状态待核",
    upstream_unresolved: "上游未决，隐藏清单",
    invalid_review_result: "复核结论与当前草稿不符",
    independent_check_failed: "复核不一致，拦截草稿",
  };
  return (
    `<div class="pad"><div class="between"><h2>本案决策记录</h2><button data-action="receipt">${icon("download")}导出回执</button></div>
    <p>客户总部在${esc(c.hq)}，按服务地区${esc(c.region)}和入职日期选版。</p>` +
    steps
      .map((name, i) => {
        const r = s.steps[i];
        const results = [
          "锁定 " + esc(c.version),
          "逐项核对完成",
          c.impact.transfer_found ? esc(c.impact.before_version + " → " + c.version) : "无调动记录",
          "候选草稿生成完成",
          "独立复核通过，必交缺项 " + s.ids.length + " 项",
        ];
        const message = !r ? "区域版本未锁定，跳过" : r.status === "ok"
          ? results[i] : esc(reasons[r.reason] || r.reason || "待核实");
        return `<div class="event"><b>Agent ${i + 1} · ${name}</b><small>${owners[i]}　${message}</small></div>`;
      })
      .join("") +
    "<h3>人工操作 · DESK-01</h3>" +
    (rec()
      .history.map(
        (h) =>
          `<div class="event">${esc(h.action)}<small>${esc(h.at)} · ${esc(h.after)}</small></div>`,
      )
      .join("") || "<p>尚未进行人工操作。</p>") +
    "<p>回执含当前数量、数据指纹和输出，可在 Python 中重算。人工操作记录仅供演练。</p></div>"
  );
}
function side() {
  const c = scenario(),
    s = result(),
    pending = c.rows.filter((r) => state(r) === "待核");
  const waiting = s.status !== "notice_ready",
    region = !c.version;
  const hold = region
    ? "请先向区域负责人确认适用清单。"
    : pending.length
      ? "还有 " + pending.length + " 项材料待核实，暂不列出补件明细。"
      : s.steps[2]?.status !== "ok"
        ? "调动信息待确认，暂不列出补件明细。"
        : "请在审计记录中查看未决原因。";
  const action = pending.length
    ? `<button class="primary full" data-item="${c.rows.indexOf(pending[0])}">复核${esc(pending[0].name)} ${icon("arrow")}</button>`
    : '<button class="full" data-tab="2">查看核对依据</button>';
  return (
    `<article><div class="between"><h2>一次告知草稿</h2>${chip(waiting ? "暂缓出具" : "仅供复核", waiting ? "neutral" : "")}</div>` +
    (waiting
      ? `<div class="frame">${art}<h2>正在核实</h2><p>${hold}</p></div>${action}`
      : `<div class="paper">${esc(s.draft)}</div><button class="primary full" data-action="draft">${icon("download")}下载草稿</button>`) +
    `</article><article><div class="between"><h2>处理进度</h2><button class="plain" data-tab="2">查看记录 ${icon("arrow", 14)}</button></div><ol class="timeline">` +
    steps
      .map((name, i) => {
        const r = s.steps[i],
          ok = r?.status === "ok";
        const label = ok ? ["已锁定", "已核对", "已核对", "已生成", "已通过"][i]
          : !r ? "已跳过" : i === 3 ? "已暂缓"
          : i === 4 ? (r.reason === "upstream_unresolved" ? "待上游" : "已拦截") : "待确认";
        const tone = ok ? "ok" : !r || i === 3 || (i === 4 && r.reason === "upstream_unresolved") ? "neutral" : "warn";
        const title = i === 4 ? `<span>Agent 5 · ${name}<small class="review-owner">${owners[i]}</small></span>` : name;
        return `<li><span class="step ${tone}">${ok ? icon("tick", 15) : i + 1}</span>${title}<small>${label}</small></li>`;
      })
      .join("") +
    "</ol></article>"
  );
}
function draw(update = false) {
  const c = scenario();
  queue();
  $("title").innerHTML =
    `<div class="between"><div class="line"><h1>${esc(c.code)}　<span>${esc(route(c))}</span></h1>${chip(...status())}</div><button data-action="reset" ${Object.keys(rec().counts).length ? "" : "disabled"}>${icon("reset", 15)}重置本案</button></div>
    <div class="meta"><span>入职日期 <b>${esc(c.day)}</b></span><span>服务地区 <b>${esc(c.region)}</b></span><span>清单版本 <b>${esc(c.version || "待确认")}</b></span>${c.effective ? `<span>生效日 <b>${esc(c.effective)}</b></span>` : ""}</div>`;
  $("tabs").innerHTML = tabs
    .map(
      (t, i) =>
        `<button data-tab="${i}" aria-pressed="${tab === i}">${t}${!i && c.rows.length ? `<span class="num">${c.rows.length}</span>` : ""}</button>`,
    )
    .join("");
  if (tab === 1) compare();
  else $("content").innerHTML = tab === 0 ? material() : audit();
  $("right").innerHTML = side();
  $("right").classList.toggle("updated", update);
}
function openDialog(title, content) {
  $("heading").textContent = title;
  $("detail").innerHTML = content;
  document.querySelector("dialog").showModal();
}
function review(i) {
  const c = scenario(),
    r = c.rows[i],
    id = r.item_id,
    options = c.controls[id],
    n = rec().counts[id] ?? -1;
  const spec = catalog(c.version).find((x) => x.item_id === id);
  const fields = [
    ["清单依据", c.version + " · " + id],
    ["规格", spec.format],
    ["提交记录", r.match.file || "暂无记录"],
    ["初核", r.note || "未找到匹配材料"],
    ["规则", r.rule],
  ];
  let html =
    "<dl>" +
    fields.map(([a, b]) => `<dt>${a}</dt><dd>${esc(b)}</dd>`).join("") +
    "</dl>";
  if (options) {
    const label = (x) =>
      x === -1
        ? "保留初核结果"
        : x === 0
          ? "核实无有效材料，需补交"
          : x === r.quantity
            ? "已核实齐全（" + x + "）"
            : "已核实 " + x + "，还差 " + (r.quantity - x);
    html += `<p>演练中模拟顾问核对原件或登记补交。仅记录确认后的数量。</p><label>有效数量<select id="quantity">${options.map((x) => `<option value="${x}" ${x === n ? "selected" : ""}>${label(x)}</option>`).join("")}</select></label><button class="full primary" id="save" disabled>确认并重新核对</button>`;
  }
  openDialog(r.name, html);
  if (options) {
    $("quantity").onchange = () => {
      $("save").disabled = Number($("quantity").value) === n;
    };
    $("save").onclick = () => {
      const x = Number($("quantity").value);
      if (!options.includes(x) || x === n) return;
      if (x === -1) delete rec().counts[id];
      else rec().counts[id] = x;
      record(
        r.name +
          " · " +
          (n === -1 ? "初核" : n) +
          " → " +
          (x === -1 ? "初核" : x),
      );
      closeDialog();
      draw(true);
      const focus =
        document.querySelector('.item[data-item="' + i + '"]') ||
        $("tabs").children[tab];
      focus.focus({ preventScroll: true });
      say("已重新核对 · " + status()[0]);
    };
  }
}
function record(action) {
  rec().history.push({
    at: new Date().toLocaleString("zh-CN", { hour12: false }),
    action,
    after: status()[0],
  });
}
function closeDialog() {
  document.querySelector("dialog").close();
}
function download(suffix, body, type) {
  const url = URL.createObjectURL(new Blob([body], { type })),
    a = document.createElement("a");
  a.href = url;
  a.download = scenario().code + "-" + suffix;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1500);
}
function choose(i) {
  current = i;
  tab = 0;
  draw();
  window.scrollTo(0, 0);
}
$("casePick").onchange = (e) => choose(Number(e.target.value));
$("query").oninput = $("filter").onchange = queue;
$("query").parentElement.insertAdjacentHTML("afterbegin", icon("search"));
$("close").innerHTML = icon("close", 20);
$("close").onclick = closeDialog;
$("help").onclick = () =>
  openDialog(
    "三分钟演示",
    `<p><b>1　打开 E1001</b>，在“版本对照”查看照片数量、社保月份和银行卡要求的变化。</p><p><b>2　模拟复核</b>，把照片有效数量选为 1，合同选为已核实齐全。查看成员 D 何炎锋负责的 Agent 5 如何核对版本、数量与正文，再一次列齐三项补件。再点缺件登记补交。</p><p><b>3　切换 E1002、E1003 和 E1009</b>，分别验证选交不催、无版本短路和调动未确认。</p><p>本页使用 Python 预计算的合成案例。刷新会清除本次操作，可在“审计记录”导出回执。工作台只供顾问演练，请勿将整页或内部回执转交员工。</p>`,
  );
document.addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  const d = b.dataset,
    c = scenario();
  if (d.case != null) choose(Number(d.case));
  if (d.item != null) review(Number(d.item));
  if (d.tab != null) {
    tab = Number(d.tab);
    draw();
    $("tabs").children[tab].focus({ preventScroll: true });
    if (innerWidth <= 780) $("tabs").scrollIntoView();
  }
  if (d.action === "clear") {
    $("query").value = $("filter").value = "";
    queue();
  }
  if (d.action === "reset") {
    rec().counts = {};
    record("恢复初核结果");
    draw();
    say("本案已重置，操作记录已保留");
  }
  if (d.action === "draft" && result().draft)
    download("草稿.txt", result().draft, "text/plain;charset=utf-8");
  if (d.action === "receipt")
    download(
      "复核回执.json",
      JSON.stringify(
        {
          code: c.code,
          version: c.version,
          source: c.source,
          ...rec(),
          result: result(),
        },
        null,
        2,
      ),
      "application/json",
    );
});
draw();
