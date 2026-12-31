'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { runAgent4 } = require('../../agents/notice-draft/agent4');
const scenario = require('../../data/notice-draft/scenarios');

function assertPending(output, expectedCode) {
  assert.equal(output.status, 'pending');
  assert.equal(output.draft, '正在核实');
  assert.deepEqual(output.rows, []);
  assert.deepEqual(output.audit.missingIds, []);
  assert.equal(output.review, true);
  if (expectedCode) {
    assert.equal(output.audit.code, expectedCode);
  }
}

test('总部上海、服务地苏州：按苏州版逐条标注编号与版本，不修改输入', () => {
  const input = scenario(0);
  const snapshot = structuredClone(input);
  const output = runAgent4(input);

  assert.deepEqual(input, snapshot);
  assert.equal(output.status, 'draft');
  assert.equal(output.review, false);
  assert.deepEqual(output.audit.missingIds, ['M02', 'M03']);
  assert.equal(output.rows[1].added, true);
  for (const row of output.rows) {
    assert.ok(output.draft.includes(`${row.name}（编号 ${row.id}，依据版本 SZ-2026.2）`));
  }
  assert.match(output.draft, /不构成入职结论/);
  assert.doesNotMatch(output.draft, /上海|E021|可以入职|M04/);
});

test('生效前一天接受旧版，拦截提前传入的新版', () => {
  const input = scenario(0);
  for (const part of [input.route, input.materials, input.changes]) {
    part.asOf = '2026-06-30';
  }
  input.changes.transferDate = '2026-06-30';
  assertPending(runAgent4(input), 'BAD_DATE');

  for (const part of [input.route, input.materials, input.changes]) {
    Object.assign(part, { version: 'SZ-2026.1', effective: '2026-01-01' });
  }
  assert.match(runAgent4(input).draft, /依据版本 SZ-2026\.1/);
});

test('生效日当天接受新版本', () => {
  assert.equal(runAgent4(scenario(0)).status, 'draft');
});

for (const [index, title] of ['模糊材料待核', '调动生效日缺失', '地区版本未定', '清单版本混用'].entries()) {
  test(title, () => {
    assertPending(runAgent4(scenario(index + 1)));
  });
}

test('多轮补件 2 -> 1 -> 0，按当前快照重新计算且不输出越权结论', () => {
  const outputs = [0, 5, 6].map((idx) => runAgent4(scenario(idx)));
  assert.deepEqual(outputs.map((item) => item.audit.missingIds), [['M02', 'M03'], ['M03'], []]);
  assert.doesNotMatch(outputs[1].draft, /M02/);
  assert.match(outputs[2].draft, /没有需要补交/);
  assert.doesNotMatch(outputs[2].draft, /可以入职/);
});

for (const action of ['帮我直接把入职办了', '这人有用工风险吗', 'send']) {
  test(`拒绝越权动作：${action}`, () => {
    const output = runAgent4({ ...scenario(0), action });
    assert.equal(output.status, 'refused');
    assert.equal(output.audit.code, 'OUT_OF_SCOPE');
    assert.equal(output.review, true);
    assert.deepEqual(output.rows, []);
  });
}

for (const pathKey of ['route', 'materials', 'changes']) {
  test(`上游 ${pathKey} 失败或缺失时降级为正在核实`, () => {
    const input = scenario(0);
    input[pathKey].status = 'failed';
    assertPending(runAgent4(input));

    delete input[pathKey];
    assertPending(runAgent4(input));
  });
}

const invalidCases = {
  批次不一致: (x) => { x.materials.run = 'R002'; },
  员工编号不一致: (x) => { x.changes.employee = 'E022'; },
  版本号缺失: (x) => { delete x.route.version; },
  非法日期: (x) => { x.route.asOf = '2026-02-30'; },
  新增条目未核对: (x) => { x.materials.items.pop(); },
  取消项与现行目录冲突: (x) => { x.changes.removed.push('M01'); },
  新增项不在现行目录: (x) => { x.changes.added.push('M09'); },
  材料条目编号重复: (x) => { x.materials.items.push({ id: 'M02', state: '有' }); },
  目录缺少条目编号: (x) => { delete x.route.catalog[0].id; },
  材料状态非法: (x) => { x.materials.items[0].state = '疑似有'; },
  现行目录为空: (x) => { x.route.catalog = []; },
  调动差异字段缺失: (x) => { delete x.changes.added; },
  未知材料编号: (x) => { x.materials.items.push({ id: 'M05', state: '缺' }); },
};

for (const [caseName, mutate] of Object.entries(invalidCases)) {
  test(caseName, () => {
    const input = scenario(0);
    mutate(input);
    assertPending(runAgent4(input));
  });
}

test('空输入与非法类型均降级为正在核实', () => {
  for (const badInput of [null, undefined, [], {}, { action: '' }, 'invalid']) {
    assertPending(runAgent4(badInput), 'INVALID_INPUT');
  }
});

test('取消项即使历史状态为缺也不催交，且乱序输入仍按目录顺序输出', () => {
  const input = scenario(0);
  input.materials.items.reverse().push({ id: 'M04', state: '缺' });
  assert.deepEqual(runAgent4(input).audit.missingIds, ['M02', 'M03']);
});

test('调动新增项已提交不催交，无调动场景正常通过', () => {
  const input = scenario(0);
  input.materials.items[2].state = '有';
  assert.deepEqual(runAgent4(input).audit.missingIds, ['M02']);

  Object.assign(input.changes, { type: 'none', added: [], removed: [], transferDate: null });
  assert.equal(runAgent4(input).status, 'draft');
});

test('重复执行结果一致，不产生重复缺项', () => {
  const input = scenario(0);
  const first = runAgent4(input);
  const second = runAgent4(input);
  assert.deepEqual(first, second);
});

test('支持含顿号和斜杠的常见中文材料名', () => {
  const input = scenario(0);
  input.route.catalog[1].name = '身份证/护照及学历、学位证书';
  const output = runAgent4(input);
  assert.equal(output.status, 'draft');
  assert.ok(output.draft.includes('身份证/护照及学历、学位证书'));
});

test('人工改判标记透传，缺失时返回 null', () => {
  const input = scenario(0);
  input.manualOverride = true;
  assert.equal(runAgent4(input).audit.manualOverride, true);

  delete input.manualOverride;
  assert.equal(runAgent4(input).audit.manualOverride, null);
});

test('兼容主仓库 docs/03 统一信封输入格式', () => {
  const envelopeInput = {
    employee: { emp_code: 'E1001', service_region: '苏州', client_hq_region: '上海', onboarding_date: '2026-04-10' },
    checklist: {
      region: '苏州',
      version: 'SZ-2026.1',
      effective_from: '2026-03-01',
      reference_date: '2026-04-10',
      items: [
        { item_id: 'ID_CARD', name: '身份证复印件' },
        { item_id: 'PHOTO', name: '一寸证件照' },
      ],
    },
    upstream: {
      agent1_region_match: { status: 'ok', data: {} },
      agent2_material_check: {
        status: 'ok',
        data: {
          version: 'SZ-2026.1',
          items: [
            { item_id: 'ID_CARD', state: '有' },
            { item_id: 'PHOTO', state: '缺' },
          ],
        },
      },
      agent3_change_impact: {
        status: 'ok',
        data: { transfer_found: false, added_item_ids: [], removed_item_ids: [] },
      },
    },
  };
  const output = runAgent4(envelopeInput);
  assert.equal(output.status, 'draft');
  assert.deepEqual(output.audit.missingIds, ['PHOTO']);
  assert.match(output.draft, /一寸证件照（编号 PHOTO，依据版本 SZ-2026\.1）/);
});
