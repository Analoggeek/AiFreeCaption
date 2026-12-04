import stylesJson from '../../shared/caption-styles.json'
import modelsJson from './generated/models.json'
import previewsJson from './generated/previews.json'

export interface Preset {
  id: string
  name: string
  tagline: string
  bestFor: string
  previewText: string
}

export interface PresetFrames {
  /** One transparent frame per word of the preview text. */
  frames: string[]
  /** The same frames with auto-emoji on; null where nothing changed. */
  emojiFrames: (string | null)[]
}

export interface Backdrop {
  id: string
  label: string
  src: string
}

export interface SpeechModel {
  id: string
  downloadMb: number
  englishOnly: boolean
  recommended: boolean
}

/** The presets, straight from the file the engine and the app use. */
export const presets: Preset[] = stylesJson.styles.map((style) => ({
  id: style.id,
  name: style.name,
  tagline: style.tagline,
  bestFor: style.bestFor,
  previewText: style.previewText,
}))

const framesById = new Map<string, PresetFrames>(
  previewsJson.presets.map((entry) => [
    entry.id,
    { frames: entry.frames, emojiFrames: entry.emojiFrames },
  ]),
)

export function framesFor(id: string): PresetFrames | undefined {
  return framesById.get(id)
}

/** How long each frame of the gallery animation stays on screen, in seconds. */
export const frameSeconds: number = previewsJson.step

export const previewBase = './previews/'

export const backdrops: Backdrop[] = [
  { id: 'creator', label: 'Creator', src: './backdrops/creator.jpg' },
  { id: 'gaming', label: 'Gaming', src: './backdrops/gaming.jpg' },
  { id: 'vlog', label: 'Vlog', src: './backdrops/vlog.jpg' },
]

/** The multilingual speech models, straight from the engine's catalogue. */
export const speechModels: SpeechModel[] = modelsJson.models.filter((model) => !model.englishOnly)

export const largestModelMb: number = Math.max(...speechModels.map((model) => model.downloadMb))

/** How many models the app offers that this page does not list. */
export const unlistedModelCount: number = modelsJson.models.length - speechModels.length
