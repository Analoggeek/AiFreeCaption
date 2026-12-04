#!/usr/bin/env node
/**
 * Prints the engine command the packaged app would start for a `resources`
 * directory. The packaging workflow uses it to run the engine that was
 * shipped inside the app, through the same lookup the app uses.
 *
 *   node scripts/engine-path.mjs <resources dir>
 */

import { createRequire } from 'node:module'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const require = createRequire(import.meta.url)
const { resolveEngine } = require(path.join(root, 'dist', 'main', 'main', 'bridge.js'))

const resourcesPath = process.argv[2]
if (!resourcesPath) {
  console.error('usage: node scripts/engine-path.mjs <resources dir>')
  process.exit(2)
}

const engine = resolveEngine({
  repoRoot: null,
  resourcesPath: path.resolve(resourcesPath),
  sharedDir: '',
  dataDir: '',
  workDir: '',
})
process.stdout.write(engine.command + '\n')
