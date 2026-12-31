'use strict';

const fs = require('node:fs');
const path = require('node:path');
const scenario = require('../../data/notice-draft/scenarios');

const rootDir = __dirname;
const dataDir = path.resolve(rootDir, '../../data/notice-draft');

function readText(relativePath) {
  return fs.readFileSync(path.resolve(rootDir, relativePath), 'utf8');
}

const bundleCode = [
  '../../skills/notice-draft/skill.js',
  'agent4.js',
  '../../data/notice-draft/scenarios.js',
]
  .map(readText)
  .join('\n');

const template = readText('template.html');
fs.writeFileSync(
  path.join(rootDir, 'Agent4.html'),
  template.replace('/*CODE*/', () => bundleCode),
  'utf8',
);

for (let i = 0; i < 8; i += 1) {
  const outputPath = path.join(dataDir, `${i}.json`);
  fs.writeFileSync(outputPath, `${JSON.stringify(scenario(i), null, 2)}\n`, 'utf8');
}
