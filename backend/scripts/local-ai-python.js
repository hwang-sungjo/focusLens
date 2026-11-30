const { statSync } = require('node:fs');
const path = require('node:path');

function managedAiPython(repoRoot, platform = process.platform) {
  const executable = platform === 'win32' ? 'Scripts/python.exe' : 'bin/python';
  return path.join(repoRoot, '.local', 'ai-venv', executable);
}

function defaultAiPython(repoRoot = path.resolve(__dirname, '../..')) {
  const python = managedAiPython(repoRoot);
  return statSync(python, { throwIfNoEntry: false })?.isFile() ? python : 'python3.11';
}

module.exports = { defaultAiPython, managedAiPython };
