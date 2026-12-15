/* 建立 API 用的資料庫帳號（login → user → role → GRANT）。可重複執行。

   帳號（login 名稱帶專案前綴：login 是整台伺服器共用，本機其他專案已有 app_api）：
     login booking_app_api    → user app_api    → role role_app     員工後台（管理員 + 員工）。管理員限定的操作由後端與 SP（檢查 @operator 的職位）擋，不另開帳號。
     login booking_client_api → user client_api → role role_client  客戶（LINE LIFF，backend/app/routers/liff.py）。只授權 LIFF 用到的 vw_client_line_profile、vw_client_booking_check、usp_bind_client_line；dbo.client 有 RLS（db/repeatable/rls/rls_client.sql）。
   後端連線字串的 UID 填 login 名稱，不是 user 名稱：DB_CONNECTION_STRING 用 booking_app_api，CLIENT_DB_CONNECTION_STRING 用 booking_client_api。

   執行（需要能建立 login 的帳號，例如本機 sysadmin、RDS 的 master user）：
     sqlcmd：sqlcmd -S localhost -I -f 65001 -b -C -i db/security/setup_logins.sql -v APP_API_PASSWORD="..." CLIENT_API_PASSWORD="..."
             或先設環境變數 $env:APP_API_PASSWORD、$env:CLIENT_API_PASSWORD（sqlcmd 會自動代入），指令就不用帶 -v。
     SSMS：  「查詢」→「SQLCMD 模式」（開啟後下方 :setvar 那兩行會變灰底），把那兩行取消註解、填入密碼後執行；
             執行完關掉分頁、不要存檔。存檔前確認 git diff 看不到密碼。
   - 密碼不進 git。兩個變數都要給：sqlcmd 先代入變數再執行，少一個整批失敗（即使 login 已存在）。
   - 密碼規則（CHECK_POLICY = ON）：至少 8 字元，大寫、小寫、數字、符號至少三種；不要含 ' ; { } $（分別會破壞 SQL 字串、ODBC 連線字串、PowerShell 與 sqlcmd 變數）。
   - 上 AWS 時密碼放 SSM Parameter Store。
   - login 已存在時不會改密碼；要換密碼用 ALTER LOGIN <名稱> WITH PASSWORD = N'...'。
   - 不放在 db/migration：要傳密碼、又會動到 master，deploy.ps1 不執行這支，要手動跑。
   - 新增 view / function / SP 後，要把後端直接用到的物件加進第 5 節的 GRANT，再執行一次。
   - 資料庫從備份還原到別台伺服器（例如 RDS）後，也要再執行一次：第 2 節會把 user 重新對應到新的 login。 */

/* ---------- 0. 密碼（只在 SSMS 執行時取消註解、填入；不要存檔）---------- */
-- :setvar APP_API_PASSWORD    <booking_app_api 的密碼>
-- :setvar CLIENT_API_PASSWORD <booking_client_api 的密碼>

/* ---------- 1. Login（伺服器層級，建在 master）---------- */
USE master;
GO

-- sys.server_principals：伺服器層級的帳號清單（login 都在這裡）
IF NOT EXISTS (SELECT 1 FROM sys.server_principals WHERE name = N'booking_app_api')
BEGIN
    CREATE LOGIN booking_app_api
    WITH PASSWORD         = N'$(APP_API_PASSWORD)',
         DEFAULT_DATABASE = booking_sys,
         CHECK_POLICY     = ON,     -- 套用密碼複雜度規則
         CHECK_EXPIRATION = OFF;    -- 程式用的帳號：密碼不會到期
END;

IF NOT EXISTS (SELECT 1 FROM sys.server_principals WHERE name = N'booking_client_api')
BEGIN
    CREATE LOGIN booking_client_api
    WITH PASSWORD         = N'$(CLIENT_API_PASSWORD)',
         DEFAULT_DATABASE = booking_sys,
         CHECK_POLICY     = ON,
         CHECK_EXPIRATION = OFF;
END;
GO

/* ---------- 2～5 都在 booking_sys 裡 ---------- */
USE booking_sys;
GO

/* ---------- 2. User（對應到 Login）---------- */
-- sys.database_principals：資料庫層級的清單，user 與 role 都在這裡；type S = SQL 驗證的 user、R = role。
-- 已存在就重新對應：從備份還原到別台伺服器後，user 記的 SID 與新 login 不同（孤兒 user），連得上伺服器卻進不了資料庫。
IF NOT EXISTS (SELECT 1 FROM sys.database_principals WHERE name = N'app_api' AND type = 'S')
    CREATE USER app_api FOR LOGIN booking_app_api;
ELSE
    ALTER USER app_api WITH LOGIN = booking_app_api;

IF NOT EXISTS (SELECT 1 FROM sys.database_principals WHERE name = N'client_api' AND type = 'S')
    CREATE USER client_api FOR LOGIN booking_client_api;
ELSE
    ALTER USER client_api WITH LOGIN = booking_client_api;

/* ---------- 3. Role ---------- */
IF NOT EXISTS (SELECT 1 FROM sys.database_principals WHERE name = N'role_app' AND type = 'R')
    CREATE ROLE role_app;

IF NOT EXISTS (SELECT 1 FROM sys.database_principals WHERE name = N'role_client' AND type = 'R')
    CREATE ROLE role_client;

/* ---------- 4. 把 User 加進 Role ---------- */
IF IS_ROLEMEMBER(N'role_app', N'app_api') = 0
    ALTER ROLE role_app ADD MEMBER app_api;

IF IS_ROLEMEMBER(N'role_client', N'client_api') = 0
    ALTER ROLE role_client ADD MEMBER client_api;
GO

/* ---------- 5. 權限只給 Role ---------- */
-- 不 GRANT 任何表格：看不到 employee.password_hash，也無法繞過 SP 直接寫 booking。
-- view / function / SP 的擁有者都是 dbo，靠 ownership chaining 讀寫底下的表。
-- 只授權後端直接用到的物件；fn_get_used_session_count 只在 view 與 SP 裡面用，不需要授權。

-- 讀取：view 與 inline TVF 用 SELECT
GRANT SELECT ON OBJECT::dbo.vw_booking_detail              TO role_app;
GRANT SELECT ON OBJECT::dbo.vw_booking_log_detail          TO role_app;
GRANT SELECT ON OBJECT::dbo.vw_client_details              TO role_app;
GRANT SELECT ON OBJECT::dbo.vw_client_purchased            TO role_app;
GRANT SELECT ON OBJECT::dbo.vw_daily_settlement_details    TO role_app;
GRANT SELECT ON OBJECT::dbo.vw_clinic_details              TO role_app;
GRANT SELECT ON OBJECT::dbo.vw_employee_details            TO role_app;
GRANT SELECT ON OBJECT::dbo.vw_employee_performance_detail TO role_app;
GRANT SELECT ON OBJECT::dbo.vw_position_details            TO role_app;
GRANT SELECT ON OBJECT::dbo.vw_revenue_detail              TO role_app;
GRANT SELECT ON OBJECT::dbo.vw_therapy_list_details        TO role_app;
GRANT SELECT ON OBJECT::dbo.fn_rebuy_rate                  TO role_app;

-- 寫入（與登入）：SP 用 EXECUTE
GRANT EXECUTE ON OBJECT::dbo.usp_add_client              TO role_app;
GRANT EXECUTE ON OBJECT::dbo.usp_add_employee            TO role_app;
GRANT EXECUTE ON OBJECT::dbo.usp_booking_client          TO role_app;
GRANT EXECUTE ON OBJECT::dbo.usp_change_booking_purchase TO role_app;
GRANT EXECUTE ON OBJECT::dbo.usp_change_status           TO role_app;
GRANT EXECUTE ON OBJECT::dbo.usp_create_booking          TO role_app;
GRANT EXECUTE ON OBJECT::dbo.usp_get_employee_login      TO role_app;
GRANT EXECUTE ON OBJECT::dbo.usp_purchase_course         TO role_app;
GRANT EXECUTE ON OBJECT::dbo.usp_refund                  TO role_app;
GRANT EXECUTE ON OBJECT::dbo.usp_reschedule_booking      TO role_app;
GRANT EXECUTE ON OBJECT::dbo.usp_save_therapy_record     TO role_app;
GRANT EXECUTE ON OBJECT::dbo.usp_set_employee_password   TO role_app;
GRANT EXECUTE ON OBJECT::dbo.usp_settle_daily            TO role_app;
GRANT EXECUTE ON OBJECT::dbo.usp_update_client           TO role_app;
GRANT EXECUTE ON OBJECT::dbo.usp_update_employee         TO role_app;

-- role_client：客戶（LINE LIFF）。dbo.client 有 RLS，client_api 只看得到 SESSION_CONTEXT(N'line_id') 那位客戶的列；
-- 後端驗證 LINE ID token 後，在同一個 batch 先 sp_set_session_context 再查詢，並照樣加 WHERE line_id = ?（backend/app/db.py 的 client_run）。
-- 給 role_client 的 view 都要 INNER JOIN client（或直接 FROM client），RLS 才會連帶濾掉別人的資料。
GRANT SELECT  ON OBJECT::dbo.vw_client_line_profile      TO role_client;   -- GET  /api/liff/me
GRANT SELECT  ON OBJECT::dbo.vw_client_booking_check     TO role_client;   -- GET  /api/liff/bookings
GRANT EXECUTE ON OBJECT::dbo.usp_bind_client_line        TO role_client;   -- POST /api/liff/bind

-- 不可直接給 vw_booking_detail：含所有客戶的預約、therapy_record、commission_rate。
GO
