'use strict';
// 纯函数，只从选定版本的目录读取显示名称。
const NoticeSkill = (() => {
  function check(condition, code) {
    if (!condition) throw new Error(code);
  }
  const token = x => typeof x === 'string' && /^[A-Za-z0-9_][A-Za-z0-9_.-]{0,47}$/.test(x);
  const label = x => typeof x === 'string' && /^[\u3400-\u9fffA-Za-z0-9（）()· -]{1,48}$/.test(x) && x.trim() === x && x.length > 0;
  const date = x => typeof x === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(x)
    && Number.isFinite(Date.parse(x)) && new Date(x).toISOString().startsWith(x);
  function unique(ids, code) {
    check(Array.isArray(ids) && ids.every(token) && new Set(ids).size === ids.length, code);
    return new Set(ids);
  }
  function reconcile({route:r, materials:m, changes:c}) {
    for (const [name, part] of [['ROUTE',r],['MATERIALS',m],['CHANGES',c]]) {
      check(part?.status === 'resolved', name+'_PENDING');
    }
    check(token(r.employee) && token(r.run) && token(r.version) && label(r.region), 'BAD_ROUTE');
    check(date(r.asOf) && date(r.effective) && r.effective <= r.asOf, 'BAD_DATE');
    for (const part of [m,c]) {
      check(['employee','run','region','version','asOf','effective'].every(k=>part[k]===r[k]), 'CONTEXT_MISMATCH');
    }
    check(Array.isArray(r.catalog) && r.catalog.length && r.catalog.every(i=>label(i?.name)), 'BAD_CATALOG');
    const current = unique(r.catalog.map(i=>i.id),'BAD_CATALOG');
    const added = unique(c.added,'BAD_CHANGE');
    const removed = unique(c.removed,'BAD_CHANGE');
    check(c.type === 'transfer' || c.type === 'none','BAD_CHANGE');
    if (c.type === 'transfer') {
      check(date(c.transferDate) && c.transferDate <= r.asOf, 'TRANSFER_DATE');
    } else check(!added.size && !removed.size && c.transferDate == null,'BAD_CHANGE');
    check([...added].every(id=>current.has(id)) && [...removed].every(id=>!current.has(id)), 'CHANGE_CONFLICT');
    check(Array.isArray(m.items), 'BAD_ITEMS');
    unique(m.items.map(i=>i?.id),'BAD_ITEMS');
    const states = new Map();
    for (const item of m.items) {
      check(current.has(item.id) || removed.has(item.id),'UNKNOWN_ITEM');
      check(item.state==='有' || item.state==='缺','ITEM_PENDING');
      states.set(item.id,item.state);
    }
    check(r.catalog.every(i=>states.has(i.id)), 'INCOMPLETE');
    return r.catalog.filter(i=>states.get(i.id)==='缺')
      .map(({id,name})=>({id,name,version:r.version,added:added.has(id)}));
  }
  function render(r, rows) {
    const base = r.region+'服务地区清单 '+r.version+'（'+r.effective+' 生效）';
    if (!rows.length) return '您好！按'+base+'核对，本次没有需要补交的材料。';
    return ['您好！按'+base+'核对，请一次补齐以下 '+rows.length+' 项材料：',
      ...rows.map((x,i)=>(i+1)+'. '+x.name+'（编号 '+x.id+'，依据版本 '+x.version+'）'),
      '如已补交，请联系经办人核对，避免重复提交。'].join('\n');
  }
  return {reconcile,render};
})();
if (typeof module !== 'undefined') module.exports = NoticeSkill;
