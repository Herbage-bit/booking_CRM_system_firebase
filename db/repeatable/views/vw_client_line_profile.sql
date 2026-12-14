USE booking_sys;
GO

-- 客戶（LINE LIFF）開頁面時判斷是否已綁定：已綁 LINE 的客戶資料，一筆 client 一列（本人在各分院各有一筆，綁同一個 LINE）。
--   只授權給 role_client；只放姓名與分院，不含電話、email、生日等個資（LIFF 畫面用不到）。
--   client_api 經 RLS（rls_client.sql）只看得到自己的 client 列；後端仍一律以 WHERE line_id = ? 篩選。
--   查不到任何列 = 還沒綁定，前端顯示綁定畫面。
CREATE OR ALTER VIEW dbo.vw_client_line_profile
AS
SELECT
	c.line_id,		-- 後端一律以 WHERE line_id = ? 篩選（LIFF 只知道 line_id）
	c.client_name,
	c.clinic_visit AS clinic_id,
	cc.clinic_name
FROM dbo.client AS c
JOIN dbo.clinic AS cc ON cc.clinic_id = c.clinic_visit
WHERE c.line_id IS NOT NULL;
GO
