/**
 * LINE 登入（LIFF SDK）與 ID token。後端以 ID token 向 LINE 驗證後取得 line_id；
 * 前端不送 line_id 本身：line_id 只能由後端驗證 token 取得，前端送的值都可以被竄改。
 *
 * - 在 LINE App 裡開啟（https://liff.line.me/<LIFF ID>、聊天室或圖文選單的連結）：liff.init 會自動登入。
 * - 在一般瀏覽器開啟：withLoginOnExternalBrowser 讓 liff.init 自動導到 LINE 登入頁，登入後回到這頁再 init 一次。
 * - LINE 只接受 LIFF 的 Endpoint URL（LINE Developers Console 設定，必須是 HTTPS）底下的頁面，
 *   本機 http://localhost 不能登入；本機測試方式見 system_layout.md 5-7。
 * - 開發模式的假資料（USE_MOCK）不載入 SDK：SDK 以動態 import 載入，假資料模式不會下載。
 */
import { ApiError } from '../api/client'
import { LIFF_ID, USE_MOCK } from './env'

type Liff = (typeof import('@line/liff'))['default']

// 整個頁面只 init 一次；失敗時清掉，讓「重新載入」可以再試
let ready: Promise<Liff> | null = null

/** 已導到 LINE 登入頁：畫面維持載入中，不要顯示錯誤 */
const leavingPage = () => new Promise<never>(() => {})

function initLiff(): Promise<Liff> {
  ready ??= (async () => {
    if (!LIFF_ID) throw new ApiError(0, 0, '尚未設定 LIFF ID（VITE_LIFF_ID），請聯絡診所')
    const { default: liff } = await import('@line/liff')
    try {
      await liff.init({ liffId: LIFF_ID, withLoginOnExternalBrowser: true })
    } catch (error) {
      console.error('liff.init 失敗', error)
      const detail = error instanceof Error ? `（${error.message}）` : ''
      throw new ApiError(0, 0, `無法啟動 LINE 登入，請從 LINE 重新開啟頁面${detail}`)
    }
    if (!liff.isLoggedIn()) {
      liff.login()
      return leavingPage()
    }
    return liff
  })().catch((error: unknown) => {
    ready = null
    throw error
  })
  return ready
}

/** 開始初始化、不等結果：main.tsx 在 render 前呼叫，讓 LIFF 儘早處理網址上的登入參數。錯誤在取 token 時再顯示 */
export function startLiff(): void {
  if (!USE_MOCK) initLiff().catch(() => {})
}

/** 呼叫後端時帶的 ID token；假資料模式回傳 null */
export async function getIdToken(): Promise<string | null> {
  if (USE_MOCK) return null
  const liff = await initLiff()
  const token = liff.getIDToken()
  if (!token) throw new ApiError(401, 401, '無法取得 LINE 登入資訊，請關閉頁面後重新開啟')

  // ID token 有到期時間（exp，秒）。一般瀏覽器會沿用存著的 token，過期就重新登入一次；
  // LINE App 裡每次開啟都會拿到新的，過期時後端回 401，畫面請客戶重新開啟
  const exp = liff.getDecodedIDToken()?.exp
  if (exp !== undefined && exp * 1000 < Date.now() + 30_000 && !liff.isInClient()) {
    liff.logout()
    liff.login()
    return leavingPage()
  }
  return token
}
