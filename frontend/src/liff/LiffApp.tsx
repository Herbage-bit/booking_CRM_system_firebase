import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Button, Result, Spin } from 'antd'
import { errorMessage } from '../api/client'
import { getProfile } from './api'
import BindView from './BindView'
import BookingsView from './BookingsView'
import { USE_MOCK } from './env'
import { MOCK_CLIENT, resetMock } from './mock'

/**
 * 只有兩個畫面，不用路由：還沒綁定 → 綁定畫面，綁定後 → 我的預約。
 * 不用網址的子路徑：CloudFront 對找不到的路徑會回員工後台的 index.html。
 */
export default function LiffApp() {
  const queryClient = useQueryClient()
  const profile = useQuery({ queryKey: ['liff', 'me'], queryFn: getProfile })

  let content
  if (profile.isPending) {
    content = (
      <div className="liff-center">
        <Spin size="large" />
      </div>
    )
  } else if (profile.isError) {
    content = (
      <Result
        status="error"
        title="無法載入資料"
        subTitle={errorMessage(profile.error)}
        extra={<Button onClick={() => profile.refetch()}>重新載入</Button>}
      />
    )
  } else if (profile.data.bound) {
    content = <BookingsView profile={profile.data} />
  } else {
    content = <BindView />
  }

  return (
    <div className="liff-page">
      <header className="liff-header">預約查詢</header>
      <main className="liff-main">{content}</main>
      {USE_MOCK && (
        <footer className="liff-dev">
          開發模式（假資料）：測試帳號 {MOCK_CLIENT.phone}／{MOCK_CLIENT.client_name}
          <Button
            size="small"
            type="link"
            onClick={() => {
              resetMock()
              queryClient.invalidateQueries({ queryKey: ['liff'] })
            }}
          >
            重設綁定
          </Button>
        </footer>
      )}
    </div>
  )
}
