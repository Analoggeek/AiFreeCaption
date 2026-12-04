import './styles.css'
import { mountGallery } from './gallery'

const gallery = document.querySelector<HTMLElement>('[data-gallery]')
if (gallery) mountGallery(gallery)

// Mobile navigation
const navToggle = document.querySelector<HTMLButtonElement>('[data-nav-toggle]')
const nav = document.getElementById('site-nav')
if (navToggle && nav) {
  const setOpen = (open: boolean) => {
    navToggle.setAttribute('aria-expanded', String(open))
    nav.toggleAttribute('data-open', open)
  }
  navToggle.addEventListener('click', () => setOpen(navToggle.getAttribute('aria-expanded') !== 'true'))
  nav.addEventListener('click', (event) => {
    if ((event.target as HTMLElement).closest('a')) setOpen(false)
  })
}

// Hero preview: a pause button, and no autoplay when the visitor asked for less motion.
const video = document.querySelector<HTMLVideoElement>('[data-hero-video]')
const videoToggle = document.querySelector<HTMLButtonElement>('[data-video-toggle]')
if (video && videoToggle) {
  const sync = () => {
    videoToggle.dataset.paused = String(video.paused)
    videoToggle.setAttribute('aria-label', video.paused ? 'Play the preview' : 'Pause the preview')
  }
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) video.pause()
  videoToggle.addEventListener('click', () => {
    if (video.paused) void video.play()
    else video.pause()
  })
  video.addEventListener('play', sync)
  video.addEventListener('pause', sync)
  sync()
}

// "Copy" for the run-from-source commands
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
