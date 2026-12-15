/**
 * 退費確認（usp_refund），客戶頁與療程管理共用。purchase 為 null 時關閉。
 * 退費時間留白 = 現在；補登過去的退費時再選（不能早於購買時間）。
 */

import { Form } from 'antd'
import type { Dayjs } from 'dayjs'
import { useState } from 'react'
import { useRefund } from '../api/queries'
import type { Purchase } from '../api/types'
import { toApi } from '../lib/dayjs'
import { formatMoney } from '../lib/labels'
import PastTimePicker from './PastTimePicker'
import ReasonModal from './ReasonModal'

interface Props {
  purchase: Purchase | null
  onClose: () => void
}

export default function RefundModal({ purchase, onClose }: Props) {
  const refund = useRefund()
  const [refundAt, setRefundAt] = useState<Dayjs | null>(null)
  const close = () => {
    setRefundAt(null)
    onClose()
  }
  return (
    <ReasonModal
      open={purchase !== null}
      title={purchase ? `退費：${purchase.client_name}・${purchase.list_name}` : '退費'}
      description={
        purchase
          ? `退還全額 $${formatMoney(purchase.price)}。退費後不能恢復，這筆購買也不能再約課。只有還沒上過課的購買能退費。`
          : undefined
      }
      okText="確認退費"
      danger
      placeholder="退費原因（選填）"
      maxLength={100}
      onSubmit={(reason) =>
        refund.mutateAsync({
          purchasedId: purchase!.purchased_id,
          reason,
          refundAt: refundAt ? toApi(refundAt) : undefined,
        })
      }
      onClose={close}
    >
      <Form layout="vertical">
        <Form.Item label="退費時間" extra="留白 = 現在；補登過去的退費時再選">
          <PastTimePicker value={refundAt} onChange={setRefundAt} min={purchase?.purchased_at} />
        </Form.Item>
      </Form>
    </ReasonModal>
  )
}
