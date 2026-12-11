import { useEffect, useRef, useState } from 'react'
import { hms } from '../api.js'

/**
 * Enregistrement micro (MediaRecorder) avec vu-mètre et chronomètre.
 * onDone(blob, seconds) est appelé à l'arrêt.
 */
export default function Recorder({ onDone, maxSeconds, label = 'Enregistrer', compact = false }) {
  const [state, setState] = useState('idle') // idle | recording | paused
  const [elapsed, setElapsed] = useState(0)
  const [level, setLevel] = useState(0)
  const [error, setError] = useState('')
  const ref = useRef({})

  useEffect(() => () => cleanup(), [])

  function cleanup() {
    const r = ref.current
    cancelAnimationFrame(r.raf)
    clearInterval(r.timer)
    r.stream?.getTracks().forEach((t) => t.stop())
    r.ctx?.close().catch(() => {})
    ref.current = {}
  }

  async function start() {
    setError('')
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        // le débruitage est fait côté serveur : on garde le signal le plus brut possible
        audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: true, channelCount: 1 },
      })
      const mime = ['audio/webm;codecs=opus', 'audio/webm', 'audio/ogg;codecs=opus', 'audio/mp4']
        .find((m) => window.MediaRecorder?.isTypeSupported?.(m)) || ''
      const rec = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined)
      const chunks = []
      rec.ondataavailable = (e) => e.data.size && chunks.push(e.data)
      rec.onstop = () => {
        const secs = ref.current.secs || 0
        const blob = new Blob(chunks, { type: rec.mimeType || 'audio/webm' })
        cleanup()
        setState('idle')
        setLevel(0)
        onDone?.(blob, secs)
      }
      const ctx = new AudioContext()
      const an = ctx.createAnalyser()
      an.fftSize = 1024
      ctx.createMediaStreamSource(stream).connect(an)
      const buf = new Float32Array(an.fftSize)
      const tick = () => {
        an.getFloatTimeDomainData(buf)
        let s = 0
        for (const v of buf) s += v * v
        const db = 20 * Math.log10(Math.sqrt(s / buf.length) + 1e-9)
        setLevel(Math.min(1, Math.max(0, (db + 60) / 50)))
        ref.current.raf = requestAnimationFrame(tick)
      }
      ref.current = { stream, rec, ctx, secs: 0 }
      ref.current.timer = setInterval(() => {
        if (ref.current.rec?.state !== 'recording') return
        ref.current.secs += 1
        setElapsed(ref.current.secs)
        if (maxSeconds && ref.current.secs >= maxSeconds) stop()
      }, 1000)
      tick()
      rec.start(1000)
      setElapsed(0)
      setState('recording')
    } catch (e) {
      setError(e.name === 'NotAllowedError'
        ? "L'accès au micro a été refusé. Autorisez-le dans la barre d'adresse puis réessayez."
        : `Micro indisponible : ${e.message}`)
      cleanup()
    }
  }

  function stop() { ref.current.rec?.state !== 'inactive' && ref.current.rec?.stop() }
  function togglePause() {
    const r = ref.current.rec
    if (!r) return
    if (r.state === 'recording') { r.pause(); setState('paused') } else { r.resume(); setState('recording') }
  }

  return (
    <div className={`recorder ${compact ? 'compact' : ''}`}>
      {state === 'idle' ? (
        <button type="button" className="btn primary rec-btn" onClick={start}>
          <span className="dot" /> {label}
        </button>
      ) : (
        <div className="rec-live">
          <span className={`rec-indicator ${state}`} />
          <span className="rec-time">{hms(elapsed)}{maxSeconds ? ` / ${hms(maxSeconds)}` : ''}</span>
          <div className="meter" aria-label="Niveau du micro"><div style={{ width: `${level * 100}%` }} /></div>
          {!compact && (
            <button type="button" className="btn" onClick={togglePause}>
              {state === 'paused' ? 'Reprendre' : 'Pause'}
            </button>
          )}
          <button type="button" className="btn danger" onClick={stop}>Arrêter</button>
        </div>
      )}
      {error && <p className="error">{error}</p>}
    </div>
  )
}
