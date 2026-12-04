import { X } from 'lucide-react'

import { useApp } from '../store'

/** "ffmpeg version n9.0.2-17-g2a571b60" -> "9.0.2". */
function shortVersion(text: string): string {
  return /\bn?(\d+\.\d+(?:\.\d+)?)/.exec(text)?.[1] ?? text
}

export function StatusBar() {
  const engine = useApp((state) => state.engineInfo)
  const engineError = useApp((state) => state.engineError)
  const appInfo = useApp((state) => state.appInfo)
  const job = useApp((state) => state.job)
  const cancelJob = useApp((state) => state.cancelJob)

  return (
    <footer className="flex h-8 shrink-0 items-center gap-4 border-t-2 border-ink bg-ink px-4 font-mono text-[11px] font-bold tracking-[0.06em] uppercase text-paper/80">
      {engineError ? (
        <span className="text-hot">Engine unavailable</span>
      ) : (
        <span>Engine {engine?.version ?? '—'}</span>
      )}
      <span>
        FFmpeg {engine?.ffmpeg.version ? shortVersion(engine.ffmpeg.version) : (engine?.ffmpeg.error ?? '—')}
      </span>
      {engine?.fonts ? <span>{engine.fonts} fonts</span> : null}
      <span className="ml-auto truncate text-paper/60">{appInfo?.engine}</span>

      {job ? (
        <div className="flex items-center gap-2 text-paper">
          <span className="max-w-48 truncate">{job.message || job.label}</span>
          <div className="h-2.5 w-36 overflow-hidden border border-paper/50 bg-paper/10">
            <div
              className="h-full bg-marker transition-all"
              style={{ width: `${Math.round(job.progress * 100)}%` }}
            />
          </div>
          <span className="w-8 tabular-nums text-marker">{Math.round(job.progress * 100)}%</span>
          <button
            type="button"
            className="btn-ghost text-paper hover:bg-marker hover:text-ink"
            onClick={() => void cancelJob()}
            title="Cancel"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      ) : null}
    </footer>
  )
}
