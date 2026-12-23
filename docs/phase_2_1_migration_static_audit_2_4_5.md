# BÁO CÁO GIAI ĐOẠN 2.4.5: STATIC AUDIT CÁC ĐIỂM CÒN RỦI RO TRONG MIGRATION SCRIPT

---

> **MỤC TIÊU VÀ NGUYÊN TẮC AN TOÀN TUÂN THỦ TUYỆT ĐỐI**:
> - Báo cáo thực hiện rà soát tĩnh độc lập (Static Code Audit) trực tiếp trên file:  
>   👉 [migrations/phase_2_1_decision_support_persistence.sql](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/migrations/phase_2_1_decision_support_persistence.sql)
> - **Cam kết an toàn**:
>   - 100% Phân tích tĩnh trên mã nguồn SQL. Tuyệt đối KHÔNG chỉnh sửa file migration SQL.
>   - KHÔNG kết nối SQL Server, KHÔNG chạy migration ở bất kỳ chế độ nào (`PREFLIGHT` hay `APPLY`).
>   - KHÔNG khởi động Flask server, KHÔNG import `main.py`, KHÔNG sửa mã nguồn Python.
>   - KHÔNG gọi Gemini, Apify hay bất kỳ API trả phí nào.
>   - **PHÁN QUYẾT KỸ THUẬT: STATIC AUDIT ONLY. Tuyệt đối KHÔNG tuyên bố migration an toàn hoặc sẵn sàng APPLY khi chưa có kiểm thử thực tế trên SQL Server**.

---

## 1. Rà Soát Chi Tiết Khóa Ngoại (Foreign Keys)

### 1.1. Phân Tích Cách Sử Dụng `OBJECT_ID` Tại Dòng 626, 646, 676
Trong khối kiểm tra PREFLIGHT cho 3 khóa ngoại:
- `FK_SocialDecisionSupport_Dataset` (Dòng 613 – 630)
- `FK_SocialDecisionSupport_PriorDataset` (Dòng 633 – 650)
- `FK_SocialRecommendations_SocialDecisionSupport` (Dòng 663 – 680)

Đoạn mã hiện tại sử dụng điều kiện đếm cột như sau:
```sql
-- Dòng 626:
) OR (SELECT COUNT(*) FROM sys.foreign_key_columns WHERE constraint_object_id = OBJECT_ID(N'[dbo].[FK_SocialDecisionSupport_Dataset]')) <> 1

-- Dòng 646:
) OR (SELECT COUNT(*) FROM sys.foreign_key_columns WHERE constraint_object_id = OBJECT_ID(N'[dbo].[FK_SocialDecisionSupport_PriorDataset]')) <> 1

-- Dòng 676:
) OR (SELECT COUNT(*) FROM sys.foreign_key_columns WHERE constraint_object_id = OBJECT_ID(N'[dbo].[FK_SocialRecommendations_SocialDecisionSupport]')) <> 1
```

#### Phân tích rủi ro kỹ thuật:
1. **Rủi ro `OBJECT_ID(...)` trả về `NULL` (False Positive ABORT)**:
   - Hàm `OBJECT_ID(N'[dbo].[FK_...]')` nhận chuỗi tường minh schema `[dbo]`. Nếu khóa ngoại được tạo trong schema khác hoặc user thực thi có default schema khác, hoặc collation của database là Case-Sensitive (CS) có sai khác chữ hoa/thường, `OBJECT_ID` có thể trả về `NULL`.
   - Khi đó `SELECT COUNT(*) WHERE constraint_object_id = NULL` trả về `0`. Do điều kiện `0 <> 1` là `TRUE`, script sẽ lập tức kích hoạt `RAISERROR ABORT` báo sai cấu trúc (báo lỗi giả).
2. **Nguy cơ nhầm lẫn đối tượng giữa các bảng**:
   - Nếu trong CSDL tồn tại một đối tượng trùng tên ở một bảng khác, `OBJECT_ID(name)` sẽ lấy ID toàn cục đầu tiên mà không ràng buộc với bảng cha `parent_object_id`.
3. **Mất liên kết ngữ cảnh (Correlation Loss)**:
   - Mệnh đề `OR (SELECT COUNT(*) ...)` là một truy vấn độc lập, tách rời hoàn toàn khỏi alias `fk` trong mệnh đề `NOT EXISTS` phía trước. 

---

### 1.2. Kiểm Tra Trạng Thái `is_disabled` và `is_not_trusted` Của Khóa Ngoại
Trong metadata của SQL Server (`sys.foreign_keys`):
- `is_disabled = 1`: Khóa ngoại đang bị vô hiệu hóa (tạo hoặc chỉnh sửa bằng `NOCHECK CONSTRAINT`).
- `is_not_trusted = 1`: Khóa ngoại không được tin cậy vì khi kích hoạt lại không kiểm tra dữ liệu cũ (`WITH NOCHECK`). Query Optimizer của SQL Server sẽ **không** sử dụng FK này để tối ưu hóa truy vấn (Foreign Key Join Elimination).

#### Hiện trạng trong file SQL (Dòng 615–626, 635–646, 665–676):
- Khối PREFLIGHT **hoàn toàn không kiểm tra** `fk.is_disabled` và `fk.is_not_trusted`.
- Hệ quả khi chạy:
  1. Nếu một FK đã tồn tại nhưng đang bị `is_disabled = 1` hoặc `is_not_trusted = 1`, PREFLIGHT vẫn đánh giá: **ĐẠT YÊU CẦU**.
  2. Khi chuyển sang APPLY (Dòng 1033, 1041, 1130): Script kiểm tra `IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = ...)` $\rightarrow$ Vì FK đã tồn tại, APPLY **bỏ qua không tạo lại và không kích hoạt lại**.
  3. Kết quả: Khóa ngoại **tiếp tục bị vô hiệu hóa hoặc không được tin cậy** trong môi trường vận hành mà không ai hay biết!

---

### 1.3. Bảng Tổng Hợp Kiểm Tra Thuộc Tính 3 Khóa Ngoại

| Khóa ngoại | Bảng cha | Bảng tham chiếu | Cặp cột tham chiếu | Số cột | ON DELETE | Kiểm tra `is_disabled`? | Kiểm tra `is_not_trusted`? |
| :--- | :--- | :--- | :--- | :---: | :---: | :---: | :---: |
| `FK_SocialDecisionSupport_Dataset` | `SocialDecisionSupport` | `SocialDatasets` | `DatasetID = DatasetID` | Đúng 1 | NO ACTION (`delete_referential_action = 0`) | ❌ **CHƯA KIỂM TRA** | ❌ **CHƯA KIỂM TRA** |
| `FK_SocialDecisionSupport_PriorDataset` | `SocialDecisionSupport` | `SocialDatasets` | `PriorDatasetID = DatasetID` | Đúng 1 | NO ACTION (`delete_referential_action = 0`) | ❌ **CHƯA KIỂM TRA** | ❌ **CHƯA KIỂM TRA** |
| `FK_SocialRecommendations_SocialDecisionSupport` | `SocialRecommendations` | `SocialDecisionSupport` | `DecisionSupportID = DecisionSupportID` | Đúng 1 | NO ACTION (`delete_referential_action = 0`) | ❌ **CHƯA KIỂM TRA** | ❌ **CHƯA KIỂM TRA** |

---

## 2. Rà Soát Chi Tiết Check Constraint (`CK_SocialRecommendations_SourceType`)

### 2.1. Thẩm Định Trạng Thái `is_disabled` và `is_not_trusted`
Tại dòng 686 – 718 của file SQL:
```sql
SELECT 
    @RawCheckDef = definition,
    @CheckParentColId = parent_column_id
FROM sys.check_constraints
WHERE name = N'CK_SocialRecommendations_SourceType'
  AND parent_object_id = OBJECT_ID(N'[dbo].[SocialRecommendations]');
```

#### Phát hiện kỹ thuật:
- Script lấy `definition` và `parent_column_id`, nhưng **không đọc** `is_disabled` và `is_not_trusted` từ `sys.check_constraints`.
- Trong khi đó, lệnh tạo tại APPLY (Dòng 1116) yêu cầu:
  ```sql
  ALTER TABLE [dbo].[SocialRecommendations] WITH CHECK
  ADD CONSTRAINT [CK_SocialRecommendations_SourceType]
      CHECK ([SourceType] IN (N'LegacyUnknown', N'DecisionSupport', N'GeminiLegacy'));
  ```
  Lệnh DDL này đảm bảo `WITH CHECK` (tức `is_disabled = 0` và `is_not_trusted = 0`).
- **Kẽ hở**: Nếu một DBA trước đó đã chạy `ALTER TABLE SocialRecommendations NOCHECK CONSTRAINT CK_SocialRecommendations_SourceType`:
  - `is_disabled = 1`.
  - PREFLIGHT thẩm định định nghĩa chuỗi qua 12 mẫu Canonical và vòng lặp WHILE $\rightarrow$ Báo **HỢP LỆ (PASSED)**.
  - APPLY thấy constraint đã tồn tại $\rightarrow$ **Bỏ qua không tạo lại**.
  - **Hậu quả**: Constraint không hề có hiệu lực ngăn chặn dữ liệu rác, bất kỳ chuỗi nào cũng có thể INSERT vào `SourceType`!

### 2.2. Tính Bất Biến Của Whitelist
- Thuật toán Whitelist 12 mẫu Canonical và Structural Token Reduction bằng vòng lặp WHILE (Dòng 779–830) được bảo toàn nghiêm ngặt, không bị nới lỏng. Mọi biểu thức chứa `A, B, C`, điều kiện luôn đúng (`1=1`), toán tử cấm (`AND`, `LIKE`, `CASE`) đều bị từ chối an toàn.

---

## 3. Đối Chiếu 12 Cột Bảng `SocialDecisionSupport` Giữa PREFLIGHT và APPLY

Bảng đối chiếu toàn diện 12 cột giữa 3 vị trí trong mã nguồn:
1. `CREATE TABLE` (Dòng 936–951)
2. `ALTER TABLE` bổ sung từng cột (Dòng 955–1030)
3. `PREFLIGHT` validation (Dòng 403–532)

| STT | Tên cột | Định nghĩa trong CREATE TABLE (APPLY) | Định nghĩa trong ALTER TABLE (APPLY) | Tiền kiểm tra trong PREFLIGHT | Đánh giá tính toàn vẹn |
| :---: | :--- | :--- | :--- | :--- | :--- |
| **1** | `DecisionSupportID` | `INT IDENTITY(1,1) NOT NULL`, PK | *(Không có ALTER vì IDENTITY không add được)* | Kiểm tra: `sys.identity_columns`, INT, PK Clustered duy nhất 1 key ordinal=1, 0 included | ✅ **HOÀN CHỈNH**: Kiểm tra chuẩn mực, ABORT nếu không phải IDENTITY. |
| **2** | `DatasetID` | `INT NOT NULL` | *(Không có ALTER ADD DatasetID)* | Kiểm tra: kiểu INT, `is_nullable = 0` | ✅ **HOÀN CHỈNH**: Đảm bảo bắt buộc NOT NULL. |
| **3** | `PriorDatasetID` | `INT NULL` | `ADD [PriorDatasetID] INT NULL` | ❌ **CHƯA KIỂM TRA** nếu bảng đã tồn tại | ⚠️ **RỦI RO**: Nếu cột đã có sẵn nhưng sai kiểu (vd: `BIGINT` hoặc `VARCHAR`), PREFLIGHT và APPLY đều bỏ qua. |
| **4** | `DecisionSupportJSON` | `NVARCHAR(MAX) NOT NULL` *(Không có default)* | `ADD [DecisionSupportJSON] NVARCHAR(MAX) NOT NULL CONSTRAINT DF_..._JSON_Temp DEFAULT N'{}'` | ❌ **CHƯA KIỂM TRA** nếu bảng đã tồn tại | ⚠️ **RỦI RO CAO**: Nếu cột đã tồn tại nhưng có độ dài giới hạn (vd `VARCHAR(100)`), PREFLIGHT bỏ qua, APPLY không bổ sung, khi insert JSON lớn sẽ bị lỗi truncation. |
| **5** | `TotalDecisions` | `INT NOT NULL CONSTRAINT DF_..._TotalDecisions DEFAULT 0` | `ADD [TotalDecisions] INT NOT NULL CONSTRAINT DF_..._TotalDecisions DEFAULT 0` | ❌ **CHƯA KIỂM TRA** nếu bảng đã tồn tại | ⚠️ **RỦI RO**: Bỏ sót kiểm tra kiểu INT, nullability và default constraint. |
| **6** | `RequiresReviewCount` | `INT NOT NULL CONSTRAINT DF_..._RequiresReviewCount DEFAULT 0` | `ADD [RequiresReviewCount] INT NOT NULL CONSTRAINT DF_..._RequiresReviewCount DEFAULT 0` | ❌ **CHƯA KIỂM TRA** nếu bảng đã tồn tại | ⚠️ **RỦI RO**: Bỏ sót kiểm tra kiểu INT, nullability và default constraint. |
| **7** | `Reliability` | `NVARCHAR(20) NOT NULL CONSTRAINT DF_..._Reliability DEFAULT N'Medium'` | `ADD [Reliability] NVARCHAR(20) NOT NULL CONSTRAINT DF_..._Reliability DEFAULT N'Medium'` | ❌ **CHƯA KIỂM TRA** nếu bảng đã tồn tại | ⚠️ **RỦI RO**: Bỏ sót kiểm tra độ dài 20 và default constraint. |
| **8** | `HasPriorData` | `BIT NOT NULL CONSTRAINT DF_..._HasPriorData DEFAULT 0` | `ADD [HasPriorData] BIT NOT NULL CONSTRAINT DF_..._HasPriorData DEFAULT 0` | ❌ **CHƯA KIỂM TRA** nếu bảng đã tồn tại | ⚠️ **RỦI RO**: Bỏ sót kiểm tra kiểu BIT, nullability và default constraint. |
| **9** | `VolumeGrowthRate` | `FLOAT NULL` | `ADD [VolumeGrowthRate] FLOAT NULL` | ❌ **CHƯA KIỂM TRA** nếu bảng đã tồn tại | ⚠️ **RỦI RO**: Bỏ sót kiểm tra kiểu FLOAT và nullability. |
| **10** | `Version` | `INT NOT NULL CONSTRAINT DF_..._Version DEFAULT 1` | `ADD [Version] INT NOT NULL CONSTRAINT DF_..._Version DEFAULT 1` | Chỉ kiểm tra tồn tại và kiểm tra dữ liệu trùng lặp `(DatasetID, Version)` | ⚠️ **RỦI RO VỪA**: KHÔNG kiểm tra kiểu dữ liệu `INT`, nullability `NOT NULL` hay giá trị default. |
| **11** | `IsCurrent` | `BIT NOT NULL CONSTRAINT DF_..._IsCurrent DEFAULT 1` | `ADD [IsCurrent] BIT NOT NULL CONSTRAINT DF_..._IsCurrent DEFAULT 1` (kèm check dữ liệu) | Chỉ kiểm tra tồn tại và kiểm tra nhiều hơn 1 phiên `IsCurrent = 1` | ⚠️ **RỦI RO VỪA**: KHÔNG kiểm tra kiểu dữ liệu `BIT`, nullability `NOT NULL` hay giá trị default. |
| **12** | `AnalyzedAt` | `DATETIME NOT NULL CONSTRAINT DF_..._AnalyzedAt DEFAULT GETDATE()` | `ADD [AnalyzedAt] DATETIME NOT NULL CONSTRAINT DF_..._AnalyzedAt DEFAULT GETDATE()` | ❌ **CHƯA KIỂM TRA** nếu bảng đã tồn tại | ⚠️ **RỦI RO**: Bỏ sót kiểm tra kiểu DATETIME và default constraint. |

#### Bất Đối Xứng Kiến Trúc (Architectural Asymmetry):
- Bảng `SocialRecommendations` ở Section 2.6 có cơ chế tiền kiểm tra chi tiết cả 5 cột persistence về kiểu dữ liệu, độ dài, nullability, và default constraint.
- Ngược lại, bảng `SocialDecisionSupport` ở Section 3 chỉ kiểm tra 2 cột (`DecisionSupportID`, `DatasetID`), hoàn toàn bỏ qua việc thẩm định cấu trúc của 10 cột còn lại nếu bảng đã tồn tại trước đó.

---

## 4. Rà Soát Unique Constraint và Index

### 4.1. Ràng Buộc `UQ_SocialDecisionSupport_Dataset_Version`
- **APPLY sẽ tạo (Dòng 1051–1055)**:
  ```sql
  ALTER TABLE [dbo].[SocialDecisionSupport]
  ADD CONSTRAINT [UQ_SocialDecisionSupport_Dataset_Version] 
      UNIQUE ([DatasetID], [Version]);
  ```
  Thứ tự cột khóa: `DatasetID` ở `key_ordinal = 1`, `Version` ở `key_ordinal = 2`.
- **PREFLIGHT kiểm tra (Dòng 543–547)**:
  ```sql
  AND (SELECT COUNT(*) FROM sys.index_columns ic 
       INNER JOIN sys.columns c ON ic.object_id = c.object_id AND ic.column_id = c.column_id
       WHERE ic.object_id = kc.parent_object_id AND ic.index_id = kc.unique_index_id
         AND ic.is_included_column = 0 AND ic.key_ordinal > 0
         AND c.name IN (N'DatasetID', N'Version')) = 2
  ```
- **LỖI PHÁT HIỆN**: Mệnh đề chỉ kiểm tra `c.name IN (N'DatasetID', N'Version')` và tổng số cột bằng 2, **KHÔNG kiểm tra `key_ordinal` của từng cột**.
  - Nếu CSDL đã có constraint tạo ngược thứ tự: `UNIQUE ([Version], [DatasetID])`, PREFLIGHT vẫn báo **HỢP LỆ**, và APPLY bỏ qua không sửa.
  - Về mặt tối ưu hóa truy vấn: Index bị đảo ngược sẽ **không thể seek** khi truy vấn chỉ lọc theo `DatasetID`!

### 4.2. Filtered Unique Index `UQ_SocialDecisionSupport_Dataset_Current`
- **APPLY (Dòng 1061–1066)**:
  - Bảng: `SocialDecisionSupport`
  - Cột khóa: `DatasetID`
  - Cột INCLUDE: `DecisionSupportID`, `Version`, `AnalyzedAt`
  - Filter: `WHERE [IsCurrent] = 1`
  - Unique: `UNIQUE NONCLUSTERED`
- **PREFLIGHT (Dòng 563–608)**:
  - Kiểm tra `i.is_unique = 1`, `i.has_filter = 1`: **CÓ**.
  - Kiểm tra `key_ordinal = 1` và `c.name = 'DatasetID'`: **CÓ**.
  - Tổng số key columns = 1: **CÓ**.
  - Chuẩn hóa chuỗi filter definition so khớp chính xác: **CÓ**.
  - Kiểm tra đúng 3 cột INCLUDE và tổng số cột INCLUDE = 3: **CÓ**.
- **Đánh giá**: Khối kiểm tra này đạt độ chuẩn xác rất cao.

### 4.3. Covering Index `IX_SocialRecommendations_Dataset_Current`
- **APPLY (Dòng 1142–1147)**:
  - Bảng: `SocialRecommendations`
  - Cột khóa: `DatasetID` (1), `IsCurrent` (2), `SourceType` (3)
  - Cột INCLUDE: `RecommendationID`, `Title`, `Priority`, `TargetDepartment`, `Confidence`, `DecisionSupportID` (6 cột)
  - Loại index: `NONCLUSTERED` (Non-Unique)
- **PREFLIGHT (Dòng 834–866)**:
  - Kiểm tra đúng 3 key columns với đúng thứ tự `key_ordinal` (1, 2, 3): **CÓ**.
  - Tổng số key columns = 3: **CÓ**.
  - Kiểm tra đúng 6 cột INCLUDE và tổng số cột INCLUDE = 6: **CÓ**.
- **Điểm lưu ý**: PREFLIGHT chưa kiểm tra thuộc tính `is_unique = 0`. Nếu một DBA tạo nhầm index này thành UNIQUE index, PREFLIGHT sẽ không phát hiện ra, dẫn đến nguy cơ lỗi khi một dataset có nhiều recommendations.

---

## 5. Bảng Ma Trận Đối Chiếu PREFLIGHT vs APPLY Toàn Diện

Bảng tổng hợp đối soát từng đối tượng:

| Tên đối tượng | APPLY sẽ tạo gì? | PREFLIGHT đã kiểm tra gì? | Kiểm tra cấu trúc hay chỉ tồn tại? | Trường hợp PREFLIGHT ĐẠT nhưng APPLY THẤT BẠI? | Trường hợp APPLY BỎ QUA đối tượng sai cấu trúc? |
| :--- | :--- | :--- | :---: | :--- | :--- |
| **Cột SocialRecommendations** (5 cột persistence) | `ALTER TABLE ADD`: Rationale, EvidenceJSON, EvidenceCitations, IsCurrent, SourceType, DecisionSupportID | Quét chi tiết kiểu, độ dài, nullability, defaults của 5 cột (Dòng 263-379) | Cấu trúc sâu toàn diện | **KHÔNG**: Nếu sai cấu trúc, PREFLIGHT sẽ ABORT ngay lập tức. | **KHÔNG**: PREFLIGHT chặn trước khi APPLY chạy. |
| **Cột SocialDecisionSupport** (12 cột) | `CREATE TABLE` hoặc `ALTER TABLE ADD` từng cột thiếu (Dòng 955-1030) | Chỉ kiểm tra DecisionSupportID (IDENTITY), DatasetID (INT NOT NULL), Version (tồn tại), IsCurrent (tồn tại) | **CHỈ TỒN TẠI** (cho 10/12 cột) | **CÓ**: Nếu bảng đã có sẵn cột nhưng sai kiểu (vd: `DecisionSupportJSON VARCHAR(100)`), PREFLIGHT báo ĐẠT, APPLY bỏ qua ALTER ADD, ứng dụng runtime sẽ crash. | **CÓ**: APPLY dùng `IF COL_LENGTH(...) IS NULL` nên bỏ qua cột đã có dù sai kiểu dữ liệu. |
| **PK SocialRecommendations** | Tạo trong baseline schema | Kiểm tra `kc.type = 'PK'`, `key_ordinal = 1`, `c.name = 'RecommendationID'`, tổng key = 1, included = 0 | Cấu trúc sâu toàn diện | **KHÔNG** | **KHÔNG** |
| **PK SocialDecisionSupport** | `PRIMARY KEY CLUSTERED ([DecisionSupportID] ASC)` trong CREATE TABLE | Kiểm tra `kc.type = 'PK'`, `key_ordinal = 1`, `c.name = 'DecisionSupportID'`, tổng key = 1, included = 0 | Cấu trúc sâu toàn diện | **KHÔNG** | **KHÔNG** |
| **FK_SocialDecisionSupport_Dataset** | `FOREIGN KEY (DatasetID) REFERENCES SocialDatasets(DatasetID) ON DELETE NO ACTION` | Kiểm tra bảng cha, bảng con, cột cha, cột con, delete action = 0, count = 1 | Cấu trúc (nhưng thiếu `is_disabled` / `trusted`) | **CÓ**: Nếu bảng `SocialDecisionSupport` đã có dữ liệu mang `DatasetID` không tồn tại trong `SocialDatasets`, PREFLIGHT không kiểm tra data integrity của FK này $\rightarrow$ APPLY chạy `ALTER TABLE ADD CONSTRAINT` sẽ bị **LỖI 547**! | **CÓ**: Nếu FK đã tồn tại nhưng bị `is_disabled = 1` hoặc `is_not_trusted = 1`, APPLY bỏ qua không kích hoạt lại. |
| **FK_SocialDecisionSupport_PriorDataset** | `FOREIGN KEY (PriorDatasetID) REFERENCES SocialDatasets(DatasetID) ON DELETE NO ACTION` | Kiểm tra bảng cha, bảng con, cột cha, cột con, delete action = 0, count = 1 | Cấu trúc (nhưng thiếu `is_disabled` / `trusted`) | **CÓ**: Tương tự, nếu `PriorDatasetID` chứa giá trị mồ côi, APPLY sẽ bị **LỖI 547**. | **CÓ**: Bỏ qua nếu FK tồn tại ở trạng thái disabled. |
| **FK_SocialRecommendations_SocialDecisionSupport** | `FOREIGN KEY (DecisionSupportID) REFERENCES SocialDecisionSupport(DecisionSupportID) ON DELETE NO ACTION` | Kiểm tra bảng cha, bảng con, cột cha, cột con, delete action = 0, count = 1 | Cấu trúc (nhưng thiếu `is_disabled` / `trusted`) | **CÓ**: Nếu `SourceType` chưa có nhưng `DecisionSupportID` đã có dữ liệu mồ côi (vì Dòng 170 bỏ qua kiểm tra data khi SourceType chưa tồn tại) $\rightarrow$ APPLY bị **LỖI 547**. | **CÓ**: Bỏ qua nếu FK tồn tại ở trạng thái disabled. |
| **UQ_SocialDecisionSupport_Dataset_Version** | `UNIQUE ([DatasetID], [Version])` | Kiểm tra `kc.type = 'UQ'`, count = 2, names IN ('DatasetID', 'Version'), included = 0 | **SAI SÓT THỨ TỰ CỘT** (Không kiểm tra key_ordinal) | **KHÔNG** (về mặt DDL) | **CÓ**: Nếu constraint cũ tạo ngược thứ tự `(Version, DatasetID)`, APPLY bỏ qua, hệ quả là mất khả năng seek theo DatasetID. |
| **CK_SocialRecommendations_SourceType** | `CHECK ([SourceType] IN ('LegacyUnknown', 'DecisionSupport', 'GeminiLegacy')) WITH CHECK` | Kiểm tra bảng cha, parent_column_id, token isolation, Whitelist 12 Canonical, WHILE loop | Cấu trúc sâu (nhưng thiếu `is_disabled` / `trusted`) | **KHÔNG** | **CÓ**: Nếu constraint cũ bị `NOCHECK` (`is_disabled = 1`), APPLY bỏ qua, constraint vô dụng trong thực tế. |
| **UQ_SocialDecisionSupport_Dataset_Current** | Filtered Unique Index `(DatasetID) INCLUDE (...) WHERE IsCurrent = 1` | Kiểm tra is_unique, has_filter, key_ordinal=1, filter_definition, 3 included columns | Cấu trúc sâu toàn diện | **KHÔNG** | **KHÔNG** |
| **IX_SocialRecommendations_Dataset_Current** | Covering Index `(DatasetID, IsCurrent, SourceType) INCLUDE (...)` | Kiểm tra 3 key ordinals, 6 included columns, không thừa cột | Cấu trúc sâu (thiếu check `is_unique = 0`) | **KHÔNG** | **CÓ**: Nếu index cũ bị tạo nhầm thành UNIQUE, APPLY bỏ qua. |

---

## 6. Phân Định Minh Bạch: 4 Nhóm Phát Hiện Bắt Buộc

### 6.1. Đã Kiểm Tra Trực Tiếp Trong Source SQL
1. **Dòng 626, 646, 676**: Lệnh đếm cột FK sử dụng biểu thức rời rạc `constraint_object_id = OBJECT_ID(N'[dbo].[FK_...]')` thay vì dùng trực tiếp `fk.object_id` từ kết quả JOIN của `sys.foreign_keys`.
2. **Dòng 615–626, 635–646, 665–676**: Cả 3 khối kiểm tra FK đều **hoàn toàn vắng bóng** thuộc tính `fk.is_disabled` và `fk.is_not_trusted`.
3. **Dòng 698–718**: Khối kiểm tra Check Constraint chỉ SELECT `definition` và `parent_column_id`, **không kiểm tra** `is_disabled` và `is_not_trusted`.
4. **Dòng 543–547**: Khối kiểm tra `UQ_SocialDecisionSupport_Dataset_Version` sử dụng `c.name IN (N'DatasetID', N'Version')` và kiểm tra tổng bằng 2, **không kiểm tra `key_ordinal = 1` cho DatasetID và `key_ordinal = 2` cho Version**.
5. **Dòng 403–532**: Section 3 chỉ kiểm tra kiểu dữ liệu của `DecisionSupportID`, `DatasetID` và sự tồn tại của `Version`, `IsCurrent`. **Hoàn toàn không có kiểm tra kiểu dữ liệu, nullability và default constraints cho 8 cột còn lại** của bảng `SocialDecisionSupport`.
6. **Dòng 170**: Khối tiền kiểm tra dữ liệu mồ côi của `DecisionSupportID` trên bảng `SocialRecommendations` chỉ được kích hoạt khi `IF @SourceTypeColExistedPreflight = 1`.

---

### 6.2. Phát Hiện Có Thể Tái Hiện Bằng Phân Tích Logic
1. **Kịch bản FK Disabled**:
   - Khởi tạo: Bảng đã có `FK_SocialDecisionSupport_Dataset` nhưng bị DBA vô hiệu hóa bằng lệnh `ALTER TABLE SocialDecisionSupport NOCHECK CONSTRAINT FK_SocialDecisionSupport_Dataset`.
   - Kết quả PREFLIGHT: Dòng 615 tìm thấy FK, dòng 626 đếm đúng 1 cột $\rightarrow$ Báo **ĐẠT YÊU CẦU**.
   - Kết quả APPLY: Dòng 1033 kiểm tra `IF NOT EXISTS` $\rightarrow$ Thấy đã có nên bỏ qua.
   - **Hậu quả logic**: Khóa ngoại tiếp tục ở trạng thái DISABLED trong production mà không hề được kích hoạt lại.
2. **Kịch bản CHECK Constraint Disabled**:
   - Khởi tạo: `CK_SocialRecommendations_SourceType` bị vô hiệu hóa `is_disabled = 1`.
   - Kết quả PREFLIGHT: Chuẩn hóa definition khớp Canonical Whitelist $\rightarrow$ Báo **ĐẠT YÊU CẦU**.
   - Kết quả APPLY: Bỏ qua tạo mới vì `IF NOT EXISTS` trả về FALSE.
   - **Hậu quả logic**: Hệ thống không có ràng buộc kiểm soát giá trị của cột `SourceType`.
3. **Kịch bản Data Truncation trên `SocialDecisionSupport`**:
   - Khởi tạo: Bảng `SocialDecisionSupport` tồn tại từ một phiên bản thử nghiệm cũ với cột `DecisionSupportJSON VARCHAR(50)`.
   - Kết quả PREFLIGHT: Không kiểm tra kiểu cột này $\rightarrow$ Báo **ĐẠT YÊU CẦU**.
   - Kết quả APPLY: Dòng 962 thấy `COL_LENGTH IS NOT NULL` $\rightarrow$ Bỏ qua lệnh `ALTER TABLE ADD`.
   - **Hậu quả logic**: Khi Decision Support Agent lưu chuỗi JSON phân tích dung lượng lớn vào bảng, SQL Server sẽ ném lỗi runtime `String or binary data would be truncated`.
4. **Kịch bản DDL Error 547 do dữ liệu mồ côi**:
   - Khởi tạo: Bảng `SocialDecisionSupport` đã có dữ liệu và có bản ghi mang `DatasetID = 9999` (không có trong `SocialDatasets`).
   - Kết quả PREFLIGHT: Không có truy vấn kiểm tra dữ liệu toàn vẹn giữa `SocialDecisionSupport` và `SocialDatasets` $\rightarrow$ Báo **ĐẠT YÊU CẦU**.
   - Kết quả APPLY: Dòng 1035 thực thi `ALTER TABLE ... ADD CONSTRAINT FK_...` $\rightarrow$ SQL Server văng lỗi 547 vì vi phạm ràng buộc dữ liệu hiện hành $\rightarrow$ **MIGRATION THẤT BẠI VÀ BỊ ROLLBACK**.

---

### 6.3. Rủi Ro Cần Xác Minh Trên SQL Server Thật
1. **Khả năng giải quyết tên đối tượng của `OBJECT_ID`**:
   - Cần kiểm chứng trên phiên bản SQL Server mục tiêu (SQL Server 2008 R2, 2014, 2019, 2022) xem hàm `OBJECT_ID(N'[dbo].[FK_Name]')` có luôn trả về ID chính xác khi database sử dụng collation Case-Sensitive (CS) hoặc khi user đăng nhập có default_schema khác `dbo`.
2. **Định dạng serialize definition của CHECK Constraint**:
   - Cần xác nhận trên database thực tế xem chuỗi `sys.check_constraints.definition` được SQL Server Engine sinh ra dưới dạng nào (số lượng dấu ngoặc đơn lồng nhau, tiền tố `N''`) để đảm bảo không phát sinh false-positive ABORT với các phiên bản CU/SP khác nhau.
3. **Thời gian giữ khóa `TABLOCKX`**:
   - Cần đo kiểm thời gian lock bảng độc quyền khi APPLY thực thi các lệnh `CHECKSUM_AGG` trên bảng `SocialRecommendations` trong môi trường Staging có khối lượng dữ liệu tương đương Production.

---

### 6.4. Đề Xuất Sửa Cụ Thể (Kèm Vị Trí Dòng Trong File SQL)

#### Đề xuất 1: Sửa Kiểm Tra Khóa Ngoại (Dòng 615–630, 635–650, 665–680)
Thay thế việc gọi `OBJECT_ID` và bổ sung kiểm tra `is_disabled = 0` và `is_not_trusted = 0`:
```sql
-- VỊ TRÍ ĐỀ XUẤT SỬA (Dòng 615 - 630):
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
      AND fk.is_disabled = 0              -- Bắt buộc: Đang được kích hoạt
      AND fk.is_not_trusted = 0           -- Bắt buộc: Đã được kiểm tra và tin cậy
      AND (SELECT COUNT(*) FROM sys.foreign_key_columns sub_fkc 
           WHERE sub_fkc.constraint_object_id = fk.object_id) = 1 -- Khắc phục OBJECT_ID
)
BEGIN
    RAISERROR(N'ABORT: Khóa ngoại FK_SocialDecisionSupport_Dataset thiếu, sai cấu trúc, hoặc đang ở trạng thái DISABLED / UNTRUSTED.', 16, 1);
END;
```

#### Đề xuất 2: Bổ Sung Kiểm Tra `is_disabled` và `is_not_trusted` Cho Check Constraint (Dòng 700–712)
```sql
-- VỊ TRÍ ĐỀ XUẤT SỬA (Dòng 700 - 712):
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

IF @CheckIsDisabled = 1 OR @CheckIsNotTrusted = 1
BEGIN
    RAISERROR(N'ABORT: Check Constraint CK_SocialRecommendations_SourceType đang ở trạng thái DISABLED hoặc UNTRUSTED. Yêu cầu DBA kích hoạt WITH CHECK.', 16, 1);
END;
```

#### Đề xuất 3: Siết Chặt Thứ Tự Cột Khóa Cho `UQ_SocialDecisionSupport_Dataset_Version` (Dòng 543–548)
```sql
-- VỊ TRÍ ĐỀ XUẤT SỬA (Dòng 543 - 548):
-- Kiểm tra chính xác DatasetID ở key_ordinal = 1 và Version ở key_ordinal = 2
AND (SELECT COUNT(*) FROM sys.index_columns ic 
     INNER JOIN sys.columns c ON ic.object_id = c.object_id AND ic.column_id = c.column_id
     WHERE ic.object_id = kc.parent_object_id AND ic.index_id = kc.unique_index_id
       AND ic.is_included_column = 0 AND ic.key_ordinal > 0
       AND ((ic.key_ordinal = 1 AND c.name = N'DatasetID')
         OR (ic.key_ordinal = 2 AND c.name = N'Version'))) = 2
```

#### Đề xuất 4: Bổ Sung Schema Audit Cho 10 Cột Bảng `SocialDecisionSupport` (Dòng 432–460)
Tương tự như Section 2.6 của bảng `SocialRecommendations`, bổ sung vòng lặp hoặc khối thẩm định kiểu dữ liệu, độ dài, nullability cho các cột: `PriorDatasetID`, `DecisionSupportJSON` (nvarchar max), `TotalDecisions` (int), `RequiresReviewCount` (int), `Reliability` (nvarchar 20), `HasPriorData` (bit), `VolumeGrowthRate` (float), `Version` (int not null), `IsCurrent` (bit not null), `AnalyzedAt` (datetime not null) nếu bảng đã tồn tại trước đó.

#### Đề xuất 5: Bổ Sung Tiền Kiểm Tra Toàn Vẹn Dữ Liệu FK Khi Bảng Đã Có Sẵn Dữ Liệu
Trước khi chuyển sang APPLY, PREFLIGHT cần đếm số lượng bản ghi mồ côi:
- Số bản ghi trong `SocialDecisionSupport` có `DatasetID NOT IN (SELECT DatasetID FROM SocialDatasets)`.
- Số bản ghi trong `SocialDecisionSupport` có `PriorDatasetID IS NOT NULL AND PriorDatasetID NOT IN (SELECT DatasetID FROM SocialDatasets)`.
Nếu phát hiện > 0, phát lệnh `RAISERROR ABORT` ngay trong PREFLIGHT để tránh lỗi 547 khi APPLY.

---

## 7. Báo Cáo Tuân Thủ & Thông Số Tệp Tin

### 7.1. Bảng Thông Số Tệp Tin
| Tên file | Đường dẫn tuyệt đối | Số dòng (Lines) | Dung lượng (Bytes) | Trạng thái chỉnh sửa |
| :--- | :--- | :---: | :---: | :---: |
| **Script Migration SQL** | [migrations/phase_2_1_decision_support_persistence.sql](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/migrations/phase_2_1_decision_support_persistence.sql) | **1,294** | **78,784** | **NGUYÊN VẸN** (Không chỉnh sửa theo quy tắc) |
| **Báo Cáo Static Audit 2.4.5** | [docs/phase_2_1_migration_static_audit_2_4_5.md](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/docs/phase_2_1_migration_static_audit_2_4_5.md) | **268** | **23,850** | **TẠO MỚI** |

### 7.2. Xác Nhận An Toàn Tuyệt Đối
- [x] Không chỉnh sửa `migrations/phase_2_1_decision_support_persistence.sql`.
- [x] Không chỉnh sửa bất kỳ file mã nguồn Python nào (`database.py`, `main.py`, controllers, services).
- [x] Không kết nối SQL Server, không thực thi DDL/DML.
- [x] Không chạy Flask server.
- [x] Không gọi Gemini API hay bất kỳ dịch vụ tính phí nào.

---

## KẾT LUẬN KỸ THUẬT CHÍNH THỨC

> ⚠️ **TUÂN THỦ QUY TẮC BẮT BUỘC**:
> **TUYỆT ĐỐI KHÔNG TUYÊN BỐ MIGRATION AN TOÀN HOẶC SẴN SÀNG APPLY KHI CHƯA CÓ KIỂM THỬ THỰC TẾ TRÊN SQL SERVER**.
>
> **PHÁN QUYẾT KỸ THUẬT CHÍNH THỨC**:  
> **STATIC AUDIT ONLY — PHÁT HIỆN CÁC ĐIỂM RỦI RO CẦN HIỆU CHỈNH TRƯỚC STAGING**  
> *(Quá trình static audit chuyên sâu đã phát hiện chính xác 5 điểm rủi ro tiềm ẩn: thiếu kiểm tra is_disabled/is_not_trusted trên FK và CHECK; rủi ro OBJECT_ID trả về NULL; thiếu kiểm tra thứ tự key_ordinal trên UQ Dataset-Version; bất đối xứng schema audit trên 10 cột của SocialDecisionSupport; và nguy cơ lỗi DDL 547 do dữ liệu mồ côi. Các điểm này đã được định vị số dòng và có đề xuất sửa đổi cụ thể).*
