/** The published installers. Update this file when a new release goes out. */

const BASE = 'https://github.com/Analoggeek/AiFreeCaption/releases/download/v1.0.0/'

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
