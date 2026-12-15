# 系統實作規劃與改動紀錄（前後端）

本文件記錄前端（React/Vite）與後端（FastAPI）的實作規劃、技術選擇與每次改動。資料庫設計以 `db/schema.md` 為準，整體專案規劃以 `blueprint_revised.md` 為準；這裡只寫「應用程式怎麼接上資料庫」。

> 狀態：**第一階段（日曆）完成**（2026-12-03）；下一步：客戶 CRM、報表

---

## 1. 範圍

對應 blueprint「6. 專案開發流程」的**階段 2**：FastAPI 與 React 日曆畫面，在本機完成。分批進行，**第一階段只做日曆**（第 6 節步驟 1–4），客戶 CRM 與報表等日曆完成後再做。

| 第一階段：日曆 | 之後再做 | 先不做（之後的階段或等 DB 補齊） |
|---|---|---|
| 看預約、開時段（含批次）、約課、改期、換療程、完課、爽約、取消、操作歷程 | 客戶 CRM：列表搜尋、建檔、修改、購課、退費、預約紀錄 | 登入、JWT、RLS（階段 3；`usp_get_employee_login` 也還沒寫） |
| 約課需要的查詢：搜尋客戶、客戶可用的購買紀錄（唯讀） | 報表：治療師抽成業績、續課率 | ~~治療紀錄~~（已完成，見第 8 節 2026-12-07） |
| 開發用的「操作者」切換（取代登入，見 4-3） | | ~~營收報表~~（已完成）、~~員工管理後台~~（已完成）、Docker、AWS、Line、AI agent |

---

## 2. 目錄結構

```
tibame_finalProject/
├─ backend/                  FastAPI
│  ├─ app/
│  │  ├─ main.py             建立 app、掛 router、錯誤處理
│  │  ├─ config.py           讀 .env（連線字串、AUTH_MODE、LINE_CHANNEL_ID 等）
│  │  ├─ db.py               pyodbc 連線、查詢 / 呼叫 SP 的共用函式；客戶（LIFF）用 client_run（客戶的帳號 + SESSION_CONTEXT）
│  │  ├─ errors.py           SP 錯誤代碼 → HTTP 回應
│  │  ├─ deps.py             目前操作者（JWT；AUTH_MODE=dev 另收 header）
│  │  ├─ google_auth.py      Google 登入的 ID token 驗證
│  │  ├─ line_auth.py        LINE LIFF 的 ID token 驗證（LINE 的 verify API）→ line_id
│  │  ├─ schemas.py          Pydantic 請求模型（回應直接回傳 view 的欄位）
│  │  └─ routers/            auth、masters、employees（員工管理）、bookings、clients、purchases（退費）、reports、settlements、
│  │                         liff（客戶，不用員工登入）
│  ├─ tests/                 pytest（錯誤代碼解析、讀取與不會寫入的 API）
│  ├─ requirements.txt       執行期套件（Docker image 只裝這份），全部鎖定版本（含間接依賴）；升級時跑過 pytest 再用 pip freeze 更新
│  ├─ requirements-dev.txt   pytest 等開發用套件（先 -r requirements.txt），本機 venv 與 CI 裝這份
│  ├─ Dockerfile             後端 image（見 4-5）；.dockerignore 排除 .env、tests、venv
│  ├─ .env.example           範本；.env 不進 git
│  └─ .env.docker.example    docker compose 用：覆蓋 .env 的連線字串（SQL 驗證、host.docker.internal）與 AUTH_MODE
├─ frontend/                 React + Vite + TypeScript
│  ├─ src/
│  │  ├─ api/                client.ts（fetch 包裝、錯誤）、types.ts、queries.ts（TanStack Query hooks）
│  │  ├─ context/            AppSettings：目前分院、目前操作者（存 localStorage）
│  │  ├─ lib/                dayjs 設定（週一開始、API 時間格式）、bookingRules（按鈕何時可按）、labels（性別、金額格式）
│  │  ├─ pages/              CalendarPage、ClientsPage、ClientDetailPage、PurchasesPage（療程管理）、
│  │  │                      TherapyRecordsPage、ClientTherapyRecordsPage（治療紀錄）、ReportsPage（圖表用 Recharts）、
│  │  │                      EmployeesPage（員工管理）、LoginPage
│  │  ├─ components/         BookingDrawer、CreateSlotModal、BookModal、RescheduleModal、
│  │  │                      ChangePurchaseModal、ReasonModal、BookingHistory、ClientSelect、PurchasePicker、
│  │  │                      ClientFormModal（新增 / 編輯客戶）、PurchaseModal（購課）、RefundModal、RefundButton、
│  │  │                      PurchaseStatusTag、LargeUI（放大版面）、TherapyRecord（治療紀錄）、
│  │  │                      EmployeeFormModal（新增 / 編輯員工）、ResetPasswordModal
│  │  ├─ App.tsx             版面（選單、分院切換、操作者切換）與路由
│  │  ├─ main.tsx
│  │  └─ liff/               客戶（LINE LIFF）頁面：main.tsx、LiffApp（綁定 / 我的預約）、api.ts（型別與 /api/liff 呼叫）、
│  │                         mock.ts（開發用假資料）、identity.ts（LIFF SDK：liff.init、登入、ID token）、env.ts（VITE_LIFF_*）
│  ├─ liff.html              客戶入口（與 index.html 分開打包）
│  ├─ .env.example           前端環境變數範本（VITE_API_BASE_URL、VITE_LIFF_ID 等，不是機密）；本機複製成 .env.local
│  ├─ firebase.json          Firebase Hosting：發布 dist、SPA rewrite、快取標頭（見 4-6）
│  └─ vite.config.ts         開發時 /api 代理到後端 :8000；兩個入口（index.html、liff.html）
├─ docker-compose.yml        後端 API 容器（只有 api 一個服務；前端、資料庫不在容器裡）
├─ db/deploy.ps1             依部署順序建資料庫（migration → functions → views → SP，可加 seed），本機與 CI 共用
├─ .github/workflows/ci.yml  PR 檢查：前端 build + oxlint；SQL Server 容器從空資料庫建 schema、灌 seed、跑 pytest；建後端 image 並啟動檢查；
│                            push main 且全部通過後部署前端到 Firebase Hosting
├─ .claude/launch.json       預覽用的啟動設定（前端、後端）
└─ .gitignore                新增：.venv、node_modules、.env、dist 等
```

---

## 3. 技術選擇

| 項目 | 選擇 | 理由 |
|---|---|---|
| 後端 | FastAPI + Uvicorn，Python 3.13，`venv` + `requirements.txt` | blueprint 指定；本機沒有 uv，用內建 venv 最單純 |
| 資料庫連線 | **pyodbc + ODBC Driver 18**，直接寫 SQL，不用 ORM | 寫入全部走 SP、讀取全部走 view / function，ORM 幫不上忙；參數一律用 `?` 綁定 |
| 前端 | React + Vite + **TypeScript** | API 欄位多，有型別比較不會傳錯參數 |
| UI 元件 | **Ant Design**（內建 zh_TW） | 後台型 CRM 需要的表格、表單、日期選擇、Modal、Drawer 都有，中文語系完整 |
| 日曆 | **react-big-calendar**（MIT） | 日 / 週檢視、拖曳選取時間、同時段多筆並排（`no-overlap`）；FullCalendar 的 resource 檢視是付費版 |
| 資料抓取 | TanStack Query | 快取與寫入後重新整理，日曆和客戶頁面都會用到 |
| 路由 | React Router | |
| 圖表 | Recharts | 報表頁的長條圖 |
| 日期 | dayjs | Ant Design 本身也用 dayjs |

---

## 4. 後端設計

### 4-1. 連線與呼叫方式

- `autocommit=True`：transaction 由 SP 自己管理。
- 連線字串放 `.env`，本機 venv 可用 Windows 驗證（`Trusted_Connection=yes`）或 `booking_app_api`；容器裡（Linux）只能用帳號密碼（4-5）。
- SP 的 OUTPUT 參數：pyodbc 不支援，改用一個 batch：`DECLARE @id BIGINT; EXEC dbo.usp_create_booking ..., @booking_id = @id OUTPUT; SELECT @id;`
- ODBC 連線預設 `QUOTED_IDENTIFIER ON`，不會遇到 sqlcmd 的那個問題。
- 查詢出錯時先 `cursor.cancel()` 丟掉 batch 裡還沒讀的結果（`db._execute`）：Linux 的 unixODBC 連線池取回連線時不會 reset，留著的結果會讓下一個拿到這條連線的請求一直 `Connection is busy`。
- 讀取只 `SELECT` view / function，不碰 base table（為階段 3 只授權 view 做準備）。
- 客戶（LINE LIFF）的 API 用另一條連線 `CLIENT_DB_CONNECTION_STRING`（`booking_client_api`）：`db.run_client` / `db.call_client_procedure` 在同一個 batch 先 `sp_set_session_context`（`line_id`，唯讀）再查詢，`dbo.client` 的 RLS 依這個值過濾。留白時沿用 `DB_CONNECTION_STRING`（本機 Windows 驗證、CI 的 sa；`booking_app_api` 沒有客戶端 view 的權限，會回 500），對外開放時一定要設。查詢仍一律加 `WHERE line_id = ?`。

### 4-2. 錯誤處理

SP 以 `THROW 5xxxx` 回報的錯誤，從 pyodbc 的錯誤訊息解析出代碼與中文訊息，統一回傳：

```json
HTTP 409  { "code": 50005, "message": "該時段與既有預約重疊" }
```

- 5xxxx 業務錯誤預設回 409；操作者不存在或已離職（各 SP 的第一個檢查，例如 50001、50108）回 403；網址上的預約不存在（50101、50206、50302、50903）回 404；不是使用者輸入造成的格式錯誤（51401：`line_id` 由後端取得）回 400。對應表在 `backend/app/errors.py`，新增 SP 時要補。
- 其他資料庫錯誤回 500（`資料庫發生錯誤，請稍後再試`），不把原始錯誤訊息傳給前端，只寫在後端 log。
- 參數格式錯誤（缺欄位、型別不對、結束早於開始、帶時區的時間）由 Pydantic 擋下，回 422。
- 所有錯誤回應的格式都是 `{ "code", "message" }`，包括 401、404、422。
- 時間一律是**本地時間、不帶時區**（`2026-12-04T09:00:00`），秒數捨去；帶時區的時間回 422，避免前端送 UTC 造成 8 小時誤差。

### 4-3. 登入與目前操作者

- `POST /auth/login`：後端以 `usp_get_employee_login` 取得 hash，用 bcrypt 比對（`app/auth.py`），成功就發 JWT（HS256，內含 `aud`（固定 `employee`）、`employee_id`、`username`、`position_id`、`clinic_id`，有效 `JWT_EXPIRE_HOURS` 小時，預設 8）。帳號不存在、已離職、密碼錯誤都回 401「帳號或密碼錯誤」；帳號不存在時也用假 hash 跑一次 bcrypt，回應時間一致。
- **Google 登入（已完成、尚未啟用）**：`GOOGLE_CLIENT_ID` 留白時不啟用（`GET /auth/config` 回 `google_client_id: null`，登入頁不顯示按鈕，`POST /auth/google` 回 404）。前端以 Google Identity Services 取得 ID token，後端用 PyJWT 驗證（Google 的公鑰、RS256、`aud` = client ID、`iss`、到期時間，`app/google_auth.py`），之後發的 JWT 與密碼登入相同。
  - **白名單**：不另外記 Google 帳號（`sub`），Google 帳號的 email = 在職員工的 `employee.email`（全系統唯一、不分大小寫）就能登入，管理員在員工管理填對 email 即可。所以只接受 `email_verified` 為 true、而且歸屬由 Google 管理的 email：Workspace 帳號的 `hd` 要在 `GOOGLE_ALLOWED_DOMAINS` 裡；沒有 `hd` 的一般帳號只接受 `@gmail.com`。
  - 不在白名單、已離職、網域不符一律 401「這個 Google 帳號沒有本系統的登入權限，請聯絡管理員」；token 無效 401、連不上 Google 取公鑰 503。
  - 同一位員工可以用帳號密碼或 Google 登入。上線前要把員工的 email 改成真正的 Google 帳號（seed 是 `@example.com`、V012 回填的是 `@placeholder.invalid`）。
- 金鑰 `JWT_SECRET` 放 `.env`（至少 32 字元，不進 git；上 AWS 放 SSM Parameter Store）。沒設定時登入回 500，不會用預設值簽 token。
- 除了 `/auth/login`、`/auth/google`、`/auth/config`、`/health`，所有 API（包括讀取）都要登入（`main.py` 對資料類 router 加上 `get_operator`），沒有 token、員工不存在或已離職回 401。各 API 以 `CurrentOperator`（`employee_id`、`position_id`、`clinic_id`）取得操作者：分院隔離用，寫入時把 `employee_id` 傳給 SP 的 `@operator`。
- `deps.get_operator()`：每個 request 以 token 的 `sub`（或 dev header）查一次 `vw_employee_details`，**不使用 token 裡的 `position_id`、`clinic_id`**。token 最多有效 8 小時，期間員工可能轉調分院、改職位或登記離職；信任 token 會讓轉出的員工繼續看到原分院的資料，而每次查詢只是一次主鍵查詢。同一個 request 內 FastAPI 只執行一次（router 與 API 共用）。
- **分院資料隔離**（`deps.Operator`）：管理員（`position_id = 1`）看全部分院；其他人只能讀寫自己分院的資料，不相信前端傳的 `clinic_id`。
  - 列表與報表（`/clients`、`/bookings`、`/purchases`、`/employees`、`/reports/*`）：沒帶 `clinic_id` 就是自己的分院，帶別的分院回 403「不能查詢或操作其他分院的資料」（`Operator.clinic_filter`）。`/clinics`、`/therapies` 是全公司共用的清單，不隔離。
  - 以 id 取單筆（`/clients/{id}` 與其下的 purchases / bookings / therapy-records、`/bookings/{id}`、`/bookings/{id}/logs`）：不是自己分院的回 404，回應與不存在完全相同，不洩漏是否存在。客戶依 `clinic_visit`、預約依時段所在的 `booking.clinic_id`、購買紀錄依客戶的 `clinic_visit` 判斷。
  - 寫入：SP 不檢查操作者的分院，由後端在呼叫 SP 前擋。對既有資料的寫入（改客戶、購課、退費、約課、改期、換療程、改狀態、寫治療紀錄）非管理員先查一次，不存在或其他分院一律 404；管理員不先查，不存在時仍由 SP 回原本的錯誤代碼（例如 50101）。建立客戶的 `clinic_visit`、開時段（含批次，整批擋）與改期的治療師必須是自己的分院，否則 403。已由 SP 擋下、不另外檢查的：約課的客戶要屬於時段的分院（50111）、購買紀錄要屬於該客戶（50105、50306）、已預約的時段只能改派給客戶所屬分院的治療師（50212）。
  - 續課率的 `clinic_id` 以客戶的所屬分院篩選（`fn_rebuy_rate` 第 4 個參數），`overall` 與 `by_employee` 都套用。
- `deps.get_current_employee()`：先讀 `Authorization: Bearer`；`AUTH_MODE=dev` 時，沒帶 token 的請求另外接受 header `X-Dev-Employee-Id`（給 pytest 與 curl；前端一律走登入）。正式環境不可設為 dev。
  - 驗證 token 時一定要 `aud = employee`（`auth.decode_token` 的 `audience` 是必填參數）；沒有 `aud` 或 `aud` 不符都回 401。客戶（LINE LIFF）不發我們自己的 token，直接用 LINE 的 ID token（ES256、`aud` = LINE Channel ID），員工 API 驗證不過；員工的 JWT 打 `/api/liff` 也驗證不過（見下一點）。加上 `aud` 之前簽的 token 會失效，員工重新登入一次即可。
- **客戶（LINE LIFF）**：`/api/liff/...` 不用員工登入，`routers/liff.py` 的 `get_line_id` 讀 `Authorization: Bearer <LINE ID token>`（前端 `liff.getIDToken()`），由 `app/line_auth.py` 驗證：LINE 的公鑰（JWKS，依 `kid` 取用並快取）、ES256、`iss = https://access.line.me`、`aud = LINE_CHANNEL_ID`、到期時間，`sub`（LINE userId，`U` + 32 個十六進位字元）就是 `line_id`。不呼叫 LINE 的 verify API、用不到 Channel secret。前端不送 `line_id`。`LINE_CHANNEL_ID` 留白時一律 404；token 無效或過期 401「LINE 登入已過期，請關閉頁面後重新開啟」；連不上 LINE 取公鑰 503。`X-Dev-Employee-Id` 在這裡無效。
- 已離職：token 到期前仍有效，但寫入時各 SP 會檢查操作者在職；`GET /auth/me` 也依在職判斷，前端重新整理時就會回到登入頁。
- 前端：token 存 `localStorage`（`crm.token`），每個請求帶 `Authorization`；任何 API 回 401 就清掉 token、回到登入頁並顯示原因。沒登入時任何網址都顯示登入頁，登入後停留在原本的網址。
- seed 員工的開發用密碼寫在 `db/seed/seed_mock_data.sql` 開頭（只存 bcrypt hash）。
- **客戶（LINE LIFF，`/api/liff/*`）**：不用員工登入，`main.py` 不掛 `get_operator`。
  - 身分：前端以 LIFF SDK 取得 LINE 的 ID token，放在 `Authorization: Bearer`。後端（`app/line_auth.py`）先不驗簽章看 token 的 `iss`（`https://access.line.me`）與 `aud`（= `LINE_CHANNEL_ID`），不符就 401、不送到 LINE（員工的 JWT 不會外流）；再呼叫 LINE 的 verify API（`POST https://api.line.me/oauth2/v2.1/verify`，`id_token` + `client_id`）由 LINE 驗證簽章與到期，結果再檢查一次 `iss`、`aud`、`exp`、`sub` 是 `U` + 32 個十六進位字元，`line_id` 只取驗證結果的 `sub`，不相信前端傳的任何值。驗證過的 token 在記憶體快取到 `exp`（key 是 SHA-256，不存 token 本身），開一次頁面只問 LINE 一次。
  - token 無效或過期 401「LINE 登入已過期，請關閉頁面後重新開啟」；連不上 LINE 503；`LINE_CHANNEL_ID` 留白時整組 API 回 404（不啟用，比照 Google 登入）。
  - 互相不能通用：LINE 的 ID token 打員工 API，簽章對不上 `JWT_SECRET` → 401；員工 JWT 的 `aud` 是 `employee`、`AUTH_MODE=dev` 的 `X-Dev-Employee-Id` 在 LIFF 都無效 → 401。
  - 資料庫：以 `CLIENT_DB_CONNECTION_STRING`（login `booking_client_api` → `role_client`）連線，`db.client_run` / `db.client_call_procedure` 在同一個 batch 開頭 `sp_set_session_context @key = N'line_id'`、結尾清成 NULL，`dbo.client` 的 RLS 只看得到這位客戶（不用 `@read_only = 1`：容器裡的 unixODBC 連線池重複使用連線時不會 reset，唯讀的值下一個請求改不掉，見 `db/schema.md`）；查詢仍一律加 `WHERE line_id = ?`（本機用 Windows 驗證時是 dbo，RLS 不過濾）。`CLIENT_DB_CONNECTION_STRING` 留白時沿用 `DB_CONNECTION_STRING`，只給本機開發與 CI（SA）用；正式環境沿用會變成 `booking_app_api`，沒有 LIFF 的權限而 500（不會多看到資料），啟動時 log 會警告。

### 4-4. API 清單

全部以 `/api` 開頭。已完成的標 ✅。另有 `GET /health`（檢查資料庫連線，不需登入）。除了 `/auth/login`、`/health`、`/liff/*`，都要登入，並依操作者的分院隔離資料（4-3）。`/liff/*` 是客戶用的，身分是 LINE ID token（4-3），`LINE_CHANNEL_ID` 留白時回 404。

| Method | 路徑 | 對應 DB 物件 | 說明 |
|---|---|---|---|
| POST | `/auth/login` | `usp_get_employee_login` | 帳號密碼登入，回傳 `access_token` 與員工資料；失敗一律 401「帳號或密碼錯誤」 | ✅
| GET | `/auth/me` | `vw_employee_details` | 目前登入的員工（含職位、分院名稱）；已離職回 401 | ✅
| GET | `/auth/config` | — | 登入頁的設定（不需登入）：`google_client_id`（null = 沒有啟用 Google 登入） | ✅
| POST | `/auth/google` | `vw_employee_details` | Google 登入：`credential`（Google 的 ID token）；驗證後以 email 比對在職員工（白名單），回傳與 `/auth/login` 相同；沒啟用 404 | ✅
| GET | `/clinics` | `vw_clinic_details` | `?active=true` 只列營業中 | ✅
| GET | `/positions` | `vw_position_details` | 員工的職位（1 管理員、2 員工；不列 3 客戶），新增 / 修改員工的下拉選單 | ✅
| GET | `/employees` | `vw_employee_details` | `?clinic_id`、`?active=true`；非管理員只列自己分院。`?detail=true` 多回傳 `username`、`email`、`phone`、`sex`、`birth_on`（員工管理頁用，只限管理員，否則 403） | ✅
| GET | `/employees/{id}` | `vw_employee_details` | 單一員工（含聯絡資料）；只限管理員 | ✅
| POST | `/employees` | `usp_add_employee` | 新增員工（含 `username`、初始 `password`）；密碼由後端 bcrypt 雜湊後傳 `@password_hash`；只限管理員；回傳新員工 | ✅
| PUT | `/employees/{id}` | `usp_update_employee` | 整筆覆蓋：資料、職位、轉調分院、`resigned_on`（必帶，null = 在職 / 撤銷離職）；帳號、密碼不在這裡改；只限管理員 | ✅
| POST | `/employees/{id}/password` | `usp_set_employee_password` | 管理員重設員工密碼（不需舊密碼），回 204；已發出的 token 到期前仍有效 | ✅
| GET | `/therapies` | `vw_therapy_list_details` | `?active=true` 只列販售中 | ✅
| GET | `/bookings` | `vw_booking_detail` | `?from&to`（必填，前含後不含）、`clinic_id`、`employee_id`、`status`、`client_id` | ✅
| POST | `/bookings` | `usp_create_booking` | 開設時段 | ✅
| POST | `/bookings/batch` | `usp_create_booking` × N | 一次開多個時段（例如整週）；逐筆呼叫，回傳每筆成功或失敗原因 | ✅
| POST | `/bookings/{id}/book` | `usp_booking_client` | 約課 | ✅
| POST | `/bookings/{id}/reschedule` | `usp_reschedule_booking` | 改時間 / 改治療師 | ✅
| POST | `/bookings/{id}/change-purchase` | `usp_change_booking_purchase` | 換療程 | ✅
| POST | `/bookings/{id}/status` | `usp_change_status` | 完課、爽約、取消（client / employee）；回傳 `{ booking }` | ✅
| GET | `/bookings/{id}` | `vw_booking_detail` | 單筆預約（詳情抽屜用）；比列表多回傳 `therapy_record` ✅ |
| POST | `/bookings/{id}/therapy-record` | `usp_save_therapy_record` | 寫治療紀錄（`therapy_record`，最多 2000 字）：接在原本的紀錄後面、不覆蓋；只限已完課 50904，空白 50902，接上去超過 2000 字 50905；回傳更新後的預約 | ✅
| GET | `/bookings/{id}/logs` | `vw_booking_log_detail` | 操作歷程 | ✅
| GET | `/clients` | `vw_client_details` | `?q`（姓名、電話或 email 部分比對；純數字且在 INT 範圍內時也比對病歷號 `client_id`，完全相符的排第一）；依病歷號小到大、`clinic_id`（約課時一定帶時段的分院；客戶依分院隔離）、`limit`（預設 20，最多 100） | ✅
| GET | `/clients/{id}` | `vw_client_details` | | ✅
| POST | `/clients` | `usp_add_client` | 建檔；分院 = `clinic_visit`，建檔後不能改；回傳新客戶 | ✅
| PUT | `/clients/{id}` | `usp_update_client` | 整筆覆蓋（phone、email 傳 null 就是清掉） | ✅
| GET | `/clients/{id}/purchases` | `vw_client_purchased` | `?usable=true`：未退費且有剩餘堂數（約課時選療程用） | ✅
| POST | `/clients/{id}/purchases` | `usp_purchase_course` | 購課（`purchased_at` 選填，留白 = 現在；補登過去的購買不能晚於現在 50705、不能落在已結帳的日子 50706）；回傳新的購買紀錄 | ✅
| GET | `/clients/{id}/bookings` | `vw_booking_detail`、`vw_booking_log_detail` | 客戶頁的預約紀錄：`bookings`（這位客戶的所有時段，新到舊）與 `client_cancels`（客戶取消的 log；取消後時段已回到 pending、不再屬於這位客戶） | ✅
| GET | `/clients/therapy-records` | `vw_client_details`、`vw_booking_detail` | 治療紀錄總覽：一位客戶一列，`q`、`clinic_id`、`limit`（預設 100）同客戶搜尋；含完課堂數、未填寫堂數、最近完課時間，與最新一筆有寫的治療紀錄（`latest_*`：預約、時間、治療師、療程、`therapy_record`；沒有時為 null）。最近完課的排前面、沒有完課的依病歷號排後面，病歷號完全相符的排最前面。路由放在 `/clients/{id}` 前面 | ✅ |
| GET | `/clients/{id}/therapy-records` | `vw_booking_detail` | 客戶的治療紀錄：每一堂完課一列（含 `therapy_record`，還沒寫的是 null），新到舊；寫紀錄用 `POST /bookings/{id}/therapy-record` | ✅
| GET | `/purchases` | `vw_client_purchased` | 療程管理：`?clinic_id`（客戶所屬分院）、`q`（客戶姓名、電話，或病歷號完全相符）、`list_id`、`status=active\|used_up\|refunded`、`date_field=purchased_at\|refund_at`（決定 `from` / `to` 篩哪個時間；`refund_at` 只列已退費的）、`from&to`（前含後不含）、`limit`（預設 200，最多 500）；依 `date_field` 新到舊 | ✅
| POST | `/purchases/{id}/refund` | `usp_refund` | 退費（`refund_reason` 選填，最多 100 字；`refund_at` 選填，留白 = 現在，補登過去的退費不能晚於現在 50806、不能早於購買時間 50807、不能落在已結帳的日子 50808）；一律全額退；還有已預約 50804、有任何完課 50805；回傳更新後的購買紀錄 | ✅
| GET | `/reports/performance` | `vw_employee_performance_detail` | `?from&to`（必填，前含後不含，最多 366 天）、`clinic_id`、`employee_id`、`group_by=employee\|clinic\|therapy\|day`；回傳每組堂數、營收、抽成與合計。分組欄位只從後端的白名單組 SQL | ✅
| GET | `/reports/revenue` | `vw_revenue_detail` | 分院營收（實收）：`?from&to`（必填，前含後不含，最多 366 天）、`clinic_id`、`group_by=clinic\|therapy\|month`；回傳每組銷售額、退費（負數）、淨營收、購買與退費筆數與合計。分組欄位只從白名單組 SQL | ✅
| GET | `/reports/rebuy-rate` | `fn_rebuy_rate` | `?before&employee_id&therapy_list_id&clinic_id`；`clinic_id` 只算這間分院的客戶；不帶 employee_id 時另外回傳 `by_employee`（每位治療師，`CROSS APPLY fn_rebuy_rate`；`clinic_id` 另外篩治療師目前的分院） | ✅
| GET | `/settlements/day` | `vw_client_purchased`、`vw_revenue_detail`、`vw_daily_settlement_details` | 每日結帳：`?on`（日期，必填）`&clinic_id`（管理員必填，其他人是自己的分院）。回傳當天的購買與退費明細 `items`（退費記負數，認列在退費時間）、合計 `total`（`sales`、`refunds`、`net`，與營收報表同一套規則）、結帳紀錄 `settlement`（還沒結帳為 null） | ✅
| GET | `/settlements` | `vw_daily_settlement_details` | 結帳紀錄，新到舊：`?clinic_id&from&to`（結帳日，前含後不含）`&limit`（預設 90） | ✅
| POST | `/settlements` | `usp_settle_daily` | 結帳：`clinic_id`、`settled_on`、`short_amount`（0 = 金額無誤，> 0 = 短少）；系統金額由 SP 計算。一天只能結一次（51305）、不能結今天以後（51303）；非管理員只能結自己的分院（403）；回 201 與結帳紀錄 | ✅
| GET | `/liff/me` | `vw_client_line_profile` | 客戶（LINE ID token）：這個 LINE 綁了哪些客戶資料，回傳 `bound`、`client_name`、`clinic_names`（本人有資料的分院）；沒綁定時 `bound = false`（前端顯示綁定畫面） | ✅
| POST | `/liff/bind` | `usp_bind_client_line` | 客戶綁定 LINE：`phone`、`client_name`（各最多 20 字，超過 422，避免被截斷後比對到別人）；`line_id` 取自 token。回傳 `bound_count`。查無 51404、已綁其他 LINE 51405、這個 LINE 已綁給別人 51406（409） | ✅
| GET | `/liff/bookings` | `vw_client_booking_check` | 客戶本人在各分院已預約、還沒開始（`started_at >= 現在`）的課，依時間排序；欄位 `booking_id`、`client_name`、`clinic_name`（時段所在分院）、`list_name`、`employee_name`、`started_at`、`ended_at`，不回傳 `line_id`、`client_id` | ✅

### 4-5. Docker

只有後端 API 包成 image：前端 `vite build` 是靜態檔，放 S3 + CloudFront；資料庫用 RDS 或官方的 `mcr.microsoft.com/mssql/server`，都不需要自己的 image。EC2 上也不放 Nginx：HTTPS、壓縮、路徑分流由 CloudFront 做，只讓 CloudFront 進來由 Security Group 加上來源檢查（下面）做（討論見 `blueprint_revised.md` 第 10 節）。

- **image**（`backend/Dockerfile`）：`python:3.13-slim-bookworm` + Microsoft ODBC Driver 18（另裝 `libgssapi-krb5-2`，沒裝的話第一次連線時 driver 載入失敗）+ `requirements.txt` + `app/`，約 250 MB。以 uid 10001 的非 root 使用者執行；`uvicorn app.main:app`，worker 數由 `WEB_CONCURRENCY`（預設 2）決定。換更大的機器不要直接設成 vCPU 數：這個 app 大部分時間在等資料庫，瓶頸通常在資料庫（RDS db.t3.small、Express 版最多 4 核），worker 越多只是同時打到資料庫的連線越多。先用壓力測試（k6、Locust）看 API 容器與資料庫的 CPU：API 的 CPU 滿、資料庫還閒才加 worker；資料庫滿了要先改 SQL 或升級資料庫。要擴充優先加機器（ALB 後面多個容器），不是換大機器。
- **連線池**：`db.py` 的 `pyodbc.pooling = True` 在 Windows 直接生效，Linux 的 unixODBC 還要在 `/etc/odbcinst.ini` 加 `[ODBC] Pooling=Yes`（Dockerfile 已加），否則每個請求都重新連線（TCP + TLS + 登入）。本機實測每次查詢 198 ms → 1.3 ms。driver 區段設 `CPTimeout=60`：閒置超過 60 秒的連線不再沿用。資料庫端把連線斷掉（實測 `KILL` 掉所有 `booking_app_api` 的 session）後，下一個請求照常成功，不會拿到壞掉的連線。
- **設定**全部在執行時以環境變數帶入（`config.py` 本來就讀環境變數，沒有 `.env` 也可以），image 裡沒有任何機密。`AUTH_MODE` 預設 `jwt`，正式環境不設 dev。
- **時區**：`TZ=Asia/Taipei`。`deps.py` 以 `date.today()` 判斷在職，容器預設 UTC 會在每天 0–8 點差一天。
- **HEALTHCHECK**：每 30 秒打 `/api/health`（會查一次資料庫）；有設 `ORIGIN_SECRET` 時帶同一個 header。
- **來源檢查**（`ORIGIN_SECRET`，`main.py` 的 middleware）：有設定時，沒帶或不符 header `X-Origin-Verify` 的請求一律 403「請透過正式網址連線」，包括 `/auth/login`、`/health`。CloudFront 的 origin 設同一個自訂 header。CloudFront 的 IP 範圍所有 distribution 共用，Security Group 只限 IP 擋不住別人的 distribution。本機留白 = 不檢查。
- **本機**（`docker-compose.yml`）：設定讀 `backend/.env`，再以 `backend/.env.docker` 覆蓋。容器是 Linux，不能用 Windows 驗證：SQL Server 要開混合驗證與 TCP 1433，以 `booking_app_api` 連 `host.docker.internal,1433`，所以本機就會用到正式環境的權限帳號。
- **CloudFront → EC2 這段走 HTTP**（已知取捨）：這段經過外部網路、未加密，但大部分走 AWS 骨幹。要改成 HTTPS，EC2 上要有綁網域的憑證（Nginx 或 Caddy + Let's Encrypt，以 Cloudflare DNS 驗證），展示專題先不做。

### 4-6. 不用 AWS 的部署：Firebase Hosting + Cloudflare Tunnel

**這個 repo（`Herbage-bit/booking_CRM_system_firebase`）是原專案 `Herbage-bit/booking_CRM_system`（走 AWS）的部署版**，Firebase / Tunnel 的改動只在這裡、不回推原專案。remote：`origin` = 這個 repo，`upstream` = 原專案（push 已停用）。原專案有新功能時：`git fetch upstream` 後 `git merge upstream/main`，再 push。

與 AWS 方案並存：前端放 Firebase Hosting，後端容器跑在自己的電腦，由 Cloudflare Tunnel 提供 HTTPS 的 API 網址。程式只差在打包時的 `VITE_API_BASE_URL` 與後端的 `CORS_ORIGINS`，AWS 方案照舊（`VITE_API_BASE_URL` 留白）。

- **前端連 API 的方式**：Firebase Hosting 的 rewrite 只能轉給 Cloud Functions / Cloud Run，不能把 `/api` 轉到外部網址（redirect 不會帶著 POST 與 `Authorization`），所以前端改成直接連 API 網址，跨網域呼叫。`src/api/client.ts` 的 `API_BASE_URL`（取自 `VITE_API_BASE_URL`，只寫到網域、不含 `/api`）加在每個請求前面，LIFF（`src/liff/api.ts`）共用同一個值；留白 = 同源 `/api`（本機 Vite 代理、AWS 的 CloudFront）。
- **CORS**：後端 `CORS_ORIGINS` 填前端網址（例如 `https://<專案>.web.app,https://<專案>.firebaseapp.com`，有自訂網域也要加）。token 放在 `Authorization` header、不用 cookie，不需要 `allow_credentials`；每個帶 token 的請求會先有一次 OPTIONS 預檢。
- **後端設定**：`AUTH_MODE=jwt`（tunnel 是公開網路，`dev` 會讓任何人以 `X-Dev-Employee-Id` 冒充員工）；`ORIGIN_SECRET` 留白（那是 CloudFront 帶的 header，瀏覽器直連時帶不了，寫進前端等於公開）。
- **Google 登入 / LIFF**：Google OAuth client 的「已授權的 JavaScript 來源」加上 Firebase 網址；LIFF 的 Endpoint URL 設為 `https://<前端網址>/liff.html`（Firebase 本來就是 HTTPS），Scopes 要勾 `openid`（否則拿不到 ID token）。後端 `LINE_CHANNEL_ID` 填 LINE Login channel 的 Channel ID，`CLIENT_DB_CONNECTION_STRING` 用 `booking_client_api`；GitHub Variables 的 `VITE_LIFF_ID` 填 LIFF ID。
- **`frontend/firebase.json`**：發布 `dist`；`/liff`、`/liff/**` → `liff.html`，其他路徑 → `index.html`（員工後台用 `BrowserRouter`，重新整理任何頁面都要回到 index.html）；已存在的檔案優先於 rewrite，所以 `/liff.html` 直接回傳。`/assets/**`（檔名帶 hash）快取一年，HTML 設 `no-cache`，部署後馬上拿到新版。
- **CD**（`ci.yml` 的 `deploy-frontend`）：push main、前端 / 資料庫與後端 / Docker 三個檢查都通過後，以 repo Variables 的 `VITE_API_BASE_URL`、`VITE_LIFF_ID` 打包，用 `FirebaseExtended/action-hosting-deploy` 部署到 live channel。PR 不部署；沒設 `FIREBASE_PROJECT_ID` 時整個 job 略過；`VITE_API_BASE_URL` 不是 `https://` 開頭就擋下。需要 Secrets `FIREBASE_SERVICE_ACCOUNT`（service account 金鑰 JSON）與 Variables `FIREBASE_PROJECT_ID`、`VITE_API_BASE_URL`、`VITE_LIFF_ID`。`VITE_` 的值會寫進前端 JS，本來就公開，放 Variables。
- **手動部署**（第一次或不經 CI）：複製 `frontend/.env.example` 為 `frontend/.env.production.local` 填好網址，`npm --prefix frontend run build`，再於 `frontend/` 執行 `npx firebase-tools deploy --only hosting --project <專案 ID>`。
- **限制**：只有前端是自動部署；後端改了程式要在自己的電腦 `docker compose up -d --build`，migration 也手動跑。電腦關機時 API 就停了，展示前確認 Docker 與 cloudflared 都設成開機啟動。
- **Cloudflare Tunnel**：`docker-compose.yml` 的 `tunnel` 服務（`cloudflare/cloudflared`，`profiles: ["tunnel"]`，平常的 `docker compose up` 不會啟動）。cloudflared 主動連出到 Cloudflare，主機不用開對外的 port，也不用另外裝 cloudflared 或 Windows 服務。
  - Zero Trust → Networks → Tunnels 建立 tunnel（環境選 Docker），只取安裝指令裡 `--token` 後面那串，寫在專案根目錄的 `.env`（`TUNNEL_TOKEN=`，不進 git）。compose 自動讀根目錄的 `.env` 來替換 `${TUNNEL_TOKEN}`，只把這一個變數交給容器（不用 `env_file`）。
  - 啟動：`docker compose --profile tunnel up -d`；停止也要加 `--profile tunnel`。log 出現 `Registered tunnel connection` 就是連上了，建立頁面要等連上才能按 Continue。
  - Published application（Public Hostname）：`booking-api.herbage.dev`，Service URL `http://api:8000`（compose 的服務名稱；cloudflared 在自己的容器裡，不能寫 `localhost`）。DNS 的 CNAME 由 Cloudflare 自動建立。
  - 驗證：`curl https://booking-api.herbage.dev/api/health` 回 200。

---

## 5. 前端設計

### 5-1. 版面

左側選單：預約排程（日曆）、客戶、每日結帳、報表、員工管理（只限管理員）。右上角：分院切換（只有管理員能切換，其他員工固定自己的分院）、登入者姓名（分院・職位）、登出。沒登入時顯示登入頁（帳號、密碼）。

### 5-2. 預約排程（日曆，主畫面）

- **同一張日曆放整間分院所有治療師的時段**，用顏色區分治療師；同時段的多筆並排顯示。預設週檢視（週一開始），可切換日檢視；一小時 96px。
- **治療師標籤**（日曆上方）兼圖例與篩選：「全部」＝不篩選；點治療師只看選中的（可多選），再點一次取消。標籤是這段期間在這間分院上班的治療師（到職前、離職後不列），分院裡若有已轉調治療師的時段也會補上。一次查整間分院的時段，篩選在前端做。
- **頁首與工具列**（不用 react-big-calendar 內建的工具列，`toolbar={false}`）：卡片標題「預約排程」，旁邊是這段期間（套用治療師篩選後）各狀態的時段數；右上角「開設時段」。下一列左邊是前一天 / 週、今天、下一天 / 週與跳日期的 DatePicker，中間大字的日期範圍，右邊日 / 週切換（`Segmented`）與重新整理。重新查詢超過 200ms 時日曆淡出並顯示 Spin。
- 時段內容：時間、治療師，接著已預約顯示客戶姓名，完課顯示客戶姓名與「完課」，可預約、未到課只顯示狀態；格子窄時每行用 … 截斷。滑鼠移上去 0.3 秒顯示 Popover（日期時間、治療師、狀態、客戶、療程，左邊治療師色條；週檢視放右邊、日檢視放上面），點下去開抽屜時收起；不用瀏覽器原生的 title 提示。時段框有淡陰影，滑鼠移上去微微浮起。
- 主題色 `#0066FF`。系統名稱「自費物理治療預約與客戶管理系統」（側邊欄分兩行：小字「自費物理治療」、大字「預約與客戶管理系統」）；上排（系統名稱與頂端列）用主題藍，側邊欄深藍 `#0b2f6b`、選中項目主題藍（`main.tsx` 的 Layout / Menu token）。側邊欄可收合（頂端列左邊的按鈕；收合後寬 72px 只留圖示，狀態存 localStorage `crm.siderCollapsed`），展開寬 240px；選單字 16px、每項高 48px。全域圓角 8px；內容區的卡片圓角 12px、標題列高 60px，加淡邊框與柔和陰影（`index.css` 的 `.app-content .ant-card`）。表格表頭淡灰底、不要欄位分隔線，滑過的列淡藍（`main.tsx` 的 Table token）。
- **顏色代表治療師，狀態只看框裡的文字**：每位治療師一個固定顏色（`src/lib/therapistColors.ts`，12 色盤依 `employee_id` 取色，換天、換分院都不變）。
  - 每種狀態都用同一種框：治療師顏色的淡底 + 左邊色條，日曆上方不放狀態圖例。已經結束（結束時間早於現在）或已完課的時段反灰：灰底灰字，左邊留淡化的治療師色條。已取消不顯示在日曆上（見下一點）。`no_show` 畫面上叫「未到課」。
- 日期列（上方）與時間欄（左側）用中性灰底，和白底的預約區分開；今天的日期用主題色文字與底線標示。週六、週日的日期標題用紅字、整欄淡灰底。整點格線實線、半小時淡虛線；現在時間的紅線左端有圓點。
- **日曆不顯示已取消的時段**：V010 之後 `canceled` 只剩員工取消（撤掉空時段、治療師請假），客戶取消會回到可預約、紀錄在操作歷程。日曆查詢時以 `status` 只取 pending、booked、completed、no_show。治療師取消了哪位客戶的課，之後在客戶頁的預約紀錄查。
- 營業時間 08:00–24:00：開時段、改期的開始時間 08:00–23:45，時段必須在 24:00 前結束（不跨日），表單會擋並顯示「結束時間不能超過 24:00」。結束在 24:00 的時段，DB 存的是隔天 00:00，畫面一律顯示 24:00。
- 點空白處或拖曳一段時間 → 開設時段（帶入點選的時間，拖曳時帶入長度；只篩選一位治療師時帶入該治療師，否則在對話框裡選）；右上角「開設時段」按鈕也可以開。
  - 單一時段：治療師、日期、開始時間（15 分鐘一格）、長度（30–120 分鐘）。
  - 批次開設：日期範圍 × 星期幾 × 多個開始時間，一次最多 100 個；過去的時間自動略過，重疊的會失敗並逐筆列出原因。
- 點任何時段 → 詳情抽屜：狀態、時間、治療師、客戶、療程（已用 / 剩餘堂數）、約課 / 完課 / 取消時間，下方是操作歷程。
  - 可預約：約課（搜尋客戶 → 選可用的購買紀錄 → 確認）、改期、撤掉時段。
  - 已預約：完課、未到課、改期、換療程、客戶取消（同一個時段回到可預約，取消紀錄留在操作歷程）、治療師取消。
  - 完課、未到課、已取消：只能看，沒有操作。
  - 完課的時段多一個「治療紀錄」區塊（在操作歷程上面）：上方唯讀顯示目前的完整紀錄（每段開頭的 `[時間 操作者]` 用灰色小字），下方輸入框只寫這次要補的內容，存檔後接在後面；寫過就不能改或刪，只能再補充。操作歷程裡這種 log（`update`、原因「寫治療紀錄」）顯示成「寫治療紀錄」。
- 按鈕依時間規則停用，滑鼠移上去顯示原因（例如時段開始後不能取消、還沒開始不能記未到課），最終仍以 SP 檢查為準。
- 操作歷程比較相鄰兩筆 log 的快照，顯示「治療師 A → B」「時間 X → Y」「療程 A → B」，以及原因與系統備註。
- 改期可以改派到其他分院的治療師（依分院分組顯示）；時段的分院由 SP 依新治療師重寫。

### 5-3. 客戶

- 側邊欄「客戶」展開成「客戶列表」（`/clients`，客戶頁也歸在這裡）、「療程管理」（`/purchases`）與「治療紀錄」（`/therapy-records`）。「每日結帳」（`/settlements`）是獨立的選單項目，見 5-6。
- 客戶列表、客戶頁、療程管理、治療紀錄與報表頁包在 `LargeUI` 裡（`App.tsx` 的路由）：字級 14 → 16、標籤 15，按鈕、輸入框、表格等元件預設 large；在這兩頁開的對話框、抽屜也一起放大，日曆頁不受影響。各頁不寫死 small / middle，大小由 `LargeUI` 決定。
- **病歷號 = `client_id`**：建檔時由資料庫編號、之後不變，不另開欄位。`IDENTITY` 遇到 rollback 會跳號，所以病歷號可能不連續；同一個人在別的分院重新建檔會是另一個病歷號（客戶依分院隔離）。之後若要有格式的病歷號（例如分院代碼 + 流水號）再另加欄位。
- 列表（`/clients`）：只列頂端選的分院的客戶（客戶依分院隔離），搜尋姓名、電話、email 或病歷號（輸入停 300ms 才查），依病歷號小到大，最多 100 筆；顯示病歷號、姓名（前面圓形頭像，取姓名第一個字，依病歷號取色）、性別、年齡、初診日、LINE 綁定狀態（綠色勾勾標籤）；標題旁顯示共幾位（100 位時顯示「前 100 位」）。點一列進客戶頁。新增客戶的分院 = 目前分院。
- 新增 / 編輯對話框：姓名、電話、性別、email、生日、初診日（不可早於生日、不可晚於今天）；email 只擋明顯打錯的格式，與 SP 檢查一致；重複電話、email 由 SP 擋下並顯示訊息。
- 客戶頁（`/clients/:id`）：
  - 頁首：大頭像、姓名、分院與 LINE 綁定標籤，下一行是病歷號・性別・年齡・初診日；下方基本資料只放頁首沒有的（電話、email、生日），可編輯。
  - 購買紀錄：療程、購買時間、已用 / 總堂數、剩餘、狀態（使用中、已用完、已退費；已退費滑鼠移上去看時間與原因）。購買療程只列販售中的療程，顯示堂數、價格、單堂價。退費一律全額退，對話框顯示退還金額，原因選填；購買與退費對話框都有選填的時間（`PastTimePicker`，留白 = 現在，補登過去的紀錄時再選；不能選未來，退費不能選購買日以前）；已用過堂數（約課或完課）時退費按鈕停用（有完課 50805 不能退，只有已預約 50804 要先取消），滑鼠移上去看原因。
  - 預約紀錄分兩頁：「預約」是這位客戶的所有時段（新到舊，`canceled` 在這裡一定是治療師取消），點一列開和日曆相同的詳情抽屜，可直接完課、取消等；「客戶取消」列出原時段、取消時間、操作者、原因。
- 療程管理（`/purchases`）：頂端選的分院的客戶的購買紀錄，切換「購買紀錄」「退費紀錄」。
  - 篩選：客戶姓名、電話或病歷號、療程（含停售）、狀態（只在購買紀錄：使用中、已用完、已退費）、日期區間（購買紀錄篩購買時間、退費紀錄篩退費時間），最多 500 筆、新到舊。
  - 購買紀錄：購買時間、病歷號、客戶（點了進客戶頁）、電話、療程、金額、已用 / 總堂數、剩餘、狀態、經手人、退費按鈕（規則同客戶頁）。
  - 退費紀錄：退費時間、病歷號、客戶、電話、療程、金額、已完課 / 總堂數（退費前要先取消已預約、退費後不能再約，已用堂數就是完課堂數）、原因、經手人、購買時間。
  - 購買療程：先在這間分院搜尋客戶，再選療程。
- 治療紀錄（`/therapy-records`）：一位客戶一張卡片（`GET /clients/therapy-records`，最近完課的排前面），搜尋方式同客戶列表（這間分院、姓名、電話、email 或病歷號），可切換「全部」「有未填寫」，標題旁顯示共幾位、幾位有未填寫。點卡片進該客戶的治療紀錄頁（`/therapy-records/:id`；客戶頁右上角的「治療紀錄」也會到這裡）。
  - 卡片：頭像、姓名、病歷號・性別・年齡，右上角「N 堂未填寫」（橘）或「都已填寫」（綠）；中間是最新一筆有寫的紀錄：時間・治療師（治療師顏色圓點）・療程，內容只放最後補充的那一段（最多 4 行，`lib/therapyRecord.ts` 的 `splitRecord` 依每段開頭拆開），下面小字是那段的時間與操作者；沒有紀錄時顯示「還沒有寫過治療紀錄」或「還沒有完課的課程」。底下是完課堂數、最近完課日期。
  - 上方是客戶的病歷號、性別、年齡、初診日，右上角「客戶資料」回客戶頁。
  - 下方每一堂完課一張卡片（新到舊）：時間、治療師、療程（在別的分院上的課另外標分院）、已填寫 / 未填寫標籤，以及完整紀錄。可切換「全部」「未填寫」，標題列顯示共幾堂、幾堂未填寫。
  - 寫法同詳情抽屜（共用 `TherapyRecord`），差別是輸入框先收起來，按「寫紀錄」或「補充紀錄」才打開、可取消，避免一頁很多個輸入框。
  - 治療紀錄頁右上角「新增治療紀錄」：畫面中間跳出對話框（`NewTherapyRecordModal`），依序選客戶（這間分院）、治療日期（只列已完成的課，新到舊，標已填寫 / 未填寫），再寫紀錄；那堂課已有紀錄時一併顯示，新寫的接在後面（同 `TherapyRecord`）。存檔後關閉對話框。不需要新的 API。

### 5-4. 員工管理

- 側邊欄「員工管理」（`/employees`）只有管理員看得到；非管理員直接開網址顯示 403 畫面。後端的員工詳細資料與寫入也只限管理員（4-4）。
- 列表：所有分院的員工（一次讀完，篩選在前端做）。篩選分院（預設頂端列目前的分院，可選全部分院）、狀態（在職 / 已離職 / 全部；離職日當天起算已離職，與登入規則相同），搜尋姓名、帳號、email、電話。顯示編號、姓名與帳號（同一欄，前面頭像；治療師用預約排程上的顏色）、職位（管理員藍色標籤）、分院、聯絡方式（email、電話兩行）、性別、到職日、狀態（在職、預定某日離職、已離職（日期））；編輯、重設密碼只放圖示（滑鼠移上去顯示說明），1440px 寬不用水平捲動。標題旁顯示共幾位。
- 新增：姓名、性別、職位、所屬分院（營業中的分院，預設篩選中的分院）、登入帳號、初始密碼與確認、email（必填）、電話（選填）、生日、到職日（可以是未來）。密碼至少 8 個字元、最多 72 bytes（bcrypt 的上限，中文字一個 3 bytes），前後端同樣檢查。
- 編輯：同新增，但帳號不能改、沒有密碼欄，多一個離職日（清空 = 在職 / 撤銷離職）。轉調分院只影響之後新開的時段；員工目前的分院已停業時仍列在選單上（標「已停業」）。離職日之後還有已預約的時段由 SP 擋下（51115）並顯示訊息。編輯自己時提醒改成員工職位就不能再管理員工、登記今天離職會立刻登出，儲存後重新讀取登入者資料（`/auth/me`）。
- 重設密碼：新密碼與確認；已離職的員工停用。提醒已登入的裝置在登入到期前仍可使用。

### 5-5. 報表

- 業績：期間（預設本月，快速選本月 / 上月 / 近 30 天 / 今年，最多 366 天）、分院、治療師（含已離職）篩選；依治療師 / 分院 / 療程 / 日期分組。上方三個數字是合計（抽成、營收、堂數）；長條圖一次只畫一個指標（可切換，單一 y 軸），依日期分組時補上沒有完課的日子；下方表格列出每組數字與抽成占比。
- 分院營收：期間（預設本月，快速選本月 / 上月 / 近 3 個月 / 今年，最多 366 天）、分院篩選；依分院 / 療程 / 月份分組。上方三個數字是淨營收、銷售額（筆數）、退費（筆數）；長條圖一次只畫一個指標（淨營收、銷售額、退費，退費畫成正的金額），依月份分組時補上沒有異動的月份；下方表格列出每組購買筆數、銷售額、退費筆數、退費、淨營收。
- 續課率：截止日（當天也算）、療程、分院（只算這間分院的客戶，並只列這間分院的治療師）篩選。上方是整體續課率、續課客戶數、有效購買的客戶數；橫條圖是各治療師的續課率（沒有客戶的治療師只出現在表格），0% 留 2px 短條標出「是 0，不是沒資料」。
- 圖表：單一系列用藍色 `#257de0`，格線與軸線用淺灰；軸與數字標籤 14px；文字不用系列色；滑鼠移上去顯示數字。
- 上方的數字是數字卡（`StatTile`，`.stat-grid` 自動排列）：左邊彩色圖示與淡色漸層底，只是區分用，和圖表顏色無關。三個分頁標籤前有圖示。
- 退費金額一律以絕對值顯示（退費 0 時不會出現「$-0」）。

### 5-6. 每日結帳

- 側邊欄「每日結帳」（`/settlements`），包在 `LargeUI` 裡；分院是頂端列選的分院（客戶的所屬分院，同營收）。
- 上方：日期（預設今天，不能選未來，「今天」按鈕跳回今天）；三個數字是購買（筆數）、退費（筆數）、應收金額（購買 − 退費）。只算購買與退費，不算完課。
- 還沒結帳：「確認金額無誤」（再確認一次）存短少 0；「金額不符」跳出輸入框填少了多少錢（至少 1 元，顯示實收），送出後存起來。一天只能結一次，結過不能改。
- 已結帳：顯示金額無誤（綠）或短少金額與實收（紅）、結帳時間與結帳人。結帳後當天又有購買或退費時，另外提醒目前應收與結帳時的金額不同（系統金額記的是結帳當下的金額）。
- 中間是當天的收款明細：時間、類型（購買 / 退費）、客戶、療程、金額（退費為負數）、經手人。
- 下方「結帳紀錄」列出這間分院的結帳（新到舊）：日期、系統金額、短少、實收、結果、結帳人、結帳時間；點一列切到那一天。

### 5-7. 客戶（LINE LIFF）

- 第二個入口 `liff.html`（`src/liff/`），與員工後台分開打包：不載入員工的登入、路由、日曆與報表，客戶只下載自己那包。開發時開 `http://localhost:5173/liff.html`。
- 只有兩個畫面，不用路由（也不用網址子路徑：CloudFront 對找不到的路徑會回員工後台的 `index.html`）：
  - **綁定**（`GET /me` 回 `bound = false` 時）：輸入電話與姓名 → `POST /bind`（`usp_bind_client_line`）。電話送出前只留數字；錯誤顯示後端訊息（51404 等）。
  - **我的預約**：「〇〇〇 您好」與本人有資料的分院；即將到來的預約卡片（日期、時間、療程、分院、治療師），今天的標「今天」；提示更改或取消請聯絡診所。
- 後端 API（`routers/liff.py`；型別在 `src/liff/api.ts`）：`GET /api/liff/me`（`bound`、`client_name`、`clinic_names`）、`POST /api/liff/bind`（`phone`、`client_name` → `bound_count`）、`GET /api/liff/bookings`（`vw_client_booking_check`，只回還沒開始的）。請求帶 LINE ID token（`Authorization: Bearer`），`line_id` 由後端驗證後取得，前端不送（4-3）。
- **LIFF SDK**（`@line/liff`，`identity.ts`）：`main.tsx` 在 render 前先開始 `liff.init({ liffId: VITE_LIFF_ID, withLoginOnExternalBrowser: true })`（不等結果，LIFF 要儘早處理網址上的登入參數），第一次呼叫 API 時才等它完成；SDK 以動態 import 載入（另一個檔案，假資料模式不會下載）。
  - 在 LINE App 裡開啟會自動登入；在一般瀏覽器開啟會導到 LINE 登入頁，登入後回到這頁（`liff.isLoggedIn()` 仍是 false 時再呼叫 `liff.login()`）。
  - 每次呼叫 API 以 `liff.getIDToken()` 取 token；一般瀏覽器裡 token 快過期（`getDecodedIDToken().exp`）時先登出再登入一次。LINE App 裡每次開啟都會拿到新的 token，過期時後端回 401，畫面顯示「LINE 登入已過期，請關閉頁面後重新開啟」。
  - `liff.init` 失敗（LIFF ID 錯、不是從 Endpoint URL 開啟）、沒設定 `VITE_LIFF_ID` 時顯示錯誤與「重新載入」，不會停在載入中。
- **開發模式**預設用 `mock.ts` 的假資料（測試帳號 0912345678／王小明，頁尾可重設綁定），不載入 LIFF SDK、不打後端；設 `VITE_LIFF_MOCK=false` 改走 LIFF SDK + 後端。正式打包（`import.meta.env.DEV = false`）一律走 LIFF + 後端，假資料不會進 bundle。
- **還沒有網域時的實機測試**：LIFF 的 Endpoint URL 必須是 HTTPS，本機的 `http://localhost` 不能登入。用 cloudflared 的臨時 tunnel（trycloudflare，不用 Cloudflare 帳號、不用設定檔）把 Vite dev server 暫時變成 HTTPS 公開網址，設成 Endpoint URL；測完關掉 tunnel，專案的檔案（含 `vite.config.ts`）都不用改。
  1. 安裝 cloudflared（只裝一次）：`winget install --id Cloudflare.cloudflared`。
  2. 後端 `backend/.env`：`LINE_CHANNEL_ID=2009314192`；`CLIENT_DB_CONNECTION_STRING` 填 `booking_client_api`（要測 RLS 與權限；暫時用 Windows 驗證也能跑，但 RLS 不過濾）；**`AUTH_MODE=jwt`**：tunnel 是任何人都連得到的公開網址，Vite 會把 `/api` 轉給後端，dev 模式下帶 `X-Dev-Employee-Id` 就能讀寫所有員工 API。啟動後端。
  3. 前端 `frontend/.env.local`（不進 git）：`VITE_LIFF_ID=2009314192-pYpbCwgr`、`VITE_LIFF_MOCK=false`。啟動 `npm --prefix frontend run dev`。
  4. 開 tunnel：`cloudflared tunnel --url http://localhost:5173 --http-host-header localhost:5173`，畫面會印出 `https://<隨機名稱>.trycloudflare.com`。`--http-host-header` 把轉進來的 Host 改回 `localhost:5173`：Vite 只接受 localhost 的 Host（`server.allowedHosts`），這樣不用改 `vite.config.ts`（熱更新可能連不上，改完程式手動重新整理）。
  5. [LINE Developers Console](https://developers.line.biz/console/) → LINE Login channel `2009314192` → LIFF → `2009314192-pYpbCwgr`：Endpoint URL 改成 `https://<隨機名稱>.trycloudflare.com/liff.html`；Scopes 要勾 `openid`（沒有它 `getIDToken()` 會是 null）。channel 還在「開發中」時，只有 channel 的管理員與 Roles 裡加的 tester 能登入。
  6. 手機 LINE 開 `https://liff.line.me/2009314192-pYpbCwgr`（傳給自己再點），或用電腦瀏覽器開同一個網址（會先導到 LINE 登入）。用 seed 的客戶測綁定（例如客戶 2：0912015838／林志豪，有之後的預約）。
  7. 測完：`Ctrl+C` 關掉 cloudflared（網址立刻失效，下次是新的網址，要再改一次 Endpoint URL）；`.env.local` 拿掉 `VITE_LIFF_MOCK=false` 回到假資料；`backend/.env` 視需要改回 `AUTH_MODE=dev`。測試時綁定的 `line_id` 會留在本機資料庫，要清掉就重灌 seed（`reset_mock_data.sql` + `seed_mock_data.sql`）。

---

## 6. 實作步驟

每一步完成後更新本文件第 8 節，並實際在瀏覽器操作確認。

| # | 內容 | 狀態 |
|---|---|---|
| 1 | 專案骨架：`.gitignore`、backend（venv、FastAPI、DB 連線、錯誤處理、操作者）、frontend（Vite、Ant Design、Router、Query、/api 代理）、`.claude/launch.json` | ✅ |
| 2 | 基本資料 API 與版面（選單、分院切換、操作者切換） | ✅ |
| 3 | 日曆讀取：`GET /bookings`，日檢視、週檢視（所有治療師同一張，顏色區分、可篩選） | ✅ |
| 4 | 預約操作：開時段（含批次）、約課、完課、爽約、取消、改期、換療程、操作歷程 | ✅ |
| 5 | 客戶 CRM：列表、建檔、修改、購課、退費、預約紀錄 | ✅ |
| 6 | 報表：業績、續課率 | ✅ |
| 7 | 收尾：pytest、完整流程驗證、重灌 seed、更新文件 | 日曆部分 ✅ |
| 8 | CI：GitHub Actions 在 PR 與 main 上跑前端檢查、從空資料庫建 schema + seed + pytest | ✅ |
| 9 | 登入：`POST /auth/login`、`GET /auth/me`、JWT、所有 API 要登入、登入頁、登出；取代開發模式的操作者切換 | ✅ |
| 10 | 分院資料隔離：後端依登入者的分院篩選與擋寫入，不相信前端傳的 `clinic_id`；管理員看全部分院 | ✅ |
| 11 | 員工管理（只限管理員）：員工列表、新增（設定初始密碼）、編輯（轉調分院、登記離職）、重設密碼 | ✅ |
| 12 | Google 登入（白名單 = 員工 email），`GOOGLE_CLIENT_ID` 留白時不啟用 | ✅（尚未啟用） |
| 13 | 資料庫帳號：login `booking_app_api` / user `app_api`（員工後台，只授權後端用到的 view / function / SP）、login `booking_client_api` / user `client_api`（LIFF，受 RLS 限制）；後端改用 `booking_app_api` 連線 | ✅（本機；AWS 部署時再建） |
| 14 | 新增治療紀錄對話框（治療紀錄頁）；每日結帳（DB V013：`daily_settlement`、`usp_settle_daily`、`vw_daily_settlement_details`） | ✅ |
| 15 | 客戶 LIFF：第二個入口 `liff.html`，綁定與我的預約兩個畫面；LIFF SDK（`liff.init`、LINE 登入、ID token）；後端 `/api/liff`（LINE verify API 驗證 ID token、`booking_client_api` + RLS、`vw_client_line_profile`）（見 4-3、5-7） | ✅（本機：pytest 以 mock 驗證 token、瀏覽器測假資料模式；LINE 實機登入用 tunnel 測，見 5-7） |
| 16 | 後端 Docker 化：`backend/Dockerfile`、`docker-compose.yml`、來源檢查 `ORIGIN_SECRET`、CI 建 image（見 4-5） | ✅（本機；推 ECR 與部署在 AWS 階段） |
| 17 | 不用 AWS 的部署（見 4-6）：前端 Firebase Hosting + CI 自動部署、後端 Cloudflare Tunnel | 前端設定與 CD ✅（待設定 Firebase 專案與 GitHub Secrets / Variables）；Tunnel ✅ |

### 本機啟動

```powershell
# 第一次：建立 venv、安裝套件、複製設定
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
Copy-Item backend\.env.example backend\.env
npm --prefix frontend install

# 啟動（兩個終端機）
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --port 8000 --reload
npm --prefix frontend run dev        # http://localhost:5173

# 測試
cd backend; .venv\Scripts\python.exe -m pytest

# 後端改用容器跑（第一次先 Copy-Item backend\.env.docker.example backend\.env.docker 並填密碼；見 4-5）
docker compose up -d --build         # http://localhost:8000，與 venv 的 uvicorn 擇一
docker compose logs -f api
docker compose down

# 重建所有 function / view / SP（改了 repeatable 之後）
./db/deploy.ps1
# 套用新的 migration，再重建 function / view / SP
./db/deploy.ps1 -Migrations V012_xxx.sql
```

**CI**（`.github/workflows/ci.yml`，PR 到 main 與 push main 時執行）：
- 前端：`npm ci` → `npm run build`（`tsc -b` + `vite build`）→ `npx oxlint`。
- 資料庫與後端：起 SQL Server 2025 容器（定序 `Chinese_Taiwan_Stroke_CI_AS`、時區台北），以 `db/deploy.ps1 -Seed` 從空資料庫建出全部物件並灌 seed；再跑一次，重建所有 repeatable 並重跑這個 PR 新增或修改的 migration，確認可重複執行；最後跑 pytest。舊的 migration 不整批重跑（例如 V002 引用的 `booking.operator` 在 V005 已刪除）。SA 密碼每次隨機產生，不進 repo。
- pytest 在 CI 設 `REQUIRE_DB=1`：連不上資料庫算失敗，不會因為全部略過而顯示通過。
- 後端 image：`docker build` 後啟動容器（不接資料庫），檢查 API 有回應、ODBC Driver 18 已安裝且相依的函式庫齊全、連線池已打開、時區是台北、不是 root。推到 ECR 留到部署（CD）再做。
- 部署前端（只在 push main、上面三個都通過時）：以 repo Variables 的 API 網址打包，部署到 Firebase Hosting（4-6）。沒設定 `FIREBASE_PROJECT_ID` 時略過。

API 文件：後端啟動後開 `http://localhost:8000/docs`。

**測試方式**：pytest 測錯誤代碼解析與讀取類 API；寫入類流程在瀏覽器實際操作。寫入會改到本機 `booking_sys` 的資料，驗證完以 `reset_mock_data.sql` + `seed_mock_data.sql` 重灌。

### 正式部署時要改的地方

程式碼不用改，只改下面的網址、環境變數與資料庫帳號。`<網域>` 是正式網址（CloudFront 的網域或自己的網域），前端與 API 同源（CloudFront 把 `/api/*` 轉給後端）。

| # | 在哪裡 | 改什麼 | 值 / 說明 |
|---|---|---|---|
| 1 | LINE Developers Console → LINE Login channel `2009314192` → LIFF `2009314192-pYpbCwgr` | Endpoint URL | `https://<網域>/liff.html`（取代測試時的 trycloudflare 網址） |
| 2 | 同上 | Scopes、channel 狀態 | Scopes 要有 `openid`（ID token 要用）；channel 從「開發中」改成「公開」（Published），否則只有管理員與 tester 能登入 |
| 3 | 給客戶的連結（圖文選單、訊息） | LIFF 網址 | `https://liff.line.me/2009314192-pYpbCwgr`，不用改；LINE 會開到 Endpoint URL |
| 4 | 前端打包的環境（CI 或本機 `frontend/.env.production.local`） | `VITE_LIFF_ID` | `2009314192-pYpbCwgr`。打包時寫進程式，改了要重新 build、上傳 S3。`VITE_LIFF_MOCK` 不用設（正式打包一律不用假資料） |
| 5 | 後端環境變數（SSM Parameter Store → EC2 的 compose） | `LINE_CHANNEL_ID` | `2009314192`。留白 = `/api/liff` 全部 404 |
| 6 | 同上 | `CLIENT_DB_CONNECTION_STRING` | `Driver={ODBC Driver 18 for SQL Server};Server=<RDS 或資料庫 EC2>;Database=booking_sys;UID=booking_client_api;PWD=<密碼>;Encrypt=yes;TrustServerCertificate=<依憑證>;`。一定要設：沒設會沿用員工的 `booking_app_api`，LIFF 全部 500 |
| 7 | 同上 | `DB_CONNECTION_STRING`、`AUTH_MODE`、`JWT_SECRET`、`ORIGIN_SECRET` | 員工後台原本就要設：`booking_app_api`、`AUTH_MODE=jwt`（不可 dev）、各自產生的金鑰 |
| 8 | 同上 | `CORS_ORIGINS` | 前端與 API 同源，可以留白；要設就填 `https://<網域>`（不要留 `http://localhost:5173`） |
| 9 | 資料庫（RDS / 資料庫 EC2） | 帳號與權限 | 以 master user 跑 `db/security/setup_logins.sql`（`APP_API_PASSWORD`、`CLIENT_API_PASSWORD` 用新產生的密碼，放 SSM）；`deploy.ps1` 建好 `vw_client_line_profile` 與 RLS（`rls_client.sql`）。資料庫從備份還原的也要重跑 `setup_logins.sql` |
| 10 | CloudFront | `/api/*` 的 behavior | 要把 `Authorization` header 轉給後端（員工 API 本來就需要），不要快取；origin 加 `X-Origin-Verify`（= `ORIGIN_SECRET`） |
| 11 | CloudFront（有設 CSP 時） | `connect-src` | 允許 LINE 的網域（`https://api.line.me`、`https://access.line.me` 等），否則 `liff.init` 失敗 |
| 12 | 後端 EC2 的網路 | 對外連線 | 後端要連得到 `https://api.line.me`（驗證 ID token）；Security Group 的 outbound 預設全開，有限制時開 443 |

部署後確認：手機 LINE 開 `https://liff.line.me/2009314192-pYpbCwgr` → 綁定畫面 → 用真實客戶的電話與姓名綁定 → 看到預約；`GET https://<網域>/api/liff/me` 不帶 token 回 401（不是 404 = `LINE_CHANNEL_ID` 有設定）。

---

## 7. 待決定與風險

- **時區**：SP 用 `SYSDATETIME()` 取「現在」。本機是台灣時間沒問題，但 **RDS 預設是 UTC**，上 AWS 時要在建立 RDS 執行個體時把時區設成 `Taipei Standard Time`（建立後不能改），否則「不可開設過去的時段」等檢查會差 8 小時。
- **時段長度**：開時段、改期都可以選 30–120 分鐘，DB 沒有限制；seed 的資料都是 1 小時。
- **批次開時段**：沒有對應的 SP，由後端逐筆呼叫 `usp_create_booking`，部分成功時回報哪些失敗；不包成同一個 transaction。
- **前端打包大小**：`vite build` 會警告主程式超過 500 kB（主要是 Ant Design）。之後頁面變多時，用 `React.lazy` 依路由拆分。
- **測試套件警告**：Starlette 提示 TestClient 之後要改用 `httpx2`，目前不影響測試結果。
- **分院資料隔離**：已處理（4-3）。後端依操作者的分院（每次查 DB，不用 token 裡的值）篩選列表與報表、擋其他分院的單筆讀取（404）與寫入（403 / 404），管理員看全部分院。仍要注意：(1) SP 本身不檢查操作者的分院，之後新增的 API 都要用 `CurrentOperator` 自己擋；(2) 預約的操作歷程依時段**目前**的分院判斷，管理員把空時段改派到別的分院後，新分院看得到這個時段之前的歷程（可能有原分院客戶取消的紀錄）；(3) 檢查與 SP 不在同一個 transaction，但客戶的分院不能改、時段只有改期會換分院（也會檢查），所以不會被繞過。
- **Google 登入**：程式已完成（4-3），上線時才啟用：(1) Google Cloud Console 建立 OAuth client（網頁應用程式），「已授權的 JavaScript 來源」加上正式網址（本機測試加 `http://localhost:5173`）；(2) `.env` 填 `GOOGLE_CLIENT_ID`、`GOOGLE_ALLOWED_DOMAINS`；(3) 員工的 email 改成真正的 Google 帳號。白名單只比 email、不記 `sub`：公司把離職同事的 Workspace 信箱轉給新人時，新人會登入成舊員工，所以離職一定要登記（離職後 `get_operator` 會擋）；之後要更嚴格可以在第一次登入時記下 `sub`。後端要連得到 `www.googleapis.com` 取公鑰（快取 1 小時）。
- **LINE LIFF**（4-3、5-7）：(1) 後端每個 token 第一次使用時要連 LINE 的 verify API（之後快取到 `exp`），LINE 連不上時 LIFF 回 503，員工後台不受影響；(2) 綁定只比對電話 + 姓名，知道客戶電話與姓名的人（例如家人）可以先綁上自己的 LINE，之後要更嚴格再加櫃台驗證碼；櫃台解除綁定的 SP 還沒做（換 LINE 或綁錯時目前要 DBA 處理）；(3) 連線池：容器裡的 unixODBC 重複使用連線時不會 reset（實測），所以 `client_run` 每個 batch 開頭都重新設定 `line_id`、結尾清掉，不用 `@read_only = 1`（pytest `test_client_run_sets_line_id_every_batch`）。之後新增客戶端的查詢一律經過 `client_run`，不要自己開連線。
- **登入**：已完成（4-3）。還沒做：登入失敗次數限制（防暴力猜密碼，可在後端或 AWS WAF 做）、員工自己修改密碼的 API 與畫面（要比對舊密碼；管理員重設密碼已完成）。重設密碼或登記離職不會讓已發出的 token 失效：離職由 `get_operator` 每次查 DB 擋下，重設密碼前已登入的裝置則到期（最多 8 小時）前仍可使用。token 存 `localStorage`，若頁面有 XSS 會被讀走；React 預設會跳脫輸出，不要使用 `dangerouslySetInnerHTML`。

---

## 8. 改動紀錄

| 日期 | 內容 |
|---|---|
| 2026-12-03 | 建立本文件，完成規劃；確認技術選擇，範圍先限定日曆（步驟 1–4） |
| 2026-12-03 | 完成第一階段（日曆）。後端：FastAPI 骨架、pyodbc 連線與 SP 呼叫（OUTPUT 參數以 batch 取回）、SP 錯誤代碼轉 HTTP（409 / 403 / 404）、開發模式操作者、基本資料 / 預約 / 客戶查詢 API、16 個 pytest。前端：Vite + React + TS + Ant Design + react-big-calendar；版面、分院與操作者切換、日 / 週檢視、開時段（單一與批次）、約課、完課、爽約、客戶取消、治療師取消、撤掉時段、改期、換療程、操作歷程。瀏覽器實測約課、客戶取消（重新開放）、重疊錯誤、批次部分失敗、改期與歷程差異，測完重灌 seed |
| 2026-12-03 | 日曆調整：主題色改 `#0066FF`；每位治療師固定顏色（事件、欄位標題、週檢視選單），狀態改用樣式區分；營業時間延長到 08:00–24:00，表單檢查時段不可超過 24:00，結束在隔天 00:00 的時段顯示為 24:00 |
| 2026-12-03 | 日曆改為所有治療師同一張：拿掉日檢視的治療師分欄與週檢視的單一治療師選單，改用治療師標籤（圖例兼篩選，可多選）；同時段並排顯示；預設週檢視；時段顯示治療師名字；格子放大（一小時 64px → 96px）；開時段只在篩選單一治療師時預先帶入治療師 |
| 2026-12-03 | 客戶取消改為同一列回到 pending（DB V010，見 `db/schema.md`）：移除 `booking.canceled_at`、`canceled_by`；`usp_change_status` 拿掉 `@new_booking_id`，客戶取消那筆 log 記被取消的購買紀錄；`vw_booking_log_detail` 新增推得的 `canceled_by`。後端：`/bookings/{id}/status` 只回傳 `{ booking }`，預約欄位拿掉取消時間與取消者，歷程多回傳 `canceled_by`。前端：詳情抽屜拿掉取消時間，歷程顯示「客戶取消 / 治療師取消：客戶・療程」。瀏覽器實測客戶取消 → 同一時段改約另一位客戶 → 治療師取消，測完重灌 seed |
| 2026-12-03 | 日曆外觀：完課改為反灰 + 刪除線（保留淡化的治療師色條），狀態文字移到治療師那一行；日期列與時間欄改淡藍底，今天的日期用主題色實心 |
| 2026-12-03 | 版面配色：系統名稱改為「物理治療個案管理系統」（含網頁標題），上排改主題藍、側邊欄改深藍；日曆的日期列與時間欄改回中性灰，今天的日期改用主題色文字與底線 |
| 2026-12-03 | 側邊欄可收合（頂端列左邊按鈕，收合只留圖示，狀態存 localStorage），選單字放大到 16px、項目高 48px；系統名稱前加圖示，側邊欄加寬到 240px |
| 2026-12-03 | 拿掉日曆的「顯示已取消」開關與圖例；日曆查詢改在後端排除 canceled（`GET /bookings?status=…`） |
| 2026-12-03 | 客戶依分院隔離（DB V011）：電話、LINE 改為同分院內不重複，客戶分院建檔後不能改，約課與改派已預約的時段要符合客戶所屬分院（50111、50212）。後端：預約多回傳 `client_clinic_id`、`client_clinic_name`。前端：約課只搜尋時段所在分院的客戶；改期已預約的時段只列客戶所屬分院的治療師。seed 新增客戶 31（客戶 1 到台中重新建檔，同電話）。pytest 新增 4 個 |
| 2026-12-04 | 新增 CI（GitHub Actions）：前端 build + oxlint；SQL Server 容器從空資料庫跑 migration、repeatable、seed，再重跑 repeatable 與這個 PR 的 migration 驗證可重複執行，最後跑 pytest。新增 `db/deploy.ps1`（本機與 CI 共用的部署腳本）；pytest 設 `REQUIRE_DB=1` 時連不上資料庫算失敗 |
| 2026-12-04 | `backend/requirements.txt` 鎖定版本（直接與間接依賴共 30 個，與本機 venv 相同），避免套件出新版讓 CI 突然失敗 |
| 2026-12-06 | 日曆時段框簡化：所有狀態同一種框（治療師色淡底 + 左邊色條），框裡顯示治療師，接著已預約顯示客戶姓名，完課顯示客戶姓名與「完課」，可預約、未到課只顯示狀態；已經結束或已完課的時段反灰；拿掉狀態圖例，療程改放滑鼠提示。前端「爽約」改稱「未到課」 |
| 2026-12-06 | 員工、客戶新增 email（DB V012）：員工必填、全系統唯一，既有員工以 `employee<編號>@placeholder.invalid` 回填；客戶選填、同分院內唯一（filtered unique index）。`vw_employee_details`、`vw_client_details` 加上 email；`usp_add_client`（選填 `@email`）、`usp_update_client`（必傳 `@email`）檢查格式與同分院重複（50509–50510、50610–50611）；seed 補上 email。後端 API 與前端尚未使用，做客戶畫面時再接 |
| 2026-12-06 | 完成客戶 CRM 與報表（步驟 5、6）。後端：`POST /clients`、`PUT /clients/{id}`（客戶回傳 email、搜尋也比對 email）、`POST /clients/{id}/purchases`、`GET /clients/{id}/bookings`（客戶的時段與客戶取消紀錄）、新增 `purchases` router（退費）與 `reports` router（業績依白名單分組彙總、續課率整體與各治療師）；`errors.py` 補上 50607、50703、50802 為 404；pytest 新增 21 個（共 40 個）。前端：選單開啟客戶、報表；客戶列表、新增 / 編輯客戶、客戶頁（購買紀錄、購課、退費、預約紀錄，點預約開詳情抽屜）、報表頁（業績、續課率，Recharts 長條圖 + 表格）；`ReasonModal` 加 `maxLength`（退費原因 100 字）。瀏覽器實測搜尋、購課、退費被擋（50804）與成功、客戶取消紀錄、詳情抽屜、業績四種分組與續課率 |
| 2026-12-07 | 客戶、報表頁放大：新增 `LargeUI`（`ConfigProvider` 字級 16、元件預設 large），在 `App.tsx` 包住客戶列表、客戶頁、報表頁；拿掉這些頁面寫死的 small / middle（表格、卡片、Descriptions、Segmented、退費按鈕）；圖表的軸與數字標籤 12px → 14px。日曆頁維持原樣 |
| 2026-12-07 | 新增療程管理（客戶 → 療程管理，`/purchases`）：查詢購買與退費紀錄、購課、退費。後端：`GET /purchases`（分院、客戶、療程、狀態、購買或退費時間篩選，狀態與時間欄位都走白名單）；`vw_client_purchased` 加上客戶電話與分院、療程售價、購買與退費操作者姓名；LIKE 跳脫移到 `db.like_pattern` 共用。`usp_refund` 新增 50805：全部堂數都完課的購買不能退費（部分完課仍可退）。前端：退費對話框、退費按鈕、狀態標籤抽成共用元件，剩餘 0 堂時退費按鈕停用並說明原因；購課對話框可在對話框裡選客戶；側邊欄「客戶」改為子選單；放大範圍加上標籤（15px）。pytest 新增 6 個（共 46 個）。瀏覽器實測篩選、購課、退費、按鈕停用說明 |
| 2026-12-07 | 病歷號：以 `client_id` 當病歷號，顯示在客戶列表、客戶頁、療程管理，以及約課 / 購課時的客戶下拉選單（分辨同名客戶）。`GET /clients`、`GET /purchases` 的 `q` 是純數字且在 INT 範圍內時也比對 `client_id`（完全相符；客戶列表把相符的排第一），超出範圍的數字（完整手機號碼）只比對電話，避免 SQL Server 轉型失敗（`db.as_id`）。pytest 新增 3 個（共 49 個） |
| 2026-12-07 | 客戶列表與客戶下拉選單改依病歷號（`client_id`）小到大排序（原本依姓名）；搜尋病歷號時完全相符的仍排第一。pytest 新增 1 個（共 50 個） |
| 2026-12-07 | 新增 `usp_save_therapy_record`（DB）：治療紀錄寫在 `booking.therapy_record`，附加在原本的紀錄後面、每段開頭標上 `[yyyy-mm-dd hh:mi 操作者]`；只限 `completed`（完課後仍可補寫），附加後超過 2000 字擋下；同一個 transaction 寫 `booking_log`（`update`，`reason` = `寫治療紀錄`）。錯誤代碼 50901–50905。後端 API 與前端尚未接上 |
| 2026-12-07 | 治療紀錄接上 API 與畫面。後端：`POST /bookings/{id}/therapy-record`（`usp_save_therapy_record`，`therapy_record` 最多 2000 字，避免參數被截斷）；`GET /bookings/{id}` 多回傳 `therapy_record`（日曆列表不帶）；`errors.py` 補上 50901 為 403、50903 為 404。前端：詳情抽屜在完課的時段加「治療紀錄」區塊（`TherapyRecord`），操作歷程把寫治療紀錄的 log 顯示成「寫治療紀錄」。pytest 新增 6 個（共 56 個）。瀏覽器實測第一次寫入、再補充一段、歷程顯示 |
| 2026-12-07 | 新增治療紀錄頁（客戶 → 治療紀錄，`/therapy-records`）：搜尋客戶後進該客戶的治療紀錄頁，列出每一堂完課與完整紀錄，可篩未填寫，並直接寫或補充（`TherapyRecord` 加 `collapsible`，輸入框按了才打開）；客戶頁右上角加「治療紀錄」按鈕。後端：`GET /clients/{id}/therapy-records`。完課與寫紀錄後讓這個查詢失效。pytest 新增 2 個（共 58 個）。瀏覽器實測搜尋、進入、對未填寫的一堂寫紀錄 |
| 2026-12-07 | 退費改為一律全額退：`usp_refund` 的 50805 從「全部堂數都完課」改成「有任何完課」（只有一堂都還沒上過的購買能退），前端已用過堂數就停用退費按鈕，對話框顯示退還金額。新增分院營收（報表 → 分院營收）：`vw_revenue_detail`（購買記售價、退費記負的售價，`UNION ALL`）、`GET /reports/revenue`（依分院 / 療程 / 月份分組，白名單組 SQL）。pytest 改 1 個、新增 3 個（共 61 個）。瀏覽器實測分院與月份分組（數字與 SQL 直接加總相同）、退費按鈕停用與對話框 |
| 2026-12-07 | mock data 加多過去的紀錄（`seed_mock_data.sql`）：新增客戶 32–49（每間營業中分院 6 位，只有過去約 5 個月的紀錄，各買 3–4 次），每間分院今天之前的時段多 60 筆以上（台北 / 台中 / 台南共約 106 / 135 / 105 筆，含完課、未到課、客戶取消、治療師取消）。客戶 31（客戶 1 在另一間分院）改在第 1 節先建檔，編號不變。退費改成符合新規則：第一堂客戶取消、隔天全額退，共 8 筆、每間分院至少 2 筆（原本客戶 13、22 是上完 2 堂才退）。重灌後 pytest 61 個通過 |
| 2026-12-07 | 新增 `usp_add_employee`（DB）：只限在職的管理員操作（`@operator`）；密碼由後端 bcrypt 雜湊後傳入 `@password_hash`，SP 只檢查格式（擋誤傳明碼）；`position_id` 只能是 1 / 2；email 必填並檢查格式；`username`、`email` 全系統不重複，各自在唯一索引上加 `UPDLOCK, HOLDLOCK`（順序 username → email）；電話選填、不檢查重複。錯誤代碼 51001–51015；`errors.py` 補上 51001 為 403。新增 `vw_position_details`（職位下拉選單）。後端 API 與前端尚未接上 |
| 2026-12-07 | 新增 `usp_update_employee`（DB）：修改員工資料、轉調分院、登記離職日，整筆覆蓋，只限在職的管理員。已離職的員工也可以改；分院停業只在轉院時檢查；email 全系統不重複；離職日（含）之後還有已預約的時段就擋下，`booking` 加範圍鎖避免與 `usp_booking_client` 同時執行時漏擋。錯誤代碼 51101–51115；`errors.py` 補上 51101 為 403、51112 為 404。後端 API 與前端尚未接上 |
| 2026-12-07 | `usp_reschedule_booking`：50204、50205 的治療師檢查移進 transaction，先 `UPDLOCK` 鎖新治療師（在鎖時段之前）再讀離職日與分院。修正與 `usp_update_employee` 同時執行時，已預約的時段可能被改派給剛登記離職的治療師（兩個連線實測：修正前改派成功，修正後拿到 50205）。鎖的順序規則加上 `employee` 排在最前面（`CLAUDE.md`、`schema.md`）。錯誤代碼意義不變 |
| 2026-12-07 | 新增 `usp_set_employee_password`（DB）：管理員重設任何員工的密碼，或員工修改自己的；只傳入 bcrypt hash，SP 只檢查格式。員工改自己的密碼時，舊密碼由後端比對。錯誤代碼 51201–51203；`errors.py` 補上 51201 為 403、51203 為 404。後端 API 與前端尚未接上；seed 員工的佔位密碼之後以這支 SP 設定 |
| 2026-12-07 | 新增 `usp_get_employee_login`（DB）：依 `username` 回傳在職員工的登入資料（含 `password_hash`），以結果集回傳 1 列或 0 列（後端用 `db.run` 讀）；帳號不存在、已離職都回 0 列、不丟錯誤，沒有錯誤代碼。bcrypt 比對、JWT 與登入頁尚未做 |
| 2026-12-07 | 登入（取代開發模式的操作者切換）。後端：`POST /auth/login`（`usp_get_employee_login` + bcrypt 比對，失敗一律 401「帳號或密碼錯誤」，帳號不存在也跑一次假 bcrypt）、`GET /auth/me`；JWT（HS256，`JWT_SECRET`、`JWT_EXPIRE_HOURS`，新增套件 `bcrypt`、`PyJWT`）；`deps.py` 改讀 `Authorization: Bearer`，dev header 只在沒帶 token 時才接受；**資料類 API 全部要登入**（原本讀取不需要操作者，沒登入也讀得到）。seed 員工改用開發用密碼的 bcrypt hash（密碼寫在 seed 開頭），本機以 `usp_set_employee_password` 套用。前端：登入頁、`AuthProvider`（token 存 localStorage，任何 401 回登入頁並顯示原因）、右上角改成登入者與登出，非管理員的分院固定。pytest 新增 17 個（共 78 個；改 3 個 401 測試用 `anon_client`）。瀏覽器實測密碼錯誤、治療師與管理員登入、token 失效回登入頁、重新整理保持登入、登出 |
| 2026-12-07 | 分院資料隔離（步驟 10）。後端：`deps.get_operator` / `CurrentOperator`（每個 request 查 `vw_employee_details` 取得職位與分院，不用 token 裡可能過時的值；不存在或已離職回 401），`main.py` 的登入檢查改用它；`_employee_profile` 移到 `deps.employee_profile` 與 `/auth/me` 共用。各 router：列表與報表非管理員一律用自己的分院、帶別的分院 403；單筆讀取其他分院回 404（與不存在相同）；寫入前擋其他分院的客戶、時段、購買紀錄（404）與其他分院的治療師、新客戶分院（403），管理員維持原本的 SP 錯誤代碼。`GET /clients/{id}/purchases` 客戶不存在時改回 404（原本回空陣列）。DB：`fn_rebuy_rate` 新增第 4 個參數 `@clinic_id`（客戶的所屬分院），續課率的 `clinic_id` 也套用到 `overall`。前端：報表頁的分院篩選非管理員固定為自己的分院（停用）。pytest 新增 `test_clinic_isolation.py` 31 個（共 109 個）：以 Amy（台中）登入讀寫台北的資料被擋或被過濾、token 的分院過時仍以 DB 為準、管理員不受影響 |
| 2026-12-07 | 員工管理（步驟 11）。後端：新增 `employees` router（`GET /employees` 從 masters 移過來），`?detail=true` 回傳聯絡資料（只限管理員）、`GET /employees/{id}`、`POST /employees`（後端 bcrypt 雜湊初始密碼，呼叫 `usp_add_employee`）、`PUT /employees/{id}`（`usp_update_employee`，`resigned_on` 必帶，避免漏傳變成撤銷離職）、`POST /employees/{id}/password`（`usp_set_employee_password`，回 204）；`masters` 新增 `GET /positions`。詳細資料與寫入在呼叫 SP 前先擋非管理員（403），密碼至少 8 個字元、最多 72 bytes。pytest 新增 `test_employees.py` 15 個（共 124 個）。前端：員工管理頁（`/employees`，選單只有管理員看得到）、`EmployeeFormModal`、`ResetPasswordModal`；`api()` 處理 204；`AuthProvider` 新增 `refreshUser`（改了自己的資料後重新讀取）；email 格式與空白轉 null 移到 `lib/form.ts` 與客戶表單共用；`Employee` 型別拿掉列表沒有回傳的 `email`。瀏覽器實測新增（含表單檢查）、重設密碼（舊密碼 401、新密碼可登入）、轉調分院與預定離職、離職日之後有已預約時段被擋（51115）、治療師看不到選單且直接開網址顯示 403、日曆的治療師標籤照常 |
| 2026-12-07 | Google 登入（步驟 12，尚未啟用）。後端：`app/google_auth.py`（PyJWT 以 Google 公鑰驗證 ID token；白名單規則：`email_verified`、Workspace 的 `hd` 或 `@gmail.com` 要在 `GOOGLE_ALLOWED_DOMAINS`）、`GET /auth/config`、`POST /auth/google`（以 email 查在職員工，`deps.employee_profile_by_email`），設定 `GOOGLE_CLIENT_ID`（留白 = 不啟用）、`GOOGLE_ALLOWED_DOMAINS`（預設 gmail.com）；新增套件 `cryptography`（PyJWT 的 RS256）。pytest 新增 `test_google_login.py` 17 個（自己產生 RSA 金鑰簽 token，不連 Google；共 141 個）。前端：`GoogleLoginButton`（載入 Google Identity Services、畫按鈕），登入頁在有 client ID 時顯示「或」與 Google 按鈕；`AuthProvider` 新增 `loginWithGoogle`；`/auth/google` 的 401 與密碼登入一樣顯示在登入頁、不當成登入過期。瀏覽器實測：沒設定時沒有按鈕、不載入 Google 的程式；暫時填入假的 client ID 時按鈕正常顯示（測完已移除）；密碼登入照常 |
| 2026-12-08 | 專案統一改名為「自費物理治療預約與客戶管理系統」（原本文件寫「自費物理治療個案管理 CRM」、畫面寫「物理治療個案管理系統」；系統沒有病歷與治療紀錄，「個案管理」容易被誤會成臨床個案管理）。改了網頁標題、登入頁（標題改 level 4 才放得下）、側邊欄（分兩行）、API 標題（`main.py`）、`CLAUDE.md`、`blueprint_revised.md`、`blueprint_review_aws.md`。資料庫名稱 `booking_sys`、localStorage 的 `crm.*` 不變 |
| 2026-12-09 | 資料庫帳號（步驟 13）：新增 `db/security/setup_logins.sql`（可重複執行，密碼以 sqlcmd 變數傳入）。login `booking_app_api` → user `app_api` → `role_app`：GRANT 後端直接用到的 10 個 view、`fn_rebuy_rate`（`SELECT`）與 14 支 SP（`EXECUTE`），不 GRANT 表格；管理員與員工共用（差別由後端與 SP 擋）。login `booking_client_api` → user `client_api` → `role_client`：先建帳號，做 LIFF 時再授權。user 已存在時 `ALTER USER ... WITH LOGIN` 重新對應（還原到 RDS 後的孤兒 user）。login 名稱帶專案前綴：本機已有其他專案（stock_practice）建立的 `app_api` login。更新 `CLAUDE.md`、`db/schema.md`、`blueprint_revised.md` 權限表、`backend/.env.example`。本機已套用，後端 `.env` 改用 `booking_app_api`，pytest 141 個全過；直接讀 `employee`、`booking` 被拒 |
| 2026-12-09 | 新增治療紀錄與每日結帳（步驟 14）。治療紀錄頁加「新增治療紀錄」按鈕：對話框內選客戶、選已完成的課、寫紀錄，沿用既有 API（`TherapyRecord` 多一個 `onSaved`）。每日結帳：DB V013 新增 `daily_settlement`（一間分院一天一筆，`uq_daily_settlement_clinic_id_settled_on`；`short_amount` 0 = 無誤）、`usp_settle_daily`（系統金額 = 當天購買 − 退費，由 SP 從 `vw_revenue_detail` 算；錯誤代碼 513xx）、`vw_daily_settlement_details`；`setup_logins.sql` 加上兩者的 GRANT。後端：新增 `settlements` router（`GET /settlements/day`、`GET /settlements`、`POST /settlements`），51301 對應 403；pytest 新增 7 個（共 148 個）。前端：新增「每日結帳」頁（`/settlements`）。瀏覽器實測新增治療紀錄的選單與輸入框（未存檔）、金額不符與確認無誤兩種結帳 |
| 2026-12-09 | 員工 JWT 加上 `aud = employee`：`auth.create_token` 寫入、`auth.decode_token` 改為必須指定 `audience`，`deps.get_current_employee` 只收員工 token。為之後 LINE LIFF 的客戶 token（`aud = client`）預做區隔，避免客戶 token 的 `sub` 被當成 `employee_id`。舊 token 失效，重新登入即可。pytest 新增 2 個 |
| 2026-12-09 | 客戶綁定 LINE 帳號（DB）：新增 `usp_bind_client_line`（`@line_id`、`@phone`、`@client_name`，`@bound_count` OUTPUT）。電話 + 姓名雙重比對，綁定本人在所有營業中分院的資料；已綁其他 LINE（51405）或這個 LINE 已綁給別人（51406）整筆擋下；錯誤代碼 514xx。`setup_logins.sql`：第一次授權 `role_client`（`EXECUTE`）。本機實測 13 種情況後還原資料。後端 LIFF API 與前端尚未做 |
| 2026-12-09 | `usp_bind_client_line` 改寫（依使用者版本，邏輯不變，51405、51406 訊息改寫）；新增 `vw_client_booking_check`：客戶查自己已預約（`booked`）的課，建在 `vw_booking_detail` 上再 join `client` 取 `line_id`，欄位只有 `booking_id`、`line_id`、客戶、時段所在分院、療程名稱、治療師、起訖與預約時間，後端以 `WHERE line_id = ?` 篩選。`setup_logins.sql`：`role_client` 加上這個 view 的 `SELECT`。後端 LIFF API 與前端尚未做 |
| 2026-12-09 | 客戶 RLS（DB）：新增 `db/repeatable/rls/rls_client.sql`，原則 `pol_client_line` 以 FILTER 述詞 `fn_rls_client(line_id)` 掛在 `dbo.client`，`client_api` 只看得到 `SESSION_CONTEXT(N'line_id')` 那位客戶的列（沒設定就看不到），`app_api`、`dbo` 放行；`booking` 靠 `vw_client_booking_check` 的 INNER JOIN `client` 間接過濾。`usp_bind_client_line` 加 `WITH EXECUTE AS OWNER`（綁定前看不到自己的列）。`deploy.ps1` 在 SP 之後執行 `repeatable/rls`；`CLAUDE.md` 加上述詞函式 `SCHEMABINDING` 的例外。本機以 `EXECUTE AS USER` 實測 dbo、`app_api`、`client_api`（未設定 / 設定 line_id、改 read_only 的值、綁定 SP），pytest 150 個全過 |
| 2026-12-09 | 客戶 LIFF 前端（步驟 15）：新增第二個入口 `liff.html` 與 `src/liff/`（綁定、我的預約兩個畫面，不用路由），`vite.config.ts` 以 `build.rolldownOptions.input` 打包兩個入口；LIFF 只載入自己的程式與共用的 React / Ant Design，不含日曆、報表。後端 `/api/liff` 還沒做，開發模式用假資料（`VITE_LIFF_MOCK=false` 改打後端，正式打包一律打後端）；預計的 API 與型別見 5-7、`src/liff/api.ts`。還沒接 LIFF SDK。瀏覽器以手機尺寸實測：空白送出、姓名不符（51404）、電話含橫線仍綁定成功、重新整理保留綁定、重設綁定；員工後台登入頁不受影響；`tsc -b`、`oxlint`、build 通過 |
| 2026-12-13 | 後端 Docker 化（步驟 16，見 4-5）：新增 `backend/Dockerfile`（Python 3.13 slim + ODBC Driver 18，非 root、`TZ=Asia/Taipei`、HEALTHCHECK）、`backend/.dockerignore`、`docker-compose.yml`（只有 api）、`backend/.env.docker.example`。`requirements.txt` 拆出 `requirements-dev.txt`（pytest、httpx、watchfiles），image 只裝執行期套件，本機與 CI 改裝 dev 那份。新增設定 `ORIGIN_SECRET`：有設定時只接受帶正確 `X-Origin-Verify` 的請求（給 CloudFront 用）。不放 Nginx。CI 新增 docker job。pytest 新增 `test_origin_secret.py` 5 個（共 155 個）。本機實測：容器以 `booking_app_api` 連本機 SQL Server，登入與查詢正常；`AUTH_MODE=jwt` 下 dev header 回 401；來源檢查沒帶 header 403、帶了 200；HEALTHCHECK 為 healthy |
| 2026-12-13 | 後端 image 打開 unixODBC 連線池：`/etc/odbcinst.ini` 加 `[ODBC] Pooling=Yes`、driver 區段 `CPTimeout=60`。原本 `pyodbc.pooling = True` 在 Linux 不生效，容器裡每個請求都重新連線，每次查詢 198 ms，打開後 1.3 ms。實測資料庫端 `KILL` 掉連線後請求照常成功。CI 的 docker job 加上檢查 |
| 2026-12-14 | 側邊欄的「日曆」改名為「預約排程」（`/calendar` 路由不變） |
| 2026-12-14 | 預約排程頁美化（見 5-2）：自訂工具列（前後切換、跳日期、日 / 週 `Segmented`、重新整理）取代 react-big-calendar 內建的；卡片標題「預約排程」加上各狀態時段數；滑鼠移上去改用 Popover（週檢視放右邊、日檢視放上面，點下去收起）；重新查詢時 Spin；週末標題紅字、整欄淡灰底；半小時格線改虛線；現在時間紅線加圓點；時段框加陰影與滑鼠移上去浮起。全域：圓角 6 → 8，卡片圓角 12、加淡陰影。瀏覽器實測週 / 日檢視、跳下一天、Popover 位置與點擊後收起、開抽屜，客戶列表頁的卡片 |
| 2026-12-14 | 客戶、員工管理、報表頁美化（見 5-3 ～ 5-5）：新增共用元件 `PersonAvatar`（姓名前的圓形頭像，取第一個字；`lib/therapistColors.ts` 加 `personColor`）與 `StatTile`（報表數字卡）。客戶列表加頭像、筆數、LINE 標籤圖示；客戶頁頁首改成大頭像 + 姓名 + 摘要（病歷號・性別・年齡・初診日），基本資料只留電話、email、生日；員工管理合併姓名與帳號、email 與電話，操作改圖示，消除水平捲動；報表的數字改成數字卡、分頁加圖示，修正退費 0 時顯示「$-0」。全域：表格表頭淡灰底、滑過的列淡藍。瀏覽器實測客戶列表、客戶頁、員工管理、報表三個分頁 |
| 2026-12-14 | 治療紀錄頁改成一位客戶一張卡片，顯示最新一筆治療紀錄（最後補充的那一段）、未填寫堂數，可只看有未填寫的。後端新增 `GET /clients/therapy-records`（只讀 `vw_client_details`、`vw_booking_detail`，不動 DB 與 GRANT）；客戶搜尋條件抽成 `_search_conditions` 與客戶列表共用。前端：每段開頭的格式抽到 `lib/therapyRecord.ts`（`TherapyRecord` 也改用它）；寫紀錄、完課、改客戶資料後總覽跟著更新。pytest 新增 3 個（共 153 個）。瀏覽器實測：卡片、有紀錄與沒紀錄的樣子、「有未填寫」篩選、搜尋病歷號排最前、點卡片進客戶的治療紀錄頁（本機 8000 是舊 image 的容器，另開 8001 / 5174 驗證） |
| 2026-12-14 | 前端改為可部署到 Firebase Hosting（步驟 17，見 4-6；與 AWS 方案並存）：`src/api/client.ts` 新增 `API_BASE_URL`（打包時的 `VITE_API_BASE_URL`，留白維持同源 `/api`），員工後台與 LIFF 的請求都加上這個前綴；新增 `src/env.d.ts`（`VITE_` 變數型別）、`frontend/.env.example`、`frontend/firebase.json`（SPA rewrite、`liff.html`、快取標頭）。CI 新增 `deploy-frontend` job：push 這個分支且三個檢查通過後打包並部署到 Firebase Hosting（需設定 repo Secrets / Variables，未設定時略過）。後端程式不用改，跨網域由既有的 `CORS_ORIGINS` 放行 |
| 2026-12-14 | Cloudflare Tunnel（步驟 17，見 4-6）：`docker-compose.yml` 新增 `tunnel` 服務（cloudflared，`profiles: ["tunnel"]`，token 從根目錄 `.env` 的 `TUNNEL_TOKEN` 帶入），對外網址 `https://booking-api.herbage.dev` → `http://api:8000`，實測 `/api/health` 回 200 |
| 2026-12-14 | 步驟 17 定為支線：只在 `feature/firebase-cloudflare-tunnel`，不合併回 main。`ci.yml` 的 push 觸發加上這個分支，`deploy-frontend` 改成只在 push 這個分支時部署（push main 不部署）；文件改成同樣的說法 |
| 2026-12-14 | 步驟 17 移到獨立 repo `Herbage-bit/booking_CRM_system_firebase`（原專案 `Herbage-bit/booking_CRM_system` 不含這些改動，Secrets / Actions 也不受影響）：`ci.yml` 改回只在 push main 時觸發與部署；remote 加上 `upstream` 指向原專案（停用 push），原專案的新功能以 `git merge upstream/main` 帶進來 |
| 2026-12-14 | 客戶 LIFF 串接（步驟 15，見 4-3、4-4、5-7；只做在這個 repo，原專案沒有）：DB 新增 `vw_client_line_profile`（已綁 LINE 的客戶資料，`GET /me` 用），`setup_logins.sql` 授權給 `role_client`。後端新增 `app/line_auth.py`（以 LINE 的 JWKS 驗證 ES256 的 ID token，`aud` = `LINE_CHANNEL_ID`）、`routers/liff.py`（`/me`、`/bind`、`/bookings`），`db.py` 新增 `run_client` / `call_client_procedure`（`CLIENT_DB_CONNECTION_STRING` + 同一個 batch 的 `sp_set_session_context`）；`deps._bearer_token` 改名 `bearer_token` 共用。設定新增 `LINE_CHANNEL_ID`、`CLIENT_DB_CONNECTION_STRING`。前端安裝 `@line/liff`，`identity.ts` 初始化 LIFF、外部瀏覽器導向 LINE 登入、取 ID token。pytest 新增 `test_liff.py` 16 個（共 174 個）：token 無效 / 過期 / 別的 channel、員工 token 與 LINE token 互相不能用、未綁定、已綁定的資料與預約只有本人、綁定被擋（51404、51406）不改資料。以 `EXECUTE AS USER = 'client_api'` 實測 RLS：不加 WHERE 也只看得到自己的 1 列（dbo 看得到 16 列）。`tsc -b`、`oxlint`、build 通過；還沒在 LINE 裡實測 |
| 2026-12-14 | 修正 LIFF 在 Linux（CI、容器）連線池上失敗：unixODBC 連線池取回連線時不重置，上一位客戶以 `@read_only = 1` 設的 `line_id` 還在，下一位設定時 15664；15664 不中止 batch，沒讀的結果留在連線上，之後所有請求（包括員工 API）都是 `Connection is busy`。`db.run_client` 改成不唯讀、每個 batch 開頭覆蓋；`db._execute` 出錯時 `cursor.cancel()` 丟掉沒讀的結果。在容器裡以同一條連線（`@@SPID` 相同）重現並確認修正。`vw_client_line_profile` 改成與原專案進行中的版本相同（`client_id`、`clinic_visit`），兩邊共用本機資料庫、之後 merge 也不衝突。pytest 新增 1 個（客戶與員工 API 輪流使用連線池，共 175 個） |
| 2026-12-14 | LIFF 在 LINE 裡實測：`/api/liff/me` 回 200（ID token 驗證、`booking_client_api` 連線都正常）。第一次 401 是 LIFF 的 Scopes 沒勾 `openid`，前端拿不到 ID token。後端加上驗證失敗原因的 log（`line_auth.py`、`routers/liff.py`；只記原因，不記 token），之後從 `docker compose logs api` 就看得出是沒帶 token、`aud` 不符或過期 |
| 2026-12-14 | 客戶 LIFF 接上 LINE 與後端（步驟 15，見 4-3、5-7）。後端：新增 `app/line_auth.py`（先不驗簽章擋掉非 LINE / 非本 channel 的 token，再以 LINE 的 verify API 驗證 ID token，`line_id` 只取 `sub`，快取到 `exp`）與 `routers/liff.py`（`GET /liff/me`、`POST /liff/bind`、`GET /liff/bookings`，不掛員工登入）；新設定 `LINE_CHANNEL_ID`（留白 = 404）、`CLIENT_DB_CONNECTION_STRING`（`booking_client_api`；留白沿用 `DB_CONNECTION_STRING`，只限本機）；`db.py` 新增 `client_run` / `client_call_procedure`（同一個 batch 設定 `SESSION_CONTEXT(N'line_id')`、結尾清除）；`errors.py` 51401 回 400；`deps._bearer_token` 改名 `bearer_token` 給 LIFF 共用。DB：新增 `vw_client_line_profile`（`/me` 用，只有姓名與所屬分院）；`setup_logins.sql` 的 `role_client` 加上它的 `SELECT`。前端：安裝 `@line/liff`，`identity.ts` 改成真的 `liff.init`（`withLoginOnExternalBrowser`）、未登入時 `liff.login()`、`getIDToken()`，SDK 動態載入、假資料模式不下載；設定集中在 `env.ts`（`VITE_LIFF_ID`、`VITE_LIFF_MOCK`），新增 `frontend/.env.example`。實測發現：Linux 容器的 unixODBC 連線池重複使用連線時不會 reset，原本規劃的 `@read_only = 1` 會讓下一個請求設定失敗（15664），改成每個 batch 開頭重新設定、結尾清成 NULL（`rls_client.sql` 註解、`db/schema.md` 一併更新）。pytest 新增 `test_liff.py` 39 個（LINE 的 verify API 以 monkeypatch 取代；共 197 個）。本機實測：以 `EXECUTE AS USER = 'client_api'` 確認新 view 的權限與 RLS（沒設定 line_id 看不到、只看得到自己、讀不到 `vw_client_details` 與 `client`）；綁定有之後預約的客戶 2 後 `/me`、`/bookings` 正確，測完把 `line_id` 改回 NULL；容器內實測連線池同一個 SPID 連續 6 次（含中途出錯）`line_id` 都正確。瀏覽器以手機尺寸測假資料模式（不載入 LIFF SDK、姓名不符 51404、電話含橫線綁定成功、我的預約）。LINE 實機登入要用 tunnel（5-7）；部署要改的地方見第 6 節「正式部署時要改的地方」 |
| 2026-12-15 | 為部署版（`Herbage-bit/booking_CRM_system_firebase`，前端放 Firebase Hosting、API 走 Cloudflare Tunnel）能直接 `git merge` 這裡的功能：前端 `src/api/client.ts` 新增 `API_BASE_URL`（`VITE_API_BASE_URL`，留白 = 同源 `/api`，AWS 與本機不受影響），員工 API 與 LIFF（`src/liff/api.ts`）都改用它；新增 `src/env.d.ts` 列出前端的環境變數型別，`frontend/.env.example` 加上 `VITE_API_BASE_URL`。後端 `db._execute` 出錯時 `cursor.cancel()` 丟掉還沒讀的結果（部署版在 Linux 連線池上遇到的 `Connection is busy`，見 4-1） |
| 2026-12-15 | 合併原專案（`upstream`）的客戶 LIFF：兩邊各自做過一次 LIFF，衝突一律以原專案為準，之後原專案的功能都能直接 `git merge upstream/main`。改用原專案的版本：`line_auth.py`（改為 LINE 的 verify API + 快取，取代 JWKS）、`routers/liff.py`、`db.py`（`run_client` / `call_client_procedure` 改名 `client_run` / `client_call_procedure`，batch 結尾清除 `line_id`）、`errors.py`（51401 回 400）、`test_liff.py`、LIFF 前端（`env.ts`、`identity.ts`）、DB 的 RLS / GRANT 註解與文件。原專案已補上這個 repo 的兩個修改（`API_BASE_URL`、`db._execute` 出錯時 `cursor.cancel()`），所以前端與連線池行為不變。這個 repo 只保留部署相關的差異（CI、`firebase.json`、tunnel、4-6），見 `CLAUDE.md` |
| 2026-12-15 | 購買療程、退費可選時間（補登過去的紀錄）。DB：`usp_purchase_course` 新增選填 `@purchased_at`、`usp_refund` 新增選填 `@refund_at`（NULL = 現在，原本的呼叫不受影響）；不能晚於現在（50705、50806）、退費不能早於購買時間（50807）、不能補登到今天以前已結帳的日子（50706、50808，與 `usp_settle_daily` 鎖同一個 `daily_settlement` 範圍）。後端：`PurchaseCourse.purchased_at`、`Refund.refund_at`（選填，不接受帶時區）。前端：新增 `PastTimePicker`（留白 = 現在，停用未來的日期與今天之後的時間），購買對話框加「購買時間」、退費對話框加「退費時間」（`ReasonModal` 可放其他欄位；退費不能選購買日以前）。pytest 新增 `test_purchase_time.py` 6 個（共 203 個）。瀏覽器實測：未來日期停用、補登到已結帳的日子顯示 50706、退費的可選範圍從購買日到今天；成功補登在資料庫以 transaction + ROLLBACK 驗證 |
