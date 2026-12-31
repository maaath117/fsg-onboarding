// 在 Node VM 中执行实际 HTML 的内联脚本，模拟页面事件，不测试 CSS 布局。
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const html=fs.readFileSync(__dirname+'/../../agents/notice-draft/Agent4.html','utf8');
const element=()=>({selectedIndex:0,append(){},replaceChildren(){}});
const els=Object.fromEntries([...html.matchAll(/ id="(\w+)"/g)].map(m=>[m[1],element()]));
vm.runInNewContext(html.split('<script>')[1].split('</script>')[0],{document:{getElementById:id=>els[id],createElement:element}});
for(let i=0;i<8;i++){
 els.pick.selectedIndex=i;els.pick.onchange();
 const o=require('../../agents/notice-draft/agent4').runAgent4(require('../../data/notice-draft/'+i+'.json'));
 assert.equal(els.draft.textContent,o.draft);assert.equal(els.copy.disabled,o.review);
 assert.deepEqual(JSON.parse(els.audit.textContent),o.audit);
}
els.pick.selectedIndex=0;els.reset.onclick();
const valid=els.json.value;
els.json.value='{';els.json.oninput();assert.equal(els.draft.textContent,'正在核实');
els.run.onclick();assert.equal(els.draft.textContent,'正在核实');
els.json.value=valid;els.run.onclick();assert.match(els.draft.textContent,/M03/);
console.log('页面脚本模拟通过：8 个样例、编辑清空、格式错误及恢复。');
