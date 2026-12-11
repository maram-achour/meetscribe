async function request(path, options = {}) {
  const res = await fetch(path, options)
  if (!res.ok) {
    let msg = `Erreur ${res.status}`
    try {
      const body = await res.json()
      if (body.detail) msg = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail)
    } catch { /* corps non JSON */ }
    throw new Error(msg)
  }
  return res.json()
}

const json = (method, body) => ({
  method,
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
})

export const api = {
  health: () => request('/api/health'),
  meetings: () => request('/api/meetings'),
  meeting: (id) => request(`/api/meetings/${id}`),
  createMeeting: (form) => request('/api/meetings', { method: 'POST', body: form }),
  deleteMeeting: (id) => request(`/api/meetings/${id}`, { method: 'DELETE' }),
  reprocess: (id, opts) => request(`/api/meetings/${id}/reprocess`, json('POST', opts)),
  retitle: (id, title) => request(`/api/meetings/${id}`, json('PATCH', { title })),
  editSpeaker: (id, label, name, enroll = false) =>
    request(`/api/meetings/${id}/speakers/${label}`, json('PATCH', { name, enroll })),
  mergeSpeaker: (id, label, into) =>
    request(`/api/meetings/${id}/speakers/${label}/merge`, json('POST', { into })),

  speakers: () => request('/api/speakers'),
  enroll: (form) => request('/api/speakers', { method: 'POST', body: form }),
  identify: (form) => request('/api/speakers/identify', { method: 'POST', body: form }),
  renamePerson: (id, name) => request(`/api/speakers/${id}`, json('PATCH', { name })),
  deletePerson: (id) => request(`/api/speakers/${id}`, { method: 'DELETE' }),
}

export function hms(t) {
  t = Math.max(0, Math.round(t || 0))
  const h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), s = t % 60
  const mm = String(m).padStart(2, '0'), ss = String(s).padStart(2, '0')
  return h ? `${h}:${mm}:${ss}` : `${mm}:${ss}`
}

export function human(t) {
  t = Math.round(t || 0)
  if (t < 60) return `${t} s`
  const m = Math.floor(t / 60), s = t % 60
  if (m < 60) return s ? `${m} min ${s} s` : `${m} min`
  return `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, '0')}`
}

export function dateFr(ts) {
  return new Date(ts * 1000).toLocaleString('fr-FR', {
    day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit',
  })
}
