import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { App as AntApp, ConfigProvider, type ThemeConfig } from 'antd'
import zhTW from 'antd/locale/zh_TW'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '../lib/dayjs'
import { USE_MOCK } from './api'
import { startLiff } from './identity'
import LiffApp from './LiffApp'
import './liff.css'

// 客戶（LINE LIFF）入口：不載入員工後台的 AuthProvider、路由、日曆，只放客戶用到的畫面。
// LIFF 初始化與畫面同時開始：畫面的第一個請求（GET /me）會等初始化完成才送出，期間顯示載入中（見 identity.ts）。
// 初始化失敗不在這裡處理：錯誤由請求帶出，畫面顯示「無法載入資料」與訊息
if (!USE_MOCK) void startLiff().catch(() => {})

// 主題色與員工後台相同；手機上字與按鈕放大一點
const theme: ThemeConfig = {
  token: { colorPrimary: '#0066ff', borderRadius: 8, fontSize: 15, controlHeight: 40 },
}

const queryClient = new QueryClient({
  defaultOptions: {
    queries: { retry: 1, refetchOnWindowFocus: false },
  },
})

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ConfigProvider locale={zhTW} theme={theme}>
      <AntApp>
        <QueryClientProvider client={queryClient}>
          <LiffApp />
        </QueryClientProvider>
      </AntApp>
    </ConfigProvider>
  </StrictMode>,
)
