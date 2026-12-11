import { useRef } from 'react'
import { hms } from '../api.js'

/** Chronologie « qui parle quand » : une ligne par intervenant + segments de parole du VAD. */
export default function Timeline({ result, time, onSeek }) {
  const ref = useRef()
  const { duration, speakers, turns, speech_segments: speech, stats } = result
  const pct = (t) => `${(100 * t) / duration}%`

  function click(e) {
    const r = ref.current.getBoundingClientRect()
    onSeek(Math.max(0, Math.min(duration, ((e.clientX - r.left) / r.width) * duration)))
  }

  const ticks = []
  const step = duration > 1800 ? 300 : duration > 600 ? 120 : duration > 180 ? 30 : 10
  for (let t = 0; t <= duration; t += step) ticks.push(t)

  return (
    <div className="timeline">
      <div className="tl-labels">
        <div className="tl-label muted small">Parole (VAD)</div>
        {speakers.map((s) => (
          <div key={s.label} className="tl-label"><span className="swatch" style={{ background: s.color }} />{s.name}</div>
        ))}
      </div>
      <div className="tl-track" ref={ref} onClick={click} role="slider" aria-label="Position dans la réunion"
        aria-valuemin={0} aria-valuemax={Math.round(duration)} aria-valuenow={Math.round(time)} tabIndex={0}
        onKeyDown={(e) => {
          if (e.key === 'ArrowRight') onSeek(Math.min(duration, time + 5))
          if (e.key === 'ArrowLeft') onSeek(Math.max(0, time - 5))
        }}>
        <div className="tl-lane vad">
          {speech.map(([s, e], i) => <div key={i} className="seg" style={{ left: pct(s), width: pct(e - s) }} />)}
          {stats.long_silences.map((s, i) => (
            <div key={`s${i}`} className="silence" style={{ left: pct(s.start), width: pct(s.duration) }}
              title={`Silence de ${s.duration.toFixed(1)} s`} />
          ))}
        </div>
        {speakers.map((sp) => (
          <div key={sp.label} className="tl-lane">
            {turns.filter((t) => t.speaker === sp.label).map((t, i) => (
              <div key={i} className="seg" title={`${sp.name} · ${hms(t.start)} → ${hms(t.end)}`}
                style={{ left: pct(t.start), width: pct(Math.max(t.end - t.start, duration / 800)), background: sp.color }} />
            ))}
          </div>
        ))}
        {stats.interruptions.map((it, i) => (
          <div key={`i${i}`} className="tl-interrupt" style={{ left: pct(it.time) }} title={`Interruption à ${hms(it.time)}`} />
        ))}
        <div className="tl-cursor" style={{ left: pct(time) }} />
        <div className="tl-ticks">
          {ticks.map((t) => <span key={t} style={{ left: pct(t) }}>{hms(t)}</span>)}
        </div>
      </div>
    </div>
  )
}
