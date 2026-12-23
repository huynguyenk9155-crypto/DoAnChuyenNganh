-- =====================================================================================
-- DATABASE MIGRATION SCRIPT: DECISION SUPPORT PERSISTENCE
-- File: migrations/phase_2_1_decision_support_persistence.sql
-- Giai đoạn: 2.4.9 — Tuần Tự Hóa Các Phiên Migration Bằng Application Lock (SQL Server 2008 R2+)
-- Tác giả: AI Agent Project — Architecture & Persistence Team
-- Ngày cập nhật: 30/10/2026 (sp_getapplock độc quyền theo transaction, tuần tự hóa phiên chạy migration song song)
-- 
-- TƯƠNG THÍCH MÔI TRƯỜNG:
-- - SQL Server 2008 R2, 2012, 2014, 2016, 2019, 2022, Azure SQL Database
-- - Không dùng THROW (chỉ dùng RAISERROR với severity chuẩn hóa 11-18)
-- - Không dùng lệnh 'GO' batch separator (100% thực thi an toàn qua pyodbc)
-- - SET XACT_ABORT ON bảo đảm tự động hủy giao tác khi gặp lỗi run-time
-- - Toàn bộ DDL phụ thuộc cột mới và truy vấn tiền kiểm tra được bao đóng bằng sp_executesql
-- - Lấy baseline trong Transaction có khóa bảng TABLOCKX để ngăn lệch do ghi đồng thời
-- - Tiền kiểm tra (PREFLIGHT) 100% Read-Only, kiểm tra dữ liệu hiện có nếu cột đã tồn tại
-- - Hậu kiểm (APPLY) đa tình huống, phân biệt chạy lần đầu vs chạy lại lũy đẳng
--
-- HƯỚNG DẪN THỰC THI:
-- 1. Chạy trong SQL Server Management Studio (SSMS):
--    - Mặc định biến @Mode = N'PREFLIGHT' bên dưới. Nhấn F5 để kiểm tra tính toàn vẹn (DRY-RUN).
--      Tuyệt đối KHÔNG có bất kỳ thay đổi nào được ghi vào CSDL.
--    - Sau khi kiểm tra đạt 100%, đổi biến @Mode = N'APPLY' và nhấn F5 để áp dụng migration.
--
-- 2. Chạy trong Python qua thư viện pyodbc:
--    - Đọc tệp tin SQL:
--        with open('migrations/phase_2_1_decision_support_persistence.sql', 'r', encoding='utf-8') as f:
--            sql_content = f.read()
--    - Chế độ kiểm tra (PREFLIGHT):
--        cursor.execute(sql_content)
--    - Chế độ áp dụng thực tế (APPLY):
--        sql_apply = sql_content.replace("DECLARE @Mode NVARCHAR(20) = N'PREFLIGHT';", "DECLARE @Mode NVARCHAR(20) = N'APPLY';")
--        cursor.execute(sql_apply)
-- =====================================================================================

SET NOCOUNT ON;
SET XACT_ABORT ON;

-- =====================================================================================
-- CẤU HÌNH CHẾ ĐỘ THỰC THI (MODE CONFIGURATION)
-- Giá trị hợp lệ: N'PREFLIGHT' (hoặc N'DRY-RUN') / N'APPLY'
-- =====================================================================================
DECLARE @Mode NVARCHAR(20) = N'PREFLIGHT';

BEGIN TRY
    -- ---------------------------------------------------------------------------------
    -- 0. XÁC THỰC THAM SỐ CHẾ ĐỘ
    -- ---------------------------------------------------------------------------------
    SET @Mode = UPPER(LTRIM(RTRIM(@Mode)));
    IF @Mode NOT IN (N'PREFLIGHT', N'DRY-RUN', N'APPLY')
    BEGIN
        RAISERROR(N'ABORT: Tham số @Mode không hợp lệ. Chỉ chấp nhận N''PREFLIGHT'', N''DRY-RUN'', hoặc N''APPLY''.', 16, 1);
    END;

    PRINT N'================================================================================';
    PRINT N' KÍCH HOẠT MIGRATION DECISION SUPPORT PERSISTENCE (GIAI ĐOẠN 2.4.9 AUDITED)';
    PRINT N' CHẾ ĐỘ THỰC THI HIỆN TẠI: [' + @Mode + N']';
    PRINT N'================================================================================';

    -- ---------------------------------------------------------------------------------
    -- 1. PRE-FLIGHT VALIDATION: KIỂM TRA BẢNG CƠ SỞ SocialDatasets
    -- ---------------------------------------------------------------------------------
    IF OBJECT_ID(N'[dbo].[SocialDatasets]', N'U') IS NULL
    BEGIN
        RAISERROR(N'ABORT: Bảng cha [dbo].[SocialDatasets] không tồn tại. Yêu cầu tạo baseline schema trước khi thực hiện migration.', 16, 1);
    END;

    IF NOT EXISTS (
        SELECT 1 FROM sys.columns c
        INNER JOIN sys.types t ON c.user_type_id = t.user_type_id
        WHERE c.object_id = OBJECT_ID(N'[dbo].[SocialDatasets]')
          AND c.name = N'DatasetID'
          AND t.name = N'int'
    )
    BEGIN
        RAISERROR(N'ABORT: Cột DatasetID trong [dbo].[SocialDatasets] thiếu hoặc sai kiểu dữ liệu (yêu cầu kiểu INT).', 16, 1);
    END;

    PRINT N'[1/6] Kiểm tra nền tảng SocialDatasets: ĐẠT YÊU CẦU.';

    -- ---------------------------------------------------------------------------------
    -- 2. PRE-FLIGHT VALIDATION: KIỂM TRA BẢNG NỀN TẢNG SocialRecommendations
    -- ---------------------------------------------------------------------------------
    IF OBJECT_ID(N'[dbo].[SocialRecommendations]', N'U') IS NULL
    BEGIN
        RAISERROR(N'ABORT: Bảng [dbo].[SocialRecommendations] không tồn tại. Không thể bổ sung các cột Persistence.', 16, 1);
    END;

    -- 2.1 Kiểm tra RecommendationID là INT IDENTITY
    IF NOT EXISTS (
        SELECT 1 FROM sys.identity_columns ic
        INNER JOIN sys.types t ON ic.user_type_id = t.user_type_id
        WHERE ic.object_id = OBJECT_ID(N'[dbo].[SocialRecommendations]')
          AND ic.name = N'RecommendationID'
          AND t.name = N'int'
    )
    BEGIN
        RAISERROR(N'ABORT: Bảng SocialRecommendations có cột RecommendationID không phải là INT IDENTITY.', 16, 1);
    END;

    -- 2.2 Kiểm tra DatasetID là INT NOT NULL
    IF NOT EXISTS (
        SELECT 1 FROM sys.columns c
        INNER JOIN sys.types t ON c.user_type_id = t.user_type_id
        WHERE c.object_id = OBJECT_ID(N'[dbo].[SocialRecommendations]')
          AND c.name = N'DatasetID'
          AND t.name = N'int'
          AND c.is_nullable = 0
    )
    BEGIN
        RAISERROR(N'ABORT: Bảng SocialRecommendations có DatasetID không phải là INT NOT NULL.', 16, 1);
    END;

    -- 2.3 Kiểm tra chính xác Primary Key: đúng 1 key column RecommendationID tại key_ordinal = 1, không có included columns và không thừa cột khác
    IF NOT EXISTS (
        SELECT 1 FROM sys.key_constraints kc
        INNER JOIN sys.index_columns ic ON kc.parent_object_id = ic.object_id AND kc.unique_index_id = ic.index_id
        INNER JOIN sys.columns c ON ic.object_id = c.object_id AND ic.column_id = c.column_id
        WHERE kc.parent_object_id = OBJECT_ID(N'[dbo].[SocialRecommendations]')
          AND kc.type = 'PK'
          AND ic.key_ordinal = 1
          AND ic.is_included_column = 0
          AND c.name = N'RecommendationID'
          -- Đếm riêng key columns: phải chính xác bằng 1 (key_ordinal > 0 và is_included_column = 0)
          AND (SELECT COUNT(*) FROM sys.index_columns sub_ic 
               WHERE sub_ic.object_id = kc.parent_object_id 
                 AND sub_ic.index_id = kc.unique_index_id 
                 AND sub_ic.key_ordinal > 0 
                 AND sub_ic.is_included_column = 0) = 1
          -- Đếm riêng included columns: PK không được chứa bất kỳ included column nào (is_included_column = 1)
          AND (SELECT COUNT(*) FROM sys.index_columns sub_ic 
               WHERE sub_ic.object_id = kc.parent_object_id 
                 AND sub_ic.index_id = kc.unique_index_id 
                 AND sub_ic.is_included_column = 1) = 0
    )
    BEGIN
        RAISERROR(N'ABORT: Bảng SocialRecommendations thiếu Primary Key hoặc PK sai cấu trúc (yêu cầu duy nhất 1 key column RecommendationID tại key_ordinal=1, không có included columns, không chấp nhận PK hỗn hợp).', 16, 1);
    END;

    -- 2.4 Kiểm tra khóa ngoại hiện hữu SocialRecommendations.DatasetID -> SocialDatasets.DatasetID (ON DELETE CASCADE)
    IF NOT EXISTS (
        SELECT 1 FROM sys.foreign_keys fk
        INNER JOIN sys.foreign_key_columns fkc ON fk.object_id = fkc.constraint_object_id
        INNER JOIN sys.columns pc ON fkc.parent_object_id = pc.object_id AND fkc.parent_column_id = pc.column_id
        INNER JOIN sys.columns rc ON fkc.referenced_object_id = rc.object_id AND fkc.referenced_column_id = rc.column_id
        WHERE fk.parent_object_id = OBJECT_ID(N'[dbo].[SocialRecommendations]')
          AND fk.referenced_object_id = OBJECT_ID(N'[dbo].[SocialDatasets]')
          AND pc.name = N'DatasetID'
          AND rc.name = N'DatasetID'
          AND fk.delete_referential_action = 1 -- CASCADE
    )
    BEGIN
        PRINT N'      CẢNH BÁO: Khóa ngoại SocialRecommendations.DatasetID -> SocialDatasets không tìm thấy cấu hình ON DELETE CASCADE mặc định.';
    END;

    -- 2.5 TIỀN KIỂM TRA DỮ LIỆU HIỆN CÓ TRÊN SocialRecommendations (CHẾ ĐỘ READ-ONLY)
    -- Kiểm tra bất thường migration dở dang nghiêm trọng: DecisionSupportID tồn tại nhưng SocialDecisionSupport chưa có bảng
    IF COL_LENGTH(N'[dbo].[SocialRecommendations]', N'DecisionSupportID') IS NOT NULL 
       AND OBJECT_ID(N'[dbo].[SocialDecisionSupport]', N'U') IS NULL
    BEGIN
        RAISERROR(N'ABORT (Preflight): Phát hiện trạng thái migration dở dang không hợp lệ! Cột SocialRecommendations.DecisionSupportID đã tồn tại nhưng bảng đích SocialDecisionSupport chưa hề được tạo.', 16, 1);
    END;

    -- 2.5.1 Kiểm tra độc lập dữ liệu mồ côi của DecisionSupportID trên SocialRecommendations (không phụ thuộc SourceType)
    IF COL_LENGTH(N'[dbo].[SocialRecommendations]', N'DecisionSupportID') IS NOT NULL 
       AND OBJECT_ID(N'[dbo].[SocialDecisionSupport]', N'U') IS NOT NULL
    BEGIN
        DECLARE @PreflightOrphanDsFkCount INT = 0;
        EXEC sp_executesql N'
            SELECT @cnt = COUNT(*) 
            FROM [dbo].[SocialRecommendations] r
            WHERE r.[DecisionSupportID] IS NOT NULL
              AND NOT EXISTS (SELECT 1 FROM [dbo].[SocialDecisionSupport] s WHERE s.[DecisionSupportID] = r.[DecisionSupportID]);
        ', N'@cnt INT OUTPUT', @cnt = @PreflightOrphanDsFkCount OUTPUT;

        IF @PreflightOrphanDsFkCount > 0
        BEGIN
            RAISERROR(N'ABORT (Preflight): Phát hiện %d bản ghi trong SocialRecommendations có DecisionSupportID mồ côi (không tồn tại trong SocialDecisionSupport)! Không thể tạo khóa ngoại FK_SocialRecommendations_SocialDecisionSupport an toàn.', 16, 1, @PreflightOrphanDsFkCount);
        END;
    END;

    DECLARE @SourceTypeColExistedPreflight BIT = 0;
    IF COL_LENGTH(N'[dbo].[SocialRecommendations]', N'SourceType') IS NOT NULL
        SET @SourceTypeColExistedPreflight = 1;

    DECLARE @RecCountPreflight INT = 0;
    SELECT @RecCountPreflight = COUNT(*) FROM [dbo].[SocialRecommendations];

    IF @SourceTypeColExistedPreflight = 1
    BEGIN
        PRINT N'      [Preflight Data Check] Cột SourceType đã tồn tại. Tiến hành tiền kiểm tra dữ liệu hiện có (Read-Only)...';

        -- Kiểm tra SourceType không được chứa giá trị NULL hoặc ngoài 3 giá trị hợp lệ
        DECLARE @PreflightInvalidSourceCount INT = 0;
        EXEC sp_executesql N'
            SELECT @cnt = COUNT(*) 
            FROM [dbo].[SocialRecommendations] 
            WHERE [SourceType] IS NULL OR [SourceType] NOT IN (N''LegacyUnknown'', N''DecisionSupport'', N''GeminiLegacy'');
        ', N'@cnt INT OUTPUT', @cnt = @PreflightInvalidSourceCount OUTPUT;

        IF @PreflightInvalidSourceCount > 0
        BEGIN
            RAISERROR(N'ABORT (Preflight): Phát hiện %d bản ghi có SourceType NULL hoặc không hợp lệ trong SocialRecommendations!', 16, 1, @PreflightInvalidSourceCount);
        END;

        -- Kiểm tra tính nhất quán của DecisionSupportID nếu cột đã tồn tại
        IF COL_LENGTH(N'[dbo].[SocialRecommendations]', N'DecisionSupportID') IS NOT NULL
        BEGIN
            DECLARE @PreflightOrphanDsCount INT = 0;
            EXEC sp_executesql N'
                SELECT @cnt = COUNT(*) 
                FROM [dbo].[SocialRecommendations] r
                WHERE r.[SourceType] = N''DecisionSupport''
                  AND (r.[DecisionSupportID] IS NULL 
                       OR NOT EXISTS (SELECT 1 FROM [dbo].[SocialDecisionSupport] s WHERE s.[DecisionSupportID] = r.[DecisionSupportID]));
            ', N'@cnt INT OUTPUT', @cnt = @PreflightOrphanDsCount OUTPUT;

            IF @PreflightOrphanDsCount > 0
            BEGIN
                RAISERROR(N'ABORT (Preflight): Phát hiện %d bản ghi DecisionSupport có DecisionSupportID mồ côi hoặc NULL!', 16, 1, @PreflightOrphanDsCount);
            END;

            DECLARE @PreflightInvalidNonDsFk INT = 0;
            EXEC sp_executesql N'
                SELECT @cnt = COUNT(*) 
                FROM [dbo].[SocialRecommendations] 
                WHERE [SourceType] IN (N''LegacyUnknown'', N''GeminiLegacy'')
                  AND [DecisionSupportID] IS NOT NULL;
            ', N'@cnt INT OUTPUT', @cnt = @PreflightInvalidNonDsFk OUTPUT;

            IF @PreflightInvalidNonDsFk > 0
            BEGIN
                RAISERROR(N'ABORT (Preflight): Phát hiện %d bản ghi LegacyUnknown/GeminiLegacy mang DecisionSupportID khác NULL!', 16, 1, @PreflightInvalidNonDsFk);
            END;
        END;

        -- Kiểm tra tính hợp lệ của IsCurrent nếu cột đã tồn tại
        IF COL_LENGTH(N'[dbo].[SocialRecommendations]', N'IsCurrent') IS NOT NULL
        BEGIN
            DECLARE @PreflightInvalidCurrentCount INT = 0;
            EXEC sp_executesql N'
                SELECT @cnt = COUNT(*) 
                FROM [dbo].[SocialRecommendations] 
                WHERE [IsCurrent] IS NULL OR [IsCurrent] NOT IN (0, 1);
            ', N'@cnt INT OUTPUT', @cnt = @PreflightInvalidCurrentCount OUTPUT;

            IF @PreflightInvalidCurrentCount > 0
            BEGIN
                RAISERROR(N'ABORT (Preflight): Phát hiện %d bản ghi có giá trị IsCurrent không hợp lệ trong SocialRecommendations!', 16, 1, @PreflightInvalidCurrentCount);
            END;

            -- Kiểm tra riêng rẽ cho LegacyUnknown:
            -- Phân biệt rõ ràng: IsCurrent = 0 vs IsCurrent IS NULL
            DECLARE @PreflightLegacyZeroCount INT = 0;
            DECLARE @PreflightLegacyNullCount INT = 0;
            EXEC sp_executesql N'
                SELECT 
                    @cntZero = COUNT(CASE WHEN [IsCurrent] = 0 THEN 1 END),
                    @cntNull = COUNT(CASE WHEN [IsCurrent] IS NULL THEN 1 END)
                FROM [dbo].[SocialRecommendations] 
                WHERE [SourceType] = N''LegacyUnknown'';
            ', N'@cntZero INT OUTPUT, @cntNull INT OUTPUT', 
               @cntZero = @PreflightLegacyZeroCount OUTPUT, 
               @cntNull = @PreflightLegacyNullCount OUTPUT;

            IF @PreflightLegacyNullCount > 0 OR @PreflightLegacyZeroCount > 0
            BEGIN
                PRINT N'      [Preflight Data Check - Riêng LegacyUnknown] CẢNH BÁO DỮ LIỆU (Giữ trạng thái CẢNH BÁO, chưa tự ý ABORT):';
                IF @PreflightLegacyNullCount > 0
                    PRINT N'        + Phát hiện ' + CAST(@PreflightLegacyNullCount AS NVARCHAR(10)) + N' bản ghi LegacyUnknown có IsCurrent IS NULL (Chưa được gán cờ hiện hành).';
                IF @PreflightLegacyZeroCount > 0
                    PRINT N'        + Phát hiện ' + CAST(@PreflightLegacyZeroCount AS NVARCHAR(10)) + N' bản ghi LegacyUnknown có IsCurrent = 0 (Đã bị hạ cờ hiện hành / lưu trữ).';
                PRINT N'        -> XÁC NHẬN NGHIỆP VỤ: Migration KHÔNG tự ý quyết định quy tắc áp đặt IsCurrent = 1 cho dữ liệu lịch sử. Yêu cầu DBA/PO xác nhận nghiệp vụ trước khi áp dụng.';
            END
            ELSE
            BEGIN
                PRINT N'      [Preflight Data Check - Riêng LegacyUnknown] 100% bản ghi LegacyUnknown hiện có đều mang IsCurrent = 1 (Nhất quán với giả định baseline).';
            END;
        END;
    END;

    -- 2.6 ĐÁNH GIÁ PHÂN LOẠI SCHEMA PERSISTENCE VÀ KIỂM TRA TƯƠNG THÍCH CẤU TRÚC
    DECLARE @PersistenceColCount INT = 0;
    DECLARE @IncompatibleColList NVARCHAR(1000) = N'';

    -- Kiểm tra chi tiết sự hiện diện, kiểu dữ liệu, độ dài, nullability và default constraints:
    -- 1. Rationale: nvarchar(max) NULL
    IF COL_LENGTH(N'[dbo].[SocialRecommendations]', N'Rationale') IS NOT NULL
    BEGIN
        SET @PersistenceColCount = @PersistenceColCount + 1;
        IF NOT EXISTS (
            SELECT 1 FROM sys.columns c INNER JOIN sys.types t ON c.user_type_id = t.user_type_id
            WHERE c.object_id = OBJECT_ID(N'[dbo].[SocialRecommendations]') AND c.name = N'Rationale'
              AND t.name = N'nvarchar' AND c.max_length = -1
        )
            SET @IncompatibleColList = @IncompatibleColList + N'[Rationale sai kiểu/độ dài (yêu cầu nvarchar(max))] ';
        
        -- Rationale bắt buộc phải là NULLable để tương thích với dữ liệu lịch sử
        IF EXISTS (
            SELECT 1 FROM sys.columns 
            WHERE object_id = OBJECT_ID(N'[dbo].[SocialRecommendations]') AND name = N'Rationale' AND is_nullable = 0
        )
            SET @IncompatibleColList = @IncompatibleColList + N'[Rationale sai nullability (bắt buộc NULL)] ';
    END;

    -- 2. EvidenceJSON: nvarchar(max) NULL
    IF COL_LENGTH(N'[dbo].[SocialRecommendations]', N'EvidenceJSON') IS NOT NULL
    BEGIN
        SET @PersistenceColCount = @PersistenceColCount + 1;
        IF NOT EXISTS (
            SELECT 1 FROM sys.columns c INNER JOIN sys.types t ON c.user_type_id = t.user_type_id
            WHERE c.object_id = OBJECT_ID(N'[dbo].[SocialRecommendations]') AND c.name = N'EvidenceJSON'
              AND t.name = N'nvarchar' AND c.max_length = -1
        )
            SET @IncompatibleColList = @IncompatibleColList + N'[EvidenceJSON sai kiểu/độ dài (yêu cầu nvarchar(max))] ';

        -- EvidenceJSON bắt buộc phải là NULLable
        IF EXISTS (
            SELECT 1 FROM sys.columns 
            WHERE object_id = OBJECT_ID(N'[dbo].[SocialRecommendations]') AND name = N'EvidenceJSON' AND is_nullable = 0
        )
            SET @IncompatibleColList = @IncompatibleColList + N'[EvidenceJSON sai nullability (bắt buộc NULL)] ';
    END;

    -- 3. SourceType: nvarchar(50)
    IF COL_LENGTH(N'[dbo].[SocialRecommendations]', N'SourceType') IS NOT NULL
    BEGIN
        SET @PersistenceColCount = @PersistenceColCount + 1;
        IF NOT EXISTS (
            SELECT 1 FROM sys.columns c INNER JOIN sys.types t ON c.user_type_id = t.user_type_id
            WHERE c.object_id = OBJECT_ID(N'[dbo].[SocialRecommendations]') AND c.name = N'SourceType'
              AND t.name = N'nvarchar' AND c.max_length = 100
        )
            SET @IncompatibleColList = @IncompatibleColList + N'[SourceType sai kiểu/độ dài (yêu cầu nvarchar(50))] ';

        -- Kiểm tra Default Constraint của SourceType nếu đã tồn tại
        DECLARE @SourceTypeColIdAudit INT = COLUMNPROPERTY(OBJECT_ID(N'[dbo].[SocialRecommendations]'), N'SourceType', 'ColumnId');
        DECLARE @SourceTypeDfDef NVARCHAR(MAX) = NULL;
        SELECT @SourceTypeDfDef = UPPER(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(d.definition, N'[', N''), N']', N''), N' ', N''), N'N''', N''''), N'''', N''), N'(', N''), N')', N''))
        FROM sys.default_constraints d
        WHERE d.parent_object_id = OBJECT_ID(N'[dbo].[SocialRecommendations]')
          AND d.parent_column_id = @SourceTypeColIdAudit;

        IF @SourceTypeDfDef IS NULL
        BEGIN
            SET @IncompatibleColList = @IncompatibleColList + N'[SourceType thiếu Default Constraint (yêu cầu DEFAULT N''LegacyUnknown'')] ';
        END
        ELSE IF @SourceTypeDfDef <> N'LEGACYUNKNOWN'
        BEGIN
            SET @IncompatibleColList = @IncompatibleColList + N'[SourceType Default Constraint sai giá trị (yêu cầu DEFAULT LegacyUnknown)] ';
        END;
    END;

    -- 4. DecisionSupportID: int NULL
    IF COL_LENGTH(N'[dbo].[SocialRecommendations]', N'DecisionSupportID') IS NOT NULL
    BEGIN
        SET @PersistenceColCount = @PersistenceColCount + 1;
        IF NOT EXISTS (
            SELECT 1 FROM sys.columns c INNER JOIN sys.types t ON c.user_type_id = t.user_type_id
            WHERE c.object_id = OBJECT_ID(N'[dbo].[SocialRecommendations]') AND c.name = N'DecisionSupportID'
              AND t.name = N'int'
        )
            SET @IncompatibleColList = @IncompatibleColList + N'[DecisionSupportID sai kiểu (yêu cầu INT)] ';

        -- DecisionSupportID bắt buộc phải là NULLable vì bản ghi LegacyUnknown và GeminiLegacy mang NULL
        IF EXISTS (
            SELECT 1 FROM sys.columns 
            WHERE object_id = OBJECT_ID(N'[dbo].[SocialRecommendations]') AND name = N'DecisionSupportID' AND is_nullable = 0
        )
            SET @IncompatibleColList = @IncompatibleColList + N'[DecisionSupportID sai nullability (bắt buộc NULL)] ';
    END;

    -- 5. IsCurrent: bit
    IF COL_LENGTH(N'[dbo].[SocialRecommendations]', N'IsCurrent') IS NOT NULL
    BEGIN
        SET @PersistenceColCount = @PersistenceColCount + 1;
        IF NOT EXISTS (
            SELECT 1 FROM sys.columns c INNER JOIN sys.types t ON c.user_type_id = t.user_type_id
            WHERE c.object_id = OBJECT_ID(N'[dbo].[SocialRecommendations]') AND c.name = N'IsCurrent'
              AND t.name = N'bit'
        )
            SET @IncompatibleColList = @IncompatibleColList + N'[IsCurrent sai kiểu (yêu cầu BIT)] ';

        -- Kiểm tra Default Constraint của IsCurrent nếu đã tồn tại
        DECLARE @IsCurrentColIdAudit INT = COLUMNPROPERTY(OBJECT_ID(N'[dbo].[SocialRecommendations]'), N'IsCurrent', 'ColumnId');
        DECLARE @IsCurrentDfDef NVARCHAR(MAX) = NULL;
        SELECT @IsCurrentDfDef = UPPER(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(d.definition, N'[', N''), N']', N''), N' ', N''), N'(', N''), N')', N''))
        FROM sys.default_constraints d
        WHERE d.parent_object_id = OBJECT_ID(N'[dbo].[SocialRecommendations]')
          AND d.parent_column_id = @IsCurrentColIdAudit;

        IF @IsCurrentDfDef IS NULL
        BEGIN
            SET @IncompatibleColList = @IncompatibleColList + N'[IsCurrent thiếu Default Constraint (yêu cầu DEFAULT 1)] ';
        END
        ELSE IF @IsCurrentDfDef <> N'1'
        BEGIN
            SET @IncompatibleColList = @IncompatibleColList + N'[IsCurrent Default Constraint sai giá trị (yêu cầu DEFAULT 1)] ';
        END;
    END;

    -- Chặn an toàn: Nếu cột đã tồn tại nhưng sai kiểu dữ liệu/nullability/default -> KHÔNG TỰ ĐỘNG BỔ SUNG, BẮT BUỘC ABORT
    IF LEN(@IncompatibleColList) > 0
    BEGIN
        RAISERROR(N'ABORT (Preflight): Phát hiện xung đột schema nghiêm trọng trên các cột Persistence hiện có: %s. Cấu trúc hiện tại không an toàn để tiếp tục migration.', 16, 1, @IncompatibleColList);
    END;

    -- Phân loại trạng thái schema minh bạch theo 3 cấp độ:
    IF @PersistenceColCount = 0
    BEGIN
        PRINT N'      [Preflight Schema Audit] Trạng thái: BASELINE SẠCH (0/5 cột persistence trên SocialRecommendations). Cần bổ sung toàn bộ 5 cột.';
    END
    ELSE IF @PersistenceColCount = 5
    BEGIN
        PRINT N'      [Preflight Schema Audit] Trạng thái: ĐỦ 5 CỘT DANH NGHĨA (5/5 cột). LƯU Ý: Đây chỉ là trạng thái đủ cột, CHƯA ĐỦ ĐIỀU KIỆN để tuyên bố Schema Hoàn Chỉnh (Full Schema Persistence). Cần tiếp tục thẩm định toàn diện các ràng buộc Check Constraint, Khóa ngoại FK, Filtered Unique Index và Covering Index ở các bước tiếp theo.';
    END
    ELSE
    BEGIN
        PRINT N'      [Preflight Schema Audit] CẢNH BÁO: PHÁT HIỆN PARTIAL MIGRATION (' 
            + CAST(@PersistenceColCount AS NVARCHAR(5)) + N'/5 cột persistence hiện có). Đã xác nhận cấu trúc (kiểu dữ liệu, độ dài, nullability, defaults) của các cột hiện có hoàn toàn tương thích, an toàn để bổ sung tiếp các cột còn thiếu.';
    END;

    PRINT N'[2/6] Kiểm tra nền tảng SocialRecommendations: ĐẠT YÊU CẦU (' 
        + CAST(@RecCountPreflight AS NVARCHAR(10)) + N' bản ghi, SourceType đã tồn tại: ' 
        + CASE WHEN @SourceTypeColExistedPreflight = 1 THEN N'CÓ' ELSE N'CHƯA' END + N').';

    -- ---------------------------------------------------------------------------------
    -- 3. PRE-FLIGHT VALIDATION: KIỂM TRA BẢNG SocialDecisionSupport (NẾU ĐÃ TỒN TẠI)
    -- ---------------------------------------------------------------------------------
    IF OBJECT_ID(N'[dbo].[SocialDecisionSupport]', N'U') IS NOT NULL
    BEGIN
        PRINT N'      Phát hiện bảng SocialDecisionSupport đã tồn tại. Tiến hành kiểm tra an toàn theo thứ tự từng bước...';

        -- 3.1 DecisionSupportID phải là INT IDENTITY
        IF NOT EXISTS (
            SELECT 1 FROM sys.identity_columns ic
            INNER JOIN sys.types t ON ic.user_type_id = t.user_type_id
            WHERE ic.object_id = OBJECT_ID(N'[dbo].[SocialDecisionSupport]')
              AND ic.name = N'DecisionSupportID'
              AND t.name = N'int'
        )
        BEGIN
            RAISERROR(N'ABORT: Bảng SocialDecisionSupport đã tồn tại nhưng DecisionSupportID không phải là INT IDENTITY. Yêu cầu DBA can thiệp.', 16, 1);
        END;

        -- 3.2 DatasetID phải là INT NOT NULL
        IF NOT EXISTS (
            SELECT 1 FROM sys.columns c
            INNER JOIN sys.types t ON c.user_type_id = t.user_type_id
            WHERE c.object_id = OBJECT_ID(N'[dbo].[SocialDecisionSupport]')
              AND c.name = N'DatasetID'
              AND t.name = N'int'
              AND c.is_nullable = 0
        )
        BEGIN
            RAISERROR(N'ABORT: Bảng SocialDecisionSupport đã tồn tại nhưng DatasetID thiếu hoặc sai kiểu (yêu cầu INT NOT NULL).', 16, 1);
        END;

        -- 3.3 Primary Key thực tế trên DecisionSupportID: đúng 1 key column, key_ordinal = 1, không có included columns, không thừa cột khác
        IF NOT EXISTS (
            SELECT 1 FROM sys.key_constraints kc
            INNER JOIN sys.index_columns ic ON kc.parent_object_id = ic.object_id AND kc.unique_index_id = ic.index_id
            INNER JOIN sys.columns c ON ic.object_id = c.object_id AND ic.column_id = c.column_id
            WHERE kc.parent_object_id = OBJECT_ID(N'[dbo].[SocialDecisionSupport]')
              AND kc.type = 'PK'
              AND ic.key_ordinal = 1
              AND ic.is_included_column = 0
              AND c.name = N'DecisionSupportID'
              -- Đếm riêng key columns: phải chính xác bằng 1 (key_ordinal > 0 và is_included_column = 0)
              AND (SELECT COUNT(*) FROM sys.index_columns sub_ic 
                   WHERE sub_ic.object_id = kc.parent_object_id 
                     AND sub_ic.index_id = kc.unique_index_id 
                     AND sub_ic.key_ordinal > 0 
                     AND sub_ic.is_included_column = 0) = 1
              -- Đếm riêng included columns: PK không được chứa bất kỳ included column nào (is_included_column = 1)
              AND (SELECT COUNT(*) FROM sys.index_columns sub_ic 
                   WHERE sub_ic.object_id = kc.parent_object_id 
                     AND sub_ic.index_id = kc.unique_index_id 
                     AND sub_ic.is_included_column = 1) = 0
        )
        BEGIN
            RAISERROR(N'ABORT: Bảng SocialDecisionSupport thiếu Primary Key hoặc PK sai cấu trúc (yêu cầu duy nhất 1 key column DecisionSupportID tại key_ordinal=1, không có included columns, không chấp nhận PK hỗn hợp).', 16, 1);
        END;

        -- Đếm số dòng dữ liệu hiện có trong SocialDecisionSupport
        DECLARE @SdsCount INT = 0;
        SELECT @SdsCount = COUNT(*) FROM [dbo].[SocialDecisionSupport];

        -- 3.4 PRE-FLIGHT VALIDATION: THẨM ĐỊNH CHI TIẾT SCHEMA 10 CỘT CỦA SocialDecisionSupport (NẾU ĐÃ TỒN TẠI)
        DECLARE @IncompatibleSdsColList NVARCHAR(1000) = N'';

        -- 1. PriorDatasetID: int NULL
        IF COL_LENGTH(N'[dbo].[SocialDecisionSupport]', N'PriorDatasetID') IS NOT NULL
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM sys.columns c INNER JOIN sys.types t ON c.user_type_id = t.user_type_id
                WHERE c.object_id = OBJECT_ID(N'[dbo].[SocialDecisionSupport]') AND c.name = N'PriorDatasetID'
                  AND t.name = N'int' AND c.is_nullable = 1
            )
                SET @IncompatibleSdsColList = @IncompatibleSdsColList + N'[PriorDatasetID sai kiểu hoặc nullability (yêu cầu INT NULL)] ';
        END;

        -- 2. DecisionSupportJSON: nvarchar(max) NOT NULL
        IF COL_LENGTH(N'[dbo].[SocialDecisionSupport]', N'DecisionSupportJSON') IS NOT NULL
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM sys.columns c INNER JOIN sys.types t ON c.user_type_id = t.user_type_id
                WHERE c.object_id = OBJECT_ID(N'[dbo].[SocialDecisionSupport]') AND c.name = N'DecisionSupportJSON'
                  AND t.name = N'nvarchar' AND c.max_length = -1 AND c.is_nullable = 0
            )
                SET @IncompatibleSdsColList = @IncompatibleSdsColList + N'[DecisionSupportJSON sai kiểu, độ dài hoặc nullability (yêu cầu NVARCHAR(MAX) NOT NULL)] ';
        END;

        -- 3. TotalDecisions: int NOT NULL DEFAULT 0
        IF COL_LENGTH(N'[dbo].[SocialDecisionSupport]', N'TotalDecisions') IS NOT NULL
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM sys.columns c INNER JOIN sys.types t ON c.user_type_id = t.user_type_id
                WHERE c.object_id = OBJECT_ID(N'[dbo].[SocialDecisionSupport]') AND c.name = N'TotalDecisions'
                  AND t.name = N'int' AND c.is_nullable = 0
            )
                SET @IncompatibleSdsColList = @IncompatibleSdsColList + N'[TotalDecisions sai kiểu hoặc nullability (yêu cầu INT NOT NULL)] ';

            DECLARE @DfTotalDecisions NVARCHAR(MAX) = NULL;
            SELECT @DfTotalDecisions = REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(d.definition, N'[', N''), N']', N''), N' ', N''), N'(', N''), N')', N'')
            FROM sys.default_constraints d
            WHERE d.parent_object_id = OBJECT_ID(N'[dbo].[SocialDecisionSupport]')
              AND d.parent_column_id = COLUMNPROPERTY(OBJECT_ID(N'[dbo].[SocialDecisionSupport]'), N'TotalDecisions', 'ColumnId');

            IF @DfTotalDecisions IS NULL
                SET @IncompatibleSdsColList = @IncompatibleSdsColList + N'[TotalDecisions thiếu Default Constraint (yêu cầu DEFAULT 0)] ';
            ELSE IF LTRIM(RTRIM(@DfTotalDecisions)) <> N'0'
                SET @IncompatibleSdsColList = @IncompatibleSdsColList + N'[TotalDecisions default constraint sai giá trị (yêu cầu DEFAULT 0)] ';
        END;

        -- 4. RequiresReviewCount: int NOT NULL DEFAULT 0
        IF COL_LENGTH(N'[dbo].[SocialDecisionSupport]', N'RequiresReviewCount') IS NOT NULL
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM sys.columns c INNER JOIN sys.types t ON c.user_type_id = t.user_type_id
                WHERE c.object_id = OBJECT_ID(N'[dbo].[SocialDecisionSupport]') AND c.name = N'RequiresReviewCount'
                  AND t.name = N'int' AND c.is_nullable = 0
            )
                SET @IncompatibleSdsColList = @IncompatibleSdsColList + N'[RequiresReviewCount sai kiểu hoặc nullability (yêu cầu INT NOT NULL)] ';

            DECLARE @DfReqReview NVARCHAR(MAX) = NULL;
            SELECT @DfReqReview = REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(d.definition, N'[', N''), N']', N''), N' ', N''), N'(', N''), N')', N'')
            FROM sys.default_constraints d
            WHERE d.parent_object_id = OBJECT_ID(N'[dbo].[SocialDecisionSupport]')
              AND d.parent_column_id = COLUMNPROPERTY(OBJECT_ID(N'[dbo].[SocialDecisionSupport]'), N'RequiresReviewCount', 'ColumnId');

            IF @DfReqReview IS NULL
                SET @IncompatibleSdsColList = @IncompatibleSdsColList + N'[RequiresReviewCount thiếu Default Constraint (yêu cầu DEFAULT 0)] ';
            ELSE IF LTRIM(RTRIM(@DfReqReview)) <> N'0'
                SET @IncompatibleSdsColList = @IncompatibleSdsColList + N'[RequiresReviewCount default constraint sai giá trị (yêu cầu DEFAULT 0)] ';
        END;

        -- 5. Reliability: nvarchar(20) NOT NULL DEFAULT N'Medium'
        IF COL_LENGTH(N'[dbo].[SocialDecisionSupport]', N'Reliability') IS NOT NULL
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM sys.columns c INNER JOIN sys.types t ON c.user_type_id = t.user_type_id
                WHERE c.object_id = OBJECT_ID(N'[dbo].[SocialDecisionSupport]') AND c.name = N'Reliability'
                  AND t.name = N'nvarchar' AND c.max_length = 40 AND c.is_nullable = 0
            )
                SET @IncompatibleSdsColList = @IncompatibleSdsColList + N'[Reliability sai kiểu, độ dài hoặc nullability (yêu cầu NVARCHAR(20) NOT NULL)] ';

            DECLARE @DfReliability NVARCHAR(MAX) = NULL;
            SELECT @DfReliability = UPPER(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(d.definition, N'[', N''), N']', N''), N' ', N''), N'N''', N''''), N'''', N''), N'(', N''), N')', N''))
            FROM sys.default_constraints d
            WHERE d.parent_object_id = OBJECT_ID(N'[dbo].[SocialDecisionSupport]')
              AND d.parent_column_id = COLUMNPROPERTY(OBJECT_ID(N'[dbo].[SocialDecisionSupport]'), N'Reliability', 'ColumnId');

            IF @DfReliability IS NULL
                SET @IncompatibleSdsColList = @IncompatibleSdsColList + N'[Reliability thiếu Default Constraint (yêu cầu DEFAULT N''Medium'')] ';
            ELSE IF LTRIM(RTRIM(@DfReliability)) <> N'MEDIUM'
                SET @IncompatibleSdsColList = @IncompatibleSdsColList + N'[Reliability default constraint sai giá trị (yêu cầu DEFAULT Medium)] ';
        END;

        -- 6. HasPriorData: bit NOT NULL DEFAULT 0
        IF COL_LENGTH(N'[dbo].[SocialDecisionSupport]', N'HasPriorData') IS NOT NULL
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM sys.columns c INNER JOIN sys.types t ON c.user_type_id = t.user_type_id
                WHERE c.object_id = OBJECT_ID(N'[dbo].[SocialDecisionSupport]') AND c.name = N'HasPriorData'
                  AND t.name = N'bit' AND c.is_nullable = 0
            )
                SET @IncompatibleSdsColList = @IncompatibleSdsColList + N'[HasPriorData sai kiểu hoặc nullability (yêu cầu BIT NOT NULL)] ';

            DECLARE @DfHasPrior NVARCHAR(MAX) = NULL;
            SELECT @DfHasPrior = REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(d.definition, N'[', N''), N']', N''), N' ', N''), N'(', N''), N')', N'')
            FROM sys.default_constraints d
            WHERE d.parent_object_id = OBJECT_ID(N'[dbo].[SocialDecisionSupport]')
              AND d.parent_column_id = COLUMNPROPERTY(OBJECT_ID(N'[dbo].[SocialDecisionSupport]'), N'HasPriorData', 'ColumnId');

            IF @DfHasPrior IS NULL
                SET @IncompatibleSdsColList = @IncompatibleSdsColList + N'[HasPriorData thiếu Default Constraint (yêu cầu DEFAULT 0)] ';
            ELSE IF LTRIM(RTRIM(@DfHasPrior)) <> N'0'
                SET @IncompatibleSdsColList = @IncompatibleSdsColList + N'[HasPriorData default constraint sai giá trị (yêu cầu DEFAULT 0)] ';
        END;

        -- 7. VolumeGrowthRate: float NULL
        IF COL_LENGTH(N'[dbo].[SocialDecisionSupport]', N'VolumeGrowthRate') IS NOT NULL
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM sys.columns c INNER JOIN sys.types t ON c.user_type_id = t.user_type_id
                WHERE c.object_id = OBJECT_ID(N'[dbo].[SocialDecisionSupport]') AND c.name = N'VolumeGrowthRate'
                  AND t.name = N'float' AND c.is_nullable = 1
            )
                SET @IncompatibleSdsColList = @IncompatibleSdsColList + N'[VolumeGrowthRate sai kiểu hoặc nullability (yêu cầu FLOAT NULL)] ';
        END;

        -- 8. Version: int NOT NULL DEFAULT 1
        IF COL_LENGTH(N'[dbo].[SocialDecisionSupport]', N'Version') IS NOT NULL
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM sys.columns c INNER JOIN sys.types t ON c.user_type_id = t.user_type_id
                WHERE c.object_id = OBJECT_ID(N'[dbo].[SocialDecisionSupport]') AND c.name = N'Version'
                  AND t.name = N'int' AND c.is_nullable = 0
            )
                SET @IncompatibleSdsColList = @IncompatibleSdsColList + N'[Version sai kiểu hoặc nullability (yêu cầu INT NOT NULL)] ';

            DECLARE @DfVersion NVARCHAR(MAX) = NULL;
            SELECT @DfVersion = REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(d.definition, N'[', N''), N']', N''), N' ', N''), N'(', N''), N')', N'')
            FROM sys.default_constraints d
            WHERE d.parent_object_id = OBJECT_ID(N'[dbo].[SocialDecisionSupport]')
              AND d.parent_column_id = COLUMNPROPERTY(OBJECT_ID(N'[dbo].[SocialDecisionSupport]'), N'Version', 'ColumnId');

            IF @DfVersion IS NULL
                SET @IncompatibleSdsColList = @IncompatibleSdsColList + N'[Version thiếu Default Constraint (yêu cầu DEFAULT 1)] ';
            ELSE IF LTRIM(RTRIM(@DfVersion)) <> N'1'
                SET @IncompatibleSdsColList = @IncompatibleSdsColList + N'[Version default constraint sai giá trị (yêu cầu DEFAULT 1)] ';
        END;

        -- 9. IsCurrent: bit NOT NULL DEFAULT 1
        IF COL_LENGTH(N'[dbo].[SocialDecisionSupport]', N'IsCurrent') IS NOT NULL
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM sys.columns c INNER JOIN sys.types t ON c.user_type_id = t.user_type_id
                WHERE c.object_id = OBJECT_ID(N'[dbo].[SocialDecisionSupport]') AND c.name = N'IsCurrent'
                  AND t.name = N'bit' AND c.is_nullable = 0
            )
                SET @IncompatibleSdsColList = @IncompatibleSdsColList + N'[IsCurrent sai kiểu hoặc nullability (yêu cầu BIT NOT NULL)] ';

            DECLARE @DfSdsIsCurrent NVARCHAR(MAX) = NULL;
            SELECT @DfSdsIsCurrent = REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(d.definition, N'[', N''), N']', N''), N' ', N''), N'(', N''), N')', N'')
            FROM sys.default_constraints d
            WHERE d.parent_object_id = OBJECT_ID(N'[dbo].[SocialDecisionSupport]')
              AND d.parent_column_id = COLUMNPROPERTY(OBJECT_ID(N'[dbo].[SocialDecisionSupport]'), N'IsCurrent', 'ColumnId');

            IF @DfSdsIsCurrent IS NULL
                SET @IncompatibleSdsColList = @IncompatibleSdsColList + N'[IsCurrent thiếu Default Constraint (yêu cầu DEFAULT 1)] ';
            ELSE IF LTRIM(RTRIM(@DfSdsIsCurrent)) <> N'1'
                SET @IncompatibleSdsColList = @IncompatibleSdsColList + N'[IsCurrent default constraint sai giá trị (yêu cầu DEFAULT 1)] ';
        END;

        -- 10. AnalyzedAt: datetime NOT NULL DEFAULT GETDATE()
        IF COL_LENGTH(N'[dbo].[SocialDecisionSupport]', N'AnalyzedAt') IS NOT NULL
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM sys.columns c INNER JOIN sys.types t ON c.user_type_id = t.user_type_id
                WHERE c.object_id = OBJECT_ID(N'[dbo].[SocialDecisionSupport]') AND c.name = N'AnalyzedAt'
                  AND t.name = N'datetime' AND c.is_nullable = 0
            )
                SET @IncompatibleSdsColList = @IncompatibleSdsColList + N'[AnalyzedAt sai kiểu hoặc nullability (yêu cầu DATETIME NOT NULL)] ';

            DECLARE @DfAnalyzedAt NVARCHAR(MAX) = NULL;
            SELECT @DfAnalyzedAt = UPPER(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(d.definition, N'[', N''), N']', N''), N' ', N''), CHAR(9), N''), CHAR(10), N''), CHAR(13), N''))
            FROM sys.default_constraints d
            WHERE d.parent_object_id = OBJECT_ID(N'[dbo].[SocialDecisionSupport]')
              AND d.parent_column_id = COLUMNPROPERTY(OBJECT_ID(N'[dbo].[SocialDecisionSupport]'), N'AnalyzedAt', 'ColumnId');

            IF @DfAnalyzedAt IS NULL
            BEGIN
                SET @IncompatibleSdsColList = @IncompatibleSdsColList + N'[AnalyzedAt thiếu Default Constraint (yêu cầu DEFAULT GETDATE())] ';
            END
            ELSE IF @DfAnalyzedAt NOT IN (
                N'GETDATE()',
                N'(GETDATE())',
                N'((GETDATE()))',
                N'(((GETDATE())))',
                N'CURRENT_TIMESTAMP',
                N'(CURRENT_TIMESTAMP)',
                N'((CURRENT_TIMESTAMP))',
                N'(((CURRENT_TIMESTAMP)))'
            )
            BEGIN
                SET @IncompatibleSdsColList = @IncompatibleSdsColList + N'[AnalyzedAt default constraint sai biểu thức hoặc không chứng minh được tương đương DEFAULT GETDATE()] ';
            END;
        END;

        -- Chặn an toàn: Nếu cột đã tồn tại nhưng sai schema -> BẮT BUỘC ABORT, KHÔNG tự động ALTER/DROP
        IF LEN(@IncompatibleSdsColList) > 0
        BEGIN
            RAISERROR(N'ABORT (Preflight): Phát hiện xung đột schema trên bảng SocialDecisionSupport hiện có: %s. Không tự động ALTER hoặc DROP cột sai cấu trúc.', 16, 1, @IncompatibleSdsColList);
        END;

        -- 3.5 KIỂM TRA DỮ LIỆU MỒ CÔI TRƯỚC KHI TẠO KHÓA NGOẠI (READ-ONLY DATA INTEGRITY)
        -- 3.5.1 SocialDecisionSupport.DatasetID -> SocialDatasets.DatasetID
        DECLARE @OrphanSdsDatasetCount INT = 0;
        EXEC sp_executesql N'
            SELECT @cnt = COUNT(*) 
            FROM [dbo].[SocialDecisionSupport] s
            WHERE NOT EXISTS (SELECT 1 FROM [dbo].[SocialDatasets] d WHERE d.[DatasetID] = s.[DatasetID]);
        ', N'@cnt INT OUTPUT', @cnt = @OrphanSdsDatasetCount OUTPUT;

        IF @OrphanSdsDatasetCount > 0
        BEGIN
            RAISERROR(N'ABORT (Preflight): Phát hiện %d bản ghi trong SocialDecisionSupport có DatasetID mồ côi (không tồn tại trong SocialDatasets)! Không thể tạo khóa ngoại FK_SocialDecisionSupport_Dataset an toàn.', 16, 1, @OrphanSdsDatasetCount);
        END;

        -- 3.5.2 SocialDecisionSupport.PriorDatasetID -> SocialDatasets.DatasetID (chỉ kiểm tra các bản ghi PriorDatasetID IS NOT NULL)
        IF COL_LENGTH(N'[dbo].[SocialDecisionSupport]', N'PriorDatasetID') IS NOT NULL
        BEGIN
            DECLARE @OrphanSdsPriorDatasetCount INT = 0;
            EXEC sp_executesql N'
                SELECT @cnt = COUNT(*) 
                FROM [dbo].[SocialDecisionSupport] s
                WHERE s.[PriorDatasetID] IS NOT NULL
                  AND NOT EXISTS (SELECT 1 FROM [dbo].[SocialDatasets] d WHERE d.[DatasetID] = s.[PriorDatasetID]);
            ', N'@cnt INT OUTPUT', @cnt = @OrphanSdsPriorDatasetCount OUTPUT;

            IF @OrphanSdsPriorDatasetCount > 0
            BEGIN
                RAISERROR(N'ABORT (Preflight): Phát hiện %d bản ghi trong SocialDecisionSupport có PriorDatasetID mồ côi (không tồn tại trong SocialDatasets)! Không thể tạo khóa ngoại FK_SocialDecisionSupport_PriorDataset an toàn.', 16, 1, @OrphanSdsPriorDatasetCount);
            END;
        END;

        -- 3.6 KIỂM TRA CỘT [Version] VÀ TOÀN VẸN DỮ LIỆU
        IF COL_LENGTH(N'[dbo].[SocialDecisionSupport]', N'Version') IS NULL
        BEGIN
            IF @SdsCount > 0
            BEGIN
                DECLARE @HasMultiSdsRowsForDataset INT = 0;
                SELECT @HasMultiSdsRowsForDataset = COUNT(*) FROM (
                    SELECT [DatasetID] FROM [dbo].[SocialDecisionSupport] GROUP BY [DatasetID] HAVING COUNT(*) > 1
                ) sub_v;

                IF @HasMultiSdsRowsForDataset > 0
                BEGIN
                    RAISERROR(N'ABORT: Bảng SocialDecisionSupport đã có dữ liệu đa bản ghi trên cùng DatasetID nhưng thiếu cột Version. Việc thêm Version DEFAULT 1 sẽ gây xung đột Unique! Yêu cầu DBA đánh số Version thủ công trước.', 16, 1);
                END;
            END;
            PRINT N'      Bảng SocialDecisionSupport chưa có cột Version (sẽ được bổ sung an toàn).';
        END
        ELSE
        BEGIN
            -- Cột Version đã tồn tại: Truy vấn động sp_executesql để kiểm tra trùng lặp (DatasetID, Version)
            DECLARE @HasDupVersion INT = 0;
            EXEC sp_executesql N'
                SELECT @cnt = COUNT(*) FROM (
                    SELECT [DatasetID], [Version] 
                    FROM [dbo].[SocialDecisionSupport]
                    GROUP BY [DatasetID], [Version] HAVING COUNT(*) > 1
                ) t;
            ', N'@cnt INT OUTPUT', @cnt = @HasDupVersion OUTPUT;

            IF @HasDupVersion > 0
            BEGIN
                RAISERROR(N'ABORT: Bảng SocialDecisionSupport chứa dữ liệu trùng lặp (DatasetID, Version). Không thể tạo Unique Constraint an toàn.', 16, 1);
            END;
        END;

        -- 3.7 KIỂM TRA CỘT [IsCurrent] VÀ TOÀN VẸN PHIÊN HIỆN HÀNH
        IF COL_LENGTH(N'[dbo].[SocialDecisionSupport]', N'IsCurrent') IS NULL
        BEGIN
            IF @SdsCount > 0
            BEGIN
                DECLARE @HasMultiRowsForDatasetCurrent INT = 0;
                SELECT @HasMultiRowsForDatasetCurrent = COUNT(*) FROM (
                    SELECT [DatasetID] FROM [dbo].[SocialDecisionSupport] GROUP BY [DatasetID] HAVING COUNT(*) > 1
                ) sub_c;

                IF @HasMultiRowsForDatasetCurrent > 0
                BEGIN
                    RAISERROR(N'ABORT: Bảng SocialDecisionSupport có nhiều bản ghi trên cùng DatasetID nhưng thiếu cột IsCurrent. Không thể tự ý gán IsCurrent=1 cho tất cả bản ghi vì sẽ vi phạm Filtered Unique Index! Yêu cầu DBA xác định quy tắc nghiệp vụ cho phiên hiện hành.', 16, 1);
                END;
            END;
            PRINT N'      Bảng SocialDecisionSupport chưa có cột IsCurrent (sẽ được bổ sung an toàn).';
        END
        ELSE
        BEGIN
            -- Cột IsCurrent đã tồn tại: Truy vấn động sp_executesql để kiểm tra nhiều hơn 1 phiên IsCurrent = 1
            DECLARE @HasMultiCurrent INT = 0;
            EXEC sp_executesql N'
                SELECT @cnt = COUNT(*) FROM (
                    SELECT [DatasetID] 
                    FROM [dbo].[SocialDecisionSupport]
                    WHERE [IsCurrent] = 1 
                    GROUP BY [DatasetID] HAVING COUNT(*) > 1
                ) t;
            ', N'@cnt INT OUTPUT', @cnt = @HasMultiCurrent OUTPUT;

            IF @HasMultiCurrent > 0
            BEGIN
                RAISERROR(N'ABORT: Bảng SocialDecisionSupport chứa nhiều hơn một phiên IsCurrent = 1 cho cùng một DatasetID. Cần DBA can thiệp xác định phiên hiện hành trước khi chạy migration.', 16, 1);
            END;
        END;

        -- 3.8 KIỂM TRA TOÀN DIỆN CẤU TRÚC RÀNG BUỘC UNIQUE VÀ FILTERED INDEX
        -- 3.8.1 Ràng buộc Unique: UQ_SocialDecisionSupport_Dataset_Version (Đúng 2 key columns, thứ tự 1=DatasetID, 2=Version, không có included columns)
        IF EXISTS (SELECT 1 FROM sys.key_constraints WHERE name = N'UQ_SocialDecisionSupport_Dataset_Version')
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM sys.key_constraints kc
                WHERE kc.name = N'UQ_SocialDecisionSupport_Dataset_Version'
                  AND kc.parent_object_id = OBJECT_ID(N'[dbo].[SocialDecisionSupport]')
                  AND kc.type = 'UQ'
                  -- Kiểm tra chính xác 2 key columns: key_ordinal = 1 là DatasetID và key_ordinal = 2 là Version
                  AND (SELECT COUNT(*) FROM sys.index_columns ic 
                       INNER JOIN sys.columns c ON ic.object_id = c.object_id AND ic.column_id = c.column_id
                       WHERE ic.object_id = kc.parent_object_id AND ic.index_id = kc.unique_index_id
                         AND ic.is_included_column = 0 AND ic.key_ordinal > 0
                         AND ((ic.key_ordinal = 1 AND c.name = N'DatasetID')
                           OR (ic.key_ordinal = 2 AND c.name = N'Version'))) = 2
                  -- Đếm riêng key columns: phải đúng bằng 2 (không thừa key column)
                  AND (SELECT COUNT(*) FROM sys.index_columns ic
                       WHERE ic.object_id = kc.parent_object_id AND ic.index_id = kc.unique_index_id
                         AND ic.is_included_column = 0 AND ic.key_ordinal > 0) = 2
                  -- Đếm riêng included columns: Unique Constraint không có included columns
                  AND (SELECT COUNT(*) FROM sys.index_columns ic
                       WHERE ic.object_id = kc.parent_object_id AND ic.index_id = kc.unique_index_id
                         AND ic.is_included_column = 1) = 0
            )
            BEGIN
                RAISERROR(N'ABORT: Ràng buộc UQ_SocialDecisionSupport_Dataset_Version đã tồn tại nhưng sai cấu trúc (yêu cầu đúng 2 key columns theo thứ tự: 1=DatasetID, 2=Version; không có included columns; không thừa cột).', 16, 1);
            END;
        END;

        -- 3.8.2 Filtered Unique Index: UQ_SocialDecisionSupport_Dataset_Current
        IF EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'UQ_SocialDecisionSupport_Dataset_Current' AND object_id = OBJECT_ID(N'[dbo].[SocialDecisionSupport]'))
        BEGIN
            DECLARE @IdxIdCurrent INT = INDEXPROPERTY(OBJECT_ID(N'[dbo].[SocialDecisionSupport]'), N'UQ_SocialDecisionSupport_Dataset_Current', 'IndexID');

            -- 1. Kiểm tra thuộc tính Unique, Filter và chính xác 1 key column DatasetID ở key_ordinal = 1 (phân biệt rõ key_ordinal > 0 và is_included_column = 0)
            IF NOT EXISTS (
                SELECT 1 FROM sys.indexes i
                INNER JOIN sys.index_columns ic ON i.object_id = ic.object_id AND i.index_id = ic.index_id
                INNER JOIN sys.columns c ON ic.object_id = c.object_id AND ic.column_id = c.column_id
                WHERE i.object_id = OBJECT_ID(N'[dbo].[SocialDecisionSupport]')
                  AND i.name = N'UQ_SocialDecisionSupport_Dataset_Current'
                  AND i.is_unique = 1
                  AND i.has_filter = 1
                  AND ic.is_included_column = 0
                  AND ic.key_ordinal = 1
                  AND c.name = N'DatasetID'
            )
            OR (SELECT COUNT(*) FROM sys.index_columns WHERE object_id = OBJECT_ID(N'[dbo].[SocialDecisionSupport]') AND index_id = @IdxIdCurrent AND is_included_column = 0 AND key_ordinal > 0) <> 1
            BEGIN
                RAISERROR(N'ABORT: Index UQ_SocialDecisionSupport_Dataset_Current sai cấu trúc cột khóa (yêu cầu UNIQUE, Filtered, duy nhất 1 key column DatasetID ở key_ordinal = 1, không thừa key column).', 16, 1);
            END;

            -- 2. Kiểm tra chuẩn hóa filter_definition (loại bỏ dấu ngoặc, khoảng trắng để tránh từ chối sai lệch định dạng)
            DECLARE @RawFiltDef NVARCHAR(MAX);
            SELECT @RawFiltDef = REPLACE(REPLACE(REPLACE(filter_definition, N' ', N''), N'[', N''), N']', N'')
            FROM sys.indexes
            WHERE object_id = OBJECT_ID(N'[dbo].[SocialDecisionSupport]')
              AND name = N'UQ_SocialDecisionSupport_Dataset_Current';

            IF @RawFiltDef NOT IN (N'(IsCurrent=(1))', N'(IsCurrent=1)', N'IsCurrent=1', N'((IsCurrent=(1)))')
            BEGIN
                RAISERROR(N'ABORT: Index UQ_SocialDecisionSupport_Dataset_Current có filter_definition sai lệch hoặc chứa biểu thức ngoài IsCurrent = 1.', 16, 1);
            END;

            -- 3. Kiểm tra riêng biệt cột INCLUDE: chính xác 3 cột (DecisionSupportID, Version, AnalyzedAt) với is_included_column = 1 và không thừa cột INCLUDE nào khác
            IF (SELECT COUNT(*) FROM sys.index_columns ic
                INNER JOIN sys.columns c ON ic.object_id = c.object_id AND ic.column_id = c.column_id
                WHERE ic.object_id = OBJECT_ID(N'[dbo].[SocialDecisionSupport]')
                  AND ic.index_id = @IdxIdCurrent
                  AND ic.is_included_column = 1
                  AND c.name IN (N'DecisionSupportID', N'Version', N'AnalyzedAt')
            ) <> 3
            OR (SELECT COUNT(*) FROM sys.index_columns WHERE object_id = OBJECT_ID(N'[dbo].[SocialDecisionSupport]') AND index_id = @IdxIdCurrent AND is_included_column = 1) <> 3
            BEGIN
                RAISERROR(N'ABORT: Index UQ_SocialDecisionSupport_Dataset_Current sai cấu trúc cột INCLUDE (yêu cầu chính xác 3 included columns: DecisionSupportID, Version, AnalyzedAt; không thừa cột).', 16, 1);
            END;
        END;

        -- 3.9 KIỂM TRA ĐẦY ĐỦ CẶP CỘT, HÀNH VI ON DELETE, ENABLED VÀ TRUSTED CỦA KHÓA NGOẠI
        -- 3.9.1 FK_SocialDecisionSupport_Dataset
        IF EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = N'FK_SocialDecisionSupport_Dataset')
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM sys.foreign_keys fk
                INNER JOIN sys.foreign_key_columns fkc ON fk.object_id = fkc.constraint_object_id
                INNER JOIN sys.columns pc ON fkc.parent_object_id = pc.object_id AND fkc.parent_column_id = pc.column_id
                INNER JOIN sys.columns rc ON fkc.referenced_object_id = rc.object_id AND fkc.referenced_column_id = rc.column_id
                WHERE fk.name = N'FK_SocialDecisionSupport_Dataset'
                  AND fk.parent_object_id = OBJECT_ID(N'[dbo].[SocialDecisionSupport]')
                  AND fk.referenced_object_id = OBJECT_ID(N'[dbo].[SocialDatasets]')
                  AND pc.name = N'DatasetID'
                  AND rc.name = N'DatasetID'
                  AND fk.delete_referential_action = 0 -- NO ACTION
                  AND fk.is_disabled = 0               -- Bắt buộc: Phải ENABLED
                  AND fk.is_not_trusted = 0            -- Bắt buộc: Phải TRUSTED
                  AND (SELECT COUNT(*) FROM sys.foreign_key_columns sub_fkc 
                       WHERE sub_fkc.constraint_object_id = fk.object_id) = 1
            )
            BEGIN
                RAISERROR(N'ABORT: Khóa ngoại FK_SocialDecisionSupport_Dataset đã tồn tại nhưng sai cấu trúc (sai bảng/cột tham chiếu, sai hành vi ON DELETE, bị DISABLED hoặc UNTRUSTED, hoặc sai số lượng cột).', 16, 1);
            END;
        END;

        -- 3.9.2 FK_SocialDecisionSupport_PriorDataset
        IF EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = N'FK_SocialDecisionSupport_PriorDataset')
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM sys.foreign_keys fk
                INNER JOIN sys.foreign_key_columns fkc ON fk.object_id = fkc.constraint_object_id
                INNER JOIN sys.columns pc ON fkc.parent_object_id = pc.object_id AND fkc.parent_column_id = pc.column_id
                INNER JOIN sys.columns rc ON fkc.referenced_object_id = rc.object_id AND fkc.referenced_column_id = rc.column_id
                WHERE fk.name = N'FK_SocialDecisionSupport_PriorDataset'
                  AND fk.parent_object_id = OBJECT_ID(N'[dbo].[SocialDecisionSupport]')
                  AND fk.referenced_object_id = OBJECT_ID(N'[dbo].[SocialDatasets]')
                  AND pc.name = N'PriorDatasetID'
                  AND rc.name = N'DatasetID'
                  AND fk.delete_referential_action = 0 -- NO ACTION
                  AND fk.is_disabled = 0               -- Bắt buộc: Phải ENABLED
                  AND fk.is_not_trusted = 0            -- Bắt buộc: Phải TRUSTED
                  AND (SELECT COUNT(*) FROM sys.foreign_key_columns sub_fkc 
                       WHERE sub_fkc.constraint_object_id = fk.object_id) = 1
            )
            BEGIN
                RAISERROR(N'ABORT: Khóa ngoại FK_SocialDecisionSupport_PriorDataset đã tồn tại nhưng sai cấu trúc (sai bảng/cột tham chiếu, sai hành vi ON DELETE, bị DISABLED hoặc UNTRUSTED, hoặc sai số lượng cột).', 16, 1);
            END;
        END;
    END
    ELSE
    BEGIN
        PRINT N'      Bảng SocialDecisionSupport chưa tồn tại (sẽ được tạo mới 100%).';
    END;

    PRINT N'[3/6] Kiểm tra cấu trúc và tính tương thích SocialDecisionSupport: ĐẠT YÊU CẦU.';

    -- ---------------------------------------------------------------------------------
    -- 4. PRE-FLIGHT VALIDATION: KIỂM TRA KHÓA NGOẠI, CHECK CONSTRAINT & INDEX TRÊN SocialRecommendations
    -- ---------------------------------------------------------------------------------
    -- 4.1 Khóa ngoại FK_SocialRecommendations_SocialDecisionSupport
    IF EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = N'FK_SocialRecommendations_SocialDecisionSupport')
    BEGIN
        IF NOT EXISTS (
            SELECT 1 FROM sys.foreign_keys fk
            INNER JOIN sys.foreign_key_columns fkc ON fk.object_id = fkc.constraint_object_id
            INNER JOIN sys.columns pc ON fkc.parent_object_id = pc.object_id AND fkc.parent_column_id = pc.column_id
            INNER JOIN sys.columns rc ON fkc.referenced_object_id = rc.object_id AND fkc.referenced_column_id = rc.column_id
            WHERE fk.name = N'FK_SocialRecommendations_SocialDecisionSupport'
              AND fk.parent_object_id = OBJECT_ID(N'[dbo].[SocialRecommendations]')
              AND fk.referenced_object_id = OBJECT_ID(N'[dbo].[SocialDecisionSupport]')
              AND pc.name = N'DecisionSupportID'
              AND rc.name = N'DecisionSupportID'
              AND fk.delete_referential_action = 0 -- NO ACTION
              AND fk.is_disabled = 0               -- Bắt buộc: Phải ENABLED
              AND fk.is_not_trusted = 0            -- Bắt buộc: Phải TRUSTED
              AND (SELECT COUNT(*) FROM sys.foreign_key_columns sub_fkc 
                   WHERE sub_fkc.constraint_object_id = fk.object_id) = 1
        )
        BEGIN
            RAISERROR(N'ABORT: Khóa ngoại FK_SocialRecommendations_SocialDecisionSupport đã tồn tại nhưng sai cấu trúc hoặc sai hành vi ON DELETE (yêu cầu NO ACTION, ENABLED, TRUSTED, đúng 1 cặp cột).', 16, 1);
        END;
    END;

    -- 4.2 Check Constraint CK_SocialRecommendations_SourceType: Kiểm tra định nghĩa thực tế bằng Whitelist & Structural Token Reduction
    -- GIỚI HẠN BẮT BUỘC: Thuật toán T-SQL Catalog Validation này là cơ chế Whitelist Validation đối soát các mẫu Check Constraint
    -- chuẩn hóa do SQL Server tạo ra cho SourceType, KHÔNG PHẢI SQL parser tổng quát. Mọi biểu thức không thuộc các mẫu hợp lệ đã
    -- được whitelist (chứa 1=1, AND, điều kiện thừa, giá trị lạ, hàm không hỗ trợ) hoặc tham chiếu cột khác sẽ bị từ chối (ABORT) an toàn.
    IF EXISTS (SELECT 1 FROM sys.check_constraints WHERE name = N'CK_SocialRecommendations_SourceType')
    BEGIN
        -- 1. Thẩm định bảng cha: Bắt buộc constraint phải thuộc về đúng bảng SocialRecommendations
        IF NOT EXISTS (
            SELECT 1 FROM sys.check_constraints 
            WHERE name = N'CK_SocialRecommendations_SourceType'
              AND parent_object_id = OBJECT_ID(N'[dbo].[SocialRecommendations]')
        )
        BEGIN
            RAISERROR(N'ABORT: Check Constraint CK_SocialRecommendations_SourceType đã tồn tại trong CSDL nhưng gắn sai bảng cha (không thuộc về bảng SocialRecommendations). Yêu cầu DBA can thiệp.', 16, 1);
        END;

        DECLARE @RawCheckDef NVARCHAR(MAX) = NULL;
        DECLARE @CheckParentColId INT = 0;
        DECLARE @CheckIsDisabled BIT = 0;
        DECLARE @CheckIsNotTrusted BIT = 0;

        SELECT 
            @RawCheckDef = definition,
            @CheckParentColId = parent_column_id,
            @CheckIsDisabled = is_disabled,
            @CheckIsNotTrusted = is_not_trusted
        FROM sys.check_constraints
        WHERE name = N'CK_SocialRecommendations_SourceType'
          AND parent_object_id = OBJECT_ID(N'[dbo].[SocialRecommendations]');

        -- Bắt buộc Check Constraint phải ENABLED (is_disabled = 0) và TRUSTED (is_not_trusted = 0)
        IF @CheckIsDisabled = 1 OR @CheckIsNotTrusted = 1
        BEGIN
            RAISERROR(N'ABORT: Check Constraint CK_SocialRecommendations_SourceType đang ở trạng thái DISABLED hoặc UNTRUSTED. Yêu cầu DBA kích hoạt lại WITH CHECK trước khi tiếp tục.', 16, 1);
        END;

        -- Nếu không tìm thấy hoặc definition IS NULL -> KHÔNG ĐƯỢC TỰ ĐỘNG COI LÀ HỢP LỆ, BẮT BUỘC ABORT
        IF @RawCheckDef IS NULL OR LEN(LTRIM(RTRIM(@RawCheckDef))) = 0
        BEGIN
            RAISERROR(N'ABORT: Không thể đọc được definition của Check Constraint CK_SocialRecommendations_SourceType từ sys.check_constraints.', 16, 1);
        END;

        -- Phân biệt rõ: table-level constraint (parent_column_id = 0) vs column-level constraint (parent_column_id <> 0)
        DECLARE @SourceTypeColId INT = COLUMNPROPERTY(OBJECT_ID(N'[dbo].[SocialRecommendations]'), N'SourceType', 'ColumnId');
        IF @CheckParentColId <> 0 AND @CheckParentColId <> @SourceTypeColId
        BEGIN
            RAISERROR(N'ABORT: Check Constraint CK_SocialRecommendations_SourceType là column-level constraint nhưng gắn sai cột (parent_column_id = %d, yêu cầu SourceType column_id = %d).', 16, 1, @CheckParentColId, @SourceTypeColId);
        END;

        -- 2. Kiểm tra tham chiếu cột: Tránh nhận diện nhầm do trùng chuỗi con
        -- Hỗ trợ dấu ngoặc vuông [Col], dấu ngoặc kép ANSI "Col", và identifier không ngoặc Col.
        -- Chuỗi đệm biến đổi toàn bộ ký tự phân tách ([ ] " ( ) = , ' + space) thành khoảng trắng để cô lập từng identifier độc lập.
        DECLARE @PaddedCheckDef NVARCHAR(MAX) = N' ' + @RawCheckDef + N' ';
        SET @PaddedCheckDef = REPLACE(@PaddedCheckDef, N'[', N' ');
        SET @PaddedCheckDef = REPLACE(@PaddedCheckDef, N']', N' ');
        SET @PaddedCheckDef = REPLACE(@PaddedCheckDef, N'"', N' '); -- Hỗ trợ ANSI QUOTED_IDENTIFIER
        SET @PaddedCheckDef = REPLACE(@PaddedCheckDef, N'(', N' ');
        SET @PaddedCheckDef = REPLACE(@PaddedCheckDef, N')', N' ');
        SET @PaddedCheckDef = REPLACE(@PaddedCheckDef, N'=', N' ');
        SET @PaddedCheckDef = REPLACE(@PaddedCheckDef, N',', N' ');
        SET @PaddedCheckDef = REPLACE(@PaddedCheckDef, N'''', N' ');
        SET @PaddedCheckDef = UPPER(@PaddedCheckDef);

        -- Bắt buộc phải có token độc lập SOURCETYPE
        IF CHARINDEX(N' SOURCETYPE ', @PaddedCheckDef) = 0
        BEGIN
            RAISERROR(N'ABORT: Check Constraint CK_SocialRecommendations_SourceType không nhận diện được tham chiếu hợp lệ đến cột SourceType.', 16, 1);
        END;

        -- Kiểm tra mọi cột khác của SocialRecommendations: nếu tên cột xuất hiện dưới dạng token độc lập -> ABORT
        IF EXISTS (
            SELECT 1 FROM sys.columns c
            WHERE c.object_id = OBJECT_ID(N'[dbo].[SocialRecommendations]')
              AND c.name <> N'SourceType'
              AND CHARINDEX(N' ' + UPPER(c.name) + N' ', @PaddedCheckDef) > 0
        )
        BEGIN
            RAISERROR(N'ABORT: Check Constraint CK_SocialRecommendations_SourceType tham chiếu đến cột không được phép (chỉ chấp nhận duy nhất cột SourceType).', 16, 1);
        END;

        -- 3. Kiểm tra từ khóa / biểu thức cấm (ngăn chặn nới lỏng điều kiện như 1=1, AND, LIKE, hàm hoặc subquery)
        DECLARE @UpperRawCheckDef NVARCHAR(MAX) = UPPER(@RawCheckDef);
        IF @UpperRawCheckDef LIKE N'%AND%'
           OR @UpperRawCheckDef LIKE N'%1=1%'
           OR @UpperRawCheckDef LIKE N'%1 = 1%'
           OR @UpperRawCheckDef LIKE N'%0=0%'
           OR @UpperRawCheckDef LIKE N'%0 = 0%'
           OR @UpperRawCheckDef LIKE N'%LIKE%'
           OR @UpperRawCheckDef LIKE N'%IS NULL%'
           OR @UpperRawCheckDef LIKE N'%SELECT%'
           OR @UpperRawCheckDef LIKE N'%CASE%'
        BEGIN
            RAISERROR(N'ABORT: Check Constraint CK_SocialRecommendations_SourceType chứa điều kiện nới lỏng hoặc biểu thức không được phép (AND, 1=1, LIKE, IS NULL, CASE).', 16, 1);
        END;

        -- 4. Chuẩn hóa chuỗi hoàn toàn để đối soát Whitelist chuẩn tắc
        -- Loại bỏ: dấu ngoặc vuông [], dấu ngoặc kép "", khoảng trắng, tiền tố Unicode N', dấu ngoặc đơn ()
        DECLARE @NormCheckDef NVARCHAR(MAX);
        SET @NormCheckDef = UPPER(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(@RawCheckDef, N'[', N''), N']', N''), N'"', N''), N' ', N''), N'N''', N''''), N'(', N''), N')', N''));

        -- Bắt buộc phải hiện diện đầy đủ cả ba giá trị chuẩn
        IF CHARINDEX(N'''LEGACYUNKNOWN''', @NormCheckDef) = 0 
           OR CHARINDEX(N'''DECISIONSUPPORT''', @NormCheckDef) = 0 
           OR CHARINDEX(N'''GEMINILEGACY''', @NormCheckDef) = 0
        BEGIN
            RAISERROR(N'ABORT: Check Constraint CK_SocialRecommendations_SourceType thiếu ít nhất một trong ba giá trị bắt buộc: LegacyUnknown, DecisionSupport, GeminiLegacy.', 16, 1);
        END;

        -- 5. Xác thực Whitelist chính xác 12 mẫu Canonical do SQL Server Engine sinh ra:
        -- Bao gồm 6 hoán vị của mệnh đề OR đẳng thức và 6 hoán vị của mệnh đề IN
        DECLARE @IsWhitelisted BIT = 0;
        IF @NormCheckDef IN (
            -- Form 1: 6 hoán vị mệnh đề OR đẳng thức
            N'SOURCETYPE=''LEGACYUNKNOWN''ORSOURCETYPE=''DECISIONSUPPORT''ORSOURCETYPE=''GEMINILEGACY''',
            N'SOURCETYPE=''LEGACYUNKNOWN''ORSOURCETYPE=''GEMINILEGACY''ORSOURCETYPE=''DECISIONSUPPORT''',
            N'SOURCETYPE=''DECISIONSUPPORT''ORSOURCETYPE=''LEGACYUNKNOWN''ORSOURCETYPE=''GEMINILEGACY''',
            N'SOURCETYPE=''DECISIONSUPPORT''ORSOURCETYPE=''GEMINILEGACY''ORSOURCETYPE=''LEGACYUNKNOWN''',
            N'SOURCETYPE=''GEMINILEGACY''ORSOURCETYPE=''LEGACYUNKNOWN''ORSOURCETYPE=''DECISIONSUPPORT''',
            N'SOURCETYPE=''GEMINILEGACY''ORSOURCETYPE=''DECISIONSUPPORT''ORSOURCETYPE=''LEGACYUNKNOWN''',
            -- Form 2: 6 hoán vị mệnh đề IN
            N'SOURCETYPEIN''LEGACYUNKNOWN'',''DECISIONSUPPORT'',''GEMINILEGACY''',
            N'SOURCETYPEIN''LEGACYUNKNOWN'',''GEMINILEGACY'',''DECISIONSUPPORT''',
            N'SOURCETYPEIN''DECISIONSUPPORT'',''LEGACYUNKNOWN'',''GEMINILEGACY''',
            N'SOURCETYPEIN''DECISIONSUPPORT'',''GEMINILEGACY'',''LEGACYUNKNOWN''',
            N'SOURCETYPEIN''GEMINILEGACY'',''LEGACYUNKNOWN'',''DECISIONSUPPORT''',
            N'SOURCETYPEIN''GEMINILEGACY'',''DECISIONSUPPORT'',''LEGACYUNKNOWN'''
        )
        BEGIN
            SET @IsWhitelisted = 1;
        END;

        -- 6. Thuật toán Structural Token Reduction tổng quát:
        -- Thay thế từng mệnh đề hợp lệ bằng một sentinel token định danh «VALID_ST»
        DECLARE @SentinelToken NVARCHAR(50) = N'«VALID_ST»';
        DECLARE @WorkCheckDef NVARCHAR(MAX) = @NormCheckDef;

        SET @WorkCheckDef = REPLACE(@WorkCheckDef, N'SOURCETYPE=''LEGACYUNKNOWN''', @SentinelToken);
        SET @WorkCheckDef = REPLACE(@WorkCheckDef, N'SOURCETYPE=''DECISIONSUPPORT''', @SentinelToken);
        SET @WorkCheckDef = REPLACE(@WorkCheckDef, N'SOURCETYPE=''GEMINILEGACY''', @SentinelToken);

        SET @WorkCheckDef = REPLACE(@WorkCheckDef, N'SOURCETYPEIN''LEGACYUNKNOWN'',''DECISIONSUPPORT'',''GEMINILEGACY''', @SentinelToken);
        SET @WorkCheckDef = REPLACE(@WorkCheckDef, N'SOURCETYPEIN''LEGACYUNKNOWN'',''GEMINILEGACY'',''DECISIONSUPPORT''', @SentinelToken);
        SET @WorkCheckDef = REPLACE(@WorkCheckDef, N'SOURCETYPEIN''DECISIONSUPPORT'',''LEGACYUNKNOWN'',''GEMINILEGACY''', @SentinelToken);
        SET @WorkCheckDef = REPLACE(@WorkCheckDef, N'SOURCETYPEIN''DECISIONSUPPORT'',''GEMINILEGACY'',''LEGACYUNKNOWN''', @SentinelToken);
        SET @WorkCheckDef = REPLACE(@WorkCheckDef, N'SOURCETYPEIN''GEMINILEGACY'',''LEGACYUNKNOWN'',''DECISIONSUPPORT''', @SentinelToken);
        SET @WorkCheckDef = REPLACE(@WorkCheckDef, N'SOURCETYPEIN''GEMINILEGACY'',''DECISIONSUPPORT'',''LEGACYUNKNOWN''', @SentinelToken);

        -- Thu gọn cấu trúc nhị phân «VALID_ST»OR«VALID_ST» bằng vòng lặp WHILE tổng quát (không dùng 2 lệnh REPLACE lặp lại)
        DECLARE @AdjacentSentinels NVARCHAR(100) = @SentinelToken + N'OR' + @SentinelToken;
        WHILE CHARINDEX(@AdjacentSentinels, @WorkCheckDef) > 0
        BEGIN
            SET @WorkCheckDef = REPLACE(@WorkCheckDef, @AdjacentSentinels, @SentinelToken);
        END;

        -- Kiểm tra kết quả thu gọn:
        -- Biểu thức bắt buộc phải rút gọn hoàn toàn về đúng duy nhất 1 sentinel VÀ phải được chứng minh thuộc Whitelist
        IF @WorkCheckDef <> @SentinelToken OR @IsWhitelisted = 0
        BEGIN
            RAISERROR(N'ABORT: Check Constraint CK_SocialRecommendations_SourceType không thuộc các mẫu hợp lệ được whitelist hoặc chứa giá trị/điều kiện ngoài phạm vi cho phép. (Biểu thức không thể xác minh: %s)', 16, 1, @WorkCheckDef);
        END;
    END;

    -- 4.3 Index IX_SocialRecommendations_Dataset_Current: Kiểm tra toàn diện Key Ordinal và Included Columns riêng biệt
    IF EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_SocialRecommendations_Dataset_Current' AND object_id = OBJECT_ID(N'[dbo].[SocialRecommendations]'))
    BEGIN
        DECLARE @IdxIdRecCurrent INT = INDEXPROPERTY(OBJECT_ID(N'[dbo].[SocialRecommendations]'), N'IX_SocialRecommendations_Dataset_Current', 'IndexID');

        -- 0. Kiểm tra index là NON-UNIQUE (is_unique = 0) để cho phép nhiều recommendation trên cùng dataset
        IF EXISTS (
            SELECT 1 FROM sys.indexes 
            WHERE object_id = OBJECT_ID(N'[dbo].[SocialRecommendations]') 
              AND name = N'IX_SocialRecommendations_Dataset_Current' 
              AND is_unique = 1
        )
        BEGIN
            RAISERROR(N'ABORT: Index IX_SocialRecommendations_Dataset_Current bị cấu hình nhầm thành UNIQUE (yêu cầu NON-UNIQUE để cho phép nhiều recommendation trên cùng dataset).', 16, 1);
        END;

        -- 1. Kiểm tra chính xác 3 key columns, đúng thứ tự key_ordinal, phân biệt rõ key_ordinal > 0 và is_included_column = 0, không thừa key column
        IF (SELECT COUNT(*) FROM sys.index_columns ic
            INNER JOIN sys.columns c ON ic.object_id = c.object_id AND ic.column_id = c.column_id
            WHERE ic.object_id = OBJECT_ID(N'[dbo].[SocialRecommendations]')
              AND ic.index_id = @IdxIdRecCurrent
              AND ic.is_included_column = 0
              AND ic.key_ordinal > 0
              AND ((ic.key_ordinal = 1 AND c.name = N'DatasetID')
                OR (ic.key_ordinal = 2 AND c.name = N'IsCurrent')
                OR (ic.key_ordinal = 3 AND c.name = N'SourceType'))
        ) <> 3
        OR (SELECT COUNT(*) FROM sys.index_columns WHERE object_id = OBJECT_ID(N'[dbo].[SocialRecommendations]') AND index_id = @IdxIdRecCurrent AND is_included_column = 0 AND key_ordinal > 0) <> 3
        BEGIN
            RAISERROR(N'ABORT: Index IX_SocialRecommendations_Dataset_Current sai cấu trúc cột khóa (yêu cầu đúng 3 key columns theo thứ tự key_ordinal: 1=DatasetID, 2=IsCurrent, 3=SourceType; không thừa key column).', 16, 1);
        END;

        -- 2. Kiểm tra riêng biệt 6 cột INCLUDE với is_included_column = 1, không thừa bất kỳ cột INCLUDE nào khác
        IF (SELECT COUNT(*) FROM sys.index_columns ic
            INNER JOIN sys.columns c ON ic.object_id = c.object_id AND ic.column_id = c.column_id
            WHERE ic.object_id = OBJECT_ID(N'[dbo].[SocialRecommendations]')
              AND ic.index_id = @IdxIdRecCurrent
              AND ic.is_included_column = 1
              AND c.name IN (N'RecommendationID', N'Title', N'Priority', N'TargetDepartment', N'Confidence', N'DecisionSupportID')
        ) <> 6
        OR (SELECT COUNT(*) FROM sys.index_columns WHERE object_id = OBJECT_ID(N'[dbo].[SocialRecommendations]') AND index_id = @IdxIdRecCurrent AND is_included_column = 1) <> 6
        BEGIN
            RAISERROR(N'ABORT: Index IX_SocialRecommendations_Dataset_Current sai cấu trúc cột INCLUDE (yêu cầu đúng 6 included columns: RecommendationID, Title, Priority, TargetDepartment, Confidence, DecisionSupportID; không thừa cột).', 16, 1);
        END;
    END;

    PRINT N'[4/6] Kiểm tra cấu trúc ràng buộc và chỉ mục SocialRecommendations: ĐẠT YÊU CẦU.';

    -- ---------------------------------------------------------------------------------
    -- 5. KẾT LUẬN PRE-FLIGHT HOẶC THỰC THI APPLY
    -- ---------------------------------------------------------------------------------
    IF @Mode IN (N'PREFLIGHT', N'DRY-RUN')
    BEGIN
        PRINT N'';
        PRINT N'================================================================================';
        PRINT N' KẾT QUẢ KIỂM TRA TĨNH (PREFLIGHT / DRY-RUN): THÀNH CÔNG RỰC RỠ!';
        PRINT N'================================================================================';
        PRINT N'- Cơ sở dữ liệu mục tiêu: ' + DB_NAME();
        PRINT N'- Số bản ghi SocialRecommendations hiện có: ' + CAST(@RecCountPreflight AS NVARCHAR(10));
        PRINT N'- Cột SourceType đã tồn tại: ' + CASE WHEN @SourceTypeColExistedPreflight = 1 THEN N'CÓ (Kịch bản Re-run Idempotent)' ELSE N'CHƯA (Kịch bản Chạy lần đầu)' END;
        PRINT N'- Hành động dự kiến khi APPLY:';
        IF OBJECT_ID(N'[dbo].[SocialDecisionSupport]', N'U') IS NULL
            PRINT N'  + Tạo mới bảng [dbo].[SocialDecisionSupport] (12 cột chuẩn, PK Clustered).';
        ELSE
            PRINT N'  + Bổ sung các cột/ràng buộc còn thiếu trong [dbo].[SocialDecisionSupport] (nếu có).';
        PRINT N'  + Tạo khóa ngoại FK_SocialDecisionSupport_Dataset (ON DELETE NO ACTION).';
        PRINT N'  + Tạo khóa ngoại FK_SocialDecisionSupport_PriorDataset (ON DELETE NO ACTION).';
        PRINT N'  + Tạo ràng buộc Unique UQ_SocialDecisionSupport_Dataset_Version.';
        PRINT N'  + Tạo Filtered Unique Index UQ_SocialDecisionSupport_Dataset_Current (WHERE IsCurrent = 1).';
        PRINT N'  + Bổ sung các cột Persistence còn thiếu vào [dbo].[SocialRecommendations] (nếu có):';
        PRINT N'      * Rationale (NVARCHAR(MAX))';
        PRINT N'      * EvidenceJSON (NVARCHAR(MAX))';
        PRINT N'      * EvidenceCitations (NVARCHAR(MAX))';
        PRINT N'      * NeedsHumanConfirmation (BIT DEFAULT 0)';
        PRINT N'      * HumanConfirmationReason (NVARCHAR(1000))';
        PRINT N'      * IsCurrent (BIT DEFAULT 1)';
        PRINT N'      * SourceType (NVARCHAR(50) DEFAULT ''LegacyUnknown'')';
        PRINT N'      * DecisionSupportID (INT NULL)';
        PRINT N'  + Tạo Check Constraint CK_SocialRecommendations_SourceType.';
        PRINT N'  + Tạo khóa ngoại FK_SocialRecommendations_SocialDecisionSupport (ON DELETE NO ACTION).';
        PRINT N'  + Tạo chỉ mục IX_SocialRecommendations_Dataset_Current tối ưu truy vấn.';
        PRINT N'--------------------------------------------------------------------------------';
        PRINT N'LƯU Ý: Đây là chế độ DRY-RUN. CSDL KHÔNG CÓ BẤT KỲ THAY ĐỔI NÀO.';
        PRINT N'Để thực hiện nâng cấp thực tế, thay đổi biến cấu hình:';
        PRINT N'    DECLARE @Mode NVARCHAR(20) = N''APPLY'';';
        PRINT N'================================================================================';
        RETURN;
    END;

    -- =================================================================================
    -- BẮT ĐẦU CHẾ ĐỘ THỰC THI: APPLY MIGRATION (TRANSACTION & CONCURRENCY CONTROLLED)
    -- =================================================================================
    PRINT N'[5/6] Bắt đầu thực thi áp dụng Migration vào CSDL...';
    BEGIN TRANSACTION;

    -- 0. TUẦN TỰ HÓA CÁC PHIÊN MIGRATION (APPLICATION LOCK EXCLUSIVE)
    -- Ngăn chặn triệt để nhiều phiên chạy cùng script migration đồng thời trên CSDL
    DECLARE @AppLockResult INT = 0;
    EXEC @AppLockResult = sp_getapplock
        @Resource    = N'Migration_Phase_2_1_Decision_Support_Persistence',
        @LockMode    = N'Exclusive',
        @LockOwner   = N'Transaction',
        @LockTimeout = 15000; -- Timeout 15,000 ms (15 giây)

    IF @AppLockResult < 0
    BEGIN
        DECLARE @AppLockErrMsg NVARCHAR(500);
        SET @AppLockErrMsg = CASE @AppLockResult
            WHEN -1 THEN N'ABORT (Concurrency): Yêu cầu Application Lock bị TIMEOUT (15s). Đang có một phiên Migration khác đang chạy trên CSDL!'
            WHEN -2 THEN N'ABORT (Concurrency): Yêu cầu Application Lock bị CANCELLED do session bị hủy hoặc ngắt kết nối.'
            WHEN -3 THEN N'ABORT (Concurrency): Yêu cầu Application Lock bị chọn làm DEADLOCK VICTIM bởi SQL Server Lock Manager.'
            WHEN -999 THEN N'ABORT (Concurrency): Lỗi tham số cấu hình hoặc lỗi nội bộ trong thủ tục sp_getapplock.'
            ELSE N'ABORT (Concurrency): Không thể lấy Application Lock (Mã lỗi sp_getapplock: ' + CAST(@AppLockResult AS NVARCHAR(10)) + N').'
        END;
        RAISERROR(@AppLockErrMsg, 16, 1);
    END;
    PRINT N'  -> Đã xác lập Application Lock độc quyền (Resource: Migration_Phase_2_1_Decision_Support_Persistence).';

    -- KIỂM SOÁT ĐỒNG THỜI & TUẦN TỰ HÓA KHÓA THỨ BẬC (TOP-DOWN LOCK ORDERING ĐỂ PHÒNG NGỪA DEADLOCK)
    -- Thứ tự lấy khóa: SocialDatasets (Bảng gốc) -> SocialDecisionSupport (Bảng trung gian) -> SocialRecommendations (Bảng chi tiết)

    -- 1. Tuần tự hóa bảng gốc SocialDatasets (khóa Shared Table Lock giữ đến hết transaction)
    -- Ngăn chặn xóa hoặc sửa DatasetID tham chiếu trong quá trình tạo khóa ngoại, nhưng vẫn cho phép đọc đồng thời
    DECLARE @SyncDatasetDummy INT = 0;
    SELECT TOP 1 @SyncDatasetDummy = 1 FROM [dbo].[SocialDatasets] WITH (TABLOCK, HOLDLOCK);

    -- 2. Tuần tự hóa bảng trung gian SocialDecisionSupport (khóa Exclusive Table Lock nếu bảng đã tồn tại)
    -- Ngăn chặn chèn/sửa đồng thời các bản ghi DatasetID, Version hoặc IsCurrent vi phạm unique index
    IF OBJECT_ID(N'[dbo].[SocialDecisionSupport]', N'U') IS NOT NULL
    BEGIN
        DECLARE @SyncSdsDummy INT = 0;
        SELECT TOP 1 @SyncSdsDummy = 1 FROM [dbo].[SocialDecisionSupport] WITH (TABLOCKX);
    END;

    -- 3. Tuần tự hóa bảng chi tiết SocialRecommendations và lấy baseline fingerprint với TABLOCKX
    DECLARE @SourceTypeColExisted BIT = 0;
    IF COL_LENGTH(N'[dbo].[SocialRecommendations]', N'SourceType') IS NOT NULL
        SET @SourceTypeColExisted = 1;

    DECLARE @RecCountBefore INT = 0;
    SELECT @RecCountBefore = COUNT(*) FROM [dbo].[SocialRecommendations] WITH (TABLOCKX);

    DECLARE @ChecksumBefore INT = 0;
    SELECT @ChecksumBefore = ISNULL(CHECKSUM_AGG(BINARY_CHECKSUM([RecommendationID], [DatasetID], [Title], [Priority])), 0)
    FROM [dbo].[SocialRecommendations] WITH (TABLOCKX);

    DECLARE @MinRecIdBefore INT = 0, @MaxRecIdBefore INT = 0;
    SELECT @MinRecIdBefore = ISNULL(MIN([RecommendationID]), 0),
           @MaxRecIdBefore = ISNULL(MAX([RecommendationID]), 0)
    FROM [dbo].[SocialRecommendations] WITH (TABLOCKX);

    -- A. TẠO HOẶC CẬP NHẬT BẢNG SocialDecisionSupport
    IF OBJECT_ID(N'[dbo].[SocialDecisionSupport]', N'U') IS NULL
    BEGIN
        CREATE TABLE [dbo].[SocialDecisionSupport] (
            [DecisionSupportID]     INT IDENTITY(1,1) NOT NULL,
            [DatasetID]             INT NOT NULL,
            [PriorDatasetID]        INT NULL,
            [DecisionSupportJSON]   NVARCHAR(MAX) NOT NULL,
            [TotalDecisions]        INT NOT NULL CONSTRAINT DF_SocialDecisionSupport_TotalDecisions DEFAULT 0,
            [RequiresReviewCount]   INT NOT NULL CONSTRAINT DF_SocialDecisionSupport_RequiresReviewCount DEFAULT 0,
            [Reliability]           NVARCHAR(20) NOT NULL CONSTRAINT DF_SocialDecisionSupport_Reliability DEFAULT N'Medium',
            [HasPriorData]          BIT NOT NULL CONSTRAINT DF_SocialDecisionSupport_HasPriorData DEFAULT 0,
            [VolumeGrowthRate]      FLOAT NULL,
            [Version]               INT NOT NULL CONSTRAINT DF_SocialDecisionSupport_Version DEFAULT 1,
            [IsCurrent]             BIT NOT NULL CONSTRAINT DF_SocialDecisionSupport_IsCurrent DEFAULT 1,
            [AnalyzedAt]            DATETIME NOT NULL CONSTRAINT DF_SocialDecisionSupport_AnalyzedAt DEFAULT GETDATE(),

            CONSTRAINT [PK_SocialDecisionSupport] PRIMARY KEY CLUSTERED ([DecisionSupportID] ASC)
        );
        PRINT N'  -> Đã tạo mới bảng dbo.SocialDecisionSupport.';
    END;

    -- Bổ sung độc lập từng cột (trong trường hợp bảng tạo dở dang từ trước)
    IF COL_LENGTH(N'[dbo].[SocialDecisionSupport]', N'PriorDatasetID') IS NULL
    BEGIN
        ALTER TABLE [dbo].[SocialDecisionSupport] ADD [PriorDatasetID] INT NULL;
        PRINT N'  -> Đã bổ sung cột PriorDatasetID vào SocialDecisionSupport.';
    END;

    IF COL_LENGTH(N'[dbo].[SocialDecisionSupport]', N'DecisionSupportJSON') IS NULL
    BEGIN
        ALTER TABLE [dbo].[SocialDecisionSupport] ADD [DecisionSupportJSON] NVARCHAR(MAX) NOT NULL CONSTRAINT DF_SocialDecisionSupport_JSON_Temp DEFAULT N'{}';
        PRINT N'  -> Đã bổ sung cột DecisionSupportJSON vào SocialDecisionSupport.';
    END;

    IF COL_LENGTH(N'[dbo].[SocialDecisionSupport]', N'TotalDecisions') IS NULL
    BEGIN
        ALTER TABLE [dbo].[SocialDecisionSupport] ADD [TotalDecisions] INT NOT NULL CONSTRAINT DF_SocialDecisionSupport_TotalDecisions DEFAULT 0;
        PRINT N'  -> Đã bổ sung cột TotalDecisions vào SocialDecisionSupport.';
    END;

    IF COL_LENGTH(N'[dbo].[SocialDecisionSupport]', N'RequiresReviewCount') IS NULL
    BEGIN
        ALTER TABLE [dbo].[SocialDecisionSupport] ADD [RequiresReviewCount] INT NOT NULL CONSTRAINT DF_SocialDecisionSupport_RequiresReviewCount DEFAULT 0;
        PRINT N'  -> Đã bổ sung cột RequiresReviewCount vào SocialDecisionSupport.';
    END;

    IF COL_LENGTH(N'[dbo].[SocialDecisionSupport]', N'Reliability') IS NULL
    BEGIN
        ALTER TABLE [dbo].[SocialDecisionSupport] ADD [Reliability] NVARCHAR(20) NOT NULL CONSTRAINT DF_SocialDecisionSupport_Reliability DEFAULT N'Medium';
        PRINT N'  -> Đã bổ sung cột Reliability vào SocialDecisionSupport.';
    END;

    IF COL_LENGTH(N'[dbo].[SocialDecisionSupport]', N'HasPriorData') IS NULL
    BEGIN
        ALTER TABLE [dbo].[SocialDecisionSupport] ADD [HasPriorData] BIT NOT NULL CONSTRAINT DF_SocialDecisionSupport_HasPriorData DEFAULT 0;
        PRINT N'  -> Đã bổ sung cột HasPriorData vào SocialDecisionSupport.';
    END;

    IF COL_LENGTH(N'[dbo].[SocialDecisionSupport]', N'VolumeGrowthRate') IS NULL
    BEGIN
        ALTER TABLE [dbo].[SocialDecisionSupport] ADD [VolumeGrowthRate] FLOAT NULL;
        PRINT N'  -> Đã bổ sung cột VolumeGrowthRate vào SocialDecisionSupport.';
    END;

    IF COL_LENGTH(N'[dbo].[SocialDecisionSupport]', N'Version') IS NULL
    BEGIN
        ALTER TABLE [dbo].[SocialDecisionSupport] ADD [Version] INT NOT NULL CONSTRAINT DF_SocialDecisionSupport_Version DEFAULT 1;
        PRINT N'  -> Đã bổ sung cột Version vào SocialDecisionSupport.';
    END;

    -- Bổ sung IsCurrent có kiểm soát an toàn dữ liệu (ngăn chặn xung đột Filtered Unique Index)
    IF COL_LENGTH(N'[dbo].[SocialDecisionSupport]', N'IsCurrent') IS NULL
    BEGIN
        DECLARE @PreExistingSdsRows INT = 0;
        SELECT @PreExistingSdsRows = COUNT(*) FROM [dbo].[SocialDecisionSupport];
        IF @PreExistingSdsRows > 0
        BEGIN
            DECLARE @MultiDatasetCheck INT = 0;
            SELECT @MultiDatasetCheck = COUNT(*) FROM (
                SELECT [DatasetID] FROM [dbo].[SocialDecisionSupport] GROUP BY [DatasetID] HAVING COUNT(*) > 1
            ) t_chk;

            IF @MultiDatasetCheck > 0
            BEGIN
                RAISERROR(N'ABORT: Không thể tự động bổ sung IsCurrent = 1 vì bảng SocialDecisionSupport có nhiều bản ghi trên cùng DatasetID. Sẽ vi phạm Filtered Unique Index! Yêu cầu DBA can thiệp.', 16, 1);
            END;
        END;

        ALTER TABLE [dbo].[SocialDecisionSupport] ADD [IsCurrent] BIT NOT NULL CONSTRAINT DF_SocialDecisionSupport_IsCurrent DEFAULT 1;
        PRINT N'  -> Đã bổ sung cột IsCurrent vào SocialDecisionSupport.';
    END;

    IF COL_LENGTH(N'[dbo].[SocialDecisionSupport]', N'AnalyzedAt') IS NULL
    BEGIN
        ALTER TABLE [dbo].[SocialDecisionSupport] ADD [AnalyzedAt] DATETIME NOT NULL CONSTRAINT DF_SocialDecisionSupport_AnalyzedAt DEFAULT GETDATE();
        PRINT N'  -> Đã bổ sung cột AnalyzedAt vào SocialDecisionSupport.';
    END;

    -- B. TẠO KHÓA NGOẠI VÀ RÀNG BUỘC CHO SocialDecisionSupport
    IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = N'FK_SocialDecisionSupport_Dataset')
    BEGIN
        ALTER TABLE [dbo].[SocialDecisionSupport]
        ADD CONSTRAINT [FK_SocialDecisionSupport_Dataset]
            FOREIGN KEY ([DatasetID]) REFERENCES [dbo].[SocialDatasets] ([DatasetID]) ON DELETE NO ACTION;
        PRINT N'  -> Đã tạo khóa ngoại FK_SocialDecisionSupport_Dataset (ON DELETE NO ACTION).';
    END;

    IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = N'FK_SocialDecisionSupport_PriorDataset')
    BEGIN
        ALTER TABLE [dbo].[SocialDecisionSupport]
        ADD CONSTRAINT [FK_SocialDecisionSupport_PriorDataset]
            FOREIGN KEY ([PriorDatasetID]) REFERENCES [dbo].[SocialDatasets] ([DatasetID]) ON DELETE NO ACTION;
        PRINT N'  -> Đã tạo khóa ngoại FK_SocialDecisionSupport_PriorDataset (ON DELETE NO ACTION).';
    END;

    IF NOT EXISTS (SELECT 1 FROM sys.key_constraints WHERE name = N'UQ_SocialDecisionSupport_Dataset_Version')
    BEGIN
        EXEC sp_executesql N'
            ALTER TABLE [dbo].[SocialDecisionSupport]
            ADD CONSTRAINT [UQ_SocialDecisionSupport_Dataset_Version] 
                UNIQUE ([DatasetID], [Version]);
        ';
        PRINT N'  -> Đã tạo ràng buộc Unique UQ_SocialDecisionSupport_Dataset_Version.';
    END;

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'UQ_SocialDecisionSupport_Dataset_Current' AND object_id = OBJECT_ID(N'[dbo].[SocialDecisionSupport]'))
    BEGIN
        EXEC sp_executesql N'
            CREATE UNIQUE NONCLUSTERED INDEX [UQ_SocialDecisionSupport_Dataset_Current]
            ON [dbo].[SocialDecisionSupport] ([DatasetID])
            INCLUDE ([DecisionSupportID], [Version], [AnalyzedAt])
            WHERE [IsCurrent] = 1;
        ';
        PRINT N'  -> Đã tạo Filtered Unique Index UQ_SocialDecisionSupport_Dataset_Current (WHERE IsCurrent = 1).';
    END;

    -- C. BỔ SUNG CỘT CHO BẢNG SocialRecommendations
    IF COL_LENGTH(N'[dbo].[SocialRecommendations]', N'Rationale') IS NULL
    BEGIN
        ALTER TABLE [dbo].[SocialRecommendations] ADD [Rationale] NVARCHAR(MAX) NULL;
        PRINT N'  -> Đã bổ sung cột Rationale vào SocialRecommendations.';
    END;

    IF COL_LENGTH(N'[dbo].[SocialRecommendations]', N'EvidenceJSON') IS NULL
    BEGIN
        ALTER TABLE [dbo].[SocialRecommendations] ADD [EvidenceJSON] NVARCHAR(MAX) NULL;
        PRINT N'  -> Đã bổ sung cột EvidenceJSON vào SocialRecommendations.';
    END;

    IF COL_LENGTH(N'[dbo].[SocialRecommendations]', N'EvidenceCitations') IS NULL
    BEGIN
        ALTER TABLE [dbo].[SocialRecommendations] ADD [EvidenceCitations] NVARCHAR(MAX) NULL;
        PRINT N'  -> Đã bổ sung cột EvidenceCitations vào SocialRecommendations.';
    END;

    IF COL_LENGTH(N'[dbo].[SocialRecommendations]', N'NeedsHumanConfirmation') IS NULL
    BEGIN
        ALTER TABLE [dbo].[SocialRecommendations] ADD [NeedsHumanConfirmation] BIT NOT NULL CONSTRAINT DF_SocialRecommendations_NeedsHumanConfirmation DEFAULT 0;
        PRINT N'  -> Đã bổ sung cột NeedsHumanConfirmation vào SocialRecommendations.';
    END;

    IF COL_LENGTH(N'[dbo].[SocialRecommendations]', N'HumanConfirmationReason') IS NULL
    BEGIN
        ALTER TABLE [dbo].[SocialRecommendations] ADD [HumanConfirmationReason] NVARCHAR(1000) NULL;
        PRINT N'  -> Đã bổ sung cột HumanConfirmationReason vào SocialRecommendations.';
    END;

    IF COL_LENGTH(N'[dbo].[SocialRecommendations]', N'IsCurrent') IS NULL
    BEGIN
        ALTER TABLE [dbo].[SocialRecommendations] ADD [IsCurrent] BIT NOT NULL CONSTRAINT DF_SocialRecommendations_IsCurrent DEFAULT 1;
        PRINT N'  -> Đã bổ sung cột IsCurrent vào SocialRecommendations.';
    END;

    -- Bổ sung SourceType với mặc định LegacyUnknown (chỉ chạy khi cột chưa tồn tại)
    IF COL_LENGTH(N'[dbo].[SocialRecommendations]', N'SourceType') IS NULL
    BEGIN
        ALTER TABLE [dbo].[SocialRecommendations] ADD [SourceType] NVARCHAR(50) NOT NULL CONSTRAINT DF_SocialRecommendations_SourceType DEFAULT N'LegacyUnknown';
        PRINT N'  -> Đã bổ sung cột SourceType với mặc định LegacyUnknown vào SocialRecommendations.';
    END;

    -- Check Constraint kiểm soát các giá trị hợp lệ của SourceType
    IF NOT EXISTS (
        SELECT 1 FROM sys.check_constraints 
        WHERE name = N'CK_SocialRecommendations_SourceType' 
          AND parent_object_id = OBJECT_ID(N'[dbo].[SocialRecommendations]')
    )
    BEGIN
        EXEC sp_executesql N'
            ALTER TABLE [dbo].[SocialRecommendations] WITH CHECK
            ADD CONSTRAINT [CK_SocialRecommendations_SourceType]
                CHECK ([SourceType] IN (N''LegacyUnknown'', N''DecisionSupport'', N''GeminiLegacy''));
        ';
        PRINT N'  -> Đã tạo Check Constraint CK_SocialRecommendations_SourceType.';
    END;

    IF COL_LENGTH(N'[dbo].[SocialRecommendations]', N'DecisionSupportID') IS NULL
    BEGIN
        ALTER TABLE [dbo].[SocialRecommendations] ADD [DecisionSupportID] INT NULL;
        PRINT N'  -> Đã bổ sung cột DecisionSupportID vào SocialRecommendations.';
    END;

    -- D. TẠO KHÓA NGOẠI VÀ CHỈ MỤC CHO SocialRecommendations
    IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = N'FK_SocialRecommendations_SocialDecisionSupport')
    BEGIN
        EXEC sp_executesql N'
            ALTER TABLE [dbo].[SocialRecommendations]
            ADD CONSTRAINT [FK_SocialRecommendations_SocialDecisionSupport]
                FOREIGN KEY ([DecisionSupportID]) REFERENCES [dbo].[SocialDecisionSupport] ([DecisionSupportID]) ON DELETE NO ACTION;
        ';
        PRINT N'  -> Đã tạo khóa ngoại FK_SocialRecommendations_SocialDecisionSupport (ON DELETE NO ACTION).';
    END;

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_SocialRecommendations_Dataset_Current' AND object_id = OBJECT_ID(N'[dbo].[SocialRecommendations]'))
    BEGIN
        EXEC sp_executesql N'
            CREATE NONCLUSTERED INDEX [IX_SocialRecommendations_Dataset_Current]
            ON [dbo].[SocialRecommendations] ([DatasetID], [IsCurrent], [SourceType])
            INCLUDE ([RecommendationID], [Title], [Priority], [TargetDepartment], [Confidence], [DecisionSupportID]);
        ';
        PRINT N'  -> Đã tạo chỉ mục tối ưu IX_SocialRecommendations_Dataset_Current.';
    END;

    -- E. KIỂM TRA BẢO TOÀN DỮ LIỆU ĐA CHIỀU SAU KHI APPLY (DEEP INTEGRITY VALIDATION)
    PRINT N'[6/6] Thực thi kiểm tra bảo toàn dữ liệu đa chiều (Deep Integrity Check)...';

    -- 1. Đối chiếu tổng số dòng (Khóa TABLOCKX bảo đảm không bị ghi đồng thời làm lệch)
    DECLARE @RecCountAfter INT = 0;
    SELECT @RecCountAfter = COUNT(*) FROM [dbo].[SocialRecommendations];

    IF @RecCountAfter <> @RecCountBefore
    BEGIN
        RAISERROR(N'ABORT: Số dòng trong SocialRecommendations trước và sau migration không khớp (%d vs %d). Dữ liệu bị thay đổi bất thường!', 16, 1, @RecCountBefore, @RecCountAfter);
    END;

    -- 2. Đối chiếu dải khóa chính MIN và MAX
    DECLARE @MinRecIdAfter INT = 0, @MaxRecIdAfter INT = 0;
    SELECT @MinRecIdAfter = ISNULL(MIN([RecommendationID]), 0),
           @MaxRecIdAfter = ISNULL(MAX([RecommendationID]), 0)
    FROM [dbo].[SocialRecommendations];

    IF @MinRecIdBefore <> @MinRecIdAfter OR @MaxRecIdBefore <> @MaxRecIdAfter
    BEGIN
        RAISERROR(N'ABORT: Dải RecommendationID (MIN/MAX: %d..%d vs %d..%d) bị biến đổi sau migration! Nguy cơ bản ghi bị xóa hoặc thay thế.', 16, 1, @MinRecIdBefore, @MaxRecIdBefore, @MinRecIdAfter, @MaxRecIdAfter);
    END;

    -- 3. Đối chiếu Checksum nội dung legacy (Heuristic validation phát hiện biến đổi cột)
    DECLARE @ChecksumAfter INT = 0;
    SELECT @ChecksumAfter = ISNULL(CHECKSUM_AGG(BINARY_CHECKSUM([RecommendationID], [DatasetID], [Title], [Priority])), 0)
    FROM [dbo].[SocialRecommendations];

    IF @ChecksumBefore <> @ChecksumAfter
    BEGIN
        RAISERROR(N'ABORT: Checksum nội dung (RecommendationID, DatasetID, Title, Priority) của SocialRecommendations bị sai lệch sau migration (%d vs %d)!', 16, 1, @ChecksumBefore, @ChecksumAfter);
    END;

    -- 4. Kiểm tra SourceType hợp lệ và không NULL trên toàn bảng
    DECLARE @InvalidSourceCount INT = 0;
    EXEC sp_executesql N'
        SELECT @cnt = COUNT(*) 
        FROM [dbo].[SocialRecommendations] 
        WHERE [SourceType] IS NULL OR [SourceType] NOT IN (N''LegacyUnknown'', N''DecisionSupport'', N''GeminiLegacy'');
    ', N'@cnt INT OUTPUT', @cnt = @InvalidSourceCount OUTPUT;

    IF @InvalidSourceCount > 0
    BEGIN
        RAISERROR(N'ABORT: Phát hiện %d bản ghi có SourceType không hợp lệ trong SocialRecommendations!', 16, 1, @InvalidSourceCount);
    END;

    -- 5. HẬU KIỂM PHÂN LOẠI DỮ LIỆU ĐA TÌNH HUỐNG (IDEMPOTENT & MULTI-SOURCE AWARE)
    IF @SourceTypeColExisted = 0
    BEGIN
        -- KỊCH BẢN CHẠY LẦN ĐẦU: Toàn bộ bản ghi hiện hữu trong bảng bắt buộc là LegacyUnknown
        DECLARE @NonLegacyFirstRunCount INT = 0;
        EXEC sp_executesql N'
            SELECT @cnt = COUNT(*) 
            FROM [dbo].[SocialRecommendations] 
            WHERE [SourceType] <> N''LegacyUnknown'' OR [IsCurrent] <> 1 OR [DecisionSupportID] IS NOT NULL;
        ', N'@cnt INT OUTPUT', @cnt = @NonLegacyFirstRunCount OUTPUT;

        IF @NonLegacyFirstRunCount > 0
        BEGIN
            RAISERROR(N'ABORT (First Run): Có %d bản ghi cũ không được gán đúng LegacyUnknown, IsCurrent=1, DecisionSupportID=NULL!', 16, 1, @NonLegacyFirstRunCount);
        END;
    END
    ELSE
    BEGIN
        -- KỊCH BẢN CHẠY LẠI (RE-RUN IDEMPOTENT): Bảng đã chứa hỗn hợp LegacyUnknown, DecisionSupport, GeminiLegacy
        -- 5.1. Bản ghi DecisionSupport bắt buộc phải có DecisionSupportID hợp lệ tồn tại trong SocialDecisionSupport
        DECLARE @OrphanDsRecCount INT = 0;
        EXEC sp_executesql N'
            SELECT @cnt = COUNT(*) 
            FROM [dbo].[SocialRecommendations] r
            WHERE r.[SourceType] = N''DecisionSupport''
              AND (r.[DecisionSupportID] IS NULL 
                   OR NOT EXISTS (SELECT 1 FROM [dbo].[SocialDecisionSupport] s WHERE s.[DecisionSupportID] = r.[DecisionSupportID]));
        ', N'@cnt INT OUTPUT', @cnt = @OrphanDsRecCount OUTPUT;

        IF @OrphanDsRecCount > 0
        BEGIN
            RAISERROR(N'ABORT (Re-run): Phát hiện %d bản ghi DecisionSupport không có liên kết DecisionSupportID hợp lệ!', 16, 1, @OrphanDsRecCount);
        END;

        -- 5.2. Bản ghi LegacyUnknown hoặc GeminiLegacy bắt buộc có DecisionSupportID IS NULL
        DECLARE @InvalidNonDsFkCount INT = 0;
        EXEC sp_executesql N'
            SELECT @cnt = COUNT(*) 
            FROM [dbo].[SocialRecommendations] 
            WHERE [SourceType] IN (N''LegacyUnknown'', N''GeminiLegacy'')
              AND [DecisionSupportID] IS NOT NULL;
        ', N'@cnt INT OUTPUT', @cnt = @InvalidNonDsFkCount OUTPUT;

        IF @InvalidNonDsFkCount > 0
        BEGIN
            RAISERROR(N'ABORT (Re-run): Phát hiện %d bản ghi LegacyUnknown hoặc GeminiLegacy mang DecisionSupportID khác NULL!', 16, 1, @InvalidNonDsFkCount);
        END;

        -- 5.3. Xác nhận chấp nhận cả hai trạng thái IsCurrent = 1 và IsCurrent = 0 (bản ghi lịch sử đã bị thay thế)
        PRINT N'  -> [Idempotent Re-run] Hậu kiểm thành công: Chấp nhận sự hiện diện hợp lệ của DecisionSupport, GeminiLegacy và các phiên IsCurrent = 0.';
    END;

    COMMIT TRANSACTION;

    PRINT N'';
    PRINT N'================================================================================';
    PRINT N' MIGRATION APPLY HOÀN TẤT THÀNH CÔNG RỰC RỠ!';
    PRINT N'================================================================================';
    PRINT N'- Tổng số bản ghi SocialRecommendations được bảo toàn: ' + CAST(@RecCountAfter AS NVARCHAR(10));
    PRINT N'- Heuristic Checksum dữ liệu gốc được bảo vệ: ' + CAST(@ChecksumAfter AS NVARCHAR(20));
    PRINT N'- Chế độ migration đã thực hiện: ' + CASE WHEN @SourceTypeColExisted = 0 THEN N'Lần đầu (All LegacyUnknown)' ELSE N'Lũy đẳng chạy lại (Idempotent Re-run)' END;
    PRINT N'- Đã xác thực Check Constraint CK_SocialRecommendations_SourceType kiểm soát giá trị hợp lệ.';
    PRINT N'- Bảng SocialDecisionSupport và toàn bộ chỉ mục đã sẵn sàng phục vụ Persistence.';
    PRINT N'================================================================================';

END TRY
BEGIN CATCH
    IF @@TRANCOUNT > 0
        ROLLBACK TRANSACTION;

    DECLARE @ErrNum INT = ERROR_NUMBER();
    DECLARE @ErrMsg NVARCHAR(4000) = ERROR_MESSAGE();
    DECLARE @ErrSeverity INT = ERROR_SEVERITY();
    DECLARE @ErrState INT = ERROR_STATE();
    DECLARE @ErrLine INT = ERROR_LINE();
    DECLARE @ErrProc NVARCHAR(128) = ISNULL(ERROR_PROCEDURE(), N'(Script)');

    -- Chuẩn hóa mức severity tối thiểu 11 và tối đa 18 (Tương thích SQL Server 2008 R2+)
    SET @ErrSeverity = CASE 
        WHEN @ErrSeverity < 11 THEN 16 
        WHEN @ErrSeverity > 18 THEN 16 
        ELSE @ErrSeverity 
    END;

    DECLARE @FullErrMsg NVARCHAR(4000);
    SET @FullErrMsg = N'>>> MIGRATION FAILED [Error ' + CAST(@ErrNum AS NVARCHAR(10)) 
        + N', Line ' + CAST(@ErrLine AS NVARCHAR(10)) 
        + N', Proc ' + @ErrProc + N']: ' + @ErrMsg;

    RAISERROR(@FullErrMsg, @ErrSeverity, @ErrState);
END CATCH;
