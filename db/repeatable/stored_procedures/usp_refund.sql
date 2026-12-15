USE booking_sys;
GO

/*	refund時要先檢查
	1. 是否真有這筆訂單
	2. 現在的booking裡面是否有用這筆資料booked中的預約(要先取消才能退費)
	3. 操作者檢查
	4. 是否退費過
	5. 是否已有完課（退費一律全額退，所以上過課的不能退）
	@refund_at：退費時間，NULL = 現在。可以補登過去的退費，但不能晚於現在、不能早於購買時間；
	補登到今天以前的日子時，那一天客戶所屬分院不能已經結帳（規則與 usp_purchase_course 的 50706 相同）。
*/
CREATE OR ALTER PROCEDURE dbo.usp_refund
	@purchased_id BIGINT,
	@operator INT, -- 退費操作人員 --
	@refund_reason NVARCHAR(100),
	@refund_at DATETIME2(3) = NULL
AS
BEGIN
	SET NOCOUNT ON;
	SET XACT_ABORT ON;

	DECLARE 
		@client_id INT,
		@now DATETIME2(3) = SYSDATETIME(),
		@refunded_at DATETIME2(3),
		@purchased_at DATETIME2(3),
		@clinic_visit INT,
		@session_used INT;
		
	SET @refund_reason = NULLIF(TRIM(@refund_reason),N'');

	--- 操作者檢查 ---
	IF NOT EXISTS (SELECT 1 FROM dbo.employee WHERE employee_id = @operator AND (resigned_on IS NULL OR resigned_on > CAST(@now AS DATE))) 
					THROW 50801, N'操作者不存在或是已離職',1;

	SET @refund_at = COALESCE(@refund_at, @now);
	IF @refund_at > @now
		THROW 50806, N'退費時間不能晚於現在',1;

	--- 購買時間與客戶的所屬分院都不會再改，讀完就放；購買紀錄不存在時兩者都是 NULL，交給 50802 ---
	SELECT @purchased_at = cp.purchased_at, @clinic_visit = c.clinic_visit
	FROM dbo.client_purchased AS cp
	JOIN dbo.client AS c ON c.client_id = cp.client_id
	WHERE cp.purchased_id = @purchased_id;

	IF @refund_at < @purchased_at
		THROW 50807, N'退費時間不能早於購買時間',1;
	
		BEGIN TRY
			BEGIN TRAN
				--- 補登到已結帳的日子：與 usp_settle_daily 鎖同一個 (分院, 日期) 範圍。
				--- 先鎖 daily_settlement 再鎖 client_purchased，與結帳（先鎖結帳、再讀購買）同一個順序
				IF CAST(@refund_at AS DATE) < CAST(@now AS DATE)
				   AND EXISTS (
						SELECT 1
						FROM dbo.daily_settlement WITH (UPDLOCK, HOLDLOCK)
						WHERE clinic_id = @clinic_visit AND settled_on = CAST(@refund_at AS DATE)
					)
					THROW 50808, N'這一天已經結帳，不能補登退費',1;

				SELECT 
					@client_id = cp.client_id,
					@refunded_at = cp.refund_at
				FROM dbo.client_purchased AS cp WITH(UPDLOCK) 
				WHERE cp.purchased_id = @purchased_id;

				IF @client_id IS NULL
					THROW 50802,N'該筆訂單不存在，無法退費',1;
				
				IF @refunded_at IS NOT NULL
					THROW 50803,N'此筆訂單已經退費了',1;

				--- 檢查是否還有未取消的預約 ---
				IF EXISTS 
				(	SELECT 1 
					FROM dbo.booking
					WHERE purchased_id = @purchased_id AND status=N'booked'
							)
				THROW 50804,N'請先取消還存在的預約，再退費',1;

				--- 檢查是否已有完課 ---
				-- 退費一律退全額（vw_revenue_detail 以售價記負數），上過的課照算治療師業績，
				-- 所以只要上過一堂就不能退。
				-- 扣堂規則（booked、completed）只在 fn_get_used_session_count 定義；
				-- 上面已擋掉 booked，所以這裡的 used_count 就是完課堂數（no_show 不扣堂）
				SELECT @session_used = f.used_count
				FROM dbo.fn_get_used_session_count(@purchased_id) AS f;

				IF @session_used > 0
					THROW 50805, N'已有完課紀錄，無法退費',1;

				UPDATE dbo.client_purchased 
				SET refund_at = @refund_at,
					refund_reason = @refund_reason,
					refund_operator = @operator
				WHERE purchased_id = @purchased_id;
			
			COMMIT;
		END TRY
		BEGIN CATCH
			IF @@TRANCOUNT > 0 ROLLBACK;
			THROW;
		END CATCH

END;
GO