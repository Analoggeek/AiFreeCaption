/** The only code that runs in the renderer with access to Electron. */

import { contextBridge, ipcRenderer, webUtils } from 'electron'

import type { BridgeApi, EngineEvent, EngineFailure, SaveFileOptions, Settings, Transcript } from '../shared/types'

type Reply = { ok: true; data: unknown } | { ok: false; error: EngineFailure }

const listeners = new Map<string, (event: EngineEvent) => void>()
ipcRenderer.on('engine:event', (_event, payload: { id: string; event: EngineEvent }) => {
  listeners.get(payload.id)?.(payload.event)
})

async function call<T>(method: string, params: unknown = {}): Promise<T> {
  const reply = (await ipcRenderer.invoke('bridge:rpc', { method, params })) as T | Reply
  if (reply && typeof reply === 'object' && 'ok' in reply) {
    if (!reply.ok) {
      throw Object.assign(new Error(reply.error.message), {
        code: reply.error.code,
        details: reply.error.details,
      })
    }
    return reply.data as T
  }
  return reply as T
}

function mediaUrl(file: string): string {
  const token = btoa(String.fromCharCode(...new TextEncoder().encode(file)))
    .replace(/\+/g, '-')
    .replace(/\//g, '_')
    .replace(/=+$/, '')
  return `media://file/${token}`
}

const api: BridgeApi = {
  app: () => call('app'),
  run: async (id, command, args = [], onEvent) => {
    if (onEvent) listeners.set(id, onEvent)
    try {
      return await call<unknown>('run', { id, command, args })
    } finally {
      listeners.delete(id)
    }
  },
  cancel: (id) => call('cancel', { id }),
  mediaUrl,
  openVideo: () => call<string | null>('openVideo'),
  saveFile: (options: SaveFileOptions) => call<string | null>('saveFile', options),
  loadTranscript: (video: string) => call<Transcript | null>('loadTranscript', { video }),
  saveTranscript: (video: string, transcript: Transcript) => call<string>('saveTranscript', { video, transcript }),
  tempPath: (name: string) => call<string>('tempPath', { name }),
  sample: () => call<{ video: string; transcript: Transcript } | null>('sample'),
  getSettings: () => call<Settings>('getSettings'),
  setSettings: (patch: Partial<Settings>) => call<Settings>('setSettings', { patch }),
  showInFolder: (path: string) => call<void>('showInFolder', { path }),
  pathForFile: (file: File) => webUtils.getPathForFile(file),
}

contextBridge.exposeInMainWorld('aicaption', api)
