import { Film, Pause, Play, Sparkles, Upload } from 'lucide-react'
import { useEffect, useRef, useState, type CSSProperties, type DragEvent } from 'react'

import { useStyleKey } from '../App'
import { bridge } from '../bridge'
import { formatTime } from '../format'
import { useApp } from '../store'

export function VideoStage() {
  const video = useApp((state) => state.video)
  const transcriptPath = useApp((state) => state.transcriptPath)
  const time = useApp((state) => state.time)
  const playing = useApp((state) => state.playing)
  const seek = useApp((state) => state.seek)
  const still = useApp((state) => state.still)
  const preview = useApp((state) => state.preview)
  const previewActive = useApp((state) => state.previewActive)
  const job = useApp((state) => state.job)
  const openVideo = useApp((state) => state.openVideo)
  const openSample = useApp((state) => state.openSample)
  const setTime = useApp((state) => state.setTime)
  const setPlaying = useApp((state) => state.setPlaying)
  const requestStill = useApp((state) => state.requestStill)
  const renderPreview = useApp((state) => state.renderPreview)
  const setPreviewActive = useApp((state) => state.setPreviewActive)
  const styleKey = useStyleKey()

  const player = useRef<HTMLVideoElement>(null)
  const timeRef = useRef(time)
  timeRef.current = time
  const [dragging, setDragging] = useState(false)

  // Ask the engine for the caption layer of the current frame.  It is the
  // real libass output, so what is shown here is what gets burned in.
  useEffect(() => {
    if (!video || !transcriptPath || previewActive) return
    const timer = setTimeout(() => void requestStill(time), 120)
    return () => clearTimeout(timer)
  }, [video, transcriptPath, styleKey, time, previewActive, requestStill])

  // Seeks that come from the caption list.
  useEffect(() => {
    const element = player.current
    if (element && Math.abs(element.currentTime - seek.time) > 0.05) element.currentTime = seek.time
  }, [seek])

  const source = previewActive && preview ? preview.url : video ? bridge.mediaUrl(video.path) : ''
  const duration = video?.duration ?? 0
  const aspect = video?.width && video?.height ? video.width / video.height : 16 / 9

  const toggle = (): void => {
    const element = player.current
    if (!element) return
    if (element.paused) void element.play()
    else element.pause()
  }

  const onDrop = (event: DragEvent<HTMLDivElement>): void => {
    event.preventDefault()
    setDragging(false)
    const file = event.dataTransfer.files[0]
    if (!file) return
    const path = bridge.pathForFile?.(file)
    void openVideo(path)
  }

  if (!video) {
    return (
      <div
        className={`m-5 grid flex-1 place-items-center rounded-[3px] border-2 border-dashed transition ${
          dragging ? 'border-ink bg-marker' : 'border-ink/40 bg-paper hover:border-ink'
        }`}
        onDragOver={(event) => {
          event.preventDefault()
          setDragging(true)
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
      >
        <div className="flex max-w-sm flex-col items-center gap-3 px-6 text-center">
          <div className="grid h-14 w-14 place-items-center border-2 border-ink bg-marker">
            <Upload className="h-6 w-6" />
          </div>
          <div className="font-display text-3xl leading-none tracking-[0.045em] uppercase">Drop a video here</div>
          <p className="text-xs leading-relaxed text-ink-2">
            MP4, MOV, WebM, MKV or an audio file. Everything is processed on this computer; nothing is
            uploaded.
          </p>
          <div className="flex gap-3 pt-1">
            <button type="button" className="btn-primary" onClick={() => void openVideo()}>
              <Film className="h-3.5 w-3.5" />
              Choose a file
            </button>
            <button type="button" className="btn" onClick={() => void openSample()}>
              Try the demo clip
            </button>
          </div>
        </div>
      </div>
    )
  }

  return (
    <div
      className="flex min-h-0 flex-1 flex-col"
      onDragOver={(event) => event.preventDefault()}
      onDrop={onDrop}
    >
      <div className="stage relative min-h-0 flex-1 p-5">
        <div
          className="stage-frame relative mx-auto overflow-hidden border-2 border-ink bg-black shadow-[8px_8px_0_#ffe500]"
          style={{ '--aspect': aspect } as CSSProperties}
        >
          <video
            key={source}
            ref={player}
            src={source}
            className="h-full w-full"
            playsInline
            onTimeUpdate={(event) => setTime(event.currentTarget.currentTime)}
            onPlay={() => setPlaying(true)}
            onPause={() => setPlaying(false)}
            onEnded={() => setPlaying(false)}
            onLoadedMetadata={(event) => {
              const element = event.currentTarget
              if (Math.abs(element.currentTime - timeRef.current) > 0.05) element.currentTime = timeRef.current
            }}
            onClick={toggle}
          />
          {!video.hasVideo ? (
            <div className="pointer-events-none absolute inset-0 grid place-items-center font-mono text-[11px] font-bold tracking-[0.08em] uppercase text-paper">
              Audio only
            </div>
          ) : null}
          {still && !previewActive ? (
            <img
              src={still.url}
              alt=""
              className="pointer-events-none absolute inset-0 h-full w-full"
              draggable={false}
            />
          ) : null}
        </div>
      </div>

      <div className="transport-bar flex shrink-0 items-center gap-3 border-t-2 border-ink px-4 py-2.5">
        <button type="button" className="transport" onClick={toggle} aria-label={playing ? 'Pause' : 'Play'}>
          {playing ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4" />}
        </button>
        <span className="chip chip-ink px-2 py-1 text-[11px] tabular-nums">
          {formatTime(time)} / {formatTime(duration)}
        </span>
        <input
          type="range"
          className="seek min-w-0 flex-1"
          min={0}
          max={Math.max(duration, 0.1)}
          step={0.01}
          value={Math.min(time, duration)}
          onChange={(event) => {
            const next = Number(event.target.value)
            setTime(next)
            if (player.current) player.current.currentTime = next
          }}
        />

        {preview ? (
          <div className="flex overflow-hidden rounded-[3px] border-2 border-ink">
            <button
              type="button"
              className={`px-2 py-1 font-display text-[13px] leading-none tracking-[0.045em] uppercase transition ${
                !previewActive ? 'bg-ink text-paper' : 'text-ink-2 hover:bg-marker'
              }`}
              onClick={() => setPreviewActive(false)}
            >
              Source
            </button>
            <button
              type="button"
              className={`px-2 py-1 font-display text-[13px] leading-none tracking-[0.045em] uppercase transition ${
                previewActive ? 'bg-ink text-paper' : 'text-ink-2 hover:bg-marker'
              }`}
              onClick={() => setPreviewActive(true)}
            >
              Preview
            </button>
          </div>
        ) : null}
        <button
          type="button"
          className="btn"
          disabled={!transcriptPath || Boolean(job)}
          onClick={() => void renderPreview()}
          title="Render the whole video at low resolution with the captions burned in"
        >
          <Sparkles className="h-3.5 w-3.5" />
          {preview ? 'Re-render preview' : 'Render preview'}
        </button>
      </div>
    </div>
  )
}
