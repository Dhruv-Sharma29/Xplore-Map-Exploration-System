import { cellToLatLng } from 'h3-js'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import * as api from './api'
import { explorationPct, loadContent, type Content } from './content'
import { cellsGeoJSON, fogGeoJSON } from './fog'
import { acceptedFixes, detectCheckins, exploreCells, naiveCells, type Fix, type Mode } from './geo'
import { parseGpx } from './gpx'
import MapView, { type Layers } from './MapView'
import { enqueue, pending, remove } from './queue'
import './app.css'

type Sample = { file: string; label: string; mode: Mode }
const SPEEDS = [30, 60, 120, 300]
const FLUSH_MS = 30_000

export default function App() {
  const [content, setContent] = useState<Content | null>(null)
  useEffect(() => void loadContent().then(setContent), [])
  if (!content) return <div className="loading">Loading Dehradun…</div>
  return <Explorer content={content} />
}

function Explorer({ content }: { content: Content }) {
  const [tab, setTab] = useState<'replay' | 'walk'>('replay')
  const [mode, setMode] = useState<Mode>('walk')
  const [focus, setFocus] = useState<[number, number] | null>(null)

  // ---- replay ----
  const [samples, setSamples] = useState<Sample[]>([])
  const [trace, setTrace] = useState<Fix[]>([])
  const [clock, setClock] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [speed, setSpeed] = useState(60)
  const [compare, setCompare] = useState(false)
  const [error, setError] = useState('')

  const loadTrace = useCallback((text: string, m: Mode) => {
    try {
      const fixes = parseGpx(text)
      if (!fixes.length) throw new Error('No timed track points in this file')
      setTrace(fixes)
      setMode(m)
      setClock(fixes[0].t)
      setPlaying(true)
      setFocus([fixes[0].lon, fixes[0].lat])
      setError('')
    } catch (e) {
      setError(String((e as Error).message))
    }
  }, [])

  const loadSample = useCallback(
    (s: Sample) => fetch(`/samples/${s.file}`).then((r) => r.text()).then((t) => loadTrace(t, s.mode)),
    [loadTrace],
  )

  useEffect(() => {
    fetch('/samples/index.json').then((r) => r.json()).then(setSamples)
  }, [])

  useEffect(() => {
    if (!playing || !trace.length) return
    const end = trace[trace.length - 1].t
    let last = performance.now()
    const id = setInterval(() => {
      const now = performance.now()
      setClock((c) => {
        const next = c + ((now - last) / 1000) * speed
        if (next >= end) setPlaying(false)
        return Math.min(next, end)
      })
      last = now
    }, 150)
    return () => clearInterval(id)
  }, [playing, speed, trace])

  // ---- live walk ----
  const [live, setLive] = useState<Fix[]>([])
  const [walking, setWalking] = useState(false)
  const [gpsInfo, setGpsInfo] = useState('')
  const [wakeLock, setWakeLock] = useState<'off' | 'on' | 'unsupported'>('off')
  const [queued, setQueued] = useState(0)
  const [serverCells, setServerCells] = useState<string[]>([])
  const [questDone, setQuestDone] = useState<Record<string, boolean>>({})
  const [loggedIn, setLoggedIn] = useState(!!api.token())
  const sentUpTo = useRef(0)
  const lock = useRef<WakeLockSentinel | null>(null)

  useEffect(() => {
    if (!walking || !('geolocation' in navigator)) return
    const id = navigator.geolocation.watchPosition(
      (p) => {
        setLive((l) => [...l, { t: p.timestamp / 1000, lat: p.coords.latitude, lon: p.coords.longitude, acc: p.coords.accuracy }])
        setGpsInfo(`±${Math.round(p.coords.accuracy)} m`)
      },
      (e) => setGpsInfo(e.message),
      { enableHighAccuracy: true, maximumAge: 0 },
    )
    const acquire = async () => {
      if (!('wakeLock' in navigator)) return setWakeLock('unsupported')
      try {
        lock.current = await navigator.wakeLock.request('screen')
        setWakeLock('on')
        lock.current.addEventListener('release', () => setWakeLock('off'))
      } catch {
        setWakeLock('off')
      }
    }
    void acquire()
    const onVisible = () => document.visibilityState === 'visible' && void acquire()
    document.addEventListener('visibilitychange', onVisible)
    return () => {
      navigator.geolocation.clearWatch(id)
      document.removeEventListener('visibilitychange', onVisible)
      void lock.current?.release()
    }
  }, [walking])

  const flush = useCallback(async () => {
    const fresh = live.filter((f) => f.t > sentUpTo.current)
    if (fresh.length) {
      await enqueue(fresh, mode)
      sentUpTo.current = fresh[fresh.length - 1].t
    }
    const batches = await pending()
    setQueued(batches.length)
    if (!api.token()) return
    for (const b of batches) {
      try {
        await api.postBatch(b)
        await remove(b.batch_id)
      } catch {
        break // offline or API down: keep it queued, retry next time
      }
    }
    setQueued((await pending()).length)
    setServerCells(await api.myCells().catch(() => serverCells))
    api.myQuests().then((qs) => setQuestDone(Object.fromEntries(qs.map((q) => [q.quest, !!q.completed_at])))).catch(() => {})
  }, [live, mode, serverCells])

  useEffect(() => {
    if (!walking) return
    const id = setInterval(() => void flush(), FLUSH_MS)
    return () => clearInterval(id)
  }, [walking, flush])

  useEffect(() => {
    if (loggedIn) {
      api.myCells().then(setServerCells).catch(() => setLoggedIn(false))
      api.myQuests().then((qs) => setQuestDone(Object.fromEntries(qs.map((q) => [q.quest, !!q.completed_at])))).catch(() => {})
    }
    void pending().then((b) => setQueued(b.length))
  }, [loggedIn])

  // ---- pipeline (same filters as the server) ----
  const raw = tab === 'replay' ? trace.filter((f) => f.t <= clock) : live
  const { max_accuracy_m: maxAcc, smooth_window: sw } = content.pipeline
  const accepted = useMemo(() => acceptedFixes(raw, mode, maxAcc, sw), [raw, mode, maxAcc, sw])
  const cells = useMemo(() => {
    const c = exploreCells(accepted)
    if (tab === 'walk') serverCells.forEach((x) => c.add(x))
    return c
  }, [accepted, tab, serverCells])
  const naive = useMemo(() => (compare && tab === 'replay' ? naiveCells(raw) : null), [compare, tab, raw])
  const visited = useMemo(
    () => new Set(content.zones.filter((z) => detectCheckins(accepted, z.checkin_area).length).map((z) => z.slug)),
    [accepted, content.zones],
  )
  const okT = useMemo(() => new Set(accepted.map((f) => f.t)), [accepted])
  const pct = explorationPct(cells, content)
  const zoneRows = content.zones
    .map((z) => ({ z, cov: z.cells.filter((c) => cells.has(c)).length / z.cells.length }))
    .sort((a, b) => Number(visited.has(b.z.slug)) - Number(visited.has(a.z.slug)) || b.cov - a.cov || a.z.name.localeCompare(b.z.name))

  const last = raw[raw.length - 1]
  const layers: Layers = useMemo(
    () => ({
      fog: fogGeoJSON(cells),
      naive: naive ? cellsGeoJSON(naive) : null,
      track: accepted.length > 1 ? { type: 'Feature', properties: {}, geometry: { type: 'LineString', coordinates: accepted.map((f) => [f.lon, f.lat]) } } : null,
      raw: { type: 'FeatureCollection', features: raw.map((f) => ({ type: 'Feature', properties: { ok: okT.has(f.t) }, geometry: { type: 'Point', coordinates: [f.lon, f.lat] } })) },
      here: last ? [last.lon, last.lat] : null,
    }),
    [cells, naive, accepted, raw, okT, last],
  )

  return (
    <div className="app">
      <MapView zones={content.zones} data={layers} focus={focus} />
      <aside className="panel">
        <header>
          <h1>Xplore</h1>
          <p className="tag">Lift the fog over Dehradun, one block at a time.</p>
        </header>

        <div className="tabs" role="tablist">
          {(['replay', 'walk'] as const).map((t) => (
            <button key={t} role="tab" aria-selected={tab === t} className={tab === t ? 'on' : ''} onClick={() => setTab(t)}>
              {t === 'replay' ? 'Replay a walk' : 'Walk live'}
            </button>
          ))}
        </div>

        <section className="stats" aria-live="polite">
          <div>
            <strong data-testid="pct">{pct.toFixed(2)}%</strong>
            <span>of the study area explored</span>
          </div>
          <div>
            <strong data-testid="cells">{cells.size}</strong>
            <span>blocks (H3 cells)</span>
          </div>
          <div>
            <strong data-testid="visited">{visited.size}</strong>
            <span>zones visited</span>
          </div>
        </section>

        {tab === 'replay' ? (
          <section>
            <label className="field">
              <span>Sample walk</span>
              <select data-testid="sample" defaultValue="" onChange={(e) => samples[Number(e.target.value)] && void loadSample(samples[Number(e.target.value)])}>
                <option value="" disabled>Choose a sample…</option>
                {samples.map((s, i) => (
                  <option key={s.file} value={i}>{s.label}</option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>…or your own GPX</span>
              <input type="file" accept=".gpx,application/gpx+xml" onChange={(e) => e.target.files?.[0]?.text().then((t) => loadTrace(t, mode))} />
            </label>
            {error && <p className="error" role="alert">{error}</p>}
            {trace.length > 0 && (
              <div className="controls">
                <button onClick={() => (clock >= trace[trace.length - 1].t ? (setClock(trace[0].t), setPlaying(true)) : setPlaying((p) => !p))}>
                  {playing ? 'Pause' : clock >= trace[trace.length - 1].t ? 'Replay' : 'Play'}
                </button>
                <select aria-label="Playback speed" value={speed} onChange={(e) => setSpeed(Number(e.target.value))}>
                  {SPEEDS.map((s) => (
                    <option key={s} value={s}>{s}×</option>
                  ))}
                </select>
                <progress value={clock - trace[0].t} max={trace[trace.length - 1].t - trace[0].t} />
              </div>
            )}
            <label className="check">
              <input type="checkbox" checked={compare} onChange={(e) => setCompare(e.target.checked)} />
              Compare with the naive pipeline (red dashes)
            </label>
            <p className="hint">
              Blue dots are fixes the filters kept; red dots were rejected (bad accuracy or an impossible jump).
              {raw.length > 0 && ` ${accepted.length} of ${raw.length} kept.`} Samples are <b>synthetic</b>: real OSM
              routes with simulated GPS noise.
            </p>
          </section>
        ) : (
          <section>
            <div className="seg" role="radiogroup" aria-label="Travel mode">
              {(['walk', 'ride'] as const).map((m) => (
                <button key={m} role="radio" aria-checked={mode === m} className={mode === m ? 'on' : ''} onClick={() => setMode(m)}>
                  {m === 'walk' ? 'On foot' : 'Two-wheeler'}
                </button>
              ))}
            </div>
            <button className="primary" onClick={() => (walking ? (setWalking(false), void flush()) : setWalking(true))}>
              {walking ? 'Stop walk' : 'Start walk'}
            </button>
            <p className="hint">
              GPS {'geolocation' in navigator ? gpsInfo || 'idle' : 'not available in this browser'} · screen lock {wakeLock === 'on' ? 'held' : wakeLock === 'unsupported' ? 'not supported' : 'off'} ·{' '}
              {queued} batch{queued === 1 ? '' : 'es'} queued. Keep the screen on: browsers stop sending location when it locks.
            </p>
            <Account loggedIn={loggedIn} onChange={setLoggedIn} />
          </section>
        )}

        <section>
          <h2>Zones</h2>
          <ul className="zones">
            {zoneRows.map(({ z, cov }) => (
              <li key={z.slug}>
                <button onClick={() => setFocus(centroid(z.cells))}>
                  <span className="name">
                    {visited.has(z.slug) && <span aria-label="visited">✓ </span>}
                    {z.name}
                  </span>
                  <span className="bar"><i style={{ width: `${100 * cov}%` }} /></span>
                  <span className="cov">{Math.round(100 * cov)}%</span>
                </button>
              </li>
            ))}
          </ul>
        </section>
        <section>
          <h2>Quests</h2>
          <p className="hint">{loggedIn ? 'Progress from your synced walks.' : 'Sign in under “Walk live” to track quests; the server checks them.'}</p>
          <ul className="quests">
            {content.quests.map((q) => (
              <li key={q.id} className={questDone[q.id] ? 'done' : ''}>
                <strong>{questDone[q.id] ? '🏅 ' : ''}{q.title}</strong>
                <span>{q.description}</span>
              </li>
            ))}
          </ul>
        </section>
        <footer>Zones and map data © OpenStreetMap contributors (ODbL).</footer>
      </aside>
    </div>
  )
}

function Account({ loggedIn, onChange }: { loggedIn: boolean; onChange: (v: boolean) => void }) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [msg, setMsg] = useState('')
  const submit = async (register: boolean) => {
    try {
      await api.login(email, password, register)
      onChange(true)
      setMsg('')
    } catch (e) {
      setMsg(`Could not reach the account server (${(e as Error).message}). Your walk is still saved on this device.`)
    }
  }
  if (loggedIn)
    return (
      <div className="account">
        <p className="hint">Signed in. Explored blocks sync to your account; raw GPS is deleted from the server after 7 days.</p>
        <button onClick={() => api.exportData().then((d) => download(d))}>Export my data</button>
        <button onClick={() => (api.logout(), onChange(false))}>Sign out</button>
        <button className="danger" onClick={() => confirm('Delete your account and all its data? This cannot be undone.') && api.deleteAccount().then(() => (api.logout(), onChange(false)))}>
          Delete account
        </button>
      </div>
    )
  return (
    <form className="account" onSubmit={(e) => (e.preventDefault(), void submit(false))}>
      <p className="hint">Optional: sign in to sync progress across devices.</p>
      <input type="email" required placeholder="Email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} />
      <input type="password" required minLength={8} placeholder="Password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
      <div className="row">
        <button type="submit">Sign in</button>
        <button type="button" onClick={() => void submit(true)}>Create account</button>
      </div>
      {msg && <p className="error" role="alert">{msg}</p>}
    </form>
  )
}

function centroid(cells: string[]): [number, number] {
  const pts = cells.map((c) => cellToLatLng(c))
  return [pts.reduce((s, p) => s + p[1], 0) / pts.length, pts.reduce((s, p) => s + p[0], 0) / pts.length]
}

function download(data: unknown) {
  const a = document.createElement('a')
  a.href = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }))
  a.download = 'xplore-export.json'
  a.click()
}
