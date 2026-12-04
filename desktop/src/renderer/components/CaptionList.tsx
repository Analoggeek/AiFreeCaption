import { Check, Pencil, Sparkles, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'

import { cueText, formatTime } from '../format'
import { useApp } from '../store'

export function CaptionList() {
  const video = useApp((state) => state.video)
  const cues = useApp((state) => state.cues)
  const transcript = useApp((state) => state.transcript)
  const time = useApp((state) => state.time)
  const job = useApp((state) => state.job)
  const seekTo = useApp((state) => state.seekTo)
  const editCue = useApp((state) => state.editCue)
  const transcribe = useApp((state) => state.transcribe)

  const [editing, setEditing] = useState<number | null>(null)
  const [draft, setDraft] = useState('')
  const activeRef = useRef<HTMLLIElement>(null)

  const list = cues?.cues ?? []
  const active = list.findIndex((cue) => time >= cue.start && time < cue.end)

  useEffect(() => {
    activeRef.current?.scrollIntoView({ block: 'nearest' })
  }, [active])

  const commit = async (index: number): Promise<void> => {
    const text = draft.trim()
    setEditing(null)
    if (text && text !== cueText(list[index].lines)) await editCue(index, text)
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex h-12 shrink-0 items-center justify-between px-4">
        <span className="panel-title">Captions</span>
        {list.length ? <span className="chip">{list.length} cues</span> : null}
      </div>

      {list.length === 0 ? (
        <div className="flex flex-1 flex-col items-center justify-center gap-3 px-6 text-center">
          <p className="text-xs leading-relaxed text-ink-3">
            {video
              ? transcript
                ? 'No captions for this style yet.'
                : 'Transcribe the video to get word-level captions you can edit.'
              : 'Open a video to begin.'}
          </p>
          {video && !transcript ? (
            <button type="button" className="btn-primary" disabled={Boolean(job)} onClick={() => void transcribe()}>
              <Sparkles className="h-3.5 w-3.5" />
              Transcribe
            </button>
          ) : null}
        </div>
      ) : (
        <ul className="min-h-0 flex-1 overflow-y-auto px-2 pb-3">
          {list.map((cue, index) => {
            const isActive = index === active
            const isEditing = index === editing
            return (
              <li key={`${cue.start}-${index}`} ref={isActive ? activeRef : null}>
                <div
                  className={`group flex cursor-pointer gap-2 border-l-4 px-2 py-2 transition ${
                    isActive ? 'border-ink bg-marker' : 'border-transparent hover:bg-paper-2'
                  }`}
                  onClick={() => seekTo(cue.start + 0.02)}
                >
                  <span
                    className={`w-12 shrink-0 pt-0.5 font-mono text-[10px] font-bold tabular-nums ${
                      isActive ? 'text-ink' : 'text-ink-3'
                    }`}
                  >
                    {formatTime(cue.start)}
                  </span>
                  {isEditing ? (
                    <div className="flex min-w-0 flex-1 flex-col gap-1.5" onClick={(event) => event.stopPropagation()}>
                      <textarea
                        className="field resize-none text-xs leading-snug"
                        rows={2}
                        autoFocus
                        value={draft}
                        onChange={(event) => setDraft(event.target.value)}
                        onKeyDown={(event) => {
                          if (event.key === 'Enter' && !event.shiftKey) {
                            event.preventDefault()
                            void commit(index)
                          } else if (event.key === 'Escape') {
                            setEditing(null)
                          }
                        }}
                      />
                      <div className="flex gap-1">
                        <button type="button" className="btn-ghost" onClick={() => void commit(index)}>
                          <Check className="h-3.5 w-3.5" /> Save
                        </button>
                        <button type="button" className="btn-ghost" onClick={() => setEditing(null)}>
                          <X className="h-3.5 w-3.5" /> Cancel
                        </button>
                      </div>
                    </div>
                  ) : (
                    <>
                      <p className="min-w-0 flex-1 text-xs leading-snug text-ink">{cueText(cue.lines)}</p>
                      <button
                        type="button"
                        className="btn-ghost opacity-0 transition group-hover:opacity-100"
                        aria-label="Edit caption"
                        onClick={(event) => {
                          event.stopPropagation()
                          setDraft(cueText(cue.lines))
                          setEditing(index)
                        }}
                      >
                        <Pencil className="h-3 w-3" />
                      </button>
                    </>
                  )}
                </div>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}
