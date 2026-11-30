const fs = require('node:fs');
const path = require('node:path');
const { managedAiPython } = require('./local-ai-python');

function frontendInstalled(frontend) {
  const expected = JSON.parse(fs.readFileSync(path.join(frontend, 'package-lock.json'), 'utf8'));
  let installed;
  try {
    installed = JSON.parse(fs.readFileSync(path.join(frontend, 'node_modules/.package-lock.json'), 'utf8'));
  } catch (error) {
    if (error.code === 'ENOENT' || error instanceof SyntaxError) return false;
    throw error;
  }
  if (!installed?.packages || expected.lockfileVersion !== installed.lockfileVersion) return false;
  if (!fs.existsSync(path.join(frontend, 'node_modules/vite/bin/vite.js'))) return false;
  return Object.entries(expected.packages).every(([location, pkg]) => {
    if (!location) return true; // The installed lock omits the root package.
    const actual = installed.packages[location];
    if (!actual) return Boolean(pkg.optional);
    return actual.version === pkg.version && actual.integrity === pkg.integrity
      && fs.existsSync(path.join(frontend, location, 'package.json'));
  });
}

async function prepareFrontend({ repoRoot, run }) {
  const frontend = path.join(repoRoot, 'frontend');
  if (frontendInstalled(frontend)) return;
  console.log('프런트엔드 의존성을 설치합니다.');
  const args = ['ci', '--prefix', frontend, '--include=dev', '--include=optional'];
  // Invoking npm's JS entry also works on Windows, where npm.cmd needs a shell.
  const cli = process.env.npm_execpath || path.join(path.dirname(process.execPath), 'node_modules/npm/bin/npm-cli.js');
  if (fs.existsSync(cli)) {
    await run(process.execPath, [cli, ...args]);
  } else {
    await run('npm', args);
  }
}

function dependencyProbe(platform) {
  const imports = [
    'import cv2, httpx',
    'from focuslens_ai.mediapipe_runner import FaceLandmarkerRunner',
    'assert cv2.__version__.startswith("4.11.")',
  ];
  if (platform === 'win32') {
    imports.push('from cv2_enumerate_cameras import enumerate_cameras',
      'from winrt.runtime import ApartmentType, init_apartment, uninit_apartment',
      'from winrt.windows.devices.enumeration import DeviceClass, DeviceInformation, Panel',
      'import winrt.windows.foundation, winrt.windows.foundation.collections');
  } else if (platform === 'darwin') {
    imports.push('import AVFoundation');
  }
  return ['-B', '-c', imports.join('\n')];
}

async function venvCommand(repoRoot, windows, run, checkVersion) {
  if (!windows) {
    const bundled = path.join(repoRoot, '.local', 'python-3.11', 'bin', 'python3.11');
    return [fs.existsSync(bundled) ? bundled : 'python3.11'];
  }
  // The Windows launcher can select 3.11 even when another Python is the PATH default.
  let lastError;
  for (const [file, ...prefix] of [['py', '-3.11'], ['python']]) {
    try {
      await run(file, [...prefix, ...checkVersion], { quiet: true });
      return [file, ...prefix];
    } catch (error) {
      lastError = error;
    }
  }
  throw new Error('Windows x64 Python 3.11을 설치하거나 FOCUSLENS_AI_PYTHON에 실행 파일을 지정해 주세요.',
    { cause: lastError });
}

async function prepareAi({ repoRoot, run, env = process.env, platform = process.platform }) {
  const configured = env.FOCUSLENS_AI_PYTHON || env.AI3_PYTHON || env.AI2_PYTHON;
  const venv = path.join(repoRoot, '.local', 'ai-venv');
  const managedPython = managedAiPython(repoRoot, platform);
  const python = configured || managedPython;
  const windows = platform === 'win32';
  const requirement = windows ? 'Windows x64 Python 3.11' : 'Python 3.11';
  const condition = 'sys.version_info[:2] == (3, 11)'
    + (windows ? ' and sysconfig.get_platform() == "win-amd64"' : '');
  const checkVersion = ['-c', `import sys, sysconfig; sys.exit(0 if ${condition} else 1)`];
  if (!configured && !fs.statSync(managedPython, { throwIfNoEntry: false })?.isFile()) {
    const [base, ...prefix] = await venvCommand(repoRoot, windows, run, checkVersion);
    console.log('프로젝트에 Python 3.11 가상환경을 만듭니다.');
    try {
      await run(base, [...prefix, '-m', 'venv', venv]);
    } catch (error) {
      throw new Error(`AI 가상환경을 만들 수 없습니다. ${requirement} 및 venv 설치를 확인하세요.`, { cause: error });
    }
  }
  try {
    await run(python, checkVersion, { quiet: true });
  } catch (error) {
    throw new Error(`AI용 ${requirement} 실행 파일을 확인하세요: ${python}`, { cause: error });
  }
  const probe = dependencyProbe(platform);
  try {
    await run(python, probe, { quiet: true });
    return python;
  } catch (error) {
    if (path.resolve(repoRoot, python) !== managedPython) {
      throw new Error(`지정한 Python 환경에 AI 실행 패키지가 필요합니다. 저장소 루트에서 "${python}" -m pip install -e ./ai 를 실행하세요.`, { cause: error });
    }
  }
  console.log('AI 가상환경에 측정 패키지를 설치합니다.');
  await run(python, ['-m', 'pip', 'install', '-e', path.join(repoRoot, 'ai')]);
  await run(python, probe);
  return python;
}

module.exports = { prepareFrontend, prepareAi };
