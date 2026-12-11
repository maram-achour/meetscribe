import { useEffect, useState } from 'react'
import { api, human } from '../api.js'
import Recorder from '../components/Recorder.jsx'

const TEXT = `Bonjour à tous, je participe à la réunion d'aujourd'hui et je lis ce texte pour être reconnu.
Le traitement du signal audio permet de reconnaître une voix à partir de ses caractéristiques :
le timbre, la hauteur et la manière de prononcer les mots. Un, deux, trois, quatre, cinq.`

export default function People() {
  const [people, setPeople] = useState(null)
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState(null)
  const [nameError, setNameError] = useState('')
  const [idResult, setIdResult] = useState(null)
  const [confirmDel, setConfirmDel] = useState(null)

  const load = () => api.speakers().then(setPeople).catch((e) => setMsg({ type: 'error', text: e.message }))
  useEffect(() => { load() }, [])

  async function enroll(blob, extraFor) {
    const who = extraFor ? extraFor.name : name.trim()
    if (!who) { setNameError('Saisissez le nom avant d\'enregistrer.'); return }
    setBusy(true)
    setMsg(null)
    const fd = new FormData()
    fd.append('name', who)
    fd.append('file', blob, 'enrolement.webm')
    if (extraFor) fd.append('speaker_id', extraFor.id)
    try {
      const r = await api.enroll(fd)
      let text = `Voix de ${r.name} enregistrée (${r.speech_seconds} s de parole, ${r.samples} échantillon${r.samples > 1 ? 's' : ''}).`
      if (r.similar?.length) text += ` Attention : voix proche de ${r.similar.map((s) => `${s.name} (${s.similarity})`).join(', ')}.`
      setMsg({ type: r.similar?.length ? 'warn' : 'ok', text })
      if (!extraFor) setName('')
      load()
    } catch (e) {
      setMsg({ type: 'error', text: e.message })
    } finally {
      setBusy(false)
    }
  }

  async function identify(blob) {
    setIdResult({ loading: true })
    const fd = new FormData()
    fd.append('file', blob, 'test.webm')
    try { setIdResult(await api.identify(fd)) } catch (e) { setIdResult({ error: e.message }) }
  }

  async function remove(p) {
    await api.deletePerson(p.id)
    setConfirmDel(null)
    load()
  }

  return (
    <section>
      <div className="page-head">
        <div>
          <h1>Participants</h1>
          <p className="muted">Chaque participant enregistre 10 à 20 secondes de sa voix. MeetScribe en calcule une empreinte vocale (ECAPA, 192 dimensions) pour le reconnaître par son nom pendant les réunions.</p>
        </div>
      </div>

      <div className="two-col">
        <div className="card pad">
          <h2>Enrôler une voix</h2>
          <label className="field">
            <span>Nom du participant</span>
            <input value={name} onChange={(e) => { setName(e.target.value); setNameError('') }}
              onBlur={() => setNameError('')} placeholder="Ex. Sami" maxLength={40} />
            {nameError && <span className="error small">{nameError}</span>}
          </label>
          <p className="muted small">Lisez ce texte à voix normale, à la distance habituelle du micro :</p>
          <blockquote className="read-text">{TEXT}</blockquote>
          <div className="row wrap">
            <Recorder label="Enregistrer ma voix" maxSeconds={25} onDone={(b) => enroll(b)} />
            <label className="btn ghost">
              Importer un fichier audio
              <input type="file" accept="audio/*,video/*" hidden
                onChange={(e) => { const f = e.target.files[0]; e.target.value = ''; f && enroll(f) }} />
            </label>
          </div>
          {busy && <p className="muted small">Calcul de l'empreinte vocale…</p>}
          {msg && <p className={msg.type === 'error' ? 'error' : msg.type === 'warn' ? 'warn' : 'ok'}>{msg.text}</p>}
        </div>

        <div className="card pad">
          <h2>Tester la reconnaissance</h2>
          <p className="muted small">Dites une phrase : MeetScribe indique à qui appartient la voix.</p>
          <Recorder label="Qui parle ?" maxSeconds={10} compact onDone={identify} />
          {idResult?.loading && <p className="muted small">Analyse…</p>}
          {idResult?.error && <p className="error">{idResult.error}</p>}
          {idResult?.scores && (
            <div className="id-result">
              <p className="big">{idResult.best ? <>C'est <strong>{idResult.best.name}</strong></> : 'Voix inconnue'}</p>
              {idResult.scores.map((s) => (
                <div key={s.id} className="score-row">
                  <span>{s.name}</span>
                  <div className="bar"><div style={{ width: `${Math.max(0, s.similarity) * 100}%` }}
                    className={s.similarity >= idResult.threshold ? 'hit' : ''} /></div>
                  <span className="mono">{s.similarity.toFixed(2)}</span>
                </div>
              ))}
              <p className="muted small">Seuil de reconnaissance : similarité cosinus ≥ {idResult.threshold}</p>
            </div>
          )}
        </div>
      </div>

      <h2 className="section-title">Voix enrôlées {people ? `(${people.length})` : ''}</h2>
      {people?.length === 0 && <p className="muted">Aucun participant enrôlé. Commencez par la carte ci-dessus.</p>}
      <ul className="people-list">
        {people?.map((p) => (
          <li key={p.id} className="card person">
            <div className="avatar">{p.name.slice(0, 1).toUpperCase()}</div>
            <div className="grow">
              <div className="title">{p.name}</div>
              <div className="muted small">{p.samples} échantillon{p.samples > 1 ? 's' : ''} · {human(p.duration)} de parole</div>
            </div>
            <Recorder label="Ajouter un échantillon" maxSeconds={20} compact onDone={(b) => enroll(b, p)} />
            {confirmDel === p.id ? (
              <span className="row">
                <button className="btn danger small" onClick={() => remove(p)}>Supprimer {p.name}</button>
                <button className="btn ghost small" onClick={() => setConfirmDel(null)}>Annuler</button>
              </span>
            ) : (
              <button className="btn ghost small" onClick={() => setConfirmDel(p.id)}>Supprimer</button>
            )}
          </li>
        ))}
      </ul>
    </section>
  )
}
