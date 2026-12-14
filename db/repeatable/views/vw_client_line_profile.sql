USE booking_sys;
GO

-- 客戶（LINE LIFF）查自己的基本資料：這個 LINE 綁了哪些客戶資料（本人在各分院各一筆），一筆客戶資料一列。
--   LIFF 的 GET /api/liff/me 用：沒有任何一列 = 還沒綁定，顯示綁定畫面。
--   只授權給 role_client；欄位只有畫面用到的姓名與所屬分院，不含電話、email、生日等個資。
--   FROM dbo.client：client_api 經 RLS（rls_client.sql）只看得到自己的列。後端仍一律以 WHERE line_id = ? 篩選。
--   沒綁定 LINE 的客戶（line_id 為 NULL）不列出。
CREATE OR ALTER VIEW dbo.vw_client_line_profile
AS
SELECT
	c.line_id,		-- 後端一律以 WHERE line_id = ? 篩選（LIFF 只知道 line_id）
	c.client_id,
	c.client_name,
	c.clinic_visit,	-- 客戶的所屬分院
	cc.clinic_name
FROM dbo.client AS c
JOIN dbo.clinic AS cc ON cc.clinic_id = c.clinic_visit
WHERE c.line_id IS NOT NULL;
GO
