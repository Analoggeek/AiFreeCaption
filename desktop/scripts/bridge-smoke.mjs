#!/usr/bin/env node
/**
 * Checks how the packaged app finds its engine.
 *
 * The app ships the frozen engine as `engine/aicaption-engine/` (a folder).
 * An older layout was a single `engine/aicaption-engine` file. The lookup
 * must return the executable inside the folder and never the folder itself:
 * starting a directory fails with EACCES, which is how the first release
 * broke on macOS and Linux.
 *
 *   npm run build:main && npm run smoke:bridge
 */

import assert from 'node:assert/strict'
import fs from 'node:fs'
import { createRequire } from 'node:module'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const require = createRequire(import.meta.url)
const { createBridge, resolveEngine } = require(path.join(root, 'dist', 'main', 'main', 'bridge.js'))

const name = process.platform === 'win32' ? 'aicaption-engine.exe' : 'aicaption-engine'
const base = fs.mkdtempSync(path.join(os.tmpdir(), 'aicaption-bridge-'))
const resolve = (resourcesPath) =>
  resolveEngine({ repoRoot: null, resourcesPath, sharedDir: '', dataDir: '', workDir: '' }).command

// The folder layout the app ships.
const folder = path.join(base, 'folder', 'engine', 'aicaption-engine')
fs.mkdirSync(folder, { recursive: true })
fs.writeFileSync(path.join(folder, name), '')
assert.equal(resolve(path.join(base, 'folder')), path.join(folder, name))

// The single-file layout.
const single = path.join(base, 'single', 'engine')
fs.mkdirSync(single, { recursive: true })
fs.writeFileSync(path.join(single, name), '')
assert.equal(resolve(path.join(base, 'single')), path.join(single, name))

// No engine at all.
fs.mkdirSync(path.join(base, 'empty', 'engine'), { recursive: true })
assert.throws(() => resolve(path.join(base, 'empty')), /bundled engine is missing/)

// An engine that lost its execute bit is repaired and started anyway.
if (process.platform !== 'win32') {
  const resources = path.join(base, 'repair')
  const folder = path.join(resources, 'engine', 'aicaption-engine')
  fs.mkdirSync(folder, { recursive: true })
  const binary = path.join(folder, name)
  fs.writeFileSync(binary, '#!/bin/sh\necho \'{"type":"result","data":{"ok":true}}\'\n')
  fs.chmodSync(binary, 0o644)
  const bridge = createBridge({
    repoRoot: null,
    resourcesPath: resources,
    sharedDir: base,
    dataDir: base,
    workDir: path.join(base, 'work'),
  })
  assert.deepEqual(await bridge.run('info', 'info'), { ok: true })
  assert.ok(fs.statSync(binary).mode & 0o111, 'the execute bit was not restored')
}

fs.rmSync(base, { recursive: true, force: true })
console.log('engine lookup: folder layout, single-file layout, missing engine and lost execute bit all behave')
