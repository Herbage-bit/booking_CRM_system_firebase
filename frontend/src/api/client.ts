/** 呼叫後端 API。錯誤一律轉成 ApiError，message 是後端給的中文訊息，可以直接顯示。 */

// 登入取得的 token（JWT）。存在 localStorage：重新整理、開新分頁都還是登入狀態，到期（約 8 小時）後要重新登入
const TOKEN_KEY = 'crm.token'

/**
 * API 的網址前綴（打包時由 VITE_API_BASE_URL 決定，只寫到網域，不含 /api，結尾的 / 會拿掉）。
 * - 留白（本機 Vite 代理、AWS 由 CloudFront 把 /api 轉給後端）：打同源的 /api/...
 * - 前端放 Firebase Hosting 時：設成 Cloudflare Tunnel 的 API 網址（例如 https://booking-api.example.com），
 *   跨網域呼叫，後端的 CORS_ORIGINS 要加上前端的網址。token 放在 Authorization header、不用 cookie，所以不需要 credentials。
 * LIFF（src/liff/api.ts）也用這個值。
 */
export const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/+$/, '')

export class ApiError extends Error {
  readonly status: number
  readonly code: number

  constructor(status: number, code: number, message: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY)
}

export function setToken(token: string): void {
  localStorage.setItem(TOKEN_KEY, token)
}

export function clearToken(): void {
  localStorage.removeItem(TOKEN_KEY)
}

// token 失效（過期、員工離職）時通知登入狀態，回到登入頁
type UnauthorizedListener = (message: string) => void
const unauthorizedListeners = new Set<UnauthorizedListener>()

export function onUnauthorized(listener: UnauthorizedListener): () => void {
  unauthorizedListeners.add(listener)
  return () => unauthorizedListeners.delete(listener)
}

const LOGIN_PATHS = ['/auth/login', '/auth/google']

type QueryValue = string | number | boolean | null | undefined | (string | number)[]

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT'
  query?: Record<string, QueryValue>
  body?: unknown
}

function buildUrl(path: string, query?: Record<string, QueryValue>): string {
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value === null || value === undefined) continue
    if (Array.isArray(value)) value.forEach((v) => params.append(key, String(v)))
    else params.append(key, String(value))
  }
  const qs = params.toString()
  return `${API_BASE_URL}/api${path}${qs ? `?${qs}` : ''}`
}

export async function api<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = {}
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`
  if (options.body !== undefined) headers['Content-Type'] = 'application/json'

  let response: Response
  try {
    response = await fetch(buildUrl(path, options.query), {
      method: options.method ?? 'GET',
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
    })
  } catch {
    throw new ApiError(0, 0, '無法連線到伺服器')
  }

  if (!response.ok) {
    let code = response.status
    let message = `請求失敗（${response.status}）`
    try {
      const data = await response.json()
      code = data.code ?? code
      message = data.message ?? message
    } catch {
      // 回應不是 JSON（例如代理找不到後端），用預設訊息
    }
    // 登入本身的 401 是「帳號或密碼錯誤」「沒有登入權限」，由登入頁顯示；其他 401 代表 token 失效
    if (response.status === 401 && !LOGIN_PATHS.includes(path)) {
      clearToken()
      unauthorizedListeners.forEach((listener) => listener(message))
    }
    throw new ApiError(response.status, code, message)
  }
  // 204（例如重設密碼）沒有內容
  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}

export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : '發生未知錯誤'
}
