import './styles.css'
import { largestModelMb, speechModels, unlistedModelCount } from './data'
import { mountGallery } from './gallery'
import { downloadFor, trackLatestRelease } from './release'

const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)')

const gallery = document.querySelector<HTMLElement>('[data-gallery]')
if (gallery) mountGallery(gallery)

/* ------------------------------------------------------------------ navigation */

const navToggle = document.querySelector<HTMLButtonElement>('[data-nav-toggle]')
const nav = document.getElementById('site-nav')
if (navToggle && nav) {
  const setOpen = (open: boolean) => {
    navToggle.setAttribute('aria-expanded', String(open))
    navToggle.textContent = open ? 'Close' : 'Menu'
    nav.toggleAttribute('data-open', open)
    document.documentElement.classList.toggle('nav-open', open)
  }
  navToggle.addEventListener('click', () => setOpen(navToggle.getAttribute('aria-expanded') !== 'true'))
  nav.addEventListener('click', (event) => {
    if ((event.target as HTMLElement).closest('a')) setOpen(false)
  })
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && navToggle.getAttribute('aria-expanded') === 'true') {
      setOpen(false)
      navToggle.focus()
    }
  })
  window.matchMedia('(min-width: 921px)').addEventListener('change', (event) => {
    if (event.matches) setOpen(false)
  })
}

/* Mark the section that is on screen in the navigation. */
{
  const links = new Map<string, HTMLAnchorElement>()
  for (const link of document.querySelectorAll<HTMLAnchorElement>('.site-nav a[href^="#"]')) {
    const id = link.getAttribute('href')?.slice(1)
    if (id) links.set(id, link)
  }
  const sections = [...links.keys()]
    .map((id) => document.getElementById(id))
    .filter((section): section is HTMLElement => section !== null)
  const observer = new IntersectionObserver(
    (entries) => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue
        for (const [id, link] of links) {
          if (id === entry.target.id) link.setAttribute('aria-current', 'true')
          else link.removeAttribute('aria-current')
        }
      }
    },
    { rootMargin: '-35% 0px -55% 0px' },
  )
  for (const section of sections) observer.observe(section)
}

/* The playhead on top of the page follows the scroll position. */
const progress = document.querySelector<HTMLElement>('[data-progress]')
if (progress) {
  const update = () => {
    const max = document.documentElement.scrollHeight - window.innerHeight
    const value = max > 0 ? Math.min(1, Math.max(0, window.scrollY / max)) : 0
    progress.style.transform = `scaleX(${value.toFixed(4)})`
  }
  window.addEventListener('scroll', update, { passive: true })
  window.addEventListener('resize', update)
  update()
}

/* ------------------------------------------------------------------ hero preview */

const video = document.querySelector<HTMLVideoElement>('[data-hero-video]')
const videoToggle = document.querySelector<HTMLButtonElement>('[data-video-toggle]')
const timecode = document.querySelector<HTMLElement>('[data-hero-tc]')

function formatTimecode(seconds: number): string {
  const pad = (value: number) => String(value).padStart(2, '0')
  const whole = Math.floor(seconds)
  const frames = Math.floor((seconds - whole) * 30)
  return `00:${pad(Math.floor(whole / 60))}:${pad(whole % 60)}:${pad(frames)}`
}

if (video && videoToggle) {
  const sync = () => {
    videoToggle.dataset.paused = String(video.paused)
    videoToggle.setAttribute('aria-label', video.paused ? 'Play the preview' : 'Pause the preview')
  }
  if (reducedMotion.matches) video.pause()
  videoToggle.addEventListener('click', () => {
    if (video.paused) void video.play()
    else video.pause()
  })
  video.addEventListener('play', sync)
  video.addEventListener('pause', sync)
  sync()

  if (timecode) {
    let frame = 0
    const tick = () => {
      timecode.textContent = formatTimecode(video.currentTime)
      frame = video.paused ? 0 : window.requestAnimationFrame(tick)
    }
    video.addEventListener('play', () => {
      if (!frame) frame = window.requestAnimationFrame(tick)
    })
    video.addEventListener('pause', () => {
      window.cancelAnimationFrame(frame)
      frame = 0
      tick()
    })
    video.addEventListener('seeked', tick)
    tick()
  }
}

/* ------------------------------------------------------------------ the highlighter */

/** Wrap every word of an element in a span, keeping its line breaks. */
function splitWords(element: HTMLElement): HTMLElement[] {
  const words: HTMLElement[] = []
  const walk = (node: Node) => {
    for (const child of Array.from(node.childNodes)) {
      if (child.nodeType === Node.TEXT_NODE) {
        const fragment = document.createDocumentFragment()
        for (const part of (child.textContent ?? '').split(/(\s+)/)) {
          if (!part) continue
          if (/^\s+$/.test(part)) {
            fragment.append(part)
            continue
          }
          const word = document.createElement('span')
          word.className = 'w'
          word.textContent = part
          fragment.append(word)
          words.push(word)
        }
        child.replaceWith(fragment)
      } else if (child.nodeType === Node.ELEMENT_NODE && !(child as HTMLElement).matches('br')) {
        walk(child)
      }
    }
  }
  walk(element)
  return words
}

/** Highlight the words one after the other, the way a caption follows a voice. */
function markPass(words: HTMLElement[], step: number): number {
  words.forEach((word, index) => {
    window.setTimeout(() => {
      word.classList.add('is-on')
      window.setTimeout(() => word.classList.remove('is-on'), step * 1.7)
    }, index * step)
  })
  return words.length * step
}

// The headline keeps its last word marked and plays the rest in a loop.
const headline = document.querySelector<HTMLElement>('[data-karaoke="loop"]')
if (headline) {
  const words = splitWords(headline)
  words[words.length - 1]?.classList.add('is-on')
  const lead = words.slice(0, -1)
  if (!reducedMotion.matches && lead.length > 0) {
    const loop = () => {
      const length = markPass(lead, 520)
      window.setTimeout(loop, length + 1500)
    }
    window.setTimeout(loop, 900)
  }
}

// Section headings are marked once, when they come into view.
const headings = Array.from(document.querySelectorAll<HTMLElement>('[data-karaoke]:not([data-karaoke="loop"])'))
if (headings.length > 0) {
  const observer = new IntersectionObserver(
    (entries) => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue
        observer.unobserve(entry.target)
        if (!reducedMotion.matches) markPass(splitWords(entry.target as HTMLElement), 150)
      }
    },
    { threshold: 0.6 },
  )
  for (const heading of headings) observer.observe(heading)
}

/* ------------------------------------------------------------------ the track */

const track = document.querySelector<HTMLElement>('[data-track]')
if (track) {
  const lane = track.querySelector<HTMLElement>('.track-lane')
  const clips = Array.from(track.querySelectorAll<HTMLElement>('.clip'))
  const stacked = window.matchMedia('(max-width: 720px)')
  let current = 0

  const place = (value: number) => {
    current = value
    track.style.setProperty('--p', value.toFixed(4))
    const vertical = stacked.matches
    const at = value * (vertical ? lane?.offsetHeight ?? 0 : lane?.offsetWidth ?? 0)
    clips.forEach((clip, index) => {
      const from = vertical ? clip.offsetTop : clip.offsetLeft
      const to = from + (vertical ? clip.offsetHeight : clip.offsetWidth)
      clip.classList.toggle('is-active', at >= from && (at < to || index === clips.length - 1))
    })
  }

  const sweep = () => {
    if (reducedMotion.matches) {
      place(0)
      return
    }
    track.classList.add('is-sweeping')
    const start = performance.now()
    const duration = 2600
    const frame = (now: number) => {
      const t = Math.min(1, (now - start) / duration)
      place(t * t * (3 - 2 * t))
      if (t < 1) window.requestAnimationFrame(frame)
      else track.classList.remove('is-sweeping')
    }
    window.requestAnimationFrame(frame)
  }

  const observer = new IntersectionObserver(
    (entries) => {
      if (entries.some((entry) => entry.isIntersecting)) {
        observer.disconnect()
        sweep()
      }
    },
    { threshold: 0.35 },
  )
  observer.observe(track)

  // Pointing at a clip moves the playhead to it.
  clips.forEach((clip, index) => {
    const jump = () => {
      if (!track.classList.contains('is-sweeping')) place((index + 0.5) / clips.length)
    }
    clip.addEventListener('mouseenter', jump)
    clip.addEventListener('focusin', jump)
  })
  window.addEventListener('resize', () => place(current))
  place(0)
}

/* ------------------------------------------------------------------ speech models */

function formatSize(megabytes: number): string {
  return megabytes >= 1000 ? `${(megabytes / 1000).toFixed(1)} GB` : `${megabytes} MB`
}

const modelList = document.querySelector<HTMLElement>('[data-models]')
if (modelList) {
  for (const model of speechModels) {
    const item = document.createElement('li')
    const name = document.createElement('span')
    name.className = 'name'
    if (model.recommended) {
      const key = document.createElement('span')
      key.className = 'key'
      key.setAttribute('aria-hidden', 'true')
      name.append(key)
    }
    name.append(model.id)
    const bar = document.createElement('span')
    bar.className = 'bar'
    bar.setAttribute('aria-hidden', 'true')
    const fill = document.createElement('i')
    fill.style.setProperty('--w', (model.downloadMb / largestModelMb).toFixed(4))
    bar.append(fill)
    const size = document.createElement('span')
    size.className = 'size'
    size.textContent = formatSize(model.downloadMb)
    item.append(name, bar, size)
    modelList.append(item)
  }
}

// The count of models left out of the chart comes from the same catalogue.
const modelRest = document.querySelector<HTMLElement>('[data-models-rest]')
if (modelRest) {
  const count = unlistedModelCount
  modelRest.textContent = `${count} more English-only model${count === 1 ? ' is' : 's are'} in the app`
}

/* ------------------------------------------------------------------ download */

function detectOs(): string {
  const data = (navigator as Navigator & { userAgentData?: { platform?: string } }).userAgentData
  const text = `${data?.platform ?? ''} ${navigator.platform} ${navigator.userAgent}`.toLowerCase()
  if (text.includes('android') || text.includes('iphone') || text.includes('ipad')) return 'other'
  if (text.includes('win')) return 'windows'
  if (text.includes('mac')) return 'macos'
  if (text.includes('linux') || text.includes('x11')) return 'linux'
  return 'other'
}

// The main button goes straight to the installer for the visitor's system.
const osButton = document.querySelector<HTMLAnchorElement>('[data-os-download]')
if (osButton) {
  const os = detectOs()
  const download = downloadFor(os)
  if (download) {
    // A Mac can be Apple Silicon or Intel and the browser cannot tell which,
    // so the button leads to the list of installers instead of to one file.
    osButton.href = os === 'macos' ? '#download' : download.href
    osButton.textContent = `Download for ${download.label}`
  }
}

// A new release is picked up without rebuilding the site.
void trackLatestRelease()

/* "Copy" for the run-from-source commands */
const copy = document.querySelector<HTMLButtonElement>('[data-copy]')
if (copy) {
  copy.addEventListener('click', async () => {
    const code = document.getElementById(copy.dataset.copy ?? '')
    if (!code) return
    try {
      await navigator.clipboard.writeText(code.textContent ?? '')
      copy.textContent = 'Copied'
    } catch {
      copy.textContent = 'Select and copy'
    }
    window.setTimeout(() => {
      copy.textContent = 'Copy'
    }, 1800)
  })
}

const year = document.querySelector<HTMLElement>('[data-year]')
if (year) year.textContent = String(new Date().getFullYear())
