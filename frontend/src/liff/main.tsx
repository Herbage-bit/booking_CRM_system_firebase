import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { App as AntApp, ConfigProvider, type ThemeConfig } from 'antd'
import zhTW from 'antd/locale/zh_TW'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '../lib/dayjs'
import { startLiff } from './identity'
import LiffApp from './LiffApp'
import './liff.css'

// 客戶（LINE LIFF）入口：不載入員工後台的 AuthProvider、路由、日曆，只放客戶用到的畫面。
// render 前先開始 liff.init（不等結果）：LIFF 要儘早處理網址上的登入參數；第一次呼叫 API 時才等它完成（identity.ts）
startLiff()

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
