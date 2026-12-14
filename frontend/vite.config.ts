import { resolve } from 'node:path'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  build: {
    // 兩個入口各自打包：員工後台（index.html）與客戶 LINE LIFF（liff.html），客戶只下載自己那包。
    // 開發時直接開 http://localhost:5173/liff.html
    rolldownOptions: {
      input: {
        main: resolve(import.meta.dirname, 'index.html'),
        liff: resolve(import.meta.dirname, 'liff.html'),
      },
    },
  },
  server: {
    port: 5173,
    // 開發時前端與 API 同源，不需要 CORS。部署到 AWS 時由 CloudFront 把 /api 轉給後端；
    // 部署到 Firebase Hosting 時改由 VITE_API_BASE_URL 直接連 API 網址（跨網域，見 src/api/client.ts）
    proxy: {
      '/api': 'http://localhost:8000',
    },
  },
})
