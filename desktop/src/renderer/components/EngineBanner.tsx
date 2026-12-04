import { AlertTriangle } from 'lucide-react'

import { useApp } from '../store'

/** Shown when the caption engine could not be started at all. */
export function EngineBanner() {
  const engineError = useApp((state) => state.engineError)
  const init = useApp((state) => state.init)
  if (!engineError) return null

  return (
    <div className="flex shrink-0 items-start gap-3 border-b-2 border-ink bg-hot px-4 py-2.5 text-xs text-ink">
      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
      <p className="min-w-0 flex-1 leading-relaxed select-text">
        <strong className="font-extrabold">The caption engine could not start.</strong> {engineError}
      </p>
      <button type="button" className="btn shrink-0" onClick={() => void init()}>
        Try again
      </button>
    </div>
  )
}
