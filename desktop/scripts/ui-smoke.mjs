#!/usr/bin/env node
/**
 * End-to-end smoke test of the renderer without a browser.
 *
 * The real UI is mounted in jsdom and talks to the real engine through the
 * dev server's /__bridge endpoints, so this exercises React, the store, the
 * bridge and the Python engine together:
 *
 *   1. start the dev server:  npm run dev:browser
 *   2. run:                   npm run smoke:ui
 *
 * It opens the demo clip, switches the style, edits a caption and exports a
 * captioned video and an SRT file.
 */

import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

import { JSDOM } from 'jsdom'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const BASE = process.env.AICAPTION_BRIDGE_URL ?? 'http://localhost:5173'
const exportDir = path.join(os.tmpdir(), 'aicaption-ui-smoke')
fs.mkdirSync(exportDir, { recursive: true })

// -- the bridge, as the preload script would expose it -----------------------
const listeners = new Map()
let eventStream = null

async function rpc(method, params = {}) {
  const response = await fetch(`${BASE}/__bridge/rpc`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ method, params }),
  })
  const reply = await response.json()
  if (!reply.ok) throw Object.assign(new Error(reply.error?.message ?? 'bridge error'), reply.error ?? {})
  return reply.data
}

function watchEvents() {
  if (eventStream) return
  eventStream = (async () => {
    const response = await fetch(`${BASE}/__bridge/events`)
    const reader = response.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''
    for (;;) {
      const { done, value } = await reader.read()
      if (done) return
      buffer += decoder.decode(value, { stream: true })
      let index = buffer.indexOf('\n')
      while (index >= 0) {
        const line = buffer.slice(0, index).trim()
        buffer = buffer.slice(index + 1)
        if (line.startsWith('data: ')) {
          const { id, event } = JSON.parse(line.slice(6))
          listeners.get(id)?.(event)
        }
        index = buffer.indexOf('\n')
      }
    }
  })().catch((error) => console.error('event stream ended:', error.message))
}

const bridge = {
  app: () => rpc('app'),
  async run(id, command, args = [], onEvent) {
    if (onEvent) {
      watchEvents()
      listeners.set(id, onEvent)
    }
    try {
      return await rpc('run', { id, command, args })
    } finally {
      listeners.delete(id)
    }
  },
  cancel: (id) => rpc('cancel', { id }),
  mediaUrl: (file) => `${BASE}/__bridge/media?path=${encodeURIComponent(file)}`,
  openVideo: async () => null,
  saveFile: async (options) => path.join(exportDir, path.basename(options.defaultPath)),
  loadTranscript: (video) => rpc('loadTranscript', { video }),
  saveTranscript: (video, transcript) => rpc('saveTranscript', { video, transcript }),
  tempPath: (name) => rpc('tempPath', { name }),
  sample: () => rpc('sample'),
  getSettings: () => rpc('getSettings'),
  setSettings: (patch) => rpc('setSettings', { patch }),
  showInFolder: async () => {},
}

// -- a DOM for React ---------------------------------------------------------
const dom = new JSDOM('<!doctype html><html><body><div id="root"></div></body></html>', {
  url: `${BASE}/`,
  pretendToBeVisual: true,
})
const { window } = dom
window.aicaption = bridge
window.Element.prototype.scrollIntoView = () => {}
for (const key of [
  'window',
  'document',
  'navigator',
  'location',
  'history',
  'HTMLElement',
  'HTMLVideoElement',
  'HTMLInputElement',
  'Element',
  'Node',
  'Event',
  'CustomEvent',
  'MouseEvent',
  'KeyboardEvent',
  'getComputedStyle',
  'requestAnimationFrame',
  'cancelAnimationFrame',
  'localStorage',
  'DOMParser',
]) {
  if (key in window) {
    Object.defineProperty(globalThis, key, { value: window[key], configurable: true, writable: true })
  }
}

// -- helpers -----------------------------------------------------------------
const text = () => window.document.body.textContent ?? ''
const overlay = () =>
  [...window.document.querySelectorAll('img')].find((img) => img.src.includes('/__bridge/media'))

function findButton(label, exact = false) {
  const wanted = label.toLowerCase()
  return [...window.document.querySelectorAll('button')].find((button) => {
    const value = (button.textContent ?? '').trim().toLowerCase()
    return exact ? value === wanted : value.includes(wanted)
  })
}

function clickTab(name) {
  const tab = findButton(name, true)
  if (!tab) throw new Error(`tab not found: ${name}`)
  tab.click()
}

async function until(description, predicate, timeout = 60000) {
  const started = Date.now()
  while (Date.now() - started < timeout) {
    if (predicate()) {
      console.log(`  ok   ${description} (${Date.now() - started} ms)`)
      return
    }
    await new Promise((resolve) => setTimeout(resolve, 100))
  }
  throw new Error(`timed out waiting for: ${description}`)
}

const problems = []
const originalError = console.error
console.error = (...args) => {
  problems.push(args.map(String).join(' '))
}

let failed = false
try {
  await fetch(`${BASE}/`)
} catch {
  console.error(`The dev server is not reachable at ${BASE}. Start it with: npm run dev:browser`)
  process.exit(2)
}

try {
  console.log(`UI smoke test against ${BASE}`)
  await bridge.setSettings({ styleId: 'hormozi' })
  await import(path.join(root, '.smoke', 'main.mjs'))

  await until('the app boots and loads the presets', () => text().includes('Open video') && text().includes('Hormozi'))
  clickTab('Speech')
  await until('the speech models are listed', () => text().includes('recommended') && text().includes('Transcribe'))
  clickTab('Style')

  findButton('Try the demo clip').click()
  await until('the demo clip is opened', () => text().includes('demo.mp4'))
  await until('the captions are listed', () => text().includes('This is a') && text().includes('AI Caption Pro.'))
  await until('the caption overlay is rendered by the engine', () => Boolean(overlay()))

  const before = overlay().src
  findButton('Neon').click()
  await until('the overlay is re-rendered for the new style', () => Boolean(overlay() && overlay().src !== before))

  // Edit the first caption: the words of the transcript are replaced.
  window.document.querySelector('[aria-label="Edit caption"]').click()
  await until('the caption editor opens', () => Boolean(window.document.querySelector('textarea')))
  const editor = window.document.querySelector('textarea')
  Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set.call(
    editor,
    'Edited caption text',
  )
  editor.dispatchEvent(new window.Event('input', { bubbles: true }))
  findButton('Save', true).click()
  await until('the edited caption is shown', () => text().includes('Edited caption text'))

  clickTab('Export')
  await until('the export panel is shown', () => Boolean(findButton('Export captioned video')))
  findButton('Export captioned video').click()
  await until('the video export finishes', () => text().includes('Saved demo-captioned.mp4'), 120000)
  const size = fs.statSync(path.join(exportDir, 'demo-captioned.mp4')).size
  if (size < 10000) throw new Error(`the exported video is suspiciously small: ${size} bytes`)
  console.log(`  ok   the exported video is ${size} bytes`)

  findButton('srt', true).click()
  await until('the SRT export finishes', () => text().includes('Saved demo.srt'))
  const srt = fs.readFileSync(path.join(exportDir, 'demo.srt'), 'utf8')
  if (!srt.includes('Edited caption text')) throw new Error('the SRT does not contain the edited caption')
  console.log('  ok   the SRT contains the edited caption')

  if (problems.length) {
    console.log(`  note ${problems.length} console.error line(s) from React:`)
    for (const line of problems.slice(0, 5)) console.log(`       ${line.slice(0, 300)}`)
  }
  console.log('UI smoke test passed')
} catch (error) {
  failed = true
  originalError(`FAILED: ${error.stack}`)
  originalError(text().slice(0, 1500))
} finally {
  window.close()
}
process.exit(failed ? 1 : 0)
