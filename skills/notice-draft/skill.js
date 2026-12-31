'use strict';

// 纯函数模块：只读前三路核对结果，不修改输入，显示名称仅来自已锁定版本的目录。
const NoticeSkill = (() => {
  const TOKEN_RE = /^[A-Za-z0-9_][A-Za-z0-9_.-]{0,47}$/;
  const LABEL_RE = /^[\u3400-\u9fffA-Za-z0-9（）()· 、/-]{1,48}$/;
  const ISO_DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
  const CONTEXT_KEYS = ['employee', 'run', 'region', 'version', 'asOf', 'effective'];
  const DRAFT_DISCLAIMER = '本告知为草稿，须经办人确认后发出；仅反映当前材料核对状态，不构成入职结论。';

  class ValidationError extends Error {
    constructor(code) {
      super(code);
      this.name = 'ValidationError';
      this.code = code;
    }
  }

  function assertRule(condition, code) {
    if (!condition) {
      throw new ValidationError(code);
    }
  }

  function isValidToken(value) {
    return typeof value === 'string' && TOKEN_RE.test(value);
  }

  function isValidLabel(value) {
    return typeof value === 'string' && value.length > 0 && value.trim() === value && LABEL_RE.test(value);
  }

  function isValidDate(value) {
    if (typeof value !== 'string' || !ISO_DATE_RE.test(value)) {
      return false;
    }
    const timestamp = Date.parse(value);
    return Number.isFinite(timestamp) && new Date(timestamp).toISOString().startsWith(value);
  }

  function toUniqueIdSet(ids, code) {
    assertRule(Array.isArray(ids) && ids.every(isValidToken), code);
    const idSet = new Set(ids);
    assertRule(idSet.size === ids.length, code);
    return idSet;
  }

  /**
   * 轻量适配主仓库 docs/03-接口与数据约定.md 的信封输入格式：
   * { employee, checklist, upstream: { agent1_region_match, agent2_material_check, agent3_change_impact } }
   */
  function normalizeInput(raw) {
    if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
      return raw;
    }
    if (!raw.upstream || typeof raw.upstream !== 'object') {
      return raw;
    }

    const emp = raw.employee || {};
    const a1 = raw.upstream.agent1_region_match || {};
    const a2 = raw.upstream.agent2_material_check || {};
    const a3 = raw.upstream.agent3_change_impact || {};
    const checklist = raw.checklist || a1.data || {};
    const a2Data = a2.data || {};
    const a3Data = a3.data || {};

    const shared = {
      employee: emp.emp_code,
      run: raw.run_id || 'R_SYNC',
      region: checklist.region,
      version: checklist.version,
      asOf: checklist.reference_date || emp.onboarding_date,
      effective: checklist.effective_from,
    };

    const transferFound = Boolean(a3Data.transfer_found);
    return {
      action: raw.action !== undefined ? raw.action : 'draft',
      headquarters: emp.client_hq_region,
      manualOverride: typeof raw.manualOverride === 'boolean' ? raw.manualOverride : null,
      route: {
        ...shared,
        status: a1.status === 'ok' ? 'resolved' : 'pending',
        catalog: Array.isArray(checklist.items)
          ? checklist.items.map((item) => ({ id: item?.item_id, name: item?.name }))
          : [],
      },
      materials: {
        ...shared,
        version: a2Data.version !== undefined ? a2Data.version : shared.version,
        employee: a2Data.emp_code || a2Data.employee_code || shared.employee,
        status: a2.status === 'ok' ? 'resolved' : 'pending',
        items: Array.isArray(a2Data.items)
          ? a2Data.items.map((item) => ({ id: item?.item_id, state: item?.state }))
          : [],
      },
      changes: {
        ...shared,
        employee: a3Data.emp_code || a3Data.employee_code || shared.employee,
        status: a3.status === 'ok' ? 'resolved' : 'pending',
        type: transferFound ? 'transfer' : 'none',
        transferDate: transferFound ? (a3Data.transfer_date || shared.asOf) : null,
        added: Array.isArray(a3Data.added_item_ids) ? a3Data.added_item_ids : [],
        removed: Array.isArray(a3Data.removed_item_ids) ? a3Data.removed_item_ids : [],
      },
    };
  }

  function reconcile(input) {
    assertRule(input && typeof input === 'object' && !Array.isArray(input), 'INVALID_INPUT');
    const { route, materials, changes } = input;

    // 任一路未决时必须中断，避免向员工发出不完整的补件清单
    for (const [labelKey, part] of [['ROUTE', route], ['MATERIALS', materials], ['CHANGES', changes]]) {
      assertRule(part && typeof part === 'object' && part.status === 'resolved', `${labelKey}_PENDING`);
    }

    assertRule(
      isValidToken(route.employee) && isValidToken(route.run) && isValidToken(route.version) && isValidLabel(route.region),
      'BAD_ROUTE',
    );
    // 生效日当天即适用新版本（effective <= asOf），早于生效日则拦截提前套用
    assertRule(isValidDate(route.asOf) && isValidDate(route.effective) && route.effective <= route.asOf, 'BAD_DATE');

    // 三路必须对应同一员工、同一核对批次、同一地区及同一清单版本，防止跨批次或跨人员混用
    for (const part of [materials, changes]) {
      assertRule(CONTEXT_KEYS.every((key) => part[key] === route[key]), 'CONTEXT_MISMATCH');
    }

    assertRule(Array.isArray(route.catalog) && route.catalog.length > 0, 'BAD_CATALOG');
    assertRule(route.catalog.every((item) => item && typeof item === 'object' && isValidLabel(item.name)), 'BAD_CATALOG');
    const catalogIds = toUniqueIdSet(route.catalog.map((item) => item.id), 'BAD_CATALOG');

    const addedIds = toUniqueIdSet(changes.added, 'BAD_CHANGE');
    const removedIds = toUniqueIdSet(changes.removed, 'BAD_CHANGE');
    assertRule(changes.type === 'transfer' || changes.type === 'none', 'BAD_CHANGE');

    if (changes.type === 'transfer') {
      assertRule(isValidDate(changes.transferDate) && changes.transferDate <= route.asOf, 'TRANSFER_DATE');
    } else {
      assertRule(addedIds.size === 0 && removedIds.size === 0 && changes.transferDate == null, 'BAD_CHANGE');
    }

    // 调动新增项必须属于当前目录，已取消项不得出现在当前目录中
    assertRule(
      [...addedIds].every((id) => catalogIds.has(id)) && [...removedIds].every((id) => !catalogIds.has(id)),
      'CHANGE_CONFLICT',
    );

    assertRule(Array.isArray(materials.items), 'BAD_ITEMS');
    assertRule(materials.items.every((item) => item && typeof item === 'object'), 'BAD_ITEMS');
    toUniqueIdSet(materials.items.map((item) => item.id), 'BAD_ITEMS');

    const itemStates = new Map();
    for (const item of materials.items) {
      assertRule(catalogIds.has(item.id) || removedIds.has(item.id), 'UNKNOWN_ITEM');
      assertRule(item.state === '有' || item.state === '缺', 'ITEM_PENDING');
      itemStates.set(item.id, item.state);
    }

    // 现行目录中的每一项都必须经过核对，防止上游漏核
    assertRule(route.catalog.every((item) => itemStates.has(item.id)), 'INCOMPLETE');

    // 新增材料仅在状态确认为「缺」时才纳入催交，已提交的新增项和已取消项均不催交
    return route.catalog
      .filter((item) => itemStates.get(item.id) === '缺')
      .map(({ id, name }) => ({
        id,
        name,
        version: route.version,
        added: addedIds.has(id),
      }));
  }

  function render(route, rows) {
    const basis = `${route.region}服务地区清单 ${route.version}（${route.effective} 生效）`;
    if (rows.length === 0) {
      return `您好！按${basis}核对，本次没有需要补交的材料。\n（${DRAFT_DISCLAIMER}）`;
    }
    return [
      `您好！按${basis}核对，请一次补齐以下 ${rows.length} 项材料：`,
      ...rows.map((row, index) => `${index + 1}. ${row.name}（编号 ${row.id}，依据版本 ${row.version}）`),
      '如已补交，请联系经办人核对，避免重复提交。',
      `（${DRAFT_DISCLAIMER}）`,
    ].join('\n');
  }

  return { ValidationError, normalizeInput, reconcile, render };
})();

if (typeof module !== 'undefined') {
  module.exports = NoticeSkill;
}
