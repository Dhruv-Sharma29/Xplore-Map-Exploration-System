import type { Batch } from './queue'

export const API = import.meta.env.VITE_API_URL ?? 'http://localhost:8000'
const TOKEN = 'xplore-token'

export const token = () => localStorage.getItem(TOKEN)
export const logout = () => localStorage.removeItem(TOKEN)

async function call(path: string, init: RequestInit = {}) {
  const t = token()
  const headers = new Headers(init.headers)
  if (t) headers.set('Authorization', `Bearer ${t}`)
  const r = await fetch(API + path, { ...init, headers })
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`)
  return r.status === 204 ? null : r.json()
}

export async function login(email: string, password: string, register: boolean) {
  if (register)
    await call('/auth/register', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password }),
    })
  const body = new URLSearchParams({ username: email, password })
  const r = await call('/auth/jwt/login', { method: 'POST', body })
  localStorage.setItem(TOKEN, r.access_token)
}

export const postBatch = (b: Batch) =>
  call('/batches', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(b) })
export const myCells = (): Promise<string[]> => call('/me/cells')
export const myQuests = (): Promise<{ quest: string; state: Record<string, unknown>; completed_at: string | null }[]> =>
  call('/me/quests')
export const exportData = () => call('/me/export')
export const deleteAccount = () => call('/me', { method: 'DELETE' })
