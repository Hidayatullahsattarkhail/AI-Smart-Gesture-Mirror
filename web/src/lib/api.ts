// Small REST client used by the companion (and the kiosk for the pairing code).

const TOKEN_KEY = 'mirror.companion.token'

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY)
}
export function setToken(token: string | null): void {
  if (token) localStorage.setItem(TOKEN_KEY, token)
  else localStorage.removeItem(TOKEN_KEY)
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message)
  }
}

type Unauthorized = () => void
let onUnauthorized: Unauthorized | null = null
export function setUnauthorizedHandler(fn: Unauthorized | null): void {
  onUnauthorized = fn
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json' }
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  const res = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) })
  if (res.status === 401) {
    setToken(null)
    onUnauthorized?.()
    throw new ApiError(401, 'Not paired')
  }
  if (!res.ok) {
    let message = res.statusText
    try {
      const data = (await res.json()) as { detail?: string; message?: string }
      message = data.detail || data.message || message
    } catch {
      /* ignore */
    }
    throw new ApiError(res.status, message)
  }
  if (res.status === 204) return undefined as T
  const text = await res.text()
  return (text ? JSON.parse(text) : undefined) as T
}

/** Accept both `[...]` and `{ key: [...] }` list shapes from the server. */
export function asList<T>(data: unknown, key: string): T[] {
  if (Array.isArray(data)) return data as T[]
  if (data && typeof data === 'object' && Array.isArray((data as Record<string, unknown>)[key])) {
    return (data as Record<string, T[]>)[key]
  }
  return []
}

export const api = {
  get: <T>(path: string) => request<T>('GET', path),
  post: <T>(path: string, body?: unknown) => request<T>('POST', path, body),
  put: <T>(path: string, body?: unknown) => request<T>('PUT', path, body),
  patch: <T>(path: string, body?: unknown) => request<T>('PATCH', path, body),
  del: <T>(path: string) => request<T>('DELETE', path),
}

/** Fetch an image (e.g. the camera snapshot) with the bearer token and return an object URL. */
export async function fetchImageUrl(path: string): Promise<{ status: number; url: string | null }> {
  const headers: Record<string, string> = {}
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`
  try {
    const res = await fetch(path, { headers, cache: 'no-store' })
    if (res.status === 401) {
      setToken(null)
      onUnauthorized?.()
      return { status: 401, url: null }
    }
    if (!res.ok) return { status: res.status, url: null }
    const blob = await res.blob()
    return { status: 200, url: URL.createObjectURL(blob) }
  } catch {
    return { status: 0, url: null }
  }
}
