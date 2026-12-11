import { useEffect, useMemo, useRef, useState } from 'react'
import { api, human } from '../api.js'
import Recorder from '../components/Recorder.jsx'
import { go } from '../App.jsx'

export default function NewMeeting() {
  const [mode, setMode] = useState('record')
  const [people, setPeople] = useState([])
  const [selected, setSelected] = useState([])
  const [title, setTitle] = useState('')
  const [numSpeakers, setNumSpeakers] = useState('')
  const [language, setLanguage] = useState('fr')
  const [denoise, setDenoise] = useState(true)
  const [emotions, setEmotions] = useState(true)
  const [audio, setAudio] = useState(null) // {blob, name, seconds}
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const fileRef = useRef()

  useEffect(() => { api.speakers().then((p) => { setPeople(p); setSelected(p.map((x) => x.id)) }).catch(() => {}) }, [])
  const audioUrl = useMemo(() => (audio ? URL.createObjectURL(audio.blob) : null), [audio])
  useEffect(() => () => audioUrl && URL.revokeObjectURL(audioUrl), [audioUrl])

  function toggle(id) {
    setSelected((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]))
  }

  function onFile(f) {
    if (!f) return
    setAudio({ blob: f, name: f.name, seconds: null })
    if (!title) setTitle(f.name.replace(/\.[^.]+$/, ''))
  }

  async function submit() {
    if (!audio) return
    setBusy(true)
    setError('')
    const fd = new FormData()
    const ext = audio.blob.type.includes('ogg') ? 'ogg' : audio.blob.type.includes('mp4') ? 'm4a' : 'webm'
    fd.append('file', audio.blob, audio.name || `reunion.${ext}`)
    fd.append('title', title || `Réunion du ${new Date().toLocaleDateString('fr-FR')}`)
    if (numSpeakers) fd.append('num_speakers', numSpeakers)
    fd.append('participants', selected.join(','))
    fd.append('language', language)
    fd.append('denoise', denoise)
    fd.append('emotions', emotions)
    try {
      const m = await api.createMeeting(fd)
      go(`/m/${m.id}`)
    } catch (e) {
      setError(e.message)
      setBusy(false)
    }
  }

  return (
    <section className="narrow">
      <div className="page-head">
        <div>
          <h1>Nouvelle réunion</h1>
          <p className="muted">Posez l'ordinateur au centre de la table. Chacun parle à tour de rôle, sans contrainte.</p>
        </div>
      </div>

      <div className="card">
        <div className="tabs" role="tablist">
          <button role="tab" aria-selected={mode === 'record'} className={mode === 'record' ? 'on' : ''} onClick={() => setMode('record')}>Enregistrer</button>
          <button role="tab" aria-selected={mode === 'import'} className={mode === 'import' ? 'on' : ''} onClick={() => setMode('import')}>Importer un fichier</button>
        </div>

        {mode === 'record' ? (
          <div className="pad">
            <Recorder label="Démarrer l'enregistrement"
              onDone={(blob, s) => setAudio({ blob, name: null, seconds: s })} />
          </div>
        ) : (
          <div className="pad">
            <div className="dropzone"
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => { e.preventDefault(); onFile(e.dataTransfer.files[0]) }}
              onClick={() => fileRef.current.click()}>
              <strong>Déposez un fichier audio ou vidéo</strong>
              <span className="muted small">WAV, MP3, M4A, WEBM, OGG, MP4… (1 Go max)</span>
            </div>
            <input ref={fileRef} type="file" accept="audio/*,video/*" hidden onChange={(e) => onFile(e.target.files[0])} />
          </div>
        )}

        {audio && (
          <div className="pad preview">
            <div className="muted small">
              {audio.name || 'Enregistrement micro'}{audio.seconds ? ` · ${human(audio.seconds)}` : ''}
              {' · '}{(audio.blob.size / 1e6).toFixed(1)} Mo
            </div>
            <audio controls src={audioUrl} />
            <button className="btn ghost small" onClick={() => setAudio(null)}>Supprimer</button>
          </div>
        )}
      </div>

      <div className="card pad form">
        <label className="field">
          <span>Titre</span>
          <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Point d'équipe hebdomadaire" />
        </label>

        <div className="field">
          <span>Participants enrôlés à reconnaître</span>
          {people.length === 0 ? (
            <p className="muted small">Aucune voix enrôlée : les intervenants seront nommés « Intervenant 1, 2… ». <a href="#/people">Enrôler des participants</a></p>
          ) : (
            <div className="chips">
              {people.map((p) => (
                <label key={p.id} className={`chip ${selected.includes(p.id) ? 'on' : ''}`}>
                  <input type="checkbox" checked={selected.includes(p.id)} onChange={() => toggle(p.id)} />
                  {p.name}
                </label>
              ))}
            </div>
          )}
        </div>

        <div className="grid3">
          <label className="field">
            <span>Nombre de locuteurs</span>
            <select value={numSpeakers} onChange={(e) => setNumSpeakers(e.target.value)}>
              <option value="">Détection automatique</option>
              {[1, 2, 3, 4, 5, 6, 7, 8].map((n) => <option key={n} value={n}>{n}</option>)}
            </select>
          </label>
          <label className="field">
            <span>Langue</span>
            <select value={language} onChange={(e) => setLanguage(e.target.value)}>
              <option value="fr">Français</option>
              <option value="en">Anglais</option>
              <option value="ar">Arabe</option>
              <option value="auto">Détection automatique</option>
            </select>
          </label>
          <div className="field">
            <span>Traitements</span>
            <label className="check"><input type="checkbox" checked={denoise} onChange={(e) => setDenoise(e.target.checked)} /> Débruitage</label>
            <label className="check"><input type="checkbox" checked={emotions} onChange={(e) => setEmotions(e.target.checked)} /> Indice d'animation (prosodie)</label>
          </div>
        </div>

        {error && <p className="error">{error}</p>}
        <div className="row end">
          <button className="btn primary" disabled={!audio || busy} onClick={submit}>
            {busy ? 'Envoi…' : 'Analyser la réunion'}
          </button>
        </div>
      </div>
    </section>
  )
}
