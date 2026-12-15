# 自費物理治療預約與客戶管理系統

結訓專題。前端 React/Vite、後端 Python FastAPI、資料庫 SQL Server，Docker 部署到 AWS。整體規劃見 `blueprint_revised.md`。

## 前後端

- 規劃、API 清單、畫面設計與改動紀錄：`system_layout.md`。改了前後端就更新它的第 6 節（步驟狀態）與第 8 節（改動紀錄）；API 有增減就更新 4-4。
- `backend/`：FastAPI + pyodbc，不用 ORM。讀取只查 view / function，寫入只呼叫 SP（`app/db.py` 的 `run`、`call_procedure`），參數一律用 `?` 綁定。SP 的錯誤代碼對應 HTTP 狀態在 `app/errors.py`。
- `frontend/`：React + Vite + TypeScript + Ant Design。API 呼叫集中在 `src/api/`；時間一律送本地時間、不帶時區（`src/lib/dayjs.ts` 的 `toApi`）。網址一律經過 `src/api/client.ts` 的 `API_BASE_URL`（打包時的 `VITE_API_BASE_URL`，留白 = 同源 `/api`），不要寫死 `/api`：部署版 `Herbage-bit/booking_CRM_system_firebase` 以 `git merge` 帶進這裡的功能，前端與 API 不同網域。客戶（LINE LIFF）是第二個入口 `liff.html` + `src/liff/`，與員工後台分開打包、不共用登入（不 import `AuthProvider`、員工的 `api()`），呼叫集中在 `src/liff/api.ts`。
- 目前操作者：從登入取得的 JWT（`Authorization: Bearer`）讀（`app/deps.py`）；除了 `/auth/login`、`/health`，所有 API（包括讀取）都要登入。`AUTH_MODE=dev` 時，沒帶 token 的請求另外接受 header `X-Dev-Employee-Id`（給 pytest 與 curl，前端不用），正式環境不可設為 dev。例外：客戶的 `/api/liff/...`（`routers/liff.py`）用 LINE 的 ID token（`app/line_auth.py`，`LINE_CHANNEL_ID`），資料庫以 `db.client_run` / `db.client_call_procedure` 連 `booking_client_api`（RLS），查詢仍一律加 `WHERE line_id = ?`。密碼只在後端以 bcrypt 處理（`app/auth.py`），資料庫只存 hash。Google 登入（`app/google_auth.py`）以員工 email 當白名單，`GOOGLE_CLIENT_ID` 留白時不啟用。seed 員工的開發用密碼寫在 `db/seed/seed_mock_data.sql` 開頭。
- Docker：只有後端包成 image（`backend/Dockerfile`，本機用根目錄的 `docker-compose.yml`，說明在 `system_layout.md` 4-5）；前端放 S3 + CloudFront、資料庫不進容器。另一種部署（`system_layout.md` 4-6）：前端放 Firebase Hosting（`frontend/firebase.json`，CI 在 push main 後自動部署），API 走 Cloudflare Tunnel，前端以打包時的 `VITE_API_BASE_URL` 跨網域呼叫。執行期套件加在 `backend/requirements.txt`（image 只裝這份），測試與開發用的加在 `requirements-dev.txt`。設定一律以環境變數帶入，不進 image。
- **這個 repo 是原專案 `Herbage-bit/booking_CRM_system`（本機 `D:\personal_project\tibame_finalProject`，走 AWS）的部署版。** 功能一律在原專案開發，再以 `git fetch upstream` + `git merge upstream/main` 帶進來；這個 repo 只改部署相關的檔案（`.github/workflows/ci.yml`、`frontend/firebase.json`、`docker-compose.yml` 的 tunnel、`firebase_cloudflare_githubCICD.md`、文件裡 Firebase / Tunnel 的段落），Firebase / Tunnel 的改動不回推原專案。在這裡改原專案也有的程式碼，下次 merge 就會衝突。
- 改完要跑：`backend` 的 pytest、`frontend` 的 `npx tsc -b` 與 `npx oxlint`。

## 資料庫

- 資料庫 `booking_sys`，物件一律放 `dbo`。
- 結構總覽：`db/schema.md`（表格、ER 圖、booking 狀態、業務規則、索引）。動 schema 前先讀它。
- SP 錯誤代碼：`db/error_codes.md`。

### 檔案

- `db/migration/V###_<說明>.sql`：表格、欄位、constraint、索引的變更，依版號順序執行。已套用的 migration 不要改，要調整就新增下一版。
- `db/repeatable/stored_procedures/usp_*.sql`、`db/repeatable/views/vw_*.sql`、`db/repeatable/functions/fn_*.sql`：用 `CREATE OR ALTER`，可重複執行。migration 動到它們引用的欄位時，要記得重建。部署順序：functions → views → stored_procedures → rls（view 會引用 function）。`db/deploy.ps1` 依這個順序執行（本機與 CI 共用；資料庫已存在時只跑 `-Migrations` 指定的 migration），view 依檔名排序，新增 view 若引用檔名排在後面的 view 要調整腳本。
- function 一律用 inline table-valued function，不加 `WITH SCHEMABINDING`；只放 SP 與報表共用的規則。只是篩選條件的查詢用 view，由後端組 WHERE。
- `db/repeatable/rls/rls_*.sql`：Row-Level Security（述詞函式 + security policy）。例外：述詞函式一定要 `WITH SCHEMABINDING`，被原則使用時不能 ALTER，所以每個檔案先 DROP 原則、改函式、再建原則。原則存在時，被述詞用到的欄位不能 ALTER（例如 `client.line_id`）、表格不能 DROP，migration 要動時先 `DROP SECURITY POLICY`，跑完 `deploy.ps1` 會重建。目前只有 `dbo.client` 掛原則，只限制 `client_api`：給 `role_client` 的 view 都要 **INNER JOIN `client`**（別人的 client 列被濾掉，預約才會跟著消失）；`client_api` 呼叫、需要看整張 `client` 的 SP 要加 `WITH EXECUTE AS OWNER`。
- `db/security/setup_logins.sql`：API 用的資料庫帳號（login `booking_app_api` → user `app_api` → role `role_app`：員工後台；login `booking_client_api` → user `client_api` → role `role_client`：LINE LIFF，尚未授權）。login 是整台伺服器共用，名稱帶專案前綴；連線字串的 `UID` 填 login 名稱。密碼以 sqlcmd 變數傳入、不進 git，`deploy.ps1` 不執行，要手動跑。只 GRANT 後端直接用到的 view / function（`SELECT`）與 SP（`EXECUTE`），不 GRANT 表格。**新增或刪除後端直接用到的 view / function / SP 時，要同步改它的 GRANT 清單**。資料庫從備份還原到別台伺服器後要再跑一次（重新對應孤兒 user）。
- `db/seed/seed_mock_data.sql`：開發用 mock data，只能在空資料庫執行；`db/seed/reset_mock_data.sql` 清空資料（只限本機）。schema 或 SP 參數改了，要確認 seed 還跑得過。
- 用 sqlcmd 執行一律加 `-I -f 65001`：`-I` 讓 `QUOTED_IDENTIFIER` 為 ON（`client` 有 filtered index，寫入時必須 ON，建立 view / SP 時也會記住這個設定）；`-f 65001` 以 UTF-8 讀檔，否則中文註解會被當成 cp950 讀錯。

### 改 schema 時

1. 新增 migration，並寫成可重複執行：用 `IF NOT EXISTS` / `COL_LENGTH` / `OBJECT_ID` 先檢查（V001 是例外，會 DROP 重建）。
2. 新增欄位和引用它的 constraint 要分在不同的 `GO` 批次。
3. 加 constraint 前，先回填舊資料，讓舊資料符合新規則。
4. 新的表格與欄位要寫 `MS_Description`；已存在就 update，否則 add（參考 V004 的寫法）。
5. 新增欄位時，判斷要不要加進對應的基本資料 view（`vw_*_details`）。view 欄位逐一列出、不用 `SELECT *`；敏感欄位（例如 `password_hash`、`line_id`）不放。
6. 同步更新文件（**表格、欄位、constraint、view、SP、function 有任何變動都要做**，不能只改 SQL）：
   - `db/schema.md`
   - `blueprint_revised.md` 的「4. 資料庫設計」：ER 圖欄位與型態、設計說明、view / function / SP 清單
   - 有新的錯誤代碼就更新 `db/error_codes.md`

### 命名

- 表格、欄位用 snake_case 單數名詞；主鍵為 `<表格>_id`，`INT IDENTITY`，資料量大的表格（交易、預約、紀錄）用 `BIGINT`。
- 日期用 `_on`（`DATE`），時間點用 `_at`（`DATETIME2(3)`）；預約的起訖時間用 `DATETIME2(0)`。
- constraint 與索引的前綴：`pk_<表格>`、`fk_<表格>_<參照表>`、`uq_<表格>_<欄位>`、`ck_<表格>_<規則>`、`df_<表格>_<欄位>`、`ix_<表格>_<欄位>`。V001 有幾個 constraint 沒帶表格名（例如 `ck_status`），新的一律要帶。
- 字串一律 `NVARCHAR`，字串常值加 `N` 前綴。列舉值用 `NVARCHAR` 搭配 `CHECK (... IN (...))`。
- 停業、離職、停售、退費用可為 NULL 的日期欄位表示，不加旗標、不刪資料。
- `position_id`：1 = 管理員、2 = 員工、3 = 客戶，SP 可直接使用這三個編號。

### Stored procedure

- 寫入 `booking` 只能透過 SP，且要在同一個 transaction 內寫一筆 `booking_log`。SP 參數要帶 `@operator`。
- 開頭 `SET NOCOUNT ON; SET XACT_ABORT ON;`。不需查表或不需鎖的檢查放在 transaction 前；需要鎖的放在 `BEGIN TRY / BEGIN TRAN` 內，`CATCH` 裡先 `ROLLBACK` 再 `THROW`。
- 錯誤用 `THROW <代碼>, N'<訊息>', 1`，每支 SP 從 `db/error_codes.md` 分配一個 100 碼的區段；代碼不可重複使用。
- 同時鎖多張表時，順序一律 `employee` → `booking` → `client_purchased` → `client`，避免 deadlock；`daily_settlement` 排在 `client_purchased` 之前。只讀、不加鎖提示的讀取（S 鎖，讀完就放）不算。
- 不刪除 booking，一個時段只有一列：員工取消（包括撤掉沒人預約的空時段）改成 `canceled`；客戶取消把同一列改回 `pending`（清掉 `purchased_id`、`booked_at`），取消紀錄只在 `booking_log`（那筆 log 的 `purchased_id` 記被取消的購買紀錄）。
