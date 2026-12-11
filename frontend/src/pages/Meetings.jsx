import { useEffect, useState } from 'react'
import { api, dateFr, human } from '../api.js'

const STATUS = { queued: 'En attente', processing: 'Analyse…', done: 'Prête', error: 'Échec' }

export default function Meetings() {
  const [items, setItems] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let alive = true
    const load = () => api.meetings().then((m) => alive && setItems(m)).catch((e) => setError(e.message))
    load()
    const t = setInterval(load, 3000)
    return () => { alive = false; clearInterval(t) }
  }, [])

  return (
    <section>
      <div className="page-head">
        <div>
          <h1>Réunions</h1>
          <p className="muted">Enregistrez ou importez une réunion : MeetScribe la débruite, repère qui parle quand, la transcrit et rédige le compte-rendu.</p>
        </div>
        <a className="btn primary" href="#/new">Nouvelle réunion</a>
      </div>
      {error && <p className="error">Le serveur ne répond pas ({error}). Lancez <code>python app.py</code>.</p>}
      {items === null && !error && <div className="skeleton-list">{[0, 1, 2].map((i) => <div key={i} className="skeleton" />)}</div>}
      {items?.length === 0 && (
        <div className="empty">
          <h2>Aucune réunion pour l'instant</h2>
          <p className="muted">Commencez par enrôler les voix des participants pour qu'ils soient reconnus par leur nom, puis enregistrez votre première réunion.</p>
          <div className="row">
            <a className="btn" href="#/people">Enrôler les participants</a>
            <a className="btn primary" href="#/new">Enregistrer une réunion</a>
          </div>
        </div>
      )}
      {items?.length > 0 && (
        <ul className="meeting-list">
          {items.map((m) => (
            <li key={m.id}>
              <a href={`#/m/${m.id}`} className="card meeting-row">
                <div className="grow">
                  <div className="title">{m.title}</div>
                  <div className="muted small">
                    {dateFr(m.created)}
                    {m.duration ? ` · ${human(m.duration)}` : ''}
                    {m.speakers?.length ? ` · ${m.speakers.join(', ')}` : ''}
                  </div>
                </div>
                {m.status === 'processing' || m.status === 'queued' ? (
                  <div className="mini-progress" title={m.step}>
                    <div style={{ width: `${Math.round((m.progress || 0) * 100)}%` }} />
                  </div>
                ) : null}
                <span className={`badge ${m.status}`}>{STATUS[m.status] || m.status}</span>
              </a>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
