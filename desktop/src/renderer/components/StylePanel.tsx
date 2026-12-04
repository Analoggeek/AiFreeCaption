import { RotateCcw } from 'lucide-react'

import { resolvedStyle, useApp } from '../store'

function hex(value: unknown, fallback: string): string {
  return typeof value === 'string' && /^#[0-9a-f]{6}$/i.test(value) ? value : fallback
}

export function StylePanel() {
  const library = useApp((state) => state.library)
  const settings = useApp((state) => state.settings)
  const overrides = useApp((state) => state.overrides)
  const fonts = useApp((state) => state.fonts)
  const setStyle = useApp((state) => state.setStyle)
  const setStyleOverride = useApp((state) => state.setStyleOverride)
  const resetStyleOverrides = useApp((state) => state.resetStyleOverrides)
  const updateSettings = useApp((state) => state.updateSettings)

  const style = resolvedStyle({ library, settings, overrides })
  const tweaked = Object.keys(overrides.style).length > 0
  const size = Number(style.size ?? 92)
  const y = Number(style.y ?? 14)
  const maxWidth = Number(style.maxWidth ?? 86)

  return (
    <div className="flex flex-col gap-6">
      <section className="flex flex-col gap-2.5">
        <div className="flex items-center justify-between">
          <span className="panel-title">Presets</span>
          {library ? <span className="chip">{library.styles.length} styles</span> : null}
        </div>
        {library ? (
          <div className="grid grid-cols-2 gap-2">
            {library.styles.map((preset) => {
              const selected = preset.id === settings.styleId
              return (
                <button
                  key={preset.id}
                  type="button"
                  className={`flex flex-col gap-1.5 rounded-[3px] border-2 p-2.5 text-left transition ${
                    selected
                      ? 'border-ink bg-marker shadow-[3px_3px_0_#131312]'
                      : 'border-line bg-paper-3 hover:border-ink'
                  }`}
                  onClick={() => void setStyle(preset.id)}
                  title={preset.bestFor}
                >
                  <div className="flex items-start justify-between gap-1">
                    <span className="line-clamp-2 min-h-[2.5em] font-display text-[15px] leading-tight tracking-[0.03em] uppercase">
                      {preset.name}
                    </span>
                    <span className="flex shrink-0 gap-0.5 pt-0.5">
                      {(['textColor', 'activeColor', 'emphasisColor'] as const).map((key) => (
                        <span
                          key={key}
                          className="h-2.5 w-2.5 border border-ink"
                          style={{ backgroundColor: hex(preset.style[key], '#ffffff') }}
                        />
                      ))}
                    </span>
                  </div>
                  <span className={`line-clamp-2 text-[11px] leading-snug ${selected ? 'text-ink-2' : 'text-ink-3'}`}>
                    {preset.tagline}
                  </span>
                </button>
              )
            })}
          </div>
        ) : (
          <p className="border-2 border-line bg-paper-3 px-3 py-2.5 text-[11px] leading-relaxed text-ink-3">
            The presets load from the caption engine, which is not available right now.
          </p>
        )}
      </section>

      <section className="flex flex-col gap-3">
        <span className="panel-title">Words</span>
        <label className="label">
          Auto emoji
          <select
            className="field w-36"
            value={settings.emoji === null ? 'default' : String(settings.emoji)}
            onChange={(event) => {
              const value = event.target.value
              void updateSettings({ emoji: value === 'default' ? null : value === 'true' })
            }}
          >
            <option value="default">Preset default</option>
            <option value="true">On</option>
            <option value="false">Off</option>
          </select>
        </label>
        <label className="label">
          Hide filler words
          <input
            type="checkbox"
            checked={settings.hideFillers}
            onChange={(event) => void updateSettings({ hideFillers: event.target.checked })}
          />
        </label>
      </section>

      <section className="flex flex-col gap-3">
        <div className="flex items-center justify-between">
          <span className="panel-title">Tweaks</span>
          {tweaked ? (
            <button type="button" className="btn-ghost" onClick={resetStyleOverrides}>
              <RotateCcw className="h-3 w-3" /> Reset
            </button>
          ) : null}
        </div>

        <label className="label">
          Font
          <select
            className="field w-44"
            value={String(style.font ?? '')}
            onChange={(event) => setStyleOverride({ font: event.target.value })}
          >
            {fonts.map((font) => (
              <option key={font.id} value={font.id}>
                {font.family} {font.subfamily}
              </option>
            ))}
          </select>
        </label>

        <label className="label">
          Size
          <span className="w-44">
            <input
              type="range"
              className="w-full"
              min={40}
              max={160}
              step={1}
              value={size}
              onChange={(event) => setStyleOverride({ size: Number(event.target.value) })}
            />
          </span>
        </label>

        <label className="label">
          Uppercase
          <input
            type="checkbox"
            checked={Boolean(style.uppercase)}
            onChange={(event) => setStyleOverride({ uppercase: event.target.checked })}
          />
        </label>

        <label className="label">
          Distance from bottom
          <span className="w-44">
            <input
              type="range"
              className="w-full"
              min={2}
              max={90}
              step={1}
              value={y}
              onChange={(event) => setStyleOverride({ y: Number(event.target.value) })}
            />
          </span>
        </label>

        <label className="label">
          Maximum width
          <span className="w-44">
            <input
              type="range"
              className="w-full"
              min={40}
              max={98}
              step={1}
              value={maxWidth}
              onChange={(event) => setStyleOverride({ maxWidth: Number(event.target.value) })}
            />
          </span>
        </label>

        <div className="flex items-center justify-between gap-2">
          <label className="label flex-1">
            Text
            <input
              type="color"
              value={hex(style.textColor, '#ffffff')}
              onChange={(event) => setStyleOverride({ textColor: event.target.value.toUpperCase() })}
            />
          </label>
          <label className="label flex-1">
            Active
            <input
              type="color"
              value={hex(style.activeColor, '#19f0ff')}
              onChange={(event) => setStyleOverride({ activeColor: event.target.value.toUpperCase() })}
            />
          </label>
          <label className="label flex-1">
            Emphasis
            <input
              type="color"
              value={hex(style.emphasisColor, '#ffe600')}
              onChange={(event) => setStyleOverride({ emphasisColor: event.target.value.toUpperCase() })}
            />
          </label>
        </div>
      </section>
    </div>
  )
}
