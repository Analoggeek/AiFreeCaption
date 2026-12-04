#!/usr/bin/env node
/**
 * Development launcher.
 *
 *   node scripts/dev.mjs             Vite + Electron (restarts on main changes)
 *   node scripts/dev.mjs --browser   Vite only, with the /__bridge endpoints,
 *                                    so the UI can be opened in a browser
 *
 * The main process is compiled by `tsc --watch` first; the dev server and
 * Electron start as soon as the compiled bridge is on disk.
 */

import { spawn } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const browserOnly = process.argv.includes('--browser')
const bin = (name) => path.join(root, 'node_modules', '.bin', process.platform === 'win32' ? `${name}.cmd` : name)

const children = new Set()
function start(command, args, options = {}) {
  const child = spawn(command, args, { cwd: root, stdio: 'inherit', ...options })
  children.add(child)
  child.on('exit', () => children.delete(child))
  return child
}

function shutdown(code = 0) {
  for (const child of children) child.kill('SIGTERM')
  process.exit(code)
}
process.on('SIGINT', () => shutdown())
process.on('SIGTERM', () => shutdown())

// One full build first (the dev server loads the compiled bridge), then watch.
const first = start(bin('tsc'), ['-p', 'tsconfig.main.json'])
const firstCode = await new Promise((resolve) => first.on('exit', resolve))
const compiled = path.join(root, 'dist', 'main', 'main', 'bridge.js')
if (firstCode !== 0 || !fs.existsSync(compiled)) {
  console.error('The main process did not compile; see the tsc output above.')
  shutdown(1)
}

const tsc = start(bin('tsc'), ['-p', 'tsconfig.main.json', '--watch', '--preserveWatchOutput'])
tsc.on('exit', (code) => {
  console.error(`tsc stopped (${code})`)
  shutdown(code ?? 1)
})

const { createServer } = await import('vite')
const server = await createServer({ root, logLevel: 'info' })
await server.listen()
const url = server.resolvedUrls?.local[0] ?? 'http://localhost:5173/'
console.log(`\n  AI Caption Pro dev server: ${url}\n`)

if (browserOnly) {
  // Nothing else to do: the bridge plugin serves /__bridge.
} else {
  let electron = null
  const launch = () => {
    electron = start(bin('electron'), ['.'], {
      env: { ...process.env, VITE_DEV_SERVER_URL: url },
    })
    electron.on('exit', (code) => {
      if (electron && children.has(electron)) shutdown(code ?? 0)
    })
  }
  launch()

  let timer = null
  fs.watch(path.join(root, 'dist', 'main'), { recursive: true }, () => {
    clearTimeout(timer)
    timer = setTimeout(() => {
      if (!electron) return
      const old = electron
      children.delete(old)
      old.removeAllListeners('exit')
      old.kill('SIGTERM')
      launch()
    }, 300)
  })
}
