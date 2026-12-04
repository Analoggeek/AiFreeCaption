/**
 * Dev-server bridge: the same handlers the Electron main process exposes
 * over IPC, reachable over HTTP so the UI can be opened in a browser.
 *
 *   GET  /__bridge/events        server-sent engine events
 *   POST /__bridge/rpc           { method, params } -> { ok, data | error }
 *   GET  /__bridge/media?path=   a file the bridge has allowed (range capable)
 *
 * Native dialogs do not exist in a browser: `openVideo` and `saveFile`
 * answer null and the UI asks for a path instead.
 */

import type { IncomingMessage, ServerResponse } from 'node:http'
import { createRequire } from 'node:module'
import path from 'node:path'
import { Readable } from 'node:stream'
import type { Plugin } from 'vite'

type AnyRecord = Record<string, unknown>

interface CompiledBridge {
  createBridge(options: AnyRecord): {
    run(id: string, command: string, args: string[], onEvent?: (event: unknown) => void): Promise<unknown>
  }
}

function readBody(req: IncomingMessage): Promise<string> {
  return new Promise((resolve, reject) => {
    const chunks: Buffer[] = []
    let size = 0
    req.on('data', (chunk: Buffer) => {
      size += chunk.length
      if (size > 256 * 1024 * 1024) {
        reject(new Error('Request body too large'))
        req.destroy()
        return
      }
      chunks.push(chunk)
    })
    req.on('end', () => resolve(Buffer.concat(chunks).toString('utf8')))
    req.on('error', reject)
  })
}

function sendJson(res: ServerResponse, status: number, payload: unknown): void {
  const body = JSON.stringify(payload)
  res.writeHead(status, { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' })
  res.end(body)
}

export function engineBridge(): Plugin {
  let root = process.cwd()
  return {
    name: 'aicaption-engine-bridge',
    configResolved(config) {
      root = config.root
    },
    configureServer(server) {
      const require = createRequire(import.meta.url)
      const main = path.join(root, 'dist', 'main', 'main')
      const distMain = path.join(root, 'dist', 'main')
      const repoRoot = path.resolve(root, '..')
      const dataDir = process.env.AICAPTION_DATA_DIR || path.join(repoRoot, '.cache', 'desktop-data')
      const sharedDir = path.join(repoRoot, 'shared')
      const workDir = path.join(dataDir, 'work')
      const appInfo = () => ({
        version: '1.0.0',
        platform: process.platform,
        arch: process.arch,
        electron: null,
        dev: true,
        engine: 'dev server',
        sharedDir,
        dataDir,
        workDir,
      })
      const clients = new Set<ServerResponse>()
      const emit = (id: string, event: unknown): void => {
        const data = `data: ${JSON.stringify({ id, event })}\n\n`
        for (const client of clients) client.write(data)
      }

      // The compiled main process is (re)loaded on demand, so a change to it
      // does not need a restart of the dev server.
      let bridge: AnyRecord = {}
      let handlers: Record<string, (params: unknown) => Promise<unknown>> = {}
      const load = (): void => {
        for (const key of Object.keys(require.cache)) {
          if (key.startsWith(distMain + path.sep)) delete require.cache[key]
        }
        const { createBridge } = require(path.join(main, 'bridge.js')) as CompiledBridge
        const { createHandlers } = require(path.join(main, 'handlers.js')) as {
          createHandlers(deps: AnyRecord): Record<string, (params: unknown) => Promise<unknown>>
        }
        const { mediaResponse } = require(path.join(main, 'media.js')) as {
          mediaResponse(bridge: unknown, file: string, range: string | null): Response
        }
        bridge = { ...createBridge({ repoRoot, resourcesPath: null, sharedDir, dataDir, workDir }), mediaResponse }
        handlers = createHandlers({
          bridge,
          sampleDir: path.join(root, 'resources', 'sample'),
          platform: {
            openVideo: async () => null,
            saveFile: async () => null,
            showInFolder: async () => undefined,
          },
          appInfo,
          emit,
        })
      }
      load()
      let reloadTimer: NodeJS.Timeout | null = null
      server.watcher.add(distMain)
      server.watcher.on('all', (_event, file) => {
        if (typeof file !== 'string' || !file.startsWith(distMain + path.sep)) return
        if (reloadTimer) clearTimeout(reloadTimer)
        reloadTimer = setTimeout(load, 300)
      })
      const heartbeat = setInterval(() => {
        for (const client of clients) client.write(': ping\n\n')
      }, 20000)
      heartbeat.unref()

      server.middlewares.use('/__bridge', (req, res, next) => {
        const url = new URL(req.url ?? '/', 'http://localhost')
        const route = url.pathname
        const fail = (error: unknown): void => {
          sendJson(res, 500, { ok: false, error: { code: 'BRIDGE_ERROR', message: String(error) } })
        }

        if (route === '/events' && req.method === 'GET') {
          res.writeHead(200, {
            'Content-Type': 'text/event-stream',
            'Cache-Control': 'no-cache',
            Connection: 'keep-alive',
          })
          res.write(': connected\n\n')
          clients.add(res)
          req.on('close', () => clients.delete(res))
          return
        }

        if (route === '/rpc' && req.method === 'POST') {
          void (async () => {
            const request = JSON.parse(await readBody(req)) as { method: string; params?: unknown }
            const handler = handlers[request.method]
            if (typeof handler !== 'function') {
              sendJson(res, 404, { ok: false, error: { code: 'UNKNOWN_METHOD', message: request.method } })
              return
            }
            try {
              const data = await handler(request.params ?? {})
              // `run` already answers { ok, data | error }; do not wrap it twice.
              sendJson(res, 200, request.method === 'run' ? data : { ok: true, data })
            } catch (error) {
              fail(error)
            }
          })().catch(fail)
          return
        }

        if (route === '/media' && req.method === 'GET') {
          const file = url.searchParams.get('path')
          if (!file) {
            sendJson(res, 400, { ok: false, error: { code: 'BAD_REQUEST', message: 'path is required' } })
            return
          }
          const response = (bridge.mediaResponse as (b: unknown, f: string, r: string | null) => Response)(
            bridge,
            file,
            req.headers.range ?? null,
          )
          const out: Record<string, string> = {}
          response.headers.forEach((value, key) => {
            out[key] = value
          })
          res.writeHead(response.status, out)
          if (!response.body) {
            res.end()
            return
          }
          const stream = Readable.fromWeb(response.body as import('node:stream/web').ReadableStream)
          // Stop reading the file when the client goes away (the request stream
          // closes as soon as it has been read, long before the response ends).
          res.on('close', () => stream.destroy())
          stream.on('error', () => res.destroy())
          stream.pipe(res)
          return
        }

        next()
      })
    },
  }
}
