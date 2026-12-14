USE booking_sys;
GO

/* 客戶（LINE LIFF）的 Row-Level Security：client_api 只看得到自己的 client 列。

   運作方式
   - 原則 pol_client_line 掛在 dbo.client，以 line_id 為輸入呼叫 fn_rls_client。
   - 只限制 client_api（客戶端共用的資料庫帳號）；app_api（員工後台）、dbo（部署、seed、EXECUTE AS OWNER 的 SP）全部放行。
   - 客戶是誰由後端告訴資料庫：驗證 LINE ID token 後，在「同一個 batch」先執行
       EXEC sp_set_session_context @key = N'line_id', @value = ?;
     再查詢。沒設定時 SESSION_CONTEXT 是 NULL，比對不成立，一列都看不到。
     不用 @read_only = 1：Linux 的連線池取回連線時不會重置，上一位客戶的值還在，唯讀就改不掉（15664）；
     每個 batch 開頭都覆蓋，就不會沿用上一位的值（backend/app/db.py 的 run_client）。
   - 只過濾 client。booking 沒有直接過濾：客戶端的 view 以 INNER JOIN client 取得 line_id，
     別人的 client 列被濾掉後，別人的預約也對不上而消失。之後給 role_client 的 view 都要 INNER JOIN client，
     LEFT JOIN 或不 join client 會看到所有人的資料。
   - SP 裡讀 client 一樣會被過濾（ownership chaining 只跳過權限檢查，USER_NAME() 仍是呼叫者）。
     client_api 呼叫、需要看整張表的 SP（usp_bind_client_line）要加 WITH EXECUTE AS OWNER。
   - 只有 FILTER，沒有 BLOCK：client_api 不能直接寫表格，寫入只經過 SP。
   - FK、唯一索引的檢查不受 RLS 影響。

   為什麼不放在 repeatable/functions
   - 述詞函式一定要 WITH SCHEMABINDING（專案的 function 原則上不加，這是例外）。
   - 函式被原則使用時不能 ALTER，所以每次都先刪原則、改函式、再建原則；放在同一個檔案。
   - deploy.ps1 在 stored_procedures 之後執行這個資料夾。
   - 原則存在時，dbo.client.line_id 不能 ALTER、dbo.client 不能 DROP；migration 要動它們時，先執行
       DROP SECURITY POLICY dbo.pol_client_line;
     migration 跑完再由 deploy.ps1 重建。 */

IF OBJECT_ID(N'dbo.pol_client_line', N'SP') IS NOT NULL
	DROP SECURITY POLICY dbo.pol_client_line;
GO

CREATE OR ALTER FUNCTION dbo.fn_rls_client(@line_id NVARCHAR(50))
RETURNS TABLE
WITH SCHEMABINDING
AS
RETURN
	SELECT 1 AS is_visible
	WHERE USER_NAME() <> N'client_api'
	   OR @line_id = CAST(SESSION_CONTEXT(N'line_id') AS NVARCHAR(50));
GO

CREATE SECURITY POLICY dbo.pol_client_line
ADD FILTER PREDICATE dbo.fn_rls_client(line_id) ON dbo.client
WITH (STATE = ON);
GO
