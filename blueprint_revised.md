# 主題: 自費物理治療預約與客戶管理系統

## 專案內容
### 1. 簡述
此系統主要功能包含協助客戶與治療師之間的治療課程預約、院所治療師管理、客戶管理、業績報表統計以及自動備份。前端頁面透過 Vite 打包，後端 API 以 Docker 容器化部署，資料庫備份後還原至雲端，最終將整套服務部署上 AWS。

加分項目預計整合 Line MessageAPI 自動推送客戶預約提醒、透過 Line LIFF 讓客戶直接在 Line 查詢預約，以及以 AI agent 用自然語言協助員工完成購課、約課、銷課。

### 2. 主要使用工具
|功能|技術工具|
|---|---|
|網頁前端|React/Vite（Node.js 僅用於開發與打包，部署後為靜態檔案）|
|後端API|Python FastAPI|
|資料庫|SQL server|
|容器化部署|Docker|
|雲端部署|AWS（見「整合AWS架構」）|
|CI/CD|GitHub Actions|
|Line推播通知與查詢預約（加分項）|MessageAPI、LIFF|
|AI agent（加分項）|Amazon Bedrock|

### 3. 專案功能
#### 1. 預約與客戶管理
   - 範例畫面（參考畫面）
   - ![預約系統頁面](./images/booking.png)

|功能|技術|
|---|---|
|以日曆模式顯示預約狀況|fetch DB中的預約紀錄|
|開設時段/約課/買課/報到/取消|以stored procedure寫入DB|
|業績統計數據|以views、functions現算數據|

**業務流程**

```mermaid
flowchart TD
    A["員工開設可預約時段<br/>usp_create_booking"] --> D
    B["新客戶建檔<br/>usp_add_client"] --> C["購買課程<br/>usp_purchase_course"]
    C --> D["客戶預約已開設的時段<br/>usp_booking_client"]
    D --> F{"客戶到院?"}
    F -->|"到院"| G["報到 → 治療師填寫治療紀錄 → 完課"]
    F -->|"取消"| H["堂數回補；客戶取消時同一時段回到可預約"]
    G --> K["扣 1 堂"]
    K --> L["業績與抽成列入報表"]
```

#### 2. 權限管理

|角色|login|user|role|權限|
|---|---|---|---|---|
|系統管理員、員工|booking_app_api|app_api|role_app|員工後台用到的 view / function（`SELECT`）與 SP（`EXECUTE`）；員工可讀取所有預約與業績、可替任何員工開設時段、約課、取消（櫃台代約）。管理員限定的操作（員工管理）由後端與 SP 檢查職位|
|客戶|booking_client_api|client_api|role_client|綁定 LINE 帳號（`usp_bind_client_line`）；查自己的基本資料（`vw_client_line_profile`）與已預約的課（`vw_client_booking_check`）；`dbo.client` 有 RLS，只看得到自己的列|

- 建立腳本：`db/security/setup_logins.sql`（密碼以 sqlcmd 變數傳入、不進 git）。login 是整台伺服器共用，名稱帶專案前綴 `booking_`。管理員與員工共用 `app_api`：兩者的差別已由後端與 SP 擋下，資料庫帳號再分開只是重複防守，後端還得依登入者切換連線池。



**驗證與資料權限流程（JWT + RLS）**

```mermaid
sequenceDiagram
    participant U as 使用者
    participant API as FastAPI
    participant DB as SQL Server

    U->>API: 登入（員工：帳號密碼或 Google（白名單 = 員工 email））
    API-->>U: 發給 JWT（aud = employee，內含 employee_id、角色）
    Note over U,API: 客戶不經過登入 API：在 LINE 開啟 LIFF，由 LINE 發 ID token
    U->>API: 之後每次請求帶 token（員工：JWT／客戶：LINE ID token）
    API->>API: 員工：驗證 JWT，檢查角色可否呼叫此 API／客戶：向 LINE 驗證 ID token，取得 line_id
    API->>DB: 以對應角色連線；客戶另以 sp_set_session_context 寫入 line_id
    DB->>DB: 客戶連線時，RLS 依 SESSION_CONTEXT 過濾資料列
    DB-->>API: 回傳結果
```

- **JWT（應用層）**：識別「網頁上是誰在操作」，並依角色決定能呼叫哪些 API。
- **RLS（資料層）**：DB 連線池看到的永遠是同一個 login，無法分辨使用者，因此 API 每次請求先把使用者 id 寫入 `SESSION_CONTEXT`，再由 Row-Level Security 判斷資料列：
  - 客戶：**FILTER predicate**，只看得到自己的預約 ✅ 已完成（DB：`db/repeatable/rls/rls_client.sql`；後端：`backend/app/routers/liff.py`，以 `booking_client_api` 連線）
    - 原則 `pol_client_line` 掛在 `dbo.client`、述詞 `fn_rls_client(line_id)`：使用者是 `client_api` 時只看得到 `line_id = SESSION_CONTEXT(N'line_id')` 的列；其他使用者放行。寫入 SESSION_CONTEXT 的是 LINE 的 `line_id`（驗證 LINE ID token 後取得），不是 `client_id`：同一個人在各分院有多筆 client，但綁同一個 LINE
    - 只過濾 `client`，`booking` 靠客戶端 view 的 INNER JOIN `client` 間接濾掉，不在 `booking` 掛述詞（要經過 `client_purchased` 才找得到 `line_id`，員工每次查預約都要多付這個成本）
    - `usp_bind_client_line` 加 `WITH EXECUTE AS OWNER`：綁定前客戶的 `line_id` 還是 NULL，以 `client_api` 執行會一筆都查不到
  - 員工：不設 RLS，員工之間可互相代約、互看預約與業績。
- **員工各自登入、權限共用**：每次操作都記錄在 `booking_log`（誰、何時、做了什麼），治療紀錄也能追溯到撰寫人。不採用公共帳號。
- **最小權限**：
  - 寫入：只授予 `EXECUTE`（stored procedure），不能直接寫入資料表。
  - 讀取：授予 view / function 的 `SELECT`，不開放 base table（避免讀到 `password_hash` 等欄位）；登入驗證另以 stored procedure 處理。
- 員工密碼以 bcrypt 雜湊後存入 `employee.password_hash`，不儲存明碼。

**token 的存放與限制**（分析與比較見 `note.md` 的「JWT」）
- 前端把 JWT 存在 `localStorage`，每次請求放進 `Authorization: Bearer`；有效 8 小時（`JWT_EXPIRE_HOURS`）。JWT 只有簽章、不加密，因此只放 `employee_id`、帳號、職位、分院，不放個資。
- 後端只信任 token 的 `employee_id`，職位、分院、是否離職每次請求重查資料庫：轉調立即生效，離職立即失效。
- 防護：React 預設跳脫輸出（不使用 `dangerouslySetInnerHTML`）防 XSS；token 不放 cookie，所以沒有 CSRF 問題；正式環境只走 HTTPS。
- 已知限制：登出、重設密碼不會讓已發出的 token 失效（到期前仍可使用）；`localStorage` 遇到 XSS 時 token 可被讀走。改進項目列在「7. 範圍分級」。

#### 3. 每日固定時段自動備份資料庫
使用 RDS 自動備份（每日備份時段設定在台北凌晨 3:00，保留 7 天），展示前另外建立手動 Snapshot。本機資料庫以 `.bak` 上傳 S3 後，以 RDS 原生還原功能搬上雲端。

#### 4. CI/CD: 更新專案後push Github，Action後自動進AWS
GitHub Actions 透過 OIDC 取得 AWS 短期憑證（不在 GitHub 存放 AWS 金鑰）：
- 前端：`vite build` → 同步至 S3 → 清除 CloudFront 快取
- 後端：`docker build` → 推送至 ECR → 更新服務（依方案為 ECS Service 或 EC2 上的 docker compose）

另一種不用 AWS 的部署（獨立 repo `Herbage-bit/booking_CRM_system_firebase`，原專案 `Herbage-bit/booking_CRM_system` 不受影響）：前端放 **Firebase Hosting**，push main 且 CI 通過後自動部署；後端容器跑在自己的電腦，以 **Cloudflare Tunnel** 對外提供 HTTPS 的 API 網址（不開任何對外 port）。前端與 API 不同網域，由後端 CORS 放行前端網址；後端與資料庫的更新仍手動執行。細節見 `system_layout.md` 4-6。
---
### 4. 資料庫設計
#### mock data設計
1. 三家分院，各三位物理治療師

|分院|姓名|性別|年資|年紀|
|---|---|---|---|---|
|台北|Sam|male|3|28|
|台北|Mia|female|1|25|
|台北|Max|male|5|33|
|台中|Amy|female|8|39|
|台中|Ben|male|2|27|
|台中|Zoe|female|10|42|
|台南|Jay|male|6|32|
|台南|Eva|female|4|29|
|台南|Tom|male|6|31|

2. 治療項目

|治療項目|堂數|定價|抽成|
|---|---|---|---|
|徒手治療|1|2000|0.5|
|高階儀器|1|1500|0.4|
|徒手治療五堂|5|9500|0.5|

- 實作：`db/seed/seed_mock_data.sql`（重灌前先跑 `db/seed/reset_mock_data.sql`）✅ 已完成
  - 日期相對於執行當天：過去約 4 個月的購買與預約歷史，加上未來 3 週的預約與空時段。
  - 過去的資料直接 INSERT（SP 一律用現在時間，無法寫入過去的時段），`booking_log` 比照 SP 的寫法；今天之後的購課、開時段、約課、取消、改期都呼叫 SP。
  - 除了上面的分院、治療師、療程，另外加入測試用的資料：管理員 Admin（`employee_id` = 1）、已停業的高雄分院、已離職的治療師 Leo（台中）、已停售的「徒手治療五堂（舊價）」、客戶 49 位（部分綁定 LINE、部分沒留電話；其中一位在兩間分院各有一筆，同電話、同 email；約 1/4 沒留 email；32–49 只有過去約 5 個月的紀錄，讓每間分院的歷史資料都有上百筆）、退費 8 筆（每間分院至少 2 筆，都是一堂都還沒上過就全額退）、爽約與取消（客戶取消、治療師取消）。
  - 員工的 `password_hash` 是開發用密碼的 bcrypt hash（密碼寫在 seed 開頭），正式環境不可使用 seed。

3. DB table設計
```mermaid
erDiagram

clinic ||--|{ employee : "院所"
position ||--|{ employee : "身份"
clinic ||--|{ client: ""
position ||--o{ client: "身份是客戶"
therapy_list||--|{ client_purchased: ""
client||--|{ client_purchased: "購買紀錄"
client_purchased |o--o{ booking: "預約時才綁定"
employee ||--o{ booking: "上課治療師"
clinic ||--o{ booking: "時段所在分院"
booking ||--|{ booking_log: "操作紀錄"
employee |o--o{ booking_log: "操作者"
employee ||--o{ booking_log: "當時的上課治療師（快照）"
client_purchased |o--o{ booking_log: "當時的購買紀錄（快照）"
clinic ||--o{ booking_log: "當時的分院（快照）"
employee ||--o{ client_purchased: "建立購買的員工"
employee |o--o{ client_purchased: "辦理退費的員工"
clinic ||--o{ daily_settlement: "每日結帳（一天一筆）"
employee ||--o{ daily_settlement: "結帳的員工"


clinic{
    INT clinic_id "PK"
    NVARCHAR(20) clinic_name
    DATE closed_on "結束營業日，NULL 表示營業中"
}

position{
    INT position_id "PK"
    NVARCHAR(20) position_name
}

employee{
    INT employee_id "PK"
    NVARCHAR(20) employee_name
    INT position_id "FK 職位"
    INT clinic_id "FK 待的分院"
    NVARCHAR(50) username "登入帳號"
    NVARCHAR(255) password_hash "bcrypt 雜湊後的密碼"
    NVARCHAR(254) email "必填，全系統不可重複"
    NVARCHAR(20) phone
    NVARCHAR(10) sex "male / female / unknown"
    DATE birth_on "出生日"
    DATE on_board_date "到職日"
    DATE resigned_on "離職日，NULL 表示在職"
}

client{
    INT client_id "PK"
    NVARCHAR(20) client_name
    INT clinic_visit "FK 所屬分院，建檔後不可改"
    INT position_id "FK 身份是客戶"
    NVARCHAR(50) line_id "未來會綁定line_id"
    NVARCHAR(20) phone "同一分院內不可重複，NULL = 沒留電話"
    NVARCHAR(254) email "同一分院內不可重複，NULL = 沒留 email"
    NVARCHAR(10) sex "male / female / unknown"
    DATE birth_on "出生日"
    DATE first_visit_on "第一次治療日"
}

therapy_list{
    INT list_id "PK"
    NVARCHAR(20) list_name "產品名稱"
    DECIMAL(10,2) price "售價"
    DECIMAL(10,2) commission_rate "抽成比例，0 ~ 1，只到整數百分比"
    INT session_count "此療程有幾堂課"
    DATE retired_on "停售日"
}

client_purchased{
    BIGINT purchased_id "PK"
    INT client_id "FK 誰買的"
    INT purchased_list_id "FK 買哪一種課"
    DATETIME2(3) purchased_at
    INT purchased_operator "FK 建立購買的員工"
    DATETIME2(3) refund_at
    NVARCHAR(100) refund_reason "退費原因"
    INT refund_operator "FK 辦理退費的員工，與 refund_at 同時有值"
}

booking{
    BIGINT booking_id "PK"
    BIGINT purchased_id "FK 開設時段時為 NULL，客戶預約後才寫入"
    INT employee_id "FK 上課老師是誰"
    INT clinic_id "FK 時段所在分院，開設時取治療師當下的分院，業績依此歸屬"
    DATETIME2(0) started_at "課程開始時間"
    DATETIME2(0) ended_at
    NVARCHAR(20) status "pending / booked / completed / canceled / no_show"
    DATETIME2(3) created_at "創建時間"
    DATETIME2(3) booked_at "客戶預約時間"
    DATETIME2(3) completed_at "完課時間"
    NVARCHAR(2000) therapy_record "治療紀錄"
}

booking_log{
    BIGINT log_id "PK"
    BIGINT booking_id "FK 哪一筆預約"
    NVARCHAR(20) action "create / book / update / cancel / complete / no_show"
    NVARCHAR(20) from_status "操作前狀態"
    NVARCHAR(20) to_status "操作後狀態"
    NVARCHAR(10) actor_type "employee / client / system"
    INT operator "FK 操作的員工，僅 employee 時有值"
    DATETIME2(3) acted_at "操作時間"
    BIGINT purchased_id "FK 快照：操作完成後的購買紀錄，pending 時為 NULL；客戶取消例外，記被取消的購買紀錄"
    INT employee_id "FK 快照：操作完成後的上課治療師"
    INT clinic_id "FK 快照：操作完成後的時段分院"
    DATETIME2(0) started_at "快照：操作完成後的開始時間"
    DATETIME2(0) ended_at "快照：操作完成後的結束時間"
    NVARCHAR(200) reason "使用者輸入的原因，例如取消原因"
    NVARCHAR(200) note "系統產生的說明，例如客戶取消後時段重新開放"
}

daily_settlement{
    INT settlement_id "PK"
    INT clinic_id "FK 分院（客戶的所屬分院）"
    DATE settled_on "結帳的營業日，不可晚於結帳當天"
    DECIMAL(12,2) expected_amount "結帳當下的系統金額：當天購買 − 退費，由 SP 計算"
    DECIMAL(12,2) short_amount "短少金額，0 = 金額無誤，不可為負"
    DATETIME2(3) settled_at "結帳時間"
    INT settled_operator "FK 結帳的員工"
}


```

**設計說明**
- **開設時段**：員工先以 `usp_create_booking` 開設一筆 `booking`（只有治療師與時間，`purchased_id` 為 NULL），客戶預約時再以 `usp_booking_client` 寫入 `purchased_id`。
- **預約狀態**：`pending`（開放預約）→ `booked`（已預約）→ `completed`（完課）/ `no_show`（爽約）；員工取消（撤掉空時段、治療師請假）把 `pending` 或 `booked` 改為 `canceled`；客戶取消則把同一列改回 `pending`，時段重新開放。各狀態對應的欄位（`purchased_id`、`booked_at`、`completed_at`）由 CHECK constraint 保證一致，詳見 `db/schema.md`。
- **時段不可重疊**：同一治療師的時段不可重疊（開設、修改時段時檢查）；同一客戶的預約也不可重疊，跨療程、跨治療師都算（約課、修改已預約時段時檢查）。已取消的時段不計。
- **取消的時間限制**：時段開始後（含開始那一刻）不能取消，只能記完課或爽約；開始前不能記爽約；完課沒有時間限制。
- **取消而不刪除，一個時段只有一列**：員工撤掉沒人預約的空時段，也是改成 `canceled`，不刪除資料。客戶取消時同一列回到 `pending`（清掉購買紀錄），不另開新列；被取消的是誰、何時、原因都記在 `booking_log`（客戶取消那筆 log 的 `purchased_id` 例外記被取消的購買紀錄）。`booking` 不存取消時間與取消者（V010 移除 `canceled_at`、`canceled_by`）；誰要取消看 log 的狀態變化（`→ pending` 客戶取消、`→ canceled` 員工取消），誰在系統上操作看 `booking_log.operator`（例如客戶打電話請櫃台取消：客戶取消、操作者是櫃台員工）。
- **客戶依分院隔離**（V011）：客戶只能在所屬分院上課，各分院只看得到自己的客戶（管理員可看全部；後端依登入者的分院篩選與擋寫入，不相信前端傳的分院，見 `system_layout.md` 4-3）。客戶要去別的分院，就在那間分院另建一筆 client，所以同一個人在不同分院會有多筆 client；電話、LINE 帳號改為同一分院內不可重複（V012 新增的客戶 email 也一樣）。所屬分院建檔後不能改；約課、改派已預約的時段都要符合客戶所屬分院（由 SP 檢查）。
- **身份**：`position_id` 1 = 管理員、2 = 員工、3 = 客戶。客戶建檔時由 `usp_add_client` 固定寫入 3。
- **離職**：已登記離職日（即使還沒到）的治療師不能再開新時段；離職日之前已開好的時段照常可約，離職日當天（含）之後的時段不能預約；員工作為操作者時，到離職日當天才失去權限。
- **價格與抽成的歷史紀錄**：`therapy_list` 中已上架的品項**不直接修改價格或抽成**。需要調整時，將舊品項填入 `retired_on` 停售，再新增一筆新品項。舊的購買紀錄仍指向原品項，歷史業績不會被改價影響。
- **單堂價格**：不另外存欄位，以 `price / session_count` 在 view 中計算。
- **營收認列（實收）**：購買時認列售價，退費時認列負的售價全額（只有一堂都還沒上過的購買能退費），以客戶的所屬分院歸屬（`vw_revenue_detail`）。
- **業績認列**：課程完成時，以單堂價格 × 抽成比例，認列給實際上課的治療師。之後退費，已完成的課仍照算業績。
- **分院歸屬**：時段開設時記下所在分院（`booking.clinic_id`，取治療師當下所屬的分院；治療師不跨分院），分院業績依此計算，治療師之後轉調不會把過去的業績帶到新分院。
- **續課率**：只有「未退費、且至少完成一堂課」的購買才算數；在這樣的購買中有 2 筆以上的客戶算續課。從開業累計到截止時間計算，可依員工（該員工至少上過一堂的購買）、依療程（同一療程買 2 次以上）、依分院（客戶的所屬分院）篩選（見 `fn_rebuy_rate`）。
- **操作紀錄**：每支寫入 `booking` 的 SP 在同一個 transaction 內寫一筆 `booking_log`，建立者、約課者、取消者等都從這裡查，`booking` 本身不存操作者。每筆 log 另外記下操作完成後的快照（購買紀錄、治療師、分院、起訖時間），所以換療程、換治療師、改時間之後，歷程仍然顯示當時的內容；操作前的值就是前一筆 log 的快照；例外是客戶取消那筆 log 記被取消的購買紀錄，不是操作後的 NULL。
- **購買與退費的操作者**：購買紀錄只有購買、退費兩個事件，各發生一次且退費後不能恢復，所以不另開 log 表，直接在 `client_purchased` 記 `purchased_operator`、`refund_operator`（與 `refund_at` 同時有值）。記的是在系統上操作的員工，不是銷售人員，不用來算業績。
- **每日結帳**（V013）：櫃台每天核對一次各分院的收款，系統金額 = 當天購買 − 當天退費（與營收同一套規則，以客戶的所屬分院歸屬，不算完課）。確認無誤存短少 0，金額不符時記下短少多少；一間分院一天只能結一次、結過不能改（`uq_daily_settlement_clinic_id_settled_on`）。系統金額由 `usp_settle_daily` 從 `vw_revenue_detail` 計算並存下快照，結帳後當天又有購買或退費不會改動已結的紀錄。購買、退費可以補登過去的時間，但不能補登到已經結帳的日子（50706、50808）。

4. view / function設計
   - 底層 view：`vw_booking_detail`，將 `booking`、`client_purchased`、`therapy_list`、`client`、`employee`、`clinic` 合併成「一筆預約一列」，單堂價格與抽成等計算欄位只在這裡定義一次。需要這些欄位的 view（例如 `vw_employee_performance_detail`）一律建在它上面，不自己重算，部署時它要先建。
   - 一般查詢（日曆、預約列表）：後端直接 `SELECT` view，由 Python 以參數化查詢組合篩選條件（日期區間、分院、治療師、狀態等可選條件）、排序與分頁，方便客製化調整。
   - `vw_booking_detail` 不 join `booking_log`（一筆預約有多筆 log，會讓列數倍增），操作歷程另外查。
   - `vw_booking_log_detail`：預約操作歷程，「一筆 log 一列」。療程、治療師、分院、時段從 log 的快照 join（不是 booking 目前的值）。後端以 `WHERE booking_id = ? ORDER BY acted_at, log_id` 查詢，前端比較相鄰兩筆即可顯示「療程 A → 療程 B」✅ 已完成
   - `vw_client_purchased`：客戶購買紀錄與剩餘堂數，「一筆購買紀錄一列」（含尚未約過的療程）；另含客戶電話與所屬分院、療程售價、購買與退費的操作者姓名。CRM 頁面、療程管理（依分院、購買或退費時間篩選）與預約時挑選療程都由後端 `SELECT` 這個 view 再組 WHERE ✅ 已完成
   - `vw_employee_performance_detail`：業績明細，「一堂已完成（completed）的課一列」，建在 `vw_booking_detail` 上（`WHERE status = completed`），單堂價直接沿用，只多算抽成金額（`single_session_price` × 抽成比例）。view 裡不彙總；後端以 `WHERE`（治療師、分院（時段所在分院 `clinic_id`）、`started_at` 區間，前含後不含）篩選後，再依需要的維度 `GROUP BY`（例如各療程堂數、各治療師抽成合計）✅ 已完成
   - 基本資料 view：base table 不開放讀取，下拉選單與列表一律讀 view（即使表格沒有敏感欄位也不直接授權）。欄位逐一列出、不用 `SELECT *`，table 新增欄位時再決定要不要公開 ✅ 已完成
     1. `vw_client_details`：客戶列表與搜尋（姓名、電話），含所屬分院名稱與 email。CRM 客戶頁由後端組 WHERE。不輸出 `line_id` 原始值（個資），只輸出 `is_line_bound`；推播與 LIFF 綁定需要時另外寫 SP 或 view 給後端
     2. `vw_employee_details`：員工列表（含 `username`、`email`），用於治療師下拉選單、日曆篩選、管理員後台；**不含 `password_hash`**
     3. `vw_therapy_list_details`：療程清單；買課時由後端篩 `retired_on IS NULL`
     4. `vw_clinic_details`：分院清單；客戶建檔時由後端篩 `closed_on IS NULL`
     5. `vw_position_details`：職位清單；新增、修改員工時的職位下拉選單由後端篩 `position_id IN (1, 2)`（3 是客戶）✅ 已完成
   - 營收報表（`vw_revenue_detail`）✅ 已完成：
     - 目前的業績報表只有治療師抽成（`vw_employee_performance_detail`），另外補分院的銷售營收（實收）。
     - 「一筆金額異動一列」：購買時一筆正數（`purchased_at`、售價），退費時一筆負數（`refund_at`、售價全額），以 `UNION ALL` 組成。後端依期間、分院、療程或月份 `GROUP BY`。退費認列在退費當期，不回頭改已經結算的月份。
     - 營收歸屬分院：~~新增 `client_purchased.clinic_id`~~ 不需要了。V011 起客戶依分院隔離、所屬分院不能改，購買的分院就是 `client.clinic_visit`，營收直接以它歸屬。
     - 退費金額：~~新增 `client_purchased.refund_amount`~~ 不需要了。退費規則簡化為一律全額退，`usp_refund` 只讓一堂都還沒上過的購買退費（50805），退費金額就是售價。
   - `vw_daily_settlement_details`：每日結帳紀錄，「一間分院一天一列」，含分院名稱、結帳員工姓名與實收（系統金額 − 短少）。當天的明細與合計不另開 view：明細讀 `vw_client_purchased`、合計讀 `vw_revenue_detail` ✅ 已完成
   - `vw_client_booking_check`：客戶（LINE LIFF）查自己已預約的課，「一筆預約一列」，建在 `vw_booking_detail` 上再 join `client` 取 `line_id`；只放日期時間、分院（時段所在分院）、療程名稱、治療師與 `booking_id`，不含治療紀錄、抽成、價格。後端一律以 `WHERE line_id = ?` 篩選、只回還沒開始的（`GET /api/liff/bookings`），只授權給 `role_client` ✅ 已完成
   - `vw_client_line_profile`：客戶（LINE LIFF）查自己的基本資料，「一筆客戶資料一列」（本人在各分院各一筆，綁同一個 LINE），直接 `FROM client`（RLS 過濾），只放 `line_id`、`client_id`、姓名、所屬分院；不含電話、email、生日。後端以 `WHERE line_id = ?` 篩選，查不到 = 還沒綁定（`GET /api/liff/me`），只授權給 `role_client` ✅ 已完成
   - 判斷原則：參數只用來篩選結果就用 view；SP 與報表要共用的規則，或參數會影響計算過程（例如業績的日期區間），才用 function。
   - 含商業規則的計算以 inline table-valued function 撰寫，規則只在 DB 定義一次，SP 與報表共用：
     1. fn_get_used_session_count: 某筆購買紀錄的已用堂數（booked、completed 扣堂；no_show、canceled 不扣），`vw_client_purchased` 以此計算剩餘堂數 ✅ 已完成
     2. ~~fn_get_employee_performance~~：員工業績的參數只用來篩選，改用 `vw_employee_performance_detail`。日後若有彙總方式固定、且需以任意日期區間在 DB 內彙總的報表（例如每月薪資抽成結算），再以此 view 為基礎新增 function
     3. fn_rebuy_rate: 續課率，參數 `@before`（截止時間，不含）、`@employee_id`、`@therapy_list_id`、`@clinic_id`（客戶的所屬分院；後三個傳 NULL 表示不篩選，呼叫時不能省略）。有效購買 = 截止前購買、未退費、且截止前至少完成一堂課；續課率 = 有 2 筆以上有效購買的客戶數 ÷ 有 1 筆以上的客戶數 × 100。依員工：該員工至少上過一堂的購買才算（多位員工上同一筆療程時都會算到，各員工加總可能大於整體）；依療程：同一療程買 2 次以上才算續課。用 `EXISTS` 檢查完課，不 join `booking`（join 會讓列數變成完成堂數，只買一次但上多堂的客戶會被誤算為回購）。截止時間必須在彙總前套用，所以用 function ✅ 已完成
5. Stored procedure設計
   - 錯誤代碼見 `db/error_codes.md`
   - 員工用:
   1. usp_create_booking: 開設可預約時段（檢查治療師時段重疊）✅ 已完成
   2. usp_reschedule_booking: 修改時段的時間與治療師，pending、booked 都可以（檢查治療師時段重疊；已預約的時段另外檢查客戶時段重疊）✅ 已完成
   3. usp_change_booking_purchase: 更換已預約時段的療程（購買紀錄），新購買紀錄須屬於同一客戶、未退費、還有堂數；不能換客戶，換人要取消後重新預約 ✅ 已完成
   - 修改後的值記在 `booking_log` 的快照欄位，舊值就是前一筆 log 的快照（`booking` 只保留新值）；修改原因用選填參數 `@reason` 記在 `booking_log.reason`
   - 預約用
   1. usp_booking_client: 新增預約到可預約時段（檢查剩餘堂數、客戶時段重疊、治療師在該時段未離職）✅ 已完成
   2. usp_change_status: 完課/取消/爽約；取消也涵蓋撤掉沒人預約的空時段（原規劃的 usp_delete_booking 併入這裡）。客戶取消時，同一列改回 pending（清掉購買紀錄），時段重新開放（V010 起；之前是原列取消再新開一列）；員工取消則改為 canceled，不重新開放。時段開始後不能取消、開始前不能記爽約 ✅ 已完成
   - 衝突檢查直接寫在各 SP 內，不另做 helper（原規劃的 usp_check_booking_conflict 取消）
   - 客戶與購買
   1. usp_add_client: 新增客戶資料（`position_id` 固定為 3；檢查分院存在且未停業、電話與 email 不與同分院的客戶重複，email 選填並檢查格式）✅ 已完成
   2. usp_update_client: 修改客戶資料，整筆覆蓋（不改 `position_id`、`line_id`、所屬分院）；檢查電話與 email 不與同分院的其他客戶重複 ✅ 已完成
   3. usp_purchase_course: 購買課程，操作者記在 `purchased_operator`（檢查操作者在職、療程存在且未停售、客戶存在）；`@purchased_at` 選填（NULL = 現在），可補登過去的購買，不能晚於現在、不能補登到已結帳的日子 ✅ 已完成
   4. usp_refund: 退費，操作者記在 `refund_operator`（檢查操作者在職、購買紀錄存在且未退費、沒有 booked 的預約、沒有任何完課；一律全額退，所以上過課的不能退）；`@refund_at` 選填（NULL = 現在），可補登過去的退費，不能晚於現在、不能早於購買時間、不能補登到已結帳的日子 ✅ 已完成
   - 治療紀錄
   1. usp_save_therapy_record: 寫治療紀錄（`booking.therapy_record`），用附加的方式：補寫或增減的內容接在原本的後面，每段開頭標上 `[時間 操作者]`；只限 `completed` 的預約（完課後仍可補寫），檢查操作者在職、內容不可空白、附加後不超過 2000 字 ✅ 已完成
      - 同一個 transaction 寫一筆 `booking_log`，沿用 `update`（狀態不變，`reason` = `寫治療紀錄`），不需新增 migration。log 只記誰在何時寫的，紀錄內容只存在 `booking`
      - 後端 `POST /bookings/{id}/therapy-record`；前端在預約詳情抽屜（完課的時段）顯示完整紀錄並補充
   - 登入
   1. usp_get_employee_login: 依 `username` 回傳在職員工的 `employee_id`、`employee_name`、`username`、`password_hash`、`position_id`、`clinic_id`（結果集，找到 1 列、找不到 0 列）；bcrypt 比對在後端進行 ✅ 已完成（後端 `POST /auth/login` 發 JWT、前端登入頁）
      - 帳號不存在、已離職都回 0 列、不丟錯誤，對外一律「帳號或密碼錯誤」，避免試出哪些帳號存在；所以沒有錯誤代碼區段
      - 在職與其他 SP 的操作者檢查相同：到離職日當天才不能登入；帳號先 `TRIM`，定序不分大小寫
      - 後端：找不到帳號時也要用假 hash 跑一次 bcrypt（回應時間一致）；seed 的佔位 hash 不是 bcrypt 格式，`checkpw` 會丟 `ValueError`，要當成登入失敗
      - 不以「開放讀取 `employee` + RLS」取代：登入時還不知道使用者是誰，RLS 沒有依據可以篩選；而且 `password_hash` 是欄位的問題，RLS 只能篩選資料列
   - 每日結帳
   1. usp_settle_daily: 結帳（`@clinic_id`、`@settled_on`、`@short_amount`：0 = 金額無誤，> 0 = 短少）。系統金額由 SP 從 `vw_revenue_detail` 計算（購買 − 退費），不由外部傳入；檢查操作者在職、分院存在、結帳日不晚於今天、短少不為負、這間分院這一天還沒結過（`UPDLOCK, HOLDLOCK` 鎖住該日，兩人同時結帳時後到的被擋下）✅ 已完成
   - 客戶（LINE LIFF）
   1. usp_bind_client_line: 綁定 LINE 帳號（`@line_id`、`@phone`、`@client_name`）。電話 + 姓名雙重比對，綁定本人在所有營業中分院的客戶資料；電話為 NULL 的客戶比對不到（同名同姓分不出來，要先請櫃台補電話）。已綁其他 LINE 不覆蓋（請櫃台解除），一個 LINE 只能綁一個人；同一個 LINE 重綁不算錯 ✅ 已完成（`POST /api/liff/bind`）
      - `@line_id` 由後端驗證 LINE ID token 後取得，不是客戶輸入的值；客戶本人操作，沒有 `@operator`、不寫 `booking_log`，唯一授權給 `role_client` 的物件
      - 風險：知道某位客戶電話與姓名的人（例如家人）可以先把自己的 LINE 綁上去；之後要更嚴格時改為「電話 + 櫃台提供的驗證碼」
      - 待做：櫃台解除綁定的 SP（客戶換 LINE 帳號、或綁錯時）
   - 管理員後台：員工管理（只限 `position_id` = 1 的管理員操作）⬜ 待辦
   1. usp_add_employee: 新增員工；密碼由後端雜湊後傳入 hash，不傳明碼（SP 只檢查是 bcrypt 格式）。檢查操作者是在職的管理員、`position_id` 只能是 1 / 2、email 必填並檢查格式、`username` 與 `email` 全系統不重複（各自在唯一索引上加範圍鎖，順序 username → email）、分院存在且未停業、到職日不早於出生日 ✅ 已完成（DB；後端 API 與前端待做）
   2. usp_update_employee: 修改員工資料、轉調分院、登記離職日，整筆覆蓋（`@resigned_on` 傳 NULL = 撤銷離職）。轉調只影響之後新開的時段（已開的時段分院不變，見「分院歸屬」）✅ 已完成（DB；後端 API 與前端待做）
      - 已登記離職的員工也可以改（修正或撤銷離職日）；分院停業只在轉院時檢查，留在原分院仍可修改、登記離職
      - 離職日（含）之後還有 `booked` 的時段就擋下，要先改派或取消；查詢時以範圍鎖鎖住 `booking`，避免同時進來的預約讀到舊的離職日
      - 待決定：登記離職後，離職日當天（含）之後已開好的空時段要不要自動取消。目前不取消，只在預約時擋下（`usp_booking_client` 50110）
   3. usp_set_employee_password: 管理員重設密碼，或員工修改自己的密碼；同樣只傳入 hash（SP 只檢查 bcrypt 格式）。員工改自己的密碼時，舊密碼由後端以 bcrypt 比對後才呼叫 ✅ 已完成（DB；後端 API 與前端待做）
      - 不做的話，管理員只能用高權限帳號直接 UPDATE `employee`：要另外算 bcrypt hash、繞過格式檢查、沒有紀錄，也違反「後端只讀 view、只呼叫 SP」的權限設計；員工也無法更換管理員設定的初始密碼
---
### 5. 專案架構圖
#### 1. 不包含AWS
```mermaid
graph LR
subgraph front["前端畫面"]
    CRM["CRM platform"]
end

subgraph back["後端"]
    API["Python FastAPI"]
    DB[("SQL server")]
end

subgraph Line["Line"]
    server["Line server"]
    user["Line user"]
end
CRM --> |request: 登入、預約、看報表...|API
API --> |select、insert、update...|DB
DB --> |send| API -->|response|CRM
API-.->|MessageAPI: 推播通知|server-.->user
```
----
#### 2. 整合AWS架構

#### 共通設計（三個方案皆相同）
- **前端**：React 打包後放在 **S3**，由 **CloudFront** 提供 HTTPS；前端與 API 共用同一個 CloudFront 網域。
- **資料庫**：**RDS for SQL Server（Express）**，放在 private subnet、不對外開放，啟用儲存加密與每日自動備份。
- **映像檔**：後端 Docker image 存放於 **ECR**。
- **機密與監控**：密碼、金鑰存放於 **SSM Parameter Store**；日誌與告警使用 **CloudWatch**；以 **AWS Budgets** 監控花費。
- **網頁安全標頭**：由 CloudFront（response headers policy）加上 **Content-Security-Policy**，只允許載入自己網域與 Google 登入的 script，降低 XSS 風險；不需改程式。LIFF SDK 已打包在前端，不用另外允許 script，但 `connect-src` 要允許 LINE 的網域（`https://api.line.me`、`https://access.line.me` 等），否則 `liff.init` 會失敗。選配：**AWS WAF** 的 IP 白名單，只限員工 API、只允許各分院的固定 IP（客戶的 LINE LIFF 不能鎖）。
- 前端與 API 共用同一個網域，之後若把 token 改存 httpOnly cookie，可以直接設 `SameSite=Strict`，不必處理跨網域 cookie 與大部分 CSRF 問題。
- **區域**：東京 `ap-northeast-1`(但現在帳號好像不能改?)。

三個方案的差別在於**後端 FastAPI 容器跑在哪裡**。

#### 方案 A：ECS Fargate + ALB（無伺服器容器）
![方案A](./images/aws_architecture.jpg)

#### 方案 B：ECS on EC2 + ALB（自管 EC2 叢集）
![方案B](./images/EC2.jpg)

#### 方案 C：單台 EC2 + docker compose（最精簡）
![方案C](./images/EC2_only.jpg)

#### 方案比較

| 項目 | 方案 A：ECS Fargate | 方案 B：ECS on EC2 | 方案 C：單台 EC2 |
|---|---|---|---|
| 後端運行方式 | Fargate 執行容器，不需管理主機 | ECS 將容器排程到 Auto Scaling Group 內的 EC2 | 一台 EC2 以 docker compose 執行 Nginx + FastAPI |
| 入口 / 負載平衡 | ALB | ALB | Nginx 反向代理（無 ALB） |
| 擴充與故障復原 | ECS 自動重啟容器、可水平擴充 | ASG 自動替換故障主機、可擴充至 2 台 | 無；主機故障需手動處理 |
| 維運負擔 | 低（不用管作業系統） | 中（需管理 AMI 與作業系統更新） | 中（需管理作業系統與 docker） |
| 部署方式 | 推送 ECR → 更新 ECS Service | 推送 ECR → 更新 ECS Service | 推送 ECR → SSM Run Command 執行 `docker compose pull && up -d` |
| 可展示的 AWS 服務 | ECS、Fargate、ALB | ECS、EC2、ASG、Launch Template、ALB | EC2、Elastic IP、Systems Manager |
| 每月費用概估（24 小時運行） | 約 USD 74–95 | 約 USD 86–107 | 約 USD 60–78 |
| USD 100 額度可運行（24 小時） | 約 1–1.3 個月 | 約 1 個月 | 約 1.3–1.7 個月 |
| 適合情境 | 想專注功能開發、展示現代容器架構 | 課程要求使用 EC2，且想展示自動擴充 | 預算最緊、架構最簡單 |

**費用組成（月費概估）**

| 項目 | 方案 A | 方案 B | 方案 C |
|---|---|---|---|
| RDS SQL Server Express（db.t3.small） | 30–40 | 30–40 | 30–40 |
| ALB | 18–22 | 18–22 | — |
| 後端運算 | Fargate 0.25 vCPU / 0.5 GB：約 11 | EC2 t3.small + EBS：約 23 | EC2 t3.small + EBS：約 22–23 |
| Public IPv4 | 3 個：約 11 | 3 個：約 11 | Elastic IP 1 個：約 4 |
| CloudFront、S3、ECR、CloudWatch、SSM | 3–6 | 3–6 | 3–6 |
| Bedrock（加分項） | 1–5 | 1–5 | 1–5 |

> 價格為東京區 24 小時運行的概估，實際以 AWS Pricing Calculator 與帳單為準。

**費用控制方式**
- 開發階段在本機以 docker compose 完成，最後 3–4 週才部署至 AWS。
- 不使用時停止 RDS、將 ECS 調整為 0 個 task 或停止 EC2；長時間不用時刪除 ALB。
- 不建立 NAT Gateway（每月約 USD 32 起），後端放在 public subnet，以 Security Group 限制只接受來自 CloudFront / ALB 的流量。
- 第一天設定 AWS Budgets 警示（USD 30 / 60 / 80）。

### 6. 專案開發流程

| 階段 | 工作 | 環境 |
|---|---|---|
| 1 | 建立資料庫、stored procedure / view / function、mock data | 本機 |
| 2 | FastAPI（登入、預約、購課、報表）與 React 日曆畫面 | 本機 |
| 3 | 權限（JWT + RLS）、Docker 化 | 本機 |
| 4 | 建立 VPC、RDS，還原資料庫 | AWS |
| 5 | 部署前後端（依選定方案） | AWS |
| 6 | GitHub Actions CI/CD | AWS |
| 7 | 加分項：Line 整合、AI agent | AWS |
| 8 | 備份還原演練、測試、簡報 | AWS |
---
### 7. 範圍分級

| 等級 | 項目 |
|---|---|
| **必做** | 日曆預約、開設時段 / 買課 / 約課 / 報到 / 取消、業績報表、權限管理、Docker 化、部署上 AWS、每日自動備份 |
| **應做** | CI/CD（GitHub Actions）、CloudWatch 監控、AWS Budgets、CloudFront 加 Content-Security-Policy、token 可作廢（`employee` 加版本號，登出 / 重設密碼時 +1，後端比對不同就 401）、閒置自動登出 |
| **加分** | Line MessageAPI 預約提醒、Line LIFF 查詢預約、AI agent、token 改存 httpOnly cookie（`Secure`、`SameSite=Strict`）、AWS WAF 鎖員工 API 的 IP |
---
### 8. 加分項

#### 1. Line MessageAPI 預約提醒與 LIFF 查詢預約
![加入 Line 後的架構](./images/aws_linestructure.jpg)

- **預約提醒**：由 **EventBridge Scheduler** 每天 18:00 觸發後端，查詢隔天的預約，透過 Line MessageAPI 推播提醒給客戶。
- **查詢預約**：客戶在 Line 中開啟 LIFF 頁面，以 Line 登入後，後端驗證身分，以 `client_api` 權限查詢該客戶自己的預約。
- **帳號綁定**：客戶第一次使用時，在 LIFF 輸入電話與姓名，雙重比對後完成 `client.line_id` 綁定（`usp_bind_client_line`，本人在各分院的資料一次綁定）。原規劃的「櫃台提供的驗證碼」先不做，之後需要更嚴格時再加。
- **前端**：同一個 Vite 專案的第二個入口 `liff.html`（`src/liff/`），與員工後台分開打包；LIFF 的 Endpoint URL 填 `https://<網域>/liff.html`。綁定與我的預約兩個畫面、LIFF SDK、後端 `/api/liff`（以 LINE 的 verify API 驗證 ID token，`client_api` + RLS 查詢）✅ 已完成；部署時只需改 LIFF 的 Endpoint URL 與環境變數（清單見 `system_layout.md` 第 6 節「正式部署時要改的地方」）
- LIFF 與 Line webhook 都需要 HTTPS，由 CloudFront 提供。

#### 2. AI agent：以自然語言協助購課、約課、銷課
- 員工在 CRM 中輸入自然語言（例如「幫王小姐買徒手治療五堂，約下週三下午三點 Sam」），後端透過 **Amazon Bedrock** 理解意圖，再呼叫既有的 stored procedure 完成操作。
- 模型不直接存取資料庫，只能呼叫後端提供的工具（查客戶、查剩餘堂數、查可預約時段、購課、預約、取消、報到）。
- 寫入類操作會先顯示內容，由員工確認後才執行；權限與該員工相同，不會超出員工本身可做的範圍。

### 9. 提問
1. 老師預計AWS部署的時間要花多久?

### 10. 2026/12/13 AWS架構討論

> 本節記錄 2026/12/13 的討論結果。前提與第 5 節「整合AWS架構」不同：**只在展示時開啟**，不是 24 小時運行。第 5 節保留原內容。

#### 1. 前提
- 只在展示時開啟約 1–2 小時，其餘時間關機或刪除。費用以「每次展示的費用 + 閒置時的固定費用」估算，不是 24 小時的月費。
- 在這個前提下，RDS 與 EC2 自管 SQL Server 的價差只剩幾毛到一兩美元，省錢不再是選擇的依據。兩種方式都做，當作對照展示。

#### 2. 兩種展示方式

**共通（兩種方式相同）**
- 前端：S3 + CloudFront（同第 5 節）。
- 後端：一台 EC2 以 docker compose 執行 FastAPI 容器（不放 Nginx，見第 5 小節），綁定 **Elastic IP**，開關機後 public IP 不變，CloudFront 的 origin 不用改。
  - 只讓 CloudFront 進來：Security Group 只開給 CloudFront 的 managed prefix list（`com.amazonaws.global.cloudfront.origin-facing`），再由後端檢查 CloudFront 帶的密碼 header（`ORIGIN_SECRET` / `X-Origin-Verify`）。CloudFront 的 IP 範圍所有 distribution 共用，只限 IP 擋不住別人的 distribution。
  - CloudFront → EC2 這段走 HTTP（已知取捨）：這段經過外部網路、未加密，但大部分走 AWS 骨幹。要改成 HTTPS，EC2 上要有綁網域（例如 `api.herbage.dev`）的憑證，ACM 的憑證只能掛在 CloudFront、ALB 等 AWS 服務上，不能裝在 EC2，要另外用 Let's Encrypt（以 Cloudflare DNS 驗證）搭配 Nginx 或 Caddy。展示專題先不做，列為加分項。
- 兩種方式**共用這台後端 EC2**：資料庫連線字串放在 SSM Parameter Store，切換方式時改參數再重啟容器。

**方式 1：2 台 EC2（後端 + 自管 SQL Server），EventBridge 呼叫 SSM 定時備份**
- 資料庫 EC2 至少 t3.small（SQL Server on Linux 至少需要 2 GB 記憶體，t3.micro 跑不動）。以容器執行 `mcr.microsoft.com/mssql/server`，設 `MSSQL_PID=Express`（與 CI 相同，不需另付授權費），資料目錄掛在 EBS。
- Security Group 只開 1433 給後端 EC2。後端以 **private IP** 連線，開關機不會變。
- 時區：容器設 `TZ=Asia/Taipei`。
- 有完整的 sysadmin 權限，`db/security/setup_logins.sql` 照本機的方式執行。
- 備份流程：
  ```
  EventBridge Scheduler（每天 03:00，Asia/Taipei）
    → SSM Run Command（universal target 直接呼叫 SendCommand，不需要 Lambda）
        在資料庫 EC2 上執行備份腳本：
        1. sqlcmd BACKUP DATABASE booking_sys TO DISK
        2. aws s3 cp 上傳 S3（走 S3 gateway endpoint，免費）
        3. 失敗時 aws sns publish 通知
    → S3 lifecycle：保留 7 天後自動刪除
  ```
  - 資料庫 EC2 掛有 S3 寫入權限的 IAM role，不在機器上放金鑰。
  - Express 沒有 SQL Agent，也不支援備份壓縮。
  - 不讓 Lambda 直接連資料庫執行 `BACKUP`：`.bak` 會寫在資料庫 EC2 的硬碟上，Lambda 拿不到檔案。
  - 資料庫 EC2 要能連到 SSM 的端點（public IP，或付費的 VPC interface endpoint），**待決定**。
- 展示時：手動觸發一次排程（或把排程時間設在展示期間），現場看到 S3 多出一個備份檔。

**方式 2：1 台 EC2（後端）+ RDS for SQL Server（Express），使用 RDS 的備份服務**
- RDS 設定同第 5 節：private subnet、儲存加密，時區在建立時設 `Taipei Standard Time`（從快照還原會沿用，還原後以 `SELECT SYSDATETIME()` 確認）。
- 備份使用 RDS 內建的自動備份與快照。RDS 每次只存在一兩個小時，看不到每日自動備份實際執行，展示方式：
  1. 備份設定（備份時段、保留天數）
  2. 快照清單
  3. 時間點還原（point-in-time restore）：還原到幾分鐘前的狀態

#### 3. 展示前後的開關流程

| | 展示前 | 展示後 |
|---|---|---|
| 後端 EC2 | 開機 | 關機（保留 Elastic IP） |
| 資料庫 EC2（方式 1） | 開機，啟用備份排程 | 停用備份排程，關機 |
| RDS（方式 2） | 從快照還原（預留 10–30 分鐘） | 刪除，同時建立最終快照，不保留自動備份 |

**EC2**
- 關機後**不是完全不收費**：執行個體時數不收，但 EBS 與 Elastic IP 照收（Elastic IP 只要配著就收費）。
- 資料庫 EC2 關機時，EventBridge 照樣會觸發，SSM 找不到執行個體而失敗，所以展示完要停用排程。

**RDS：不用「停止」，改用「刪除 + 快照」**
- RDS 停止最多 7 天，之後 AWS 會自動啟動並開始計費。刪除後只剩快照的儲存費（依實際資料量，這個資料庫一個月約幾分錢）。
- 刪除時：
  - 先關閉 Deletion protection。
  - 選「建立最終快照」，這就是下次要還原的快照，不用另外先拍。
  - 選「不保留自動備份」，否則會計費到保留期滿。
  - 快照不會自動過期，舊的要自己刪。
- 還原時：
  - 用**同一個識別名稱**還原，連線位址不變，後端連線字串不用改。
  - 手動指定 subnet group、security group、option group（匯入 `.bak` 用的 `SQLSERVER_BACKUP_RESTORE`）、parameter group，以及不開放公開存取；沒指定會套用預設值。
  - 快照包含 `master`，資料庫 login 會一起還原，不會產生孤兒 user，不用重跑 `setup_logins.sql`。
- 想每次都從同一份乾淨資料開始：固定從同一個快照還原，刪除時不建最終快照。
- AWS CLI：
  ```
  # 刪除並建立最終快照（快照名稱不可重複，加上日期）
  aws rds delete-db-instance --db-instance-identifier booking-db --final-db-snapshot-identifier booking-db-20261213 --delete-automated-backups

  # 從快照還原（SUBNET_GROUP、SG_ID、OPTION_GROUP 換成實際設定）
  aws rds restore-db-instance-from-db-snapshot --db-instance-identifier booking-db --db-snapshot-identifier booking-db-20261213 --db-instance-class db.t3.small --db-subnet-group-name SUBNET_GROUP --vpc-security-group-ids SG_ID --option-group-name OPTION_GROUP --no-publicly-accessible

  # 查詢狀態，available 即可使用
  aws rds describe-db-instances --db-instance-identifier booking-db --query "DBInstances[0].DBInstanceStatus"
  ```

**定時工作**：關機期間每日備份、18:00 預約提醒都不會執行，展示時手動觸發。

#### 4. 費用概估（東京區）

| 項目 | 費用 |
|---|---|
| 閒置時（每月） | EBS 兩台約 USD 3–5、Elastic IP 約 3.6、RDS 快照與 ECR、S3 合計約 1 以內，**共約 USD 8–10** |
| 每次展示 1–2 小時 | EC2 兩台加 RDS，**不到 USD 1** |

> 實際以 AWS Pricing Calculator 與帳單為準。很長一段時間不展示時，EC2 也可以建立 AMI 後刪除，省下 EBS 與 Elastic IP 的費用。

#### 5. 討論過、不採用的做法
- **API 全部放 Lambda**：Lambda 要連資料庫就得放進 VPC，放進 VPC 後連不到外網；但 Google 登入（抓公鑰驗證 ID token）、LINE 推播都要對外連線，需要 NAT Gateway（每月 USD 32 起）或自己維護 NAT instance。另外 Lambda 要打包 ODBC driver，只能用容器映像，冷啟動約 2–5 秒，LIFF 第一次開啟會明顯變慢。
- **用 EC2 本身的 cron / systemd timer 排程備份**：可行且最簡單（Amazon Linux 2023 預設沒有 cron，需安裝 `cronie` 或改用 systemd timer，並設定台北時區）。缺點是排程分散在各台機器、沒有執行時不會通知。選 EventBridge 是為了集中管理，也較能展示 AWS 服務的整合。

- **EC2 上放 Nginx 反向代理**：Nginx 常見的用途（HTTPS、壓縮、快取、依路徑分流到多個服務）在這個架構裡都由 CloudFront 做；只讓 CloudFront 進來由 Security Group + 密碼 header 做；後端只有一個服務。留著只多一個要維護的容器與設定檔。之後若要讓 CloudFront → EC2 走 HTTPS，才加一個反向代理負責憑證。

#### 6. 待辦
- 決定資料庫 EC2 連 SSM 的方式（public IP 或 VPC interface endpoint）。
- 架構圖（`images/`、`.drawio`）依本節更新。
- `system_layout.md` 的時區說明補上 EC2 版的做法（容器設 `TZ`）。後端容器 ✅ 已完成（image 內設 `TZ=Asia/Taipei`，見 `system_layout.md` 4-5）；資料庫 EC2 的容器部署時再補。
- 後端 EC2 的執行個體中繼資料（IMDS）設成**只接受 IMDSv2、hop limit = 1**：容器裡的程式（不論是否 root）就拿不到這台 EC2 的 IAM 角色臨時憑證。容器以非 root 執行擋不住這件事。