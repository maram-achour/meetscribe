import { useEffect, useMemo, useRef, useState } from 'react'
import { api, dateFr, hms, human } from '../api.js'
import Timeline from '../components/Timeline.jsx'
import Dashboard from '../components/Dashboard.jsx'
import { go } from '../App.jsx'

const STEPS = [
  'Conversion en 16 kHz mono', 'Détection de la parole (Silero VAD)', 'Débruitage', 'Découpage parole / silence',
  'Qui parle quand ? (ECAPA)', 'Transcription', 'Analyse et compte-rendu',
]

export default function MeetingView({ id }) {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [tab, setTab] = useState('report')
  const [time, setTime] = useState(0)
  const [version, setVersion] = useState('clean')
  const audioRef = useRef()

  useEffect(() => {
    let alive = true, timer
    const load = async () => {
      try {
        const d = await api.meeting(id)
        if (!alive) return
        setData(d)
        if (d.meta.status === 'queued' || d.meta.status === 'processing') timer = setTimeout(load, 1200)
      } catch (e) { alive && setError(e.message) }
    }
    load()
    return () => { alive = false; clearTimeout(timer) }
  }, [id])

  const seek = (t) => {
    const a = audioRef.current
    if (!a) return
    a.currentTime = t
    a.play().catch(() => {})
    setTime(t)
  }

  if (error) return <div className="empty"><h2>Réunion introuvable</h2><p className="muted">{error}</p><a className="btn" href="#/">Retour aux réunions</a></div>
  if (!data) return <div className="skeleton tall" />

  const { meta, result } = data
  if (meta.status !== 'done') return <Processing meta={meta} id={id} />

  const setResult = (r) => setData({ meta: { ...meta, title: r.title }, result: r })

  return (
    <section className="meeting">
      <Header result={result} id={id} onChange={setResult} />

      <div className="card player">
        <audio ref={audioRef} controls preload="metadata" src={`/api/meetings/${id}/audio?version=${version}`}
          onTimeUpdate={(e) => setTime(e.target.currentTime)} />
        {result.denoised && (
          <div className="seg-toggle" role="group" aria-label="Version de l'audio">
            <button className={version === 'original' ? 'on' : ''} onClick={() => setVersion('original')}>Original</button>
            <button className={version === 'clean' ? 'on' : ''} onClick={() => setVersion('clean')}>Débruité</button>
          </div>
        )}
      </div>

      <div className="card pad">
        <Timeline result={result} time={time} onSeek={seek} />
      </div>

      <div className="tabs big" role="tablist">
        {[['report', 'Compte-rendu'], ['transcript', 'Transcription'], ['dashboard', 'Tableau de bord'], ['speakers', 'Intervenants']].map(([k, l]) => (
          <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? 'on' : ''} onClick={() => setTab(k)}>{l}</button>
        ))}
      </div>

      {tab === 'report' && <Report result={result} onSeek={seek} />}
      {tab === 'transcript' && <Transcript result={result} time={time} onSeek={seek} />}
      {tab === 'dashboard' && <Dashboard result={result} onSeek={seek} />}
      {tab === 'speakers' && <Speakers result={result} id={id} onChange={setResult} onSeek={seek} />}
    </section>
  )
}

function Processing({ meta, id }) {
  const [confirm, setConfirm] = useState(false)
  const pct = Math.round((meta.progress || 0) * 100)
  if (meta.status === 'error') {
    return (
      <div className="empty">
        <h2>L'analyse n'a pas abouti</h2>
        <p className="muted">{meta.error}</p>
        <div className="row">
          <button className="btn primary" onClick={() => api.reprocess(id, {}).then(() => window.location.reload())}>Relancer l'analyse</button>
          {confirm
            ? <button className="btn danger" onClick={() => api.deleteMeeting(id).then(() => go('/'))}>Supprimer « {meta.title} »</button>
            : <button className="btn ghost" onClick={() => setConfirm(true)}>Supprimer</button>}
        </div>
      </div>
    )
  }
  // seuils de progression envoyés par le pipeline au début de chaque étape
  const STARTS = [0.02, 0.06, 0.10, 0.16, 0.22, 0.35, 0.90]
  const current = meta.status === 'queued' ? -1 : STARTS.filter((s) => (meta.progress || 0) >= s).length - 1
  return (
    <div className="card pad processing">
      <h1>{meta.title}</h1>
      <p className="muted">Analyse en cours — vous pouvez quitter cette page, le traitement continue.</p>
      <div className="progress"><div style={{ width: `${pct}%` }} /></div>
      <p className="mono">{meta.step} · {pct} %</p>
      <ol className="steps">
        {STEPS.map((s, i) => (
          <li key={s} className={i < current ? 'done' : i === current ? 'now' : ''}>{s}</li>
        ))}
      </ol>
    </div>
  )
}

function Header({ result, id, onChange }) {
  const [editing, setEditing] = useState(false)
  const [title, setTitle] = useState(result.title)
  const [confirm, setConfirm] = useState(false)

  async function save() {
    setEditing(false)
    if (title.trim() && title !== result.title) onChange(await api.retitle(id, title.trim()))
    else setTitle(result.title)
  }

  return (
    <div className="page-head">
      <div className="grow">
        {editing ? (
          <input className="title-input" autoFocus value={title} onChange={(e) => setTitle(e.target.value)}
            onBlur={save} onKeyDown={(e) => { if (e.key === 'Enter') save(); if (e.key === 'Escape') { setTitle(result.title); setEditing(false) } }} />
        ) : (
          <h1 className="editable" title="Renommer" onClick={() => setEditing(true)}>{result.title}</h1>
        )}
        <p className="muted small">
          {dateFr(result.created)} · {human(result.duration)} · {result.speakers.map((s) => s.name).join(', ')}
          {' · '}analysé en {human(result.processing_time)}
        </p>
      </div>
      <div className="row">
        <a className="btn primary" href={`/api/meetings/${id}/export.pdf`}>Exporter en PDF</a>
        <a className="btn" href={`/api/meetings/${id}/export.docx`}>Exporter en Word</a>
        <a className="btn ghost" href={`/api/meetings/${id}/export.txt`}>Texte</a>
        {confirm ? (
          <button className="btn danger" onClick={() => api.deleteMeeting(id).then(() => go('/'))}>Supprimer définitivement</button>
        ) : (
          <button className="btn ghost" onClick={() => setConfirm(true)}>Supprimer</button>
        )}
      </div>
    </div>
  )
}

function Report({ result, onSeek }) {
  const { items, keywords, stats, speakers } = result
  const byLabel = Object.fromEntries(speakers.map((s) => [s.label, s]))
  const List = ({ title, list, empty }) => (
    <div className="card pad">
      <h3>{title} <span className="count">{list.length}</span></h3>
      {list.length === 0 ? <p className="muted small">{empty}</p> : (
        <ul className="item-list">
          {list.map((it, i) => (
            <li key={i}>
              <button className="link mono" onClick={() => onSeek(it.time)}>{hms(it.time)}</button>
              <div><strong>{it.speaker}</strong> — {it.text}</div>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
  return (
    <div className="report">
      <div className="card pad summary">
        <h3>Synthèse</h3>
        <p>
          Réunion de <strong>{human(result.duration)}</strong> entre <strong>{speakers.length}</strong> intervenant{speakers.length > 1 ? 's' : ''}.{' '}
          {stats.per_speaker[0] && <>{byLabel[stats.per_speaker[0].label]?.name} a le plus parlé ({stats.per_speaker[0].share} % du temps de parole). </>}
          {stats.interruptions.length > 0 && <>{stats.interruptions.length} interruption{stats.interruptions.length > 1 ? 's' : ''} détectée{stats.interruptions.length > 1 ? 's' : ''}. </>}
          {items.decisions.length > 0 && <>{items.decisions.length} décision{items.decisions.length > 1 ? 's' : ''} et </>}
          {items.actions.length} action{items.actions.length > 1 ? 's' : ''} repérée{items.actions.length > 1 ? 's' : ''}.
        </p>
        {keywords.length > 0 && (
          <div className="chips static">
            {keywords.map((k) => <span key={k.word} className="chip">{k.word} <span className="muted">{k.count}</span></span>)}
          </div>
        )}
      </div>
      <div className="report-grid">
        <List title="Décisions" list={items.decisions} empty="Aucune formulation de décision repérée (« on a décidé », « on valide »…)." />
        <List title="Actions à mener" list={items.actions} empty="Aucune action repérée (« je vais », « il faut », « avant vendredi »…)." />
        <List title="Questions ouvertes" list={items.questions} empty="Aucune question repérée." />
      </div>
    </div>
  )
}

function Transcript({ result, time, onSeek }) {
  const [q, setQ] = useState('')
  const [follow, setFollow] = useState(true)
  const byLabel = Object.fromEntries(result.speakers.map((s) => [s.label, s]))
  const activeRef = useRef()
  const active = useMemo(() => result.utterances.findLast?.((u) => u.start <= time + 0.05)?.id
    ?? [...result.utterances].reverse().find((u) => u.start <= time + 0.05)?.id, [time, result])
  useEffect(() => {
    if (follow && activeRef.current) activeRef.current.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }, [active, follow])

  const ql = q.trim().toLowerCase()
  const list = ql ? result.utterances.filter((u) => u.text.toLowerCase().includes(ql)) : result.utterances

  return (
    <div className="card transcript">
      <div className="transcript-tools">
        <label className="field inline grow">
          <span className="sr-only">Rechercher</span>
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Rechercher dans la transcription" />
        </label>
        <label className="check"><input type="checkbox" checked={follow} onChange={(e) => setFollow(e.target.checked)} /> Suivre la lecture</label>
      </div>
      {list.length === 0 && <p className="pad muted">Aucun passage ne contient « {q} ». <button className="link" onClick={() => setQ('')}>Effacer la recherche</button></p>}
      <ol className="utterances">
        {list.map((u) => {
          const s = byLabel[u.speaker] || { name: '?', color: '#888' }
          const isActive = u.id === active
          return (
            <li key={u.id} ref={isActive ? activeRef : null} className={isActive ? 'active' : ''}>
              <div className="utt-head">
                <span className="who" style={{ color: s.color }}>{s.name}</span>
                <button className="link mono small" onClick={() => onSeek(u.start)}>{hms(u.start)}</button>
                {u.mood === 'animé' && <span className="mood" title={`Indice d'animation ${u.arousal}`}>animé</span>}
              </div>
              <p>
                {u.words.map((w, i) => (
                  <span key={i} onClick={() => onSeek(w.start)}
                    className={`w ${isActive && w.start <= time && time < w.end + 0.15 ? 'now' : ''} ${w.prob < 0.5 ? 'low' : ''}`}>
                    {w.word}
                  </span>
                ))}
              </p>
            </li>
          )
        })}
      </ol>
    </div>
  )
}

function Speakers({ result, id, onChange, onSeek }) {
  const [names, setNames] = useState(() => Object.fromEntries(result.speakers.map((s) => [s.label, s.name])))
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState(null)
  const [people, setPeople] = useState([])
  const [num, setNum] = useState('')
  useEffect(() => { api.speakers().then(setPeople).catch(() => {}) }, [])
  useEffect(() => { setNames(Object.fromEntries(result.speakers.map((s) => [s.label, s.name]))) }, [result])

  const per = Object.fromEntries(result.stats.per_speaker.map((p) => [p.label, p]))
  const firstUtt = (label) => result.utterances.find((u) => u.speaker === label && u.end - u.start > 2)
    || result.utterances.find((u) => u.speaker === label)

  async function save(s, enroll) {
    setBusy(s.label)
    try {
      const r = await api.editSpeaker(id, s.label, names[s.label], enroll)
      onChange(r)
      setMsg(enroll ? `Voix de ${names[s.label]} enregistrée : elle sera reconnue dans les prochaines réunions.` : 'Nom mis à jour.')
    } catch (e) { setMsg(e.message) } finally { setBusy(null) }
  }

  async function merge(s, into) {
    if (into === '') return
    onChange(await api.mergeSpeaker(id, s.label, Number(into)))
    setMsg('Intervenants fusionnés.')
  }

  async function rerun() {
    await api.reprocess(id, { num_speakers: num ? Number(num) : 0, participants: people.map((p) => p.id) })
    window.location.reload()
  }

  return (
    <div className="speakers-tab">
      <p className="muted">Corrigez les noms, enrôlez une voix inconnue directement depuis la réunion, ou fusionnez deux intervenants si la même personne a été séparée.</p>
      {msg && <p className="ok">{msg}</p>}
      <div className="speaker-cards">
        {result.speakers.map((s) => {
          const u = firstUtt(s.label)
          return (
            <div key={s.label} className="card pad speaker-card" style={{ borderTopColor: s.color }}>
              <label className="field">
                <span>Nom</span>
                <input value={names[s.label] ?? ''} onChange={(e) => setNames({ ...names, [s.label]: e.target.value })}
                  onKeyDown={(e) => e.key === 'Enter' && save(s, false)} />
              </label>
              <p className="muted small">
                {s.enrolled_id ? `Reconnu par sa voix (similarité ${s.similarity ?? '—'})` :
                  s.similarity != null ? `Non reconnu (meilleure similarité ${s.similarity})` : 'Non enrôlé'}
                {' · '}{hms(per[s.label]?.talk_time || 0)} de parole
              </p>
              {u && <button className="link small" onClick={() => onSeek(u.start)}>Écouter : « {u.text.slice(0, 60)}{u.text.length > 60 ? '…' : ''} »</button>}
              <div className="row wrap">
                <button className="btn small" disabled={busy === s.label} onClick={() => save(s, false)}>Renommer</button>
                <button className="btn small primary" disabled={busy === s.label} onClick={() => save(s, true)}>
                  {s.enrolled_id ? 'Renforcer son empreinte' : 'Enrôler cette voix'}
                </button>
                {result.speakers.length > 1 && (
                  <select className="small" value="" onChange={(e) => merge(s, e.target.value)} aria-label={`Fusionner ${s.name} avec`}>
                    <option value="">Fusionner avec…</option>
                    {result.speakers.filter((o) => o.label !== s.label).map((o) => <option key={o.label} value={o.label}>{o.name}</option>)}
                  </select>
                )}
              </div>
            </div>
          )
        })}
      </div>
      <div className="card pad row wrap">
        <span>Relancer l'analyse avec</span>
        <select value={num} onChange={(e) => setNum(e.target.value)} aria-label="Nombre de locuteurs">
          <option value="">détection automatique</option>
          {[1, 2, 3, 4, 5, 6].map((n) => <option key={n} value={n}>{n} locuteur{n > 1 ? 's' : ''}</option>)}
        </select>
        <span className="muted small">et toutes les voix enrôlées</span>
        <button className="btn" onClick={rerun}>Relancer l'analyse</button>
      </div>
    </div>
  )
}
