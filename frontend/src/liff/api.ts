/**
 * 客戶（LINE LIFF）呼叫的 API。與員工後台的 src/api/client.ts 分開：
 * - 員工帶的是登入取得的 JWT（localStorage），401 會導回員工登入頁；客戶帶的是 LINE 的 ID token，沒有登入頁。
 * - 開發模式預設用 mock.ts 的假資料（見 USE_MOCK）；LINE 登入只能在 LIFF 的 Endpoint URL（正式網址）完成。
 *
 * 後端 API（backend/app/routers/liff.py，以客戶的資料庫帳號連線；line_id 由後端驗證 ID token 取得，不由前端傳）：
 *   GET  /api/liff/me        → LiffProfile                 這個 LINE 綁了哪些客戶資料
 *   POST /api/liff/bind      ← BindInput → BindResult       usp_bind_client_line
 *   GET  /api/liff/bookings  → LiffBooking[]                vw_client_booking_check，只回還沒開始的，依時間排序
 */
import { API_BASE_URL, ApiError } from '../api/client'
import { getIdToken } from './identity'
import * as mock from './mock'

/** GET /api/liff/me：bound = false 時顯示綁定畫面 */
export interface LiffProfile {
  bound: boolean
  client_name: string | null
  /** 本人有資料的分院（同一個人在各分院各有一筆 client，綁同一個 LINE） */
  clinic_names: string[]
}

/** POST /api/liff/bind：對應 usp_bind_client_line 的 @phone、@client_name */
export interface BindInput {
  phone: string
  client_name: string
}

/** usp_bind_client_line 的 @bound_count：綁定後屬於這個 LINE 的客戶資料筆數 */
export interface BindResult {
  bound_count: number
}

/** GET /api/liff/bookings 的一列：取自 vw_client_booking_check（不回傳 line_id、client_id） */
export interface LiffBooking {
  booking_id: number
  client_name: string
  /** 時段所在的分院（要去哪裡上課） */
  clinic_name: string
  list_name: string
  employee_name: string
  started_at: string
  ended_at: string
}

/**
 * 開發時預設用假資料；設 VITE_LIFF_MOCK=false 改打真的後端。
 * 正式打包（import.meta.env.DEV = false）一律打後端，不會帶著假資料上線。
 */
export const USE_MOCK = import.meta.env.DEV && import.meta.env.VITE_LIFF_MOCK !== 'false'

async function liffFetch<T>(path: string, init: { method?: 'GET' | 'POST'; body?: unknown } = {}): Promise<T> {
  const headers: Record<string, string> = {}
  const idToken = await getIdToken()
  if (idToken) headers.Authorization = `Bearer ${idToken}`
  if (init.body !== undefined) headers['Content-Type'] = 'application/json'

  let response: Response
  try {
    response = await fetch(`${API_BASE_URL}/api/liff${path}`, {
      method: init.method ?? 'GET',
      headers,
      body: init.body === undefined ? undefined : JSON.stringify(init.body),
    })
  } catch {
    throw new ApiError(0, 0, '無法連線到伺服器，請稍後再試')
  }

  if (!response.ok) {
    let code = response.status
    let message = `請求失敗（${response.status}）`
    try {
      const data = await response.json()
      code = data.code ?? code
      message = data.message ?? message
    } catch {
      // 回應不是 JSON，用預設訊息
    }
    // 客戶沒有登入頁：401（ID token 過期）時重新開啟頁面，LIFF 會重新取得 token
    if (response.status === 401) message = '登入已過期，請關閉頁面後重新開啟'
    throw new ApiError(response.status, code, message)
  }
  return (await response.json()) as T
}

export function getProfile(): Promise<LiffProfile> {
  return USE_MOCK ? mock.getProfile() : liffFetch<LiffProfile>('/me')
}

export function bind(input: BindInput): Promise<BindResult> {
  return USE_MOCK ? mock.bind(input) : liffFetch<BindResult>('/bind', { method: 'POST', body: input })
}

export function getBookings(): Promise<LiffBooking[]> {
  return USE_MOCK ? mock.getBookings() : liffFetch<LiffBooking[]>('/bookings')
}

/**
 * 電話只留數字：客戶輸入 0912-345-678、0912 345 678 都送 0912345678。
 * usp_bind_client_line 是完全相同才比對得到，所以櫃台建檔時電話也要存純數字。
 */
export function normalizePhone(phone: string): string {
  return phone.replace(/\D/g, '')
}
