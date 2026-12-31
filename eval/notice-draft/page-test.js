'use strict';

// 在 Node VM 中执行构建后的 Agent4.html 内联脚本，验证 8 组样例、编辑清空与异常恢复逻辑。
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const { runAgent4 } = require('../../agents/notice-draft/agent4');

const htmlPath = path.resolve(__dirname, '../../agents/notice-draft/Agent4.html');
const html = fs.readFileSync(htmlPath, 'utf8');

function createMockElement() {
  return {
    selectedIndex: 0,
    disabled: false,
    textContent: '',
    value: '',
    className: '',
    append() {},
    replaceChildren() {},
  };
}

const elements = Object.fromEntries(
  [...html.matchAll(/ id="(\w+)"/g)].map((match) => [match[1], createMockElement()]),
);

const scriptCode = html.split('<script>')[1].split('</script>')[0];
vm.runInNewContext(scriptCode, {
  document: {
    getElementById: (id) => elements[id],
    createElement: createMockElement,
  },
});

for (let i = 0; i < 8; i += 1) {
  elements.pick.selectedIndex = i;
  elements.pick.onchange();
  const sampleData = require(`../../data/notice-draft/${i}.json`);
  const expected = runAgent4(sampleData);

  assert.equal(elements.draft.textContent, expected.draft);
  assert.equal(elements.copy.disabled, expected.review);
  assert.deepEqual(JSON.parse(elements.audit.textContent), expected.audit);
}

elements.pick.selectedIndex = 0;
elements.reset.onclick();
const validJson = elements.json.value;

elements.json.value = '{';
elements.json.oninput();
assert.equal(elements.draft.textContent, '正在核实');

elements.run.onclick();
assert.equal(elements.draft.textContent, '正在核实');

elements.json.value = validJson;
elements.run.onclick();
assert.match(elements.draft.textContent, /M03/);

console.log('页面脚本校验通过：8 组样例、编辑清空、JSON 异常降级与恢复一致。');
