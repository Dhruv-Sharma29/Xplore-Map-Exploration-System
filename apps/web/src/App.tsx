import { cellToLatLng } from 'h3-js'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import * as api from './api'
import { explorationPct, loadContent, type Content, type Rule } from './content'
import { cellsGeoJSON, fogGeoJSON } from './fog'
import { acceptedFixes, bearing, compassPoint, detectCheckins, exploreCells, haversine, naiveCells, type Fix, type Mode } from './geo'
import { parseGpx } from './gpx'
import MapView, { type Layers } from './MapView'
import { enqueue, pending, remove } from './queue'
import './app.css'

type Sample = { file: string; label: string; mode: Mode }
const SPEEDS = [30, 60, 120, 300]
const FLUSH_MS = 30_000
// Ranks are earned from explored blocks (H3 cells). Dehradun is home to the Survey of India.
const RANKS: [number, string][] = [[0, 'Newcomer'], [10, 'Wanderer'], [50, 'Explorer'], [150, 'Pathfinder'], [400, 'Surveyor'], [1000, 'Cartographer']]
const TOAST_MS = 3500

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

  const coverage = useMemo(
    () => Object.fromEntries(content.zones.map((z) => [z.slug, z.cells.filter((c) => cells.has(c)).length / z.cells.length])),
    [cells, content.zones],
  )
  const names = useMemo(() => Object.fromEntries(content.zones.map((z) => [z.slug, z.name])), [content.zones])
  const centres = useMemo(() => Object.fromEntries(content.zones.map((z) => [z.slug, centroid(z.cells)])), [content.zones])
  const km = useMemo(() => accepted.reduce((s, f, i) => (i ? s + haversine(accepted[i - 1], f) : 0), 0) / 1000, [accepted])

  // Compass: the nearest place you haven't found yet, from where you are now.
  const here = accepted[accepted.length - 1]
  const target = useMemo(() => {
    if (!here) return null
    let best: { slug: string; d: number } | null = null
    for (const z of content.zones) {
      if (visited.has(z.slug)) continue
      const [lon, lat] = centres[z.slug]
      const d = haversine(here, { lat, lon })
      if (!best || d < best.d) best = { slug: z.slug, d }
    }
    if (!best) return null
    const [lon, lat] = centres[best.slug]
    return { ...best, deg: bearing(here, { lat, lon }) }
  }, [here, visited, centres, content.zones])

  const rankIdx = RANKS.findLastIndex(([at]) => cells.size >= at)
  const [rankAt, rankName] = RANKS[rankIdx]
  const next = RANKS[rankIdx + 1]

  // One celebratory moment: a toast when a place is discovered or a rank is reached.
  const [toast, setToast] = useState<{ key: number; title: string; name: string } | null>(null)
  const seen = useRef({ zones: new Set<string>(), rank: 0 })
  useEffect(() => {
    const fresh = [...visited].filter((s) => !seen.current.zones.has(s))
    const rankedUp = rankIdx > seen.current.rank
    seen.current = { zones: visited, rank: rankIdx }
    if (fresh.length) {
      const name = content.zones.find((z) => z.slug === fresh[fresh.length - 1])?.name ?? ''
      setToast({
        key: Date.now(),
        title: `Place discovered, ${visited.size} of ${content.zones.length}`,
        name: fresh.length > 1 ? `${name} and ${fresh.length - 1} more` : name,
      })
    } else if (rankedUp) setToast({ key: Date.now(), title: 'New rank', name: rankName })
  }, [visited, rankIdx, rankName, content.zones])
  useEffect(() => {
    if (!toast) return
    const id = setTimeout(() => setToast(null), TOAST_MS)
    return () => clearTimeout(id)
  }, [toast])

  const last = raw[raw.length - 1]
  const layers: Layers = useMemo(
    () => ({
      fog: fogGeoJSON(cells),
      zones: {
        type: 'FeatureCollection',
        features: content.zones.map((z) => ({ type: 'Feature', properties: { visited: visited.has(z.slug) }, geometry: z.geometry as GeoJSON.Geometry })),
      },
      markers: {
        type: 'FeatureCollection',
        features: content.zones.map((z) => ({
          type: 'Feature',
          properties: { name: z.name, visited: visited.has(z.slug) },
          geometry: { type: 'Point', coordinates: centres[z.slug] },
        })),
      },
      naive: naive ? cellsGeoJSON(naive) : null,
      track: accepted.length > 1 ? { type: 'Feature', properties: {}, geometry: { type: 'LineString', coordinates: accepted.map((f) => [f.lon, f.lat]) } } : null,
      raw: { type: 'FeatureCollection', features: raw.map((f) => ({ type: 'Feature', properties: { ok: okT.has(f.t) }, geometry: { type: 'Point', coordinates: [f.lon, f.lat] } })) },
      here: last ? [last.lon, last.lat] : null,
    }),
    [cells, naive, accepted, raw, okT, last, visited, content.zones, centres],
  )

  const walkStatus = !('geolocation' in navigator) ? 'not available in this browser' : !walking ? 'idle' : gpsInfo || 'waiting for a fix'
  return (
    <div className="app">
      <MapView data={layers} focus={focus} />
      <div className="toasts" aria-live="polite">
        {toast && (
          <div key={toast.key} className="toast">
            <span className="toast-title">{toast.title}</span>
            <strong>{toast.name}</strong>
          </div>
        )}
      </div>
      <aside className="panel">
        <header className="hud">
          <div className="brand">
            <h1>Xplore</h1>
            <span>Dehradun</span>
          </div>
          <div className="rank">
            <div className="rank-row">
              <strong className="rank-name">{rankName}</strong>
              <span className="rank-next">{next ? `${next[0] - cells.size} blocks to ${next[1]}` : 'Highest rank'}</span>
            </div>
            <div
              className="xp"
              role="progressbar"
              aria-label={next ? `Progress to ${next[1]}` : 'Highest rank reached'}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={next ? Math.round((100 * (cells.size - rankAt)) / (next[0] - rankAt)) : 100}
            >
              <i style={{ width: `${next ? (100 * (cells.size - rankAt)) / (next[0] - rankAt) : 100}%` }} />
            </div>
            <p className="uncovered">
              <span data-testid="pct">{pct.toFixed(2)}%</span> of the Dehradun map uncovered
            </p>
          </div>
          <div className="stats">
            <div>
              <strong data-testid="cells">{cells.size}</strong>
              <span>blocks cleared</span>
            </div>
            <div>
              <strong data-testid="km">{km.toFixed(1)}</strong>
              <span>km walked</span>
            </div>
            <div>
              <strong>
                <span data-testid="visited">{visited.size}</span>
                <small>/{content.zones.length}</small>
              </strong>
              <span>places found</span>
            </div>
          </div>
        </header>

        <Compass target={target && { name: names[target.slug], d: target.d, deg: target.deg }} done={visited.size === content.zones.length} />

        <div className="seg" role="group" aria-label="Play mode">
          {(['replay', 'walk'] as const).map((t) => (
            <button key={t} aria-pressed={tab === t} onClick={() => setTab(t)}>
              {t === 'replay' ? 'Replay a walk' : 'Walk live'}
            </button>
          ))}
        </div>

        {tab === 'replay' ? (
          <section className="mission">
            <label className="field">
              <span>Sample walk</span>
              <select data-testid="sample" defaultValue="" onChange={(e) => samples[Number(e.target.value)] && void loadSample(samples[Number(e.target.value)])}>
                <option value="" disabled>Choose a walk to replay</option>
                {samples.map((s, i) => (
                  <option key={s.file} value={i}>{s.label}</option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>Or load your own GPX file</span>
              <input type="file" accept=".gpx,application/gpx+xml" onChange={(e) => e.target.files?.[0]?.text().then((t) => loadTrace(t, mode))} />
            </label>
            {error && <p className="error" role="alert">{error}</p>}
            {trace.length > 0 && (
              <div className="controls">
                <button className="play" onClick={() => (clock >= trace[trace.length - 1].t ? (setClock(trace[0].t), setPlaying(true)) : setPlaying((p) => !p))}>
                  {playing ? 'Pause' : clock >= trace[trace.length - 1].t ? 'Replay' : 'Play'}
                </button>
                <select aria-label="Playback speed" value={speed} onChange={(e) => setSpeed(Number(e.target.value))}>
                  {SPEEDS.map((s) => (
                    <option key={s} value={s}>{s}×</option>
                  ))}
                </select>
                <progress aria-label="Replay progress" value={clock - trace[0].t} max={trace[trace.length - 1].t - trace[0].t} />
              </div>
            )}
            <label className="check">
              <input type="checkbox" checked={compare} onChange={(e) => setCompare(e.target.checked)} />
              Show what an unfiltered tracker would reveal (red dashes)
            </label>
            <p className="hint">
              Blue dots are GPS fixes the filters kept; red dots were rejected for poor accuracy or an impossible jump.
              {raw.length > 0 && ` ${accepted.length} of ${raw.length} kept.`} Sample walks are <b>synthetic</b>: real
              OpenStreetMap routes with simulated GPS noise.
            </p>
          </section>
        ) : (
          <section className="mission">
            <div className="seg" role="group" aria-label="Travel mode">
              {(['walk', 'ride'] as const).map((m) => (
                <button key={m} aria-pressed={mode === m} onClick={() => setMode(m)}>
                  {m === 'walk' ? 'On foot' : 'Two-wheeler'}
                </button>
              ))}
            </div>
            <button className="primary" aria-pressed={walking} onClick={() => (walking ? (setWalking(false), void flush()) : setWalking(true))}>
              {walking ? 'Stop walk' : 'Start walk'}
            </button>
            <ul className="status">
              <li>GPS {walkStatus}</li>
              <li>Screen lock {wakeLock === 'on' ? 'held' : wakeLock === 'unsupported' ? 'not supported' : 'off'}</li>
              <li>{queued} batch{queued === 1 ? '' : 'es'} queued</li>
            </ul>
            <p className="hint">Keep the screen on while you walk: browsers stop sending location when it locks.</p>
            <Account loggedIn={loggedIn} onChange={setLoggedIn} />
          </section>
        )}

        <section>
          <h2>
            Places <span className="count">{visited.size} of {content.zones.length} found</span>
          </h2>
          <ul className="zones">
            {zoneRows.map(({ z, cov }) => (
              <li key={z.slug} className={visited.has(z.slug) ? 'found' : ''}>
                <button onClick={() => setFocus(centroid(z.cells))}>
                  <span className="pin" aria-hidden="true" />
                  <span className="name">
                    {z.name}
                    {visited.has(z.slug) && <span className="sr-only"> (found)</span>}
                  </span>
                  <span className="bar" aria-hidden="true"><i style={{ width: `${100 * cov}%` }} /></span>
                  <span className="cov">{Math.round(100 * cov)}%</span>
                </button>
              </li>
            ))}
          </ul>
        </section>
        <section>
          <h2>
            Quests <span className="count">{Object.values(questDone).filter(Boolean).length} of {content.quests.length} complete</span>
          </h2>
          <p className="hint">{loggedIn ? 'Progress from your synced walks.' : 'Ticks show places reached on this walk. Quests are completed by the server, so sign in under Walk live to earn them.'}</p>
          <ul className="quests">
            {content.quests.map((q) => (
              <li key={q.id} className={questDone[q.id] ? 'done' : ''}>
                <strong>
                  {q.title}
                  {questDone[q.id] && <span className="sr-only"> (complete)</span>}
                </strong>
                <span>{q.description}</span>
                <ul className="objectives">
                  {q.rules.flatMap((r, i) => objectives(r).map((o, j) => ({ ...o, key: `${i}-${j}` }))).map((o) => {
                    const met = o.cover === undefined ? visited.has(o.zone) : coverage[o.zone] >= o.cover
                    return (
                      <li key={o.key} className={met ? 'met' : ''}>
                        {names[o.zone]}
                        {o.cover !== undefined && ` ${Math.round(100 * coverage[o.zone])}% of ${Math.round(100 * o.cover)}%`}
                        {o.note && ` (${o.note})`}
                        {met && <span className="sr-only"> (done on this walk)</span>}
                      </li>
                    )
                  })}
                </ul>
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
      <input type="email" required placeholder="Email" aria-label="Email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} />
      <input type="password" required minLength={8} placeholder="Password" aria-label="Password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
      <div className="row">
        <button type="submit">Sign in</button>
        <button type="button" onClick={() => void submit(true)}>Create account</button>
      </div>
      {msg && <p className="error" role="alert">{msg}</p>}
    </form>
  )
}

function Compass({ target, done }: { target: { name: string; d: number; deg: number } | null; done: boolean }) {
  if (done) return <p className="compass">Every place on the map is found.</p>
  if (!target) return <p className="compass">Start a walk or replay one, and the compass points to the nearest place you haven’t found.</p>
  const dist = target.d < 1000 ? `${Math.round(target.d / 10) * 10} m` : `${(target.d / 1000).toFixed(1)} km`
  return (
    <div className="compass">
      <span className="needle" aria-hidden="true" style={{ rotate: `${target.deg}deg` }} />
      <div>
        <span className="compass-label">Nearest unexplored place</span>
        <strong>{target.name}</strong>
        <span className="compass-label">
          {dist} to the {compassPoint(target.deg)}
        </span>
      </div>
    </div>
  )
}

/** What a quest rule asks for, one line per place. */
function objectives(r: Rule): { zone: string; cover?: number; note?: string }[] {
  const mins = (s?: number) => (s && s > 60 ? `stay ${Math.round(s / 60)} min` : undefined)
  if (r.type === 'sequence') return r.zones.map((zone, i) => ({ zone, note: i ? `then, within ${Math.round(r.within_s / 60)} min` : 'first' }))
  if (r.type === 'zone_coverage') return [{ zone: r.zone, cover: r.min }]
  if (r.type === 'time_window') return [{ zone: r.zone, note: `${r.start}–${r.end}` }]
  return [{ zone: r.zone, note: mins(r.dwell_s) }]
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
