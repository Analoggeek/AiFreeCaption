import { backdrops, frameSeconds, framesFor, presets, previewBase, type Preset } from './data'

/** Rows show one frame with a highlighted word; most styles look best on the second. */
const THUMB_FRAME: Record<string, number> = { typewriter: 3 }

function thumbIndex(preset: Preset, count: number): number {
  return Math.min(THUMB_FRAME[preset.id] ?? 1, count - 1)
}

function need<T extends Element>(root: ParentNode, selector: string): T {
  const element = root.querySelector<T>(selector)
  if (!element) throw new Error(`gallery: missing ${selector}`)
  return element
}

function pad(value: number): string {
  return String(value).padStart(2, '0')
}

function preload(files: string[]): Promise<void> {
  return Promise.all(
    files.map(
      (file) =>
        new Promise<void>((resolve) => {
          const image = new Image()
          image.onload = () => resolve()
          image.onerror = () => resolve()
          image.src = previewBase + file
        }),
    ),
  ).then(() => undefined)
}

/**
 * The style gallery: a monitor that plays a preset frame by frame (one frame
 * per word, the way the engine animates it) and a bin with every preset. Both
 * sit on a backdrop the visitor can change; auto-emoji swaps in the frames
 * that the engine rendered with emoji.
 */
export function mountGallery(root: HTMLElement): void {
  const list = need<HTMLElement>(root, '[data-preset-grid]')
  const backdropBox = need<HTMLElement>(root, '[data-backdrops]')
  const emojiBox = need<HTMLInputElement>(root, '[data-emoji]')
  const stageImage = need<HTMLImageElement>(root, '[data-stage-caption]')
  const stageName = need<HTMLElement>(root, '[data-stage-name]')
  const stageTagline = need<HTMLElement>(root, '[data-stage-tagline]')
  const stageBest = need<HTMLElement>(root, '[data-stage-best]')
  const stageNote = need<HTMLElement>(root, '[data-stage-note]')
  const stageFrame = need<HTMLElement>(root, '[data-stage-frame]')
  const stageCount = need<HTMLElement>(root, '[data-stage-count]')
  const stageToggle = need<HTMLButtonElement>(root, '[data-stage-toggle]')

  const state = { preset: presets[0].id, emoji: false, frame: 0, playing: true }
  stageToggle.dataset.paused = 'false'
  let files: string[] = []
  let timer: number | undefined
  let onScreen = true
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)')
  const rows = new Map<string, { button: HTMLButtonElement; image: HTMLImageElement }>()

  // Backdrop switcher
  for (const backdrop of backdrops) {
    const button = document.createElement('button')
    button.type = 'button'
    button.className = 'backdrop'
    button.setAttribute('aria-pressed', String(backdrop.id === backdrops[0].id))
    const image = document.createElement('img')
    image.src = backdrop.src
    image.alt = ''
    image.width = 88
    image.height = 50
    const label = document.createElement('span')
    label.textContent = backdrop.label
    button.append(image, label)
    button.addEventListener('click', () => {
      for (const other of backdropBox.querySelectorAll('button')) {
        other.setAttribute('aria-pressed', String(other === button))
      }
      // Swap every backdrop at once, and only once the new one is decoded.
      // The URL has to be absolute: a relative url() inside a custom property
      // is resolved against the stylesheet that uses the variable.
      const next = new Image()
      next.onload = () => {
        const absolute = new URL(backdrop.src, window.location.href).href
        root.style.setProperty('--backdrop', `url("${absolute}")`)
      }
      next.src = backdrop.src
    })
    backdropBox.append(button)
  }

  // The bin: one row per preset
  presets.forEach((preset, index) => {
    const item = document.createElement('li')
    const button = document.createElement('button')
    button.type = 'button'
    button.className = 'preset'
    button.setAttribute('aria-pressed', 'false')
    const number = document.createElement('span')
    number.className = 'preset-n'
    number.textContent = pad(index + 1)
    const thumb = document.createElement('span')
    thumb.className = 'preset-thumb'
    const image = document.createElement('img')
    image.alt = ''
    image.width = 320
    image.height = 180
    image.loading = 'lazy'
    image.decoding = 'async'
    thumb.append(image)
    const text = document.createElement('span')
    const name = document.createElement('span')
    name.className = 'preset-name'
    name.textContent = preset.name
    const tagline = document.createElement('span')
    tagline.className = 'preset-tag'
    tagline.textContent = preset.tagline
    const best = document.createElement('span')
    best.className = 'preset-best'
    best.textContent = preset.bestFor
    text.append(name, tagline, best)
    button.append(number, thumb, text)
    button.addEventListener('click', () => selectPreset(preset.id))
    item.append(button)
    list.append(item)
    rows.set(preset.id, { button, image })
  })

  function updateThumbs(): void {
    for (const preset of presets) {
      const frames = framesFor(preset.id)
      const row = rows.get(preset.id)
      if (!frames || !row) continue
      const index = thumbIndex(preset, frames.frames.length)
      const emoji = state.emoji ? frames.emojiFrames[index] : null
      row.image.src = previewBase + (emoji ?? frames.frames[index])
    }
  }

  function showFrame(index: number): void {
    const file = files[index]
    if (!file) return
    state.frame = index
    stageImage.src = previewBase + file
    stageCount.textContent = `${pad(index + 1)} / ${pad(files.length)}`
  }

  function stopLoop(): void {
    if (timer !== undefined) window.clearInterval(timer)
    timer = undefined
  }

  function startLoop(): void {
    stopLoop()
    if (!state.playing || reducedMotion.matches || !onScreen || document.hidden || files.length < 2) return
    timer = window.setInterval(() => showFrame((state.frame + 1) % files.length), frameSeconds * 1000)
  }

  function updateStage(restart: boolean): void {
    const preset = presets.find((item) => item.id === state.preset)
    const frames = preset && framesFor(preset.id)
    if (!preset || !frames) return

    files = state.emoji ? frames.emojiFrames.map((file, index) => file ?? frames.frames[index]) : frames.frames
    stageName.textContent = preset.name
    stageTagline.textContent = preset.tagline
    stageBest.textContent = `Best for ${preset.bestFor}`
    stageNote.textContent = frames.emojiFrames.some(Boolean)
      ? 'Auto emoji on'
      : 'No emoji keyword in this sample'
    stageNote.hidden = !state.emoji
    stageImage.alt = `${preset.name} caption style: ${preset.previewText}`

    if (restart) state.frame = thumbIndex(preset, files.length)
    else state.frame = Math.min(state.frame, files.length - 1)
    stopLoop()
    const generation = ++updateStage.generation
    void preload(files).then(() => {
      if (generation !== updateStage.generation) return
      showFrame(state.frame)
      startLoop()
    })
  }
  updateStage.generation = 0

  function selectPreset(id: string): void {
    state.preset = id
    for (const [other, row] of rows) row.button.setAttribute('aria-pressed', String(other === id))
    updateStage(true)
  }

  emojiBox.addEventListener('change', () => {
    state.emoji = emojiBox.checked
    updateThumbs()
    updateStage(false)
  })

  stageToggle.addEventListener('click', () => {
    state.playing = !state.playing
    stageToggle.dataset.paused = String(!state.playing)
    stageToggle.setAttribute('aria-label', state.playing ? 'Pause the preview' : 'Play the preview')
    if (state.playing) startLoop()
    else stopLoop()
  })

  new IntersectionObserver(
    (entries) => {
      onScreen = entries.some((entry) => entry.isIntersecting)
      if (onScreen) startLoop()
      else stopLoop()
    },
    { threshold: 0.2 },
  ).observe(stageFrame)

  document.addEventListener('visibilitychange', () => (document.hidden ? stopLoop() : startLoop()))
  reducedMotion.addEventListener('change', startLoop)

  updateThumbs()
  updateStage(true)
}
