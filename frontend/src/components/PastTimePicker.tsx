/**
 * 補登用的時間選擇（購買、退費共用）：留白 = 現在。不能選未來；給了 min 時，那天以前也不能選。
 * 已結帳的日子、早於購買時間等規則由後端檢查（50706、50807、50808）。
 */

import { DatePicker } from 'antd'
import type { Dayjs } from 'dayjs'
import dayjs from '../lib/dayjs'

interface Props {
  value: Dayjs | null
  onChange: (value: Dayjs | null) => void
  /** 最早可選的時間（例如退費不能早於購買時間） */
  min?: string
}

const range = (from: number, to: number) => Array.from({ length: Math.max(to - from, 0) }, (_, i) => from + i)

export default function PastTimePicker({ value, onChange, min }: Props) {
  return (
    <DatePicker
      showTime={{ format: 'HH:mm' }}
      format="YYYY/MM/DD HH:mm"
      placeholder="現在"
      style={{ width: '100%' }}
      value={value}
      onChange={(d) => onChange(d)}
      disabledDate={(d) => d.isAfter(dayjs(), 'day') || (min !== undefined && d.isBefore(min, 'day'))}
      disabledTime={(d) => {
        const now = dayjs()
        if (!d?.isSame(now, 'day')) return {}
        return {
          disabledHours: () => range(now.hour() + 1, 24),
          disabledMinutes: (hour) => (hour === now.hour() ? range(now.minute() + 1, 60) : []),
        }
      }}
    />
  )
}
