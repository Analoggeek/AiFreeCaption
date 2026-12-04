/**
 * The bridge methods, independent of the transport.
 *
 * Electron wires them to IPC (`ipc.ts`) and the dev server wires the same
 * functions to `/__bridge/rpc` (`scripts/bridge-plugin.ts`).
 */

import fs from 'node:fs'
import path from 'node:path'

import type { AppInfo, EngineEvent, SaveFileOptions, Settings, Transcript } from '../shared/types'
import { toFailure, type Bridge } from './bridge'

/** Things only the host application can do. */
export interface Platform {
  openVideo(): Promise<string | null>
  saveFile(options: SaveFileOptions): Promise<string | null>
  showInFolder(file: string): Promise<void>
}

export interface HandlerDeps {
  bridge: Bridge
  platform: Platform
  /** Directory with demo.mp4 and demo.json, or null. */
  sampleDir: string | null
  appInfo(): AppInfo
  emit(id: string, event: EngineEvent): void
}

export type RunReply = { ok: true; data: unknown } | { ok: false; error: ReturnType<typeof toFailure> }

export function createHandlers({ bridge, platform, sampleDir, appInfo, emit }: HandlerDeps) {
  return {
    app: async (): Promise<AppInfo> => appInfo(),

    run: async ({ id, command, args }: { id: string; command: string; args: string[] }): Promise<RunReply> => {
      try {
        const data = await bridge.run(id, command, args, (event) => emit(id, event))
        return { ok: true, data }
      } catch (error) {
        return { ok: false, error: toFailure(error) }
      }
    },

    cancel: async ({ id }: { id: string }): Promise<void> => {
      bridge.cancel(id)
    },

    openVideo: async (): Promise<string | null> => {
      const file = await platform.openVideo()
      if (file) bridge.allowFile(file)
      return file
    },

    saveFile: async (options: SaveFileOptions): Promise<string | null> => {
      const file = await platform.saveFile(options)
      if (file) bridge.allowFile(file)
      return file
    },

    loadTranscript: async ({ video }: { video: string }): Promise<Transcript | null> =>
      bridge.loadTranscript(video),

    saveTranscript: async ({ video, transcript }: { video: string; transcript: Transcript }): Promise<string> =>
      bridge.saveTranscript(video, transcript),

    tempPath: async ({ name }: { name: string }): Promise<string> => bridge.tempPath(name),

    sample: async (): Promise<{ video: string; transcript: Transcript } | null> => {
      if (!sampleDir) return null
      const video = path.join(sampleDir, 'demo.mp4')
      const file = path.join(sampleDir, 'demo.json')
      if (!fs.existsSync(video) || !fs.existsSync(file)) return null
      bridge.allowFile(video)
      return { video, transcript: JSON.parse(fs.readFileSync(file, 'utf8')) as Transcript }
    },

    getSettings: async (): Promise<Settings> => bridge.settings.get(),

    setSettings: async ({ patch }: { patch: Partial<Settings> }): Promise<Settings> => bridge.settings.set(patch),

    showInFolder: async ({ path }: { path: string }): Promise<void> => {
      await platform.showInFolder(path)
    },
  }
}

export type Handlers = ReturnType<typeof createHandlers>

export type RpcRequest = {
  [K in keyof Handlers]: { method: K; params?: Parameters<Handlers[K]>[0] }
}[keyof Handlers]
