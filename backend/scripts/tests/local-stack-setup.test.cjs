const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const { prepareAi } = require('../local-stack-setup');

test('an existing managed environment installs missing camera discovery dependencies', async t => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'focuslens-camera-setup-'));
  t.after(() => fs.rm(root, { recursive: true, force: true }));
  const python = path.join(root, '.local/ai-venv/bin/python');
  await fs.mkdir(path.dirname(python), { recursive: true });
  await fs.writeFile(python, '', { mode: 0o700 });
  const calls = [];
  let attempts = 0;
  const run = async (file, args) => {
    calls.push({ file, args });
    if (args[0] === '-B') {
      attempts++;
      assert.match(args[2], /AVFoundation/);
      assert.match(args[2], /4\.11/);
      assert.doesNotMatch(args[2], /VideoCapture/);
      if (attempts === 1) throw new Error('AVFoundation is not installed');
    }
  };
  assert.equal(await prepareAi({ repoRoot: root, run, env: {}, platform: 'darwin' }), python);
  assert.equal(attempts, 2);
  assert.deepEqual(calls.find(({ args }) => args.includes('pip')).args,
    ['-m', 'pip', 'install', '-e', path.join(root, 'ai')]);
});

for (const hasLauncher of [true, false]) {
  const base = hasLauncher ? 'py' : 'python';
  test(`Windows creates a project x64 3.11 venv using ${base}`, async t => {
    const root = await fs.mkdtemp(path.join(os.tmpdir(), 'focuslens win setup-'));
    t.after(() => fs.rm(root, { recursive: true, force: true }));
    const venv = path.join(root, '.local', 'ai-venv');
    const python = path.join(venv, 'Scripts', 'python.exe');
    const calls = [];
    let probes = 0;
    const run = async (file, args) => {
      calls.push({ file, args });
      if (!hasLauncher && file === 'py') throw new Error('py not on PATH');
      if (args[0] === '-B' && ++probes === 1) throw new Error('fresh venv');
    };
    assert.equal(await prepareAi({ repoRoot: root, platform: 'win32', run, env: {} }), python);
    const checks = calls.filter(({ args }) => args.includes('-c') && args[0] !== '-B');
    assert.deepEqual(checks.map(({ file }) => file), hasLauncher ? ['py', python] : ['py', 'python', python]);
    assert(checks.every(({ args }) => args.at(-1).includes('win-amd64') && args.at(-1).includes('(3, 11)')));
    const creation = calls.find(({ args }) => args.includes('venv'));
    assert.equal(creation.file, base);
    assert.deepEqual(creation.args, [...(hasLauncher ? ['-3.11'] : []), '-m', 'venv', venv]);
    assert.deepEqual(calls.find(({ args }) => args.includes('pip')), {
      file: python, args: ['-m', 'pip', 'install', '-e', path.join(root, 'ai')],
    });
    assert.equal(probes, 2);
    const nativeImports = calls.find(({ args }) => args[0] === '-B').args[2];
    assert.match(nativeImports, /cv2_enumerate_cameras/);
    assert.match(nativeImports, /winrt\.windows\.devices\.enumeration/);
    assert.doesNotMatch(nativeImports, /fcntl|AVFoundation|VideoCapture/);
  });
}

test('Windows requires a compatible interpreter before creating the venv', async t => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'focuslens-win-arch-'));
  t.after(() => fs.rm(root, { recursive: true, force: true }));
  const calls = [];
  await assert.rejects(prepareAi({
    repoRoot: root, env: {}, platform: 'win32',
    run: async (file, args) => {
      calls.push(file);
      assert(args.includes('-c'));
      throw new Error('incompatible architecture');
    },
  }), /Windows x64 Python 3.11/);
  assert.deepEqual(calls, ['py', 'python']);
});

test('Windows reuses a ready managed or explicitly configured interpreter', async t => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'focuslens-win-python-'));
  t.after(() => fs.rm(root, { recursive: true, force: true }));
  const managed = path.join(root, '.local', 'ai-venv', 'Scripts', 'python.exe');
  await fs.mkdir(path.dirname(managed), { recursive: true });
  await fs.writeFile(managed, '');
  const override = path.join(root, 'custom environment', 'python.exe');
  for (const env of [{}, { FOCUSLENS_AI_PYTHON: override, AI3_PYTHON: managed }]) {
    const files = [];
    const result = await prepareAi({ repoRoot: root, platform: 'win32', env, run: async (file) => files.push(file) });
    assert.equal(result, env.FOCUSLENS_AI_PYTHON || managed);
    assert.deepEqual(files, [result, result]);
  }
});

test('a configured environment with missing dependencies receives installation guidance', async () => {
  const calls = [];
  await assert.rejects(prepareAi({
    repoRoot: '/tmp/focuslens-setup-test', env: { FOCUSLENS_AI_PYTHON: '/custom/python' },
    run: async (_file, args) => {
      calls.push(args);
      if (args[0] === '-B') throw new Error('missing camera dependencies');
    },
  }), /pip install -e/);
  assert.equal(calls.some(args => args.includes('pip')), false);
});
