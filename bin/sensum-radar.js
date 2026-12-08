#!/usr/bin/env node
'use strict';

const { spawnSync } = require('child_process');
const path = require('path');

const scriptPath = path.join(__dirname, '..', 'radar.py');
const args = process.argv.slice(2);

for (const py of ['python3', 'python']) {
  const res = spawnSync(py, [scriptPath, ...args], { stdio: 'inherit' });
  if (!res.error) {
    process.exit(res.status === null ? 1 : res.status);
  }
}

console.error('Error: Python 3.10+ is required to run sensum-radar.');
process.exit(1);
