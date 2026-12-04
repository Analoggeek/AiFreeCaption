/**
 * The published installers.
 *
 * The links here are what the page ships with. `trackLatestRelease` then
 * points every installer link at the newest release, so a new release needs
 * no change to this site; the links below are what visitors get when GitHub
 * cannot be reached.
 */

const REPO = 'Analoggeek/AiFreeCaption'
const BASE = `https://github.com/${REPO}/releases/download/v1.0.0/`

export interface Download {
  label: string
  href: string
}

export const downloads = {
  windows: { label: 'Windows', href: `${BASE}AI-Caption-Pro-1.0.0-x64.exe` },
  macos: { label: 'macOS', href: `${BASE}AI-Caption-Pro-1.0.0-arm64.dmg` },
  linux: { label: 'Linux', href: `${BASE}AI-Caption-Pro-1.0.0-x86_64.AppImage` },
} satisfies Record<string, Download>

/** The installer for an operating system, or undefined when there is none. */
export function downloadFor(os: string): Download | undefined {
  return Object.hasOwn(downloads, os) ? downloads[os as keyof typeof downloads] : undefined
}

/** https://github.com/<repo>/releases/download/<tag>/<file> */
const DOWNLOAD = new RegExp(`^https://github\\.com/${REPO}/releases/download/([^/]+)/([^/]+)$`)
/** The version inside an installer name: AI-Caption-Pro-1.0.0-x64.exe */
const VERSION_IN_NAME = /-(\d+\.\d+\.\d+)-/

interface Release {
  tag_name?: string
  assets?: { name?: string; browser_download_url?: string }[]
}

/**
 * Point every installer link at the newest release. Nothing changes when
 * GitHub cannot be reached or answers with something unexpected: the links
 * the page was built with keep working.
 */
export async function trackLatestRelease(): Promise<void> {
  let release: Release
  try {
    const response = await fetch(`https://api.github.com/repos/${REPO}/releases/latest`, {
      headers: { Accept: 'application/vnd.github+json' },
    })
    if (!response.ok) return
    release = (await response.json()) as Release
  } catch {
    return
  }

  const version = release.tag_name?.replace(/^v/, '')
  if (!version || !/^\d+\.\d+\.\d+$/.test(version)) return
  const assets = new Map((release.assets ?? []).map((asset) => [asset.name, asset.browser_download_url]))

  const links = document.querySelectorAll<HTMLAnchorElement>(`a[href*="github.com/${REPO}/releases/download/"]`)
  for (const link of links) {
    const match = DOWNLOAD.exec(link.href)
    if (!match) continue
    const file = match[2]
    const name = file.replace(VERSION_IN_NAME, `-${version}-`)
    const href = assets.get(name)
    if (!href) continue
    link.href = href
    // The file name is also the link text in the list of installers.
    if (link.textContent?.trim() === file) link.textContent = name
  }

  for (const node of document.querySelectorAll('[data-release-version]')) {
    node.textContent = `Version ${version}`
  }
}
