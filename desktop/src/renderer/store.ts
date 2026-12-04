/** Application state and every action that talks to the engine. */

import { create } from 'zustand'

import type {
  AppInfo,
  CueDocument,
  CuesResult,
  EngineEvent,
  EngineInfo,
  ExportResult,
  FontInfo,
  MediaInfo,
  ModelInfo,
  ModelsResult,
  RenderResult,
  Settings,
  StyleLibrary,
  Transcript,
} from '../shared/types'
import { bridge, failureOf, newRunId } from './bridge'
import { baseName, stem } from './format'
import { applyCueEdit } from './transcript'

export interface Notice {
  kind: 'info' | 'success' | 'error'
  text: string
  action?: { label: string; path: string }
}

export interface Job {
  id: string
  label: string
  stage: string
  progress: number
  message: string
}

export interface Still {
  url: string
  time: number
  seq: number
}

export interface StyleOverrides {
  style: Record<string, unknown>
}

interface State {
  ready: boolean
  appInfo: AppInfo | null
  engineInfo: EngineInfo | null
  /** Why the engine could not be started, or null when it is running. */
  engineError: string | null
  library: StyleLibrary | null
  fonts: FontInfo[]
  models: ModelInfo[]
  settings: Settings
  video: MediaInfo | null
  transcript: Transcript | null
  transcriptPath: string | null
  cues: CueDocument | null
  overrides: StyleOverrides
  time: number
  playing: boolean
  seek: { time: number; seq: number }
  still: Still | null
  preview: { url: string; path: string } | null
  previewActive: boolean
  job: Job | null
  notice: Notice | null

  init(): Promise<void>
  openVideo(path?: string): Promise<void>
  openSample(): Promise<void>
  refreshModels(): Promise<void>
  installModel(id: string): Promise<void>
  deleteModel(id: string): Promise<void>
  transcribe(): Promise<void>
  setStyle(id: string): Promise<void>
  setStyleOverride(patch: Record<string, unknown>): void
  resetStyleOverrides(): void
  updateSettings(patch: Partial<Settings>): Promise<void>
  setTime(time: number): void
  setPlaying(playing: boolean): void
  seekTo(time: number): void
  refreshCues(): Promise<void>
  requestStill(time: number): Promise<void>
  renderPreview(): Promise<void>
  setPreviewActive(active: boolean): void
  editCue(index: number, text: string): Promise<void>
  exportVideo(): Promise<void>
  exportSubtitles(format: 'srt' | 'vtt' | 'txt' | 'json' | 'ass'): Promise<void>
  cancelJob(): Promise<void>
  dismissNotice(): void
}

let stillSeq = 0
let stillRunning = false
let stillQueued: number | null = null

/** URL of a local file, with a version so a new render is never cached. */
function mediaUrl(file: string, version: number | string): string {
  const url = new URL(bridge.mediaUrl(file), window.location.href)
  url.searchParams.set('v', String(version))
  return url.toString()
}

export const useApp = create<State>()((set, get) => {
  const styleArgs = (): string[] => {
    const { settings, overrides } = get()
    const args = ['--style', settings.styleId]
    if (settings.emoji === true) args.push('--emoji')
    if (settings.emoji === false) args.push('--no-emoji')
    if (settings.hideFillers) args.push('--hide-fillers')
    if (Object.keys(overrides.style).length > 0) args.push('--style-json', JSON.stringify(overrides.style))
    return args
  }

  /** Run a long engine command as the one visible job. */
  const track = async <T>(
    label: string,
    id: string,
    run: (onEvent: (event: EngineEvent) => void) => Promise<T>,
  ): Promise<T> => {
    if (get().job) throw new Error('Another task is still running.')
    set({ job: { id, label, stage: 'start', progress: 0, message: '' } })
    const onEvent = (event: EngineEvent): void => {
      set((state) =>
        state.job && state.job.id === id
          ? {
              job: {
                ...state.job,
                stage: event.type === 'progress' ? event.stage : state.job.stage,
                progress: event.type === 'progress' ? event.progress : state.job.progress,
                message: event.message ?? state.job.message,
              },
            }
          : state,
      )
    }
    try {
      return await run(onEvent)
    } catch (error) {
      const failure = failureOf(error)
      if (failure.code !== 'CANCELLED') {
        set({ notice: { kind: 'error', text: `${label} failed: ${failure.message}` } })
      } else {
        set({ notice: { kind: 'info', text: `${label} cancelled.` } })
      }
      throw error
    } finally {
      set((state) => (state.job && state.job.id === id ? { job: null } : state))
    }
  }

  const guard = (): boolean => {
    if (get().job) {
      set({ notice: { kind: 'info', text: `Wait for "${get().job?.label}" to finish first.` } })
      return false
    }
    return true
  }

  return {
    ready: false,
    appInfo: null,
    engineInfo: null,
    engineError: null,
    library: null,
    fonts: [],
    models: [],
    settings: {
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
    },
    video: null,
    transcript: null,
    transcriptPath: null,
    cues: null,
    overrides: { style: {} },
    time: 0,
    playing: false,
    seek: { time: 0, seq: 0 },
    still: null,
    preview: null,
    previewActive: false,
    job: null,
    notice: null,

    init: async () => {
      try {
        const [appInfo, engineInfo, library, settings, models, fonts] = await Promise.all([
          bridge.app(),
          bridge.run(newRunId('info'), 'info') as Promise<EngineInfo>,
          bridge.run(newRunId('styles'), 'styles') as Promise<StyleLibrary>,
          bridge.getSettings(),
          bridge.run(newRunId('models'), 'models') as Promise<ModelsResult>,
          bridge.run(newRunId('fonts'), 'fonts') as Promise<{ fonts: FontInfo[] }>,
        ])
        const styleId = library.styles.some((preset) => preset.id === settings.styleId)
          ? settings.styleId
          : (library.styles[0]?.id ?? 'hormozi')
        set({
          ready: true,
          appInfo,
          engineInfo,
          engineError: null,
          library,
          settings: { ...settings, styleId },
          models: models.models,
          fonts: fonts.fonts.filter((font) => font.id !== 'noto-color-emoji'),
        })
      } catch (error) {
        const failure = failureOf(error)
        // The reason stays on screen in the banner above the workspace, so
        // it is not repeated as a notice that can be dismissed.
        set({ ready: true, engineError: failure.message })
      }
    },

    openVideo: async (path) => {
      try {
        const file = path ?? (await bridge.openVideo())
        if (!file) return
        const info = (await bridge.run(newRunId('probe'), 'probe', [file])) as MediaInfo
        if (!info.hasVideo && !info.hasAudio) {
          set({ notice: { kind: 'error', text: 'That file has no video or audio stream.' } })
          return
        }
        set({
          video: info,
          transcript: null,
          transcriptPath: null,
          cues: null,
          still: null,
          preview: null,
          previewActive: false,
          time: 0,
          playing: false,
          seek: { time: 0, seq: get().seek.seq + 1 },
        })
        const saved = await bridge.loadTranscript(file)
        if (saved) {
          const transcriptPath = await bridge.saveTranscript(file, saved)
          set({ transcript: saved, transcriptPath })
        }
      } catch (error) {
        const failure = failureOf(error)
        set({ notice: { kind: 'error', text: `Could not open the file: ${failure.message}` } })
      }
    },

    openSample: async () => {
      try {
        const sample = await bridge.sample()
        if (!sample) {
          set({ notice: { kind: 'info', text: 'This build has no demo clip.' } })
          return
        }
        await bridge.saveTranscript(sample.video, sample.transcript)
        await get().openVideo(sample.video)
      } catch (error) {
        set({ notice: { kind: 'error', text: `Could not open the demo: ${failureOf(error).message}` } })
      }
    },

    refreshModels: async () => {
      const result = (await bridge.run(newRunId('models'), 'models')) as ModelsResult
      set({ models: result.models })
    },

    installModel: async (id) => {
      if (!guard()) return
      const runId = newRunId('download')
      try {
        await track(`Downloading the ${id} model`, runId, (onEvent) => bridge.run(runId, 'download-model', [id], onEvent))
        await get().refreshModels()
        set({ notice: { kind: 'success', text: `The ${id} model is installed.` } })
      } catch {
        // the notice is already set
      }
    },

    deleteModel: async (id) => {
      try {
        await bridge.run(newRunId('delete'), 'delete-model', [id])
        await get().refreshModels()
      } catch (error) {
        set({ notice: { kind: 'error', text: failureOf(error).message } })
      }
    },

    transcribe: async () => {
      const { video, settings } = get()
      if (!video || !guard()) return
      const runId = newRunId('transcribe')
      const args = [video.path, '--model', settings.model, '--download']
      if (settings.language !== 'auto') args.push('--language', settings.language)
      try {
        const transcript = (await track('Transcribing', runId, (onEvent) =>
          bridge.run(runId, 'transcribe', args, onEvent),
        )) as Transcript
        const transcriptPath = await bridge.saveTranscript(video.path, transcript)
        set({ transcript, transcriptPath, still: null })
        await get().refreshModels()
      } catch {
        // the notice is already set
      }
    },

    setStyle: async (id) => {
      set((state) => ({ settings: { ...state.settings, styleId: id } }))
      await bridge.setSettings({ styleId: id })
    },

    setStyleOverride: (patch) => {
      set((state) => {
        const style = { ...state.overrides.style }
        for (const [key, value] of Object.entries(patch)) {
          if (value === undefined) delete style[key]
          else style[key] = value
        }
        return { overrides: { style } }
      })
    },

    resetStyleOverrides: () => set({ overrides: { style: {} } }),

    updateSettings: async (patch) => {
      set((state) => ({ settings: { ...state.settings, ...patch } }))
      try {
        const settings = await bridge.setSettings(patch)
        set({ settings })
      } catch {
        // keep the local value; it is only a preference
      }
    },

    setTime: (time) => set({ time }),
    setPlaying: (playing) => set({ playing }),

    seekTo: (time) => set((state) => ({ time, seek: { time, seq: state.seek.seq + 1 } })),

    refreshCues: async () => {
      const { transcriptPath } = get()
      if (!transcriptPath) return
      try {
        const result = (await bridge.run(newRunId('cues'), 'cues', [
          '--transcript',
          transcriptPath,
          ...styleArgs(),
        ])) as CuesResult
        set({ cues: result.cues })
      } catch (error) {
        set({ notice: { kind: 'error', text: `Could not build the captions: ${failureOf(error).message}` } })
      }
    },

    requestStill: async (time) => {
      const { video, transcriptPath } = get()
      if (!video || !transcriptPath || !video.width || !video.height) return
      if (stillRunning) {
        stillQueued = time
        return
      }
      stillRunning = true
      try {
        let target: number | null = time
        while (target !== null) {
          const at = target
          stillQueued = null
          stillSeq += 1
          const seq = stillSeq
          const output = await bridge.tempPath('still.png')
          await bridge.run(`still-${seq}`, 'still', [
            '--transcript',
            transcriptPath,
            ...styleArgs(),
            '--time',
            at.toFixed(3),
            '--width',
            String(video.width),
            '--height',
            String(video.height),
            '--transparent',
            '--out',
            output,
          ])
          set({ still: { url: mediaUrl(output, seq), time: at, seq } })
          target = stillQueued
        }
      } catch (error) {
        set({ notice: { kind: 'error', text: `Preview failed: ${failureOf(error).message}` } })
      } finally {
        stillRunning = false
      }
    },

    renderPreview: async () => {
      const { video, transcriptPath } = get()
      if (!video || !transcriptPath || !video.width || !video.height || !guard()) return
      const scale = Math.min(1, 360 / Math.min(video.width, video.height)).toFixed(4)
      const runId = newRunId('preview')
      try {
        const output = await bridge.tempPath('preview.mp4')
        const result = (await track('Rendering the preview', runId, (onEvent) =>
          bridge.run(
            runId,
            'render',
            [
              '--input',
              video.path,
              '--transcript',
              transcriptPath,
              ...styleArgs(),
              '--out',
              output,
              '--scale',
              scale,
              '--preset',
              'veryfast',
              '--crf',
              '26',
              '--audio',
              'aac',
            ],
            onEvent,
          ),
        )) as RenderResult
        set({
          preview: { url: mediaUrl(result.output, Date.now()), path: result.output },
          previewActive: true,
          playing: false,
        })
      } catch {
        // the notice is already set
      }
    },

    setPreviewActive: (active) => set({ previewActive: active, playing: false }),

    editCue: async (index, text) => {
      const { cues, transcript, video } = get()
      if (!cues || !transcript || !video) return
      const cue = cues.cues[index]
      if (!cue) return
      const next = applyCueEdit(transcript, cue, text)
      try {
        const transcriptPath = await bridge.saveTranscript(video.path, next)
        set({ transcript: next, transcriptPath })
      } catch (error) {
        set({ notice: { kind: 'error', text: `Could not save the change: ${failureOf(error).message}` } })
      }
    },

    exportVideo: async () => {
      const { video, transcriptPath, settings } = get()
      if (!video || !transcriptPath || !guard()) return
      const extension = settings.exportCodec === 'prores' ? 'mov' : settings.exportCodec === 'vp9' ? 'webm' : 'mp4'
      const output = await bridge.saveFile({
        defaultPath: `${stem(video.path)}-captioned.${extension}`,
        filters: [{ name: 'Video', extensions: [extension] }],
      })
      if (!output) return
      const runId = newRunId('render')
      try {
        const result = (await track('Exporting the video', runId, (onEvent) =>
          bridge.run(
            runId,
            'render',
            [
              '--input',
              video.path,
              '--transcript',
              transcriptPath,
              ...styleArgs(),
              '--out',
              output,
              '--codec',
              settings.exportCodec,
              '--crf',
              String(settings.exportCrf),
              '--preset',
              settings.exportPreset,
              '--audio',
              settings.exportAudio,
            ],
            onEvent,
          ),
        )) as RenderResult
        set({
          notice: {
            kind: 'success',
            text: `Saved ${baseName(result.output)} (${result.width}×${result.height}).`,
            action: { label: 'Show in folder', path: result.output },
          },
        })
      } catch {
        // the notice is already set
      }
    },

    exportSubtitles: async (format) => {
      const { video, transcriptPath, settings } = get()
      if (!video || !transcriptPath || !guard()) return
      const output = await bridge.saveFile({
        defaultPath: `${stem(video.path)}.${format}`,
        filters: [{ name: format.toUpperCase(), extensions: [format] }],
      })
      if (!output) return
      const args = ['--transcript', transcriptPath, ...styleArgs(), '--format', format, '--out', output]
      if (settings.uppercase) args.push('--uppercase')
      if (settings.stripEmoji) args.push('--strip-emoji')
      try {
        const result = (await bridge.run(newRunId('export'), 'export', args)) as ExportResult
        set({
          notice: {
            kind: 'success',
            text: `Saved ${baseName(result.output)} (${result.cues} captions).`,
            action: { label: 'Show in folder', path: result.output },
          },
        })
      } catch (error) {
        set({ notice: { kind: 'error', text: `Export failed: ${failureOf(error).message}` } })
      }
    },

    cancelJob: async () => {
      const job = get().job
      if (job) await bridge.cancel(job.id)
    },

    dismissNotice: () => set({ notice: null }),
  }
})

/** The style that the engine will use: defaults, then preset, then overrides. */
export function resolvedStyle(state: Pick<State, 'library' | 'settings' | 'overrides'>): Record<string, unknown> {
  const preset = state.library?.styles.find((item) => item.id === state.settings.styleId)
  return {
    ...(state.library?.defaults.style ?? {}),
    ...(preset?.style ?? {}),
    ...state.overrides.style,
  }
}
