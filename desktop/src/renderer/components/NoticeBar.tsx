import { AlertCircle, CheckCircle2, Info, X } from 'lucide-react'

import { bridge } from '../bridge'
import { useApp } from '../store'

export function NoticeBar() {
  const notice = useApp((state) => state.notice)
  const dismiss = useApp((state) => state.dismissNotice)
  if (!notice) return null

  const Icon = notice.kind === 'error' ? AlertCircle : notice.kind === 'success' ? CheckCircle2 : Info
  const tone =
    notice.kind === 'error'
      ? 'border-rose-500/40 bg-rose-950/80 text-rose-100'
      : notice.kind === 'success'
        ? 'border-emerald-500/40 bg-emerald-950/80 text-emerald-100'
        : 'border-white/10 bg-[#151922] text-slate-200'

  return (
    <div className="fixed bottom-11 right-5 z-50 max-w-md">
      <div className={`flex items-start gap-2.5 rounded-xl border px-3 py-2.5 text-xs shadow-2xl backdrop-blur ${tone}`}>
        <Icon className="mt-0.5 h-4 w-4 shrink-0" />
        <div className="min-w-0 flex-1 leading-relaxed">
          {notice.text}
          {notice.action ? (
            <button
              type="button"
              className="ml-2 underline underline-offset-2"
              onClick={() => void bridge.showInFolder(notice.action?.path ?? '')}
            >
              {notice.action.label}
            </button>
          ) : null}
        </div>
        <button type="button" className="opacity-60 hover:opacity-100" onClick={dismiss} aria-label="Dismiss">
          <X className="h-3.5 w-3.5" />
        </button>
      </div>
    </div>
  )
}
