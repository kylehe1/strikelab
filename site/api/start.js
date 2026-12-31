// Opens one private, temporary StrikeLab for a visitor. It erases itself when the time is up.
import { Sandbox } from '@vercel/sandbox'

const MINUTES = 30
const PORT = 8771
const no = (status, error) => Response.json({ error }, { status })

export async function POST(request) {
  if (request.headers.get('origin') !== new URL(request.url).origin) return no(403, 'Start StrikeLab from its own page.')
  let box
  try {
    box = await Sandbox.create({
      source: { type: 'snapshot', snapshotId: process.env.STRIKELAB_SNAPSHOT },
      persistent: false, // Nothing is kept after it stops.
      networkPolicy: 'deny-all', // Videos cannot leave through StrikeLab.
      resources: { vcpus: 4 },
      ports: [PORT],
      timeout: MINUTES * 60_000,
    })
    const url = box.domain(PORT)
    await box.runCommand({
      cmd: '.venv/bin/python',
      args: ['-m', 'strikelab.web', '--port', String(PORT), '--public', new URL(url).host, '--minutes', String(MINUTES)],
      cwd: '/strikelab',
      detached: true,
    })
    for (let tries = 0; tries < 60; tries++) {
      const page = await fetch(url).catch(() => null)
      if (page?.ok) return Response.json({ url, ends: Date.now() + MINUTES * 60_000 })
      await new Promise(done => setTimeout(done, 500))
    }
    throw new Error('StrikeLab did not answer')
  } catch (error) {
    console.error(error)
    await box?.stop().catch(() => {})
    const status = error?.response?.status
    if (status === 402) return no(503, 'StrikeLab has used up its free computer time for this month. Please come back next month.')
    if (status === 429) return no(503, 'StrikeLab is busy right now. Please try again in a few minutes.')
    return no(500, 'StrikeLab could not start. Please try again in a minute.')
  }
}
