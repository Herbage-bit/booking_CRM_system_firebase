# 錯誤代碼

Stored procedure 以 `THROW <代碼>, <訊息>, 1` 回報的自訂錯誤。後端依代碼判斷錯誤類型，訊息可直接顯示給使用者。

自訂錯誤代碼一律 ≥ 50000（SQL Server 保留 50000 以下給系統錯誤）。

## 代碼區段

每支 SP 各自使用一個區段（每段 100 個代碼），看代碼的前三碼就知道是哪支 SP 丟出的。新增 SP 時往下分配新區段。

| 區段 | Stored procedure | 用途 |
|---|---|---|
| 50001–50099 | `usp_create_booking` | 治療師開設時段 |
| 50101–50199 | `usp_booking_client` | 客戶預約時段 |
| 50201–50299 | `usp_reschedule_booking` | 修改時段（時間、治療師） |
| 50301–50399 | `usp_change_booking_purchase` | 更換已預約時段的療程（購買紀錄） |
| 50401–50499 | `usp_change_status` | 取消、報到完課、爽約 |
| 50501–50599 | `usp_add_client` | 新增客戶 |
| 50601–50699 | `usp_update_client` | 修改客戶資料 |
| 50701–50799 | `usp_purchase_course` | 購買療程 |
| 50801–50899 | `usp_refund` | 退費 |
| 50901–50999 | `usp_save_therapy_record` | 寫治療紀錄 |
| 51001–51099 | `usp_add_employee` | 新增員工（管理員） |
| 51101–51199 | `usp_update_employee` | 修改員工資料、轉調分院、登記離職（管理員） |
| 51201–51299 | `usp_set_employee_password` | 設定員工密碼（管理員重設、本人修改） |
| 51301–51399 | `usp_settle_daily` | 每日結帳 |
| 51401–51499 | `usp_bind_client_line` | 客戶綁定 LINE 帳號（LINE LIFF） |

`usp_get_employee_login` 不使用錯誤代碼：帳號不存在、已離職都回傳 0 列，對外一律「帳號或密碼錯誤」，避免試出哪些帳號存在。

代碼一經使用就不要改變意義；檢查拿掉後，該代碼保留不再重複使用。

## `usp_create_booking`（500xx）

| 代碼 | 訊息 | 觸發條件 | 檢查位置 |
|---|---|---|---|
| 50001 | 操作者不存在或已離職 | `@operator` 不存在，或 `resigned_on` ≤ 今天 | transaction 前 |
| 50002 | 員工不存在 | `@employee_id` 不存在 | transaction 前 |
| 50003 | 員工已離職 | `@employee_id` 的 `resigned_on` 不為 NULL | transaction 前 |
| 50004 | （未使用） | | |
| 50005 | 該時段與既有預約重疊 | 同一治療師已有非 canceled 的時段與 `@started_at`～`@ended_at` 重疊 | transaction 內（`UPDLOCK, HOLDLOCK`） |
| 50006 | 結束時間必須晚於開始時間 | `@ended_at` ≤ `@started_at` | transaction 前 |
| 50007 | 不可開設過去的時段 | `@started_at` ≤ 現在 | transaction 前 |

檢查順序：50001 → 50006 → 50007 → 50002 → 50003 → 50005

50003 與 50001 的離職判斷刻意不同：治療師只要登記了離職日（即使還沒到），就不能再開新時段；操作者則到離職日當天才失去操作權限，離職前仍可替別人操作。

## `usp_booking_client`（501xx）

| 代碼 | 訊息 | 觸發條件 | 檢查位置 |
|---|---|---|---|
| 50101 | 該時段不存在 | `@booking_id` 不存在 | transaction 內（鎖時段：`UPDLOCK`） |
| 50102 | 該時段已被預約或不開放 | 時段 `status` 不是 pending | transaction 內（鎖時段：`UPDLOCK`） |
| 50103 | 該時段已過 | 時段 `started_at` ≤ 現在 | transaction 內（鎖時段：`UPDLOCK`） |
| 50104 | 購買紀錄不存在 | `@purchased_id` 不存在 | transaction 內（鎖購買紀錄：`UPDLOCK`） |
| 50105 | 此購買紀錄不屬於該客戶 | `@client_id` 為 NULL，或與購買紀錄的 `client_id` 不同 | transaction 內（鎖購買紀錄：`UPDLOCK`） |
| 50106 | 此購買紀錄已退費 | 購買紀錄 `refund_at` 不為 NULL | transaction 內（鎖購買紀錄：`UPDLOCK`） |
| 50107 | 堂數已用完 | 此購買紀錄 booked + completed 的筆數 ≥ `session_count`（no_show、canceled 不扣堂；規則見 `fn_get_used_session_count`） | transaction 內（靠購買紀錄的鎖保護） |
| 50108 | 操作者不存在或已離職 | `@operator` 不存在，或 `resigned_on` ≤ 今天 | transaction 前 |
| 50109 | 該客戶在此時段已有其他預約 | 該客戶（任何一筆購買紀錄）已有非 canceled 的預約與此時段重疊 | transaction 內（鎖客戶：`UPDLOCK`） |
| 50110 | 治療師在此時段已離職，不能預約 | 時段治療師的 `resigned_on` ≤ 時段 `started_at` 的日期 | transaction 內（鎖時段後讀治療師） |
| 50111 | 客戶不屬於這個時段的分院，不能預約 | 客戶的 `clinic_visit` 與時段的 `clinic_id` 不同（客戶只能在所屬分院上課，V011） | transaction 內（鎖客戶：`UPDLOCK`） |

檢查順序：50108 → 50101 → 50102 → 50103 → 50110 → 50104 → 50105 → 50106 → 50107 → 50111 → 50109

50110 與 50003 不同：治療師登記離職後不能再開新時段（50003），但離職日之前已開好的時段照常可以預約；只有離職日當天（含）之後的時段會被 50110 擋下。用鎖住時段後讀到的治療師判斷，因為時段可能被 `usp_reschedule_booking` 改派。

鎖的順序：時段（booking）→ 購買紀錄（client_purchased）→ 客戶（client）。其他 SP 同時鎖這幾張表時要維持相同順序，避免 deadlock。

鎖客戶是為了讓同一位客戶的預約依序執行：客戶有多筆購買紀錄時，兩個同時進來的預約會鎖到不同的購買紀錄，只靠購買紀錄的鎖擋不住時段重疊。

## `usp_reschedule_booking`（502xx）

| 代碼 | 訊息 | 觸發條件 | 檢查位置 |
|---|---|---|---|
| 50201 | 操作者不存在或已離職 | `@operator` 不存在，或 `resigned_on` ≤ 今天 | transaction 前 |
| 50202 | 結束時間必須晚於開始時間 | `@ended_at` ≤ `@started_at` | transaction 前 |
| 50203 | 不可改到過去的時段 | `@started_at` ≤ 現在 | transaction 前 |
| 50204 | 治療師不存在 | `@employee_id` 不存在 | transaction 內（鎖新治療師：`UPDLOCK`，在鎖時段之前） |
| 50205 | 治療師已離職 | `@employee_id` 的 `resigned_on` 不為 NULL（與 50003 相同） | transaction 內（鎖新治療師：`UPDLOCK`，在鎖時段之前） |
| 50206 | 該時段不存在 | `@booking_id` 不存在 | transaction 內（鎖時段：`UPDLOCK`） |
| 50207 | 只有開放中或已預約的時段可以修改 | 時段 `status` 不是 pending 或 booked | transaction 內（鎖時段：`UPDLOCK`） |
| 50208 | 該時段已開始，不可修改 | 原時段 `started_at` ≤ 現在 | transaction 內（鎖時段：`UPDLOCK`） |
| 50209 | 時間與治療師都沒有變動 | 新的治療師、起訖時間與原本完全相同 | transaction 內（鎖時段：`UPDLOCK`） |
| 50210 | 該治療師在新時段已有其他時段 | 新治療師已有其他非 canceled 的時段與新時段重疊（排除這筆本身） | transaction 內（`UPDLOCK, HOLDLOCK`） |
| 50211 | 該客戶在新時段已有其他預約 | 僅 booked：該客戶（任何一筆購買紀錄）已有其他非 canceled 的預約與新時段重疊 | transaction 內（鎖客戶：`UPDLOCK`） |
| 50212 | 已預約的時段只能改給客戶所屬分院的治療師 | 僅 booked：新治療師目前的分院與客戶的 `clinic_visit` 不同（V011）；空時段可以改派到任何分院 | transaction 內（鎖客戶：`UPDLOCK`） |

檢查順序：50201 → 50202 → 50203 → 50204 → 50205 → 50206 → 50207 → 50208 → 50209 → 50210 → 50212 → 50211

鎖的順序：新治療師（employee）→ 時段（booking）→ 客戶（client）。客戶由原本的購買紀錄取得，不由外部傳入。

50204、50205 放在 transaction 內、先 `UPDLOCK` 鎖住新治療師再讀離職日與分院（原本在 transaction 前、不加鎖）。`usp_update_employee` 登記離職或轉院時也先 `UPDLOCK` 鎖員工，這裡會等它 COMMIT 後才讀到新值；不鎖的話會讀到舊的離職日，把已預約的時段改派給剛登記離職的治療師（以兩個連線實測過：修正前改派成功，修正後等對方 COMMIT 後拿到 50205）。分院也一起在鎖內讀，同時轉院時時段的分院不會用到舊值。兩支 SP 都是 employee → booking，不會 deadlock。兩項重疊檢查都要排除這筆時段本身，否則時間只挪一點就會撞到自己。

## `usp_change_booking_purchase`（503xx）

| 代碼 | 訊息 | 觸發條件 | 檢查位置 |
|---|---|---|---|
| 50301 | 操作者不存在或已離職 | `@operator` 不存在，或 `resigned_on` ≤ 今天 | transaction 前 |
| 50302 | 該預約不存在 | `@booking_id` 不存在 | transaction 內（鎖時段：`UPDLOCK`） |
| 50303 | 只有已預約的時段可以更換療程 | 時段 `status` 不是 booked | transaction 內（鎖時段：`UPDLOCK`） |
| 50304 | 新的購買紀錄與原本相同 | `@purchased_id` 等於原本的 `purchased_id` | transaction 內（鎖時段：`UPDLOCK`） |
| 50305 | 購買紀錄不存在 | `@purchased_id` 不存在 | transaction 內（鎖購買紀錄：`UPDLOCK`） |
| 50306 | 此購買紀錄不屬於這筆預約的客戶 | 新購買紀錄的 `client_id` 與原購買紀錄不同 | transaction 內（鎖購買紀錄：`UPDLOCK`） |
| 50307 | 此購買紀錄已退費 | 新購買紀錄 `refund_at` 不為 NULL | transaction 內（鎖購買紀錄：`UPDLOCK`） |
| 50308 | 堂數已用完 | 新購買紀錄 booked + completed 的筆數 ≥ `session_count`（與 50107 相同規則） | transaction 內（靠購買紀錄的鎖保護） |

檢查順序：50301 → 50302 → 50303 → 50304 → 50305 → 50306 → 50307 → 50308

鎖的順序：時段（booking）→ 購買紀錄（client_purchased）。時間不變，所以不檢查時段重疊，也不鎖客戶。

## `usp_change_status`（504xx）

| 代碼 | 訊息 | 觸發條件 | 檢查位置 |
|---|---|---|---|
| 50401 | 該名員工不存在或是已離職 | `@operator` 不存在，或 `resigned_on` ≤ 今天 | transaction 前 |
| 50402 | 狀態只能改為取消、完課或爽約 | `@status` 為 NULL，或不是 canceled / completed / no_show | transaction 前 |
| 50403 | 預約不存在或已結束 | `@booking_id` 不存在，或狀態已是 completed / canceled / no_show | transaction 內（鎖時段：`UPDLOCK`） |
| 50404 | 取消時必須指定取消者（client 或 employee） | `@status` 為 canceled，且 `@canceled_by` 為 NULL 或不是 client / employee | transaction 前 |
| 50405 | 只有已預約的時段可以記完課或爽約 | `@status` 為 completed / no_show，且原狀態不是 booked | transaction 內（鎖時段：`UPDLOCK`） |
| 50406 | 沒有客戶預約的時段，不能由客戶取消 | `@canceled_by` 為 client，且原狀態不是 booked | transaction 內（鎖時段：`UPDLOCK`） |
| 50407 | 時間已經開始，不能記為取消 | `@status` 為 canceled，且時段 `started_at` ≤ 現在（客戶、員工都適用） | transaction 內（鎖時段：`UPDLOCK`） |
| 50408 | 時間還沒到，不能算是爽約 | `@status` 為 no_show，且時段 `started_at` > 現在 | transaction 內（鎖時段：`UPDLOCK`） |
| 50499 | 未處理的狀態組合 | 通過前面所有檢查，卻沒有符合任何執行分支。正常不會發生，出現代表 SP 有漏寫的分支 | transaction 內 |

檢查順序：50401 → 50402 → 50404 → 50403 → 50405 → 50406 → 50407 → 50408 →（執行分支，都不符合時 50499）

時間規則：時段開始後（含開始那一刻）不能取消，只能記完課或爽約；開始前不能記爽約。完課沒有時間限制。

允許的狀態變更：

| 原狀態 | 改為 | 取消者 | 結果 |
|---|---|---|---|
| booked | pending | client | 客戶取消：同一列回到 pending，時段重新開放（`@status` 傳 canceled，`@canceled_by` 傳 client） |
| pending / booked | canceled | employee | 員工取消：只取消，不重新開放 |
| booked | completed | — | 記完課時間 |
| booked | no_show | — | 記爽約 |

鎖的順序：只鎖時段（booking）。客戶取消時以相同治療師與起訖時間新增 pending 時段，原時段被預約期間不可能有重疊的時段，所以不需要範圍鎖或重疊檢查。

## `usp_add_client`（505xx）

| 代碼 | 訊息 | 觸發條件 | 檢查位置 |
|---|---|---|---|
| 50501 | 客戶姓名不可空白 | `@client_name` 為 NULL 或去掉空白後是空字串 | transaction 前 |
| 50502 | 性別需要是 male、female 或 unknown | `@sex` 為 NULL 或不是 male / female / unknown | transaction 前 |
| 50503 | 出生日不可晚於今天 | `@birth_on` 為 NULL 或晚於今天 | transaction 前 |
| 50504 | 初診日不可晚於今天 | `@first_visit_on` 晚於今天（傳 NULL 視為今天） | transaction 前 |
| 50505 | 初診日不可早於出生日 | `@first_visit_on` < `@birth_on` | transaction 前 |
| 50506 | 分院不存在 | `@clinic_visit` 不存在 | transaction 前 |
| 50507 | 分院已停業 | `@clinic_visit` 的 `closed_on` 不為 NULL | transaction 前 |
| 50508 | 同分院已有其他客戶使用這個電話號碼 | 同一分院（`@clinic_visit`）已有客戶的 `phone` 等於 `@phone`；不同分院可以相同（V011） | transaction 內（`UPDLOCK, HOLDLOCK`，經 `uq_client_phone_clinic_visit` 只鎖該號碼） |
| 50509 | email 格式不正確 | `@email` 有填，但不符合 `_%@_%._%` 或含空白（只擋明顯打錯的格式，V012） | transaction 前 |
| 50510 | 同分院已有其他客戶使用這個 email | 同一分院已有客戶的 `email` 等於 `@email`；不同分院可以相同（V012） | transaction 內（`UPDLOCK, HOLDLOCK`，經 `uq_client_email_clinic_visit` 只鎖該 email） |

檢查順序：50501 → 50502 → 50503 → 50504 → 50505 → 50509 → 50506 → 50507 → 50508 → 50510

`@client_name`、`@phone`、`@email` 會先去掉前後空白，空字串存成 NULL；沒留電話或 email（NULL）的客戶不檢查重複。email 與電話的做法相同（V012）：filtered unique index `uq_client_email_clinic_visit` 保底，SP 先檢查以回傳 50510 / 50611。電話在同一分院內要唯一，是因為客戶綁定 LINE 時以手機號碼找人；客戶資料依分院隔離，同一個人在別的分院另建一筆時電話相同，所以不同分院可以重複（V011）。資料庫另有 filtered unique index `uq_client_phone_clinic_visit`（V011，取代 V008 的 `uq_client_phone`）保底；SP 先檢查，是為了回傳 50508 / 50609 的中文訊息，而不是 2601。這個索引也讓 `HOLDLOCK` 只鎖住該號碼的範圍；沒有索引時會掃整張 `client`、鎖住每一列，不但擋住所有客戶的預約，兩個 `usp_update_client` 同時執行還會 deadlock。

50507 與 50003 相同：分院只要登記了停業日（即使還沒到），就不再接受新客戶建檔。

`position_id` 固定寫入 3（客戶），不由外部傳入。

## `usp_update_client`（506xx）

| 代碼 | 訊息 | 觸發條件 | 檢查位置 |
|---|---|---|---|
| 50601 | 客戶姓名不可空白 | `@client_name` 為 NULL 或去掉空白後是空字串 | transaction 前 |
| 50602 | 性別需要是 male、female 或 unknown | `@sex` 為 NULL 或不是 male / female / unknown | transaction 前 |
| 50603 | 出生日不可晚於今天 | `@birth_on` 為 NULL 或晚於今天 | transaction 前 |
| 50604 | 初診日不可晚於今天 | `@first_visit_on` 為 NULL 或晚於今天 | transaction 前 |
| 50605 | 初診日不可早於出生日 | `@first_visit_on` < `@birth_on` | transaction 前 |
| 50606 | 分院不存在 | **V011 起不再使用**（拿掉 `@clinic_visit`，客戶分院不能改） | — |
| 50607 | 客戶不存在 | `@client_id` 不存在 | transaction 內（鎖客戶：`UPDLOCK`） |
| 50608 | 分院已停業 | **V011 起不再使用**（同上） | — |
| 50609 | 同分院已有其他客戶使用這個電話號碼 | 同分院的其他客戶（排除自己）的 `phone` 等於 `@phone` | transaction 內（`UPDLOCK, HOLDLOCK`，經 `uq_client_phone_clinic_visit` 只鎖該號碼與分院） |
| 50610 | email 格式不正確 | 同 50509（V012） | transaction 前 |
| 50611 | 同分院已有其他客戶使用這個 email | 同分院的其他客戶（排除自己）的 `email` 等於 `@email`（V012） | transaction 內（`UPDLOCK, HOLDLOCK`，經 `uq_client_email_clinic_visit` 只鎖該 email 與分院） |

檢查順序：50601 → 50602 → 50603 → 50604 → 50605 → 50610 → 50607 → 50609 → 50611

整筆覆蓋：每個欄位都要傳目前的值，NULL 不代表「不改」。`@phone`、`@email` 傳 NULL 或空白就是清掉電話、email（`@email` 沒有預設值，呼叫時一定要傳，避免忘了傳而清掉）；`@first_visit_on` 與新增時不同，不會預設為今天，避免覆蓋掉原本的初診日。

不能修改所屬分院（V011）：客戶資料依分院隔離，要去別的分院就在那間分院以 `usp_add_client` 另建一筆。原分院停業後，仍可修改這位客戶的其他資料。

不修改 `position_id`（固定為 3）與 `line_id`（由客戶綁定 LINE 時寫入）。

## `usp_purchase_course`（507xx）

| 代碼 | 訊息 | 觸發條件 | 檢查位置 |
|---|---|---|---|
| 50701 | 操作者不存在或是已離職 | `@operator` 不存在，或 `resigned_on` ≤ 今天 | transaction 前 |
| 50702 | 無此療程 | `@purchased_list_id` 不存在 | transaction 前 |
| 50703 | 客戶不存在 | `@client_id` 不存在 | transaction 前 |
| 50704 | 此療程已停售 | `@purchased_list_id` 的 `retired_on` 不為 NULL | transaction 前 |
| 50705 | 購買時間不能晚於現在 | `@purchased_at` 晚於現在 | transaction 前 |
| 50706 | 這一天已經結帳，不能補登購買 | `@purchased_at` 是今天以前，且客戶所屬分院那一天已有 `daily_settlement` | transaction 內（`UPDLOCK, HOLDLOCK` 鎖住該分院該日，與 51305 同一個範圍） |

檢查順序：50701 → 50705 → 50702 → 50704 → 50703 → 50706

50704 與 50003、50507 相同：療程只要登記了停售日（即使還沒到），就不能再購買。

操作者記在 `purchased_operator`。`@purchased_at` 選填，NULL = 現在（與操作者檢查用的是同一個時間點）；給了就是補登過去的購買。購買不影響時段，所以不鎖客戶（客戶也不會被刪除，所屬分院也不能改）。

50706：每日結帳的系統金額是結帳當下的快照，補登進已結帳的日子會讓金額對不上，所以擋下。今天的購買不檢查，維持原本的規則（結帳後當天又有購買，已結的紀錄不變、畫面提醒金額不同）。鎖的是 `daily_settlement` 的 (分院, 日期) 範圍，與 `usp_settle_daily` 相同：結帳先完成就擋下；購買先拿到鎖，結帳會等購買寫完再把它算進去。

## `usp_refund`（508xx）

| 代碼 | 訊息 | 觸發條件 | 檢查位置 |
|---|---|---|---|
| 50801 | 操作者不存在或是已離職 | `@operator` 不存在，或 `resigned_on` ≤ 今天 | transaction 前 |
| 50802 | 該筆訂單不存在，無法退費 | `@purchased_id` 不存在 | transaction 內（`UPDLOCK`） |
| 50803 | 此筆訂單已經退費了 | `refund_at` 不為 NULL | transaction 內 |
| 50804 | 請先取消還存在的預約，再退費 | 有使用這筆購買紀錄、狀態為 `booked` 的預約 | transaction 內 |
| 50805 | 已有完課紀錄，無法退費 | 完課堂數（`fn_get_used_session_count`，此時已沒有 `booked`）> 0 | transaction 內 |
| 50806 | 退費時間不能晚於現在 | `@refund_at` 晚於現在 | transaction 前 |
| 50807 | 退費時間不能早於購買時間 | `@refund_at` 早於這筆購買的 `purchased_at` | transaction 前（購買時間不會改，讀完就放） |
| 50808 | 這一天已經結帳，不能補登退費 | `@refund_at` 是今天以前，且客戶所屬分院那一天已有 `daily_settlement` | transaction 內（`UPDLOCK, HOLDLOCK`，與 50706 相同） |

檢查順序：50801 → 50806 → 50807 → 50808 → 50802 → 50803 → 50804 → 50805

`@refund_at` 選填，NULL = 現在；給了就是補登過去的退費，規則與 `usp_purchase_course` 的 50705、50706 相同。購買紀錄不存在時，50807、50808 都不會成立，交給 50802。50808 先鎖 `daily_settlement` 再鎖 `client_purchased`，與 `usp_settle_daily`（先鎖結帳、再讀購買）同一個順序。

50804 必須在鎖住購買紀錄之後才檢查。`usp_booking_client`、`usp_change_booking_purchase` 把預約掛到購買紀錄前，也會先用 `UPDLOCK` 鎖住同一列並檢查 `refund_at`，所以這一列就是兩邊的關卡：退費先拿到鎖，預約就會等退費完成後拿到 50106 / 50307；預約先拿到鎖，退費就會等預約完成後拿到 50804。查 `booking` 只是一般讀取（走 `ix_booking_purchased_id`），不鎖 `booking`，也就不違反 `booking` → `client_purchased` → `client` 的鎖定順序。

退費一律全額退（`vw_revenue_detail` 以售價記負數），所以只有一堂都還沒上過的購買能退：上過一堂就擋下 50805，部分完課也不行（已完課的堂數照算治療師業績，全額退會讓診所白付抽成）。50805 原本是「全部堂數都完課才擋」，這個 PR 還沒合併前改成現在的規則，代碼沿用。50805 放在 50804 之後：先擋掉 `booked`，`fn_get_used_session_count` 算出的就只剩完課堂數（`no_show` 不扣堂，只有未到課的購買仍可退）。時段已過但還沒改成 `completed` 的 `booked` 也會被擋，要先處理狀態。`refund_at` 與 `refund_operator` 在同一個 UPDATE 寫入（`ck_client_purchased_refund_operator`）。`@refund_reason` 選填，空白存成 NULL。

## `usp_save_therapy_record`（509xx）

| 代碼 | 訊息 | 觸發條件 | 檢查位置 |
|---|---|---|---|
| 50901 | 操作者不存在或是已離職 | `@operator` 不存在，或 `resigned_on` ≤ 今天 | transaction 前 |
| 50902 | 治療紀錄不可空白 | `@therapy_record` 去掉前後空白後為空字串或 NULL | transaction 前 |
| 50903 | 該筆預約不存在 | `@booking_id` 不存在 | transaction 內（`UPDLOCK`） |
| 50904 | 需先完成課程才能寫治療紀錄 | 預約狀態不是 `completed` | transaction 內 |
| 50905 | 治療紀錄最多 2000 字，這次最多還能寫 N 字 | 附加後（含原本的紀錄、分隔空行與開頭標記）超過 `therapy_record` 的 2000 字 | transaction 內 |

檢查順序：50901 → 50902 → 50903 → 50904 → 50905

一堂課一份紀錄，用附加的方式寫：第一次寫就是這一段，之後補寫或增減的內容空一行接在原本的後面，不覆蓋。每一段開頭標上 `[yyyy-mm-dd hh:mi 操作者姓名]`。讀取預約時加 `UPDLOCK`，兩個人同時補寫會排隊，後寫的接在先寫的後面，不會互相蓋掉。附加後的長度用 `NVARCHAR(MAX)` 計算，超過 2000 字擋下 50905，而不是被截斷；訊息裡的 N 是扣掉原本紀錄與開頭標記後這次還能寫的字數（最少 0）。完課後仍可補寫。依規定同一個 transaction 寫一筆 `booking_log`：`action` = `update`、狀態不變（`completed` → `completed`）、`reason` = `寫治療紀錄`，快照照抄預約目前的值；紀錄內容只存在 `booking.therapy_record`，log 只記誰在何時寫的。

## `usp_add_employee`（510xx）

| 代碼 | 訊息 | 觸發條件 | 檢查位置 |
|---|---|---|---|
| 51001 | 操作者不存在、已離職或不是管理員 | `@operator` 不存在、`position_id` 不是 1，或 `resigned_on` ≤ 今天 | transaction 前 |
| 51002 | 員工姓名不可空白 | `@employee_name` 為 NULL 或去掉空白後是空字串 | transaction 前 |
| 51003 | 登入帳號不可空白 | `@username` 為 NULL 或去掉空白後是空字串 | transaction 前 |
| 51004 | 密碼雜湊格式不正確 | `@password_hash` 為 NULL、長度不是 60，或不是 `$2a$` / `$2b$` / `$2y$` + 兩位數 cost 開頭（擋掉誤傳的明碼） | transaction 前 |
| 51005 | 職位只能是管理員或員工 | `@position_id` 為 NULL 或不是 1 / 2（3 是客戶） | transaction 前 |
| 51006 | 性別需要是 male、female 或 unknown | `@sex` 為 NULL 或不是 male / female / unknown | transaction 前 |
| 51007 | 出生日不可晚於今天 | `@birth_on` 為 NULL 或晚於今天 | transaction 前 |
| 51008 | email 不可空白 | `@email` 為 NULL 或去掉空白後是空字串（員工 email 必填，V012） | transaction 前 |
| 51009 | email 格式不正確 | 同 50509 | transaction 前 |
| 51010 | 到職日不可空白 | `@on_board_date` 為 NULL | transaction 前 |
| 51011 | 到職日不可早於出生日 | `@on_board_date` < `@birth_on` | transaction 前 |
| 51012 | 分院不存在 | `@clinic_id` 不存在 | transaction 前 |
| 51013 | 分院已停業 | `@clinic_id` 的 `closed_on` 不為 NULL（與 50507 相同） | transaction 前 |
| 51014 | 此登入帳號已存在 | 已有員工的 `username` 等於 `@username` | transaction 內（`UPDLOCK, HOLDLOCK`，經 `uq_employee_username` 只鎖該帳號） |
| 51015 | 已有其他員工使用這個 email | 已有員工的 `email` 等於 `@email`（全系統，不分分院） | transaction 內（`UPDLOCK, HOLDLOCK`，經 `uq_employee_email` 只鎖該 email） |

檢查順序：51001 → 51002 → 51003 → 51004 → 51005 → 51006 → 51007 → 51008 → 51009 → 51010 → 51011 → 51012 → 51013 → 51014 → 51015

密碼由後端以 bcrypt 雜湊後傳入 `@password_hash`，SP 不經手明碼（SQL Server 沒有 bcrypt，明碼也可能出現在 trace 或錯誤 log）；51004 只確認格式，密碼強度由後端檢查。`@employee_name`、`@username`、`@email`、`@phone` 會先去掉前後空白，空字串視為 NULL；電話選填、不檢查重複（登入用 `username`）。到職日可以是未來（先建檔、之後才到職）。

`HOLDLOCK` 只鎖查詢到的範圍，鎖 email 不會保護 username，所以兩個唯一欄位要各自在自己的唯一索引上檢查、各鎖一次。鎖的順序固定為 `username` → `email`；之後的 `usp_update_employee` 也要照這個順序，避免 deadlock。不合併成 `WHERE username = ? OR email = ?`：跨兩個索引的 `OR` 可能變成掃 clustered index，`HOLDLOCK` 就會鎖住整張表。

## `usp_update_employee`（511xx）

| 代碼 | 訊息 | 觸發條件 | 檢查位置 |
|---|---|---|---|
| 51101 | 操作者不存在、已離職或不是管理員 | 同 51001 | transaction 前 |
| 51102 | 員工姓名不可空白 | `@employee_name` 為 NULL 或去掉空白後是空字串 | transaction 前 |
| 51103 | 職位只能是管理員或員工 | `@position_id` 為 NULL 或不是 1 / 2 | transaction 前 |
| 51104 | 性別需要是 male、female 或 unknown | `@sex` 為 NULL 或不是 male / female / unknown | transaction 前 |
| 51105 | 出生日不可晚於今天 | `@birth_on` 為 NULL 或晚於今天 | transaction 前 |
| 51106 | email 不可空白 | `@email` 為 NULL 或去掉空白後是空字串 | transaction 前 |
| 51107 | email 格式不正確 | 同 50509 | transaction 前 |
| 51108 | 到職日不可空白 | `@on_board_date` 為 NULL | transaction 前 |
| 51109 | 到職日不可早於出生日 | `@on_board_date` < `@birth_on` | transaction 前 |
| 51110 | 離職日不可早於到職日 | `@resigned_on` < `@on_board_date`（同 `ck_employee_resign_on_later_than_onboard`，先擋以回傳中文訊息） | transaction 前 |
| 51111 | 分院不存在 | `@clinic_id` 不存在 | transaction 前 |
| 51112 | 員工不存在 | `@employee_id` 不存在 | transaction 內（鎖員工：`UPDLOCK`） |
| 51113 | 不可轉到已停業的分院 | `@clinic_id` 與員工目前的分院不同，且 `closed_on` 不為 NULL | transaction 內（鎖員工後比較目前的分院） |
| 51114 | 已有其他員工使用這個 email | 其他員工（排除自己）的 `email` 等於 `@email` | transaction 內（`UPDLOCK, HOLDLOCK`，經 `uq_employee_email` 只鎖該 email） |
| 51115 | 離職日（含）之後還有已預約的時段，請先改派或取消 | `@resigned_on` 不為 NULL，且這位員工有 `started_at` ≥ `@resigned_on` 的 `booked` 時段 | transaction 內（`UPDLOCK, HOLDLOCK`，經 `ix_booking_employee_id_started_at` 只鎖離職日之後的範圍） |

檢查順序：51101 → 51102 → 51103 → 51104 → 51105 → 51106 → 51107 → 51108 → 51109 → 51110 → 51111 → 51112 → 51113 → 51114 → 51115

整筆覆蓋：每個欄位都要傳目前的值，NULL 不代表「不改」。`@resigned_on` 傳 NULL 就是撤銷離職，`@phone` 傳 NULL 或空白就是清掉電話。不改 `username` 與密碼。已登記離職的員工也可以修改（修正或撤銷離職日）。

停業只在轉院時檢查（51113）：整筆覆蓋時 `@clinic_id` 一定會傳，留在原分院時傳的就是目前的分院；分院停業後，那邊的員工仍要能修改資料、登記離職，所以不擋。轉院只影響之後新開的時段，已開的時段分院不變。

51115 與 50110 同樣以 `started_at` 判斷，`DATE` 與 `DATETIME2` 比較時視為當天 00:00，所以包含離職日當天。條件不用 `CAST` 包欄位，才能經索引只鎖「這位治療師、離職日之後」的範圍（不然會鎖住他全部的時段）。空的 `pending` 時段不擋：離職日之後的時段已經不能預約（50110）；要不要自動取消仍待決定。

為什麼要鎖 `booking`：員工那一列的 `UPDLOCK` 擋不住 `usp_booking_client`，它讀員工的離職日只拿 S 鎖，跟 U 鎖相容，會讀到舊值而預約成功。在 `booking` 加範圍鎖後，兩邊會排隊：這裡先鎖，預約就等這裡完成、讀到新的離職日被 50110 擋下；預約先鎖，這裡就等預約完成、看到那筆 `booked` 擋下 51115。鎖的順序是 `employee` → `booking`，`usp_booking_client` 是 `booking` → `employee`（只讀、不等），不會 deadlock。不改成讓 `usp_booking_client` 讀員工時加 `UPDLOCK`，因為那樣兩邊都要等對方，會 deadlock。

`usp_reschedule_booking` 改派治療師時也先鎖員工再讀離職日（50205），所以同時改派也不會漏擋。

## `usp_set_employee_password`（512xx）

| 代碼 | 訊息 | 觸發條件 | 檢查位置 |
|---|---|---|---|
| 51201 | 操作者不存在、已離職，或不是管理員也不是本人 | `@operator` 不存在、`resigned_on` ≤ 今天，或 `position_id` 不是 1 且不等於 `@employee_id` | transaction 前 |
| 51202 | 密碼雜湊格式不正確 | 同 51004 | transaction 前 |
| 51203 | 員工不存在 | `@employee_id` 不存在（UPDATE 影響 0 列） | transaction 內 |

檢查順序：51201 → 51202 → 51203

管理員可以重設任何員工的密碼；員工只能改自己的。員工自己改密碼時，「舊密碼是否正確」由後端以 bcrypt 比對（SQL Server 沒有 bcrypt），比對通過才呼叫這支 SP；管理員重設不需要舊密碼。已離職的員工也可以被重設（登入時另外擋離職）。只動 `employee` 一列，不需要範圍鎖。

## `usp_settle_daily`（513xx）

| 代碼 | 訊息 | 觸發條件 | 檢查位置 |
|---|---|---|---|
| 51301 | 操作者不存在或是已離職 | `@operator` 不存在，或 `resigned_on` ≤ 今天 | transaction 前 |
| 51302 | 分院不存在 | `@clinic_id` 不存在（已停業的分院可以補結） | transaction 前 |
| 51303 | 不能結算今天以後的帳 | `@settled_on` 為 NULL 或晚於今天 | transaction 前 |
| 51304 | 短少金額不可小於 0 | `@short_amount` 為 NULL 或 < 0 | transaction 前 |
| 51305 | 這一天已經結過帳了 | 這間分院這一天已有結帳紀錄 | transaction 內（`UPDLOCK, HOLDLOCK` 鎖住該分院該日） |

檢查順序：51301 → 51302 → 51303 → 51304 → 51305

系統金額（`expected_amount`）由 SP 從 `vw_revenue_detail` 計算，不由外部傳入。後端：51301 回 403，其他回 409。

## `usp_bind_client_line`（514xx）

| 代碼 | 訊息 | 觸發條件 | 檢查位置 |
|---|---|---|---|
| 51401 | LINE 帳號格式不正確 | `@line_id` 為 NULL，或不是 `U` + 32 個十六進位字元 | transaction 前 |
| 51402 | 電話不可空白 | `@phone` 為 NULL 或去掉空白後是空字串 | transaction 前 |
| 51403 | 姓名不可空白 | `@client_name` 為 NULL 或去掉空白後是空字串 | transaction 前 |
| 51404 | 查無符合的客戶資料，請確認電話與姓名，或洽櫃台 | 營業中的分院找不到電話與姓名都相符的客戶（電話不存在、姓名不符都回這個，避免試出哪些電話是客戶；電話為 NULL 的客戶比對不到） | transaction 內（`UPDLOCK, HOLDLOCK`，經 `uq_client_phone_clinic_visit` 鎖住這支電話） |
| 51405 | 您已綁定過其他 LINE 帳號，請洽櫃台 | 相符的客戶資料中，有一筆已綁定不同的 `line_id`（不覆蓋，整筆擋下） | transaction 內 |
| 51406 | 此 LINE 帳號已被其他使用者綁定，請洽櫃台 | 這個 `line_id` 已綁在電話或姓名不同的客戶上（一個 LINE 帳號只屬於一個人） | transaction 內（`UPDLOCK, HOLDLOCK`，經 `uq_client_line_id_clinic_visit` 鎖住這個 `line_id`） |

檢查順序：51401 → 51402 → 51403 → 51404 → 51405 → 51406

已經綁的是同一個 LINE 不算錯誤（重複送出，或之後多了新分院的資料再綁一次）。後端（`POST /api/liff/bind`）：51401 回 400（`line_id` 由後端驗證 LINE ID token 取得，格式錯是後端的問題；驗證 token 時已檢查過格式，正常不會發生），其他回 409（`backend/app/errors.py`）。

## 操作紀錄（booking_log）

每支寫入 `booking` 的 SP 都要帶 `@operator`，並在同一個 transaction 內寫一筆 `booking_log`（`action`、操作前後狀態、操作者、時間，以及操作完成後的快照 `purchased_id`、`employee_id`、`clinic_id`、`started_at`、`ended_at`）。目前 `usp_create_booking`（create）、`usp_booking_client`（book）、`usp_reschedule_booking` 與 `usp_change_booking_purchase`（update）、`usp_change_status`（cancel / complete / no_show，客戶取消時另寫一筆新時段的 create）、`usp_save_therapy_record`（update，`reason` = `寫治療紀錄`）已實作；之後新增的 SP 也要比照辦理。

`update` 不改變狀態（`from_status` = `to_status`），而 `booking` 只保留新值，所以新值記在這筆 log 的快照欄位，舊值就是同一預約前一筆 log 的快照（查 `vw_booking_log_detail` 後由前端比較相鄰兩筆），不再寫進 `note`。使用者輸入的原因用選填參數 `@reason` 記在 `reason`；`note` 只放系統產生的說明。

## 常見的系統錯誤

沒被 SP 先擋下、由資料表 constraint 擋下時，會收到 SQL Server 內建錯誤，後端需另外處理：

| 代碼 | 意義 | 常見原因 |
|---|---|---|
| 515 | 欄位不可為 NULL | 參數傳 NULL，寫入 `NOT NULL` 欄位 |
| 547 | 違反 CHECK 或 FOREIGN KEY constraint | 錯誤訊息內含 constraint 名稱，例如 `ck_booking_status_purchased` |
| 1205 | Deadlock，交易被選為犧牲者 | 可重試整個交易 |
| 2601 | 違反唯一索引 | 繞過 SP 寫入重複的值，例如 `uq_client_phone_clinic_visit`、`uq_client_line_id_clinic_visit` |
