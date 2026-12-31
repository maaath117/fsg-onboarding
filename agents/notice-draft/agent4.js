'use strict';

const skill = typeof module !== 'undefined' ? require('../../skills/notice-draft/skill') : NoticeSkill;

function runAgent4(rawInput) {
  const isObject = rawInput !== null && typeof rawInput === 'object' && !Array.isArray(rawInput);
  const input = isObject ? skill.normalizeInput(rawInput) : null;
  const route = input && typeof input.route === 'object' ? input.route : null;

  // 仅返回结构化审计字段，实际落盘与人工改判记录由编排底座负责。
  function buildResult(status, draft, code, rows = []) {
    const audit = {
      agent: 'Agent4',
      code,
      missingIds: rows.map((row) => row.id),
      manualOverride: typeof input?.manualOverride === 'boolean' ? input.manualOverride : null,
    };
    for (const key of ['run', 'employee', 'region', 'version', 'effective', 'asOf']) {
      audit[key] = typeof route?.[key] === 'string' ? route[key] : null;
    }
    return {
      status,
      draft,
      rows,
      review: status !== 'draft',
      audit,
    };
  }

  if (!input) {
    return buildResult('pending', '正在核实', 'INVALID_INPUT');
  }

  // 缺少 action 属于输入不完整，按未决降级；显式传入非 draft 动作才按越权拒绝。
  if (input.action === undefined || input.action === null || input.action === '') {
    return buildResult('pending', '正在核实', 'INVALID_INPUT');
  }
  if (input.action !== 'draft') {
    return buildResult('refused', '仅支持材料核对草稿，其他请求请转人工处理。', 'OUT_OF_SCOPE');
  }

  try {
    const rows = skill.reconcile(input);
    const code = rows.length > 0 ? 'MISSING' : 'CLEAR';
    return buildResult('draft', skill.render(route, rows), code, rows);
  } catch (err) {
    const code = err instanceof skill.ValidationError ? err.code : 'INVALID_INPUT';
    return buildResult('pending', '正在核实', code);
  }
}

if (typeof module !== 'undefined') {
  module.exports = { runAgent4 };
  if (require.main === module) {
    const fs = require('node:fs');
    let parsedInput;
    try {
      parsedInput = JSON.parse(fs.readFileSync(process.argv[2] || 0, 'utf8'));
    } catch {
      console.error('请提供可读取的 UTF-8 JSON 文件或标准输入。');
      process.exit(2);
    }
    console.log(JSON.stringify(runAgent4(parsedInput), null, 2));
  }
}
