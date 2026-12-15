/**
 * 客戶（LINE LIFF）頁面的設定：Vite 環境變數，打包時寫進程式（都不是機密）。範本見 frontend/.env.example。
 */

/**
 * 開發時預設用假資料（mock.ts）：不載入 LIFF SDK、不打後端，http://localhost:5173/liff.html 就能看畫面。
 * 設 VITE_LIFF_MOCK=false 改走 LIFF SDK + 真的後端（要從 LIFF 的 Endpoint URL 開啟，見 system_layout.md 5-7）。
 * 正式打包（import.meta.env.DEV = false）一律走 LIFF + 後端，不會帶著假資料上線。
 */
export const USE_MOCK: boolean = import.meta.env.DEV && import.meta.env.VITE_LIFF_MOCK !== 'false'

/** LINE Developers Console → LINE Login channel → LIFF 分頁的 LIFF ID（<channel ID>-<英數字>） */
export const LIFF_ID: string = import.meta.env.VITE_LIFF_ID ?? ''
