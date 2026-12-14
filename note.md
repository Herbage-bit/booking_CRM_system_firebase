# 鎖的順序與用途

## 順序

同一個 transaction 要鎖多張表時，一律：

**`employee` → `booking` → `client_purchased` → `client`**

每支 SP 都照同一個方向拿鎖，就不會出現「A 拿著 X 等 Y、B 拿著 Y 等 X」的 deadlock。
只讀、不加鎖提示的讀取（S 鎖，讀完就放）不算在順序裡。

## 兩種鎖

| 寫法 | 鎖住什麼 | 用途 |
|---|---|---|
| `WITH (UPDLOCK)` | 已存在的那一列 | 讀完之後要改它，先佔住，讓同一列的操作排隊（後到的等前面 COMMIT 再讀） |
| `WITH (UPDLOCK, HOLDLOCK)` | 查詢條件的「範圍」（包含還不存在的列） | 檢查「沒有重複 / 沒有重疊」再寫入，避免兩個請求同時查到「沒有」然後都寫進去 |

HOLDLOCK 靠索引只鎖查詢到的範圍，不是整張表，所以查詢條件要有對應的索引；但實際走不走索引由優化器決定（見下方「索引」）。

## 各表的鎖

### 1. employee（最先鎖）

- **目的**：員工的離職日、分院在改的時候，其他要用到這位治療師的操作要等改完再讀。
- **情境**：管理員登記治療師 A 離職（`usp_update_employee` 鎖 A），同時櫃台把某個已預約的時段改派給 A（`usp_reschedule_booking` 也先鎖 A）。改派會等離職登記 COMMIT 後才讀，讀到新的離職日，回 50205 擋下；不鎖的話會讀到舊值，改派成功、時段落在離職的治療師身上。
- **範圍鎖**：`usp_add_employee` 檢查 `username`、`email` 不重複（順序 username → email）；`usp_update_employee` 檢查 email。情境：兩個管理員同時用同一個帳號建檔，沒有範圍鎖兩邊都會通過檢查。

### 2. booking

- **目的（列鎖）**：同一個時段一次只讓一個操作改。
- **情境**：兩位客戶同時預約同一個 pending 時段（`usp_booking_client`），後到的等前面 COMMIT，再讀到 status 已是 booked → 50102。其他如改狀態（`usp_change_status`）、改派（`usp_reschedule_booking`）、換購買紀錄（`usp_change_booking_purchase`）、補寫治療紀錄（`usp_save_therapy_record`）也都先鎖時段。
- **目的（範圍鎖）**：檢查治療師時段不重疊。
- **情境**：同一位治療師被兩個人同時開 10:00–11:00 的時段（`usp_create_booking`、`usp_reschedule_booking`），範圍鎖讓後到的看到前一筆 → 50005。
- **離職登記也鎖 booking 範圍**：`usp_update_employee` 鎖「這位治療師、離職日之後」的時段。客戶預約時只用 S 鎖讀員工，跟離職登記在員工那列的 U 鎖相容、擋不住，所以要靠 booking 的範圍鎖擋住同時進來的預約。

### 3. client_purchased

- **目的**：同一筆購買紀錄的扣堂依序執行，堂數不會超用；退費時不會同時有人用它預約。
- **情境**：10 堂的課程只剩 1 堂，客戶在手機和櫃台同時各預約一次。兩個 `usp_booking_client` 都鎖同一筆購買紀錄，後到的重算已用堂數 → 50107。退費（`usp_refund`）也鎖這筆，退費和預約不會同時通過。

### 4. client（最後鎖）

- **目的（列鎖）**：同一位客戶的預約依序執行，檢查客戶自己的時段不重疊。
- **情境**：客戶有兩筆購買紀錄，同時用兩筆各預約一個同時間、不同治療師的時段。只鎖購買紀錄的話兩邊鎖到不同列、互不阻擋；再鎖客戶這一列，後到的就會看到前一筆 → 50109。
- **目的（範圍鎖）**：同分院內電話、email 不重複（`usp_add_client`、`usp_update_client`，經 `uq_client_phone_clinic_visit`、`uq_client_email_clinic_visit` 只鎖該號碼 + 分院）。
- **情境**：兩個櫃台同時幫同一個人建檔，沒有範圍鎖會建出兩筆一樣電話的客戶。

# 索引

## Clustered 與 nonclustered

| | Clustered | Nonclustered |
|---|---|---|
| 是什麼 | 表格本身，整列資料依 key 排序存放 | 另存一份排好序的清單 |
| 最底層存什麼 | 完整的一列 | 索引欄位 + clustered key（當「頁碼」指回那一列） |
| 一張表幾個 | 1 個 | 很多個 |
| 本專案 | 各表 PK（`INT/BIGINT IDENTITY`） | 其他 `uq_*`、`ix_*` |

- 查 nonclustered 索引時，需要的欄位不在索引裡，就要拿 clustered key 回頭讀整列（**key lookup**）。要回頭讀的列太多，優化器會改成直接掃整張表。
- `INCLUDE (...)` 可以把額外欄位放進索引最底層，不用回頭讀（覆蓋索引）。
- Clustered key 選 IDENTITY：遞增（新資料加在最後，不會插進中間）、短（會複製進每個 nonclustered 索引）、不會變。

## HOLDLOCK 與索引

- 鎖加在索引的 key（一整列）上，沒有只鎖某一欄的鎖。
- `HOLDLOCK` 沿著查詢實際走的索引，鎖住符合條件的整段：段內現有的列 + 列與列之間的空隙 + 下一個 key（封住最後一段空隙）。鎖的模式是 `RangeS-U`，留到 transaction 結束。
- 範圍只能由索引欄位決定。不在索引裡的條件（例如 `status`）不能縮小範圍，只能讀到後再篩。
- key lookup 回頭讀到的列，在 clustered index 上也會加 `U` 鎖。
- 別人的寫入只要在**任何一個索引**裡碰到這一段就要等；一般讀取（S 鎖）不受影響。
- 沒有合適的索引 → 只能掃整張表 → 等於鎖整張表。結果仍正確，只是不相關的操作也要排隊。
- 查詢沒有執行（例如 `IF @phone IS NOT NULL AND ...`，電話是 NULL）就沒有鎖；filtered index 不收 NULL，本來也沒東西可鎖。

**實測（2026-12-08，本機 672 列 booking）**：`usp_update_employee` 的離職檢查

```sql
WHERE employee_id = @employee_id AND started_at >= @resigned_on AND status = N'booked'
```

| 情況 | 鎖 |
|---|---|
| 強制走 `ix_booking_employee_id_started_at` | 索引上 5 個 `RangeS-U`（範圍內 4 列 + 下一個 key）、`pk_booking` 上 4 個 `U`（回頭讀 `status`） |
| 照原本寫法（優化器自己選） | `pk_booking` 上 673 個 `RangeS-U` = 整張表 |

表小時優化器覺得掃整張表比較便宜，就沒走索引。改善方式：把索引改成 `INCLUDE (ended_at, status)` 的覆蓋索引，或在 SP 加 `INDEX(...)` 提示。

## 和鎖有關的索引

| 索引 | 用到它的範圍鎖 |
|---|---|
| `uq_employee_username` | `usp_add_employee` 檢查帳號 |
| `uq_employee_email` | 新增、修改員工時檢查 email |
| `uq_client_phone_clinic_visit` | 建檔、修改客戶時檢查電話（V008 就是為了這個鎖而建：原本沒索引，鎖整張 client，造成所有預約要等、兩個 `usp_update_client` 會 deadlock） |
| `uq_client_email_clinic_visit` | 建檔、修改客戶時檢查 email |
| `ix_booking_employee_id_started_at` | 治療師時段重疊（50005）、登記離職（51115） |

只鎖單一列的 `UPDLOCK` 用主鍵：`pk_employee`、`pk_booking`、`pk_client_purchased`、`pk_client`。

## FK 索引

- SQL Server 不會自動幫 FK 欄位建索引，沒有索引 FK 也能運作。
- FK 索引只在兩種情況有用：刪除或修改父表的主鍵（本專案不刪資料，用不到）、從父表查子表的查詢。
- 目前沒有對應查詢的：`ix_employee_position_id`、`ix_client_position_id`（只有三種值，優化器很少用）、`ix_booking_log_operator`、`ix_booking_log_employee_id`、`ix_booking_log_clinic_id`、`ix_client_purchased_purchased_operator`、`ix_client_purchased_refund_operator`。

## 索引不是越多越好

1. **寫入變慢**：INSERT、DELETE 要寫每個索引；UPDATE 改到索引欄位，該索引要刪舊插新。`booking_log` 有 6 個索引，每筆 log 寫 6 個地方。
2. **鎖變多**：每個索引的那一筆都要加 X 鎖；插入要在每個索引確認沒撞到別人的範圍鎖；從不同索引碰同一列可能 deadlock。
3. **佔空間與記憶體**：每個索引都附帶 clustered key；buffer pool 能放的資料變少；備份變大。
4. **不一定會被用**：選擇性低（`position_id`）、資料量小、和別的索引重複（有 `(employee_id, started_at)` 就不需要只有 `employee_id` 的索引）。
5. **維護成本**：統計資訊、碎片整理、優化器評估時間，以及 migration 與文件。

**建索引前先確認符合其中一項**：保證唯一、有明確常用的查詢、讓範圍鎖只鎖一小段。

**檢查索引有沒有在用**：`sys.dm_db_index_usage_stats` 的 `user_seeks`、`user_scans`（讀取用到）對比 `user_updates`（寫入維護）。重啟後歸零，要看長期數字。

# JWT

## token 裡帶的資料

在 `backend/app/auth.py` 的 `create_token` 決定（`claims` 這個 dict）；密碼登入與 Google 登入都走這裡，資料來源是 `vw_employee_details` 查到的員工。

| claim | 內容 | 後端有沒有用 |
|---|---|---|
| `aud` | 固定 `employee`（token 是發給誰的） | **有**：`decode_token` 一定要指定 `audience`，`deps.py` 只收 `employee`；預留之後 LIFF 客戶 token 用 `client` |
| `sub` | `employee_id`（字串） | **有**：`deps.py` 只取這個來認人 |
| `username` | 登入帳號 | 沒有 |
| `position_id` | 職位（1 管理員、2 員工） | 沒有 |
| `clinic_id` | 所屬分院 | 沒有 |
| `iat` | 簽發時間 | 標準欄位 |
| `exp` | 到期時間（簽發時間 + `JWT_EXPIRE_HOURS`） | 有：`decode_token` 驗證未過期 |

- `decode_token` 強制要求 `sub`、`exp`、`aud`，而且 `aud` 要等於呼叫端指定的 `audience`。沒有 `aud` 的舊 token、`aud` 不符的 token 都視為無效。
- 為什麼要 `aud`：之後客戶（LINE LIFF）也會拿到後端簽的 token，`sub` 是客戶。如果員工 API 不檢查 `aud`，客戶 token 的 `sub`（例如客戶 1）會被當成 `employee_id` 1，也就是管理員。
- 職位、分院每個請求都重查 `vw_employee_details`，不用 token 裡的值：token 有效期間員工可能轉調、改職位或離職，token 的值會過時。離職的人直接 401。

## 簽章、不加密

- JWT 一般只有簽章、沒加密（JWS），這是正常做法。任何人拿到 token 都能 base64 解碼看到內容，但改了內容簽章就對不上。
- **`sub` 回答「是誰」，簽章回答「這個說法能不能信」**：簽章證明 token 是後端用 `JWT_SECRET` 簽的、內容沒被改過，所以 `sub` 可以信任。
- 所以 token 裡只放不怕被看到的資料，不放密碼、電話、email。傳輸過程的保密交給 HTTPS。
- 加密版（JWE）只在 token 必須帶機敏資料、又要經過不可信的中間方時才需要。

## 要保護的是 token 本身

token 是 bearer token：誰拿到就能在到期前冒充那位員工，不需要密碼。把它想成**門禁卡**：警衛（後端）只看卡，不問是誰拿的。

## 目前的做法（2026-12-09）

| 項目 | 現況 | 位置 |
|---|---|---|
| 存放位置 | `localStorage`，key `crm.token`；每個請求由前端放進 `Authorization: Bearer` | `frontend/src/api/client.ts` |
| 有效時間 | 8 小時（`JWT_EXPIRE_HOURS=8`），到期就要重新登入，沒有 refresh token | `backend/.env` |
| 簽章金鑰 | `JWT_SECRET`，至少 32 字元，不進 git；上 AWS 放 SSM Parameter Store | `backend/.env` |
| 登出 | 前端刪掉 `localStorage` 的 token；**後端沒有作廢機制**，token 被複製走的話登出後仍有效到過期 | `frontend/src/context/Auth.tsx` |
| 每次請求重查員工 | 職位、分院、是否離職都以 DB 為準；離職立即 401 | `backend/app/deps.py` |
| 防 XSS | React 預設跳脫，專案沒有用 `dangerouslySetInnerHTML`；**沒有** Content-Security-Policy | |
| CORS | 只允許 `CORS_ORIGINS` 列出的網域 | `backend/app/main.py` |

## 兩種壞人

- **XSS（混進來的小偷）**：惡意 JS 在我們的網頁裡執行。看得到網頁能看到的東西（包括 `localStorage`），也能用使用者的身分發請求。來源：使用者輸入被當 HTML 執行、第三方 script 被竄改（例如 Google 登入的 script、npm 套件供應鏈攻擊）。
- **CSRF（騙你刷卡的人）**：使用者逛別的網站時，那個網站叫瀏覽器對我們的系統發請求。只有「瀏覽器會自動帶出去的東西」（cookie）才會被利用；token 要前端自己放進 header，就不怕 CSRF。

## 放在不同地方的差異

| 放哪裡 | 比喻 | 方便 | XSS | CSRF |
|---|---|---|---|---|
| **localStorage（目前）** | 放在桌上抽屜 | 關掉瀏覽器還在 | **會被偷走**，帶回家用到過期 | 不怕 |
| sessionStorage | 桌上，下班收走 | 關分頁就沒了，每個分頁要各自登入 | 會被偷走，只是能用的時間短 | 不怕 |
| 記憶體（React state） | 一直拿在手上 | 重新整理就要重新登入（通常搭配 refresh token） | 比較難偷 | 不怕 |
| httpOnly cookie | 交給警衛保管 | 瀏覽器自動帶 | **偷不走**；但小偷仍可趁網頁開著時冒用身分 | **怕**，要另外防（`SameSite`、CSRF token） |

重點：沒有一個位置能同時擋掉兩種攻擊。localStorage 的風險是 XSS，cookie 的風險是 CSRF；不管放哪裡，**XSS 一旦發生都能趁網頁開著時冒用身分**，差別只在 token 能不能被帶走。

## 鎖 IP 能擋什麼

| 情況 | 鎖 IP 有沒有用 |
|---|---|
| XSS 把 token 偷走，在外面用 | ✅ IP 不對，進不來 |
| 密碼被釣魚騙走，在外面登入 | ✅ |
| XSS 趁網頁開著直接發請求 | ❌ 請求來自院所電腦，IP 正確 |
| CSRF | ❌ 一樣是院所裡使用者的瀏覽器發的 |

- 價值是「卡被偷了也只能在院所裡用」。
- 麻煩：浮動 IP 要申請固定 IP、每個分院都要登記、治療師在外面（到府、手機 4G）用不了；客戶端（LINE LIFF）不能鎖，只能鎖員工 API。
- 要做的話放在 AWS 那一層（WAF 或 security group），不寫在程式裡；也不用處理經過 ALB / CloudFront 要讀 `X-Forwarded-For` 才拿得到真實 IP 的問題。

## 主流作法（商業 CRM）

好幾層疊在一起，不靠單一一招：httpOnly cookie 存登入狀態、`SameSite` + CSRF token、CSP、兩步驟驗證或 SSO、閒置自動登出、操作紀錄、IP 限制（選配，通常由管理員自己決定開不開）。醫療院所系統因為有病歷，常再限制「只能在院內電腦使用」（院內網路、VPN、裝置憑證）。

## 改進方向

依投資報酬率排序：

1. **上線只走 HTTPS**：必做。cookie 若之後改用也要加 `Secure`。
2. **加 Content-Security-Policy header**：限制只能載入自己網域與 Google 登入的 script，部署時在 nginx / CloudFront 設定即可，不用改程式。
3. **閒置自動登出**：例如 30 分鐘沒操作就登出，避免櫃台電腦沒人時被別人用。前端計時即可。
4. **讓 token 可以作廢**：目前登出、重設密碼後舊 token 仍有效到過期。做法：`employee` 加 `token_version`（或 `password_changed_at`），簽進 token；`deps.py` 本來就每次重查員工，比對不同就 401。登出、重設密碼、管理員強制登出時把版本 +1。
5. **鼓勵 Google 登入並開兩步驟驗證**：密碼被盜也登不進去（Google 登入已做好，等設定 `GOOGLE_CLIENT_ID`）。
6. **縮短 `JWT_EXPIRE_HOURS`**：搭配第 4 點或 refresh token，被偷時影響範圍更小。
7. **改用 httpOnly cookie**（最完整、改動最多）：後端登入時 `Set-Cookie`（`HttpOnly; Secure; SameSite=Strict`），`deps.py` 改讀 cookie，前端拿掉 `localStorage` 與 header。前端與 API 放在同一個網域（例如 CloudFront 把 `/api` 轉給後端）就能用 `SameSite=Strict`，CSRF 問題少很多，也不用處理跨網域 cookie。
8. **鎖 IP（選配）**：只鎖員工 API，放在 AWS WAF 或 security group。

# 資料庫連線與路由

## 後端用哪個資料庫帳號

- 後端只用**一個**資料庫帳號連線：`backend/.env` 的 `DB_CONNECTION_STRING`（`UID=booking_app_api`）→ `app/config.py` → `app/db.py` 的 `_connect()`。所有請求共用同一個連線池，連登入（`usp_get_employee_login`）也是用這個帳號查。
- 資料庫不知道「現在是哪個人」。是不是管理員、屬於哪間分院，由後端判斷，再把 `employee_id` 以 `@operator` 傳給 SP。
- 管理員與員工**共用** `booking_app_api`，差別擋兩次：
  1. 後端 `deps.get_operator()`：每個請求用 token 的 `sub` 重查 `vw_employee_details`（不用 token 裡的職位與分院），`is_admin`、`clinic_filter` 決定能不能做（403）。
  2. SP：檢查 `@operator` 在職；管理員專用的 SP 另外檢查 `position_id = 1`。
- 帳號本身只有 view / function 的 `SELECT` 與 SP 的 `EXECUTE`，沒有任何表格權限（`db/security/setup_logins.sql`）。後端就算被 SQL injection，也讀不到 `password_hash`、無法繞過 SP 改 `booking`。

## main.py 是路由表

- `uvicorn app.main:app` 啟動時，`main.py` **只執行一次**：建立 `app`、加 middleware（CORS）、註冊 exception handler，再用 `app.include_router(router, prefix="/api", dependencies=...)` 把各 router 的路由加進**同一張路由表**。
- 網址 = `main.py` 給的 prefix + router 自己的 prefix + 路徑，例如 `/api` + `/settlements` + `/day`。
- `include_router` 不是把請求轉交給另一支程式，而是把 router 檔案裡每條路由（method + 網址 + 處理函式）複製進 `app` 的表；`dependencies` 讓這組路由全部先經過同一個檢查（例如 `get_operator`）。
- 每個請求**不會重新執行 main.py**，而是 FastAPI 拿 method + 網址去查這張表：

```
請求 GET /api/settlements/day
  → uvicorn → middleware（CORS）
  → 查路由表：settlements.py 的 get_day()（找不到就 404）
  → 先跑 dependency（get_operator：驗 token、查操作者）
  → get_day() 呼叫 db.run(...) 查資料庫
  → 回傳 JSON；途中的錯誤由 main.py 註冊的 exception handler 轉成 {"code", "message"}
```

## 之後加上客戶帳號（LINE LIFF）

另一個帳號 `booking_client_api`（user `client_api`）目前授權 `usp_bind_client_line`、`vw_client_booking_check`，`dbo.client` 有 RLS（見下一節）；後端 LIFF API 還沒做。做 LIFF 時：

| | 員工後台 | 客戶（LIFF） |
|---|---|---|
| 網址（`main.py` 的路由表） | `/api/...` | `/api/liff/...` |
| 收哪種 token（`deps.py`） | `aud = employee`（已完成） | `aud = client` |
| 用哪個資料庫物件（router 的 import） | `app_db` | `client_db` |
| 資料庫帳號（`.env` → `config.py` → `db.py`） | `booking_app_api` | `booking_client_api` |
| 資料庫允許做什麼 | 員工用的 view、所有 SP | 客戶專用 view / SP + RLS（已完成） |

- **網址決定由哪個 router 處理，router 決定用哪個資料庫帳號**：每個 router 檔案只 import 一個 db 物件，寫程式時就固定，不在執行時依身分切換。
- 網址誰都能打，所以還要看 token 的 `aud`：員工 token 打 `/api/liff/...`、客戶 token 打員工 API，都在 `deps.py` 回 401。
- `client_db` 查詢時，同一個 batch 先 `sp_set_session_context`（`line_id`）再查，RLS 依 `SESSION_CONTEXT` 只回這個人的資料。不能分成兩次呼叫，也不能用 `@read_only = 1`：見下方「連線池」。

# Row-Level Security（客戶 RLS）

程式：`db/repeatable/rls/rls_client.sql`（2026-12-09）。目的：`client_api` 只看得到**自己**的資料。後端照樣寫 `WHERE line_id = ?`，RLS 是第二層：後端漏寫 WHERE、之後新增的客戶 view，資料庫也只會回本人的。

## function 與 policy 的分工

```sql
-- function：規則本身（回傳 1 列 = 看得到，0 列 = 看不到）
CREATE OR ALTER FUNCTION dbo.fn_rls_client(@line_id NVARCHAR(50))
RETURNS TABLE
WITH SCHEMABINDING
AS
RETURN
	SELECT 1 AS is_visible
	WHERE USER_NAME() <> N'client_api'                                 -- 不是客戶帳號 → 放行
	   OR @line_id = CAST(SESSION_CONTEXT(N'line_id') AS NVARCHAR(50)); -- 客戶 → line_id 要相符

-- policy：把規則掛到哪張表、用哪個欄位當參數、什麼類型
CREATE SECURITY POLICY dbo.pol_client_line
ADD FILTER PREDICATE dbo.fn_rls_client(line_id) ON dbo.client
WITH (STATE = ON);
```

| | function（`fn_rls_client`） | policy（`pol_client_line`） |
|---|---|---|
| 決定什麼 | **看得到 / 看不到的判斷** | **套在哪張表**（`dbo.client`）、**拿哪個欄位傳進去**（`line_id`）、類型（FILTER）、開或關 |
| 不知道什麼 | 自己掛在哪張表：沒有 `FROM`，只算參數、`USER_NAME()`、`SESSION_CONTEXT` 組成的條件 | 規則的內容 |

- 比喻：function 是門口的檢查規則，policy 是把檢查員派到哪個門口。
- 用 `line_id` 限制，是 **function 的條件**決定的；`line_id` 這個值從 `client` 的哪一欄來，是 **policy** 決定的。
- inline function 會被展開成查詢的 WHERE，等於自動在 `dbo.client` 後面加上 `WHERE USER_NAME() <> N'client_api' OR line_id = SESSION_CONTEXT(...)`，用得到 `line_id` 的索引。所以述詞規定要用 inline TVF。
- 沒有 `FROM` 的 SELECT 是合法的：`SELECT 1 WHERE 條件`，條件成立回 1 列、不成立回 0 列。

| 想改的事 | 改哪裡 |
|---|---|
| 判斷條件（多放行某個帳號、改用別的 session key） | function |
| 掛到另一張表、換輸入欄位、加 BLOCK 述詞、暫時關掉（`STATE = OFF`） | policy |

## 查詢時發生什麼

`client_api` 設定 `line_id = Uaaa` 後查 `vw_client_booking_check`：

| client 列 | 傳進去的 `@line_id` | 不是 client_api？ | 與 SESSION_CONTEXT 相符？ | 結果 |
|---|---|---|---|---|
| 陳怡君 | Uaaa | 否 | 是 | 看得到 |
| 王小明 | Ubbb | 否 | 否 | 濾掉 |
| 林美玲 | NULL | 否 | UNKNOWN | 濾掉 |

- `app_api`（員工）、`dbo`（部署、seed）在第一個條件就成立，全部看得到。
- `client_api` 沒設定 `line_id` 時 `SESSION_CONTEXT` 是 NULL，一列都看不到。

## 只鎖 client，booking 是間接的

- RLS 鎖的是 **`client` 的列**，`booking` 本身沒有過濾。
- `vw_client_booking_check` 用 **INNER JOIN `client`**：別人的 client 列被濾掉，別人的預約就對不上而消失。
- 所以給 `role_client` 的 view **一律 INNER JOIN `client`**：LEFT JOIN 會留下別人的預約（客戶欄位變 NULL，時間與治療師都看得到），不 join `client` 會看到所有人的。
- 不掛在 `booking`：`booking` 沒有 `line_id`，要經過 `client_purchased` 才找得到，員工每次查日曆、業績都要多付這個成本。之後「客戶查可預約的空時段」本來就要讓所有人看到，不 join `client` 正好。

## SP 裡一樣會被過濾

- ownership chaining 只跳過**權限**檢查，`USER_NAME()` 仍是呼叫者。`client_api` 呼叫的 SP 讀 `client` 也只看得到自己。
- `usp_bind_client_line` 綁定前客戶的 `line_id` 還是 NULL，以 `client_api` 執行會一筆都查不到（每次 51404），51406 也檢查不到別人。所以加 `WITH EXECUTE AS OWNER`，以 dbo 執行。
- 之後 `client_api` 呼叫、需要看整張 `client` 的 SP 都要這樣做。

## WITH SCHEMABINDING

- 把物件和它依賴的結構綁在一起：被綁住的欄位不能 ALTER、表格不能 DROP（沒用到的欄位照常改）。沒加的話修改會成功，等下次查詢才出錯。
- RLS 規定述詞函式一定要加：安全規則不能因為有人改了欄位而悄悄失效。真正綁住 `client.line_id` 的是 policy（policy 預設也是 SCHEMABINDING，並要求函式也要加）。
- 代價：
  - 被 policy 使用的函式不能 ALTER，所以 `rls_client.sql` 每次都「刪 policy → 改函式 → 建 policy」。
  - migration 要改 `client.line_id` 或 DROP `client` 時，先 `DROP SECURITY POLICY dbo.pol_client_line;`，跑完 `deploy.ps1`（最後一步 `== rls`）會重建。
- `CLAUDE.md` 規定 function 不加 SCHEMABINDING，RLS 是唯一的例外，所以放在 `repeatable/rls` 而不是 `repeatable/functions`。

## SESSION_CONTEXT

- 每個資料庫連線各自的「鍵 → 值」儲存區，同一個連線上的查詢、view、function、SP 都讀得到。

```sql
EXEC sp_set_session_context @key = N'line_id', @value = N'Uaaa', @read_only = 1;
SELECT SESSION_CONTEXT(N'line_id');   -- Uaaa
```

| 特性 | 說明 |
|---|---|
| 範圍 | 只屬於這個連線，別的連線讀不到 |
| 生命週期 | 連線關閉時清掉。從連線池取回時：Windows 會重置（清掉）；**Linux 的 unixODBC 不會重置，上一個請求的值還在** |
| 沒設定 | NULL，述詞比對不成立 |
| `@read_only = 1` | 同一個連線不能再改（改了回 15664）。**後端不用**：見下方「連線池」 |
| 型別 | `sql_variant`，所以述詞要 `CAST(... AS NVARCHAR(50))` |

- 為什麼要它：述詞的參數只能是表格欄位（由 policy 傳入），「現在是哪位客戶」不是欄位；所有客戶又共用 login `client_api`，從帳號分不出是誰。所以由後端告訴資料庫。
- 放的是 LINE 的 `line_id`（後端驗證 LINE ID token 後取得），不是 `client_id`：同一個人在各分院有多筆 client，但綁同一個 LINE。
- 後端一定要在**同一個 batch** 設定再查詢，連線池會把同一個連線輪流給不同請求：

```python
cursor.execute(
    "EXEC sp_set_session_context @key = N'line_id', @value = ?;"
    "SELECT ... FROM dbo.vw_client_booking_check WHERE line_id = ?;",
    line_id, line_id,
)
```

### 連線池（踩過的坑）

- 一開始用 `@read_only = 1`，本機（Windows）pytest 全過，CI（Linux）卻失敗：Linux 的 unixODBC 連線池把連線交給下一個請求時**不重置**，上一位客戶設的唯讀 `line_id` 還在，第二位客戶設定時回 15664。
- 15664 不會中止 batch，後面 `SELECT` 的結果留在連線上沒讀，這條連線回到池子後，之後每個請求都是 `Connection is busy with results for another command`，連員工的 API 也一起壞掉（CI 與 tunnel 的容器都是 Linux）。
- 解法：不用唯讀，每個 batch 開頭都覆蓋（設定失敗整個 batch 就失敗，不會用錯的身分查）；`db.py` 出錯時 `cursor.cancel()` 丟掉沒讀的結果，一次錯誤不會讓連線池壞掉。
- 在容器裡重現：`docker compose run --rm --no-deps api python <腳本>`，同一條連線（`@@SPID` 相同）連續設兩次唯讀的值，第二次就是 15664。

- RLS 仍然相信後端給的 `line_id`：它防的是漏寫 WHERE、新 view 忘了篩選、大部分 injection，不防後端把錯的 `line_id` 放進去。

## 怎麼測

用 `EXECUTE AS USER` 模擬帳號（要用能 impersonate 的帳號執行，例如本機 sysadmin）：

```sql
EXECUTE AS USER = N'client_api';
EXEC sp_set_session_context @key = N'line_id', @value = N'U7fe8...', @read_only = 1;
SELECT * FROM dbo.vw_client_booking_check;   -- 只剩這位客戶的
REVERT;
```

要測：客戶只看得到自己、沒設定看不到、同一條連線換一位客戶看到的是新的那位、`app_api` 不受影響（pytest）、綁定 SP 照常運作。
