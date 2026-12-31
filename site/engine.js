// Installs the committed StrikeLab on a Vercel Sandbox and saves it for visitors to start from.
import { execFileSync } from 'node:child_process'
import { Sandbox } from '@vercel/sandbox'

// Tracked files only, so footage and outputs can never be included.
const code = execFileSync('git', ['archive', '--format=tar.gz', 'HEAD', 'src', 'experiments/rtm', 'pyproject.toml', 'uv.lock', '.python-version', 'README.md'], { cwd: new URL('..', import.meta.url), maxBuffer: 2 ** 28 })
const box = await Sandbox.create({ persistent: false, timeout: 15 * 60_000, resources: { vcpus: 4 } })
try {
  await box.writeFiles([{ path: '/tmp/code.tgz', content: code }])
  const done = await box.runCommand({
    cmd: 'bash',
    args: ['-euxc', `
      sudo apt-get update -qq
      sudo apt-get install -y -qq libgl1 libglib2.0-0
      sudo mkdir -p /strikelab
      sudo chown "$(id -un)" /strikelab
      tar xzf /tmp/code.tgz -C /strikelab
      cd /strikelab
      export PATH="$HOME/.local/bin:$PATH"
      command -v uv || curl -LsSf https://astral.sh/uv/install.sh | sh
      uv sync --quiet --locked --no-dev
      uv sync --quiet --locked --project experiments/rtm
      .venv/bin/python -m strikelab.models
      uv cache clean --quiet`],
    stdout: process.stderr,
    stderr: process.stderr,
  })
  if (done.exitCode) throw new Error('Setup failed')
  const saved = await box.snapshot({ expiration: 0 })
  console.log(saved.snapshotId)
} catch (error) {
  await box.stop()
  throw error
}
