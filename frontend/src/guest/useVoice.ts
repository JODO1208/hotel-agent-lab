import { useCallback, useEffect, useRef, useState } from 'react'
import { api, type Transcription, type VoiceStatus } from '../lib/api'

export type VoiceState = 'idle' | 'recording' | 'transcribing'

/** Recording formats in order of preference. Chrome/Firefox: WebM/Opus, Safari: MP4/AAC. */
const MIME_TYPES = ['audio/webm;codecs=opus', 'audio/webm', 'audio/ogg;codecs=opus', 'audio/mp4']

function pickMimeType(): string | undefined {
  if (typeof MediaRecorder === 'undefined') return undefined
  return MIME_TYPES.find((t) => MediaRecorder.isTypeSupported(t))
}

/**
 * Microphone -> recording -> server-side transcription.
 *
 * Push-to-talk: `start()` asks for the microphone (the browser shows its permission prompt),
 * `stop()` ends the recording and uploads it. The recording stops automatically at the server's
 * maximum length. The microphone is released as soon as recording ends.
 */
export function useVoice(onResult: (t: Transcription) => void) {
  const [status, setStatus] = useState<VoiceStatus | null>(null)
  const [state, setState] = useState<VoiceState>('idle')
  const [seconds, setSeconds] = useState(0)
  const [error, setError] = useState<string | null>(null)
  const recorder = useRef<MediaRecorder | null>(null)
  const timer = useRef<number | null>(null)
  const cancelled = useRef(false)
  const onResultRef = useRef(onResult)
  useEffect(() => {
    onResultRef.current = onResult
  })

  useEffect(() => {
    api
      .voiceStatus()
      .then(setStatus)
      .catch(() => setStatus(null))
  }, [])

  const supported =
    typeof navigator !== 'undefined' && !!navigator.mediaDevices?.getUserMedia && pickMimeType() !== undefined
  const available = supported && !!status?.enabled && !!status.available

  const clearTimer = () => {
    if (timer.current !== null) window.clearInterval(timer.current)
    timer.current = null
  }

  const stop = useCallback(() => {
    if (recorder.current?.state === 'recording') recorder.current.stop()
  }, [])

  const cancel = useCallback(() => {
    cancelled.current = true
    stop()
  }, [stop])

  const start = useCallback(async () => {
    if (!available || state !== 'idle') return
    setError(null)
    let stream: MediaStream
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 },
      })
    } catch {
      setError('mic_denied')
      return
    }
    const mimeType = pickMimeType()
    const rec = new MediaRecorder(stream, { mimeType, audioBitsPerSecond: 32000 })
    const chunks: Blob[] = []
    cancelled.current = false
    rec.ondataavailable = (e) => e.data.size && chunks.push(e.data)
    rec.onstop = async () => {
      clearTimer()
      stream.getTracks().forEach((t) => t.stop()) // release the microphone immediately
      recorder.current = null
      if (cancelled.current || chunks.length === 0) {
        setState('idle')
        return
      }
      setState('transcribing')
      try {
        const result = await api.transcribe(new Blob(chunks, { type: rec.mimeType || mimeType }))
        onResultRef.current(result)
      } catch (err) {
        setError(err instanceof Error ? err.message : 'transcribe_failed')
      } finally {
        setState('idle')
      }
    }
    recorder.current = rec
    rec.start()
    setState('recording')
    setSeconds(0)
    const startedAt = Date.now()
    const max = status?.max_seconds ?? 30
    timer.current = window.setInterval(() => {
      const s = (Date.now() - startedAt) / 1000
      setSeconds(Math.floor(s))
      if (s >= max - 0.5) stop()
    }, 250)
  }, [available, state, status, stop])

  useEffect(() => () => cancel(), [cancel])

  return { available, status, state, seconds, error, start, stop, cancel, clearError: () => setError(null) }
}
