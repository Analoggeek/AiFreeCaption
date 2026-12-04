/**
 * Types shared by the main process, the preload script and the renderer.
 *
 * Everything the engine returns is described here, so the UI never has to
 * guess a field name of the JSON-lines protocol.
 */

export interface EngineProgressEvent {
  type: 'progress'
  stage: string
  progress: number
  message?: string
  elapsedMs?: number
  [key: string]: unknown
}

export interface EngineWarningEvent {
  type: 'warning'
  code: string
  message: string
  [key: string]: unknown
}

export type EngineEvent = EngineProgressEvent | EngineWarningEvent

export interface EngineFailure {
  code: string
  message: string
  details?: unknown
}

export interface Word {
  text: string
  start: number
  end: number
  i?: number
  emphasis?: boolean
  emoji?: string | null
  probability?: number
}

export interface TranscriptSegment {
  id: number
  start: number
  end: number
  text: string
  words: Word[]
}

export interface Transcript {
  version: number
  engine?: string
  model?: string
  language: string
  languageProbability?: number
  duration: number
  text?: string
  segments: TranscriptSegment[]
}

export interface Cue {
  start: number
  end: number
  lines: Word[][]
}

export interface CueDocument {
  version: number
  language: string
  cues: Cue[]
}

export interface CuesResult {
  cues: CueDocument
  style: Record<string, unknown>
  grouping: Record<string, unknown>
  duration: number | null
}

export interface StylePreset {
  id: string
  name: string
  tagline: string
  bestFor: string
  previewText: string
  style: Record<string, unknown>
  grouping: Record<string, unknown>
}

export interface StyleLibrary {
  defaults: { style: Record<string, unknown>; grouping: Record<string, unknown> }
  styles: StylePreset[]
}

export interface ModelInfo {
  id: string
  repo: string | null
  downloadMb: number
  englishOnly: boolean
  installed: boolean
  sizeBytes: number
  recommended: boolean
}

export interface ModelsResult {
  models: ModelInfo[]
  dir: string
}

export interface FontInfo {
  id: string
  family: string
  subfamily: string
  fullName: string
  weight: number
  scripts: string[]
  [key: string]: unknown
}

export interface MediaInfo {
  path: string
  duration: number | null
  width: number | null
  height: number | null
  fps: number | null
  videoCodec: string | null
  pixFmt: string | null
  colorSpace: string | null
  colorRange: string | null
  audioCodec: string | null
  sampleRate: number | null
  channels: number | null
  sizeBytes: number | null
  container: string | null
  hasVideo: boolean
  hasAudio: boolean
}

export interface EngineInfo {
  product: string
  vendor: string
  version: string
  python: string
  platform: string
  sharedDir: string | null
  fontsDir: string | null
  dataDir: string
  modelsDir: string
  models: string[]
  ffmpeg: { path: string | null; version?: string; error?: string }
  fonts?: number
  styles?: string[]
}

export interface RenderResult {
  output: string
  duration: number | null
  width: number | null
  height: number | null
  cues: number
  emojiSprites: number
  codec: string
}

export interface ExportResult {
  output: string
  bytes: number
  format: string
  cues: number
}

export interface StillResult {
  output: string
  time: number
  transparent: boolean
}

export interface AppInfo {
  version: string
  platform: string
  arch: string
  electron: string | null
  dev: boolean
  engine: string
  sharedDir: string
  dataDir: string
  workDir: string
}

export interface Settings {
  model: string
  language: string
  styleId: string
  emoji: boolean | null
  hideFillers: boolean
  exportCodec: 'h264' | 'h265' | 'vp9' | 'prores' | 'nvenc'
  exportCrf: number
  exportPreset: string
  exportAudio: 'auto' | 'copy' | 'aac' | 'none'
  uppercase: boolean
  stripEmoji: boolean
}

export interface SaveFileOptions {
  defaultPath: string
  filters: { name: string; extensions: string[] }[]
}

/** The API the preload script exposes as `window.aicaption`. */
export interface BridgeApi {
  app(): Promise<AppInfo>
  /** Run an engine command; `id` is used to report events and to cancel it. */
  run(id: string, command: string, args?: string[], onEvent?: (event: EngineEvent) => void): Promise<unknown>
  cancel(id: string): Promise<void>
  /** URL the renderer can load a local file (video, preview, still) from. */
  mediaUrl(path: string): string
  openVideo(): Promise<string | null>
  saveFile(options: SaveFileOptions): Promise<string | null>
  loadTranscript(video: string): Promise<Transcript | null>
  saveTranscript(video: string, transcript: Transcript): Promise<string>
  tempPath(name: string): Promise<string>
  /** A bundled demo clip with a ready-made transcript, or null when there is none. */
  sample(): Promise<{ video: string; transcript: Transcript } | null>
  getSettings(): Promise<Settings>
  setSettings(patch: Partial<Settings>): Promise<Settings>
  showInFolder(path: string): Promise<void>
  /** Electron only: absolute path of a dropped file. */
  pathForFile?(file: File): string
}

declare global {
  interface Window {
    aicaption?: BridgeApi
  }
}

export const DEFAULT_SETTINGS: Settings = {
  model: 'base',
  language: 'auto',
  styleId: 'hormozi',
  emoji: null,
  hideFillers: false,
  exportCodec: 'h264',
  exportCrf: 18,
  exportPreset: 'medium',
  exportAudio: 'auto',
  uppercase: false,
  stripEmoji: false,
}
