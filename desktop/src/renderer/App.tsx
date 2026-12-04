import { useEffect } from 'react'

import { CaptionList } from './components/CaptionList'
import { Header } from './components/Header'
import { NoticeBar } from './components/NoticeBar'
import { SidePanel } from './components/SidePanel'
import { StatusBar } from './components/StatusBar'
import { VideoStage } from './components/VideoStage'
import { useApp } from './store'

/** Changes whenever the engine would produce a different caption layout. */
export function useStyleKey(): string {
  return useApp((state) =>
    JSON.stringify([
      state.settings.styleId,
      state.settings.emoji,
      state.settings.hideFillers,
      state.overrides.style,
    ]),
  )
}

export function App() {
  const ready = useApp((state) => state.ready)
  const init = useApp((state) => state.init)
  const transcriptPath = useApp((state) => state.transcriptPath)
  const refreshCues = useApp((state) => state.refreshCues)
  const styleKey = useStyleKey()

  useEffect(() => {
    void init()
  }, [init])

  useEffect(() => {
    if (!transcriptPath) return
    const timer = setTimeout(() => void refreshCues(), 60)
    return () => clearTimeout(timer)
  }, [transcriptPath, styleKey, refreshCues])

  if (!ready) {
    return (
      <div className="grid h-full place-items-center bg-[#0b0d12] text-sm text-slate-400">
        Starting the caption engine…
      </div>
    )
  }

  return (
    <div className="flex h-full flex-col overflow-hidden bg-[#0b0d12] text-slate-100">
      <Header />
      <div className="flex min-h-0 flex-1">
        <aside className="flex w-80 shrink-0 flex-col border-r border-white/5">
          <CaptionList />
        </aside>
        <main className="flex min-w-0 flex-1 flex-col">
          <VideoStage />
        </main>
        <aside className="flex w-[22rem] shrink-0 flex-col border-l border-white/5">
          <SidePanel />
        </aside>
      </div>
      <StatusBar />
      <NoticeBar />
    </div>
  )
}
