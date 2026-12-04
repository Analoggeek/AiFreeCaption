/**
 * The engine bridge: everything that talks to the Python engine and to the
 * files on disk, with no Electron imports, so the same code serves the app
 * (over IPC) and the browser preview (over the dev server).
 */

import { spawn, type ChildProcess } from 'node:child_process'
import { createHash } from 'node:crypto'
import fs from 'node:fs'
import path from 'node:path'

import type { EngineEvent, EngineFailure, Settings, Transcript } from '../shared/types'
import { DEFAULT_SETTINGS } from '../shared/types'

export class EngineError extends Error {
  readonly failure: EngineFailure
  readonly stderr: string

  constructor(failure: EngineFailure, stderr = '') {
    super(failure.message)
    this.name = 'EngineError'
    this.failure = failure
    this.stderr = stderr
  }
}

export function toFailure(error: unknown): EngineFailure {
  if (error instanceof EngineError) return error.failure
  if (error instanceof Error) return { code: 'INTERNAL_ERROR', message: error.message }
  return { code: 'INTERNAL_ERROR', message: String(error) }
}

export interface BridgeOptions {
  /** Checkout that contains `engine/` and `shared/`, or null when packaged. */
  repoRoot: string | null
  /** Electron `resources` directory, or null in development. */
  resourcesPath: string | null
  sharedDir: string
  dataDir: string
  workDir: string
}

export interface EngineCommand {
  command: string
  args: string[]
  env: NodeJS.ProcessEnv
  label: string
}

export interface Bridge {
  engine: EngineCommand
  run(id: string, command: string, args: string[], onEvent?: (event: EngineEvent) => void): Promise<unknown>
  cancel(id: string): void
  /** Remember a file the user picked or the engine wrote, so it can be played. */
  allowFile(file: string): void
  isAllowedMedia(file: string): boolean
  loadTranscript(video: string): Transcript | null
  saveTranscript(video: string, transcript: Transcript): string
  tempPath(name: string): string
  settings: SettingsStore
}

const PYTHON_MODULE = 'aicaption_engine.cli'

/** True for a regular file; a folder of the same name does not count. */
function isFile(candidate: string): boolean {
  try {
    return fs.statSync(candidate).isFile()
  } catch {
    return false
  }
}

export function resolveEngine(options: BridgeOptions): EngineCommand {
  const env = { ...process.env }
  const bundled = process.env.AICAPTION_ENGINE_BIN?.trim()
  if (bundled) return { command: bundled, args: [], env, label: bundled }

  if (options.resourcesPath) {
    const name = process.platform === 'win32' ? 'aicaption-engine.exe' : 'aicaption-engine'
    const engineDir = path.join(options.resourcesPath, 'engine')
    // A frozen engine is a folder (PyInstaller --onedir) or a single file.
    // Only a file is a candidate: the folder layout has a directory called
    // `aicaption-engine` next to the executable, and starting a directory
    // fails with EACCES.
    const candidates = [path.join(engineDir, name), path.join(engineDir, 'aicaption-engine', name)]
    const binary = candidates.find(isFile)
    if (!binary) {
      throw new Error(`The bundled engine is missing: ${candidates[0]}`)
    }
    return { command: binary, args: [], env, label: 'bundled engine' }
  }

  const root = options.repoRoot
  if (!root) throw new Error('No engine available: set AICAPTION_ENGINE_BIN.')
  const engineDir = path.join(root, 'engine')
  const python =
    process.env.AICAPTION_PYTHON?.trim() ||
    (process.platform === 'win32'
      ? path.join(root, '.venv', 'Scripts', 'python.exe')
      : path.join(root, '.venv', 'bin', 'python'))
  const fallback = process.platform === 'win32' ? 'python' : 'python3'
  const command = fs.existsSync(python) ? python : fallback
  return {
    command,
    args: ['-m', PYTHON_MODULE],
    env: { ...env, PYTHONPATH: engineDir },
    label: `${path.basename(command)} -m ${PYTHON_MODULE}`,
  }
}

/**
 * Give the engine its execute bit back. A packaged engine can lose it when
 * the app is copied or unpacked by a tool that does not keep permissions.
 * Returns false when that cannot be done, so the caller reports the original
 * error instead.
 */
function makeExecutable(command: string): boolean {
  if (process.platform === 'win32' || !isFile(command)) return false
  try {
    fs.chmodSync(command, fs.statSync(command).mode | 0o111)
    return true
  } catch {
    return false
  }
}

function isInside(file: string, directory: string): boolean {
  const relative = path.relative(directory, file)
  return relative !== '' && !relative.startsWith('..') && !path.isAbsolute(relative)
}

/** Collect file paths from an engine result so the renderer may play them. */
function resultPaths(data: unknown, into: string[]): void {
  if (!data || typeof data !== 'object') return
  const record = data as Record<string, unknown>
  for (const key of ['output', 'path']) {
    if (typeof record[key] === 'string') into.push(record[key] as string)
  }
  const saved = record.saved
  if (saved && typeof saved === 'object' && typeof (saved as Record<string, unknown>).path === 'string') {
    into.push((saved as Record<string, string>).path)
  }
}

export class SettingsStore {
  private current: Settings | null = null

  constructor(private readonly file: string) {}

  get(): Settings {
    if (this.current) return this.current
    let stored: Partial<Settings> = {}
    try {
      stored = JSON.parse(fs.readFileSync(this.file, 'utf8')) as Partial<Settings>
    } catch {
      stored = {}
    }
    this.current = { ...DEFAULT_SETTINGS, ...stored }
    return this.current
  }

  set(patch: Partial<Settings>): Settings {
    const next = { ...this.get(), ...patch }
    this.current = next
    fs.mkdirSync(path.dirname(this.file), { recursive: true })
    fs.writeFileSync(this.file, JSON.stringify(next, null, 2) + '\n', 'utf8')
    return next
  }
}

export function createBridge(options: BridgeOptions): Bridge {
  const engine = resolveEngine(options)
  const runs = new Map<string, ChildProcess>()
  const allowed = new Set<string>()
  fs.mkdirSync(options.workDir, { recursive: true })

  const allowFile = (file: string): void => {
    allowed.add(path.normalize(path.resolve(file)))
  }

  const isAllowedMedia = (file: string): boolean => {
    const resolved = path.normalize(path.resolve(file))
    return allowed.has(resolved) || isInside(resolved, path.resolve(options.workDir))
  }

  const run = (
    id: string,
    command: string,
    args: string[] = [],
    onEvent?: (event: EngineEvent) => void,
  ): Promise<unknown> => start(id, command, args, onEvent, 0)

  const start = (
    id: string,
    command: string,
    args: string[],
    onEvent: ((event: EngineEvent) => void) | undefined,
    attempt: number,
  ): Promise<unknown> => {
    if (runs.has(id)) {
      return Promise.reject(new EngineError({ code: 'BUSY', message: `Run "${id}" is already active.` }))
    }
    return new Promise((resolve, reject) => {
      const full = [
        ...engine.args,
        command,
        ...args,
        '--shared-dir',
        options.sharedDir,
        '--data-dir',
        options.dataDir,
      ]
      const child = spawn(engine.command, full, {
        env: engine.env,
        stdio: ['ignore', 'pipe', 'pipe'],
        windowsHide: true,
      })
      runs.set(id, child)

      let buffer = ''
      let result: unknown
      let hasResult = false
      let failure: EngineFailure | null = null
      let stderr = ''
      // A child that could not be started still emits 'close' afterwards.
      let failed = false

      const handle = (line: string): void => {
        let event: Record<string, unknown>
        try {
          event = JSON.parse(line) as Record<string, unknown>
        } catch {
          return // not part of the protocol
        }
        if (event.type === 'result') {
          result = event.data
          hasResult = true
          const found: string[] = []
          resultPaths(result, found)
          found.forEach(allowFile)
        } else if (event.type === 'error') {
          failure = {
            code: String(event.code ?? 'ENGINE_ERROR'),
            message: String(event.message ?? 'The engine reported an error.'),
            details: event.details,
          }
        } else if (event.type === 'progress' || event.type === 'warning') {
          onEvent?.(event as unknown as EngineEvent)
        }
      }

      child.stdout?.setEncoding('utf8')
      child.stdout?.on('data', (chunk: string) => {
        buffer += chunk
        let index = buffer.indexOf('\n')
        while (index >= 0) {
          const line = buffer.slice(0, index).trim()
          buffer = buffer.slice(index + 1)
          if (line) handle(line)
          index = buffer.indexOf('\n')
        }
      })
      child.stderr?.setEncoding('utf8')
      child.stderr?.on('data', (chunk: string) => {
        stderr = (stderr + chunk).slice(-6000)
      })
      child.on('error', (error: NodeJS.ErrnoException) => {
        failed = true
        runs.delete(id)
        // EACCES: the engine is there but not executable. Repair it once and
        // start again; a second failure is reported as it is.
        if (error.code === 'EACCES' && attempt === 0 && makeExecutable(engine.command)) {
          start(id, command, args, onEvent, 1).then(resolve, reject)
          return
        }
        reject(
          new EngineError(
            {
              code: 'ENGINE_NOT_STARTED',
              // The spawn error already names the command.
              message: `Could not start the engine: ${error.message}`,
            },
            stderr,
          ),
        )
      })
      child.on('close', (code: number | null) => {
        // The error handler has already retried or reported this attempt.
        if (failed) return
        runs.delete(id)
        if (buffer.trim()) handle(buffer.trim())
        if (failure) {
          reject(new EngineError(failure, stderr))
        } else if (code === 0 && hasResult) {
          resolve(result)
        } else {
          reject(
            new EngineError(
              {
                code: code === 130 ? 'CANCELLED' : 'ENGINE_FAILED',
                message:
                  code === 130
                    ? 'Cancelled.'
                    : `The engine exited with code ${code ?? 'unknown'} without a result.`,
                details: { exitCode: code, stderr },
              },
              stderr,
            ),
          )
        }
      })
    })
  }

  const cancel = (id: string): void => {
    const child = runs.get(id)
    if (!child) return
    child.kill('SIGTERM')
    const timer = setTimeout(() => {
      if (child.exitCode === null && child.signalCode === null) child.kill('SIGKILL')
    }, 5000)
    timer.unref()
  }

  const transcriptPath = (video: string): string => {
    const stat = fs.statSync(video)
    const key = createHash('sha1')
      .update(`${path.resolve(video)}|${stat.size}|${Math.round(stat.mtimeMs)}`)
      .digest('hex')
      .slice(0, 16)
    return path.join(options.workDir, 'transcripts', `${key}.json`)
  }

  const loadTranscript = (video: string): Transcript | null => {
    try {
      const file = transcriptPath(video)
      if (!fs.existsSync(file)) return null
      return JSON.parse(fs.readFileSync(file, 'utf8')) as Transcript
    } catch {
      return null
    }
  }

  const saveTranscript = (video: string, transcript: Transcript): string => {
    const file = transcriptPath(video)
    fs.mkdirSync(path.dirname(file), { recursive: true })
    fs.writeFileSync(file, JSON.stringify(transcript), 'utf8')
    return file
  }

  const tempPath = (name: string): string => {
    const safe = path.basename(name).replace(/[^\w.\-]+/g, '_') || 'file'
    const directory = path.join(options.workDir, 'tmp')
    fs.mkdirSync(directory, { recursive: true })
    return path.join(directory, `${Date.now().toString(36)}-${safe}`)
  }

  return {
    engine,
    run,
    cancel,
    allowFile,
    isAllowedMedia,
    loadTranscript,
    saveTranscript,
    tempPath,
    settings: new SettingsStore(path.join(options.dataDir, 'settings.json')),
  }
}
