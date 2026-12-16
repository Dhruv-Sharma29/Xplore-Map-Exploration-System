// Records docs/media/replay.gif from the built app (npm run build first).
// Usage: node scripts/record-replay.mjs   (needs ffmpeg on PATH)
import { chromium } from '@playwright/test'
import { execFileSync, spawn } from 'node:child_process'
import { mkdtempSync, mkdirSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

const out = new URL('../../../docs/media/', import.meta.url).pathname
mkdirSync(out, { recursive: true })
const frames = mkdtempSync(join(tmpdir(), 'xplore-frames-'))
const server = spawn('npx', ['vite', 'preview', '--port', '4174', '--strictPort'], { stdio: 'ignore' })
await new Promise((r) => setTimeout(r, 2500))
try {
  // headless Chromium has no GPU: use SwiftShader so MapLibre's WebGL renders
  const browser = await chromium.launch({ args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] })
  const page = await browser.newPage({ viewport: { width: 1100, height: 680 }, deviceScaleFactor: 1 })
  await page.goto('http://localhost:4174')
  await page.waitForTimeout(2500)
  await page.getByTestId('sample').selectOption({ label: 'Walk: Railway Station → Paltan Bazaar (synthetic)' })
  await page.getByLabel('Playback speed').selectOption('120')
  await page.getByRole('checkbox').check()
  await page.waitForTimeout(1500)
  for (let i = 0; i < 90; i++) {
    await page.screenshot({ path: join(frames, `f${String(i).padStart(3, '0')}.png`) })
    await page.waitForTimeout(100)
  }
  await browser.close()
  execFileSync('ffmpeg', ['-y', '-loglevel', 'error', '-framerate', '8', '-i', join(frames, 'f%03d.png'),
    '-vf', 'scale=880:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=96[p];[b][p]paletteuse=dither=bayer:bayer_scale=4',
    join(out, 'replay.gif')])
  console.log('wrote', join(out, 'replay.gif'))
} finally {
  server.kill()
  rmSync(frames, { recursive: true, force: true })
}
