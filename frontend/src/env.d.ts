/// <reference types="vite/client" />

// 前端用到的打包時環境變數（範本見 frontend/.env.example）。值會寫進打包後的 JS，不可放機密
interface ImportMetaEnv {
  /** API 網址前綴（只到網域，不含 /api）；留白 = 同源 /api（見 src/api/client.ts 的 API_BASE_URL） */
  readonly VITE_API_BASE_URL?: string
  /** LINE LIFF 的 ID（src/liff/identity.ts） */
  readonly VITE_LIFF_ID?: string
  /** 開發時 LIFF 是否用假資料；設 'false' 改打後端（src/liff/api.ts） */
  readonly VITE_LIFF_MOCK?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
