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
  assert.equal(await prepareAi({ repoRoot: root, run, env: {} }), python);
  assert.equal(attempts, 2);
  assert.deepEqual(calls.find(({ args }) => args.includes('pip')).args,
    ['-m', 'pip', 'install', '-e', path.join(root, 'ai')]);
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
