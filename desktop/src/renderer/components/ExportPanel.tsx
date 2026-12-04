import { Download, FileText, Film } from 'lucide-react'

import type { Settings } from '../../shared/types'
import { useApp } from '../store'

const SUBTITLES = ['srt', 'vtt', 'txt', 'json', 'ass'] as const

export function ExportPanel() {
  const video = useApp((state) => state.video)
  const transcriptPath = useApp((state) => state.transcriptPath)
  const settings = useApp((state) => state.settings)
  const job = useApp((state) => state.job)
  const exportVideo = useApp((state) => state.exportVideo)
  const exportSubtitles = useApp((state) => state.exportSubtitles)
  const updateSettings = useApp((state) => state.updateSettings)

  const disabled = !video || !transcriptPath || Boolean(job)

  return (
    <div className="flex flex-col gap-5">
      <section className="flex flex-col gap-2">
        <span className="panel-title">Video</span>
        <p className="text-[11px] leading-relaxed text-slate-500">
          Burns the captions into a copy of the video at full resolution.
        </p>
        <button type="button" className="btn-primary justify-center py-2" disabled={disabled} onClick={() => void exportVideo()}>
          <Film className="h-3.5 w-3.5" />
          Export captioned video
        </button>

        <label className="label mt-2">
          Codec
          <select
            className="field w-40"
            value={settings.exportCodec}
            onChange={(event) => void updateSettings({ exportCodec: event.target.value as Settings['exportCodec'] })}
          >
            <option value="h264">H.264 (MP4)</option>
            <option value="h265">H.265 (MP4)</option>
            <option value="vp9">VP9 (WebM)</option>
            <option value="prores">ProRes (MOV)</option>
            <option value="nvenc">NVIDIA NVENC</option>
          </select>
        </label>
        <label className="label">
          Quality (CRF {settings.exportCrf})
          <span className="w-40">
            <input
              type="range"
              className="w-full"
              min={12}
              max={34}
              step={1}
              value={settings.exportCrf}
              onChange={(event) => void updateSettings({ exportCrf: Number(event.target.value) })}
            />
          </span>
        </label>
        <label className="label">
          Encoder speed
          <select
            className="field w-40"
            value={settings.exportPreset}
            onChange={(event) => void updateSettings({ exportPreset: event.target.value })}
          >
            <option value="veryfast">Very fast</option>
            <option value="fast">Fast</option>
            <option value="medium">Medium</option>
            <option value="slow">Slow</option>
          </select>
        </label>
        <label className="label">
          Audio
          <select
            className="field w-40"
            value={settings.exportAudio}
            onChange={(event) => void updateSettings({ exportAudio: event.target.value as Settings['exportAudio'] })}
          >
            <option value="auto">Keep when possible</option>
            <option value="copy">Copy</option>
            <option value="aac">Re-encode (AAC)</option>
            <option value="none">Remove</option>
          </select>
        </label>
      </section>

      <section className="flex flex-col gap-2">
        <span className="panel-title">Subtitle files</span>
        <div className="grid grid-cols-5 gap-1.5">
          {SUBTITLES.map((format) => (
            <button
              key={format}
              type="button"
              className="btn justify-center uppercase"
              disabled={disabled}
              onClick={() => void exportSubtitles(format)}
            >
              {format}
            </button>
          ))}
        </div>
        <label className="label mt-1">
          Uppercase
          <input
            type="checkbox"
            className="h-4 w-4 accent-cyan-400"
            checked={settings.uppercase}
            onChange={(event) => void updateSettings({ uppercase: event.target.checked })}
          />
        </label>
        <label className="label">
          Leave emoji out
          <input
            type="checkbox"
            className="h-4 w-4 accent-cyan-400"
            checked={settings.stripEmoji}
            onChange={(event) => void updateSettings({ stripEmoji: event.target.checked })}
          />
        </label>
      </section>

      {!transcriptPath ? (
        <p className="flex items-center gap-2 rounded-lg border border-white/5 bg-white/[0.03] px-3 py-2 text-[11px] text-slate-500">
          <FileText className="h-3.5 w-3.5 shrink-0" />
          Transcribe the video first; exports use the edited captions.
        </p>
      ) : (
        <p className="flex items-center gap-2 text-[11px] text-slate-600">
          <Download className="h-3.5 w-3.5 shrink-0" />
          You choose where each file is saved.
        </p>
      )}
    </div>
  )
}
