const { spawn } = require('node:child_process');
const path = require('node:path');
const { constants } = require('node:os');
const { defaultAiPython } = require('./local-ai-python');

const python = process.env.FOCUSLENS_AI_PYTHON || process.env.AI3_PYTHON || process.env.AI2_PYTHON || defaultAiPython();
const web = process.argv[2] === '--web';
const stopOnEof = web && process.platform === 'win32';
const script = web ? 'local_ai_web.py' : 'local_ai.py';
const child = spawn(python, ['-B', path.join(__dirname, script), ...process.argv.slice(web ? 3 : 2),
  ...(stopOnEof ? ['--stop-on-stdin-close'] : [])], {
  cwd: path.resolve(__dirname, '../..'), stdio: [stopOnEof ? 'pipe' : 'inherit', 'inherit', 'inherit'],
});
child.on('error', () => {
  console.error('Set FOCUSLENS_AI_PYTHON to a Python 3.11 environment with the AI dependencies installed.');
  process.exitCode = 1;
});
let deadline;
const forwarders = new Map(['SIGINT', 'SIGTERM'].map(signal => {
  const forward = () => {
    if (stopOnEof) {
      child.stdin.end();
      deadline ??= setTimeout(() => child.kill('SIGKILL'), 8000).unref();
    } else child.kill(signal);
  };
  process.on(signal, forward);
  return [signal, forward];
}));
child.on('exit', (code, signal) => {
  clearTimeout(deadline);
  for (const [name, forward] of forwarders) process.removeListener(name, forward);
  process.exitCode = code ?? (128 + (constants.signals[signal] || 1));
});
