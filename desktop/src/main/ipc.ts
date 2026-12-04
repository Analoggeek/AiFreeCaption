/** Electron wiring: IPC handlers, dialogs and the `media://` protocol. */

import { BrowserWindow, dialog, ipcMain, protocol, shell } from 'electron'
import path from 'node:path'

import type { SaveFileOptions } from '../shared/types'
import type { Handlers, RpcRequest } from './handlers'
import { serveMedia } from './media'
import type { Bridge } from './bridge'

export function registerProtocol(): void {
  protocol.registerSchemesAsPrivileged([
    {
      scheme: 'media',
      privileges: { standard: true, secure: true, stream: true, supportFetchAPI: true },
    },
  ])
}

export function handleMediaProtocol(bridge: Bridge): void {
  // media://file/<base64url path>
  protocol.handle('media', (request) => serveMedia(bridge, request))
}

export function registerIpc(handlers: Handlers): void {
  ipcMain.handle('bridge:rpc', async (_event, request: RpcRequest) => {
    const handler = handlers[request.method] as (params: unknown) => Promise<unknown>
    if (typeof handler !== 'function') {
      throw new Error(`Unknown bridge method: ${String(request.method)}`)
    }
    return handler(request.params ?? {})
  })
}

export const electronPlatform = {
  async openVideo(): Promise<string | null> {
    const window = BrowserWindow.getFocusedWindow() ?? BrowserWindow.getAllWindows()[0]
    const result = await dialog.showOpenDialog(window, {
      title: 'Open a video',
      properties: ['openFile'],
      filters: [
        { name: 'Videos', extensions: ['mp4', 'mov', 'm4v', 'webm', 'mkv', 'avi', 'mpg', 'mpeg', 'ts'] },
        { name: 'Audio', extensions: ['mp3', 'wav', 'm4a', 'aac', 'flac', 'ogg', 'opus'] },
        { name: 'All files', extensions: ['*'] },
      ],
    })
    return result.canceled ? null : (result.filePaths[0] ?? null)
  },

  async saveFile(options: SaveFileOptions): Promise<string | null> {
    const window = BrowserWindow.getFocusedWindow() ?? BrowserWindow.getAllWindows()[0]
    const result = await dialog.showSaveDialog(window, {
      title: 'Save as',
      defaultPath: options.defaultPath,
      filters: options.filters,
    })
    return result.canceled ? null : (result.filePath ?? null)
  },

  async showInFolder(file: string): Promise<void> {
    shell.showItemInFolder(path.resolve(file))
  },
}
