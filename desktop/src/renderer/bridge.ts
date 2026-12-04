/**
 * Access to the engine bridge.
 *
 * In the app the preload script exposes `window.aicaption`; in a browser the
 * dev server answers the same calls over `/__bridge`.
 */

import type {
  AppInfo,
  BridgeApi,
  EngineEvent,
  EngineFailure,
  SaveFileOptions,
  Settings,
  Transcript,
} from '../shared/types'

export class EngineError extends Error {
  readonly code: string
  readonly details: unknown

  constructor(failure: EngineFailure) {
    super(failure.message)
    this.name = 'EngineError'
    this.code = failure.code
    this.details = failure.details
  }
}

export function failureOf(error: unknown): EngineFailure {
  if (error instanceof EngineError) return { code: error.code, message: error.message, details: error.details }
  if (error instanceof Error) return { code: 'ERROR', message: error.message }
  return { code: 'ERROR', message: String(error) }
}

class HttpBridge implements BridgeApi {
  private source: EventSource | null = null
  private readonly listeners = new Map<string, (event: EngineEvent) => void>()

  private events(): void {
    if (this.source) return
    this.source = new EventSource('/__bridge/events')
    this.source.onmessage = (message: MessageEvent<string>) => {
      try {
        const payload = JSON.parse(message.data) as { id: string; event: EngineEvent }
        this.listeners.get(payload.id)?.(payload.event)
      } catch {
        // ignore malformed frames
      }
    }
  }

  private async rpc<T>(method: string, params: unknown = {}): Promise<T> {
    const response = await fetch('/__bridge/rpc', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ method, params }),
    })
    const reply = (await response.json()) as { ok: boolean; data?: T; error?: EngineFailure }
    if (!reply.ok) throw new EngineError(reply.error ?? { code: 'BRIDGE_ERROR', message: response.statusText })
    return reply.data as T
  }

  app(): Promise<AppInfo> {
    return this.rpc('app')
  }

  async run(id: string, command: string, args: string[] = [], onEvent?: (event: EngineEvent) => void): Promise<unknown> {
    if (onEvent) {
      this.events()
      this.listeners.set(id, onEvent)
    }
    try {
      return await this.rpc('run', { id, command, args })
    } finally {
      this.listeners.delete(id)
    }
  }

  cancel(id: string): Promise<void> {
    return this.rpc('cancel', { id })
  }

  mediaUrl(file: string): string {
    return `/__bridge/media?path=${encodeURIComponent(file)}`
  }

  // A browser cannot open native dialogs; ask for a path instead.
  async openVideo(): Promise<string | null> {
    return window.prompt('Path to the video file') || null
  }

  async saveFile(options: SaveFileOptions): Promise<string | null> {
    return window.prompt('Save as', options.defaultPath) || null
  }

  loadTranscript(video: string): Promise<Transcript | null> {
    return this.rpc('loadTranscript', { video })
  }

  saveTranscript(video: string, transcript: Transcript): Promise<string> {
    return this.rpc('saveTranscript', { video, transcript })
  }

  tempPath(name: string): Promise<string> {
    return this.rpc('tempPath', { name })
  }

  sample(): Promise<{ video: string; transcript: Transcript } | null> {
    return this.rpc('sample')
  }

  getSettings(): Promise<Settings> {
    return this.rpc('getSettings')
  }

  setSettings(patch: Partial<Settings>): Promise<Settings> {
    return this.rpc('setSettings', { patch })
  }

  async showInFolder(): Promise<void> {
    // no file manager from a browser tab
  }
}

export const bridge: BridgeApi = window.aicaption ?? new HttpBridge()
export const isDesktop = Boolean(window.aicaption)

let counter = 0
export function newRunId(prefix = 'run'): string {
  counter += 1
  const random =
    typeof crypto !== 'undefined' && 'randomUUID' in crypto
      ? crypto.randomUUID().slice(0, 8)
      : Math.random().toString(36).slice(2, 10)
  return `${prefix}-${counter}-${random}`
}
