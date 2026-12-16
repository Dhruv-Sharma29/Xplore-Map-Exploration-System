// Offline queue: fixes wait in IndexedDB until they reach the API, so a flaky network
// loses nothing. Each batch has a client batch_id, so retries are idempotent on the server.
import type { Fix, Mode } from './geo'

export type Batch = { batch_id: string; mode: Mode; points: { t: number; lat: number; lon: number; accuracy_m: number | null }[] }

const DB = 'xplore'
const STORE = 'batches'

function open(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB, 1)
    req.onupgradeneeded = () => req.result.createObjectStore(STORE, { keyPath: 'batch_id' })
    req.onsuccess = () => resolve(req.result)
    req.onerror = () => reject(req.error)
  })
}

async function tx<T>(mode: IDBTransactionMode, fn: (s: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  const db = await open()
  return new Promise((resolve, reject) => {
    const req = fn(db.transaction(STORE, mode).objectStore(STORE))
    req.onsuccess = () => resolve(req.result)
    req.onerror = () => reject(req.error)
  })
}

export const enqueue = (fixes: Fix[], mode: Mode) =>
  tx('readwrite', (s) =>
    s.put({
      batch_id: crypto.randomUUID(),
      mode,
      points: fixes.map((f) => ({ t: f.t, lat: f.lat, lon: f.lon, accuracy_m: f.acc })),
    } satisfies Batch),
  )
export const pending = () => tx<Batch[]>('readonly', (s) => s.getAll())
export const remove = (id: string) => tx('readwrite', (s) => s.delete(id))
