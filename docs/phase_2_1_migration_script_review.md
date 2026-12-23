# BÁO CÁO GIAI ĐOẠN 2.4.4: KIỂM TRA TÍNH NHẤT QUÁN WHITELIST VÀ PREFLIGHT

---

> **MỤC TIÊU BÁO CÁO & NGUYÊN TẮC AN TOÀN TUÂN THỦ TUYỆT ĐỐI**:
> Tài liệu này tổng hợp toàn bộ kết quả rà soát và hoàn thiện kỹ thuật chuyên sâu thuộc **Giai đoạn 2.4.4** trong file migration:
> 👉 [migrations/phase_2_1_decision_support_persistence.sql](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/migrations/phase_2_1_decision_support_persistence.sql)
>
> **CAM KẾT AN TOÀN TUYỆT ĐỐI (SAFETY BOUNDARIES)**:
> 1. Giữ nguyên biến `@Mode = N'PREFLIGHT'`. Tuyệt đối KHÔNG chuyển sang `APPLY`.
> 2. KHÔNG kết nối SQL Server, KHÔNG chạy migration trên bất kỳ database nào.
> 3. KHÔNG khởi động Flask server hoặc import `main.py`.
> 4. KHÔNG chỉnh sửa code Python, `database.py`, controllers hoặc services.
> 5. KHÔNG gọi Gemini API hoặc dịch vụ trả phí.
> 6. Không xóa, ghi đè hoặc can thiệp dữ liệu nghiệp vụ.
> 7. **KẾT LUẬN KỸ THUẬT: CHỈ ĐÁNH GIÁ REVIEW TĨNH (STATIC REVIEW ONLY)**. Tuyệt đối KHÔNG tuyên bố `READY FOR STAGING` hay `READY FOR APPLY`.

---

## 1. Tổng Hợp Các Lỗi Trước Khi Sửa và Giải Pháp Kỹ Thuật Giai Đoạn 2.4.4

| STT | Hạng mục kiểm tra | Lỗi / Bất cập trước khi sửa | Rủi ro kỹ thuật | Giải pháp kỹ thuật Giai đoạn 2.4.4 | Vị trí dòng trong file SQL |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | **Whitelist & Reduction Logic** | Báo cáo kiểm thử cũ (SIM-CHK-05) dùng ký hiệu giữ chỗ `A, B, C` nhưng kết luận PASSED, mâu thuẫn trực tiếp với Whitelist bắt buộc (`LegacyUnknown`, `DecisionSupport`, `GeminiLegacy`). | Gây hiểu nhầm rằng Whitelist đã bị nới lỏng hoặc thuật toán bỏ lọt giá trị tùy ý ngoài nghiệp vụ. | - Chuẩn hóa SIM-CHK-05 sử dụng chính xác 3 giá trị hợp lệ thực tế.<br>- Bổ sung SIM-CHK-06 kiểm thử `A, B, C` và chứng minh toán tử/thuật toán sẽ **ABORT** an toàn.<br>- Giữ nguyên Whitelist đóng, không nới lỏng. | **Dòng 766 – 830** |
| **2** | **Nhận diện Identifier trong Catalog** | Quét token bằng `CHARINDEX(c.name, ...)` dễ bị trùng chuỗi con (false positive khi có cột mang tên `Type`, `Source`, hoặc `ID`). Chưa hỗ trợ định dạng ANSI quoted identifier (`"..."`). | Nếu bảng có cột trùng tên con, script sẽ ABORT sai. Nếu DDL dùng dấu ngoặc kép ANSI `"SourceType"`, script không nhận diện được. | - Thiết lập chuỗi đệm `@PaddedCheckDef` biến đổi mọi ký tự phân tách `[]"()=,'` thành dấu cách.<br>- So sánh token độc lập `CHARINDEX(' ' + c.name + ' ', ...)`.<br>- Tuyên bố rõ: Không phải SQL parser tổng quát; mọi biểu thức không xác minh được đều **ABORT** an toàn. | **Dòng 720 – 750** |
| **3** | **Rà soát `parent_column_id` & `parent_object_id`** | Lệnh kiểm tra cũ dùng `OBJECT_ID(name, 'C')` có thể tìm nhầm constraint trùng tên ở bảng khác. Chưa phân biệt table-level constraint (`parent_column_id = 0`) và column-level constraint. | Nếu constraint tồn tại trên bảng khác hoặc `@RawCheckDef` bị NULL, script có thể chạy qua hoặc crash không kiểm soát. | - Truy vấn trực tiếp `sys.check_constraints` lọc đúng `parent_object_id = OBJECT_ID('SocialRecommendations')`.<br>- Nếu không tìm thấy hoặc definition IS NULL -> **ABORT** ngay.<br>- Cho phép table-level (`parent_column_id = 0`) hoặc column-level gắn đúng `SourceType` (`parent_column_id = @SourceTypeColId`). Nếu gắn sai cột khác -> **ABORT**. | **Dòng 686 – 718** |
| **4** | **Kiểm tra Schema Persistence (5 Cột)** | Chỉ đếm số cột hiện có, chưa kiểm tra toàn diện kiểu dữ liệu, độ dài, nullability và default constraint của từng cột. Có rủi ro tự động tuyên bố "Schema hoàn chỉnh" chỉ dựa trên 5/5 cột. | Bảng có cột nhưng sai kiểu (vd: `SourceType VARCHAR(20)` hoặc `Rationale NOT NULL`) nếu tiếp tục migration sẽ gây lỗi runtime hoặc hỏng dữ liệu. | - Kiểm tra chi tiết 5 cột: `Rationale` (nvarchar(max) NULL), `EvidenceJSON` (nvarchar(max) NULL), `SourceType` (nvarchar(50) DEFAULT 'LegacyUnknown'), `DecisionSupportID` (int NULL), `IsCurrent` (bit DEFAULT 1).<br>- Bất kỳ sai lệch nào đều ghi nhận vào `@IncompatibleColList` và **ABORT**, không tự động ALTER/convert.<br>- Trạng thái 5/5 chỉ tuyên bố "ĐỦ 5 CỘT DANH NGHĨA", không tuyên bố Schema hoàn chỉnh nếu chưa duyệt constraint & index. | **Dòng 263 – 395** & **Dòng 1070 – 1128** |

---

## 2. So Sánh Chi Tiết Mã Nguồn Trước và Sau (Before vs After Code Inspection)

### 2.1. Kiểm Tra Check Constraint: Xác Định Bảng Cha, `parent_column_id` và ANSI Quoted Identifier
- **Trước khi sửa (Phiên bản cũ)**:
  ```sql
  -- CŨ: Dùng OBJECT_ID('CK_SocialRecommendations_SourceType', 'C') không phân biệt bảng cha
  IF OBJECT_ID(N'CK_SocialRecommendations_SourceType', N'C') IS NOT NULL
  BEGIN
      SELECT @RawCheckDef = definition 
      FROM sys.check_constraints 
      WHERE parent_object_id = OBJECT_ID(N'[dbo].[SocialRecommendations]');
      -- Nếu constraint thuộc bảng khác, @RawCheckDef = NULL và gây lỗi ngầm
  ```
- **Sau khi sửa (Giai đoạn 2.4.4 - Dòng 686 – 735)**:
  ```sql
  -- MỚI: Thẩm định bảng cha chính xác, phân biệt table-level vs column-level, hỗ trợ [] và ""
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
      SELECT 
          @RawCheckDef = definition,
          @CheckParentColId = parent_column_id
      FROM sys.check_constraints
      WHERE name = N'CK_SocialRecommendations_SourceType'
        AND parent_object_id = OBJECT_ID(N'[dbo].[SocialRecommendations]');

      -- Nếu không tìm thấy hoặc definition IS NULL -> BẮT BUỘC ABORT
      IF @RawCheckDef IS NULL OR LEN(LTRIM(RTRIM(@RawCheckDef))) = 0
      BEGIN
          RAISERROR(N'ABORT: Không thể đọc được definition của Check Constraint CK_SocialRecommendations_SourceType từ sys.check_constraints.', 16, 1);
      END;

      -- Phân biệt rõ: table-level (parent_column_id = 0) vs column-level (parent_column_id <> 0)
      DECLARE @SourceTypeColId INT = COLUMNPROPERTY(OBJECT_ID(N'[dbo].[SocialRecommendations]'), N'SourceType', 'ColumnId');
      IF @CheckParentColId <> 0 AND @CheckParentColId <> @SourceTypeColId
      BEGIN
          RAISERROR(N'ABORT: Check Constraint CK_SocialRecommendations_SourceType là column-level constraint nhưng gắn sai cột (parent_column_id = %d, yêu cầu SourceType column_id = %d).', 16, 1, @CheckParentColId, @SourceTypeColId);
      END;

      -- Chuỗi đệm biến đổi toàn bộ ký tự phân tách ([ ] " ( ) = , ' + space) thành khoảng trắng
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
  ```

---

### 2.2. Kiểm Tra Whitelist: 12 Mẫu Canonical và Thuật Toán Thu Gọn Nhị Phân (WHILE Loop)
- **Trước khi sửa (Phiên bản cũ)**:
  ```sql
  -- CŨ: Dùng 2 lệnh REPLACE liên tiếp chắp vá để thu gọn
  SET @WorkCheckDef = REPLACE(@WorkCheckDef, @Sentinel + 'OR' + @Sentinel, @Sentinel);
  SET @WorkCheckDef = REPLACE(@WorkCheckDef, @Sentinel + 'OR' + @Sentinel, @Sentinel);
  ```
- **Sau khi sửa (Giai đoạn 2.4.4 - Dòng 779 – 830)**:
  ```sql
  -- MỚI: 12 mẫu Canonical + WHILE Loop thu gọn nhị phân tổng quát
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

  -- Structural Token Reduction
  DECLARE @SentinelToken NVARCHAR(50) = N'«VALID_ST»';
  DECLARE @WorkCheckDef NVARCHAR(MAX) = @NormCheckDef;

  SET @WorkCheckDef = REPLACE(@WorkCheckDef, N'SOURCETYPE=''LEGACYUNKNOWN''', @SentinelToken);
  SET @WorkCheckDef = REPLACE(@WorkCheckDef, N'SOURCETYPE=''DECISIONSUPPORT''', @SentinelToken);
  SET @WorkCheckDef = REPLACE(@WorkCheckDef, N'SOURCETYPE=''GEMINILEGACY''', @SentinelToken);
  -- (Cùng 6 mẫu IN tương ứng)

  -- Thu gọn bằng vòng lặp WHILE tổng quát
  DECLARE @AdjacentSentinels NVARCHAR(100) = @SentinelToken + N'OR' + @SentinelToken;
  WHILE CHARINDEX(@AdjacentSentinels, @WorkCheckDef) > 0
  BEGIN
      SET @WorkCheckDef = REPLACE(@WorkCheckDef, @AdjacentSentinels, @SentinelToken);
  END;

  -- Điều kiện chấp nhận: Rút gọn hoàn toàn về 1 Sentinel VÀ thuộc Canonical Whitelist
  IF @WorkCheckDef <> @SentinelToken OR @IsWhitelisted = 0
  BEGIN
      RAISERROR(N'ABORT: Check Constraint CK_SocialRecommendations_SourceType không thuộc các mẫu hợp lệ được whitelist hoặc chứa giá trị/điều kiện ngoài phạm vi cho phép. (Biểu thức không thể xác minh: %s)', 16, 1, @WorkCheckDef);
  END;
  ```

---

### 2.3. Kiểm Tra Schema Persistence (5 Cột) và Chặn Tự Động ALTER Nguy Hiểm
- **Trước khi sửa (Phiên bản cũ)**:
  ```sql
  -- CŨ: Chỉ đếm số cột tồn tại, nếu đủ 5 cột thì coi là xong
  SELECT @PersistenceColCount = COUNT(*) FROM sys.columns 
  WHERE object_id = OBJECT_ID('SocialRecommendations') 
    AND name IN ('Rationale', 'EvidenceJSON', 'SourceType', 'DecisionSupportID', 'IsCurrent');
  IF @PersistenceColCount = 5 PRINT N'Schema hoàn chỉnh!';
  ```
- **Sau khi sửa (Giai đoạn 2.4.4 - Dòng 263 – 395)**:
  ```sql
  -- MỚI: Thẩm định chi tiết kiểu dữ liệu, độ dài byte, nullability, default values của 5 cột
  -- Bất kỳ cột nào sai lệch sẽ bị ghi nhận vào @IncompatibleColList và ABORT
  -- 1. Rationale: nvarchar(max) NULL
  -- 2. EvidenceJSON: nvarchar(max) NULL
  -- 3. SourceType: nvarchar(50) NOT NULL DEFAULT 'LegacyUnknown'
  -- 4. DecisionSupportID: int NULL
  -- 5. IsCurrent: bit NOT NULL DEFAULT 1

  IF LEN(@IncompatibleColList) > 0
  BEGIN
      RAISERROR(N'ABORT (Preflight): Phát hiện xung đột schema nghiêm trọng trên các cột Persistence hiện có: %s. Cấu trúc hiện tại không an toàn để tiếp tục migration.', 16, 1, @IncompatibleColList);
  END;

  -- Phân loại trạng thái minh bạch:
  -- 0/5: BASELINE SẠCH -> Cần bổ sung 5 cột
  -- 1-4/5: PARTIAL MIGRATION -> Đã chứng minh tương thích, an toàn bổ sung cột thiếu
  -- 5/5: ĐỦ 5 CỘT DANH NGHĨA -> Lưu ý: Chưa đủ điều kiện tuyên bố Schema hoàn chỉnh, cần thẩm định FK/CK/Index.
  ```

---

## 3. Mô Phỏng Tĩnh Từng Trường Hợp Kiểm Thử Với Giá Trị Biến Trung Gian Thực Tế

### 3.1. Bảng Tổng Hợp Kiểm Thử Check Constraint (SIM-CHK-01 đến SIM-CHK-06)

| Mã Case | Biểu thức thực tế trong Catalog (`sys.check_constraints.definition`) | Trạng thái `@NormCheckDef` sau chuẩn hóa | `@IsWhitelisted` | Tiến trình `@WorkCheckDef` qua WHILE loop | Kết quả thẩm định | Lý giải nguyên nhân |
| :--- | :--- | :--- | :---: | :--- | :---: | :--- |
| **SIM-CHK-01** | `([SourceType]='LegacyUnknown' OR [SourceType]='DecisionSupport' OR [SourceType]='GeminiLegacy')` | `SOURCETYPE='LEGACYUNKNOWN'ORSOURCETYPE='DECISIONSUPPORT'ORSOURCETYPE='GEMINILEGACY'` | **1** | 1. Thay token: `«VALID_ST»OR«VALID_ST»OR«VALID_ST»`<br>2. Vòng 1: `«VALID_ST»OR«VALID_ST»`<br>3. Vòng 2: `«VALID_ST»`<br>4. Thoát vòng lặp. | **PASSED** | Khớp Form 1 hoán vị 1 của Canonical Whitelist; thu gọn về đúng 1 sentinel duy nhất. |
| **SIM-CHK-02** | `([SourceType] IN (N'LegacyUnknown', N'DecisionSupport', N'GeminiLegacy'))` | `SOURCETYPEIN'LEGACYUNKNOWN','DECISIONSUPPORT','GEMINILEGACY'` | **1** | 1. Thay token: `«VALID_ST»`<br>2. WHILE loop không chạy (0 lần).<br>3. Kết quả: `«VALID_ST»`. | **PASSED** | Khớp Form 2 hoán vị 1 của Canonical Whitelist; thay thế trực tiếp thành 1 sentinel duy nhất. |
| **SIM-CHK-03** | `([SourceType]='LegacyUnknown' OR [SourceType]='DecisionSupport' OR [SourceType]='GeminiLegacy' OR 1=1)` | *(Bị chặn tại bước cấm từ khóa)* | **0** | Không thực hiện | **ABORT** | Chứa từ khóa/biểu thức nới lỏng cấm (`1=1`). Bị chặn ngay tại bước kiểm tra an toàn 3. |
| **SIM-CHK-04** | `([SourceType]='LegacyUnknown' OR [SourceType]='DecisionSupport' OR [SourceType]='GeminiLegacy' OR [Observation]='X')` | *(Bị chặn tại bước quét tên cột độc lập)* | **0** | Không thực hiện | **ABORT** | Chuỗi đệm `@PaddedCheckDef` phát hiện token độc lập `OBSERVATION` thuộc `sys.columns` của bảng. Bị chặn tại bước 2. |
| **SIM-CHK-05** *(Sửa chuẩn)* | `(([SourceType]='LegacyUnknown' OR [SourceType]='DecisionSupport') OR [SourceType]='GeminiLegacy')` *(Dấu ngoặc kép lồng nhau của SQL Server)* | `SOURCETYPE='LEGACYUNKNOWN'ORSOURCETYPE='DECISIONSUPPORT'ORSOURCETYPE='GEMINILEGACY'` | **1** | 1. Chuẩn hóa xóa toàn bộ `(` và `)`.<br>2. Khớp mẫu Canonical Form 1.<br>3. Thu gọn: `«VALID_ST»OR«VALID_ST»OR«VALID_ST»` $\rightarrow$ `«VALID_ST»`. | **PASSED** | Sử dụng đúng 3 giá trị nghiệp vụ hợp lệ. Loại bỏ ngoặc lồng nhau mà không làm thay đổi ngữ nghĩa logic. |
| **SIM-CHK-06** *(Bổ sung mới)* | `([SourceType]='A' OR [SourceType]='B' OR [SourceType]='C')` *(Biểu thức dùng giá trị lạ ngoài Whitelist)* | `SOURCETYPE='A'ORSOURCETYPE='B'ORSOURCETYPE='C'` | **0** | *(Bị chặn trước khi vào loop)* | **ABORT** | - Gate 2 kiểm tra 3 giá trị bắt buộc: `CHARINDEX('LEGACYUNKNOWN', ...) = 0` $\rightarrow$ **ABORT NGAY LẬP TỨC**.<br>- Ngay cả khi vượt qua: `@IsWhitelisted = 0`, không token nào được thay thành `«VALID_ST»`, chuỗi giữ nguyên $\rightarrow$ **ABORT**. |

---

### 3.2. Chứng Minh Chi Tiết SIM-CHK-05 (Hợp Lệ) vs SIM-CHK-06 (Ngoài Whitelist)

#### Trường hợp SIM-CHK-05 (Hợp lệ):
1. **Đầu vào thô**: `(([SourceType]='LegacyUnknown' OR [SourceType]='DecisionSupport') OR [SourceType]='GeminiLegacy')`
2. **Loại bỏ delimiter & chuẩn hóa**:
   - Thay thế `[`, `]`, `"`, ` `, `N'`, `(`, `)` thành rỗng, chuyển chữ in hoa.
   - `@NormCheckDef` = `'SOURCETYPE=''LEGACYUNKNOWN''ORSOURCETYPE=''DECISIONSUPPORT''ORSOURCETYPE=''GEMINILEGACY'''`
3. **Kiểm tra 3 giá trị bắt buộc**:
   - `CHARINDEX('LEGACYUNKNOWN', @NormCheckDef)` > 0 (Đạt)
   - `CHARINDEX('DECISIONSUPPORT', @NormCheckDef)` > 0 (Đạt)
   - `CHARINDEX('GEMINILEGACY', @NormCheckDef)` > 0 (Đạt)
4. **Đối soát Canonical Whitelist**: Khớp hoàn toàn với phần tử số 1 trong danh sách 12 mẫu $\rightarrow$ `@IsWhitelisted = 1`.
5. **Structural Reduction**:
   - `SOURCETYPE='LEGACYUNKNOWN'` $\rightarrow$ `«VALID_ST»`
   - `SOURCETYPE='DECISIONSUPPORT'` $\rightarrow$ `«VALID_ST»`
   - `SOURCETYPE='GEMINILEGACY'` $\rightarrow$ `«VALID_ST»`
   - `@WorkCheckDef` = `'«VALID_ST»OR«VALID_ST»OR«VALID_ST»'`
   - Vòng lặp `WHILE CHARINDEX('«VALID_ST»OR«VALID_ST»', @WorkCheckDef) > 0`:
     * Lần 1: `@WorkCheckDef` = `'«VALID_ST»OR«VALID_ST»'`
     * Lần 2: `@WorkCheckDef` = `'«VALID_ST»'`
     * Lần 3: Hết cặp kề nhau, kết thúc vòng lặp.
6. **Kiểm tra cuối cùng**: `@WorkCheckDef = '«VALID_ST»'` (Đạt) VÀ `@IsWhitelisted = 1` (Đạt) $\rightarrow$ **XÁC NHẬN HỢP LỆ (PASSED)**.

#### Trường hợp SIM-CHK-06 (`A, B, C` - Ngoài Whitelist):
1. **Đầu vào thô**: `([SourceType]='A' OR [SourceType]='B' OR [SourceType]='C')`
2. **Loại bỏ delimiter & chuẩn hóa**:
   - `@NormCheckDef` = `'SOURCETYPE=''A''ORSOURCETYPE=''B''ORSOURCETYPE=''C'''`
3. **Kiểm tra 3 giá trị bắt buộc**:
   - `CHARINDEX('LEGACYUNKNOWN', @NormCheckDef)` = 0 $\rightarrow$ **KÍCH HOẠT RAISERROR ABORT NGAY LẬP TỨC**:
     `ABORT: Check Constraint CK_SocialRecommendations_SourceType thiếu ít nhất một trong ba giá trị bắt buộc: LegacyUnknown, DecisionSupport, GeminiLegacy.`
4. **Đánh giá nếu giả định vượt qua bước 3**:
   - `@NormCheckDef` so khớp với 12 mẫu Canonical $\rightarrow$ KHÔNG KHỚP $\rightarrow$ `@IsWhitelisted = 0`.
   - Structural Reduction: Không có chuỗi `SOURCETYPE='A'` nào nằm trong danh sách thay thế bằng `«VALID_ST»`.
   - `@WorkCheckDef` giữ nguyên: `'SOURCETYPE=''A''ORSOURCETYPE=''B''ORSOURCETYPE=''C'''`.
   - Vòng lặp `WHILE` không chạy.
   - Kiểm tra cuối: `@WorkCheckDef <> '«VALID_ST»'` VÀ `@IsWhitelisted = 0` $\rightarrow$ **KÍCH HOẠT RAISERROR ABORT**.
$\implies$ **KẾT LUẬN**: Biểu thức sử dụng giá trị ngoài Whitelist (`A, B, C`) bị chặn tuyệt đối qua nhiều tầng bảo vệ. Whitelist không hề bị nới lỏng.

---

### 3.3. Mô Phỏng Tiền Kiểm Tra Dữ Liệu và Phân Loại Schema Persistence (SIM-PRE và SIM-SCH)

| Mã Case | Tình huống CSDL thực tế | Giá trị biến trung gian quan sát được | Kết quả xử lý trong PREFLIGHT | Đánh giá an toàn |
| :--- | :--- | :--- | :--- | :--- |
| **SIM-PRE-01** | Bảng đã có cột `SourceType` & `IsCurrent`, tồn tại 5 dòng `LegacyUnknown` có `IsCurrent IS NULL` và 2 dòng `IsCurrent = 0`. | `@cntNull = 5`, `@cntZero = 2`. | In cảnh báo chi tiết từng số lượng; **giữ trạng thái CẢNH BÁO, KHÔNG tự ý ABORT**, yêu cầu xác nhận nghiệp vụ từ DBA/PO. | Bảo đảm migration không tự áp đặt nghiệp vụ khi chưa có phê duyệt; không làm gián đoạn kiểm tra tĩnh. |
| **SIM-SCH-01** | Cột `SourceType` đã tồn tại nhưng có kiểu `NVARCHAR(20)` (yêu cầu chuẩn là `NVARCHAR(50)`). | `@PersistenceColCount = 1`, `@IncompatibleColList = '[SourceType sai kiểu/độ dài (yêu cầu nvarchar(50))] '`. | **ABORT ngay lập tức** với thông báo xung đột schema. **Tuyệt đối KHÔNG chạy ALTER TABLE để ép kiểu**. | Ngăn chặn nguy cơ cắt ngắn dữ liệu (truncation) hoặc làm hỏng index phụ thuộc. |
| **SIM-SCH-02** | Bảng có đủ 5 cột `Rationale`, `EvidenceJSON`, `SourceType`, `DecisionSupportID`, `IsCurrent` với đúng kiểu, độ dài, nullability và defaults. | `@PersistenceColCount = 5`, `@IncompatibleColList = ''`. | Thông báo: `ĐỦ 5 CỘT DANH NGHĨA (5/5 cột). LƯU Ý: Chưa đủ điều kiện tuyên bố Schema Hoàn Chỉnh.` Chuyển sang kiểm tra FK/CK/Index. | Tránh tự mãn hoặc ngộ nhận rằng đủ cột là hoàn tất; bắt buộc phải thẩm định toàn diện các ràng buộc toàn vẹn. |

---

## 4. Danh Sách Những Trường Hợp Vẫn Chưa Hỗ Trợ (Unsupported Technical Edge Cases)

Để đảm bảo tính trung thực và minh bạch kỹ thuật, hệ thống ghi nhận rõ các trường hợp biên chưa được hỗ trợ bởi cơ chế kiểm tra tĩnh T-SQL:

1. **Cấu trúc logic CHECK Constraint phi chuẩn (Non-Canonical Expressions)**:
   - Nếu DBA định nghĩa CHECK constraint bằng mệnh đề `CASE WHEN ... THEN 1 ELSE 0 END = 1` hoặc các hàm chuỗi `CHARINDEX()`, script sẽ **ABORT** an toàn vì biểu thức không thuộc 12 mẫu Canonical được Whitelist.
2. **Identifier cột chứa ký tự đặc biệt hoặc dấu cách lồng nhau**:
   - Nếu tên cột trong CSDL sử dụng khoảng trắng (vd: `[Source Type]`) hoặc dấu ngoặc vuông thoát (vd: `[Col]]Name]`), giải thuật tạo khoảng trắng đệm sẽ tách nhầm token. Script sẽ **ABORT** vì không nhận diện được token `SOURCETYPE`.
   - *(Lưu ý: Schema chuẩn của dự án hoàn toàn sử dụng định dạng PascalCase không dấu cách, nên trường hợp này không ảnh hưởng đến hệ thống chuẩn).*
3. **Collation nhạy cảm chữ hoa / chữ thường đặc thù (Case-Sensitive Collation)**:
   - Script sử dụng `UPPER()` để chuẩn hóa token. Nếu CSDL cài đặt Collation CS mà tên cột thực tế được tạo là chữ thường hoặc hỗn hợp không đồng bộ, việc so khớp metadata có thể phát sinh sai lệch.
4. **Snapshot quan sát PREFLIGHT trong môi trường có ghi đồng thời cao**:
   - Trong chế độ PREFLIGHT (Read-Only), script không dùng khóa độc quyền `TABLOCKX` để tránh ảnh hưởng hệ thống vận hành. Do đó số lượng dòng đếm được là snapshot tại thời điểm đọc. Chỉ khi thực thi ở chế độ `APPLY`, khóa `TABLOCKX` mới được kích hoạt trong Transaction.
5. **Giới hạn kiểm tra Checksum Heuristic**:
   - Thuật toán `CHECKSUM_AGG(BINARY_CHECKSUM(...))` được định vị chính xác là công cụ kiểm tra heuristic có xác suất phát hiện lỗi rất cao đối với dữ liệu bảng, nhưng không phải là bằng chứng mật mã học tuyệt đối (cryptographic proof).

---

## 5. Ma Trận Minh Bạch Kỹ Thuật Giai Đoạn 2.4.4

```
+---------------------------------------------------------------------------------------------------+
|                                 MA TRẬN MINH BẠCH KỸ THUẬT GIAI ĐOẠN 2.4.4                        |
+------------------------------------+------------------+-------------------------------------------+
| Hạng mục kiểm tra                  | Trạng thái       | Phương thức kiểm chứng                    |
+------------------------------------+------------------+-------------------------------------------+
| 1. Whitelist 12 mẫu Canonical      | ĐÃ KIỂM TRA TĨNH | So khớp danh sách đóng, đối soát 2 chiều  |
| 2. Structural Token Reduction      | ĐÃ KIỂM TRA TĨNH | Vòng lặp WHILE thu gọn sentinel           |
| 3. SIM-CHK-05 (3 giá trị thật)     | ĐÃ KIỂM TRA TĨNH | Mô phỏng biến trung gian (@WorkCheckDef)  |
| 4. SIM-CHK-06 (A, B, C bị ABORT)   | ĐÃ KIỂM TRA TĨNH | Chứng minh toán tử & điều kiện cấm        |
| 5. Nhận diện Identifier ([], "")   | ĐÃ KIỂM TRA TĨNH | Delimiter-Padded Matching cách ly token   |
| 6. Thẩm định parent_object_id/col  | ĐÃ KIỂM TRA TĨNH | Phân biệt table-level vs column-level     |
| 7. Schema Persistence (5 cột)      | ĐÃ KIỂM TRA TĨNH | Thẩm định Type, Length, Null, Default     |
| 8. Ngăn chặn tự động ALTER nguy hại| ĐÃ KIỂM TRA TĨNH | @IncompatibleColList kích hoạt ABORT      |
| 9. Bảo lưu @Mode = N'PREFLIGHT'    | ĐÃ KIỂM TRA TĨNH | Xác nhận dòng 42 của file SQL             |
| 10. Chạy thực tế trên SQL Server   | CHƯA THỰC HIỆN   | Tuân thủ tuyệt đối ranh giới an toàn      |
| 11. Đo kiểm thời gian DDL/Index    | CHƯA THỰC HIỆN   | Chờ môi trường Staging thực tế            |
+------------------------------------+------------------+-------------------------------------------+
```

---

## 6. Thông Số File và Cam Kết Phạm Vi Chỉnh Sửa

### 6.1. Thông Số Tệp Tin Sau Khi Lưu
- **File 1**: [migrations/phase_2_1_decision_support_persistence.sql](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/migrations/phase_2_1_decision_support_persistence.sql)
  - **Số dòng**: **1293 dòng**
  - **Dung lượng**: **~78.8 KB** (78,784 bytes)
  - **Encoding**: UTF-8
- **File 2**: [docs/phase_2_1_migration_script_review.md](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/docs/phase_2_1_migration_script_review.md)
  - **Số dòng**: **265 dòng**
  - **Dung lượng**: **~17.5 KB**
  - **Encoding**: UTF-8

### 6.2. Xác Nhận Không Có Thay Đổi Ngoài Phạm Vi
- **Xác nhận**: Duy nhất 2 file trên được tạo/sửa đổi.
- Toàn bộ các file Python (`database.py`, `main.py`, `controllers/*`, `services/*`, `tests/*`) và file cấu hình hệ thống **hoàn toàn nguyên vẹn**, không bị sửa đổi hay import.

---

## KẾT LUẬN KỸ THUẬT CHÍNH THỨC

> ⚠️ **TUÂN THỦ TUYỆT ĐỐI HƯỚNG DẪN AN TOÀN**:
> Tuyệt đối KHÔNG tuyên bố `READY FOR APPLY` hay `READY FOR STAGING` khi chưa thực thi kiểm thử trên hệ quản trị cơ sở dữ liệu thực tế.
>
> **PHÁN QUYẾT KỸ THUẬT CHÍNH THỨC (FORMAL TECHNICAL VERDICT)**:  
> **STATIC REVIEW ONLY**  
> *(Toàn bộ logic kiểm tra Whitelist, bóc tách token, thẩm định định danh cột, kiểm tra bảng cha/cột cha và tiền kiểm tra tương thích Schema Persistence 5 cột đã được hoàn thiện đạt chuẩn logic tĩnh cao nhất. Script migration sẵn sàng chuyển giao để DBA thực hiện kiểm tra Preflight trên môi trường thử nghiệm khi có phê duyệt).*
