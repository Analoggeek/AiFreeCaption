/**
 * Streaming a local file to the renderer with range support.
 *
 * Used by the `media://` protocol of the app and by `/__bridge/media` of the
 * dev server; only files the bridge has allowed are served.
 */

import fs from 'node:fs'
import path from 'node:path'
import { Readable } from 'node:stream'

import type { Bridge } from './bridge'

const MIME: Record<string, string> = {
  '.mp4': 'video/mp4',
  '.m4v': 'video/mp4',
  '.mov': 'video/quicktime',
  '.webm': 'video/webm',
  '.mkv': 'video/x-matroska',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.webp': 'image/webp',
  '.mp3': 'audio/mpeg',
  '.wav': 'audio/wav',
  '.m4a': 'audio/mp4',
}

export function encodeMediaPath(file: string): string {
  return Buffer.from(file, 'utf8').toString('base64url')
}

export function decodeMediaPath(encoded: string): string {
  return Buffer.from(encoded, 'base64url').toString('utf8')
}

/** A range-capable response for one allowed file. */
export function mediaResponse(bridge: Bridge, file: string, rangeHeader: string | null): Response {
  if (!file || !bridge.isAllowedMedia(file)) return new Response('Forbidden', { status: 403 })

  let size: number
  try {
    const stat = fs.statSync(file)
    if (!stat.isFile()) return new Response('Not found', { status: 404 })
    size = stat.size
  } catch {
    return new Response('Not found', { status: 404 })
  }

  const type = MIME[path.extname(file).toLowerCase()] ?? 'application/octet-stream'
  const headers = new Headers({
    'Content-Type': type,
    'Accept-Ranges': 'bytes',
    'Cache-Control': 'no-store',
  })

  const match = /^bytes=(\d*)-(\d*)$/.exec(rangeHeader ?? '')
  if (match && (match[1] || match[2])) {
    let start = match[1] ? Number(match[1]) : 0
    let end = match[2] ? Number(match[2]) : size - 1
    if (!match[1]) {
      // suffix range: the last N bytes
      start = Math.max(0, size - Number(match[2]))
      end = size - 1
    }
    if (Number.isNaN(start) || Number.isNaN(end) || start > end || start >= size) {
      return new Response(null, { status: 416, headers: { 'Content-Range': `bytes */${size}` } })
    }
    end = Math.min(end, size - 1)
    headers.set('Content-Range', `bytes ${start}-${end}/${size}`)
    headers.set('Content-Length', String(end - start + 1))
    const stream = Readable.toWeb(fs.createReadStream(file, { start, end })) as ReadableStream
    return new Response(stream, { status: 206, headers })
  }

  headers.set('Content-Length', String(size))
  const stream = Readable.toWeb(fs.createReadStream(file)) as ReadableStream
  return new Response(stream, { status: 200, headers })
}

/** `media://file/<base64url path>` -> the file, if the bridge allows it. */
export function serveMedia(bridge: Bridge, request: Request): Response {
  let file = ''
  try {
    const url = new URL(request.url)
    const token = url.pathname.replace(/^\/+/, '').split('/').pop() ?? ''
    file = decodeMediaPath(decodeURIComponent(token))
  } catch {
    return new Response('Bad request', { status: 400 })
  }
  return mediaResponse(bridge, file, request.headers.get('range'))
}
