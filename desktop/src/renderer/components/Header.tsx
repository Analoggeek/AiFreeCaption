import { FolderOpen, Sparkles } from 'lucide-react'

import { baseName, formatTime } from '../format'
import { useApp } from '../store'

export function Header() {
  const video = useApp((state) => state.video)
  const transcript = useApp((state) => state.transcript)
  const job = useApp((state) => state.job)
  const openVideo = useApp((state) => state.openVideo)
  const transcribe = useApp((state) => state.transcribe)

  return (
    <header className="flex h-14 shrink-0 items-center gap-3 border-b border-white/5 px-4">
      <div className="flex items-center gap-2.5">
        <div className="grid h-8 w-8 place-items-center rounded-lg bg-cyan-400 text-xs font-black tracking-tighter text-slate-950">
          CC
        </div>
        <div className="leading-tight">
          <div className="text-sm font-semibold">AI Caption Pro</div>
          <div className="text-[11px] text-slate-500">Offline captions by Analoggeek</div>
        </div>
      </div>

      <div className="mx-auto flex min-w-0 items-center gap-2 text-xs text-slate-400">
        {video ? (
          <>
            <span className="truncate font-medium text-slate-200">{baseName(video.path)}</span>
            {video.width && video.height ? (
              <span className="chip">
                {video.width}×{video.height}
              </span>
            ) : null}
            <span className="chip">{formatTime(video.duration)}</span>
            {video.fps ? <span className="chip">{Math.round(video.fps)} fps</span> : null}
            {transcript ? <span className="chip text-cyan-300">{transcript.language}</span> : null}
          </>
        ) : (
          <span>Open a video to get started</span>
        )}
      </div>

      <button type="button" className="btn" onClick={() => void openVideo()}>
        <FolderOpen className="h-3.5 w-3.5" />
        Open video
      </button>
      <button
        type="button"
        className="btn-primary"
        disabled={!video || Boolean(job)}
        onClick={() => void transcribe()}
        title={transcript ? 'Run speech-to-text again' : 'Run speech-to-text'}
      >
        <Sparkles className="h-3.5 w-3.5" />
        {transcript ? 'Re-transcribe' : 'Transcribe'}
      </button>
    </header>
  )
}
