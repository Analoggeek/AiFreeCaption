import { Download, Sparkles, Trash2 } from 'lucide-react'

import { formatBytes } from '../format'
import { useApp } from '../store'

const LANGUAGES = [
  ['auto', 'Detect automatically'],
  ['en', 'English'],
  ['hi', 'Hindi'],
  ['es', 'Spanish'],
  ['fr', 'French'],
  ['de', 'German'],
  ['pt', 'Portuguese'],
  ['it', 'Italian'],
  ['ru', 'Russian'],
  ['ar', 'Arabic'],
  ['tr', 'Turkish'],
  ['id', 'Indonesian'],
  ['ja', 'Japanese'],
  ['ko', 'Korean'],
  ['zh', 'Chinese'],
] as const

export function ModelPanel() {
  const video = useApp((state) => state.video)
  const models = useApp((state) => state.models)
  const settings = useApp((state) => state.settings)
  const job = useApp((state) => state.job)
  const updateSettings = useApp((state) => state.updateSettings)
  const installModel = useApp((state) => state.installModel)
  const deleteModel = useApp((state) => state.deleteModel)
  const transcribe = useApp((state) => state.transcribe)

  const selected = models.find((model) => model.id === settings.model)

  return (
    <div className="flex flex-col gap-5">
      <section className="flex flex-col gap-3">
        <span className="panel-title">Speech to text</span>
        <label className="label">
          Model
          <select
            className="field w-44"
            value={settings.model}
            onChange={(event) => void updateSettings({ model: event.target.value })}
          >
            {models.map((model) => (
              <option key={model.id} value={model.id}>
                {model.id}
                {model.installed ? '' : ` (${model.downloadMb} MB)`}
              </option>
            ))}
          </select>
        </label>
        <label className="label">
          Language
          <select
            className="field w-44"
            value={settings.language}
            onChange={(event) => void updateSettings({ language: event.target.value })}
          >
            {LANGUAGES.map(([code, name]) => (
              <option key={code} value={code}>
                {name}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          className="btn-primary justify-center py-2"
          disabled={!video || Boolean(job)}
          onClick={() => void transcribe()}
        >
          <Sparkles className="h-3.5 w-3.5" />
          Transcribe
        </button>
        <p className="text-[11px] leading-relaxed text-slate-500">
          {selected && !selected.installed
            ? `The ${selected.id} model (${selected.downloadMb} MB) is downloaded on first use and then stays on this computer.`
            : 'The model runs locally; the audio never leaves this computer.'}
        </p>
      </section>

      <section className="flex flex-col gap-2">
        <span className="panel-title">Installed models</span>
        <ul className="flex flex-col gap-1">
          {models.map((model) => (
            <li
              key={model.id}
              className="flex items-center gap-2 rounded-lg border border-white/5 bg-white/[0.03] px-2.5 py-2"
            >
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-1.5">
                  <span className="truncate text-xs font-medium">{model.id}</span>
                  {model.recommended ? <span className="chip text-cyan-300">recommended</span> : null}
                  {model.englishOnly ? <span className="chip">English</span> : null}
                </div>
                <div className="text-[10px] text-slate-500">
                  {model.installed ? `${formatBytes(model.sizeBytes)} installed` : `${model.downloadMb} MB download`}
                </div>
              </div>
              {model.installed ? (
                <button
                  type="button"
                  className="btn-ghost text-slate-500"
                  disabled={Boolean(job)}
                  onClick={() => void deleteModel(model.id)}
                  title="Delete"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              ) : (
                <button
                  type="button"
                  className="btn-ghost text-cyan-300"
                  disabled={Boolean(job)}
                  onClick={() => void installModel(model.id)}
                  title="Download"
                >
                  <Download className="h-3.5 w-3.5" />
                </button>
              )}
            </li>
          ))}
        </ul>
      </section>
    </div>
  )
}
