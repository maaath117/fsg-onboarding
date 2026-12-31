'use strict';
const skill = typeof module !== 'undefined' ? require('../../skills/notice-draft/skill') : NoticeSkill;
function runAgent4(input) {
  const r = input?.route;
  // 仅返回审计字段，不直接写日志。日志器与人工改判记录由底座负责。
  function result(status, draft, code, rows=[]) {
    const audit = {agent:'Agent4',code,missingIds:rows.map(x=>x.id),
      manualOverride:typeof input?.manualOverride==='boolean' ? input.manualOverride : null};
    for (const k of ['run','employee','region','version','effective','asOf']) {
      audit[k] = typeof r?.[k]==='string' ? r[k] : null;
    }
    return {status,draft,rows,review:status!=='draft',audit};
  }
  if (input?.action !== 'draft') {
    return result('refused','仅支持材料核对草稿，其他请求请转人工处理。','OUT_OF_SCOPE');
  }
  try {
    const rows = skill.reconcile(input);
    return result('draft',skill.render(r,rows),rows.length?'MISSING':'CLEAR',rows);
  } catch (err) {
    const code = err.constructor === Error ? err.message : 'INVALID_INPUT';
    return result('pending','正在核实',code);
  }
}
if (typeof module !== 'undefined') {
  module.exports = {runAgent4};
  if (require.main === module) {
    const fs = require('node:fs');
    let input;
    try {
      input = JSON.parse(fs.readFileSync(process.argv[2] || 0,'utf8'));
    } catch {
      console.error('请提供可读取的 UTF-8 JSON 文件或标准输入。');
      process.exit(2);
    }
    console.log(JSON.stringify(runAgent4(input),null,2));
  }
}
