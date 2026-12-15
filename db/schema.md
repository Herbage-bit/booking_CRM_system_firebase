# 資料庫結構

資料庫 `booking_sys`（SQL Server），所有物件放在 `dbo` schema。

本文件描述**套用完所有 migration 之後**的現況，用來快速掌握整體結構。實際定義以 `migration/` 與 `repeatable/` 的 SQL 為準；欄位的逐一說明寫在各 migration 的 `MS_Description` 裡。改了 schema 就要同步更新本文件。

## 表格一覽

| 表格 | 用途 | 主鍵 |
|---|---|---|
| `clinic` | 分院 | `clinic_id` INT |
| `position` | 身份：1 管理員、2 員工、3 客戶 | `position_id` INT |
| `employee` | 員工（治療師），含登入帳號 | `employee_id` INT |
| `client` | 客戶（個案） | `client_id` INT |
| `therapy_list` | 治療項目（產品），一個療程含多堂課 | `list_id` INT |
| `client_purchased` | 客戶購買紀錄 | `purchased_id` BIGINT |
| `booking` | 預約時段 | `booking_id` BIGINT |
| `booking_log` | 預約操作紀錄 | `log_id` BIGINT |
| `daily_settlement` | 每日結帳（各分院每天核對一次收款） | `settlement_id` INT |

## ER 圖

```mermaid
erDiagram
    clinic ||--o{ employee : "clinic_id"
    clinic ||--o{ client : "clinic_visit"
    position ||--o{ employee : "position_id"
    position ||--o{ client : "position_id"
    client ||--o{ client_purchased : "client_id"
    therapy_list ||--o{ client_purchased : "purchased_list_id"
    client_purchased |o--o{ booking : "purchased_id"
    employee ||--o{ booking : "employee_id（上課治療師）"
    clinic ||--o{ booking : "clinic_id（時段所在分院）"
    booking ||--o{ booking_log : "booking_id"
    employee |o--o{ booking_log : "operator"
    employee ||--o{ booking_log : "employee_id（快照）"
    client_purchased |o--o{ booking_log : "purchased_id（快照）"
    clinic ||--o{ booking_log : "clinic_id（快照）"
    employee ||--o{ client_purchased : "purchased_operator"
    employee |o--o{ client_purchased : "refund_operator"
    clinic ||--o{ daily_settlement : "clinic_id"
    employee ||--o{ daily_settlement : "settled_operator"

    clinic {
        int clinic_id PK
        nvarchar clinic_name UK
        date closed_on "NULL = 營業中"
    }
    position {
        int position_id PK
        nvarchar position_name UK
    }
    employee {
        int employee_id PK
        nvarchar employee_name
        int position_id FK
        int clinic_id FK
        nvarchar username UK
        nvarchar password_hash "bcrypt"
        nvarchar email UK "必填"
        nvarchar phone
        nvarchar sex "male / female / unknown"
        date birth_on
        date on_board_date
        date resigned_on "NULL = 在職"
    }
    client {
        int client_id PK
        nvarchar client_name
        int position_id FK
        nvarchar phone UK "NULL = 沒留電話"
        nvarchar email UK "NULL = 沒留 email"
        nvarchar sex "male / female / unknown"
        date birth_on
        int clinic_visit FK "所屬分院，建檔後不可改"
        date first_visit_on
        nvarchar line_id UK "NULL = 未綁定"
    }
    therapy_list {
        int list_id PK
        nvarchar list_name
        decimal price "整個療程總價"
        decimal commission_rate "0 < x <= 1"
        int session_count
        date retired_on "NULL = 販售中"
    }
    client_purchased {
        bigint purchased_id PK
        int client_id FK
        int purchased_list_id FK
        datetime2 purchased_at
        int purchased_operator FK "建立購買的員工"
        datetime2 refund_at "NULL = 未退費"
        nvarchar refund_reason
        int refund_operator FK "辦理退費的員工，與 refund_at 同時有值"
    }
    booking {
        bigint booking_id PK
        bigint purchased_id FK "pending 時為 NULL"
        int employee_id FK
        int clinic_id FK "時段所在分院，開設時取治療師的分院"
        datetime2 started_at
        datetime2 ended_at
        nvarchar status
        datetime2 created_at
        datetime2 booked_at
        datetime2 completed_at
        nvarchar therapy_record
    }
    booking_log {
        bigint log_id PK
        bigint booking_id FK
        nvarchar action
        nvarchar from_status
        nvarchar to_status
        nvarchar actor_type "employee / client / system"
        int operator FK "僅 employee 有值"
        datetime2 acted_at
        bigint purchased_id FK "快照，pending 時為 NULL；客戶取消記被取消的購買紀錄"
        int employee_id FK "快照：上課治療師"
        int clinic_id FK "快照：時段所在分院"
        datetime2 started_at "快照"
        datetime2 ended_at "快照"
        nvarchar reason "使用者輸入的原因"
        nvarchar note "系統產生的說明"
    }
    daily_settlement {
        int settlement_id PK
        int clinic_id FK
        date settled_on "UK（與 clinic_id）"
        decimal expected_amount "結帳當下的系統金額"
        decimal short_amount "0 = 無誤"
        datetime2 settled_at
        int settled_operator FK
    }
```

## 預約（booking）的狀態

治療師先開設時段（`pending`），客戶預約後才綁上購買紀錄。

```mermaid
stateDiagram-v2
    [*] --> pending : create 開設時段
    pending --> booked : book 客戶預約
    pending --> canceled : cancel 員工撤掉空時段
    booked --> canceled : cancel 員工取消（不重新開放）
    booked --> pending : cancel 客戶取消（同一列重新開放）
    booked --> completed : complete 報到完課
    booked --> no_show : no_show 爽約
```

各狀態下欄位必須符合的規則（由 CHECK constraint 強制）：

| status | `purchased_id` | `booked_at` | `completed_at` |
|---|---|---|---|
| pending | NULL | NULL | NULL |
| booked | 必填 | 必填 | NULL |
| completed | 必填 | 必填 | 必填 |
| no_show | 必填 | 必填 | NULL |
| canceled | 從 pending 取消為 NULL，從 booked 取消則保留 | 與 `purchased_id` 同時有值或同時為 NULL | NULL |

`canceled` 只會是員工取消；客戶取消會回到 `pending`。取消時間與誰取消不存在 `booking`，查 `booking_log`（V010 移除 `canceled_at`、`canceled_by`）。

時間順序：`created_at` ≤ `booked_at` ≤ `completed_at`；`started_at` < `ended_at`。

## 業務規則

- **堂數**：某筆購買紀錄已使用的堂數 = 狀態為 `booked` + `completed` 的 booking 筆數；`canceled`、`no_show` 不扣堂（定義在 `fn_get_used_session_count`）。剩餘堂數 = `therapy_list.session_count` − 已使用（見 `vw_client_purchased.remaining_count`）。
- **價格**：`price` 是整個療程的總價，單堂價 = `price / session_count`（見 `vw_booking_detail.single_session_price`）。抽成比例 `commission_rate` 刻意只存到小數點後兩位（整數百分比，例如 0.50）。已上架的品項不改價，要調整就設定 `retired_on` 停售，再新增一筆。
- **業績**：只有 `completed` 的課認列業績，以 `started_at` 歸屬日期、以 `booking.clinic_id` 歸屬分院（不是治療師目前的分院）；抽成 = `vw_booking_detail.single_session_price`（已四捨五入到小數兩位）× `commission_rate`，結果再四捨五入到小數兩位（見 `vw_employee_performance_detail`）。
  - 退費不影響已完成的課：`vw_employee_performance_detail` 刻意不過濾 `refund_at`。現在完課過就不能退費，所以只有規則改之前的退費會有完課堂數。
- **營收（實收）**：購買時認列售價、退費時認列負的售價全額（`vw_revenue_detail`），以發生時間歸入期間、以客戶的所屬分院歸屬；退費認列在退費當期，不回頭改已經結算的月份。和業績不同：業績是完課時以單堂價認列。續課率則把已退費的購買整筆排除（見下一條），兩者立場刻意不同，續課率的處理之後再檢討。
- **續課率**：截止時間（不含）前，有 2 筆以上「有效購買」的客戶數 ÷ 有 1 筆以上「有效購買」的客戶數 × 100，取小數兩位；沒有任何客戶時為 NULL（定義在 `fn_rebuy_rate`）。有效購買 = 截止前購買、`refund_at` 為 NULL，且截止前至少完成（`completed`、`completed_at` 早於截止時間）一堂課。從沒上過課的購買不算數，只買不上課不算回來上課。
  - **依員工**（`@employee_id`）：該員工在這筆購買中至少完成過一堂，這筆購買就算該員工的；客戶要有 2 筆以上算該員工的購買才算續課。一筆療程由多位員工上課時，會同時算給每一位，所以各員工的客戶數加總可能大於整體。
  - **依療程**（`@therapy_list_id`）：只計算這個療程的購買，同一療程買 2 次以上才算續課；換買其他療程不算。不是「第一次買這個療程的客戶之後有沒有回來」。
  - 兩個條件可以同時使用；都傳 NULL 就是整體。
  - 退費以**目前**的 `refund_at` 判斷：之後才退費的購買，查過去期間時也會被排除，所以同一段期間的續課率可能隨之後的退費而改變。
  - 是從開業累計到截止時間的比例，不是期間內的比例。
- **身份（`position_id`）**：1 = 管理員、2 = 員工、3 = 客戶。`employee.position_id` 為 1 或 2，`client.position_id` 一律為 3（由 `usp_add_client` 寫入，不由外部傳入）。SP 與後端可以直接使用這三個編號，所以建立 `position` 資料時要依此順序。
- **客戶依分院隔離**（V011）：客戶只能在所屬分院（`client.clinic_visit`）上課，同一間分院的員工只看得到自己分院的客戶（登入完成後由後端依操作者的分院篩選；管理員可看全部分院）。客戶要去別的分院，就在那間分院**另建一筆 client**，所以同一個人在不同分院會有多筆 client（`client_id`、`clinic_visit` 不同，姓名、電話可以相同）。
  - `clinic_visit` 建檔後不能改（`usp_update_client` 沒有這個參數）：購買與預約都屬於這間分院，改分院等於把紀錄搬到別的分院。
  - 預約：`usp_booking_client` 只能約客戶所屬分院的時段（50111）；`usp_reschedule_booking` 改派已預約的時段時，新治療師的分院必須是客戶所屬分院（50212），空時段可以改派到任何分院。這是跨表的規則，只在 SP 檢查，沒有 constraint。
  - 購買的分院就是客戶的分院，營收直接以 `client.clinic_visit` 歸屬，不需要在 `client_purchased` 另存分院。
  - 統計（例如續課率）以 client 為單位，同一個人在兩間分院會算成兩位客戶，各分院各自計算。
- **客戶電話**：有填的電話在**同一分院內**不可重複；不同分院可以相同（同一個人各分院各一筆）。沒留電話存 NULL。由 filtered unique index `uq_client_phone_clinic_visit`（V011，取代 V008 的 `uq_client_phone`）保證；`usp_add_client`、`usp_update_client` 仍會先檢查，以回傳中文錯誤訊息。LINE 帳號也一樣是同分院內不可重複（`uq_client_line_id_clinic_visit`），同一個人在各分院的 client 可以綁同一個 LINE；綁定時以手機號碼或 `line_id` 找出這個人在各分院的資料（兩個索引都以 `phone` / `line_id` 為第一欄，查得到）。
- **客戶 email**（V012）：選填，規則與電話相同：有填的在同一分院內不可重複，不同分院可以相同，沒留存 NULL。由 filtered unique index `uq_client_email_clinic_visit` 保證；`usp_add_client`、`usp_update_client` 先檢查格式與重複，以回傳中文錯誤訊息。不用一般的 UNIQUE constraint，因為 SQL Server 的 UNIQUE 把 NULL 視為相同的值，同一分院只能有一位客戶沒填 email。
- **員工 email**（V012）：必填，全系統不可重複（`uq_employee_email`），之後可能用於登入。V012 之前的員工以 `employee<編號>@placeholder.invalid` 回填（`.invalid` 是保留網域，寄不出去），要由管理員改成真正的 email；目前沒有修改員工的 SP。
- **退費**：`refund_at` 有值就視為已退費，不可再約課。退費後不能恢復。退費一律全額退（售價），所以只要完課過一堂就不能退費（50805）；只有未到課（`no_show`）不算上過課。
- **購買與退費的操作者**：購買紀錄只有購買、退費兩個事件，各發生一次，所以不另開 log 表，操作者直接記在同一列：`purchased_operator`（必填）、`refund_operator`（與 `refund_at` 同時有值或同時為 NULL，`ck_client_purchased_refund_operator`）。記的是在系統上操作的員工（通常是櫃台），不是銷售人員，不用來算業績。V007 之前的紀錄以編號最小的管理員回填。
- **每日結帳**（V013）：各分院每天核對一次收款。系統金額 = 結帳日當天的購買售價合計 − 退費合計，規則與營收相同（`vw_revenue_detail`：以發生時間歸日、以客戶的所屬分院歸屬），不算完課。`short_amount` = 0 表示金額無誤，> 0 是實收比系統金額少了多少（`ck_daily_settlement_short_amount`，不記多收）。
  - 一間分院一天只能結一次、結過不能改（`uq_daily_settlement_clinic_id_settled_on`）；不能結今天以後的帳（`ck_daily_settlement_settled_on`：`settled_on` ≤ `settled_at` 的日期）。
  - `expected_amount` 是結帳當下由 `usp_settle_daily` 計算的快照，不由外部傳入。結帳後當天又有購買或退費（例如營業中先結帳），已結的紀錄不變，畫面會提醒目前金額不同。
  - 購買、退費可以補登過去的時間（`usp_purchase_course` 的 `@purchased_at`、`usp_refund` 的 `@refund_at`），但不能補登到今天以前、已經結帳的日子（50706、50808），否則結帳的系統金額會對不上；兩支 SP 與 `usp_settle_daily` 鎖同一個 `daily_settlement` (分院, 日期) 範圍。
- **離職**：`resigned_on` 有值（即使是未來日期）的治療師不能再開新時段；離職日之前已開好的時段照常可以預約，離職日當天（含）之後的時段則不能預約（`usp_booking_client` 50110）。作為操作者時，到 `resigned_on` 當天才失去權限。三者刻意不同。
- **時段不可重疊**（由 SP 檢查，不是 constraint；兩者都不計 `canceled` 的時段）：
  - 同一治療師的時段不可重疊：開設時段（`usp_create_booking`）、修改時段（`usp_reschedule_booking`）時檢查。
  - 同一客戶的預約不可重疊（跨購買紀錄、跨治療師）：客戶預約（`usp_booking_client`）、修改已預約時段（`usp_reschedule_booking`）時檢查。
- **修改預約**：分成兩支 SP，`booking_log.action` 都是 `update`。新值記在這筆 log 的快照欄位，舊值就是同一預約前一筆 log 的快照（查 `vw_booking_log_detail` 後由前端比較相鄰兩筆）。
  - `usp_reschedule_booking`：改時間與治療師，pending、booked 都可以，限原時段尚未開始。
  - `usp_change_booking_purchase`：更換已預約時段的購買紀錄（療程），只限 booked，新購買紀錄須屬於同一位客戶、未退費、還有堂數。
  - 不能換客戶：要換人就先取消再重新預約。
- **取消**：時段開始後不能取消。不刪除 booking，一個時段永遠只有一列。誰要取消由 `usp_change_status` 的 `@canceled_by` 決定，`booking_log.actor_type` / `operator` 記誰在系統上操作。
  - **客戶取消**：同一列改回 `pending`，清掉 `purchased_id`、`booked_at`，時段重新開放給其他客戶；log 記 `cancel`、`booked → pending`。
  - **員工取消**：改為 `canceled`，不重新開放（治療師請假、撤掉沒人預約的空時段）；已預約的時段保留 `purchased_id`、`booked_at`，看得出取消的是誰的預約。
  - 取消時間、取消原因、誰取消、取消了哪位客戶一律查 `booking_log`（`vw_booking_log_detail.canceled_by`：`to_status = pending` 是客戶取消，`canceled` 是員工取消）。所以某位客戶的預約與取消紀錄要查 log，不能只查 `booking`。
  - V010 之前的客戶取消是「原列改 `canceled` + 新增一列 `pending`」，那些舊資料不回填，log 的 `to_status` 也是 `canceled`，要看 `note`（「客戶取消；…」）才分得出來。
- **時段的分院（`booking.clinic_id`）**：治療師不跨分院，所以由 SP 取治療師當下所屬的分院寫入，不由外部傳入。`usp_create_booking` 開設時寫入；`usp_reschedule_booking` 改派或改時間時，依（新）治療師目前的分院重寫；客戶取消不改分院（同一列回到 pending）；`usp_change_booking_purchase`、`usp_booking_client` 不改分院。治療師轉調後，已開好的時段與過去的業績都留在原分院；未來的時段要改到新分院，就用 `usp_reschedule_booking` 重新排或取消重開。V009 之前的時段以套用當下治療師的分院回填（近似值）。
- **鎖的順序**：同時鎖多張表時，一律 `employee` → `booking` → `client_purchased` → `client`；`daily_settlement` 排在 `client_purchased` 之前（`usp_settle_daily` 先鎖結帳再讀購買，補登購買、退費也先鎖結帳）。`employee` 排第一：`usp_update_employee`（登記離職、轉院）與 `usp_reschedule_booking`（改派治療師）都先 `UPDLOCK` 鎖員工再碰 `booking`。
- **操作紀錄**：所有寫入 `booking` 的動作都透過 stored procedure，並在同一個 transaction 內寫一筆 `booking_log`。誰在何時做了什麼一律查 `booking_log`（`booking` 本身不記操作者）。
  - 每筆 log 都記下操作完成後這筆預約的快照：`purchased_id`、`employee_id`、`clinic_id`、`started_at`、`ended_at`。`booking` 只保留目前的值，歷程要看當時的療程、治療師、分院、時段，一律用快照，不要 join `booking`。
  - **快照的例外**：客戶取消（`cancel`、`booked → pending`）那筆 log 的 `purchased_id` 記**被取消的購買紀錄**，不是操作後的 NULL。查某位客戶或某筆購買的取消紀錄，可以直接用 `purchased_id` 篩 log（`ix_booking_log_purchased_id`）。員工取消已預約的時段時，`booking` 本來就保留 `purchased_id`，不需要例外。由 `ck_booking_log_status_purchased` 保證：`to_status = pending` 時，只有這種 log 可以有 `purchased_id`。
  - `reason` 是使用者輸入的原因（`usp_change_status`、`usp_reschedule_booking`、`usp_change_booking_purchase` 的選填參數 `@reason`，空白會存成 NULL）；`note` 是系統產生的說明（例如客戶取消後新時段的編號）。
  - V006 之前的紀錄，快照是套用 V006 當下以 booking 的值回填的近似值。
- **以日期欄位表示狀態**：停業、離職、停售、退費都用可為 NULL 的日期欄位（`closed_on`、`resigned_on`、`retired_on`、`refund_at`），不另設旗標欄位，也不刪除資料。

## 索引

除了 PK 與 UNIQUE constraint 外：

| 索引 | 欄位 | 用途 |
|---|---|---|
| `uq_client_line_id_clinic_visit` | `client(line_id, clinic_visit)` WHERE `line_id` NOT NULL | LINE 帳號在同分院內唯一（filtered unique index）；也用來以 `line_id` 找這個人在各分院的資料 |
| `uq_client_phone_clinic_visit` | `client(phone, clinic_visit)` WHERE `phone` NOT NULL | 客戶電話在同分院內唯一（filtered unique index），也讓 SP 查電話時只鎖該號碼與分院 |
| `uq_client_email_clinic_visit` | `client(email, clinic_visit)` WHERE `email` NOT NULL | 客戶 email 在同分院內唯一（filtered unique index，V012），也讓 SP 查 email 時只鎖該 email 與分院 |
| `ix_employee_position_id` | `employee(position_id)` | FK |
| `ix_employee_clinic_id` | `employee(clinic_id)` | FK |
| `ix_client_position_id` | `client(position_id)` | FK |
| `ix_client_clinic_visit` | `client(clinic_visit)` | FK |
| `ix_client_purchased_client_id` | `client_purchased(client_id)` | FK |
| `ix_client_purchased_purchased_list_id` | `client_purchased(purchased_list_id)` | FK |
| `ix_client_purchased_purchased_operator` | `client_purchased(purchased_operator)` | FK、查某位員工建立的購買 |
| `ix_client_purchased_refund_operator` | `client_purchased(refund_operator)` | FK、查某位員工辦理的退費 |
| `ix_booking_purchased_id` | `booking(purchased_id)` | FK、計算堂數 |
| `ix_booking_employee_id_started_at` | `booking(employee_id, started_at)` | FK、查某治療師的時段、檢查重疊 |
| `ix_booking_clinic_id_started_at` | `booking(clinic_id, started_at)` | FK、查某分院某段期間的時段與業績 |
| `ix_booking_log_booking_id_acted_at` | `booking_log(booking_id, acted_at)` | 查單一預約的操作歷程 |
| `ix_booking_log_operator` | `booking_log(operator)` | FK、查某員工的操作 |
| `ix_booking_log_purchased_id` | `booking_log(purchased_id)` | FK、查某筆購買紀錄的異動歷程 |
| `ix_booking_log_employee_id` | `booking_log(employee_id)` | FK、查某位治療師的時段異動 |
| `ix_booking_log_clinic_id` | `booking_log(clinic_id)` | FK |
| `ix_daily_settlement_settled_operator` | `daily_settlement(settled_operator)` | FK |

## Stored procedure、view 與 function

查詢分工：
- **view**：參數只用來篩選結果的查詢（日曆、預約列表、客戶購課清單）。後端 `SELECT` view，由 Python 以參數化查詢組 WHERE、排序與分頁。
- **inline table-valued function**：SP 與報表要共用的商業規則，或參數會影響計算過程的查詢（例如業績的日期區間）。不用 scalar / multi-statement function。
- `vw_booking_detail` 是「一筆預約一列」，不要 join `booking_log`，操作歷程查 `vw_booking_log_detail`。

| 物件 | 用途 | 狀態 |
|---|---|---|
| `fn_get_used_session_count` | 某筆購買紀錄的已用堂數（扣堂規則唯一定義處） | 已完成 |
| `fn_rebuy_rate` | 續課率：截止時間前的客戶數（`client_count`）、續課客戶數（`client_rebuy_count`）與續課率（`rebuy_rate`，%），回傳一列。參數 `@before`（截止時間，不含）、`@employee_id`、`@therapy_list_id`、`@clinic_id`（客戶的所屬分院 `client.clinic_visit`），後三個傳 NULL 表示不篩選；參數都在彙總前套用，所以用 function 而不是 view。T-SQL 的 function 參數即使有預設值也不能省略，要傳 NULL 或 `DEFAULT`：`SELECT * FROM dbo.fn_rebuy_rate(@before, NULL, NULL, NULL)`。列出每位員工：`FROM dbo.employee AS e CROSS APPLY dbo.fn_rebuy_rate(@before, e.employee_id, NULL, NULL)` | 已完成 |
| `vw_client_purchased` | 客戶購買紀錄與剩餘堂數，一筆購買紀錄一列（含尚未約過的療程）；另含客戶電話與所屬分院（`clinic_visit`、`clinic_name`）、療程售價、購買與退費的操作者姓名（療程管理用） | 已完成 |
| `vw_booking_log_detail` | 預約操作歷程，一筆 log 一列；療程、治療師、分院、時段從快照 join。後端以 `WHERE booking_id = ? ORDER BY acted_at, log_id` 查詢（不要把整張 log 傳到前端），「改了什麼」由前端比較相鄰兩筆 ；`canceled_by` 由 `action`、`to_status` 推得（客戶取消 → `pending`、員工取消 → `canceled`） | 已完成 |
| `usp_create_booking` | 治療師開設時段（create） | 已完成 |
| `usp_booking_client` | 客戶預約時段（book），含堂數、客戶時段重疊與治療師離職檢查 | 已完成 |
| `usp_reschedule_booking` | 修改時段的時間與治療師（update），含治療師與客戶時段重疊檢查 | 已完成 |
| `usp_change_booking_purchase` | 更換已預約時段的療程（update），含堂數檢查 | 已完成 |
| `vw_booking_detail` | 預約明細，join 治療師、客戶、分院、療程；`clinic_id` / `clinic_name` 是時段所在的分院（`booking.clinic_id`），`client_clinic_*` 是客戶的分院；療程總價（`total_session_price`）與單堂價（`single_session_price`）只在這裡計算，其他 view 要用就建在它上面 | 已完成 |
| `vw_employee_performance_detail` | 業績明細，一堂已完成（`completed`）的課一列。建在 `vw_booking_detail` 上，沿用其 `single_session_price`，只多算抽成金額（`single_session_price` × `commission_rate`）；部署時 `vw_booking_detail` 要先建。不在 view 裡彙總：後端以 `WHERE employee_id = ? AND started_at >= ? AND started_at < ?` 篩選後自行 `GROUP BY`；分院業績以 `clinic_id`（時段所在分院）篩選 | 已完成 |
| `usp_change_status` | 取消、報到完課、爽約（cancel / complete / no_show）；取消也涵蓋撤掉空時段 | 已完成 |
| `usp_add_client` | 新增客戶，`position_id` 固定為 3；檢查分院存在且未停業、電話與 email 不與同分院的客戶重複（email 選填，另檢查格式），`@client_id` 回傳新編號 | 已完成 |
| `usp_purchase_course` | 購買療程，操作者記在 `purchased_operator`；檢查操作者在職、療程存在且未停售、客戶存在，`@purchased_id` 回傳新編號。`@purchased_at` 選填（NULL = 現在），可補登過去的購買：不能晚於現在、不能補登到已結帳的日子（50705、50706） | 已完成 |
| `usp_refund` | 退費，寫入 `refund_at`、`refund_operator`、`refund_reason`；檢查操作者在職、購買紀錄存在且未退費、沒有 `booked` 的預約、沒有任何完課（鎖住購買紀錄後才檢查）。`@refund_at` 選填（NULL = 現在），可補登過去的退費：不能晚於現在、不能早於購買時間、不能補登到已結帳的日子（50806–50808） | 已完成 |
| `usp_save_therapy_record` | 寫治療紀錄（`booking.therapy_record`），附加在原本的紀錄後面、每段開頭標上時間與操作者；只限 `completed` 的預約（完課後仍可補寫），附加後不超過 2000 字；同時寫一筆 `booking_log`（`update`，`reason` = `寫治療紀錄`） | 已完成 |
| `vw_revenue_detail` | 分院營收明細（實收），一筆金額異動一列：購買在 `purchased_at` 記售價（正數）、退費在 `refund_at` 記售價全額（負數），`UNION ALL` 組成；分院是客戶的所屬分院（`client.clinic_visit`）。售價取自 `therapy_list.price`（改價要停售舊品項、新增一筆，過去的金額不變）。後端以 `WHERE occurred_at >= ? AND occurred_at < ?`（可加 `clinic_id`）篩選後自行 `GROUP BY` | 已完成 |
| `usp_update_client` | 修改客戶資料（姓名、電話、email、性別、生日、初診日），整筆覆蓋；不改 `position_id`、`line_id`、所屬分院（V011 拿掉 `@clinic_visit`）。檢查電話與 email 不與同分院的其他客戶重複（email 另檢查格式） | 已完成 |
| `vw_client_details` | 客戶列表與搜尋，一位客戶一列，含所屬分院名稱與 `email`。不輸出 `line_id` 原始值，只輸出 `is_line_bound`（BIT，是否已綁定 LINE） | 已完成 |
| `vw_employee_details` | 員工列表，一位員工一列（含已離職），含職位與分院名稱、`username`、`email`；**不含 `password_hash`**。治療師下拉選單由後端篩 `resigned_on IS NULL` | 已完成 |
| `vw_therapy_list_details` | 療程清單，一個品項一列（含已停售）。買課時由後端篩 `retired_on IS NULL`；單堂價不在這裡算 | 已完成 |
| `vw_clinic_details` | 分院清單，一家分院一列（含已停業）。客戶建檔時由後端篩 `closed_on IS NULL` | 已完成 |
| `usp_update_employee` | 修改員工資料、轉調分院、登記離職日，整筆覆蓋（`@resigned_on` 傳 NULL = 撤銷離職）；只限在職的管理員。不改 `username` 與密碼。已離職的員工也可以改；停業只在轉院時檢查；email 全系統不重複；離職日（含）之後還有 `booked` 的時段就擋下（範圍鎖住 `booking`，避免同時預約） | 已完成 |
| `usp_get_employee_login` | 登入用：依 `username` 回傳在職員工的登入資料（含 `password_hash`），結果集 1 列或 0 列；帳號不存在、已離職都回 0 列、不丟錯誤。bcrypt 比對在後端。`password_hash` 只能經由這支 SP 讀到（不放進任何 view） | 已完成 |
| `usp_set_employee_password` | 設定員工密碼：管理員重設任何員工，或員工修改自己的；只傳入 bcrypt hash（只檢查格式）。本人修改時，舊密碼由後端比對 | 已完成 |
| `vw_position_details` | 職位清單，一個職位一列（1 管理員、2 員工、3 客戶）。新增、修改員工的職位下拉選單由後端篩 `position_id IN (1, 2)` | 已完成 |
| `usp_add_employee` | 新增員工，只限在職的管理員（`@operator` 的 `position_id` = 1）；密碼由後端 bcrypt 雜湊後傳入 `@password_hash`（只檢查格式）。`position_id` 只能是 1 / 2，email 必填並檢查格式，`username`、`email` 全系統不可重複（各自加範圍鎖，順序 username → email），分院存在且未停業，`@employee_id` 回傳新編號 | 已完成 |
| `usp_settle_daily` | 每日結帳：`@clinic_id`、`@settled_on`、`@short_amount`（0 = 金額無誤），`@settlement_id` 回傳新編號。系統金額由 SP 從 `vw_revenue_detail` 計算（購買 − 退費）；檢查操作者在職、分院存在、結帳日不晚於今天、短少不為負、這天還沒結過（`UPDLOCK, HOLDLOCK` 鎖住該分院該日） | 已完成 |
| `vw_daily_settlement_details` | 每日結帳紀錄，一間分院一天一列，含分院名稱、結帳員工姓名（`settled_operator_name`）與實收（`actual_amount` = 系統金額 − 短少）。後端以 `WHERE clinic_id = ? ORDER BY settled_on DESC` 查詢 | 已完成 |
| `usp_bind_client_line` | 客戶在 LINE LIFF 綁定 LINE 帳號：`@line_id`（後端驗證 LINE ID token 後傳入）、`@phone`、`@client_name`，`@bound_count` 回傳屬於這個 LINE 的客戶資料筆數。電話 + 姓名雙重比對，綁定本人在**所有營業中分院**的資料（電話為 NULL 的比對不到）；全有或全無：任一筆已綁其他 LINE（51405）、或這個 LINE 已綁給其他人（51406）就整筆擋下，同一個 LINE 重綁不算錯。客戶本人操作，沒有 `@operator`、不寫 `booking_log`。只授權給 `role_client` | 已完成 |
| `vw_client_booking_check` | 客戶（LINE LIFF）查自己已預約（`booked`）的課，一筆預約一列：`booking_id`、`line_id`、客戶、時段所在分院、療程名稱、治療師、起訖時間、預約時間。建在 `vw_booking_detail` 上再 join `client` 取 `line_id`；不含 `therapy_record`、`commission_rate`、價格。view 本身含所有客戶，後端一律以 `WHERE line_id = ?` 篩選（本人各分院的預約都查得到），只顯示即將到來的課時另加 `started_at >= 現在`（`GET /api/liff/bookings`）。只授權給 `role_client`（`line_id` 是 LIFF 篩選的依據，員工端的 view 仍不輸出） | 已完成 |
| `vw_client_line_profile` | 客戶（LINE LIFF）查自己的基本資料：這個 LINE 綁了哪些客戶資料（本人在各分院各一筆），一筆客戶資料一列：`line_id`、`client_id`、`client_name`、`clinic_visit`、`clinic_name`；不含電話、email、生日等個資。直接 `FROM client`（RLS 過濾），只列已綁定的（`line_id` 不為 NULL）。後端以 `WHERE line_id = ?` 篩選，沒有任何一列 = 還沒綁定（`GET /api/liff/me`）。只授權給 `role_client` | 已完成 |

基本資料 view（`vw_*_details`）：base table 不開放讀取，下拉選單與列表一律讀 view。欄位逐一列出、不用 `SELECT *`：view 的欄位在建立時就固定，table 新增欄位不會自動出現；刪除或改名欄位時，重跑 view 會直接報錯，部署時就能發現。table 新增欄位時，要判斷是否加進對應的 view（例如 `line_id`、`password_hash` 刻意不放）。

`usp_change_status` 允許的狀態變更：

| 原狀態 | 改為 | 取消者 | 結果 |
|---|---|---|---|
| booked | pending | client | 同一列改回 `pending`，清掉 `purchased_id`、`booked_at`，時段重新開放；log 記 `cancel`、`booked → pending`，`purchased_id` 記被取消的購買紀錄（快照的例外） |
| pending / booked | canceled | employee | 只改為 `canceled`，不重新開放（撤掉空時段、治療師請假） |
| booked | completed | — | 記 `completed_at` |
| booked | no_show | — | 只改狀態 |

- 時間規則：時段開始後（含開始那一刻）不能取消，只能記完課或爽約；開始前不能記爽約；完課沒有時間限制。
- 客戶取消在 V010 之前是「原列改 `canceled` + 新增一列 `pending`」，理由是改回 pending 會遺失誰預約、誰取消。V006 之後 log 都有快照，這些資訊都在 log 裡，所以改成同一列回到 pending：一個時段只有一列，日曆上不會同時段疊兩塊，同一個 `booking_id` 看得到完整歷程（A 約 → A 取消 → B 約 → 完課）。
- 其他組合都會被錯誤代碼擋下；萬一通過檢查卻沒進任何分支，丟 50499，不會靜默 COMMIT。

錯誤代碼見 [error_codes.md](error_codes.md)。

## 資料庫帳號與權限

建立腳本：[security/setup_logins.sql](security/setup_logins.sql)（可重複執行；密碼以 sqlcmd 變數傳入，手動執行，`deploy.ps1` 不執行）。

| login | user | role | 誰用 | 權限 |
|---|---|---|---|---|
| `booking_app_api` | `app_api` | `role_app` | 員工後台（管理員 + 員工） | 後端直接用到的 view 與 `fn_rebuy_rate` 的 `SELECT`、所有 SP 的 `EXECUTE` |
| `booking_client_api` | `client_api` | `role_client` | 客戶（LINE LIFF） | `vw_client_line_profile`、`vw_client_booking_check`（`SELECT`）、`usp_bind_client_line`（`EXECUTE`）；`dbo.client` 有 RLS，只看得到自己的列（見下方）。後端連線字串是 `CLIENT_DB_CONNECTION_STRING` |

- login 是整台伺服器共用（同一台 SQL Server 上的其他資料庫也看得到），名稱帶專案前綴 `booking_`，避免和其他專案的 login 撞名；user 是資料庫內的名稱，不加前綴。後端連線字串的 `UID` 填 login 名稱。
- 管理員與員工共用 `app_api`：兩者的差別由後端（`deps.py` 重查職位）與 SP（檢查 `@operator` 的職位）擋，資料庫帳號再分開只是重複防守，後端還得依登入者切換連線池。
- 權限只 GRANT 給 role，不直接給 user。
- 不 GRANT 任何表格：view、function、SP 的擁有者都是 `dbo`，經由 ownership chaining 讀寫底下的表；帳號無法直接讀 `employee.password_hash`，也無法繞過 SP 直接寫 `booking`。
- 只在 view / SP 內部使用的 function（`fn_get_used_session_count`）不需要授權。
- `vw_booking_detail` 不可給 `role_client`：含所有客戶的預約、`therapy_record`、`commission_rate`。
- **RLS（`client_api`）**：[repeatable/rls/rls_client.sql](repeatable/rls/rls_client.sql)。原則 `pol_client_line` 以 FILTER 述詞 `fn_rls_client(line_id)` 掛在 `dbo.client`：使用者是 `client_api` 時，只看得到 `line_id = SESSION_CONTEXT(N'line_id')` 的列，沒設定就一列都看不到；其他使用者（`app_api`、`dbo`）全部放行。
  - 後端（LIFF）驗證 LINE ID token 後，在**同一個 batch** 先 `EXEC sp_set_session_context @key = N'line_id', @value = ?;` 再查詢，batch 結尾清成 NULL（`backend/app/db.py` 的 `client_run`、`client_call_procedure`）。每個 batch 開頭都重新設定，蓋掉連線上可能留下的值（batch 中途出錯時結尾不會執行）。
  - 不用 `@read_only = 1`：連線池會重複使用同一個連線，Windows 的 ODBC 重複使用前會 reset（清掉 SESSION_CONTEXT），Linux 容器的 unixODBC 不會（實測同一個 SPID 留著上一次的值），唯讀的值下一個請求就改不掉（15664）。唯讀原本是防 batch 內的 SQL injection 改掉 `line_id`；後端的 SQL 都是固定字串 + `?` 參數。
  - 只過濾 `client`，`booking` 是間接的：給 `role_client` 的 view 都要 **INNER JOIN `client`**，別人的 client 列被濾掉，預約就對不上而消失；LEFT JOIN 或不 join `client` 會看到所有人的資料。
  - SP 內讀 `client` 一樣會被過濾（ownership chaining 只跳過權限檢查，`USER_NAME()` 仍是呼叫者）：`usp_bind_client_line` 要看整張表，所以加 `WITH EXECUTE AS OWNER`。
  - 述詞函式必須 `WITH SCHEMABINDING`（專案 function 的例外）；原則存在時 `client.line_id` 不能 ALTER、`client` 不能 DROP，migration 要動時先 `DROP SECURITY POLICY dbo.pol_client_line`，`deploy.ps1` 最後一步會重建。
- 資料庫從備份還原到別台伺服器（例如 RDS）後，user 記的 SID 與新 login 不同（孤兒 user），重跑腳本會以 `ALTER USER ... WITH LOGIN` 重新對應。

## Migration 歷程

| 版本 | 內容 |
|---|---|
| V001 | 建立基本表格（會先 DROP 再重建，只用於初始化） |
| V002 | FK 索引、`line_id` filtered unique index |
| V003 | `booking` 新增 `booked_at`、`completed_at`、`canceled_by` 與對應 constraint |
| V004 | 新增 `booking_log`，回填既有 booking 的操作紀錄 |
| V005 | 移除 `booking.operator`（改由 `booking_log` 記錄），之後須重建 `vw_booking_detail` |
| V006 | `booking_log` 新增快照欄位（`purchased_id`、`employee_id`、`started_at`、`ended_at`）與 `reason`，回填既有紀錄；之後須重建五支寫入 booking 的 SP 與 `vw_booking_log_detail` |
| V007 | `client_purchased` 新增 `purchased_operator`、`refund_operator`，以管理員回填既有紀錄，加上 FK、CHECK 與索引 |
| V008 | `client.phone` 去除前後空白、空字串改為 NULL，建立 filtered unique index `uq_client_phone`（有重複電話時中止） |
| V009 | `booking`、`booking_log` 新增 `clinic_id`（時段所在分院、快照），以治療師目前的分院回填，加上 FK 與索引；之後須重建五支寫入 booking 的 SP 與 `vw_booking_detail`、`vw_employee_performance_detail`、`vw_booking_log_detail` |
| V010 | 客戶取消改為同一列回到 `pending`：移除 `booking.canceled_at`、`canceled_by` 與相關 constraint；改寫 `ck_booking_log_status_purchased`，允許客戶取消的 log 記被取消的購買紀錄；更新欄位註解。之後須重建 `usp_change_status`、`vw_booking_detail`、`vw_booking_log_detail` |
| V011 | 客戶依分院隔離：`uq_client_phone` → `uq_client_phone_clinic_visit`、`uq_client_line_id` → `uq_client_line_id_clinic_visit`（同分院內不重複）；更新欄位註解。之後須重建 `usp_add_client`、`usp_update_client`、`usp_booking_client`、`usp_reschedule_booking` |
| V012 | `employee`、`client` 新增 `email`：員工必填（既有員工以 `employee<編號>@placeholder.invalid` 回填後改為 NOT NULL）、全系統唯一（`uq_employee_email`）；客戶選填、同分院內唯一（filtered unique index `uq_client_email_clinic_visit`）。之後須重建 `vw_employee_details`、`vw_client_details`、`usp_add_client`、`usp_update_client` |
| V013 | 新增 `daily_settlement`（每日結帳，一間分院一天一筆）與 FK、UNIQUE、CHECK、索引。之後須建立 `vw_daily_settlement_details`、`usp_settle_daily`，並在 `setup_logins.sql` 加上 GRANT |
