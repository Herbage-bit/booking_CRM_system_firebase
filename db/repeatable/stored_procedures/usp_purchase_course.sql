USE booking_sys;
GO

/*	購買療程。
	@purchased_at：購買時間，NULL = 現在。可以補登過去的購買，但：
	1. 不能晚於現在
	2. 補登到今天以前的日子時，那一天客戶所屬分院不能已經結帳（每日結帳的系統金額是結帳當下的快照，
	   補登進去會對不上）。今天的購買維持原本的規則：結帳後當天又有購買，已結的紀錄不變。
*/
CREATE OR ALTER PROCEDURE dbo.usp_purchase_course
	@client_id INT,
	@purchased_list_id INT,
	@operator INT,
	@purchased_id BIGINT = NULL OUTPUT,
	@purchased_at DATETIME2(3) = NULL
AS
BEGIN
	SET NOCOUNT ON;
	SET XACT_ABORT ON;

	DECLARE
		@now DATETIME2(3) = SYSDATETIME(),
		@clinic_visit INT;

	IF NOT EXISTS (SELECT 1 FROM dbo.employee WHERE employee_id = @operator AND (resigned_on IS NULL OR resigned_on > CAST(@now AS DATE))) 
		THROW 50701, N'操作者不存在或是已離職',1;

	SET @purchased_at = COALESCE(@purchased_at, @now);
	IF @purchased_at > @now
		THROW 50705, N'購買時間不能晚於現在',1;

	IF NOT EXISTS (SELECT 1 FROM dbo.therapy_list WHERE list_id = @purchased_list_id)
		THROW 50702, N'無此療程',1;
	IF EXISTS (SELECT 1 FROM dbo.therapy_list WHERE list_id =@purchased_list_id AND retired_on IS NOT NULL)
		THROW 50704, N'此療程已停售',1;

	---檢查客戶存不存在（所屬分院不能改，所以讀完就放）---
	SELECT @clinic_visit = clinic_visit FROM dbo.client WHERE client_id = @client_id;
	IF @clinic_visit IS NULL
		THROW 50703, N'客戶不存在',1;
	
	BEGIN TRY
		BEGIN TRAN
			--- 補登到已結帳的日子：與 usp_settle_daily 鎖同一個 (分院, 日期) 範圍，
			--- 結帳先完成就擋下；購買先寫入，結帳會等購買完成後把它算進去
			IF CAST(@purchased_at AS DATE) < CAST(@now AS DATE)
			   AND EXISTS (
					SELECT 1
					FROM dbo.daily_settlement WITH (UPDLOCK, HOLDLOCK)
					WHERE clinic_id = @clinic_visit AND settled_on = CAST(@purchased_at AS DATE)
				)
				THROW 50706, N'這一天已經結帳，不能補登購買',1;

			INSERT dbo.client_purchased (client_id,purchased_list_id,purchased_operator,purchased_at)
			VALUES (@client_id,@purchased_list_id,@operator,@purchased_at)
			SET @purchased_id = SCOPE_IDENTITY();

		COMMIT;
	END TRY
	BEGIN CATCH
		IF @@TRANCOUNT > 0 ROLLBACK;
		THROW;
	END CATCH

END;
GO
