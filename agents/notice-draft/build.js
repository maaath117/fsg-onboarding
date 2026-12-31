const fs=require('node:fs');
const read=f=>fs.readFileSync(__dirname+'/'+f,'utf8');
const code=['../../skills/notice-draft/skill.js','agent4.js','../../data/notice-draft/scenarios.js'].map(read).join('\n');
fs.writeFileSync(__dirname+'/Agent4.html',read('template.html').replace('/*CODE*/',()=>code));
for(let i=0;i<8;i++)fs.writeFileSync(__dirname+'/../../data/notice-draft/'+i+'.json',JSON.stringify(require('../../data/notice-draft/scenarios')(i),null,2));
