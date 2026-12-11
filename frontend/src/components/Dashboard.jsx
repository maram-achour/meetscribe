import { hms, human } from '../api.js'

function Stat({ label, value, hint }) {
  return (
    <div className="stat">
      <div className="stat-label">{label}</div>
      <div className="stat-value">{value}</div>
      {hint && <div className="stat-hint">{hint}</div>}
    </div>
  )
}

export default function Dashboard({ result, onSeek }) {
  const { stats, speakers, snr_before: sb, snr_after: sa } = result
  const byLabel = Object.fromEntries(speakers.map((s) => [s.label, s]))
  const maxTalk = Math.max(...stats.per_speaker.map((p) => p.talk_time), 1)

  return (
    <div className="dashboard">
      <div className="stats-row">
        <Stat label="Durée" value={human(stats.duration)} />
        <Stat label="Temps de parole" value={`${stats.speech_ratio} %`} hint={`${human(stats.silence_time)} de silence`} />
        <Stat label="Intervenants" value={speakers.length} hint={`${stats.speaker_changes} changements de parole`} />
        <Stat label="Interruptions" value={stats.interruptions.length} />
        {result.denoised && sb != null && sa != null && (
          <Stat label="Rapport signal/bruit" value={`${sa} dB`} hint={`${sb} dB avant débruitage`} />
        )}
      </div>

      <div className="dash-grid">
        <div className="card pad">
          <h3>Temps de parole par personne</h3>
          <div className="talk-bars">
            {stats.per_speaker.map((p) => {
              const s = byLabel[p.label] || { name: '?', color: '#888' }
              return (
                <div key={p.label} className="talk-row">
                  <div className="talk-name"><span className="swatch" style={{ background: s.color }} />{s.name}</div>
                  <div className="talk-bar">
                    <div style={{ width: `${(100 * p.talk_time) / maxTalk}%`, background: s.color }} />
                  </div>
                  <div className="talk-val mono">{hms(p.talk_time)} · {p.share} %</div>
                </div>
              )
            })}
          </div>
          {speakers.length > 1 && <ShareDonut per={stats.per_speaker} byLabel={byLabel} />}
        </div>

        <div className="card pad">
          <h3>Détail par participant</h3>
          <div className="table-wrap">
            <table>
              <thead>
                <tr><th>Participant</th><th>Interventions</th><th>Mots/min</th><th>Plus long</th><th>Coupe</th><th>Coupé</th><th>Animé</th></tr>
              </thead>
              <tbody>
                {stats.per_speaker.map((p) => (
                  <tr key={p.label}>
                    <td><span className="swatch" style={{ background: byLabel[p.label]?.color }} />{byLabel[p.label]?.name}</td>
                    <td className="num">{p.turns}</td>
                    <td className="num">{p.wpm}</td>
                    <td className="num">{hms(p.longest_turn)}</td>
                    <td className="num">{p.interruptions_made}</td>
                    <td className="num">{p.interruptions_received}</td>
                    <td className="num">{p.utterances ? `${Math.round((100 * p.animated) / p.utterances)} %` : '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="muted small">« Coupe » : prend la parole moins de 0,25 s après l'autre, alors que sa phrase n'était pas finie.</p>
        </div>

        <div className="card pad">
          <h3>Interruptions</h3>
          {stats.interruptions.length === 0 ? <p className="muted small">Aucune interruption détectée.</p> : (
            <ul className="event-list">
              {stats.interruptions.map((it, i) => (
                <li key={i}>
                  <button className="link mono" onClick={() => onSeek(it.time)}>{hms(it.time)}</button>
                  <span><strong>{byLabel[it.by]?.name}</strong> coupe <strong>{byLabel[it.victim]?.name}</strong>
                    <span className="muted"> « …{it.context} »</span></span>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="card pad">
          <h3>Silences de plus de 2 s</h3>
          {stats.long_silences.length === 0 ? <p className="muted small">Aucun long silence.</p> : (
            <ul className="event-list">
              {stats.long_silences.map((s, i) => (
                <li key={i}>
                  <button className="link mono" onClick={() => onSeek(s.start)}>{hms(s.start)}</button>
                  <span>{s.duration.toFixed(1)} s</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  )
}

function ShareDonut({ per, byLabel }) {
  const r = 42, c = 2 * Math.PI * r
  let acc = 0
  return (
    <svg className="donut" viewBox="0 0 120 120" role="img" aria-label="Répartition du temps de parole">
      {per.map((p) => {
        const len = (p.share / 100) * c
        const el = (
          <circle key={p.label} cx="60" cy="60" r={r} fill="none" stroke={byLabel[p.label]?.color}
            strokeWidth="16" strokeDasharray={`${Math.max(len - 1.5, 0)} ${c}`} strokeDashoffset={-acc}
            transform="rotate(-90 60 60)" />
        )
        acc += len
        return el
      })}
    </svg>
  )
}
