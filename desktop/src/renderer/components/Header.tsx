import { FolderOpen, Sparkles } from 'lucide-react'

import logo from '../assets/logo.svg'
import { baseName, formatTime } from '../format'
import { useApp } from '../store'

export function Header() {
  const video = useApp((state) => state.video)
  const transcript = useApp((state) => state.transcript)
  const job = useApp((state) => state.job)
  const openVideo = useApp((state) => state.openVideo)
  const transcribe = useApp((state) => state.transcribe)

  return (
    <header className="flex h-16 shrink-0 items-center gap-3 border-b-2 border-ink px-4">
      <div className="flex shrink-0 items-center gap-2.5">
        <img src={logo} alt="" className="h-8 w-8" draggable={false} />
        <div className="font-display text-2xl leading-none tracking-[0.035em] uppercase">
          AI Caption{' '}
          <b className="bg-marker px-1.5 pt-0.5 font-normal">Pro</b>
        </div>
      </div>

      <div className="mx-auto flex min-w-0 items-center gap-2">
        {video ? (
          <>
            <span className="truncate text-[13px] font-extrabold">{baseName(video.path)}</span>
            {video.width && video.height ? (
              <span className="chip">
                {video.width}×{video.height}
              </span>
            ) : null}
            <span className="chip">{formatTime(video.duration)}</span>
            {video.fps ? <span className="chip">{Math.round(video.fps)} fps</span> : null}
            {transcript ? <span className="chip chip-ink">{transcript.language}</span> : null}
          </>
        ) : (
          <span className="font-mono text-[11px] font-bold tracking-[0.08em] uppercase text-ink-3">
            Open a video to get started
          </span>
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
