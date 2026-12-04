/** Entry point of the Electron main process. */

import { app, BrowserWindow } from 'electron'
import fs from 'node:fs'
import path from 'node:path'

import type { AppInfo, EngineEvent } from '../shared/types'
import { createBridge } from './bridge'
import { createHandlers } from './handlers'
import { electronPlatform, handleMediaProtocol, registerIpc, registerProtocol } from './ipc'

const DEV_URL = process.env.VITE_DEV_SERVER_URL ?? null

/** Walk up from this file until a checkout with engine/ and shared/ shows up. */
function findRepoRoot(start: string): string | null {
  let directory = start
  for (let depth = 0; depth < 8; depth += 1) {
    const engine = path.join(directory, 'engine', 'aicaption_engine', 'cli.py')
    const shared = path.join(directory, 'shared', 'caption-styles.json')
    if (fs.existsSync(engine) && fs.existsSync(shared)) return directory
    const parent = path.dirname(directory)
    if (parent === directory) break
    directory = parent
  }
  return null
}

registerProtocol()

let mainWindow: BrowserWindow | null = null

function createWindow(): void {
  mainWindow = new BrowserWindow({
    width: 1360,
    height: 860,
    minWidth: 1080,
    minHeight: 680,
    title: 'AI Caption Pro',
    backgroundColor: '#f1ede4',
    autoHideMenuBar: true,
    webPreferences: {
      preload: path.join(__dirname, '..', 'preload', 'index.js'),
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false,
    },
  })
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith('https://')) void import('electron').then(({ shell }) => shell.openExternal(url))
    return { action: 'deny' }
  })
  if (DEV_URL) {
    void mainWindow.loadURL(DEV_URL)
  } else {
    void mainWindow.loadFile(path.resolve(__dirname, '..', '..', 'renderer', 'index.html'))
  }
  mainWindow.on('closed', () => {
    mainWindow = null
  })
}

app.whenReady().then(() => {
  const repoRoot = DEV_URL ? findRepoRoot(__dirname) : null
  const resourcesPath = DEV_URL ? null : process.resourcesPath
  const userData = app.getPath('userData')
  const dataDir = path.join(userData, 'data')
  const workDir = path.join(userData, 'work')
  fs.mkdirSync(dataDir, { recursive: true })

  const bridge = createBridge({
    repoRoot,
    resourcesPath,
    sharedDir: repoRoot ? path.join(repoRoot, 'shared') : path.join(process.resourcesPath, 'shared'),
    dataDir,
    workDir,
  })
  const appInfo = (): AppInfo => ({
    version: app.getVersion(),
    platform: process.platform,
    arch: process.arch,
    electron: process.versions.electron ?? null,
    dev: Boolean(DEV_URL),
    engine: bridge.engine.label,
    sharedDir: repoRoot ? path.join(repoRoot, 'shared') : path.join(process.resourcesPath, 'shared'),
    dataDir,
    workDir,
  })
  const emit = (id: string, event: EngineEvent): void => {
    mainWindow?.webContents.send('engine:event', { id, event })
  }

  handleMediaProtocol(bridge)
  const sampleDir = repoRoot
    ? path.join(repoRoot, 'desktop', 'resources', 'sample')
    : path.join(process.resourcesPath, 'sample')
  registerIpc(createHandlers({ bridge, platform: electronPlatform, sampleDir, appInfo, emit }))
  createWindow()

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow()
  })
})

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit()
})
