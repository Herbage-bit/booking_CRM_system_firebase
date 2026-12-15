/**
 * 開發用的假資料：不連 LINE、不打後端就能看畫面，模擬 /api/liff（usp_bind_client_line、vw_client_booking_check）的結果。
 * 只在開發模式使用（env.ts 的 USE_MOCK），正式打包不會用到。
 * 綁定狀態存在 sessionStorage：重新整理還在，關掉分頁就回到未綁定。
 */
import { ApiError } from '../api/client'
import dayjs, { toApi } from '../lib/dayjs'
import type { BindInput, BindResult, LiffBooking, LiffProfile } from './api'

/** 假資料的客戶：在兩間分院各有一筆資料 */
export const MOCK_CLIENT = { phone: '0912345678', client_name: '王小明' }
const MOCK_CLINICS = ['台北', '台中']
const BOUND_KEY = 'liff.mock.bound'

const delay = () => new Promise((resolve) => setTimeout(resolve, 400))

function isBound(): boolean {
  return sessionStorage.getItem(BOUND_KEY) === '1'
}

export function resetMock(): void {
  sessionStorage.removeItem(BOUND_KEY)
}

export async function getProfile(): Promise<LiffProfile> {
  await delay()
  return isBound()
    ? { bound: true, client_name: MOCK_CLIENT.client_name, clinic_names: MOCK_CLINICS }
    : { bound: false, client_name: null, clinic_names: [] }
}

/** 錯誤代碼與訊息同 usp_bind_client_line（db/error_codes.md 514xx） */
export async function bind(input: BindInput): Promise<BindResult> {
  await delay()
  const phone = input.phone.trim()
  const name = input.client_name.trim()
  if (!phone) throw new ApiError(409, 51402, '電話不可空白')
  if (!name) throw new ApiError(409, 51403, '姓名不可空白')
  if (phone !== MOCK_CLIENT.phone || name !== MOCK_CLIENT.client_name) {
    throw new ApiError(409, 51404, '查無符合的客戶資料，請確認電話與姓名，或洽櫃台')
  }
  sessionStorage.setItem(BOUND_KEY, '1')
  return { bound_count: MOCK_CLINICS.length }
}

export async function getBookings(): Promise<LiffBooking[]> {
  await delay()
  if (!isBound()) return []
  const at = (days: number, hour: number) => dayjs().add(days, 'day').hour(hour).minute(0).second(0)
  const slot = (id: number, days: number, hour: number, clinic: string, list: string, therapist: string): LiffBooking => ({
    booking_id: id,
    client_name: MOCK_CLIENT.client_name,
    clinic_name: clinic,
    list_name: list,
    employee_name: therapist,
    started_at: toApi(at(days, hour)),
    ended_at: toApi(at(days, hour + 1)),
  })
  return [
    slot(901, 1, 10, '台北', '徒手治療', 'Max'),
    slot(902, 3, 14, '台北', '運動治療', 'Amy'),
    slot(903, 8, 9, '台中', '高階儀器', 'Zoe'),
  ]
}
