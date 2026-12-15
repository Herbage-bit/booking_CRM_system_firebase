/** TanStack Query 的讀取與寫入 hooks。寫入成功後讓預約相關的快取失效，日曆會自動重新抓。 */

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from './client'
import type {
  BatchResult,
  Booking,
  BookingLog,
  BookingStatus,
  Client,
  ClientBookings,
  ClientCreateInput,
  ClientUpdateInput,
  Clinic,
  Employee,
  EmployeeCreateInput,
  EmployeeDetail,
  EmployeeUpdateInput,
  PerformanceGroup,
  PerformanceReport,
  Position,
  Purchase,
  PurchaseStatus,
  RebuyReport,
  RevenueGroup,
  RevenueReport,
  Settlement,
  SettlementDay,
  SlotInput,
  Therapy,
  TherapyOverviewRow,
} from './types'

export const POSITION_ADMIN = 1
export const POSITION_THERAPIST = 2

export function useClinics() {
  return useQuery({
    queryKey: ['clinics', 'active'],
    queryFn: () => api<Clinic[]>('/clinics', { query: { active: true } }),
    staleTime: Infinity,
  })
}

export function useEmployees() {
  return useQuery({
    queryKey: ['employees'],
    queryFn: () => api<Employee[]>('/employees'),
    staleTime: 5 * 60_000,
  })
}

export interface BookingFilter {
  from: string
  to: string
  clinic_id?: number
  employee_id?: number
  status?: BookingStatus[]
}

export function useBookings(filter: BookingFilter) {
  return useQuery({
    queryKey: ['bookings', filter],
    queryFn: () => api<Booking[]>('/bookings', { query: { ...filter } }),
    placeholderData: (previous) => previous,
  })
}

export function useBooking(bookingId: number | null) {
  return useQuery({
    queryKey: ['booking', bookingId],
    queryFn: () => api<Booking>(`/bookings/${bookingId}`),
    enabled: bookingId !== null,
  })
}

export function useBookingLogs(bookingId: number | null) {
  return useQuery({
    queryKey: ['booking-logs', bookingId],
    queryFn: () => api<BookingLog[]>(`/bookings/${bookingId}/logs`),
    enabled: bookingId !== null,
  })
}

/** 只查這間分院的客戶：客戶資料依分院隔離，只能約所屬分院的時段 */
export function useClientSearch(q: string, clinicId: number) {
  return useQuery({
    queryKey: ['clients', clinicId, q],
    queryFn: () => api<Client[]>('/clients', { query: { q, clinic_id: clinicId, limit: 20 } }),
    placeholderData: (previous) => previous,
  })
}

export function useClientPurchases(clientId: number | null, usable = false) {
  return useQuery({
    queryKey: ['purchases', clientId, usable],
    queryFn: () => api<Purchase[]>(`/clients/${clientId}/purchases`, { query: { usable } }),
    enabled: clientId !== null,
  })
}

function useInvalidateBookings() {
  const queryClient = useQueryClient()
  return () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: ['bookings'] }),
      queryClient.invalidateQueries({ queryKey: ['booking'] }),
      queryClient.invalidateQueries({ queryKey: ['booking-logs'] }),
      queryClient.invalidateQueries({ queryKey: ['purchases'] }),
      queryClient.invalidateQueries({ queryKey: ['client-bookings'] }),
      // 完課後多一堂可以寫治療紀錄
      queryClient.invalidateQueries({ queryKey: ['client-therapy-records'] }),
      queryClient.invalidateQueries({ queryKey: ['reports'] }),
    ])
}

export function useCreateBooking() {
  const invalidate = useInvalidateBookings()
  return useMutation({
    mutationFn: (body: SlotInput) => api<{ booking_id: number }>('/bookings', { method: 'POST', body }),
    onSuccess: invalidate,
  })
}

export function useCreateBookingBatch() {
  const invalidate = useInvalidateBookings()
  return useMutation({
    mutationFn: (items: SlotInput[]) => api<BatchResult>('/bookings/batch', { method: 'POST', body: { items } }),
    onSuccess: invalidate,
  })
}

export function useBookClient(bookingId: number) {
  const invalidate = useInvalidateBookings()
  return useMutation({
    mutationFn: (body: { client_id: number; purchased_id: number }) =>
      api<Booking>(`/bookings/${bookingId}/book`, { method: 'POST', body }),
    onSuccess: invalidate,
  })
}

export function useReschedule(bookingId: number) {
  const invalidate = useInvalidateBookings()
  return useMutation({
    mutationFn: (body: SlotInput & { reason?: string }) =>
      api<Booking>(`/bookings/${bookingId}/reschedule`, { method: 'POST', body }),
    onSuccess: invalidate,
  })
}

export function useChangePurchase(bookingId: number) {
  const invalidate = useInvalidateBookings()
  return useMutation({
    mutationFn: (body: { purchased_id: number; reason?: string }) =>
      api<Booking>(`/bookings/${bookingId}/change-purchase`, { method: 'POST', body }),
    onSuccess: invalidate,
  })
}

export interface ChangeStatusInput {
  status: 'completed' | 'no_show' | 'canceled'
  canceled_by?: 'client' | 'employee'
  reason?: string
}

export function useChangeStatus(bookingId: number) {
  const invalidate = useInvalidateBookings()
  return useMutation({
    mutationFn: (body: ChangeStatusInput) =>
      api<{ booking: Booking }>(`/bookings/${bookingId}/status`, {
        method: 'POST',
        body,
      }),
    onSuccess: invalidate,
  })
}

/** 寫治療紀錄：接在原本的紀錄後面，不覆蓋 */
export function useAddTherapyRecord(bookingId: number) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (therapyRecord: string) =>
      api<Booking>(`/bookings/${bookingId}/therapy-record`, {
        method: 'POST',
        body: { therapy_record: therapyRecord },
      }),
    // 只動到這筆預約的紀錄與操作歷程，日曆與報表不用重抓
    onSuccess: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: ['booking', bookingId] }),
        queryClient.invalidateQueries({ queryKey: ['booking-logs', bookingId] }),
        queryClient.invalidateQueries({ queryKey: ['client-therapy-records'] }),
      ]),
  })
}

/** 客戶每一堂完課的治療紀錄（新的在前） */
export function useClientTherapyRecords(clientId: number) {
  return useQuery({
    queryKey: ['client-therapy-records', clientId],
    queryFn: () => api<Booking[]>(`/clients/${clientId}/therapy-records`),
  })
}

/** 治療紀錄總覽：一位客戶一列，含最新一筆治療紀錄。key 放在 client-therapy-records 底下，寫紀錄、完課後一起更新 */
export function useTherapyOverview(q: string, clinicId: number) {
  return useQuery({
    queryKey: ['client-therapy-records', 'overview', clinicId, q],
    queryFn: () => api<TherapyOverviewRow[]>('/clients/therapy-records', { query: { q, clinic_id: clinicId, limit: 100 } }),
    placeholderData: (previous) => previous,
  })
}

// ---------- 客戶 CRM ----------

export function useTherapies(active = false) {
  return useQuery({
    queryKey: ['therapies', active],
    queryFn: () => api<Therapy[]>('/therapies', { query: { active } }),
    staleTime: 5 * 60_000,
  })
}

/** 客戶列表：這間分院的客戶，q 比對姓名、電話、email */
export function useClientList(q: string, clinicId: number) {
  return useQuery({
    queryKey: ['clients', clinicId, q, 'list'],
    queryFn: () => api<Client[]>('/clients', { query: { q, clinic_id: clinicId, limit: 100 } }),
    placeholderData: (previous) => previous,
  })
}

export function useClient(clientId: number) {
  return useQuery({
    queryKey: ['client', clientId],
    queryFn: () => api<Client>(`/clients/${clientId}`),
  })
}

export function useClientBookings(clientId: number) {
  return useQuery({
    queryKey: ['client-bookings', clientId],
    queryFn: () => api<ClientBookings>(`/clients/${clientId}/bookings`),
  })
}

function useInvalidateClients() {
  const queryClient = useQueryClient()
  return () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: ['clients'] }),
      queryClient.invalidateQueries({ queryKey: ['client'] }),
      // 治療紀錄總覽上的客戶姓名
      queryClient.invalidateQueries({ queryKey: ['client-therapy-records', 'overview'] }),
      // 日曆上的客戶姓名也來自客戶資料
      queryClient.invalidateQueries({ queryKey: ['bookings'] }),
      queryClient.invalidateQueries({ queryKey: ['booking'] }),
    ])
}

export function useCreateClient() {
  const invalidate = useInvalidateClients()
  return useMutation({
    mutationFn: (body: ClientCreateInput) => api<Client>('/clients', { method: 'POST', body }),
    onSuccess: invalidate,
  })
}

export function useUpdateClient(clientId: number) {
  const invalidate = useInvalidateClients()
  return useMutation({
    mutationFn: (body: ClientUpdateInput) => api<Client>(`/clients/${clientId}`, { method: 'PUT', body }),
    onSuccess: invalidate,
  })
}

function useInvalidatePurchases() {
  const queryClient = useQueryClient()
  return () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: ['purchases'] }),
      queryClient.invalidateQueries({ queryKey: ['reports'] }),
      // 每日結帳的當天金額
      queryClient.invalidateQueries({ queryKey: ['settlements', 'day'] }),
    ])
}

export function usePurchaseCourse() {
  const invalidate = useInvalidatePurchases()
  return useMutation({
    /** purchasedAt：本地時間（toApi），不給 = 現在 */
    mutationFn: ({ clientId, purchasedListId, purchasedAt }: { clientId: number; purchasedListId: number; purchasedAt?: string }) =>
      api<Purchase>(`/clients/${clientId}/purchases`, {
        method: 'POST',
        body: { purchased_list_id: purchasedListId, purchased_at: purchasedAt ?? null },
      }),
    onSuccess: invalidate,
  })
}

/** 療程管理：date_field 決定 from / to 篩購買時間還是退費時間（退費紀錄） */
export interface PurchaseFilter {
  clinic_id: number
  q?: string
  list_id?: number
  status?: PurchaseStatus
  date_field: 'purchased_at' | 'refund_at'
  from?: string
  to?: string
}

export function usePurchaseList(filter: PurchaseFilter) {
  return useQuery({
    queryKey: ['purchases', 'list', filter],
    queryFn: () => api<Purchase[]>('/purchases', { query: { ...filter, limit: 500 } }),
    placeholderData: (previous) => previous,
  })
}

export function useRefund() {
  const invalidate = useInvalidatePurchases()
  return useMutation({
    /** refundAt：本地時間（toApi），不給 = 現在 */
    mutationFn: ({ purchasedId, reason, refundAt }: { purchasedId: number; reason?: string; refundAt?: string }) =>
      api<Purchase>(`/purchases/${purchasedId}/refund`, {
        method: 'POST',
        body: { refund_reason: reason ?? null, refund_at: refundAt ?? null },
      }),
    onSuccess: invalidate,
  })
}

// ---------- 報表 ----------

export interface PerformanceFilter {
  from: string
  to: string
  group_by: PerformanceGroup
  clinic_id?: number
  employee_id?: number
}

export function usePerformance(filter: PerformanceFilter) {
  return useQuery({
    queryKey: ['reports', 'performance', filter],
    queryFn: () => api<PerformanceReport>('/reports/performance', { query: { ...filter } }),
    placeholderData: (previous) => previous,
  })
}

export interface RevenueFilter {
  from: string
  to: string
  group_by: RevenueGroup
  clinic_id?: number
}

export function useRevenue(filter: RevenueFilter) {
  return useQuery({
    queryKey: ['reports', 'revenue', filter],
    queryFn: () => api<RevenueReport>('/reports/revenue', { query: { ...filter } }),
    placeholderData: (previous) => previous,
  })
}

export interface RebuyFilter {
  before: string
  therapy_list_id?: number
  clinic_id?: number
}

export function useRebuyRate(filter: RebuyFilter) {
  return useQuery({
    queryKey: ['reports', 'rebuy', filter],
    queryFn: () => api<RebuyReport>('/reports/rebuy-rate', { query: { ...filter } }),
    placeholderData: (previous) => previous,
  })
}

// ---------- 每日結帳 ----------

/** 某間分院某一天的收款明細、合計與結帳紀錄；on 是 'YYYY-MM-DD' */
export function useSettlementDay(clinicId: number, on: string) {
  return useQuery({
    queryKey: ['settlements', 'day', clinicId, on],
    queryFn: () => api<SettlementDay>('/settlements/day', { query: { clinic_id: clinicId, on } }),
    placeholderData: (previous) => previous,
  })
}

export function useSettlements(clinicId: number) {
  return useQuery({
    queryKey: ['settlements', 'list', clinicId],
    queryFn: () => api<Settlement[]>('/settlements', { query: { clinic_id: clinicId } }),
  })
}

/** 結帳：shortAmount 0 = 金額無誤，> 0 = 短少的金額。一天只能結一次 */
export function useSettle() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: { clinic_id: number; settled_on: string; short_amount: number }) =>
      api<Settlement>('/settlements', { method: 'POST', body }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['settlements'] }),
  })
}

// ---------- 員工管理（只限管理員） ----------

export function usePositions() {
  return useQuery({
    queryKey: ['positions'],
    queryFn: () => api<Position[]>('/positions'),
    staleTime: Infinity,
  })
}

/** 所有分院的員工（含已離職）與聯絡資料；人數不多，篩選在前端做 */
export function useEmployeeDetails() {
  return useQuery({
    queryKey: ['employees', 'detail'],
    queryFn: () => api<EmployeeDetail[]>('/employees', { query: { detail: true } }),
  })
}

function useInvalidateEmployees() {
  const queryClient = useQueryClient()
  return () =>
    Promise.all([
      // 也包含日曆、報表用的員工清單（['employees']）
      queryClient.invalidateQueries({ queryKey: ['employees'] }),
      // 日曆與報表上的治療師姓名、分院
      queryClient.invalidateQueries({ queryKey: ['bookings'] }),
      queryClient.invalidateQueries({ queryKey: ['booking'] }),
      queryClient.invalidateQueries({ queryKey: ['reports'] }),
    ])
}

export function useCreateEmployee() {
  const invalidate = useInvalidateEmployees()
  return useMutation({
    mutationFn: (body: EmployeeCreateInput) => api<EmployeeDetail>('/employees', { method: 'POST', body }),
    onSuccess: invalidate,
  })
}

export function useUpdateEmployee(employeeId: number) {
  const invalidate = useInvalidateEmployees()
  return useMutation({
    mutationFn: (body: EmployeeUpdateInput) => api<EmployeeDetail>(`/employees/${employeeId}`, { method: 'PUT', body }),
    onSuccess: invalidate,
  })
}

/** 管理員重設員工的密碼（不需要舊密碼） */
export function useResetPassword(employeeId: number) {
  return useMutation({
    mutationFn: (password: string) =>
      api<void>(`/employees/${employeeId}/password`, { method: 'POST', body: { password } }),
  })
}
