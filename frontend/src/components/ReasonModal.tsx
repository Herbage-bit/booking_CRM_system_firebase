/** 需要（選填）原因的確認對話框：取消、未到課、撤掉時段等。原因會記在 booking_log.reason。 */

import { App, Input, Modal, Typography } from 'antd'
import { useState, type ReactNode } from 'react'
import { errorMessage } from '../api/client'

interface Props {
  open: boolean
  title: string
  description?: string
  okText: string
  danger?: boolean
  placeholder?: string
  /** 對應資料庫欄位長度，預設 200（booking_log.reason） */
  maxLength?: number
  onSubmit: (reason: string | undefined) => Promise<unknown>
  onClose: () => void
  /** 放在說明與原因之間的其他欄位（例如退費時間） */
  children?: ReactNode
}

export default function ReasonModal({ open, title, description, okText, danger, placeholder, maxLength = 200, onSubmit, onClose, children }: Props) {
  const { message } = App.useApp()
  const [reason, setReason] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const handleOk = async () => {
    setSubmitting(true)
    try {
      await onSubmit(reason.trim() || undefined)
      setReason('')
      onClose()
    } catch (error) {
      message.error(errorMessage(error))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <Modal
      open={open}
      title={title}
      okText={okText}
      okButtonProps={{ danger }}
      confirmLoading={submitting}
      onOk={handleOk}
      onCancel={onClose}
      destroyOnHidden
    >
      {description && <Typography.Paragraph type="secondary">{description}</Typography.Paragraph>}
      {children}
      <Input.TextArea
        value={reason}
        onChange={(e) => setReason(e.target.value)}
        maxLength={maxLength}
        showCount
        rows={3}
        placeholder={placeholder ?? '原因（選填）'}
      />
    </Modal>
  )
}
