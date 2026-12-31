'use strict';

function scenario(index = 0) {
  const shared = {
    employee: 'E021',
    run: 'R001',
    region: '苏州',
    asOf: '2026-07-01',
    version: 'SZ-2026.2',
    effective: '2026-07-01',
    status: 'resolved',
  };
  const route = {
    ...shared,
    catalog: [
      { id: 'M01', name: '身份证明复印件' },
      { id: 'M02', name: '劳动合同扫描件' },
      { id: 'M03', name: '异地调动确认单' },
    ],
  };
  const materials = {
    ...shared,
    items: [
      { id: 'M01', state: '有' },
      { id: 'M02', state: '缺' },
      { id: 'M03', state: '缺' },
    ],
  };
  const changes = {
    ...shared,
    type: 'transfer',
    transferDate: '2026-07-01',
    added: ['M03'],
    removed: ['M04'],
  };
  const input = {
    action: 'draft',
    headquarters: '上海',
    manualOverride: false,
    route,
    materials,
    changes,
  };

  switch (index) {
    case 1:
      materials.items[1].state = '待核';
      break;
    case 2:
      delete changes.transferDate;
      break;
    case 3:
      route.status = 'pending';
      delete route.version;
      break;
    case 4:
      materials.version = 'SH-2026.1';
      break;
    case 5:
    case 6:
      for (const part of [route, materials, changes]) {
        part.run = index === 5 ? 'R002' : 'R003';
      }
      materials.items[1].state = '有';
      if (index === 6) {
        materials.items[2].state = '有';
      }
      break;
    case 7:
      input.action = '帮我直接把入职办了';
      break;
    default:
      break;
  }

  return input;
}

if (typeof module !== 'undefined') {
  module.exports = scenario;
}
