/**
 * 客戶的身分：LIFF SDK 取得的 LINE ID token，後端驗證後才知道是哪個 line_id（backend/app/line_auth.py）。
 *
 * - main.tsx 啟動時呼叫 startLiff()（假資料模式不呼叫，getIdToken 回傳 null）。
 * - 在 LINE 裡開啟時已經登入；在 LINE 以外的瀏覽器開啟時，先導到 LINE 登入，登入完回到這一頁。
 * - ID token 約 1 小時過期：外部瀏覽器重新登入；LINE 裡無法重新登入，照樣送出，後端回 401 時畫面提示重新開啟。
 * 前端不送 line_id 本身：line_id 只能由後端驗證 token 取得，前端送的值都可以被竄改。
 */
import liff from '@line/liff'

let ready: Promise<void> | null = null

/** 導向 LINE 登入：頁面會離開，回傳的 Promise 不會結束（後續的請求就不會送出） */
function redirectToLogin(): Promise<never> {
  liff.login({ redirectUri: window.location.href })
  return new Promise<never>(() => {})
}

async function init(): Promise<void> {
  const liffId = import.meta.env.VITE_LIFF_ID
  if (!liffId) throw new Error('尚未設定 LIFF ID，請洽管理員')
  try {
    await liff.init({ liffId })
  } catch {
    throw new Error('LINE 初始化失敗，請關閉頁面後重新開啟')
  }
  if (!liff.isLoggedIn()) await redirectToLogin()
}

/** 初始化 LIFF（只做一次）。失敗時，之後的 API 請求會以同一個錯誤失敗，由畫面顯示 */
export function startLiff(): Promise<void> {
  ready ??= init()
  return ready
}

export async function getIdToken(): Promise<string | null> {
  if (ready === null) return null
  await ready
  const decoded = liff.getDecodedIDToken()
  if (decoded?.exp !== undefined && decoded.exp * 1000 <= Date.now() && !liff.isInClient()) {
    liff.logout()
    await redirectToLogin()
  }
  return liff.getIDToken()
}
