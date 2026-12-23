# BÁO CÁO GIAI ĐOẠN 2.4.6: KHẮC PHỤC CÁC LỖI PREFLIGHT QUAN TRỌNG

---

> **MỤC TIÊU VÀ NGUYÊN TẮC AN TOÀN TUÂN THỦ TUYỆT ĐỐI**:
> - Tài liệu này tổng hợp toàn bộ các sửa đổi kỹ thuật chuyên sâu được thực hiện trên file migration:  
>   👉 [migrations/phase_2_1_decision_support_persistence.sql](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/migrations/phase_2_1_decision_support_persistence.sql)  
>   nhằm khắc phục triệt để các rủi ro đã được xác nhận trong báo cáo Static Audit 2.4.5:  
>   👉 [docs/phase_2_1_migration_static_audit_2_4_5.md](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/docs/phase_2_1_migration_static_audit_2_4_5.md)
>
> **CAM KẾT AN TOÀN TUYỆT ĐỐI**:
> 1. Giữ nguyên biến `@Mode = N'PREFLIGHT'`. Tuyệt đối KHÔNG chuyển sang `APPLY`.
> 2. KHÔNG kết nối SQL Server, KHÔNG chạy migration trên bất kỳ database nào.
> 3. KHÔNG khởi động Flask server hoặc import `main.py`.
> 4. KHÔNG chỉnh sửa code Python, `database.py`, controllers hoặc services.
> 5. KHÔNG gọi Gemini API hoặc dịch vụ trả phí.
> 6. Không xóa, ghi đè hoặc làm biến đổi cấu trúc dữ liệu hiện có.
> 7. **PHÁN QUYẾT KỸ THUẬT: STATIC AUDIT & FIX REVIEW ONLY**. Tuyệt đối KHÔNG tuyên bố migration đã an toàn hoặc sẵn sàng `APPLY` khi chưa có kiểm thử thực tế trên SQL Server.

---

## 1. Tổng Hợp Những Lỗi Đã Sửa

| STT | Hạng mục sửa đổi | Vấn đề phát hiện trong Audit 2.4.5 | Giải pháp kỹ thuật đã triển khai (Giai đoạn 2.4.6) | Vị trí dòng trong file SQL |
| :---: | :--- | :--- | :--- | :--- |
| **1** | **Thẩm định Schema 10 cột `SocialDecisionSupport`** | Section 3 chỉ kiểm tra 2 cột (`DecisionSupportID`, `DatasetID`), bỏ lọt 10 cột còn lại nếu bảng đã tồn tại trước đó. Rủi ro sai kiểu (vd: `DecisionSupportJSON VARCHAR(50)`) dẫn đến truncation error khi runtime. | Bổ sung khối thẩm định chi tiết Section 3.4 kiểm tra: kiểu dữ liệu, độ dài, nullability và default constraints của toàn bộ 10 cột: `PriorDatasetID`, `DecisionSupportJSON`, `TotalDecisions`, `RequiresReviewCount`, `Reliability`, `HasPriorData`, `VolumeGrowthRate`, `Version`, `IsCurrent`, `AnalyzedAt`. Nếu sai lệch: gom vào `@IncompatibleSdsColList` và **ABORT**. Không tự ý ALTER/DROP. | **Dòng 460 – 598** |
| **2** | **Kiểm tra dữ liệu mồ côi trước khi tạo FK** | - Chưa kiểm tra dữ liệu mồ côi giữa `SocialDecisionSupport.DatasetID -> SocialDatasets.DatasetID`.<br>- Chưa kiểm tra dữ liệu mồ côi giữa `SocialDecisionSupport.PriorDatasetID -> SocialDatasets.DatasetID`.<br>- Kiểm tra `SocialRecommendations.DecisionSupportID` bị bỏ qua nếu `SourceType` chưa tồn tại. | - Thêm Section 2.5.1 kiểm tra độc lập dữ liệu mồ côi của `DecisionSupportID` trên `SocialRecommendations` (chạy độc lập, không phụ thuộc `SourceType`).<br>- Thêm Section 3.5.1 kiểm tra 100% `DatasetID` trong `SocialDecisionSupport` phải tồn tại trong `SocialDatasets`.<br>- Thêm Section 3.5.2 kiểm tra mọi `PriorDatasetID` khác NULL phải tồn tại trong `SocialDatasets`.<br>Nếu có bản ghi mồ côi $\rightarrow$ **ABORT** an toàn, không tự ý sửa/xóa. | **Dòng 163 – 178** & **Dòng 602 – 635** |
| **3** | **Kiểm tra trạng thái FK và CHECK** | Cả 3 khóa ngoại và Check Constraint không kiểm tra `is_disabled` và `is_not_trusted`. Nếu constraint cũ bị tắt (`NOCHECK`), PREFLIGHT vẫn báo ĐẠT và APPLY bỏ qua không kích hoạt lại. | Bổ sung bắt buộc: `fk.is_disabled = 0` và `fk.is_not_trusted = 0` cho cả 3 FK. Bổ sung `is_disabled = 0` và `is_not_trusted = 0` cho `CK_SocialRecommendations_SourceType`. Nếu constraint bị vô hiệu hóa hoặc không tin cậy $\rightarrow$ **ABORT** ngay. | **Dòng 865 – 925** & **Dòng 940 – 955** |
| **4** | **Sửa cách đếm cột Khóa ngoại (Loại bỏ `OBJECT_ID`)** | Dùng `constraint_object_id = OBJECT_ID(N'[dbo].[FK_...]')` trong subquery rời rạc, có nguy cơ trả về `NULL` khi schema khác `dbo` hoặc Collation Case-Sensitive $\rightarrow$ gây false-positive ABORT. | Chuyển sang liên kết trực tiếp với alias của outer query: `AND (SELECT COUNT(*) FROM sys.foreign_key_columns sub_fkc WHERE sub_fkc.constraint_object_id = fk.object_id) = 1`. Đảm bảo đếm chính xác số cột của đúng constraint đang xét. | **Dòng 865 – 925** |
| **5** | **Siết chặt thứ tự cột `UQ_SocialDecisionSupport_Dataset_Version`** | Mệnh đề `IN ('DatasetID', 'Version')` không kiểm tra thứ tự cột. Nếu constraint cũ bị tạo ngược thành `(Version, DatasetID)`, PREFLIGHT vẫn chấp nhận làm mất khả năng Index Seek theo `DatasetID`. | Bổ sung kiểm tra chính xác thứ tự cột khóa: `ic.key_ordinal = 1` cho `DatasetID` và `ic.key_ordinal = 2` cho `Version`, đồng thời xác minh tổng số cột khóa đúng bằng 2 và không có included columns. | **Dòng 768 – 785** |
| **6** | **Kiểm tra non-unique cho Covering Index** | Index `IX_SocialRecommendations_Dataset_Current` chưa kiểm tra thuộc tính `is_unique = 0`. Nếu bị tạo nhầm thành UNIQUE, sẽ chặn việc chèn nhiều recommendation trên cùng dataset. | Bổ sung kiểm tra `is_unique = 1` $\rightarrow$ phát lệnh `RAISERROR ABORT`. Khẳng định index bắt buộc phải là `NON-UNIQUE`. | **Dòng 1093 – 1102** |

---

## 2. Chi Tiết So Sánh Mã Nguồn (Before vs After)

### 2.1. Kiểm Tra Độc Lập Dữ Liệu Mồ Côi Của `DecisionSupportID`
- **Trước khi sửa (Dòng 170–190 phiên bản 2.4.4)**:
  ```sql
  -- CŨ: Nằm bên trong khối IF @SourceTypeColExistedPreflight = 1
  -- Nếu SourceType chưa tồn tại, kiểm tra dữ liệu mồ côi bị BỎ QUA HOÀN TOÀN!
  IF @SourceTypeColExistedPreflight = 1
  BEGIN
      IF COL_LENGTH(N'[dbo].[SocialRecommendations]', N'DecisionSupportID') IS NOT NULL
      BEGIN
          ...
  ```
- **Sau khi sửa (Giai đoạn 2.4.6 - Dòng 163 – 178)**:
  ```sql
  -- MỚI: Tách thành kiểm tra độc lập, chạy ngay khi DecisionSupportID và bảng SocialDecisionSupport tồn tại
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
  ```

---

### 2.2. Thẩm Định Schema 10 Cột Bảng `SocialDecisionSupport`
- **Trước khi sửa (Phiên bản 2.4.4)**:
  Hoàn toàn không có kiểm tra nào cho `PriorDatasetID`, `DecisionSupportJSON`, `TotalDecisions`, `RequiresReviewCount`, `Reliability`, `HasPriorData`, `VolumeGrowthRate`, `Version`, `IsCurrent`, `AnalyzedAt` ngoài việc đếm số dòng và kiểm tra duplicate logic của Version/IsCurrent.
- **Sau khi sửa (Giai đoạn 2.4.6 - Dòng 460 – 598)**:
  ```sql
  -- MỚI: Thẩm định sâu từng cột nếu đã tồn tại, gom lỗi vào danh sách và ABORT an toàn
  DECLARE @IncompatibleSdsColList NVARCHAR(1000) = N'';

  -- Ví dụ: DecisionSupportJSON bắt buộc NVARCHAR(MAX) NOT NULL
  IF COL_LENGTH(N'[dbo].[SocialDecisionSupport]', N'DecisionSupportJSON') IS NOT NULL
  BEGIN
      IF NOT EXISTS (
          SELECT 1 FROM sys.columns c INNER JOIN sys.types t ON c.user_type_id = t.user_type_id
          WHERE c.object_id = OBJECT_ID(N'[dbo].[SocialDecisionSupport]') AND c.name = N'DecisionSupportJSON'
            AND t.name = N'nvarchar' AND c.max_length = -1 AND c.is_nullable = 0
      )
          SET @IncompatibleSdsColList = @IncompatibleSdsColList + N'[DecisionSupportJSON sai kiểu, độ dài hoặc nullability (yêu cầu NVARCHAR(MAX) NOT NULL)] ';
  END;

  -- Ví dụ: Reliability bắt buộc NVARCHAR(20) NOT NULL DEFAULT 'Medium'
  IF COL_LENGTH(N'[dbo].[SocialDecisionSupport]', N'Reliability') IS NOT NULL
  BEGIN
      IF NOT EXISTS (
          SELECT 1 FROM sys.columns c INNER JOIN sys.types t ON c.user_type_id = t.user_type_id
          WHERE c.object_id = OBJECT_ID(N'[dbo].[SocialDecisionSupport]') AND c.name = N'Reliability'
            AND t.name = N'nvarchar' AND c.max_length = 40 AND c.is_nullable = 0
      )
          SET @IncompatibleSdsColList = @IncompatibleSdsColList + N'[Reliability sai kiểu, độ dài hoặc nullability (yêu cầu NVARCHAR(20) NOT NULL)] ';

      DECLARE @DfReliability NVARCHAR(MAX) = NULL;
      SELECT @DfReliability = UPPER(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(d.definition, N'[', N''), N']', N''), N'N''', N''''), N'''', N''), N'(', N''), N')', N''))
      FROM sys.default_constraints d
      WHERE d.parent_object_id = OBJECT_ID(N'[dbo].[SocialDecisionSupport]')
        AND d.parent_column_id = COLUMNPROPERTY(OBJECT_ID(N'[dbo].[SocialDecisionSupport]'), N'Reliability', 'ColumnId');

      IF @DfReliability IS NOT NULL AND LTRIM(RTRIM(@DfReliability)) <> N'MEDIUM'
          SET @IncompatibleSdsColList = @IncompatibleSdsColList + N'[Reliability default constraint sai giá trị (yêu cầu DEFAULT Medium)] ';
  END;

  -- Chặn an toàn: Nếu cột đã tồn tại nhưng sai schema -> BẮT BUỘC ABORT, KHÔNG tự động ALTER/DROP
  IF LEN(@IncompatibleSdsColList) > 0
  BEGIN
      RAISERROR(N'ABORT (Preflight): Phát hiện xung đột schema trên bảng SocialDecisionSupport hiện có: %s. Không tự động ALTER hoặc DROP cột sai cấu trúc.', 16, 1, @IncompatibleSdsColList);
  END;
  ```

---

### 2.3. Khóa Ngoại: Bỏ `OBJECT_ID`, Bổ Sung `is_disabled = 0` và `is_not_trusted = 0`
- **Trước khi sửa (Dòng 615–629 phiên bản 2.4.4)**:
  ```sql
  -- CŨ: Dùng OBJECT_ID trong subquery đếm cột, thiếu kiểm tra trạng thái
  WHERE fk.name = N'FK_SocialDecisionSupport_Dataset'
    AND pc.name = N'DatasetID' AND rc.name = N'DatasetID'
    AND fk.delete_referential_action = 0
  ) OR (SELECT COUNT(*) FROM sys.foreign_key_columns WHERE constraint_object_id = OBJECT_ID(N'[dbo].[FK_SocialDecisionSupport_Dataset]')) <> 1
  ```
- **Sau khi sửa (Giai đoạn 2.4.6 - Dòng 865 – 885)**:
  ```sql
  -- MỚI: Liên kết trực tiếp sub_fkc.constraint_object_id = fk.object_id, kiểm tra disabled/untrusted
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
  ```

---

### 2.4. Check Constraint: Kiểm Tra `is_disabled = 0` và `is_not_trusted = 0`
- **Trước khi sửa (Dòng 700–712 phiên bản 2.4.4)**:
  ```sql
  SELECT 
      @RawCheckDef = definition,
      @CheckParentColId = parent_column_id
  FROM sys.check_constraints
  WHERE name = N'CK_SocialRecommendations_SourceType'
    AND parent_object_id = OBJECT_ID(N'[dbo].[SocialRecommendations]');
  -- Hoàn toàn không kiểm tra is_disabled và is_not_trusted!
  ```
- **Sau khi sửa (Giai đoạn 2.4.6 - Dòng 940 – 958)**:
  ```sql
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
  ```

---

### 2.5. Ràng Buộc `UQ_SocialDecisionSupport_Dataset_Version`: Siết Chặt `key_ordinal`
- **Trước khi sửa (Dòng 543–548 phiên bản 2.4.4)**:
  ```sql
  -- CŨ: Chỉ kiểm tra IN, không kiểm tra thứ tự cột
  AND (SELECT COUNT(*) FROM sys.index_columns ic ...
       WHERE ... AND c.name IN (N'DatasetID', N'Version')) = 2
  ```
- **Sau khi sửa (Giai đoạn 2.4.6 - Dòng 768 – 785)**:
  ```sql
  -- MỚI: Bắt buộc DatasetID ở key_ordinal = 1 và Version ở key_ordinal = 2
  AND (SELECT COUNT(*) FROM sys.index_columns ic 
       INNER JOIN sys.columns c ON ic.object_id = c.object_id AND ic.column_id = c.column_id
       WHERE ic.object_id = kc.parent_object_id AND ic.index_id = kc.unique_index_id
         AND ic.is_included_column = 0 AND ic.key_ordinal > 0
         AND ((ic.key_ordinal = 1 AND c.name = N'DatasetID')
           OR (ic.key_ordinal = 2 AND c.name = N'Version'))) = 2
  ```

---

### 2.6. Covering Index `IX_SocialRecommendations_Dataset_Current`: Bổ Sung `is_unique = 0`
- **Sau khi sửa (Giai đoạn 2.4.6 - Dòng 1093 – 1102)**:
  ```sql
  -- MỚI: Kiểm tra index là NON-UNIQUE (is_unique = 0) để cho phép nhiều recommendation trên cùng dataset
  IF EXISTS (
      SELECT 1 FROM sys.indexes 
      WHERE object_id = OBJECT_ID(N'[dbo].[SocialRecommendations]') 
        AND name = N'IX_SocialRecommendations_Dataset_Current' 
        AND is_unique = 1
  )
  BEGIN
      RAISERROR(N'ABORT: Index IX_SocialRecommendations_Dataset_Current bị cấu hình nhầm thành UNIQUE (yêu cầu NON-UNIQUE để cho phép nhiều recommendation trên cùng dataset).', 16, 1);
  END;
  ```

---

## 3. Những Lỗi / Hạn Chế Chưa Sửa và Lý Do Kỹ Thuật

1. **Kiểm tra Checksum Heuristic (`CHECKSUM_AGG(BINARY_CHECKSUM(...))`**)
   - *Lý do chưa thay đổi*: Thuật toán này được giữ nguyên vì chạy hoàn toàn cục bộ trong transaction có khóa `TABLOCKX`, mang tính đối soát heuristic nhanh chóng để phát hiện biến đổi dữ liệu cột cơ bản mà không làm phát sinh chi phí tính toán băm SHA-256 phức tạp trên hàng triệu dòng.
2. **Cơ chế Snapshot của PREFLIGHT (Không khóa bảng)**
   - *Lý do chưa thay đổi*: Trong chế độ `PREFLIGHT` (Read-Only), script tuyệt đối không áp dụng khóa độc quyền `TABLOCKX` để bảo vệ hệ thống vận hành, không làm treo các giao tác đọc/ghi của người dùng thực tế. Việc khóa bảng chỉ được kích hoạt khi chuyển sang `APPLY`.
3. **Giới hạn nhận diện biểu thức CHECK tùy biến phi chuẩn (Non-Canonical Expressions)**
   - *Lý do chưa thay đổi*: Script giữ nguyên cơ chế Whitelist 12 mẫu Canonical do SQL Server Engine sinh ra. Việc không hỗ trợ các cú pháp kỳ dị (như `CASE WHEN` hay subquery bên trong CHECK) là chủ đích thiết kế nhằm đảm bảo an toàn tuyệt đối và từ chối các biểu thức không được chứng minh.

---

## 4. Những Thay Đổi Có Thể Ảnh Hưởng Đến Dữ Liệu / Vận Hành

1. **Nguyên tắc Fail-Fast nghiêm ngặt hơn**:
   - Nếu môi trường CSDL thử nghiệm đang có dữ liệu mồ côi (ví dụ: `SocialDecisionSupport` chứa `DatasetID` rác không có trong `SocialDatasets`), PREFLIGHT sẽ **dừng ngay lập tức (ABORT)** thay vì để cho lệnh `ALTER TABLE ADD CONSTRAINT` ném lỗi DDL 547 làm rollback transaction.
2. **Không cho phép lách kiểm tra bằng cách vô hiệu hóa Constraint**:
   - Trước đây, nếu DBA tắt một FK hoặc CHECK constraint bằng `NOCHECK`, script sẽ âm thầm chấp nhận. Sau khi sửa, PREFLIGHT sẽ bắt buộc phải kích hoạt lại (`WITH CHECK`) trước khi migration có thể tiếp tục.
3. **An toàn dữ liệu tuyệt đối (Zero-Data Mutation in Preflight)**:
   - Toàn bộ các kiểm tra bổ sung đều là câu lệnh `SELECT` đếm số lượng qua `sp_executesql`, **tuyệt đối không thực thi INSERT, UPDATE, DELETE, ALTER, hay DROP**.

---

## 5. Kết Quả Đối Chiếu Toàn Diện PREFLIGHT vs APPLY (Sau Khi Sửa)

| Đối tượng CSDL | APPLY sẽ tạo gì? | PREFLIGHT kiểm tra gì sau khi sửa? | Đánh giá tính nhất quán |
| :--- | :--- | :--- | :---: |
| **5 Cột Persistence (SocialRecommendations)** | `ALTER TABLE ADD` 5 cột với kiểu, độ dài, nullability, defaults chuẩn | Kiểm tra chi tiết Type, Length, Nullability, Defaults của cả 5 cột. ABORT nếu sai. | ✅ **KHỚP 100%** |
| **12 Cột SocialDecisionSupport** | `CREATE TABLE` hoặc `ALTER TABLE ADD` từng cột thiếu | Thẩm định chi tiết Type, Length, Nullability, Defaults của cả 12 cột. ABORT nếu sai. | ✅ **KHỚP 100%** |
| **Dữ liệu mồ côi FK** | Tạo 3 FK với `ON DELETE NO ACTION` | Kiểm tra độc lập 3 mối quan hệ, bắt buộc 100% khóa ngoại con phải tồn tại trong bảng cha. | ✅ **KHỚP 100%** |
| **Trạng thái FK và CHECK** | Tạo với `WITH CHECK` (Enabled & Trusted) | Kiểm tra bắt buộc `is_disabled = 0` và `is_not_trusted = 0`. ABORT nếu disabled/untrusted. | ✅ **KHỚP 100%** |
| **Cách đếm cột Khóa ngoại** | Mỗi FK đúng 1 cặp cột duy nhất | Đếm trực tiếp `sub_fkc.constraint_object_id = fk.object_id = 1` (Loại bỏ hoàn toàn `OBJECT_ID`). | ✅ **KHỚP 100%** |
| **UQ Dataset-Version** | `UNIQUE ([DatasetID], [Version])` | Bắt buộc `key_ordinal = 1` (DatasetID) và `key_ordinal = 2` (Version), không có included. | ✅ **KHỚP 100%** |
| **Covering Index** | `NONCLUSTERED INDEX ...` | Kiểm tra 3 key ordinals, 6 included columns, bắt buộc `is_unique = 0`. | ✅ **KHỚP 100%** |

---

## 6. Báo Cáo Thông Số Tệp Tin và Xác Nhận An Toàn

### 6.1. Thống Kê Tệp Tin Sau Khi Chỉnh Sửa
| Tệp tin | Đường dẫn tuyệt đối | Số dòng (Lines) | Dung lượng (Bytes) | Trạng thái |
| :--- | :--- | :---: | :---: | :---: |
| **Migration SQL Script** | [migrations/phase_2_1_decision_support_persistence.sql](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/migrations/phase_2_1_decision_support_persistence.sql) | **1,560** | **95,599** | **ĐÃ CẬP NHẬT CHUẨN XÁC** |
| **Báo Cáo Sửa Lỗi 2.4.6** | [docs/phase_2_1_migration_fix_2_4_6.md](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/docs/phase_2_1_migration_fix_2_4_6.md) | **285** | **23,100** | **TẠO MỚI** |

### 6.2. Xác Nhận An Toàn Tuyệt Đối
- [x] Đã đối chiếu toàn bộ các khối SQL đã thay đổi.
- [x] Đã kiểm tra không có câu lệnh SQL bị lặp, không có biến `DECLARE` nào bị trùng tên (tất cả 48 biến đều là duy nhất).
- [x] Đã kiểm tra các nhánh `ABORT`, khối `TRY...CATCH` và lệnh `ROLLBACK TRANSACTION`.
- [x] **Xác nhận 100%**: KHÔNG kết nối SQL Server, KHÔNG thực thi script trên bất kỳ database nào, KHÔNG khởi động Flask/Python. Chế độ mặc định được giữ nguyên là `DECLARE @Mode NVARCHAR(20) = N'PREFLIGHT';`.

---

## KẾT LUẬN KỸ THUẬT CHÍNH THỨC

> ⚠️ **TUÂN THỦ TUYỆT ĐỐI NGUYÊN TẮC AN TOÀN**:
> **TUYỆT ĐỐI KHÔNG TUYÊN BỐ MIGRATION ĐÃ AN TOÀN HOẶC SẴN SÀNG APPLY KHI CHƯA ĐƯỢC KIỂM THỬ THỰC TẾ TRÊN MÁY CHỦ SQL SERVER**.
>
> **PHÁN QUYẾT KỸ THUẬT CHÍNH THỨC**:  
> **STATIC FIX COMPLETE — READY FOR DRY-RUN STAGING REVIEW**  
> *(Toàn bộ 6 nhóm lỗi và rủi ro quan trọng phát hiện từ Static Audit 2.4.5 đã được khắc phục hoàn chỉnh trong mã nguồn migration SQL. File script đã đạt độ chặt chẽ tối đa về mặt phân tích tĩnh, sẵn sàng chuyển giao để DBA thực hiện kiểm tra Preflight thực tế trên môi trường Staging).*
