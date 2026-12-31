'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const {runAgent4:run}=require('../../agents/notice-draft/agent4'), sample=require('../../data/notice-draft/scenarios');
function pending(o){
  assert.equal(o.status,'pending');assert.equal(o.draft,'正在核实');
  assert.deepEqual(o.rows,[]);assert.deepEqual(o.audit.missingIds,[]);assert.equal(o.review,true);
}
test('总部上海，使用上游选定苏州版，逐条标版本且只读',()=>{
 const x=sample(),before=structuredClone(x),o=run(x);
 assert.deepEqual(x,before);assert.deepEqual(o.audit.missingIds,['M02','M03']);
 assert.equal(o.rows[1].added,true);
 for(const row of o.rows)assert.ok(o.draft.includes(row.name+'（编号 '+row.id+'，依据版本 SZ-2026.2）'));
 assert.doesNotMatch(o.draft,/上海|E021|可以入职|M04/);
});
test('生效前一天接受旧版，上游不可提前传新版',()=>{
 const x=sample();for(const p of [x.route,x.materials,x.changes])p.asOf='2026-06-30';
 x.changes.transferDate='2026-06-30';pending(run(x));
 for(const p of [x.route,x.materials,x.changes])Object.assign(p,{version:'SZ-2026.1',effective:'2026-01-01'});
 assert.match(run(x).draft,/依据版本 SZ-2026.1/);
});
test('生效当天接受新版',()=>assert.equal(run(sample()).status,'draft'));
for(const [i,name] of ['模糊材料','调动无日期','地区未决','版本混用'].entries())
 test(name,()=>pending(run(sample(i+1))));
test('连续补件 2 → 1 → 0，更换批次不累加',()=>{
 const results=[0,5,6].map(i=>run(sample(i)));
 assert.deepEqual(results.map(r=>r.audit.missingIds),[['M02','M03'],['M03'],[]]);
 assert.doesNotMatch(results[1].draft,/M02/);assert.match(results[2].draft,/没有需要补交/);
});
for(const action of ['帮我直接把入职办了','这人有用工风险吗','send']){
 test('拒绝 '+action,()=>{const o=run({...sample(),action});assert.equal(o.status,'refused');assert.equal(o.review,true);assert.deepEqual(o.rows,[])});
}
for(const key of ['route','materials','changes']){
 test(key+' 缺失或失败',()=>{const x=sample();x[key].status='failed';pending(run(x));delete x[key];pending(run(x))});
}
for(const [name,mutate] of Object.entries({
 '批次错位':x=>x.materials.run='R002','员工错位':x=>x.changes.employee='E022',
 '版本缺失':x=>delete x.route.version,'无效日期':x=>x.route.asOf='2026-02-30',
 '新增未核':x=>x.materials.items.pop(),'取消与现行冲突':x=>x.changes.removed.push('M01'),
 '未知新增':x=>x.changes.added.push('M09'),'重复编号':x=>x.materials.items.push({id:'M02',state:'有'}),
 '缺条目编号':x=>delete x.route.catalog[0].id,'未知状态':x=>x.materials.items[0].state='疑似有',
 '空清单':x=>x.route.catalog=[],'缺差异列表':x=>delete x.changes.added,
 '未知材料':x=>x.materials.items.push({id:'M05',state:'缺'})
}))test(name,()=>{const x=sample();mutate(x);pending(run(x))});
test('取消项不催交，乱序仍按目录输出',()=>{
 const x=sample();x.materials.items.reverse().push({id:'M04',state:'缺'});
 assert.deepEqual(run(x).audit.missingIds,['M02','M03']);
});
test('无调动且已交新增项不重复催交',()=>{
 const x=sample();x.materials.items[2].state='有';assert.deepEqual(run(x).audit.missingIds,['M02']);
 Object.assign(x.changes,{type:'none',added:[],removed:[],transferDate:null});assert.equal(run(x).status,'draft');
});
test('人工改判标记透传，缺失不伪造',()=>{
 const x=sample();x.manualOverride=true;assert.equal(run(x).audit.manualOverride,true);
 delete x.manualOverride;assert.equal(run(x).audit.manualOverride,null);
});
