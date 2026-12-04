/** Editing a caption cue means editing the words of the transcript. */

import type { Cue, Transcript, Word } from '../shared/types'

const round = (value: number): number => Math.round(value * 1000) / 1000

/**
 * Replace the words of *cue* in *transcript* with *text*.
 *
 * The cue keeps its time span; when the number of words changes, the span is
 * shared evenly between the new words.  Returns a new transcript.
 */
export function applyCueEdit(transcript: Transcript, cue: Cue, text: string): Transcript {
  const tokens = text.trim().split(/\s+/).filter(Boolean)
  if (tokens.length === 0) return transcript

  const starts = new Set(cue.lines.flat().map((word) => Math.round(word.start * 1000)))
  const next: Transcript = {
    ...transcript,
    segments: transcript.segments.map((segment) => ({
      ...segment,
      words: segment.words.map((word) => ({ ...word })),
    })),
  }

  const matched: Word[] = []
  for (const segment of next.segments) {
    for (const word of segment.words) {
      if (starts.has(Math.round(word.start * 1000))) matched.push(word)
    }
  }
  if (matched.length === 0) return transcript

  const start = matched[0].start
  const end = matched[matched.length - 1].end
  const span = Math.max(0.05, end - start)
  const words: Word[] = tokens.map((token, index) => ({
    text: token,
    start: round(start + (span * index) / tokens.length),
    end: round(start + (span * (index + 1)) / tokens.length),
  }))

  const first = matched[0]
  const host = next.segments.find((segment) => segment.words.includes(first))
  if (!host) return transcript
  host.words.splice(host.words.indexOf(first), 0, ...words)
  for (const segment of next.segments) {
    segment.words = segment.words.filter((word) => !matched.includes(word))
    segment.text = segment.words.map((word) => word.text).join(' ')
  }
  return next
}
