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
      ? 'border-ink bg-hot text-ink shadow-[5px_5px_0_#131312]'
      : notice.kind === 'success'
        ? 'border-ink bg-marker text-ink shadow-[5px_5px_0_#131312]'
        : 'border-ink bg-ink text-paper shadow-[5px_5px_0_#ffe500]'

  return (
    <div className="fixed bottom-12 right-5 z-50 max-w-md">
      <div className={`flex items-start gap-2.5 rounded-[3px] border-2 px-3.5 py-3 text-xs ${tone}`}>
        <Icon className="mt-0.5 h-4 w-4 shrink-0" />
        <div className="min-w-0 flex-1 leading-relaxed select-text">
          {notice.text}
          {notice.action ? (
            <button
              type="button"
              className="ml-2 font-extrabold underline underline-offset-2"
              onClick={() => void bridge.showInFolder(notice.action?.path ?? '')}
            >
              {notice.action.label}
            </button>
          ) : null}
        </div>
        <button type="button" className="opacity-70 hover:opacity-100" onClick={dismiss} aria-label="Dismiss">
          <X className="h-3.5 w-3.5" />
        </button>
      </div>
    </div>
  )
}
