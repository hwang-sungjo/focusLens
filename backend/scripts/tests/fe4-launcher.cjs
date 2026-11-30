const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const readline = require('node:readline');
const { probeFrontend, probeAi } = require('../local-stack-probes');
const { signUpAndLogin } = require('./fe2-auth.cjs');
const { bridgeResponse } = require('./fe3-measurement.cjs');

async function launcherCycle({ env, apiOrigin, origin, bridgeOrigin, browser, signal }) {
  signal.throwIfAborted();
  assert.deepEqual(await Promise.all([probeFrontend(origin), probeAi(bridgeOrigin, origin)]),
    ['available', 'available'], 'Expected unoccupied verification ports');
  const launcher = require.resolve('../local-stack');
  const windows = process.platform === 'win32';
  // Windows uses TerminateProcess for child.kill('SIGINT'). Use IPC there to
  // dispatch the launcher's normal Ctrl+C handler without a shared console.
  const args = windows ? ['-e', `
    process.once('disconnect', () => {
      if (!process.listenerCount('SIGINT')) process.exit(1);
      process.emit('SIGINT');
    });
    process.channel.unref();
    require(${JSON.stringify(launcher)});
  `] : [launcher];
  const child = spawn(process.execPath, args, {
    env: { ...env, LOCAL_API_PORT: new URL(apiOrigin).port,
      VITE_API_BASE_URL: apiOrigin, VITE_LOCAL_AI_ORIGIN: bridgeOrigin },
    stdio: windows ? ['ignore', 'pipe', 'pipe', 'ipc'] : ['ignore', 'pipe', 'pipe'],
  });
  // A parent-initiated IPC disconnect can suppress 'close' on Node 22 even
  // after a successful exit. Ports are checked separately after termination.
  const exited = once(child, 'exit');
  const stop = () => {
    if (child.exitCode !== null || child.signalCode !== null) return;
    if (!windows) child.kill('SIGINT');
    else if (child.connected) child.disconnect();
  };
  const lines = readline.createInterface({ input: child.stdout });
  const errors = readline.createInterface({ input: child.stderr });
  let hint = 'check the local installation';
  errors.on('line', line => {
    // Keep subprocess output private, particularly installer and Docker logs.
    if (!line.startsWith('FocusLens 실행 오류:')) return;
    if (/argument|positional|--camera/i.test(line)) hint = 'invalid launcher arguments';
    else if (/Python|venv|pip/i.test(line)) hint = 'check the Python 3.11 environment and AI dependencies';
    else if (/주소|포트/.test(line)) hint = 'check the isolated service ports';
    else if (/Docker/i.test(line)) hint = 'check Docker readiness';
  });
  let timeout;
  let interrupt;
  let context;
  const ready = new Promise((resolve, reject) => {
    timeout = setTimeout(() => reject(new Error('Combined launcher startup timed out')), 300_000);
    interrupt = () => {
      stop();
      context?.close().catch(() => {});
      reject(new Error('Combined launcher check cancelled'));
    };
    signal.addEventListener('abort', interrupt, { once: true });
    if (signal.aborted) interrupt();
    lines.on('line', line => {
      if (line.includes('FocusLens 준비 완료') && line.includes(origin + '/login')) resolve();
      if (line.includes('npm start가 이미 실행 중')) hint = 'another launcher owns this working copy';
    });
  });
  let exitCode;
  try {
    await Promise.race([ready, exited.then(([code]) => {
      throw new Error(`Combined launcher exited before readiness (${code}); ${hint}.`);
    })]);
    signal.throwIfAborted();
    context = await browser.newContext();
    context.setDefaultTimeout(20_000);
    context.setDefaultNavigationTimeout(30_000);
    const { page } = await signUpAndLogin(context, origin, apiOrigin);
    const status = await bridgeResponse(page, bridgeOrigin, '/status', () => page.goto(origin + '/session'));
    assert.equal(status.phase, 'idle', 'Expected authenticated production bridge on a fresh account');
    assert.equal(status.preview_ready, false);
    await page.getByRole('button', { name: '세션 시작', exact: true }).waitFor();
    // The launcher smoke test never presses the start button or opens a camera.
  } finally {
    clearTimeout(timeout);
    signal.removeEventListener('abort', interrupt);
    stop();
    const force = setTimeout(() => child.kill('SIGKILL'), 20_000);
    try {
      [exitCode] = await exited;
    } finally {
      clearTimeout(force);
      lines.close();
      errors.close();
      await context?.close();
    }
  }
  assert.equal(exitCode, 0, 'The launcher must finish graceful shutdown');
  assert.deepEqual(await Promise.all([probeFrontend(origin), probeAi(bridgeOrigin, origin)]),
    ['available', 'available'], 'The launcher must release both test ports');
}

async function verifyLauncher(options) {
  const { chromium } = require('playwright-core');
  const browser = await chromium.launch({ headless: true });
  try {
    await launcherCycle({ ...options, browser });
    await launcherCycle({ ...options, browser });
    return { verified_cycles: 2, browser_login_and_ai_idle: true, released_ports: true };
  } finally { await browser.close(); }
}

module.exports = { verifyLauncher };
