import { useEffect, useState } from 'react'
import Meetings from './pages/Meetings.jsx'
import NewMeeting from './pages/NewMeeting.jsx'
import People from './pages/People.jsx'
import MeetingView from './pages/MeetingView.jsx'

function useHashRoute() {
  const [hash, setHash] = useState(window.location.hash || '#/')
  useEffect(() => {
    const on = () => { setHash(window.location.hash || '#/'); window.scrollTo(0, 0) }
    window.addEventListener('hashchange', on)
    return () => window.removeEventListener('hashchange', on)
  }, [])
  return hash.replace(/^#/, '')
}

export const go = (path) => { window.location.hash = path }

const NAV = [
  { path: '/', label: 'Réunions' },
  { path: '/new', label: 'Nouvelle réunion' },
  { path: '/people', label: 'Participants' },
]

export default function App() {
  const route = useHashRoute()
  let page
  const m = route.match(/^\/m\/(\w+)/)
  if (m) page = <MeetingView id={m[1]} />
  else if (route.startsWith('/new')) page = <NewMeeting />
  else if (route.startsWith('/people')) page = <People />
  else page = <Meetings />

  const active = m ? '/' : NAV.find((n) => n.path !== '/' && route.startsWith(n.path))?.path || '/'

  return (
    <div className="app">
      <header className="topbar">
        <a className="brand" href="#/">
          <svg viewBox="0 0 32 32" width="26" height="26" aria-hidden="true">
            <rect width="32" height="32" rx="8" fill="var(--accent)" />
            <g fill="#fff"><rect x="7" y="13" width="3" height="6" rx="1.5" /><rect x="12" y="9" width="3" height="14" rx="1.5" />
              <rect x="17" y="6" width="3" height="20" rx="1.5" /><rect x="22" y="11" width="3" height="10" rx="1.5" /></g>
          </svg>
          MeetScribe
        </a>
        <nav>
          {NAV.map((n) => (
            <a key={n.path} href={`#${n.path}`} className={active === n.path ? 'active' : ''}>{n.label}</a>
          ))}
        </nav>
      </header>
      <main className="container">{page}</main>
    </div>
  )
}
