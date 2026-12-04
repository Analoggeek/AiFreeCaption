import { useState } from 'react'

import { ExportPanel } from './ExportPanel'
import { ModelPanel } from './ModelPanel'
import { StylePanel } from './StylePanel'

const TABS = [
  { id: 'style', label: 'Style' },
  { id: 'export', label: 'Export' },
  { id: 'models', label: 'Speech' },
] as const

type Tab = (typeof TABS)[number]['id']

export function SidePanel() {
  const [tab, setTab] = useState<Tab>('style')
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      {/* Folder-style tabs that sit on the panel's top rule. */}
      <div className="flex h-12 shrink-0 items-end gap-1 border-b-2 border-ink px-3">
        {TABS.map((item) => (
          <button
            key={item.id}
            type="button"
            className={`flex-1 rounded-t-[3px] border-2 border-b-0 px-2 pt-2 pb-1.5 font-display text-[15px] leading-none tracking-[0.045em] uppercase transition ${
              tab === item.id
                ? 'border-ink bg-ink text-paper'
                : 'border-transparent text-ink-3 hover:bg-marker hover:text-ink'
            }`}
            onClick={() => setTab(item.id)}
          >
            {item.label}
          </button>
        ))}
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto p-4">
        {tab === 'style' ? <StylePanel /> : tab === 'export' ? <ExportPanel /> : <ModelPanel />}
      </div>
    </div>
  )
}
