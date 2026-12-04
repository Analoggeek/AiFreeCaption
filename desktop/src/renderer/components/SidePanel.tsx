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
      <div className="flex gap-1 border-b border-white/5 px-3 py-2">
        {TABS.map((item) => (
          <button
            key={item.id}
            type="button"
            className={`flex-1 rounded-lg px-2 py-1.5 text-xs font-medium transition ${
              tab === item.id ? 'bg-white/10 text-slate-100' : 'text-slate-500 hover:text-slate-300'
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
