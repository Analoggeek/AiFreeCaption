import { X } from 'lucide-react'

import { useApp } from '../store'

/** "ffmpeg version n9.0.2-17-g2a571b60" -> "9.0.2". */
function shortVersion(text: string): string {
  return /\bn?(\d+\.\d+(?:\.\d+)?)/.exec(text)?.[1] ?? text
}

export function StatusBar() {
  const engine = useApp((state) => state.engineInfo)
  const appInfo = useApp((state) => state.appInfo)
  const job = useApp((state) => state.job)
  const cancelJob = useApp((state) => state.cancelJob)

  return (
    <footer className="flex h-8 shrink-0 items-center gap-3 border-t border-white/5 px-4 text-[11px] text-slate-500">
      <span>Engine {engine?.version ?? '—'}</span>
      <span>FFmpeg {engine?.ffmpeg.version ? shortVersion(engine.ffmpeg.version) : (engine?.ffmpeg.error ?? '—')}</span>
      {engine?.fonts ? <span>{engine.fonts} fonts</span> : null}
      <span className="ml-auto truncate">{appInfo?.engine}</span>

      {job ? (
        <div className="flex items-center gap-2 text-slate-300">
          <span className="max-w-48 truncate">{job.message || job.label}</span>
          <div className="h-1.5 w-36 overflow-hidden rounded-full bg-white/10">
            <div className="h-full bg-cyan-400 transition-all" style={{ width: `${Math.round(job.progress * 100)}%` }} />
          </div>
          <span className="w-8 tabular-nums">{Math.round(job.progress * 100)}%</span>
          <button type="button" className="btn-ghost" onClick={() => void cancelJob()} title="Cancel">
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      ) : null}
    </footer>
  )
}
