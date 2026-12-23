import pyodbc
import os
import json
import bcrypt
from dotenv import load_dotenv

# Tải biến môi trường từ file .env
load_dotenv()

# Chuỗi kết nối đến SQL Server — đọc từ biến môi trường
_DB_SERVER = os.getenv("DB_SERVER", "localhost")
_DB_NAME   = os.getenv("DB_NAME",   "QuanLyAIAgent")
_DB_TRUSTED = os.getenv("DB_TRUSTED_CONNECTION", "yes")
CONN_STR = (
    f"Driver={{SQL Server}};"
    f"Server={_DB_SERVER};"
    f"Database={_DB_NAME};"
    f"Trusted_Connection={_DB_TRUSTED};"
)

# --- CẤU HÌNH GEMINI TẬP TRUNG ---
# Đọc danh sách API Keys từ biến môi trường GEMINI_API_KEYS
# (các key phân cách nhau bằng dấu phẩy trong file .env)
_raw_keys = os.getenv("GEMINI_API_KEYS", "")
GEMINI_API_KEYS = [k.strip() for k in _raw_keys.split(",") if k.strip()]
GEMINI_MODEL_NAME = os.getenv("GEMINI_MODEL_NAME", "gemini-2.5-flash")

# Danh sách lỗi cho biết key cần được xoay vòng (hết quota, hết hạn, hoặc không hợp lệ)
_ROTATABLE_ERROR_KEYWORDS = [
    'quota', 'resource exhausted', '429',
    'rate limit', 'ratelimitexceeded', 'too many requests',
    'expired', 'invalid', 'unauthenticated', '400',
    'deadline', 'timeout', 'timed out'
]


class GeminiKeyRotator:
    """
    Quản lý danh sách Gemini API keys và tự động xoay vòng (round-robin)
    khi key hiện tại gặp lỗi quota / rate-limit.

    Cách dùng:
        rotator = GeminiKeyRotator()          # dùng singleton toàn cục
        response = rotator.generate(prompt)   # tự xoay key nếu cần
    """

    def __init__(self, keys: list = None, model_name: str = None):
        import google.generativeai as genai
        self._genai = genai
        
        db_keys = []
        try:
            conn = get_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT ConfigValue FROM SystemConfigs WHERE ConfigKey = 'APIKeys'")
            row = cursor.fetchone()
            if row and row[0]:
                db_keys = [k.strip() for k in row[0].replace('\r', '').split('\n') if k.strip()]
            conn.close()
        except:
            pass

        self._keys = [k for k in (keys or db_keys or GEMINI_API_KEYS) if k and 'REPLACE_WITH' not in k]
        if not self._keys:
            raise ValueError(
                "Chưa cấu hình Gemini API Key! "
                "Hãy thêm ít nhất 1 key hợp lệ vào Cấu hình AI hoặc trong database.py"
            )
        self._model_name = model_name or GEMINI_MODEL_NAME
        self._index = 0          # index key đang dùng
        self._model = None
        self._apply_current_key()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------
    def _apply_current_key(self):
        """Cấu hình genai với key tại vị trí _index hiện tại."""
        key = self._keys[self._index]
        self._genai.configure(api_key=key)
        self._model = self._genai.GenerativeModel(self._model_name)
        try:
            print(f"[KeyRotator] Dang dung Key #{self._index + 1} ({'*' * 8}{key[-6:]})")
        except Exception:
            pass

    def _rotate(self):
        """Chuyển sang key kế tiếp theo vòng tròn."""
        self._index = (self._index + 1) % len(self._keys)
        self._apply_current_key()

    @staticmethod
    def _is_rotatable_error(err: Exception) -> bool:
        err_str = str(err).lower()
        return any(kw in err_str for kw in _ROTATABLE_ERROR_KEYWORDS)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def get_model(self):
        """Trả về GenerativeModel đang dùng."""
        return self._model

    def get_current_api_key(self):
        """Trả về API key hiện tại đang dùng (để cho LangChain sử dụng)."""
        return self._keys[self._index]

    def generate(self, prompt: str, generation_config=None, target_model=None, timeout_seconds: float = 10.0):
        """
        Gọi model.generate_content(). Có cấu hình Strict Timeout (mặc định 10s) chống treo vô tận.
        Nếu gặp lỗi quota hoặc 503 High Demand thì tự động xoay key hoặc chuyển model dự phòng ngay lập tức.
        """
        models_to_try = []
        if target_model:
            models_to_try.append(target_model)
        if self._model_name not in models_to_try:
            models_to_try.append(self._model_name)
            
        # Thêm các model dự phòng: ưu tiên model nhanh và có sẵn
        fallback_models = ["gemini-2.5-flash", "gemini-flash-lite-latest", "gemini-flash-latest"]
        for m in fallback_models:
            if m not in models_to_try:
                models_to_try.append(m)

        last_err = None

        for current_model in models_to_try:
            start_index = self._index
            attempts = 0
            
            while attempts < len(self._keys):
                try:
                    model_to_use = self._genai.GenerativeModel(current_model)
                    req_opts = {"timeout": float(timeout_seconds)}
                    if generation_config:
                        return model_to_use.generate_content(prompt, generation_config=generation_config, request_options=req_opts)
                    return model_to_use.generate_content(prompt, request_options=req_opts)
                except Exception as e:
                    err_str = str(e).lower()
                    if 'not_found' in err_str or '404' in err_str:
                        print(f"[KeyRotator] Model '{current_model}' không tồn tại. Đổi model...")
                        break  # Bỏ qua model này, sang model kế tiếp

                    # Circuit Breaker: Nếu model bị 503 / High Demand / Service Unavailable / Quá tải
                    # Lập tức đổi model khác, KHÔNG retry vòng lặp các key trên cùng model đang nghẽn
                    if any(kw in err_str for kw in ('503', 'high demand', 'service unavailable', 'overloaded')):
                        print(f"[KeyRotator] Model '{current_model}' quá tải (503/High Demand). Đổi sang model khác...")
                        last_err = e
                        break

                    if self._is_rotatable_error(e):
                        print(f"[KeyRotator] Model '{current_model}' - Key #{self._index + 1} gặp lỗi/quota → Đổi key…")
                        last_err = e
                        self._rotate()
                        attempts += 1
                        if self._index == start_index:
                            break  # Quay về key ban đầu -> hết tất cả các key cho model này
                    else:
                        raise  # Lỗi khác -> văng lỗi
            
            print(f"[KeyRotator] Hết quota tất cả các key với model '{current_model}'. Chuyển sang model dự phòng...")

        raise Exception(
            f"Tất cả {len(self._keys)} API key đều gặp lỗi trên tất cả các model dự phòng.\n"
            f"Lỗi cuối cùng: {last_err}"
        )


# Singleton toàn cục — tất cả controller chỉ cần import biến này
_key_rotator: GeminiKeyRotator | None = None


def get_key_rotator() -> GeminiKeyRotator:
    """Trả về singleton GeminiKeyRotator (lazy-init)."""
    global _key_rotator
    if _key_rotator is None:
        _key_rotator = GeminiKeyRotator()
    return _key_rotator



def configure_ai():
    """Backward-compatible: trả về model hiện tại của rotator."""
    return get_key_rotator().get_model()

def get_connection():
    """Hàm tạo kết nối đến Database"""
    return pyodbc.connect(CONN_STR)

def init_db_schema():
    """Tự động kiểm tra và nâng cấp cấu trúc Database (Migrations)"""
    try:
        conn = get_connection()
        cursor = conn.cursor()
        
        # 1. Kiểm tra và tạo bảng SystemConfigs nếu chưa có
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID('SystemConfigs') AND type in ('U'))
            BEGIN
                CREATE TABLE SystemConfigs (
                    ConfigKey NVARCHAR(100) PRIMARY KEY,
                    ConfigValue NVARCHAR(MAX) NULL
                );
            END
        """)
        conn.commit()
        
        # Seed các giá trị mặc định cho SystemConfigs nếu bảng trống
        cursor.execute("SELECT COUNT(*) FROM SystemConfigs")
        if cursor.fetchone()[0] == 0:
            cursor.execute("INSERT INTO SystemConfigs (ConfigKey, ConfigValue) VALUES ('DefaultPrompt', '')")
            cursor.execute("INSERT INTO SystemConfigs (ConfigKey, ConfigValue) VALUES ('Temperature', '0.7')")
            cursor.execute("INSERT INTO SystemConfigs (ConfigKey, ConfigValue) VALUES ('MaxTokens', '8192')")
            cursor.execute("INSERT INTO SystemConfigs (ConfigKey, ConfigValue) VALUES ('APIKeys', '')")
            conn.commit()
            print("[DB SCHEMA] Đã tạo và seed dữ liệu mặc định cho bảng SystemConfigs.")

        # 2. Kiểm tra và thêm cột PlotlyJSON vào bảng Reports nếu chưa có
        cursor.execute("""
            IF NOT EXISTS (
                SELECT * FROM sys.columns 
                WHERE object_id = OBJECT_ID('Reports') AND name = 'PlotlyJSON'
            )
            BEGIN
                ALTER TABLE Reports ADD PlotlyJSON NVARCHAR(MAX)
            END
        """)
        conn.commit()

        # 3. Kiểm tra và thêm cột FileSize vào bảng ExcelFiles nếu chưa có
        cursor.execute("""
            IF NOT EXISTS (
                SELECT * FROM sys.columns 
                WHERE object_id = OBJECT_ID('ExcelFiles') AND name = 'FileSize'
            )
            BEGIN
                ALTER TABLE ExcelFiles ADD FileSize BIGINT DEFAULT 0
            END
        """)
        conn.commit()
        
        # 4. Kiểm tra và tạo bảng TokenLogs nếu chưa có
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID('TokenLogs') AND type in ('U'))
            BEGIN
                CREATE TABLE TokenLogs (
                    LogID INT IDENTITY(1,1) PRIMARY KEY,
                    UserID INT NULL,
                    TokensUsed INT NULL,
                    ActionName NVARCHAR(100) NULL,
                    LogTime DATETIME NULL
                );
            END
        """)
        conn.commit()

        # 5. Phân tích Dữ liệu Mạng xã hội (Giáo dục) - Tạo bảng theo thứ tự phụ thuộc
        # 5.1 Bảng SocialDatasets (Quản lý các bộ dữ liệu bài viết/bình luận)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID('SocialDatasets') AND type in ('U'))
            BEGIN
                CREATE TABLE SocialDatasets (
                    DatasetID INT IDENTITY(1,1) PRIMARY KEY,
                    UserID INT NOT NULL FOREIGN KEY REFERENCES Users(UserID),
                    DatasetName NVARCHAR(255) NOT NULL,
                    SourceType NVARCHAR(50) DEFAULT N'CSV',
                    FilePath NVARCHAR(500) NULL,
                    FileSize BIGINT DEFAULT 0,
                    TotalPosts INT DEFAULT 0,
                    TotalComments INT DEFAULT 0,
                    AnalysisStatus NVARCHAR(50) DEFAULT N'Pending',
                    LastAnalyzedAt DATETIME NULL,
                    CreatedAt DATETIME DEFAULT GETDATE()
                );
            END
        """)
        conn.commit()

        # 5.2 Bảng SocialPosts (Bài viết)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID('SocialPosts') AND type in ('U'))
            BEGIN
                CREATE TABLE SocialPosts (
                    PostID INT IDENTITY(1,1) PRIMARY KEY,
                    DatasetID INT NOT NULL FOREIGN KEY REFERENCES SocialDatasets(DatasetID) ON DELETE CASCADE,
                    ExternalPostID NVARCHAR(100) NULL,
                    AuthorName NVARCHAR(150) NULL,
                    Content NVARCHAR(MAX) NOT NULL,
                    PostedDate DATETIME NULL,
                    Url NVARCHAR(500) NULL,
                    LikeCount INT DEFAULT 0,
                    CommentCount INT DEFAULT 0,
                    ShareCount INT DEFAULT 0,
                    OverallSentiment NVARCHAR(20) DEFAULT N'Neutral',
                    PrimaryTopic NVARCHAR(100) DEFAULT N'Chung'
                );
            END
        """)
        conn.commit()

        # 5.3 Bảng SocialComments (Bình luận)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID('SocialComments') AND type in ('U'))
            BEGIN
                CREATE TABLE SocialComments (
                    CommentID INT IDENTITY(1,1) PRIMARY KEY,
                    PostID INT NOT NULL FOREIGN KEY REFERENCES SocialPosts(PostID) ON DELETE CASCADE,
                    ExternalCommentID NVARCHAR(100) NULL,
                    AuthorName NVARCHAR(150) NULL,
                    CommentText NVARCHAR(MAX) NOT NULL,
                    CommentDate DATETIME NULL,
                    LikeCount INT DEFAULT 0,
                    Sentiment NVARCHAR(20) DEFAULT N'Neutral',
                    SentimentScore FLOAT DEFAULT 0.0,
                    TopicCategory NVARCHAR(100) DEFAULT N'Chung',
                    Keywords NVARCHAR(MAX) NULL
                );
            END
        """)
        conn.commit()

        # 5.4 Bảng SentimentResults (Thống kê Cảm xúc theo Dataset)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID('SentimentResults') AND type in ('U'))
            BEGIN
                CREATE TABLE SentimentResults (
                    SentimentID INT IDENTITY(1,1) PRIMARY KEY,
                    DatasetID INT NOT NULL FOREIGN KEY REFERENCES SocialDatasets(DatasetID) ON DELETE CASCADE,
                    PositiveCount INT DEFAULT 0,
                    NegativeCount INT DEFAULT 0,
                    NeutralCount INT DEFAULT 0,
                    PositiveRatio FLOAT DEFAULT 0.0,
                    NegativeRatio FLOAT DEFAULT 0.0,
                    NeutralRatio FLOAT DEFAULT 0.0,
                    SummaryText NVARCHAR(MAX) NULL,
                    AnalyzedAt DATETIME DEFAULT GETDATE(),
                    CONSTRAINT UQ_SentimentResults_DatasetID UNIQUE (DatasetID)
                );
            END
        """)
        conn.commit()

        # Ràng buộc UNIQUE cho SentimentResults (nếu bảng đã có từ trước chưa có ràng buộc)
        cursor.execute("""
            IF NOT EXISTS (
                SELECT * FROM sys.key_constraints 
                WHERE object_id = OBJECT_ID('UQ_SentimentResults_DatasetID')
            ) AND NOT EXISTS (
                SELECT * FROM sys.indexes 
                WHERE name = 'UQ_SentimentResults_DatasetID' AND object_id = OBJECT_ID('SentimentResults')
            ) AND EXISTS (
                SELECT * FROM sys.objects WHERE object_id = OBJECT_ID('SentimentResults') AND type in ('U')
            )
            BEGIN
                IF NOT EXISTS (
                    SELECT DatasetID FROM SentimentResults GROUP BY DatasetID HAVING COUNT(*) > 1
                )
                BEGIN
                    ALTER TABLE SentimentResults ADD CONSTRAINT UQ_SentimentResults_DatasetID UNIQUE (DatasetID);
                END
            END
        """)
        conn.commit()

        # 5.5 Bảng TopicResults (Thống kê Chủ đề Giáo dục theo Dataset)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID('TopicResults') AND type in ('U'))
            BEGIN
                CREATE TABLE TopicResults (
                    TopicID INT IDENTITY(1,1) PRIMARY KEY,
                    DatasetID INT NOT NULL FOREIGN KEY REFERENCES SocialDatasets(DatasetID) ON DELETE CASCADE,
                    TopicName NVARCHAR(100) NOT NULL,
                    PostCount INT DEFAULT 0,
                    CommentCount INT DEFAULT 0,
                    PositiveCount INT DEFAULT 0,
                    NegativeCount INT DEFAULT 0,
                    NeutralCount INT DEFAULT 0,
                    TopKeywords NVARCHAR(MAX) NULL,
                    RiskLevel NVARCHAR(20) DEFAULT N'Low',
                    AnalyzedAt DATETIME DEFAULT GETDATE(),
                    CONSTRAINT UQ_TopicResults_Dataset_Topic UNIQUE (DatasetID, TopicName)
                );
            END
        """)
        conn.commit()

        # Ràng buộc UNIQUE cho TopicResults (nếu bảng đã có từ trước chưa có ràng buộc)
        cursor.execute("""
            IF NOT EXISTS (
                SELECT * FROM sys.key_constraints 
                WHERE object_id = OBJECT_ID('UQ_TopicResults_Dataset_Topic')
            ) AND NOT EXISTS (
                SELECT * FROM sys.indexes 
                WHERE name = 'UQ_TopicResults_Dataset_Topic' AND object_id = OBJECT_ID('TopicResults')
            ) AND EXISTS (
                SELECT * FROM sys.objects WHERE object_id = OBJECT_ID('TopicResults') AND type in ('U')
            )
            BEGIN
                IF NOT EXISTS (
                    SELECT DatasetID, TopicName FROM TopicResults GROUP BY DatasetID, TopicName HAVING COUNT(*) > 1
                )
                BEGIN
                    ALTER TABLE TopicResults ADD CONSTRAINT UQ_TopicResults_Dataset_Topic UNIQUE (DatasetID, TopicName);
                END
            END
        """)
        conn.commit()

        # 5.6 Bổ sung cột DatasetID (nullable) cho ChatSessions và Reports
        cursor.execute("""
            IF NOT EXISTS (
                SELECT * FROM sys.columns 
                WHERE object_id = OBJECT_ID('ChatSessions') AND name = 'DatasetID'
            )
            BEGIN
                ALTER TABLE ChatSessions ADD DatasetID INT NULL FOREIGN KEY REFERENCES SocialDatasets(DatasetID);
            END
        """)
        conn.commit()

        cursor.execute("""
            IF NOT EXISTS (
                SELECT * FROM sys.columns 
                WHERE object_id = OBJECT_ID('Reports') AND name = 'DatasetID'
            )
            BEGIN
                ALTER TABLE Reports ADD DatasetID INT NULL FOREIGN KEY REFERENCES SocialDatasets(DatasetID);
            END
        """)
        conn.commit()

        # 5.7 Bảng SocialTrendResults (Thống kê xu hướng theo thời gian và rủi ro)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID('SocialTrendResults') AND type in ('U'))
            BEGIN
                CREATE TABLE SocialTrendResults (
                    TrendID INT IDENTITY(1,1) PRIMARY KEY,
                    DatasetID INT NOT NULL FOREIGN KEY REFERENCES SocialDatasets(DatasetID) ON DELETE CASCADE,
                    TimeGranularity NVARCHAR(20) DEFAULT N'Day',
                    TimeStatsJSON NVARCHAR(MAX) NULL,
                    TopTopicsJSON NVARCHAR(MAX) NULL,
                    RiskSignalsJSON NVARCHAR(MAX) NULL,
                    AnalyzedAt DATETIME DEFAULT GETDATE(),
                    CONSTRAINT UQ_SocialTrendResults_DatasetID UNIQUE (DatasetID)
                );
            END
        """)
        conn.commit()

        # 5.8 Bảng SocialRecommendations (Khuyến nghị hành động từ AI)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID('SocialRecommendations') AND type in ('U'))
            BEGIN
                CREATE TABLE SocialRecommendations (
                    RecommendationID INT IDENTITY(1,1) PRIMARY KEY,
                    DatasetID INT NOT NULL FOREIGN KEY REFERENCES SocialDatasets(DatasetID) ON DELETE CASCADE,
                    Title NVARCHAR(255) NOT NULL,
                    Observation NVARCHAR(MAX) NULL,
                    Evidence NVARCHAR(MAX) NULL,
                    Priority NVARCHAR(20) DEFAULT N'Medium',
                    PossibleImpact NVARCHAR(MAX) NULL,
                    RecommendedActions NVARCHAR(MAX) NULL,
                    TargetDepartment NVARCHAR(100) NULL,
                    Timeframe NVARCHAR(100) NULL,
                    Confidence NVARCHAR(20) DEFAULT N'Medium',
                    GeneratedAt DATETIME DEFAULT GETDATE()
                );
            END
        """)
        conn.commit()

        # 5.9 Bổ sung các cột Điều phối Hành động (Closed-Loop Action Dispatch)
        cursor.execute('''
            IF COL_LENGTH('dbo.SocialRecommendations', 'TicketCode') IS NULL
                ALTER TABLE dbo.SocialRecommendations ADD TicketCode NVARCHAR(50) NULL;
            IF COL_LENGTH('dbo.SocialRecommendations', 'DispatchedAt') IS NULL
                ALTER TABLE dbo.SocialRecommendations ADD DispatchedAt DATETIME NULL;
            IF COL_LENGTH('dbo.SocialRecommendations', 'DispatchedTo') IS NULL
                ALTER TABLE dbo.SocialRecommendations ADD DispatchedTo NVARCHAR(150) NULL;
            IF COL_LENGTH('dbo.SocialRecommendations', 'DispatchNotes') IS NULL
                ALTER TABLE dbo.SocialRecommendations ADD DispatchNotes NVARCHAR(500) NULL;
        ''')
        conn.commit()

        # 6. GIAI ĐOẠN 2: CÁC BẢNG NỀN TẢNG PHỤC VỤ ĐIỀU PHỐI AI AGENT ĐA PHÒNG BAN
        # 6.1 Bảng Departments (Danh mục phòng ban)
        cursor.execute("""
            IF OBJECT_ID(N'dbo.Departments', N'U') IS NULL
            BEGIN
                CREATE TABLE dbo.Departments (
                    DepartmentID INT IDENTITY(1,1) PRIMARY KEY,
                    DepartmentCode NVARCHAR(50) NOT NULL,
                    DepartmentName NVARCHAR(150) NOT NULL,
                    Description NVARCHAR(500) NULL,
                    IsActive BIT NOT NULL CONSTRAINT DF_Departments_IsActive DEFAULT 1,
                    CreatedAt DATETIME NOT NULL CONSTRAINT DF_Departments_CreatedAt DEFAULT GETDATE(),
                    CONSTRAINT UQ_Departments_DepartmentCode UNIQUE (DepartmentCode)
                );
            END
        """)
        conn.commit()

        # Seed dữ liệu mặc định 5 phòng ban nếu chưa có
        cursor.execute("""
            IF NOT EXISTS (SELECT 1 FROM dbo.Departments WHERE DepartmentCode = N'TS')
                INSERT INTO dbo.Departments (DepartmentCode, DepartmentName, Description) VALUES (N'TS', N'Tuyển sinh', N'Phòng Tuyển sinh và Truyền thông tư vấn hướng nghiệp');
            IF NOT EXISTS (SELECT 1 FROM dbo.Departments WHERE DepartmentCode = N'TV')
                INSERT INTO dbo.Departments (DepartmentCode, DepartmentName, Description) VALUES (N'TV', N'Tài vụ', N'Phòng Tài vụ - Kế toán, quản lý học phí và các khoản thu chi');
            IF NOT EXISTS (SELECT 1 FROM dbo.Departments WHERE DepartmentCode = N'DT')
                INSERT INTO dbo.Departments (DepartmentCode, DepartmentName, Description) VALUES (N'DT', N'Đào tạo', N'Phòng Quản lý Đào tạo, quản lý chương trình, môn học và điểm số');
            IF NOT EXISTS (SELECT 1 FROM dbo.Departments WHERE DepartmentCode = N'CTSV')
                INSERT INTO dbo.Departments (DepartmentCode, DepartmentName, Description) VALUES (N'CTSV', N'Công tác sinh viên', N'Phòng Công tác Sinh viên, quản lý rèn luyện, học bổng và chế độ chính sách');
            IF NOT EXISTS (SELECT 1 FROM dbo.Departments WHERE DepartmentCode = N'MKT')
                INSERT INTO dbo.Departments (DepartmentCode, DepartmentName, Description) VALUES (N'MKT', N'Marketing', N'Phòng Marketing và Quản trị truyền thông mạng xã hội');
        """)
        conn.commit()

        # 6.2 Bảng UserDepartmentRoles (Phân quyền người dùng theo phòng ban)
        cursor.execute("""
            IF OBJECT_ID(N'dbo.UserDepartmentRoles', N'U') IS NULL
            BEGIN
                CREATE TABLE dbo.UserDepartmentRoles (
                    UserDeptRoleID INT IDENTITY(1,1) PRIMARY KEY,
                    UserID INT NOT NULL,
                    DepartmentID INT NOT NULL,
                    RoleName NVARCHAR(50) NOT NULL,
                    AssignedAt DATETIME NOT NULL CONSTRAINT DF_UserDeptRoles_AssignedAt DEFAULT GETDATE(),
                    IsActive BIT NOT NULL CONSTRAINT DF_UserDeptRoles_IsActive DEFAULT 1,
                    CONSTRAINT FK_UserDeptRoles_Users FOREIGN KEY (UserID) REFERENCES dbo.Users(UserID) ON DELETE CASCADE,
                    CONSTRAINT FK_UserDeptRoles_Departments FOREIGN KEY (DepartmentID) REFERENCES dbo.Departments(DepartmentID) ON DELETE CASCADE,
                    CONSTRAINT UQ_UserDepartmentRoles_User_Dept_Role UNIQUE (UserID, DepartmentID, RoleName)
                );
            END
        """)
        conn.commit()

        # 6.3 Bảng IngestionJobs (Quản lý phiên tiếp nhận và xử lý file)
        cursor.execute("""
            IF OBJECT_ID(N'dbo.IngestionJobs', N'U') IS NULL
            BEGIN
                CREATE TABLE dbo.IngestionJobs (
                    JobID INT IDENTITY(1,1) PRIMARY KEY,
                    UserID INT NOT NULL,
                    DepartmentID INT NULL,
                    FileName NVARCHAR(255) NOT NULL,
                    FilePath NVARCHAR(500) NULL,
                    FileSize BIGINT NOT NULL CONSTRAINT DF_IngestionJobs_FileSize DEFAULT 0,
                    FileHash NVARCHAR(64) NULL,
                    FileExtension NVARCHAR(20) NULL,
                    SourceChannel NVARCHAR(50) NOT NULL CONSTRAINT DF_IngestionJobs_SourceChannel DEFAULT N'ManualUpload',
                    Status NVARCHAR(50) NOT NULL CONSTRAINT DF_IngestionJobs_Status DEFAULT N'Received',
                    DetectedDataType NVARCHAR(100) NULL,
                    ConfidenceScore FLOAT NULL,
                    TotalRecords INT NOT NULL CONSTRAINT DF_IngestionJobs_TotalRecords DEFAULT 0,
                    ValidRecords INT NOT NULL CONSTRAINT DF_IngestionJobs_ValidRecords DEFAULT 0,
                    ExceptionRecords INT NOT NULL CONSTRAINT DF_IngestionJobs_ExceptionRecords DEFAULT 0,
                    ErrorMessage NVARCHAR(MAX) NULL,
                    CreatedAt DATETIME NOT NULL CONSTRAINT DF_IngestionJobs_CreatedAt DEFAULT GETDATE(),
                    CompletedAt DATETIME NULL,
                    CONSTRAINT FK_IngestionJobs_Users FOREIGN KEY (UserID) REFERENCES dbo.Users(UserID) ON DELETE NO ACTION,
                    CONSTRAINT FK_IngestionJobs_Departments FOREIGN KEY (DepartmentID) REFERENCES dbo.Departments(DepartmentID) ON DELETE SET NULL
                );
            END
        """)
        conn.commit()

        # Indexes cho IngestionJobs
        cursor.execute("""
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_IngestionJobs_UserID' AND object_id = OBJECT_ID(N'dbo.IngestionJobs'))
                CREATE INDEX IX_IngestionJobs_UserID ON dbo.IngestionJobs(UserID);
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_IngestionJobs_Status' AND object_id = OBJECT_ID(N'dbo.IngestionJobs'))
                CREATE INDEX IX_IngestionJobs_Status ON dbo.IngestionJobs(Status);
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_IngestionJobs_DepartmentID' AND object_id = OBJECT_ID(N'dbo.IngestionJobs'))
                CREATE INDEX IX_IngestionJobs_DepartmentID ON dbo.IngestionJobs(DepartmentID);
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_IngestionJobs_FileHash' AND object_id = OBJECT_ID(N'dbo.IngestionJobs'))
                CREATE INDEX IX_IngestionJobs_FileHash ON dbo.IngestionJobs(FileHash);
        """)
        conn.commit()

        # Cột ClassificationDetails cho IngestionJobs (Giai đoạn 3)
        cursor.execute("""
            IF COL_LENGTH(N'dbo.IngestionJobs', N'ClassificationDetails') IS NULL
            BEGIN
                ALTER TABLE dbo.IngestionJobs ADD ClassificationDetails NVARCHAR(MAX) NULL;
            END
        """)
        conn.commit()

        # 6.4 Bảng SchemaMappings (Cấu hình ánh xạ cột nguồn sang trường đích)
        cursor.execute("""
            IF OBJECT_ID(N'dbo.SchemaMappings', N'U') IS NULL
            BEGIN
                CREATE TABLE dbo.SchemaMappings (
                    MappingID INT IDENTITY(1,1) PRIMARY KEY,
                    DepartmentID INT NOT NULL,
                    DataTypeName NVARCHAR(100) NOT NULL,
                    MappingName NVARCHAR(150) NOT NULL,
                    Version INT NOT NULL CONSTRAINT DF_SchemaMappings_Version DEFAULT 1,
                    SourceColumnsJSON NVARCHAR(MAX) NOT NULL,
                    TargetFieldsJSON NVARCHAR(MAX) NOT NULL,
                    TransformationRulesJSON NVARCHAR(MAX) NULL,
                    IsApproved BIT NOT NULL CONSTRAINT DF_SchemaMappings_IsApproved DEFAULT 0,
                    IsActive BIT NOT NULL CONSTRAINT DF_SchemaMappings_IsActive DEFAULT 1,
                    CreatedBy INT NULL,
                    CreatedAt DATETIME NOT NULL CONSTRAINT DF_SchemaMappings_CreatedAt DEFAULT GETDATE(),
                    UpdatedAt DATETIME NOT NULL CONSTRAINT DF_SchemaMappings_UpdatedAt DEFAULT GETDATE(),
                    CONSTRAINT FK_SchemaMappings_Departments FOREIGN KEY (DepartmentID) REFERENCES dbo.Departments(DepartmentID) ON DELETE NO ACTION,
                    CONSTRAINT FK_SchemaMappings_Users FOREIGN KEY (CreatedBy) REFERENCES dbo.Users(UserID) ON DELETE SET NULL,
                    CONSTRAINT UQ_SchemaMappings_Dept_DataType_Version UNIQUE (DepartmentID, DataTypeName, Version)
                );
            END
        """)
        conn.commit()

        cursor.execute("""
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_SchemaMappings_Dept_DataType' AND object_id = OBJECT_ID(N'dbo.SchemaMappings'))
                CREATE INDEX IX_SchemaMappings_Dept_DataType ON dbo.SchemaMappings(DepartmentID, DataTypeName, IsActive, IsApproved);
        """)
        conn.commit()

        # 6.5 Bảng DepartmentTasks (Nhiệm vụ phân công cho phòng ban)
        cursor.execute("""
            IF OBJECT_ID(N'dbo.DepartmentTasks', N'U') IS NULL
            BEGIN
                CREATE TABLE dbo.DepartmentTasks (
                    TaskID INT IDENTITY(1,1) PRIMARY KEY,
                    DepartmentID INT NOT NULL,
                    JobID INT NULL,
                    AssignedTo INT NULL,
                    TaskTitle NVARCHAR(255) NOT NULL,
                    TaskDescription NVARCHAR(MAX) NULL,
                    TaskType NVARCHAR(50) NOT NULL CONSTRAINT DF_DepartmentTasks_TaskType DEFAULT N'DataCorrection',
                    Priority NVARCHAR(20) NOT NULL CONSTRAINT DF_DepartmentTasks_Priority DEFAULT N'Medium',
                    Status NVARCHAR(50) NOT NULL CONSTRAINT DF_DepartmentTasks_Status DEFAULT N'Pending',
                    DueDate DATETIME NULL,
                    CreatedAt DATETIME NOT NULL CONSTRAINT DF_DepartmentTasks_CreatedAt DEFAULT GETDATE(),
                    CompletedAt DATETIME NULL,
                    CONSTRAINT FK_DepartmentTasks_Departments FOREIGN KEY (DepartmentID) REFERENCES dbo.Departments(DepartmentID) ON DELETE NO ACTION,
                    CONSTRAINT FK_DepartmentTasks_IngestionJobs FOREIGN KEY (JobID) REFERENCES dbo.IngestionJobs(JobID) ON DELETE SET NULL,
                    CONSTRAINT FK_DepartmentTasks_Users FOREIGN KEY (AssignedTo) REFERENCES dbo.Users(UserID) ON DELETE SET NULL
                );
            END
        """)
        conn.commit()

        cursor.execute("""
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_DepartmentTasks_Dept_Status' AND object_id = OBJECT_ID(N'dbo.DepartmentTasks'))
                CREATE INDEX IX_DepartmentTasks_Dept_Status ON dbo.DepartmentTasks(DepartmentID, Status);
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_DepartmentTasks_AssignedTo' AND object_id = OBJECT_ID(N'dbo.DepartmentTasks'))
                CREATE INDEX IX_DepartmentTasks_AssignedTo ON dbo.DepartmentTasks(AssignedTo);
        """)
        conn.commit()

        # 6.6 Bảng ExceptionRecords (Lưu bản ghi lỗi & ngoại lệ, bảo toàn dữ liệu gốc)
        cursor.execute("""
            IF OBJECT_ID(N'dbo.ExceptionRecords', N'U') IS NULL
            BEGIN
                CREATE TABLE dbo.ExceptionRecords (
                    ExceptionID INT IDENTITY(1,1) PRIMARY KEY,
                    JobID INT NOT NULL,
                    RowIndex INT NOT NULL,
                    RawDataJSON NVARCHAR(MAX) NOT NULL,
                    ErrorField NVARCHAR(100) NULL,
                    ErrorType NVARCHAR(50) NOT NULL,
                    ErrorMessage NVARCHAR(500) NOT NULL,
                    ResolutionStatus NVARCHAR(50) NOT NULL CONSTRAINT DF_ExceptionRecords_ResolutionStatus DEFAULT N'Unresolved',
                    CorrectedDataJSON NVARCHAR(MAX) NULL,
                    ResolvedBy INT NULL,
                    ResolvedAt DATETIME NULL,
                    CreatedAt DATETIME NOT NULL CONSTRAINT DF_ExceptionRecords_CreatedAt DEFAULT GETDATE(),
                    CONSTRAINT FK_ExceptionRecords_IngestionJobs FOREIGN KEY (JobID) REFERENCES dbo.IngestionJobs(JobID) ON DELETE CASCADE,
                    CONSTRAINT FK_ExceptionRecords_Users FOREIGN KEY (ResolvedBy) REFERENCES dbo.Users(UserID) ON DELETE SET NULL
                );
            END
        """)
        conn.commit()

        cursor.execute("""
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_ExceptionRecords_JobID' AND object_id = OBJECT_ID(N'dbo.ExceptionRecords'))
                CREATE INDEX IX_ExceptionRecords_JobID ON dbo.ExceptionRecords(JobID, ResolutionStatus);
        """)
        conn.commit()

        # 6.7 Bảng ApprovalRequests (Quản lý các hành động cần phê duyệt, không xóa dây chuyền)
        cursor.execute("""
            IF OBJECT_ID(N'dbo.ApprovalRequests', N'U') IS NULL
            BEGIN
                CREATE TABLE dbo.ApprovalRequests (
                    ApprovalID INT IDENTITY(1,1) PRIMARY KEY,
                    JobID INT NULL,
                    DepartmentID INT NOT NULL,
                    ActionType NVARCHAR(100) NOT NULL,
                    ActionDetailsJSON NVARCHAR(MAX) NOT NULL,
                    RequestedBy INT NOT NULL,
                    ApprovedBy INT NULL,
                    Reason NVARCHAR(500) NULL,
                    Status NVARCHAR(50) NOT NULL CONSTRAINT DF_ApprovalRequests_Status DEFAULT N'Pending',
                    Comments NVARCHAR(MAX) NULL,
                    RequestedAt DATETIME NOT NULL CONSTRAINT DF_ApprovalRequests_RequestedAt DEFAULT GETDATE(),
                    DecidedAt DATETIME NULL,
                    CONSTRAINT FK_ApprovalRequests_IngestionJobs FOREIGN KEY (JobID) REFERENCES dbo.IngestionJobs(JobID) ON DELETE SET NULL,
                    CONSTRAINT FK_ApprovalRequests_Departments FOREIGN KEY (DepartmentID) REFERENCES dbo.Departments(DepartmentID) ON DELETE NO ACTION,
                    CONSTRAINT FK_ApprovalRequests_RequestedBy FOREIGN KEY (RequestedBy) REFERENCES dbo.Users(UserID) ON DELETE NO ACTION,
                    CONSTRAINT FK_ApprovalRequests_ApprovedBy FOREIGN KEY (ApprovedBy) REFERENCES dbo.Users(UserID) ON DELETE NO ACTION
                );
            END
        """)
        conn.commit()

        cursor.execute("""
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_ApprovalRequests_Dept_Status' AND object_id = OBJECT_ID(N'dbo.ApprovalRequests'))
                CREATE INDEX IX_ApprovalRequests_Dept_Status ON dbo.ApprovalRequests(DepartmentID, Status);
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_ApprovalRequests_RequestedBy' AND object_id = OBJECT_ID(N'dbo.ApprovalRequests'))
                CREATE INDEX IX_ApprovalRequests_RequestedBy ON dbo.ApprovalRequests(RequestedBy);
        """)
        conn.commit()

        # 6.8 Bảng AuditLogs (Nhật ký kiểm toán hệ thống, không xóa dây chuyền, không lưu secret)
        cursor.execute("""
            IF OBJECT_ID(N'dbo.AuditLogs', N'U') IS NULL
            BEGIN
                CREATE TABLE dbo.AuditLogs (
                    AuditID INT IDENTITY(1,1) PRIMARY KEY,
                    ActorID INT NULL,
                    ActorType NVARCHAR(50) NOT NULL CONSTRAINT DF_AuditLogs_ActorType DEFAULT N'User',
                    DepartmentID INT NULL,
                    ActionName NVARCHAR(100) NOT NULL,
                    TargetEntity NVARCHAR(100) NULL,
                    TargetID NVARCHAR(100) NULL,
                    DetailsJSON NVARCHAR(MAX) NULL,
                    IPAddress NVARCHAR(50) NULL,
                    Status NVARCHAR(20) NOT NULL CONSTRAINT DF_AuditLogs_Status DEFAULT N'Success',
                    ExecutionTimeMs INT NULL,
                    Timestamp DATETIME NOT NULL CONSTRAINT DF_AuditLogs_Timestamp DEFAULT GETDATE(),
                    CONSTRAINT FK_AuditLogs_Users FOREIGN KEY (ActorID) REFERENCES dbo.Users(UserID) ON DELETE SET NULL,
                    CONSTRAINT FK_AuditLogs_Departments FOREIGN KEY (DepartmentID) REFERENCES dbo.Departments(DepartmentID) ON DELETE SET NULL
                );
            END
        """)
        conn.commit()

        cursor.execute("""
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_AuditLogs_Timestamp' AND object_id = OBJECT_ID(N'dbo.AuditLogs'))
                CREATE INDEX IX_AuditLogs_Timestamp ON dbo.AuditLogs(Timestamp DESC);
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_AuditLogs_ActionName' AND object_id = OBJECT_ID(N'dbo.AuditLogs'))
                CREATE INDEX IX_AuditLogs_ActionName ON dbo.AuditLogs(ActionName);
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_AuditLogs_DepartmentID' AND object_id = OBJECT_ID(N'dbo.AuditLogs'))
                CREATE INDEX IX_AuditLogs_DepartmentID ON dbo.AuditLogs(DepartmentID);
        """)
        conn.commit()

        # 6.9 Bảng ConnectorConfigs (Cấu hình tích hợp hệ thống ngoài, không lưu mật khẩu thuần)
        cursor.execute("""
            IF OBJECT_ID(N'dbo.ConnectorConfigs', N'U') IS NULL
            BEGIN
                CREATE TABLE dbo.ConnectorConfigs (
                    ConnectorID INT IDENTITY(1,1) PRIMARY KEY,
                    ConnectorCode NVARCHAR(50) NOT NULL,
                    ConnectorName NVARCHAR(150) NOT NULL,
                    ConnectorType NVARCHAR(50) NOT NULL,
                    DepartmentID INT NULL,
                    TargetSystem NVARCHAR(100) NOT NULL,
                    BaseURL NVARCHAR(500) NULL,
                    AuthType NVARCHAR(50) NOT NULL CONSTRAINT DF_ConnectorConfigs_AuthType DEFAULT N'BearerToken',
                    SecretReferenceKey NVARCHAR(100) NULL,
                    HeadersJSON NVARCHAR(MAX) NULL,
                    IsEnabled BIT NOT NULL CONSTRAINT DF_ConnectorConfigs_IsEnabled DEFAULT 0,
                    TimeoutSeconds INT NOT NULL CONSTRAINT DF_ConnectorConfigs_TimeoutSeconds DEFAULT 30,
                    MaxRetries INT NOT NULL CONSTRAINT DF_ConnectorConfigs_MaxRetries DEFAULT 3,
                    CreatedAt DATETIME NOT NULL CONSTRAINT DF_ConnectorConfigs_CreatedAt DEFAULT GETDATE(),
                    UpdatedAt DATETIME NOT NULL CONSTRAINT DF_ConnectorConfigs_UpdatedAt DEFAULT GETDATE(),
                    CONSTRAINT UQ_ConnectorConfigs_ConnectorCode UNIQUE (ConnectorCode),
                    CONSTRAINT FK_ConnectorConfigs_Departments FOREIGN KEY (DepartmentID) REFERENCES dbo.Departments(DepartmentID) ON DELETE SET NULL
                );
            END
        """)
        conn.commit()

        # 6.10 Bảng ExternalSyncLogs (Nhật ký đồng bộ ngoài, chống gửi trùng bằng IdempotencyKey)
        cursor.execute("""
            IF OBJECT_ID(N'dbo.ExternalSyncLogs', N'U') IS NULL
            BEGIN
                CREATE TABLE dbo.ExternalSyncLogs (
                    SyncLogID INT IDENTITY(1,1) PRIMARY KEY,
                    ConnectorID INT NOT NULL,
                    JobID INT NULL,
                    IdempotencyKey NVARCHAR(128) NOT NULL,
                    TargetSystem NVARCHAR(100) NOT NULL,
                    ActionName NVARCHAR(100) NOT NULL,
                    PayloadHash NVARCHAR(64) NULL,
                    HTTPStatus INT NULL,
                    Status NVARCHAR(50) NOT NULL,
                    RetryCount INT NOT NULL CONSTRAINT DF_ExternalSyncLogs_RetryCount DEFAULT 0,
                    ErrorMessage NVARCHAR(MAX) NULL,
                    ExecutionTimeMs INT NULL,
                    SyncedAt DATETIME NOT NULL CONSTRAINT DF_ExternalSyncLogs_SyncedAt DEFAULT GETDATE(),
                    CONSTRAINT FK_ExternalSyncLogs_ConnectorConfigs FOREIGN KEY (ConnectorID) REFERENCES dbo.ConnectorConfigs(ConnectorID) ON DELETE NO ACTION,
                    CONSTRAINT FK_ExternalSyncLogs_IngestionJobs FOREIGN KEY (JobID) REFERENCES dbo.IngestionJobs(JobID) ON DELETE SET NULL
                );
            END
        """)
        conn.commit()

        cursor.execute("""
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_ExternalSyncLogs_IdempotencyKey' AND object_id = OBJECT_ID(N'dbo.ExternalSyncLogs'))
                CREATE INDEX IX_ExternalSyncLogs_IdempotencyKey ON dbo.ExternalSyncLogs(IdempotencyKey);
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_ExternalSyncLogs_SyncedAt' AND object_id = OBJECT_ID(N'dbo.ExternalSyncLogs'))
                CREATE INDEX IX_ExternalSyncLogs_SyncedAt ON dbo.ExternalSyncLogs(SyncedAt DESC);
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_ExternalSyncLogs_ConnectorID' AND object_id = OBJECT_ID(N'dbo.ExternalSyncLogs'))
                CREATE INDEX IX_ExternalSyncLogs_ConnectorID ON dbo.ExternalSyncLogs(ConnectorID);
        """)
        conn.commit()

        # 7. GIAI ĐOẠN 5: CÁC BẢNG DỮ LIỆU NGHIỆP VỤ NỘI BỘ (INTERNAL BUSINESS TABLES)
        # 7.1 Tuyển sinh — Admissions_Leads
        cursor.execute("""
            IF OBJECT_ID(N'dbo.Admissions_Leads', N'U') IS NULL
            BEGIN
                CREATE TABLE dbo.Admissions_Leads (
                    LeadID INT IDENTITY(1,1) PRIMARY KEY,
                    FullName NVARCHAR(150) NOT NULL,
                    Phone NVARCHAR(50) NULL,
                    Email NVARCHAR(150) NULL,
                    HighSchool NVARCHAR(255) NULL,
                    Province NVARCHAR(100) NULL,
                    InterestedMajor NVARCHAR(150) NULL,
                    GPA_Score FLOAT NULL,
                    Source NVARCHAR(100) NULL,
                    SourceJobID INT NULL,
                    SourceRowIndex INT NULL,
                    RecordFingerprint NVARCHAR(64) NULL,
                    CreatedAt DATETIME NOT NULL CONSTRAINT DF_AdmissionsLeads_CreatedAt DEFAULT GETDATE(),
                    CONSTRAINT FK_AdmissionsLeads_IngestionJobs FOREIGN KEY (SourceJobID) REFERENCES dbo.IngestionJobs(JobID) ON DELETE SET NULL
                );
            END
        """)
        conn.commit()

        cursor.execute("""
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'UQ_AdmissionsLeads_Job_Row' AND object_id = OBJECT_ID(N'dbo.Admissions_Leads'))
            BEGIN
                CREATE UNIQUE NONCLUSTERED INDEX UQ_AdmissionsLeads_Job_Row 
                ON dbo.Admissions_Leads(SourceJobID, SourceRowIndex) 
                WHERE SourceJobID IS NOT NULL AND SourceRowIndex IS NOT NULL;
            END
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_AdmissionsLeads_Phone' AND object_id = OBJECT_ID(N'dbo.Admissions_Leads'))
                CREATE INDEX IX_AdmissionsLeads_Phone ON dbo.Admissions_Leads(Phone);
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_AdmissionsLeads_Email' AND object_id = OBJECT_ID(N'dbo.Admissions_Leads'))
                CREATE INDEX IX_AdmissionsLeads_Email ON dbo.Admissions_Leads(Email);
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_AdmissionsLeads_Job' AND object_id = OBJECT_ID(N'dbo.Admissions_Leads'))
                CREATE INDEX IX_AdmissionsLeads_Job ON dbo.Admissions_Leads(SourceJobID);
        """)
        conn.commit()

        # 7.2 Tài vụ — Finance_Transactions
        cursor.execute("""
            IF OBJECT_ID(N'dbo.Finance_Transactions', N'U') IS NULL
            BEGIN
                CREATE TABLE dbo.Finance_Transactions (
                    TransactionID INT IDENTITY(1,1) PRIMARY KEY,
                    StudentID NVARCHAR(50) NULL,
                    Amount DECIMAL(18,2) NOT NULL,
                    TransactionDate DATETIME NOT NULL,
                    BankReferenceCode NVARCHAR(100) NULL,
                    TransferContent NVARCHAR(500) NULL,
                    Semester NVARCHAR(50) NULL,
                    ReconciliationStatus NVARCHAR(50) NOT NULL CONSTRAINT DF_FinanceTransactions_ReconciliationStatus DEFAULT N'Unreconciled',
                    SourceJobID INT NULL,
                    SourceRowIndex INT NULL,
                    RecordFingerprint NVARCHAR(64) NULL,
                    CreatedAt DATETIME NOT NULL CONSTRAINT DF_FinanceTransactions_CreatedAt DEFAULT GETDATE(),
                    CONSTRAINT FK_FinanceTransactions_IngestionJobs FOREIGN KEY (SourceJobID) REFERENCES dbo.IngestionJobs(JobID) ON DELETE SET NULL
                );
            END
        """)
        conn.commit()

        cursor.execute("""
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'UQ_FinanceTransactions_Job_Row' AND object_id = OBJECT_ID(N'dbo.Finance_Transactions'))
            BEGIN
                CREATE UNIQUE NONCLUSTERED INDEX UQ_FinanceTransactions_Job_Row 
                ON dbo.Finance_Transactions(SourceJobID, SourceRowIndex) 
                WHERE SourceJobID IS NOT NULL AND SourceRowIndex IS NOT NULL;
            END
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_FinanceTransactions_StudentID' AND object_id = OBJECT_ID(N'dbo.Finance_Transactions'))
                CREATE INDEX IX_FinanceTransactions_StudentID ON dbo.Finance_Transactions(StudentID);
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_FinanceTransactions_BankRef' AND object_id = OBJECT_ID(N'dbo.Finance_Transactions'))
                CREATE INDEX IX_FinanceTransactions_BankRef ON dbo.Finance_Transactions(BankReferenceCode);
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_FinanceTransactions_Job' AND object_id = OBJECT_ID(N'dbo.Finance_Transactions'))
                CREATE INDEX IX_FinanceTransactions_Job ON dbo.Finance_Transactions(SourceJobID);
        """)
        conn.commit()

        # 7.3 Đào tạo — Academic_GradeProposals
        cursor.execute("""
            IF OBJECT_ID(N'dbo.Academic_GradeProposals', N'U') IS NULL
            BEGIN
                CREATE TABLE dbo.Academic_GradeProposals (
                    ProposalID INT IDENTITY(1,1) PRIMARY KEY,
                    StudentID NVARCHAR(50) NOT NULL,
                    CourseCode NVARCHAR(50) NOT NULL,
                    ClassSection NVARCHAR(50) NULL,
                    AttendanceScore FLOAT NULL,
                    MidtermScore FLOAT NULL,
                    FinalScore FLOAT NULL,
                    TotalScore FLOAT NULL,
                    LetterGrade NVARCHAR(10) NULL,
                    Semester NVARCHAR(50) NULL,
                    ApprovalStatus NVARCHAR(50) NOT NULL CONSTRAINT DF_AcademicGradeProposals_ApprovalStatus DEFAULT N'PendingApproval',
                    ApprovalID INT NULL,
                    SourceJobID INT NULL,
                    SourceRowIndex INT NULL,
                    CreatedAt DATETIME NOT NULL CONSTRAINT DF_AcademicGradeProposals_CreatedAt DEFAULT GETDATE(),
                    CONSTRAINT FK_AcademicGradeProposals_IngestionJobs FOREIGN KEY (SourceJobID) REFERENCES dbo.IngestionJobs(JobID) ON DELETE SET NULL,
                    CONSTRAINT FK_AcademicGradeProposals_ApprovalRequests FOREIGN KEY (ApprovalID) REFERENCES dbo.ApprovalRequests(ApprovalID) ON DELETE SET NULL
                );
            END
        """)
        conn.commit()

        cursor.execute("""
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'UQ_AcademicGradeProposals_Job_Row' AND object_id = OBJECT_ID(N'dbo.Academic_GradeProposals'))
            BEGIN
                CREATE UNIQUE NONCLUSTERED INDEX UQ_AcademicGradeProposals_Job_Row 
                ON dbo.Academic_GradeProposals(SourceJobID, SourceRowIndex) 
                WHERE SourceJobID IS NOT NULL AND SourceRowIndex IS NOT NULL;
            END
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_AcademicGradeProposals_StudentID' AND object_id = OBJECT_ID(N'dbo.Academic_GradeProposals'))
                CREATE INDEX IX_AcademicGradeProposals_StudentID ON dbo.Academic_GradeProposals(StudentID, CourseCode);
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_AcademicGradeProposals_Job' AND object_id = OBJECT_ID(N'dbo.Academic_GradeProposals'))
                CREATE INDEX IX_AcademicGradeProposals_Job ON dbo.Academic_GradeProposals(SourceJobID);
        """)
        conn.commit()

        # 7.4 Công tác sinh viên — StudentAffairs_Records
        cursor.execute("""
            IF OBJECT_ID(N'dbo.StudentAffairs_Records', N'U') IS NULL
            BEGIN
                CREATE TABLE dbo.StudentAffairs_Records (
                    RecordID INT IDENTITY(1,1) PRIMARY KEY,
                    StudentID NVARCHAR(50) NOT NULL,
                    Semester NVARCHAR(50) NULL,
                    AcademicScore FLOAT NULL,
                    TrainingScore FLOAT NULL,
                    ScholarshipLevel NVARCHAR(100) NULL,
                    DisciplinaryStatus NVARCHAR(100) NULL,
                    EligibilityStatus NVARCHAR(50) NULL,
                    ReviewStatus NVARCHAR(50) NOT NULL CONSTRAINT DF_StudentAffairs_ReviewStatus DEFAULT N'PendingReview',
                    SourceJobID INT NULL,
                    SourceRowIndex INT NULL,
                    CreatedAt DATETIME NOT NULL CONSTRAINT DF_StudentAffairs_CreatedAt DEFAULT GETDATE(),
                    CONSTRAINT FK_StudentAffairs_IngestionJobs FOREIGN KEY (SourceJobID) REFERENCES dbo.IngestionJobs(JobID) ON DELETE SET NULL
                );
            END
        """)
        conn.commit()

        cursor.execute("""
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'UQ_StudentAffairs_Job_Row' AND object_id = OBJECT_ID(N'dbo.StudentAffairs_Records'))
            BEGIN
                CREATE UNIQUE NONCLUSTERED INDEX UQ_StudentAffairs_Job_Row 
                ON dbo.StudentAffairs_Records(SourceJobID, SourceRowIndex) 
                WHERE SourceJobID IS NOT NULL AND SourceRowIndex IS NOT NULL;
            END
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_StudentAffairs_StudentID' AND object_id = OBJECT_ID(N'dbo.StudentAffairs_Records'))
                CREATE INDEX IX_StudentAffairs_StudentID ON dbo.StudentAffairs_Records(StudentID, Semester);
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_StudentAffairs_Job' AND object_id = OBJECT_ID(N'dbo.StudentAffairs_Records'))
                CREATE INDEX IX_StudentAffairs_Job ON dbo.StudentAffairs_Records(SourceJobID);
        """)
        conn.commit()

        # 8. GIAI ĐOẠN 6: LIÊN KẾT INGESTIONJOBS VỚI SOCIALDATASETS VÀ EXCELFILES
        cursor.execute("""
            IF COL_LENGTH(N'dbo.IngestionJobs', N'SocialDatasetID') IS NULL
            BEGIN
                ALTER TABLE dbo.IngestionJobs ADD SocialDatasetID INT NULL CONSTRAINT FK_IngestionJobs_SocialDatasets FOREIGN KEY REFERENCES dbo.SocialDatasets(DatasetID) ON DELETE SET NULL;
            END

            IF COL_LENGTH(N'dbo.IngestionJobs', N'ExcelFileID') IS NULL
            BEGIN
                ALTER TABLE dbo.IngestionJobs ADD ExcelFileID INT NULL CONSTRAINT FK_IngestionJobs_ExcelFiles FOREIGN KEY REFERENCES dbo.ExcelFiles(FileID) ON DELETE SET NULL;
            END

            IF COL_LENGTH(N'dbo.IngestionJobs', N'ExecutionDetails') IS NULL
            BEGIN
                ALTER TABLE dbo.IngestionJobs ADD ExecutionDetails NVARCHAR(MAX) NULL;
            END
        """)
        conn.commit()

        cursor.execute("""
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_IngestionJobs_SocialDatasetID' AND object_id = OBJECT_ID(N'dbo.IngestionJobs'))
                CREATE INDEX IX_IngestionJobs_SocialDatasetID ON dbo.IngestionJobs(SocialDatasetID);

            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_IngestionJobs_ExcelFileID' AND object_id = OBJECT_ID(N'dbo.IngestionJobs'))
                CREATE INDEX IX_IngestionJobs_ExcelFileID ON dbo.IngestionJobs(ExcelFileID);
        """)
        conn.commit()

        # 9. BẢNG LIVE SOURCE CONNECTORS (KÉO DỮ LIỆU MẠNG XÃ HỘI TỰ ĐỘNG QUA LINK)
        cursor.execute("""
            IF OBJECT_ID(N'dbo.SocialSourceConnectors', N'U') IS NULL
            BEGIN
                CREATE TABLE dbo.SocialSourceConnectors (
                    ConnectorID INT IDENTITY(1,1) PRIMARY KEY,
                    UserID INT NOT NULL,
                    ConnectorName NVARCHAR(200) NOT NULL,
                    PlatformType NVARCHAR(50) NOT NULL,
                    SourceTarget NVARCHAR(1000) NOT NULL,
                    ConfigJSON NVARCHAR(MAX) NULL,
                    ScheduleIntervalMinutes INT NOT NULL CONSTRAINT DF_SocialSourceConnectors_Interval DEFAULT 0,
                    IsActive BIT NOT NULL CONSTRAINT DF_SocialSourceConnectors_IsActive DEFAULT 1,
                    LastRunAt DATETIME NULL,
                    LastStatus NVARCHAR(50) NULL,
                    LastDatasetID INT NULL,
                    LastError NVARCHAR(500) NULL,
                    CreatedAt DATETIME NOT NULL CONSTRAINT DF_SocialSourceConnectors_CreatedAt DEFAULT GETDATE(),
                    CONSTRAINT FK_SocialSourceConnectors_Users FOREIGN KEY (UserID) REFERENCES dbo.Users(UserID) ON DELETE CASCADE,
                    CONSTRAINT FK_SocialSourceConnectors_SocialDatasets FOREIGN KEY (LastDatasetID) REFERENCES dbo.SocialDatasets(DatasetID) ON DELETE SET NULL
                );
            END
        """)
        conn.commit()

        cursor.execute("""
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_SocialSourceConnectors_User_Active' AND object_id = OBJECT_ID(N'dbo.SocialSourceConnectors'))
                CREATE INDEX IX_SocialSourceConnectors_User_Active ON dbo.SocialSourceConnectors(UserID, IsActive);
        """)
        conn.commit()

        # 6.13 Bảng SocialReplyPublishes (Quản lý vòng đời xuất bản bình luận trả lời trực tiếp lên MXH)
        cursor.execute("""
            IF OBJECT_ID(N'dbo.SocialReplyPublishes', N'U') IS NULL
            BEGIN
                CREATE TABLE dbo.SocialReplyPublishes (
                    PublishID INT IDENTITY(1,1) PRIMARY KEY,
                    TaskID INT NULL,
                    CommentID INT NULL,
                    ApprovalID INT NULL,
                    Platform NVARCHAR(40) NOT NULL CONSTRAINT DF_SocialReplyPublishes_Platform DEFAULT N'Sandbox',
                    ExternalPostID NVARCHAR(150) NULL,
                    ExternalCommentID NVARCHAR(150) NULL,
                    TargetAuthor NVARCHAR(150) NULL,
                    TargetCommentText NVARCHAR(MAX) NULL,
                    TargetUrl NVARCHAR(500) NULL,
                    ReplyText NVARCHAR(MAX) NOT NULL,
                    CrisisLevel NVARCHAR(40) NULL,
                    Status NVARCHAR(40) NOT NULL CONSTRAINT DF_SocialReplyPublishes_Status DEFAULT N'PendingApproval',
                    IdempotencyKey NVARCHAR(128) NOT NULL,
                    PublishedReplyID NVARCHAR(150) NULL,
                    PublishedUrl NVARCHAR(500) NULL,
                    ErrorMessage NVARCHAR(1000) NULL,
                    CreatedBy INT NULL,
                    ApprovedBy INT NULL,
                    PublishedAt DATETIME NULL,
                    CreatedAt DATETIME NOT NULL CONSTRAINT DF_SocialReplyPublishes_CreatedAt DEFAULT GETDATE(),
                    UpdatedAt DATETIME NOT NULL CONSTRAINT DF_SocialReplyPublishes_UpdatedAt DEFAULT GETDATE(),
                    CONSTRAINT UQ_SocialReplyPublishes_IdempotencyKey UNIQUE (IdempotencyKey),
                    CONSTRAINT FK_SocialReplyPublishes_Task FOREIGN KEY (TaskID) REFERENCES dbo.DepartmentTasks(TaskID) ON DELETE SET NULL,
                    CONSTRAINT FK_SocialReplyPublishes_Comment FOREIGN KEY (CommentID) REFERENCES dbo.SocialComments(CommentID) ON DELETE SET NULL,
                    CONSTRAINT FK_SocialReplyPublishes_Approval FOREIGN KEY (ApprovalID) REFERENCES dbo.ApprovalRequests(ApprovalID) ON DELETE SET NULL
                );
            END
        """)
        conn.commit()

        cursor.execute("""
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_SocialReplyPublishes_Task_Status' AND object_id = OBJECT_ID(N'dbo.SocialReplyPublishes'))
                CREATE INDEX IX_SocialReplyPublishes_Task_Status ON dbo.SocialReplyPublishes(TaskID, Status);
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_SocialReplyPublishes_Approval' AND object_id = OBJECT_ID(N'dbo.SocialReplyPublishes'))
                CREATE INDEX IX_SocialReplyPublishes_Approval ON dbo.SocialReplyPublishes(ApprovalID);
        """)
        conn.commit()

        conn.close()
    except Exception as e:
        print(f"[DB SCHEMA] Lỗi cập nhật cấu trúc: {e}")

# --- PHẦN 1: QUẢN LÝ NGƯỜI DÙNG (USERS) ---

def _hash_password(plain_password: str) -> str:
    """Mã hóa mật khẩu bằng bcrypt (salt tự động)."""
    return bcrypt.hashpw(plain_password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')

def _verify_password(plain_password: str, hashed_password: str) -> bool:
    """So sánh mật khẩu người dùng nhập với mật khẩu đã mã hóa trong DB."""
    try:
        return bcrypt.checkpw(plain_password.encode('utf-8'), hashed_password.encode('utf-8'))
    except (ValueError, TypeError):
        # Nếu hash không hợp lệ (ví dụ: password cũ lưu plain text) → so sánh trực tiếp
        return plain_password == hashed_password

def register_user(username, password, fullname, email, avatar=None):
    """Hàm lưu người dùng mới (Hỗ trợ cả avatar từ Google)"""
    conn = get_connection()
    cursor = conn.cursor()
    # Mã hóa mật khẩu trước khi lưu vào DB (trừ tài khoản Google dùng marker 'GOOGLE')
    stored_password = password if password == 'GOOGLE' else _hash_password(password)
    query = """
        INSERT INTO Users (Username, Password, FullName, Email, Role, Avatar) 
        VALUES (?, ?, ?, ?, ?, ?)
    """
    try:
        cursor.execute(query, (username, stored_password, fullname, email, 'User', avatar))
        conn.commit()
    except Exception as e:
        print(f"Lỗi register_user: {e}")
    finally:
        conn.close()

def check_login(email, password):
    """Hàm kiểm tra đăng nhập truyền thống (hỗ trợ cả bcrypt hash và plain text cũ)"""
    conn = get_connection()
    cursor = conn.cursor()
    # Lấy user theo email trước, rồi verify password bằng bcrypt
    query = "SELECT UserID, Username, FullName, Role, Password FROM Users WHERE Email = ?"
    cursor.execute(query, (email,))
    user = cursor.fetchone()
    conn.close()
    if user and _verify_password(password, user[4]):
        # Trả về tuple KHÔNG chứa Password (giữ nguyên format cũ)
        return (user[0], user[1], user[2], user[3])
    return None

def get_user_by_email(email):
    conn = get_connection()
    cursor = conn.cursor()
    # Hùng liệt kê rõ tên cột theo thứ tự bạn muốn lấy
    # 0: UserID, 1: Username, 2: Email, 3: FullName
    query = "SELECT UserID, Username, Email, FullName FROM Users WHERE Email = ?"
    cursor.execute(query, (email,))
    user = cursor.fetchone()
    conn.close()
    return user

# --- PHẦN 2: KẾT NỐI TÀI KHOẢN GOOGLE ---

def get_user_by_google_id(google_id):
    """Lấy thông tin User thông qua liên kết GoogleID"""
    conn = get_connection()
    cursor = conn.cursor()
    # Join bảng Users và GoogleAccounts để lấy đầy đủ data
    query = """
        SELECT u.UserID, u.Username, u.FullName, u.Email, u.Role, g.AvatarURL
        FROM Users u
        JOIN GoogleAccounts g ON u.UserID = g.UserID
        WHERE g.GoogleID = ?
    """
    cursor.execute(query, (google_id,))
    user = cursor.fetchone()
    conn.close()
    return user

def update_user_password(email, new_password):
    """Cập nhật mật khẩu đã mã hóa bcrypt cho user"""
    conn = get_connection()
    cursor = conn.cursor()
    hashed = _hash_password(new_password)
    query = "UPDATE Users SET Password = ? WHERE Email = ?"
    cursor.execute(query, (hashed, email))
    conn.commit()
    conn.close()

def link_google_account(google_id, user_id, email, avatar_url):
    """Tạo liên kết giữa UserID hiện tại và tài khoản Google"""
    conn = get_connection()
    cursor = conn.cursor()
    query = "INSERT INTO GoogleAccounts (GoogleID, UserID, Email, AvatarURL) VALUES (?, ?, ?, ?)"
    try:
        cursor.execute(query, (google_id, user_id, email, avatar_url))
        conn.commit()
    except Exception as e:
        print(f"Lỗi link_google_account: {e}")
    finally:
        conn.close()

# --- PHẦN 3: QUẢN LÝ BÁO CÁO AI (REPORTS) ---

def save_report(user_id, title, query_text, ai_response, tokens=0):
    """Lưu lịch sử báo cáo mà AI đã sinh ra"""
    conn = get_connection()
    cursor = conn.cursor()
    # LƯU Ý: Bảng Reports hiện tại có cấu trúc khác (FileID thay vì UserID/Title)
    # Hàm này có vẻ là code cũ, tạm thời để lại nhưng tránh sử dụng nếu không khớp schema
    query = """
        INSERT INTO Reports (FileID, [Content], CreatedDate, Summary)
        VALUES (?, ?, GETDATE(), ?)
    """
    try:
        # Giả định query_text là file_id nếu gọi theo kiểu mới
        cursor.execute(query, (query_text, ai_response, title))
        conn.commit()
    except Exception as e:
        print(f"Lỗi save_report: {e}")
    finally:
        conn.close()

def get_user_reports(user_id):
    """Lấy danh sách các báo cáo cũ của người dùng"""
    conn = get_connection()
    cursor = conn.cursor()
    query = "SELECT * FROM Reports WHERE UserID = ? ORDER BY CreatedAt DESC"
    cursor.execute(query, (user_id,))
    reports = cursor.fetchall()
    conn.close()
    return reports

# --- PHẦN 4: CẤU HÌNH HỆ THỐNG ---

def get_all_system_configs():
    """Lấy toàn bộ cấu hình hệ thống từ DB"""
    configs = {
        "DefaultPrompt": "",
        "Temperature": 0.7,
        "MaxTokens": 8192,
        "APIKeys": ""
    }
    try:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT ConfigKey, ConfigValue FROM SystemConfigs")
        rows = cursor.fetchall()
        for row in rows:
            key = row[0]
            val = row[1]
            if key == 'Temperature':
                configs[key] = float(val) if val else 0.7
            elif key == 'MaxTokens':
                configs[key] = int(val) if val else 8192
            else:
                configs[key] = val
        conn.close()
    except Exception as e:
        print(f"Lỗi lấy cấu hình hệ thống: {e}")
    return configs

def log_token_usage(user_id, tokens_used, action_name):
    """Lưu trữ số lượng token đã sử dụng vào bảng TokenLogs."""
    if not tokens_used:
        return
    conn = get_connection()
    cursor = conn.cursor()
    query = """
        INSERT INTO TokenLogs (UserID, TokensUsed, ActionName, LogTime)
        VALUES (?, ?, ?, GETDATE())
    """
    try:
        cursor.execute(query, (user_id, tokens_used, action_name))
        conn.commit()
    except Exception as e:
        print(f"Lỗi log_token_usage: {e}")
    finally:
        conn.close()

# --- PHẦN 5: QUẢN LÝ PHẢN HỒI (FEEDBACKS) ---

def save_feedback(user_id, rating, comment, category='Chung', session_id=None):
    """Lưu phản hồi / đánh giá từ người dùng"""
    conn = get_connection()
    cursor = conn.cursor()
    query = """
        INSERT INTO Feedbacks (UserID, SessionID, Rating, Category, Comment, Status, CreatedAt, UpdatedAt)
        VALUES (?, ?, ?, ?, ?, N'Moi', GETDATE(), GETDATE())
    """
    try:
        cursor.execute(query, (user_id, session_id, rating, category, comment))
        conn.commit()
        return True, ""
    except Exception as e:
        print(f"Lỗi save_feedback: {e}")
        return False, str(e)
    finally:
        conn.close()

def get_all_feedbacks(status_filter=None, limit=100):
    """Admin: Lấy danh sách tất cả phản hồi, có thể lọc theo trạng thái"""
    conn = get_connection()
    cursor = conn.cursor()
    if status_filter:
        query = """
            SELECT f.FeedbackID, u.FullName, u.Email, f.Rating, f.Category,
                   f.Comment, f.Status, f.AdminNote, f.CreatedAt, f.SessionID
            FROM Feedbacks f
            JOIN Users u ON f.UserID = u.UserID
            WHERE f.Status = ?
            ORDER BY f.CreatedAt DESC
        """
        cursor.execute(query, (status_filter,))
    else:
        query = """
            SELECT f.FeedbackID, u.FullName, u.Email, f.Rating, f.Category,
                   f.Comment, f.Status, f.AdminNote, f.CreatedAt, f.SessionID
            FROM Feedbacks f
            JOIN Users u ON f.UserID = u.UserID
            ORDER BY f.CreatedAt DESC
        """
        cursor.execute(query)
    rows = cursor.fetchall()
    conn.close()
    return rows

def update_feedback_status(feedback_id, status, admin_note=None):
    """Admin: Cập nhật trạng thái và ghi chú xử lý cho phản hồi"""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            UPDATE Feedbacks
            SET Status = ?, AdminNote = ?, UpdatedAt = GETDATE()
            WHERE FeedbackID = ?
        """, (status, admin_note, feedback_id))
        conn.commit()
        return True
    except Exception as e:
        print(f"Lỗi update_feedback_status: {e}")
        return False
    finally:
        conn.close()

def get_feedback_stats():
    """Admin: Thống kê tổng quan phản hồi"""
    conn = get_connection()
    cursor = conn.cursor()
    stats = {"total": 0, "avg_rating": 0, "new_count": 0, "by_rating": {}, "by_category": {}}
    try:
        cursor.execute("SELECT COUNT(*), AVG(CAST(Rating AS FLOAT)), SUM(CASE WHEN Status = N'Moi' THEN 1 ELSE 0 END) FROM Feedbacks")
        row = cursor.fetchone()
        if row:
            stats["total"] = row[0] or 0
            stats["avg_rating"] = round(row[1] or 0, 1)
            stats["new_count"] = row[2] or 0
        cursor.execute("SELECT Rating, COUNT(*) FROM Feedbacks GROUP BY Rating ORDER BY Rating")
        for r in cursor.fetchall():
            stats["by_rating"][r[0]] = r[1]
        cursor.execute("SELECT Category, COUNT(*) FROM Feedbacks GROUP BY Category")
        for r in cursor.fetchall():
            stats["by_category"][r[0]] = r[1]
    except Exception as e:
        print(f"Lỗi get_feedback_stats: {e}")
    finally:
        conn.close()
    return stats

def delete_feedback(feedback_id):
    """Admin: Xóa một phản hồi"""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("DELETE FROM Feedbacks WHERE FeedbackID = ?", (feedback_id,))
        conn.commit()
        return True
    except Exception as e:
        print(f"Lỗi delete_feedback: {e}")
        return False
    finally:
        conn.close()

# --- PHẦN 6: QUẢN LÝ DỮ LIỆU MẠNG XÃ HỘI (SOCIAL DATASETS, POSTS, COMMENTS) ---

def get_social_datasets_by_user(user_id):
    """Lấy danh sách các dataset mạng xã hội của một người dùng"""
    conn = get_connection()
    cursor = conn.cursor()
    query = """
        SELECT DatasetID, DatasetName, SourceType, FilePath, FileSize, 
               TotalPosts, TotalComments, AnalysisStatus, LastAnalyzedAt, CreatedAt
        FROM SocialDatasets
        WHERE UserID = ?
        ORDER BY CreatedAt DESC
    """
    cursor.execute(query, (user_id,))
    columns = [col[0] for col in cursor.description]
    rows = cursor.fetchall()
    conn.close()
    return [dict(zip(columns, row)) for row in rows]

def get_social_dataset_by_id(dataset_id, user_id=None):
    """Lấy chi tiết thông tin một dataset theo ID"""
    conn = get_connection()
    cursor = conn.cursor()
    if user_id:
        query = """
            SELECT DatasetID, UserID, DatasetName, SourceType, FilePath, FileSize, 
                   TotalPosts, TotalComments, AnalysisStatus, LastAnalyzedAt, CreatedAt
            FROM SocialDatasets
            WHERE DatasetID = ? AND UserID = ?
        """
        cursor.execute(query, (dataset_id, user_id))
    else:
        query = """
            SELECT DatasetID, UserID, DatasetName, SourceType, FilePath, FileSize, 
                   TotalPosts, TotalComments, AnalysisStatus, LastAnalyzedAt, CreatedAt
            FROM SocialDatasets
            WHERE DatasetID = ?
        """
        cursor.execute(query, (dataset_id,))
    row = cursor.fetchone()
    conn.close()
    if not row:
        return None
    columns = ["DatasetID", "UserID", "DatasetName", "SourceType", "FilePath", "FileSize",
               "TotalPosts", "TotalComments", "AnalysisStatus", "LastAnalyzedAt", "CreatedAt"]
    return dict(zip(columns, row))

def get_social_posts_by_dataset(dataset_id, limit=100, offset=0):
    """Lấy danh sách các bài viết trong một dataset"""
    conn = get_connection()
    cursor = conn.cursor()
    query = """
        SELECT PostID, DatasetID, ExternalPostID, AuthorName, Content, PostedDate, 
               Url, LikeCount, CommentCount, ShareCount, OverallSentiment, PrimaryTopic
        FROM SocialPosts
        WHERE DatasetID = ?
        ORDER BY PostID ASC
        OFFSET ? ROWS FETCH NEXT ? ROWS ONLY
    """
    try:
        cursor.execute(query, (dataset_id, offset, limit))
        columns = [col[0] for col in cursor.description]
        rows = cursor.fetchall()
        return [dict(zip(columns, row)) for row in rows]
    except Exception as e:
        # Fallback cho SQL Server cũ không hỗ trợ OFFSET/FETCH
        query_fallback = """
            SELECT PostID, DatasetID, ExternalPostID, AuthorName, Content, PostedDate, 
                   Url, LikeCount, CommentCount, ShareCount, OverallSentiment, PrimaryTopic
            FROM SocialPosts
            WHERE DatasetID = ?
            ORDER BY PostID ASC
        """
        cursor.execute(query_fallback, (dataset_id,))
        columns = [col[0] for col in cursor.description]
        rows = cursor.fetchall()
        return [dict(zip(columns, row)) for row in rows]
    finally:
        conn.close()

def get_social_comments_by_post(post_id):
    """Lấy danh sách bình luận của một bài viết"""
    conn = get_connection()
    cursor = conn.cursor()
    query = """
        SELECT CommentID, PostID, ExternalCommentID, AuthorName, CommentText, 
               CommentDate, LikeCount, Sentiment, SentimentScore, TopicCategory, Keywords
        FROM SocialComments
        WHERE PostID = ?
        ORDER BY CommentID ASC
    """
    cursor.execute(query, (post_id,))
    columns = [col[0] for col in cursor.description]
    rows = cursor.fetchall()
    conn.close()
    return [dict(zip(columns, row)) for row in rows]


def get_social_comments_by_dataset(dataset_id):
    """Lấy toàn bộ bình luận của một dataset chỉ với 1 truy vấn SQL (tránh N+1 query)."""
    conn = get_connection()
    cursor = conn.cursor()
    query = """
        SELECT cm.CommentID, cm.PostID, cm.ExternalCommentID, cm.AuthorName, cm.CommentText,
               cm.CommentDate, cm.LikeCount, cm.Sentiment, cm.SentimentScore, cm.TopicCategory, cm.Keywords
        FROM SocialComments cm
        JOIN SocialPosts p ON cm.PostID = p.PostID
        WHERE p.DatasetID = ?
        ORDER BY cm.PostID ASC, cm.CommentID ASC
    """
    try:
        cursor.execute(query, (dataset_id,))
        columns = [col[0] for col in cursor.description]
        rows = cursor.fetchall()
        grouped = {}
        for row in rows:
            item = dict(zip(columns, row))
            grouped.setdefault(item["PostID"], []).append(item)
        return grouped
    finally:
        conn.close()

def delete_social_dataset(dataset_id, user_id=None):
    """Xóa song song bộ dữ liệu SocialDatasets, các IngestionJobs liên kết và file vật lý trong uploads/ (nếu không còn tham chiếu)"""
    from repositories.maintenance_repository import MaintenanceRepository

    conn = get_connection()
    conn.autocommit = False
    cursor = conn.cursor()
    try:
        # 1. Lấy FilePath trước khi xóa (kiểm tra quyền sở hữu nếu có user_id)
        if user_id:
            cursor.execute("SELECT FilePath FROM dbo.SocialDatasets WHERE DatasetID = ? AND UserID = ?", (dataset_id, user_id))
        else:
            cursor.execute("SELECT FilePath FROM dbo.SocialDatasets WHERE DatasetID = ?", (dataset_id,))
        ds_row = cursor.fetchone()
        if not ds_row:
            conn.rollback()
            return False
        ds_file_path = ds_row[0]

        # 2. Tìm và xóa song song các IngestionJobs gắn trực tiếp với Dataset này
        cursor.execute("SELECT JobID FROM dbo.IngestionJobs WHERE SocialDatasetID = ?", (dataset_id,))
        linked_job_ids = [r[0] for r in cursor.fetchall() if r[0] is not None]
        if linked_job_ids:
            MaintenanceRepository.delete_jobs_by_ids(cursor, linked_job_ids)

        cursor.execute("UPDATE dbo.IngestionJobs SET SocialDatasetID = NULL WHERE SocialDatasetID = ?", (dataset_id,))
        cursor.execute("DELETE FROM dbo.ChatSessions WHERE DatasetID = ?", (dataset_id,))
        cursor.execute("DELETE FROM dbo.Reports WHERE DatasetID = ?", (dataset_id,))
        if user_id:
            cursor.execute("DELETE FROM dbo.SocialDatasets WHERE DatasetID = ? AND UserID = ?", (dataset_id, user_id))
        else:
            cursor.execute("DELETE FROM dbo.SocialDatasets WHERE DatasetID = ?", (dataset_id,))

        # Kiểm tra xem FilePath còn được bản ghi nào khác tham chiếu không trước khi xóa file vật lý
        still_referenced = False
        if ds_file_path:
            for check_sql in (
                "SELECT TOP 1 1 FROM dbo.SocialDatasets WHERE FilePath = ?",
                "SELECT TOP 1 1 FROM dbo.IngestionJobs WHERE FilePath = ?",
                "SELECT TOP 1 1 FROM dbo.ExcelFiles WHERE FilePath = ?",
            ):
                try:
                    cursor.execute(check_sql, (ds_file_path,))
                    if cursor.fetchone():
                        still_referenced = True
                        break
                except Exception:
                    pass

        conn.commit()

        # 3. Xóa song song file vật lý trong uploads/ sau khi commit DB thành công
        if ds_file_path and not still_referenced:
            MaintenanceRepository.safe_remove_upload_file(ds_file_path)

        return True
    except Exception as e:
        conn.rollback()
        print(f"Lỗi delete_social_dataset: {e}")
        return False
    finally:
        conn.close()

# --- PHẦN 7: QUẢN LÝ KẾT QUẢ PHÂN TÍCH AI MẠNG XÃ HỘI (BƯỚC 3) ---

def update_dataset_analysis_status(dataset_id, status):
    """Cập nhật trạng thái phân tích và thời gian phân tích cuối cùng cho Dataset"""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            UPDATE SocialDatasets
            SET AnalysisStatus = ?, LastAnalyzedAt = GETDATE()
            WHERE DatasetID = ?
        """, (status, dataset_id))
        conn.commit()
        return True
    except Exception as e:
        print(f"Lỗi update_dataset_analysis_status: {e}")
        return False
    finally:
        conn.close()

def batch_update_social_ai_results(posts_ai_list, comments_ai_list):
    """
    Cập nhật kết quả AI vào SocialPosts và SocialComments theo batch trong một transaction ngắn cục bộ.
    Không giữ kết nối DB trong lúc gọi Gemini API.
    """
    if not posts_ai_list and not comments_ai_list:
        return True

    conn = get_connection()
    conn.autocommit = False
    cursor = conn.cursor()
    try:
        if posts_ai_list:
            post_query = """
                UPDATE SocialPosts
                SET OverallSentiment = ?, PrimaryTopic = ?
                WHERE PostID = ?
            """
            post_params = [(p["sentiment"], p["topic"], p["post_id"]) for p in posts_ai_list]
            cursor.executemany(post_query, post_params)

        if comments_ai_list:
            comment_query = """
                UPDATE SocialComments
                SET Sentiment = ?, SentimentScore = ?, TopicCategory = ?, Keywords = ?
                WHERE CommentID = ?
            """
            comment_params = [
                (c["sentiment"], c["score"], c["topic"], c["keywords"], c["comment_id"])
                for c in comments_ai_list
            ]
            cursor.executemany(comment_query, comment_params)

        conn.commit()
        return True
    except Exception as e:
        conn.rollback()
        print(f"Lỗi batch_update_social_ai_results: {e}")
        raise e
    finally:
        conn.close()

def save_sentiment_results(dataset_id, positive_count, negative_count, neutral_count, summary_text=""):
    """
    Lưu/cập nhật thống kê cảm xúc tổng hợp vào SentimentResults (sử dụng MERGE / DELETE + INSERT để không trùng lặp)
    """
    total = positive_count + negative_count + neutral_count
    pos_ratio = round(positive_count / total, 4) if total > 0 else 0.0
    neg_ratio = round(negative_count / total, 4) if total > 0 else 0.0
    neu_ratio = round(neutral_count / total, 4) if total > 0 else 0.0

    conn = get_connection()
    conn.autocommit = False
    cursor = conn.cursor()
    try:
        # Xóa bản ghi thống kê cũ của Dataset nếu có
        cursor.execute("DELETE FROM SentimentResults WHERE DatasetID = ?", (dataset_id,))
        
        insert_query = """
            INSERT INTO SentimentResults (
                DatasetID, PositiveCount, NegativeCount, NeutralCount,
                PositiveRatio, NegativeRatio, NeutralRatio, SummaryText, AnalyzedAt
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, GETDATE())
        """
        cursor.execute(insert_query, (
            dataset_id, positive_count, negative_count, neutral_count,
            pos_ratio, neg_ratio, neu_ratio, summary_text
        ))
        conn.commit()
        return True
    except Exception as e:
        conn.rollback()
        print(f"Lỗi save_sentiment_results: {e}")
        return False
    finally:
        conn.close()

def save_topic_results(dataset_id, topic_stats_list):
    """
    Lưu/cập nhật thống kê chủ đề vào TopicResults cho Dataset
    topic_stats_list là danh sách dict gồm: TopicName, PostCount, CommentCount, PositiveCount, NegativeCount, NeutralCount, TopKeywords, RiskLevel
    """
    conn = get_connection()
    conn.autocommit = False
    cursor = conn.cursor()
    try:
        # Xóa toàn bộ thống kê chủ đề cũ của Dataset này để làm mới sạch hoàn toàn
        cursor.execute("DELETE FROM TopicResults WHERE DatasetID = ?", (dataset_id,))

        insert_query = """
            INSERT INTO TopicResults (
                DatasetID, TopicName, PostCount, CommentCount, PositiveCount, NegativeCount, NeutralCount, TopKeywords, RiskLevel, AnalyzedAt
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, GETDATE())
        """
        params = [
            (
                dataset_id,
                t["TopicName"],
                t.get("PostCount", 0),
                t.get("CommentCount", 0),
                t.get("PositiveCount", 0),
                t.get("NegativeCount", 0),
                t.get("NeutralCount", 0),
                t.get("TopKeywords", ""),
                t.get("RiskLevel", "Low")
            )
            for t in topic_stats_list
        ]
        if params:
            cursor.executemany(insert_query, params)

        conn.commit()
        return True
    except Exception as e:
        conn.rollback()
        print(f"Lỗi save_topic_results: {e}")
        return False
    finally:
        conn.close()

def get_sentiment_results_by_dataset(dataset_id):
    """Lấy thống kê cảm xúc tổng hợp của một Dataset"""
    conn = get_connection()
    cursor = conn.cursor()
    query = """
        SELECT SentimentID, DatasetID, PositiveCount, NegativeCount, NeutralCount,
               PositiveRatio, NegativeRatio, NeutralRatio, SummaryText, AnalyzedAt
        FROM SentimentResults
        WHERE DatasetID = ?
    """
    cursor.execute(query, (dataset_id,))
    row = cursor.fetchone()
    conn.close()
    if not row:
        return None
    columns = ["SentimentID", "DatasetID", "PositiveCount", "NegativeCount", "NeutralCount",
               "PositiveRatio", "NegativeRatio", "NeutralRatio", "SummaryText", "AnalyzedAt"]
    return dict(zip(columns, row))

def get_topic_results_by_dataset(dataset_id):
    """Lấy danh sách thống kê các chủ đề của một Dataset"""
    conn = get_connection()
    cursor = conn.cursor()
    query = """
        SELECT TopicID, DatasetID, TopicName, PostCount, CommentCount, PositiveCount, NegativeCount, NeutralCount, TopKeywords, RiskLevel, AnalyzedAt
        FROM TopicResults
        WHERE DatasetID = ?
        ORDER BY (PostCount + CommentCount) DESC
    """
    cursor.execute(query, (dataset_id,))
    columns = [col[0] for col in cursor.description]
    rows = cursor.fetchall()
    conn.close()
    return [dict(zip(columns, row)) for row in rows]

# --- PHẦN 8: QUẢN LÝ PHÂN TÍCH XU HƯỚNG VÀ KHUYẾN NGHỊ (BƯỚC 4) ---

def save_social_trend_results(dataset_id, time_granularity, time_stats_json, top_topics_json, risk_signals_json):
    """Lưu hoặc cập nhật kết quả phân tích xu hướng cho Dataset (xoá cũ chèn mới để tránh trùng)"""
    conn = get_connection()
    conn.autocommit = False
    cursor = conn.cursor()
    try:
        cursor.execute("DELETE FROM SocialTrendResults WHERE DatasetID = ?", (dataset_id,))
        query = """
            INSERT INTO SocialTrendResults (DatasetID, TimeGranularity, TimeStatsJSON, TopTopicsJSON, RiskSignalsJSON, AnalyzedAt)
            VALUES (?, ?, ?, ?, ?, GETDATE())
        """
        cursor.execute(query, (dataset_id, time_granularity, time_stats_json, top_topics_json, risk_signals_json))
        conn.commit()
        return True
    except Exception as e:
        conn.rollback()
        print(f"Lỗi save_social_trend_results: {e}")
        return False
    finally:
        conn.close()

def get_social_trend_results(dataset_id):
    """Lấy kết quả phân tích xu hướng và tín hiệu rủi ro của Dataset"""
    conn = get_connection()
    cursor = conn.cursor()
    query = """
        SELECT TrendID, DatasetID, TimeGranularity, TimeStatsJSON, TopTopicsJSON, RiskSignalsJSON, AnalyzedAt
        FROM SocialTrendResults
        WHERE DatasetID = ?
    """
    cursor.execute(query, (dataset_id,))
    row = cursor.fetchone()
    conn.close()
    if not row:
        return None
    columns = ["TrendID", "DatasetID", "TimeGranularity", "TimeStatsJSON", "TopTopicsJSON", "RiskSignalsJSON", "AnalyzedAt"]
    res = dict(zip(columns, row))
    return res

def save_social_recommendations(dataset_id, recs_list):
    """Lưu danh sách khuyến nghị chiến lược từ AI cho Dataset (xoá cũ chèn mới)"""
    conn = get_connection()
    conn.autocommit = False
    cursor = conn.cursor()
    try:
        cursor.execute("DELETE FROM SocialRecommendations WHERE DatasetID = ?", (dataset_id,))
        query = """
            INSERT INTO SocialRecommendations (
                DatasetID, Title, Observation, Evidence, Priority, PossibleImpact,
                RecommendedActions, TargetDepartment, Timeframe, Confidence, Status, GeneratedAt
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, N'Proposed', GETDATE())
        """
        params = [
            (
                dataset_id,
                r.get("title", "Khuyến nghị"),
                r.get("observation", ""),
                r.get("evidence", ""),
                r.get("priority", "Medium"),
                r.get("possible_impact", ""),
                json.dumps(r.get("recommended_actions", []), ensure_ascii=False) if isinstance(r.get("recommended_actions"), list) else str(r.get("recommended_actions", "")),
                r.get("target_department", "Chung"),
                r.get("timeframe", "Trong tháng"),
                r.get("confidence", "Medium")
            )
            for r in recs_list
        ]
        if params:
            cursor.executemany(query, params)
        conn.commit()
        return True
    except Exception as e:
        conn.rollback()
        print(f"Lỗi save_social_recommendations: {e}")
        return False
    finally:
        conn.close()

def get_social_recommendations(dataset_id):
    """Lấy danh sách khuyến nghị đã lưu của Dataset"""
    conn = get_connection()
    cursor = conn.cursor()
    query = """
        SELECT RecommendationID, DatasetID, Title, Observation, Evidence, Priority, PossibleImpact,
               RecommendedActions, TargetDepartment, Timeframe, Confidence, GeneratedAt, Status, ResolvedAt,
               TicketCode, DispatchedAt, DispatchedTo, DispatchNotes
        FROM SocialRecommendations
        WHERE DatasetID = ?
        ORDER BY RecommendationID ASC
    """
    cursor.execute(query, (dataset_id,))
    columns = [col[0] for col in cursor.description]
    rows = cursor.fetchall()
    conn.close()
    result = []
    for row in rows:
        item = dict(zip(columns, row))
        try:
            item["RecommendedActions"] = json.loads(item["RecommendedActions"])
        except Exception:
            pass
        result.append(item)
    return result

# --- PHẦN 8: CÁC HÀM HELPER NỀN TẢNG ĐIỀU PHỐI ĐA PHÒNG BAN (GIAI ĐOẠN 2) ---


def _resolve_department_id_by_name(cursor, target_department: str):
    """Tìm DepartmentID phù hợp từ tên phòng ban hoặc fallback sang phòng ban Chung."""
    if target_department:
        cursor.execute(
            "SELECT TOP 1 DepartmentID FROM dbo.Departments WHERE DepartmentName = ? AND IsActive = 1",
            (target_department,),
        )
        row = cursor.fetchone()
        if row:
            return row[0]

        cursor.execute(
            "SELECT TOP 1 DepartmentID FROM dbo.Departments WHERE DepartmentName LIKE ? AND IsActive = 1",
            (f"%{target_department}%",),
        )
        row = cursor.fetchone()
        if row:
            return row[0]

    cursor.execute(
        "SELECT TOP 1 DepartmentID FROM dbo.Departments WHERE DepartmentCode = N'CHUNG' OR IsActive = 1 ORDER BY DepartmentID ASC"
    )
    row = cursor.fetchone()
    return row[0] if row else None


def _extract_real_social_snippet_for_rec(cursor, dataset_id, title: str, fallback_evidence: str, fallback_observation: str) -> str:
    """Trích xuất bình luận/bài viết thật từ SocialComments/SocialPosts của tập dữ liệu."""
    if dataset_id:
        # Thử lấy bình luận tiêu cực hoặc nổi bật thật từ file đã import
        cursor.execute(
            """
            SELECT TOP 1 cm.CommentText, p.Content
            FROM dbo.SocialComments cm
            JOIN dbo.SocialPosts p ON cm.PostID = p.PostID
            WHERE p.DatasetID = ? AND cm.CommentText IS NOT NULL AND LEN(LTRIM(RTRIM(cm.CommentText))) > 5
            ORDER BY CASE WHEN cm.Sentiment = 'Negative' THEN 0 WHEN cm.Sentiment = 'Positive' THEN 1 ELSE 2 END,
                     ISNULL(cm.LikeCount, 0) DESC, cm.CommentID ASC
            """,
            (dataset_id,),
        )
        cm_row = cursor.fetchone()
        if cm_row and cm_row[0]:
            return str(cm_row[0]).strip()[:260]

        cursor.execute(
            """
            SELECT TOP 1 Content
            FROM dbo.SocialPosts
            WHERE DatasetID = ? AND Content IS NOT NULL AND LEN(LTRIM(RTRIM(Content))) > 5
            ORDER BY CASE WHEN OverallSentiment = 'Negative' THEN 0 WHEN OverallSentiment = 'Positive' THEN 1 ELSE 2 END,
                     (ISNULL(LikeCount, 0) + ISNULL(CommentCount, 0) + ISNULL(ShareCount, 0)) DESC, PostID ASC
            """,
            (dataset_id,),
        )
        p_row = cursor.fetchone()
        if p_row and p_row[0]:
            return str(p_row[0]).strip()[:260]

    return (fallback_evidence or fallback_observation or title or "Phản ánh từ dữ liệu mạng xã hội").strip()[:260]


def dispatch_social_recommendation(
    recommendation_id: int,
    target_department: str,
    recipient: str,
    ticket_code: str,
    notes: str = None,
    user_id: int = None,
    evidence_snippet: str = None,
    draft_summary: str = None,
    sla: str = None,
) -> dict:
    """
    Phát lệnh điều phối từ Tab Quyết định & Giải pháp:
    1. Chuyển SocialRecommendations sang trạng thái PendingApproval (Chờ kiểm duyệt).
    2. Tự động tạo 1 phiếu chờ duyệt thật trong dbo.ApprovalRequests mang theo trích dẫn & kế hoạch từ file.
    3. Tác vụ thực thi DepartmentTasks chỉ được kích hoạt khi bước Kiểm duyệt bấm Duyệt (Approve).
    """
    if not target_department or not str(target_department).strip():
        return {"success": False, "error": "Vui lòng chọn phòng ban tiếp nhận xử lý hợp lệ."}

    clean_dept = str(target_department).strip()
    conn = get_connection()
    cursor = conn.cursor()
    dept_id = None
    approval_id = None
    try:
        cursor.execute(
            """
            SELECT DatasetID, Title, Observation, Evidence, Priority, RecommendedActions, Status
            FROM dbo.SocialRecommendations
            WHERE RecommendationID = ?
            """,
            (recommendation_id,),
        )
        rec_row = cursor.fetchone()
        if not rec_row:
            return {"success": False, "error": f"Không tìm thấy khuyến nghị #{recommendation_id}."}

        dataset_id, rec_title, rec_obs, rec_evid, rec_pri_raw, rec_actions_raw, current_status = rec_row
        rec_title = rec_title or f"Nhiệm vụ #{recommendation_id}"
        rec_priority = rec_pri_raw if rec_pri_raw in ("High", "Medium", "Low") else "Medium"

        try:
            actions_list = json.loads(rec_actions_raw) if rec_actions_raw else []
            if not isinstance(actions_list, list):
                actions_list = [str(actions_list)]
        except Exception:
            actions_list = [rec_actions_raw] if rec_actions_raw else []

        # Cập nhật SocialRecommendations sang Chờ kiểm duyệt
        cursor.execute(
            """
            UPDATE dbo.SocialRecommendations
            SET Status = N'PendingApproval',
                TargetDepartment = ?,
                TicketCode = ?,
                DispatchedAt = GETDATE(),
                DispatchedTo = ?,
                DispatchNotes = ?
            WHERE RecommendationID = ?
            """,
            (clean_dept, ticket_code, recipient, notes, recommendation_id),
        )

        # Resolve DepartmentID & linked IngestionJobs.JobID + SocialDatasets metadata
        dept_id = _resolve_department_id_by_name(cursor, clean_dept)
        if dept_id is None:
            conn.rollback()
            return {"success": False, "error": f"Không xác định được phòng ban '{clean_dept}' trong hệ thống."}

        job_id = None
        dataset_name = None
        source_platform = "Mạng xã hội"
        if dataset_id is not None:
            cursor.execute(
                "SELECT DatasetName, SourceType FROM dbo.SocialDatasets WHERE DatasetID = ?",
                (dataset_id,),
            )
            ds_row = cursor.fetchone()
            if ds_row:
                dataset_name = ds_row[0]
                source_platform = ds_row[1] or "Mạng xã hội"

            cursor.execute(
                "SELECT TOP 1 JobID FROM dbo.IngestionJobs WHERE SocialDatasetID = ? ORDER BY JobID DESC",
                (dataset_id,),
            )
            job_row = cursor.fetchone()
            if job_row:
                job_id = job_row[0]

        real_snippet = (evidence_snippet or "").strip() or _extract_real_social_snippet_for_rec(
            cursor, dataset_id, rec_title, rec_evid, rec_obs
        )
        proposed_action_text = (draft_summary or "").strip()
        if not proposed_action_text:
            action_summary = "; ".join([str(a) for a in actions_list[:3]]) if actions_list else "Tiếp nhận và rà soát xử lý"
            proposed_action_text = f"Đơn vị {clean_dept} ({recipient}): {action_summary}"
            if notes:
                proposed_action_text += f". Chỉ đạo bổ sung: {notes}"

        requester_id = user_id if user_id else 1
        reason_text = f"[{ticket_code}] Kiểm duyệt lệnh điều phối: {rec_title}"[:490]
        action_details = {
            "recommendation_id": recommendation_id,
            "dataset_id": dataset_id,
            "dataset_name": dataset_name,
            "source_platform": source_platform,
            "ticket_code": ticket_code,
            "title": rec_title,
            "target_department": clean_dept,
            "recipient": recipient,
            "priority": rec_priority,
            "suggested_sla": sla or "3 ngày làm việc",
            "dispatch_notes": notes,
            "social_snippet": real_snippet,
            "recommended_actions": actions_list,
            "proposed_action": proposed_action_text,
        }
        details_json = json.dumps(action_details, ensure_ascii=False)

        # Kiểm tra chống tạo trùng phiếu Pending cho cùng recommendation_id
        cursor.execute(
            """
            SELECT TOP 1 ApprovalID
            FROM dbo.ApprovalRequests
            WHERE Status = N'Pending'
              AND ActionType = N'DispatchExecutionApproval'
              AND (ActionDetailsJSON LIKE ? OR ActionDetailsJSON LIKE ?)
            ORDER BY ApprovalID DESC
            """,
            (f'%"recommendation_id": {recommendation_id}%', f'%"recommendation_id":{recommendation_id}%'),
        )
        existing_appr = cursor.fetchone()
        if existing_appr:
            approval_id = existing_appr[0]
            cursor.execute(
                """
                UPDATE dbo.ApprovalRequests
                SET JobID = ?, DepartmentID = ?, ActionDetailsJSON = ?, Reason = ?, RequestedBy = ?, RequestedAt = GETDATE()
                WHERE ApprovalID = ?
                """,
                (job_id, dept_id, details_json, reason_text, requester_id, approval_id),
            )
        else:
            cursor.execute(
                """
                INSERT INTO dbo.ApprovalRequests (
                    JobID, DepartmentID, ActionType, ActionDetailsJSON, RequestedBy,
                    Reason, Status, RequestedAt
                )
                OUTPUT INSERTED.ApprovalID
                VALUES (?, ?, N'DispatchExecutionApproval', ?, ?, ?, N'Pending', GETDATE())
                """,
                (job_id, dept_id, details_json, requester_id, reason_text),
            )
            approval_id = cursor.fetchone()[0]

        conn.commit()

        # Ghi log kiểm toán bảo mật chuẩn qua log_audit_action
        if user_id:
            try:
                log_audit_action(
                    actor_id=user_id,
                    department_id=dept_id,
                    action_name="DispatchPendingApproval",
                    target_entity="ApprovalRequests",
                    target_id=str(approval_id),
                    details={
                        "recommendation_id": recommendation_id,
                        "approval_id": approval_id,
                        "job_id": job_id,
                        "dataset_id": dataset_id,
                        "ticket_code": ticket_code,
                        "target_department": clean_dept,
                        "recipient": recipient,
                        "notes": notes,
                    },
                    status="Success",
                )
            except Exception as e_log:
                print(f"[Dispatch Audit Log Error] {e_log}")

        return {
            "success": True,
            "recommendation_id": recommendation_id,
            "approval_id": approval_id,
            "job_id": job_id,
            "dataset_id": dataset_id,
            "status": "PendingApproval",
            "department": clean_dept,
            "ticket_code": ticket_code,
            "recipient": recipient,
        }
    except Exception as e:
        conn.rollback()
        print(f"[Dispatch Recommendation Error] {e}")
        return {"success": False, "error": str(e)}
    finally:
        conn.close()


def update_social_recommendation_status(recommendation_id: int, new_status: str, department: str = None) -> bool:
    """Cập nhật trạng thái, phòng ban xử lý khuyến nghị và đồng bộ DepartmentTasks (Internal Closed-Loop Workflow)."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "SELECT TicketCode FROM dbo.SocialRecommendations WHERE RecommendationID = ?",
            (recommendation_id,),
        )
        rec_row = cursor.fetchone()
        ticket_code = rec_row[0] if rec_row else None

        if department:
            query = """
                UPDATE SocialRecommendations
                SET Status = ?,
                    TargetDepartment = ?,
                    ResolvedAt = CASE WHEN ? = 'Resolved' THEN GETDATE() ELSE NULL END
                WHERE RecommendationID = ?
            """
            cursor.execute(query, (new_status, department, new_status, recommendation_id))
        else:
            query = """
                UPDATE SocialRecommendations
                SET Status = ?,
                    ResolvedAt = CASE WHEN ? = 'Resolved' THEN GETDATE() ELSE NULL END
                WHERE RecommendationID = ?
            """
            cursor.execute(query, (new_status, new_status, recommendation_id))

        if ticket_code and new_status in ("Resolved", "InProgress"):
            task_status = "Completed" if new_status == "Resolved" else "InProgress"
            cursor.execute(
                """
                UPDATE dbo.DepartmentTasks
                SET Status = ?,
                    CompletedAt = CASE WHEN ? = 'Completed' THEN GETDATE() ELSE NULL END
                WHERE TaskTitle LIKE ?
                """,
                (task_status, task_status, f"[{ticket_code}]%"),
            )

        conn.commit()
        return True
    except Exception as e:
        print(f"Lỗi update_social_recommendation_status: {e}")
        return False
    finally:
        conn.close()

def get_all_departments(only_active=True):
    """Lấy danh sách các phòng ban (Departments)"""
    conn = get_connection()
    cursor = conn.cursor()
    query = "SELECT DepartmentID, DepartmentCode, DepartmentName, Description, IsActive, CreatedAt FROM dbo.Departments"
    if only_active:
        query += " WHERE IsActive = 1"
    query += " ORDER BY DepartmentID ASC"
    cursor.execute(query)
    columns = [col[0] for col in cursor.description]
    rows = cursor.fetchall()
    conn.close()
    return [dict(zip(columns, row)) for row in rows]

get_departments = get_all_departments

def get_department_by_code(dept_code):
    """Lấy thông tin phòng ban theo mã (TS, TV, DT, CTSV, MKT)"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT DepartmentID, DepartmentCode, DepartmentName, Description, IsActive, CreatedAt 
        FROM dbo.Departments 
        WHERE DepartmentCode = ?
    """, (dept_code,))
    row = cursor.fetchone()
    if not row:
        conn.close()
        return None
    columns = [col[0] for col in cursor.description]
    conn.close()
    return dict(zip(columns, row))

def assign_user_department_role(user_id, department_id, role_name, assigned_by=None):
    """Gán vai trò người dùng trong phòng ban (UserDepartmentRoles)"""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SET NOCOUNT ON;
            IF EXISTS (SELECT 1 FROM dbo.UserDepartmentRoles WHERE UserID = ? AND DepartmentID = ? AND RoleName = ?)
            BEGIN
                UPDATE dbo.UserDepartmentRoles 
                SET IsActive = 1 
                WHERE UserID = ? AND DepartmentID = ? AND RoleName = ?;
                SELECT UserDeptRoleID FROM dbo.UserDepartmentRoles WHERE UserID = ? AND DepartmentID = ? AND RoleName = ?;
            END
            ELSE
            BEGIN
                INSERT INTO dbo.UserDepartmentRoles (UserID, DepartmentID, RoleName, AssignedAt, IsActive)
                OUTPUT INSERTED.UserDeptRoleID
                VALUES (?, ?, ?, GETDATE(), 1);
            END
        """, (user_id, department_id, role_name, user_id, department_id, role_name, user_id, department_id, role_name, user_id, department_id, role_name))
        role_id = cursor.fetchone()[0]
        conn.commit()
        return role_id
    except Exception as e:
        conn.rollback()
        print(f"Lỗi assign_user_department_role: {e}")
        return None
    finally:
        conn.close()

def get_user_department_roles(user_id):
    """Lấy danh sách quyền phòng ban của một người dùng"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT udr.UserDeptRoleID, udr.UserID, udr.DepartmentID, d.DepartmentCode, d.DepartmentName,
               udr.RoleName, udr.AssignedAt, udr.IsActive
        FROM dbo.UserDepartmentRoles udr
        JOIN dbo.Departments d ON udr.DepartmentID = d.DepartmentID
        WHERE udr.UserID = ? AND udr.IsActive = 1
        ORDER BY d.DepartmentID ASC
    """, (user_id,))
    columns = [col[0] for col in cursor.description]
    rows = cursor.fetchall()
    conn.close()
    return [dict(zip(columns, row)) for row in rows]

def create_ingestion_job(user_id, file_name, file_path=None, file_size=0, file_hash=None, 
                         file_ext=None, source_channel='ManualUpload', department_id=None):
    """Tạo một phiên tiếp nhận và xử lý file (IngestionJobs)"""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            INSERT INTO dbo.IngestionJobs (
                UserID, DepartmentID, FileName, FilePath, FileSize, FileHash,
                FileExtension, SourceChannel, Status, CreatedAt
            )
            OUTPUT INSERTED.JobID
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'Received', GETDATE())
        """, (user_id, department_id, file_name, file_path, file_size, file_hash, file_ext, source_channel))
        job_id = cursor.fetchone()[0]
        conn.commit()
        return job_id
    except Exception as e:
        conn.rollback()
        print(f"Lỗi create_ingestion_job: {e}")
        return None
    finally:
        conn.close()

def update_ingestion_job_status(job_id, status, detected_data_type=None, confidence_score=None,
                                department_id=None, classification_details=None,
                                total_records=None, valid_records=None, exception_records=None, 
                                error_message=None, social_dataset_id=None, excel_file_id=None,
                                execution_details=None):
    """Cập nhật trạng thái và tiến độ xử lý của IngestionJob"""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        updates = ["Status = ?"]
        params = [status]
        
        if detected_data_type is not None:
            updates.append("DetectedDataType = ?")
            params.append(detected_data_type)
        if confidence_score is not None:
            updates.append("ConfidenceScore = ?")
            params.append(confidence_score)
        if department_id is not None:
            updates.append("DepartmentID = ?")
            params.append(department_id)
        if classification_details is not None:
            updates.append("ClassificationDetails = ?")
            details_str = json.dumps(classification_details, ensure_ascii=False) if isinstance(classification_details, (dict, list)) else str(classification_details)
            params.append(details_str)
        if total_records is not None:
            updates.append("TotalRecords = ?")
            params.append(total_records)
        if valid_records is not None:
            updates.append("ValidRecords = ?")
            params.append(valid_records)
        if exception_records is not None:
            updates.append("ExceptionRecords = ?")
            params.append(exception_records)
        if error_message is not None:
            updates.append("ErrorMessage = ?")
            params.append(error_message)
        if social_dataset_id is not None:
            updates.append("SocialDatasetID = ?")
            params.append(social_dataset_id)
        if excel_file_id is not None:
            updates.append("ExcelFileID = ?")
            params.append(excel_file_id)
        if execution_details is not None:
            updates.append("ExecutionDetails = ?")
            exec_str = json.dumps(execution_details, ensure_ascii=False) if isinstance(execution_details, (dict, list)) else str(execution_details)
            params.append(exec_str)
        if status in ['Completed', 'Failed', 'PartiallyCompleted', 'AnalysisCompleted']:
            updates.append("CompletedAt = GETDATE()")
            
        params.append(job_id)
        query = f"UPDATE dbo.IngestionJobs SET {', '.join(updates)} WHERE JobID = ?"
        cursor.execute(query, params)
        conn.commit()
        return True
    except Exception as e:
        conn.rollback()
        print(f"Lỗi update_ingestion_job_status: {e}")
        return False
    finally:
        conn.close()

def get_ingestion_job(job_id):
    """Lấy thông tin chi tiết một IngestionJob"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT j.JobID, j.UserID, j.DepartmentID, d.DepartmentCode, d.DepartmentName,
               j.FileName, j.FilePath, j.FileSize, j.FileHash, j.FileExtension,
               j.SourceChannel, j.Status, j.DetectedDataType, j.ConfidenceScore,
               j.TotalRecords, j.ValidRecords, j.ExceptionRecords, j.ErrorMessage,
               j.CreatedAt, j.CompletedAt, j.ClassificationDetails,
               j.SocialDatasetID, j.ExcelFileID, j.ExecutionDetails
        FROM dbo.IngestionJobs j
        LEFT JOIN dbo.Departments d ON j.DepartmentID = d.DepartmentID
        WHERE j.JobID = ?
    """, (job_id,))
    row = cursor.fetchone()
    if not row:
        conn.close()
        return None
    columns = [col[0] for col in cursor.description]
    conn.close()
    result = dict(zip(columns, row))
    if result.get("ClassificationDetails"):
        try:
            result["ClassificationDetails"] = json.loads(result["ClassificationDetails"])
        except Exception:
            pass
    if result.get("ExecutionDetails"):
        try:
            result["ExecutionDetails"] = json.loads(result["ExecutionDetails"])
        except Exception:
            pass
    return result

def get_ingestion_jobs_by_user(user_id=None, department_id=None, status=None, limit=50, offset=0):
    """
    Lấy danh sách IngestionJobs cho người dùng hoặc theo bộ lọc.
    Nếu user_id được truyền: trả về jobs của chính user HOẶC jobs thuộc phòng ban mà user có vai trò.
    """
    conn = get_connection()
    cursor = conn.cursor()
    params = []
    where_clauses = []
    
    if user_id is not None:
        where_clauses.append("""
            (j.UserID = ? OR (j.DepartmentID IS NOT NULL AND j.DepartmentID IN (
                SELECT DepartmentID FROM dbo.UserDepartmentRoles WHERE UserID = ? AND IsActive = 1
            )))
        """)
        params.extend([user_id, user_id])
        
    if department_id is not None:
        where_clauses.append("j.DepartmentID = ?")
        params.append(department_id)
        
    if status is not None:
        where_clauses.append("j.Status = ?")
        params.append(status)
        
    where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""
    
    query = f"""
        SELECT j.JobID, j.UserID, j.DepartmentID, d.DepartmentCode, d.DepartmentName,
               j.FileName, j.FilePath, j.FileSize, j.FileHash, j.FileExtension,
               j.SourceChannel, j.Status, j.DetectedDataType, j.ConfidenceScore,
               j.TotalRecords, j.ValidRecords, j.ExceptionRecords, j.ErrorMessage,
               j.CreatedAt, j.CompletedAt, j.ClassificationDetails
        FROM dbo.IngestionJobs j
        LEFT JOIN dbo.Departments d ON j.DepartmentID = d.DepartmentID
        {where_sql}
        ORDER BY j.JobID DESC
        OFFSET ? ROWS FETCH NEXT ? ROWS ONLY
    """
    params.extend([offset, limit])
    cursor.execute(query, params)
    columns = [col[0] for col in cursor.description]
    rows = cursor.fetchall()
    conn.close()
    
    result = []
    for row in rows:
        item = dict(zip(columns, row))
        if item.get("ClassificationDetails"):
            try:
                item["ClassificationDetails"] = json.loads(item["ClassificationDetails"])
            except Exception:
                pass
        result.append(item)
    return result

def get_ingestion_jobs_count_by_user(user_id=None, department_id=None, status=None):
    """Đếm tổng số IngestionJobs theo người dùng hoặc theo bộ lọc phục vụ phân trang"""
    conn = get_connection()
    cursor = conn.cursor()
    params = []
    where_clauses = []
    
    if user_id is not None:
        where_clauses.append("""
            (j.UserID = ? OR (j.DepartmentID IS NOT NULL AND j.DepartmentID IN (
                SELECT DepartmentID FROM dbo.UserDepartmentRoles WHERE UserID = ? AND IsActive = 1
            )))
        """)
        params.extend([user_id, user_id])
        
    if department_id is not None:
        where_clauses.append("j.DepartmentID = ?")
        params.append(department_id)
        
    if status is not None:
        where_clauses.append("j.Status = ?")
        params.append(status)
        
    where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""
    query = f"SELECT COUNT(*) FROM dbo.IngestionJobs j {where_sql}"
    cursor.execute(query, params)
    count = cursor.fetchone()[0] or 0
    conn.close()
    return count

def save_schema_mapping(department_id, data_type_name, mapping_name, source_columns, 
                        target_fields, transformation_rules=None, version=1, 
                        is_approved=False, created_by=None):
    """Lưu cấu hình ánh xạ cột nguồn sang trường đích (SchemaMappings)"""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        source_cols_json = json.dumps(source_columns, ensure_ascii=False) if isinstance(source_columns, (list, dict)) else str(source_columns)
        target_fields_json = json.dumps(target_fields, ensure_ascii=False) if isinstance(target_fields, (list, dict)) else str(target_fields)
        transform_json = json.dumps(transformation_rules, ensure_ascii=False) if transformation_rules else None

        cursor.execute("""
            IF EXISTS (SELECT 1 FROM dbo.SchemaMappings WHERE DepartmentID = ? AND DataTypeName = ? AND Version = ?)
            BEGIN
                UPDATE dbo.SchemaMappings
                SET MappingName = ?, SourceColumnsJSON = ?, TargetFieldsJSON = ?,
                    TransformationRulesJSON = ?, IsApproved = ?, UpdatedAt = GETDATE()
                WHERE DepartmentID = ? AND DataTypeName = ? AND Version = ?;
                SELECT MappingID FROM dbo.SchemaMappings WHERE DepartmentID = ? AND DataTypeName = ? AND Version = ?;
            END
            ELSE
            BEGIN
                INSERT INTO dbo.SchemaMappings (
                    DepartmentID, DataTypeName, MappingName, Version,
                    SourceColumnsJSON, TargetFieldsJSON, TransformationRulesJSON,
                    IsApproved, IsActive, CreatedBy, CreatedAt, UpdatedAt
                )
                OUTPUT INSERTED.MappingID
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, GETDATE(), GETDATE());
            END
        """, (
            department_id, data_type_name, version,
            mapping_name, source_cols_json, target_fields_json, transform_json, 1 if is_approved else 0,
            department_id, data_type_name, version,
            department_id, data_type_name, version,
            department_id, data_type_name, mapping_name, version,
            source_cols_json, target_fields_json, transform_json,
            1 if is_approved else 0, created_by
        ))
        mapping_id = cursor.fetchone()[0]
        conn.commit()
        return mapping_id
    except Exception as e:
        conn.rollback()
        print(f"Lỗi save_schema_mapping: {e}")
        return None
    finally:
        conn.close()

def get_schema_mappings(department_id=None, data_type_name=None, only_approved=True):
    """Lấy danh sách cấu hình ánh xạ schema"""
    conn = get_connection()
    cursor = conn.cursor()
    query = """
        SELECT m.MappingID, m.DepartmentID, d.DepartmentCode, d.DepartmentName,
               m.DataTypeName, m.MappingName, m.Version, m.SourceColumnsJSON,
               m.TargetFieldsJSON, m.TransformationRulesJSON, m.IsApproved, m.IsActive,
               m.CreatedBy, m.CreatedAt, m.UpdatedAt
        FROM dbo.SchemaMappings m
        JOIN dbo.Departments d ON m.DepartmentID = d.DepartmentID
        WHERE m.IsActive = 1
    """
    params = []
    if only_approved:
        query += " AND m.IsApproved = 1"
    if department_id:
        query += " AND m.DepartmentID = ?"
        params.append(department_id)
    if data_type_name:
        query += " AND m.DataTypeName = ?"
        params.append(data_type_name)
    query += " ORDER BY m.DepartmentID, m.DataTypeName, m.Version DESC"
    
    cursor.execute(query, params)
    columns = [col[0] for col in cursor.description]
    rows = cursor.fetchall()
    conn.close()
    result = []
    for row in rows:
        item = dict(zip(columns, row))
        try: item["SourceColumnsJSON"] = json.loads(item["SourceColumnsJSON"])
        except: pass
        try: item["TargetFieldsJSON"] = json.loads(item["TargetFieldsJSON"])
        except: pass
        try: item["TransformationRulesJSON"] = json.loads(item["TransformationRulesJSON"]) if item["TransformationRulesJSON"] else None
        except: pass
        result.append(item)
    return result

def create_department_task(department_id, task_title, task_description=None, job_id=None,
                           assigned_to=None, task_type='DataCorrection', priority='Medium', due_date=None):
    """Tạo công việc cho phòng ban (DepartmentTasks)"""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            INSERT INTO dbo.DepartmentTasks (
                DepartmentID, JobID, AssignedTo, TaskTitle, TaskDescription,
                TaskType, Priority, Status, DueDate, CreatedAt
            )
            OUTPUT INSERTED.TaskID
            VALUES (?, ?, ?, ?, ?, ?, ?, 'Pending', ?, GETDATE())
        """, (department_id, job_id, assigned_to, task_title, task_description, task_type, priority, due_date))
        task_id = cursor.fetchone()[0]
        conn.commit()
        return task_id
    except Exception as e:
        conn.rollback()
        print(f"Lỗi create_department_task: {e}")
        return None
    finally:
        conn.close()

def create_exception_record(job_id, row_index, raw_data, error_type, error_message, error_field=None):
    """Lưu bản ghi lỗi hoặc ngoại lệ vào ExceptionRecords (bảo toàn dữ liệu nguồn)"""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        raw_json = json.dumps(raw_data, ensure_ascii=False) if isinstance(raw_data, (dict, list)) else str(raw_data)
        cursor.execute("""
            INSERT INTO dbo.ExceptionRecords (
                JobID, RowIndex, RawDataJSON, ErrorField, ErrorType, ErrorMessage,
                ResolutionStatus, CreatedAt
            )
            OUTPUT INSERTED.ExceptionID
            VALUES (?, ?, ?, ?, ?, ?, 'Unresolved', GETDATE())
        """, (job_id, row_index, raw_json, error_field, error_type, error_message))
        exception_id = cursor.fetchone()[0]
        conn.commit()
        return exception_id
    except Exception as e:
        conn.rollback()
        print(f"Lỗi create_exception_record: {e}")
        return None
    finally:
        conn.close()

def get_exception_records_by_job(job_id, limit=100, offset=0):
    """Lấy danh sách các bản ghi ngoại lệ của một Job"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT ExceptionID, JobID, RowIndex, RawDataJSON, ErrorField, ErrorType,
               ErrorMessage, ResolutionStatus, CorrectedDataJSON, ResolvedBy, ResolvedAt, CreatedAt
        FROM dbo.ExceptionRecords
        WHERE JobID = ?
        ORDER BY RowIndex ASC
        OFFSET ? ROWS FETCH NEXT ? ROWS ONLY
    """, (job_id, offset, limit))
    columns = [col[0] for col in cursor.description]
    rows = cursor.fetchall()
    conn.close()
    result = []
    for row in rows:
        item = dict(zip(columns, row))
        try: item["RawDataJSON"] = json.loads(item["RawDataJSON"])
        except: pass
        result.append(item)
    return result

def get_exception_records_count(job_id):
    """Đếm tổng số bản ghi ngoại lệ của một Job"""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT COUNT(*) FROM dbo.ExceptionRecords WHERE JobID = ?", (job_id,))
        count = cursor.fetchone()[0]
        return count
    finally:
        conn.close()

def delete_exception_records_by_job(job_id):
    """Xóa các bản ghi ngoại lệ cũ của một Job khi thực hiện validate lại (chống duplicate)"""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("DELETE FROM dbo.ExceptionRecords WHERE JobID = ?", (job_id,))
        deleted_count = cursor.rowcount
        conn.commit()
        return deleted_count
    except Exception as e:
        conn.rollback()
        print(f"Lỗi delete_exception_records_by_job: {e}")
        return 0
    finally:
        conn.close()

def create_exception_records_batch(job_id, items):
    """Lưu nhiều bản ghi lỗi/ngoại lệ theo lô (batch) trong một giao dịch an toàn"""
    if not items:
        return 0
    conn = get_connection()
    cursor = conn.cursor()
    try:
        insert_sql = """
            INSERT INTO dbo.ExceptionRecords (
                JobID, RowIndex, RawDataJSON, ErrorField, ErrorType, ErrorMessage,
                ResolutionStatus, CreatedAt
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, GETDATE())
        """
        params_list = []
        for it in items:
            raw_json = json.dumps(it.get("raw_data", {}), ensure_ascii=False) if isinstance(it.get("raw_data"), (dict, list)) else str(it.get("raw_data", ""))
            params_list.append((
                job_id,
                it.get("row_index", 0),
                raw_json,
                it.get("error_field"),
                it.get("error_type", "ValidationFailure"),
                it.get("error_message", ""),
                it.get("resolution_status", "Unresolved")
            ))
        cursor.executemany(insert_sql, params_list)
        inserted_count = cursor.rowcount
        conn.commit()
        return inserted_count
    except Exception as e:
        conn.rollback()
        print(f"Lỗi create_exception_records_batch: {e}")
        return 0
    finally:
        conn.close()

def get_latest_approved_schema_mapping(department_id, data_type_name):
    """Lấy cấu hình ánh xạ đã được phê duyệt mới nhất cho phòng ban và loại dữ liệu"""
    mappings = get_schema_mappings(department_id=department_id, data_type_name=data_type_name, only_approved=True)
    return mappings[0] if mappings else None

def save_validation_results_atomic(job_id, status, total_records, valid_records, exception_records_count, exception_items):
    """
    Cập nhật kết quả validation và thay thế ngoại lệ nguyên tử (atomic transaction):
    1. Xóa các ngoại lệ cũ của Job trong cùng transaction.
    2. Chèn danh sách ngoại lệ mới nếu có.
    3. Cập nhật IngestionJobs (Status, TotalRecords, ValidRecords, ExceptionRecords).
    Nếu bất kỳ thao tác nào gặp lỗi -> conn.rollback(), toàn bộ dữ liệu ngoại lệ và trạng thái cũ được giữ nguyên!
    Nếu thành công -> conn.commit().
    """
    conn = get_connection()
    cursor = conn.cursor()
    try:
        # Bước 1: Xóa ngoại lệ cũ
        cursor.execute("DELETE FROM dbo.ExceptionRecords WHERE JobID = ?", (job_id,))

        # Bước 2: Chèn danh sách ngoại lệ mới
        if exception_items:
            insert_sql = """
                INSERT INTO dbo.ExceptionRecords (
                    JobID, RowIndex, RawDataJSON, ErrorField, ErrorType, ErrorMessage,
                    ResolutionStatus, CreatedAt
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, GETDATE())
            """
            params_list = []
            for it in exception_items:
                raw_json = json.dumps(it.get("raw_data", {}), ensure_ascii=False) if isinstance(it.get("raw_data"), (dict, list)) else str(it.get("raw_data", ""))
                params_list.append((
                    job_id,
                    it.get("row_index", 0),
                    raw_json,
                    it.get("error_field"),
                    it.get("error_type", "ValidationFailure"),
                    it.get("error_message", ""),
                    it.get("resolution_status", "Unresolved")
                ))
            cursor.executemany(insert_sql, params_list)

        # Bước 3: Cập nhật IngestionJobs
        update_job_sql = """
            UPDATE dbo.IngestionJobs
            SET Status = ?, TotalRecords = ?, ValidRecords = ?, ExceptionRecords = ?
            WHERE JobID = ?
        """
        cursor.execute(update_job_sql, (status, total_records, valid_records, exception_records_count, job_id))

        conn.commit()
        return True
    except Exception as e:
        conn.rollback()
        print(f"Lỗi save_validation_results_atomic: {e}")
        raise e
    finally:
        conn.close()

def create_approval_request(department_id, action_type, action_details, requested_by, job_id=None, reason=None):
    """Tạo yêu cầu phê duyệt hành động nhạy cảm (ApprovalRequests)"""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        details_json = json.dumps(action_details, ensure_ascii=False) if isinstance(action_details, (dict, list)) else str(action_details)
        cursor.execute("""
            INSERT INTO dbo.ApprovalRequests (
                JobID, DepartmentID, ActionType, ActionDetailsJSON, RequestedBy,
                Reason, Status, RequestedAt
            )
            OUTPUT INSERTED.ApprovalID
            VALUES (?, ?, ?, ?, ?, ?, 'Pending', GETDATE())
        """, (job_id, department_id, action_type, details_json, requested_by, reason))
        approval_id = cursor.fetchone()[0]
        conn.commit()
        return approval_id
    except Exception as e:
        conn.rollback()
        print(f"Lỗi create_approval_request: {e}")
        return None
    finally:
        conn.close()

def decide_approval_request(approval_id, approved_by, is_approved, comments=None):
    """Duyệt hoặc từ chối yêu cầu phê duyệt (ApprovalRequests)"""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        new_status = 'Approved' if is_approved else 'Rejected'
        cursor.execute("""
            UPDATE dbo.ApprovalRequests
            SET Status = ?, 
                ApprovedBy = ?, 
                Comments = ?, 
                Reason = CASE WHEN ? = 'Rejected' AND (? IS NOT NULL) THEN ? ELSE Reason END,
                DecidedAt = GETDATE()
            WHERE ApprovalID = ? AND Status = 'Pending'
        """, (new_status, approved_by, comments, new_status, comments, comments, approval_id))
        rows_affected = cursor.rowcount
        conn.commit()
        return rows_affected > 0
    except Exception as e:
        conn.rollback()
        print(f"Lỗi decide_approval_request: {e}")
        return False
    finally:
        conn.close()

def log_audit_action(actor_id=None, actor_type='User', department_id=None, action_name='',
                     target_entity=None, target_id=None, details=None, ip_address=None,
                     status='Success', execution_time_ms=None):
    """
    Ghi nhật ký kiểm toán (AuditLogs).
    BẢO MẬT: Tuyệt đối không lưu mật khẩu, API keys, hoặc dữ liệu nhạy cảm.
    """
    conn = get_connection()
    cursor = conn.cursor()
    try:
        details_str = None
        if details:
            if isinstance(details, (dict, list)):
                safe_details = details.copy() if isinstance(details, dict) else details
                if isinstance(safe_details, dict):
                    for k in list(safe_details.keys()):
                        k_lower = k.lower()
                        if any(kw in k_lower for kw in ['password', 'secret', 'token', 'key', 'credential']):
                            safe_details[k] = '***MASKED***'
                        elif any(kw in k_lower for kw in ['phone', 'sdt', 'cccd', 'cmnd', 'ssn']):
                            val = str(safe_details[k])
                            if len(val) > 4:
                                safe_details[k] = val[:3] + "****" + val[-2:]
                            else:
                                safe_details[k] = "***"
                details_str = json.dumps(safe_details, ensure_ascii=False)
            else:
                details_str = str(details)[:4000]

        cursor.execute("""
            INSERT INTO dbo.AuditLogs (
                ActorID, ActorType, DepartmentID, ActionName, TargetEntity,
                TargetID, DetailsJSON, IPAddress, Status, ExecutionTimeMs, Timestamp
            )
            OUTPUT INSERTED.AuditID
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, GETDATE())
        """, (actor_id, actor_type, department_id, action_name, target_entity, str(target_id) if target_id else None,
              details_str, ip_address, status, execution_time_ms))
        audit_id = cursor.fetchone()[0]
        conn.commit()
        return audit_id
    except Exception as e:
        conn.rollback()
        print(f"Lỗi log_audit_action: {e}")
        return None
    finally:
        conn.close()

def create_connector_config(connector_code, connector_name, connector_type, target_system,
                            department_id=None, base_url=None, auth_type='BearerToken',
                            secret_reference_key=None, headers=None, is_enabled=False,
                            timeout_seconds=30, max_retries=3):
    """Cấu hình tích hợp hệ thống ngoài (ConnectorConfigs)"""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        headers_str = json.dumps(headers, ensure_ascii=False) if headers else None
        cursor.execute("""
            IF EXISTS (SELECT 1 FROM dbo.ConnectorConfigs WHERE ConnectorCode = ?)
            BEGIN
                UPDATE dbo.ConnectorConfigs
                SET ConnectorName = ?, ConnectorType = ?, DepartmentID = ?, TargetSystem = ?,
                    BaseURL = ?, AuthType = ?, SecretReferenceKey = ?, HeadersJSON = ?,
                    IsEnabled = ?, TimeoutSeconds = ?, MaxRetries = ?, UpdatedAt = GETDATE()
                WHERE ConnectorCode = ?;
                SELECT ConnectorID FROM dbo.ConnectorConfigs WHERE ConnectorCode = ?;
            END
            ELSE
            BEGIN
                INSERT INTO dbo.ConnectorConfigs (
                    ConnectorCode, ConnectorName, ConnectorType, DepartmentID, TargetSystem,
                    BaseURL, AuthType, SecretReferenceKey, HeadersJSON, IsEnabled,
                    TimeoutSeconds, MaxRetries, CreatedAt, UpdatedAt
                )
                OUTPUT INSERTED.ConnectorID
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, GETDATE(), GETDATE());
            END
        """, (
            connector_code,
            connector_name, connector_type, department_id, target_system,
            base_url, auth_type, secret_reference_key, headers_str, 1 if is_enabled else 0,
            timeout_seconds, max_retries, connector_code, connector_code,
            connector_code, connector_name, connector_type, department_id, target_system,
            base_url, auth_type, secret_reference_key, headers_str, 1 if is_enabled else 0,
            timeout_seconds, max_retries
        ))
        connector_id = cursor.fetchone()[0]
        conn.commit()
        return connector_id
    except Exception as e:
        conn.rollback()
        print(f"Lỗi create_connector_config: {e}")
        return None
    finally:
        conn.close()

def get_connector_config(connector_code):
    """Lấy cấu hình connector theo mã"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT ConnectorID, ConnectorCode, ConnectorName, ConnectorType, DepartmentID,
               TargetSystem, BaseURL, AuthType, SecretReferenceKey, HeadersJSON,
               IsEnabled, TimeoutSeconds, MaxRetries, CreatedAt, UpdatedAt
        FROM dbo.ConnectorConfigs
        WHERE ConnectorCode = ?
    """, (connector_code,))
    row = cursor.fetchone()
    if not row:
        conn.close()
        return None
    columns = [col[0] for col in cursor.description]
    conn.close()
    item = dict(zip(columns, row))
    try: item["HeadersJSON"] = json.loads(item["HeadersJSON"]) if item["HeadersJSON"] else None
    except: pass
    return item

def log_external_sync(connector_id, idempotency_key, target_system, action_name,
                      job_id=None, payload_hash=None, http_status=None, status='Pending',
                      error_message=None, execution_time_ms=None):
    """Ghi nhật ký đồng bộ ngoài vào ExternalSyncLogs (chống gửi trùng bằng IdempotencyKey)"""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            INSERT INTO dbo.ExternalSyncLogs (
                ConnectorID, JobID, IdempotencyKey, TargetSystem, ActionName,
                PayloadHash, HTTPStatus, Status, ErrorMessage, ExecutionTimeMs, SyncedAt
            )
            OUTPUT INSERTED.SyncLogID
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, GETDATE())
        """, (connector_id, job_id, idempotency_key, target_system, action_name,
              payload_hash, http_status, status, error_message, execution_time_ms))
        sync_log_id = cursor.fetchone()[0]
        conn.commit()
        return sync_log_id
    except Exception as e:
        conn.rollback()
        print(f"Lỗi log_external_sync: {e}")
        return None
    finally:
        conn.close()


# --- PHẦN 8: TRUY VẤN DỮ LIỆU NGHIỆP VỤ GIAI ĐOẠN 5 ---

def get_admissions_leads_by_job(job_id):
    """Lấy danh sách hồ sơ tuyển sinh đã nhập từ một Job"""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT LeadID, FullName, Phone, Email, HighSchool, Province, InterestedMajor,
                   GPA_Score, Source, SourceJobID, SourceRowIndex, RecordFingerprint, CreatedAt
            FROM dbo.Admissions_Leads
            WHERE SourceJobID = ?
            ORDER BY SourceRowIndex ASC
        """, (job_id,))
        columns = [col[0] for col in cursor.description]
        rows = cursor.fetchall()
        return [dict(zip(columns, row)) for row in rows]
    finally:
        conn.close()

def get_finance_transactions_by_job(job_id):
    """Lấy danh sách giao dịch tài vụ từ một Job"""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT TransactionID, StudentID, Amount, TransactionDate, BankReferenceCode,
                   TransferContent, Semester, ReconciliationStatus, SourceJobID, SourceRowIndex,
                   RecordFingerprint, CreatedAt
            FROM dbo.Finance_Transactions
            WHERE SourceJobID = ?
            ORDER BY SourceRowIndex ASC
        """, (job_id,))
        columns = [col[0] for col in cursor.description]
        rows = cursor.fetchall()
        return [dict(zip(columns, row)) for row in rows]
    finally:
        conn.close()

def get_grade_proposals_by_job(job_id):
    """Lấy danh sách đề xuất điểm đào tạo từ một Job"""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT ProposalID, StudentID, CourseCode, ClassSection, AttendanceScore,
                   MidtermScore, FinalScore, TotalScore, LetterGrade, Semester,
                   ApprovalStatus, ApprovalID, SourceJobID, SourceRowIndex, CreatedAt
            FROM dbo.Academic_GradeProposals
            WHERE SourceJobID = ?
            ORDER BY SourceRowIndex ASC
        """, (job_id,))
        columns = [col[0] for col in cursor.description]
        rows = cursor.fetchall()
        return [dict(zip(columns, row)) for row in rows]
    finally:
        conn.close()

def get_student_affairs_records_by_job(job_id):
    """Lấy danh sách bản ghi công tác sinh viên từ một Job"""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT RecordID, StudentID, Semester, AcademicScore, TrainingScore,
                   ScholarshipLevel, DisciplinaryStatus, EligibilityStatus,
                   ReviewStatus, SourceJobID, SourceRowIndex, CreatedAt
            FROM dbo.StudentAffairs_Records
            WHERE SourceJobID = ?
            ORDER BY SourceRowIndex ASC
        """, (job_id,))
        columns = [col[0] for col in cursor.description]
        rows = cursor.fetchall()
        return [dict(zip(columns, row)) for row in rows]
    finally:
        conn.close()

def get_department_tasks_by_job(job_id):
    """Lấy danh sách tác vụ phòng ban phát sinh từ một Job"""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT TaskID, DepartmentID, JobID, AssignedTo, TaskTitle, TaskDescription,
                   TaskType, Priority, Status, DueDate, CreatedAt, CompletedAt
            FROM dbo.DepartmentTasks
            WHERE JobID = ?
            ORDER BY TaskID ASC
        """, (job_id,))
        columns = [col[0] for col in cursor.description]
        rows = cursor.fetchall()
        return [dict(zip(columns, row)) for row in rows]
    finally:
        conn.close()

def get_approval_requests_by_job(job_id):
    """Lấy danh sách yêu cầu phê duyệt phát sinh từ một Job kèm thông tin người yêu cầu và người duyệt"""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT ar.ApprovalID, ar.JobID, ar.DepartmentID, d.DepartmentCode, d.DepartmentName,
                   ar.ActionType, ar.ActionDetailsJSON, ar.RequestedBy, u_req.Username AS RequesterUsername,
                   u_req.FullName AS RequesterFullName, ar.ApprovedBy, u_app.Username AS ApproverUsername,
                   u_app.FullName AS ApproverFullName, ar.Reason, ar.Status, ar.Comments,
                   ar.RequestedAt, ar.DecidedAt
            FROM dbo.ApprovalRequests ar
            LEFT JOIN dbo.Departments d ON ar.DepartmentID = d.DepartmentID
            LEFT JOIN dbo.Users u_req ON ar.RequestedBy = u_req.UserID
            LEFT JOIN dbo.Users u_app ON ar.ApprovedBy = u_app.UserID
            WHERE ar.JobID = ?
            ORDER BY ar.ApprovalID ASC
        """, (job_id,))
        columns = [col[0] for col in cursor.description]
        rows = cursor.fetchall()
        result = []
        for row in rows:
            item = dict(zip(columns, row))
            try:
                item["ActionDetailsJSON"] = json.loads(item["ActionDetailsJSON"]) if item["ActionDetailsJSON"] else None
            except: pass
            result.append(item)
        return result
    finally:
        conn.close()


# --- PHẦN 9: HELPER PHÂN QUYỀN, PHÊ DUYỆT & KIỂM TOÁN (GIAI ĐOẠN 7) ---

def get_user_by_id(user_id):
    """Lấy thông tin người dùng theo UserID"""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT UserID, Username, Email, FullName, Role, Avatar FROM dbo.Users WHERE UserID = ?", (user_id,))
        row = cursor.fetchone()
        if not row:
            return None
        columns = [col[0] for col in cursor.description]
        return dict(zip(columns, row))
    finally:
        conn.close()

def deactivate_user_department_role(user_id, department_id, role_name=None):
    """Thu hồi / vô hiệu hóa vai trò của người dùng trong phòng ban (phục vụ kiểm thử thu hồi quyền)"""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        if role_name:
            cursor.execute("""
                UPDATE dbo.UserDepartmentRoles
                SET IsActive = 0
                WHERE UserID = ? AND DepartmentID = ? AND RoleName = ?
            """, (user_id, department_id, role_name))
        else:
            cursor.execute("""
                UPDATE dbo.UserDepartmentRoles
                SET IsActive = 0
                WHERE UserID = ? AND DepartmentID = ?
            """, (user_id, department_id))
        count = cursor.rowcount
        conn.commit()
        return count
    except Exception as e:
        conn.rollback()
        print(f"Lỗi deactivate_user_department_role: {e}")
        return 0
    finally:
        conn.close()

def get_user_department_role_level(user_id, department_id):
    """
    Lấy danh sách các vai trò đang hoạt động của người dùng trong một phòng ban cụ thể.
    Trả về danh sách tên vai trò: ['Manager'], ['Officer'], ['Viewer'], hoặc []
    """
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT RoleName 
            FROM dbo.UserDepartmentRoles 
            WHERE UserID = ? AND DepartmentID = ? AND IsActive = 1
        """, (user_id, department_id))
        rows = cursor.fetchall()
        return [row[0] for row in rows]
    finally:
        conn.close()

def get_approval_request(approval_id):
    """Lấy chi tiết một yêu cầu phê duyệt kèm thông tin phòng ban, người đề nghị và người duyệt"""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT ar.ApprovalID, ar.JobID, ar.DepartmentID, d.DepartmentCode, d.DepartmentName,
                   ar.ActionType, ar.ActionDetailsJSON, ar.RequestedBy, u_req.Username AS RequesterUsername,
                   u_req.FullName AS RequesterFullName, ar.ApprovedBy, u_app.Username AS ApproverUsername,
                   u_app.FullName AS ApproverFullName, ar.Reason, ar.Status, ar.Comments,
                   ar.RequestedAt, ar.DecidedAt
            FROM dbo.ApprovalRequests ar
            JOIN dbo.Departments d ON ar.DepartmentID = d.DepartmentID
            JOIN dbo.Users u_req ON ar.RequestedBy = u_req.UserID
            LEFT JOIN dbo.Users u_app ON ar.ApprovedBy = u_app.UserID
            WHERE ar.ApprovalID = ?
        """, (approval_id,))
        row = cursor.fetchone()
        if not row:
            return None
        columns = [col[0] for col in cursor.description]
        item = dict(zip(columns, row))
        try:
            item["ActionDetailsJSON"] = json.loads(item["ActionDetailsJSON"]) if item["ActionDetailsJSON"] else None
        except Exception:
            pass
        return item
    finally:
        conn.close()

def get_approval_requests(department_ids=None, status=None, limit=20, offset=0, user_id=None, as_admin=False, job_id=None, dataset_id=None):
    """
    Lấy danh sách yêu cầu phê duyệt có phân trang và bộ lọc.
    Nếu as_admin=True: lấy theo department_ids (nếu có lọc) hoặc tất cả.
    Nếu as_admin=False: chỉ lấy các yêu cầu thuộc department_ids được phép hoặc do user_id đề nghị.
    Nếu job_id được truyền: lọc theo JobID cụ thể.
    Nếu dataset_id được truyền: ánh xạ theo SocialDatasetID trong IngestionJobs hoặc dataset_id trong JSON.
    """
    conn = get_connection()
    cursor = conn.cursor()
    try:
        where_clauses = []
        params = []

        if not as_admin:
            if department_ids and user_id:
                placeholders = ','.join(['?'] * len(department_ids))
                where_clauses.append(f"(ar.DepartmentID IN ({placeholders}) OR ar.RequestedBy = ?)")
                params.extend(department_ids)
                params.append(user_id)
            elif department_ids:
                placeholders = ','.join(['?'] * len(department_ids))
                where_clauses.append(f"ar.DepartmentID IN ({placeholders})")
                params.extend(department_ids)
            elif user_id:
                where_clauses.append("ar.RequestedBy = ?")
                params.append(user_id)
            else:
                return {"total": 0, "items": []}
        else:
            if department_ids:
                placeholders = ','.join(['?'] * len(department_ids))
                where_clauses.append(f"ar.DepartmentID IN ({placeholders})")
                params.extend(department_ids)

        if status:
            where_clauses.append("ar.Status = ?")
            params.append(status)

        if job_id:
            where_clauses.append("ar.JobID = ?")
            params.append(job_id)
        elif dataset_id is not None:
            cursor.execute("SELECT JobID FROM dbo.IngestionJobs WHERE SocialDatasetID = ?", (dataset_id,))
            linked_jobs = [r[0] for r in cursor.fetchall()]
            ds_pattern_space = f'%"dataset_id": {dataset_id}%'
            ds_pattern_tight = f'%"dataset_id":{dataset_id}%'
            if linked_jobs:
                job_ph = ','.join(['?'] * len(linked_jobs))
                where_clauses.append(f"(ar.JobID IN ({job_ph}) OR ar.ActionDetailsJSON LIKE ? OR ar.ActionDetailsJSON LIKE ?)")
                params.extend(linked_jobs)
                params.extend([ds_pattern_space, ds_pattern_tight])
            else:
                where_clauses.append("(ar.ActionDetailsJSON LIKE ? OR ar.ActionDetailsJSON LIKE ?)")
                params.extend([ds_pattern_space, ds_pattern_tight])

        where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""

        # Đếm tổng
        count_sql = f"SELECT COUNT(*) FROM dbo.ApprovalRequests ar {where_sql}"
        cursor.execute(count_sql, params)
        total = cursor.fetchone()[0]

        # Truy vấn phân trang
        query = f"""
            SELECT ar.ApprovalID, ar.JobID, ar.DepartmentID, d.DepartmentCode, d.DepartmentName,
                   ar.ActionType, ar.ActionDetailsJSON, ar.RequestedBy, u_req.Username AS RequesterUsername,
                   u_req.FullName AS RequesterFullName, ar.ApprovedBy, u_app.Username AS ApproverUsername,
                   u_app.FullName AS ApproverFullName, ar.Reason, ar.Status, ar.Comments,
                   ar.RequestedAt, ar.DecidedAt
            FROM dbo.ApprovalRequests ar
            JOIN dbo.Departments d ON ar.DepartmentID = d.DepartmentID
            JOIN dbo.Users u_req ON ar.RequestedBy = u_req.UserID
            LEFT JOIN dbo.Users u_app ON ar.ApprovedBy = u_app.UserID
            {where_sql}
            ORDER BY ar.ApprovalID DESC
            OFFSET ? ROWS FETCH NEXT ? ROWS ONLY
        """
        params_page = list(params) + [offset, limit]
        cursor.execute(query, params_page)
        columns = [col[0] for col in cursor.description]
        rows = cursor.fetchall()
        items = []
        for row in rows:
            it = dict(zip(columns, row))
            try:
                it["ActionDetailsJSON"] = json.loads(it["ActionDetailsJSON"]) if it["ActionDetailsJSON"] else None
            except Exception:
                pass
            items.append(it)
        return {"total": total, "items": items}
    finally:
        conn.close()

def cancel_approval_request(approval_id, cancelled_by, comments=None):
    """Hủy yêu cầu phê duyệt đang chờ (Chỉ người đề nghị hoặc Admin mới được hủy)"""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            UPDATE dbo.ApprovalRequests
            SET Status = 'Cancelled', ApprovedBy = ?, Comments = ?, DecidedAt = GETDATE()
            WHERE ApprovalID = ? AND Status = 'Pending'
        """, (cancelled_by, comments or 'Người dùng đã hủy yêu cầu', approval_id))
        rows_affected = cursor.rowcount
        conn.commit()
        return rows_affected > 0
    except Exception as e:
        conn.rollback()
        print(f"Lỗi cancel_approval_request: {e}")
        return False
    finally:
        conn.close()

def get_department_task(task_id):
    """Lấy chi tiết một tác vụ phòng ban kèm thông tin phòng ban và người được phân công"""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT dt.TaskID, dt.DepartmentID, d.DepartmentCode, d.DepartmentName,
                   dt.JobID, dt.AssignedTo, u.Username AS AssigneeUsername, u.FullName AS AssigneeFullName,
                   dt.TaskTitle, dt.TaskDescription, dt.TaskType, dt.Priority, dt.Status,
                   dt.DueDate, dt.CreatedAt, dt.CompletedAt
            FROM dbo.DepartmentTasks dt
            JOIN dbo.Departments d ON dt.DepartmentID = d.DepartmentID
            LEFT JOIN dbo.Users u ON dt.AssignedTo = u.UserID
            WHERE dt.TaskID = ?
        """, (task_id,))
        row = cursor.fetchone()
        if not row:
            return None
        columns = [col[0] for col in cursor.description]
        return dict(zip(columns, row))
    finally:
        conn.close()

def get_department_tasks(department_ids=None, status=None, assigned_to=None, job_id=None, limit=20, offset=0, as_admin=False):
    """Lấy danh sách tác vụ phòng ban có phân trang và bộ lọc quyền"""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        where_clauses = []
        params = []

        if not as_admin:
            if department_ids:
                placeholders = ','.join(['?'] * len(department_ids))
                where_clauses.append(f"dt.DepartmentID IN ({placeholders})")
                params.extend(department_ids)
            else:
                return {"total": 0, "items": []}
        else:
            if department_ids:
                placeholders = ','.join(['?'] * len(department_ids))
                where_clauses.append(f"dt.DepartmentID IN ({placeholders})")
                params.extend(department_ids)

        if status:
            where_clauses.append("dt.Status = ?")
            params.append(status)

        if assigned_to is not None:
            where_clauses.append("dt.AssignedTo = ?")
            params.append(assigned_to)

        if job_id is not None:
            where_clauses.append("dt.JobID = ?")
            params.append(job_id)

        where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""

        # Đếm tổng
        count_sql = f"SELECT COUNT(*) FROM dbo.DepartmentTasks dt {where_sql}"
        cursor.execute(count_sql, params)
        total = cursor.fetchone()[0]

        query = f"""
            SELECT dt.TaskID, dt.DepartmentID, d.DepartmentCode, d.DepartmentName,
                   dt.JobID, dt.AssignedTo, u.Username AS AssigneeUsername, u.FullName AS AssigneeFullName,
                   dt.TaskTitle, dt.TaskDescription, dt.TaskType, dt.Priority, dt.Status,
                   dt.DueDate, dt.CreatedAt, dt.CompletedAt
            FROM dbo.DepartmentTasks dt
            JOIN dbo.Departments d ON dt.DepartmentID = d.DepartmentID
            LEFT JOIN dbo.Users u ON dt.AssignedTo = u.UserID
            {where_sql}
            ORDER BY dt.TaskID DESC
            OFFSET ? ROWS FETCH NEXT ? ROWS ONLY
        """
        params_page = list(params) + [offset, limit]
        cursor.execute(query, params_page)
        columns = [col[0] for col in cursor.description]
        rows = cursor.fetchall()
        return {"total": total, "items": [dict(zip(columns, row)) for row in rows]}
    finally:
        conn.close()

def assign_department_task(task_id, assigned_to):
    """Phân công người thực hiện tác vụ phòng ban"""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            UPDATE dbo.DepartmentTasks
            SET AssignedTo = ?
            WHERE TaskID = ?
        """, (assigned_to, task_id))
        rows_affected = cursor.rowcount
        conn.commit()
        return rows_affected > 0
    except Exception as e:
        conn.rollback()
        print(f"Lỗi assign_department_task: {e}")
        return False
    finally:
        conn.close()

def update_department_task_status(task_id, new_status):
    """Cập nhật trạng thái tác vụ phòng ban (Pending, InProgress, Completed, Cancelled)"""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            UPDATE dbo.DepartmentTasks
            SET Status = ?, CompletedAt = (CASE WHEN ? = 'Completed' THEN GETDATE() ELSE CompletedAt END)
            WHERE TaskID = ?
        """, (new_status, new_status, task_id))
        rows_affected = cursor.rowcount
        conn.commit()
        return rows_affected > 0
    except Exception as e:
        conn.rollback()
        print(f"Lỗi update_department_task_status: {e}")
        return False
    finally:
        conn.close()

def get_audit_logs(department_id=None, action_name=None, actor_id=None, status=None, limit=50, offset=0):
    """Truy xuất nhật ký kiểm toán hệ thống (AuditLogs) - Dành riêng cho quản trị viên"""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        where_clauses = []
        params = []

        if department_id:
            where_clauses.append("al.DepartmentID = ?")
            params.append(department_id)
        if action_name:
            where_clauses.append("al.ActionName = ?")
            params.append(action_name)
        if actor_id:
            where_clauses.append("al.ActorID = ?")
            params.append(actor_id)
        if status:
            where_clauses.append("al.Status = ?")
            params.append(status)

        where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""

        count_sql = f"SELECT COUNT(*) FROM dbo.AuditLogs al {where_sql}"
        cursor.execute(count_sql, params)
        total = cursor.fetchone()[0]

        query = f"""
            SELECT al.AuditID, al.ActorID, u.Username AS ActorUsername, u.FullName AS ActorFullName,
                   al.ActorType, al.DepartmentID, d.DepartmentCode, d.DepartmentName,
                   al.ActionName, al.TargetEntity, al.TargetID, al.DetailsJSON,
                   al.IPAddress, al.Status, al.ExecutionTimeMs, al.Timestamp
            FROM dbo.AuditLogs al
            LEFT JOIN dbo.Users u ON al.ActorID = u.UserID
            LEFT JOIN dbo.Departments d ON al.DepartmentID = d.DepartmentID
            {where_sql}
            ORDER BY al.AuditID DESC
            OFFSET ? ROWS FETCH NEXT ? ROWS ONLY
        """
        params_page = list(params) + [offset, limit]
        cursor.execute(query, params_page)
        columns = [col[0] for col in cursor.description]
        rows = cursor.fetchall()
        items = []
        for row in rows:
            it = dict(zip(columns, row))
            try:
                it["DetailsJSON"] = json.loads(it["DetailsJSON"]) if it["DetailsJSON"] else None
            except Exception:
                pass
            items.append(it)
        return {"total": total, "items": items}
    finally:
        conn.close()


# ── PHẦN 10: HELPER EXTERNAL INTEGRATION GATEWAY (GIAI ĐOẠN 8) ────────────────

def get_connector_config_by_id(connector_id: int):
    """Lấy cấu hình connector theo ConnectorID"""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT c.ConnectorID, c.ConnectorCode, c.ConnectorName, c.ConnectorType, c.DepartmentID,
                   d.DepartmentCode, d.DepartmentName, c.TargetSystem, c.BaseURL, c.AuthType,
                   c.SecretReferenceKey, c.HeadersJSON, c.IsEnabled, c.TimeoutSeconds,
                   c.MaxRetries, c.CreatedAt, c.UpdatedAt
            FROM dbo.ConnectorConfigs c
            LEFT JOIN dbo.Departments d ON c.DepartmentID = d.DepartmentID
            WHERE c.ConnectorID = ?
        """, (connector_id,))
        row = cursor.fetchone()
        if not row:
            return None
        columns = [col[0] for col in cursor.description]
        item = dict(zip(columns, row))
        try:
            item["HeadersJSON"] = json.loads(item["HeadersJSON"]) if item["HeadersJSON"] else None
        except Exception:
            pass
        return item
    finally:
        conn.close()

def list_connector_configs(department_id=None, is_enabled=None, connector_type=None):
    """Liệt kê danh sách connector configs với các bộ lọc"""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        where_clauses = []
        params = []
        if department_id is not None:
            where_clauses.append("(c.DepartmentID = ? OR c.DepartmentID IS NULL)")
            params.append(department_id)
        if is_enabled is not None:
            where_clauses.append("c.IsEnabled = ?")
            params.append(1 if is_enabled else 0)
        if connector_type:
            where_clauses.append("c.ConnectorType = ?")
            params.append(connector_type)

        where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""
        query = f"""
            SELECT c.ConnectorID, c.ConnectorCode, c.ConnectorName, c.ConnectorType, c.DepartmentID,
                   d.DepartmentCode, d.DepartmentName, c.TargetSystem, c.BaseURL, c.AuthType,
                   c.SecretReferenceKey, c.HeadersJSON, c.IsEnabled, c.TimeoutSeconds,
                   c.MaxRetries, c.CreatedAt, c.UpdatedAt
            FROM dbo.ConnectorConfigs c
            LEFT JOIN dbo.Departments d ON c.DepartmentID = d.DepartmentID
            {where_sql}
            ORDER BY c.ConnectorID ASC
        """
        cursor.execute(query, params)
        columns = [col[0] for col in cursor.description]
        rows = cursor.fetchall()
        items = []
        for r in rows:
            it = dict(zip(columns, r))
            try:
                it["HeadersJSON"] = json.loads(it["HeadersJSON"]) if it["HeadersJSON"] else None
            except Exception:
                pass
            items.append(it)
        return items
    finally:
        conn.close()

def update_connector_config(connector_id: int, **fields):
    """Cập nhật các trường của một connector config"""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        set_clauses = []
        params = []
        for k, v in fields.items():
            if k == "HeadersJSON" and isinstance(v, (dict, list)):
                v = json.dumps(v, ensure_ascii=False)
            if k == "IsEnabled":
                v = 1 if v else 0
            set_clauses.append(f"{k} = ?")
            params.append(v)

        if not set_clauses:
            return False

        set_clauses.append("UpdatedAt = GETDATE()")
        set_sql = ", ".join(set_clauses)
        params.append(connector_id)

        cursor.execute(f"""
            UPDATE dbo.ConnectorConfigs
            SET {set_sql}
            WHERE ConnectorID = ?
        """, params)
        conn.commit()
        return cursor.rowcount > 0
    except Exception as e:
        conn.rollback()
        print(f"Lỗi update_connector_config: {e}")
        return False
    finally:
        conn.close()

def toggle_connector_status(connector_id: int, is_enabled: bool):
    """Bật hoặc tắt trạng thái hoạt động của connector"""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            UPDATE dbo.ConnectorConfigs
            SET IsEnabled = ?, UpdatedAt = GETDATE()
            WHERE ConnectorID = ?
        """, (1 if is_enabled else 0, connector_id))
        conn.commit()
        return cursor.rowcount > 0
    except Exception as e:
        conn.rollback()
        print(f"Lỗi toggle_connector_status: {e}")
        return False
    finally:
        conn.close()

def claim_or_get_external_sync_log(connector_id: int, idempotency_key: str, target_system: str, action_name: str, job_id=None, payload_hash=None):
    """
    Thực hiện khóa nguyên tử (Atomic Lock/Claim) trên SQL Server bằng sp_getapplock để chống gửi trùng lặp tuyệt đối.
    
    Trả về:
        - {"action": "CLAIMED", "sync_log_id": ...} nếu là lượt đồng bộ đầu tiên (được cấp quyền gửi, trạng thái InProgress).
        - {"action": "EXISTS", "sync_log": ...} nếu IdempotencyKey đã tồn tại (Status = Succeeded, InProgress, Failed, v.v.).
        - {"action": "LOCK_TIMEOUT", "sync_log": None} nếu hết thời gian chờ khóa ứng dụng.
    """
    conn = get_connection()
    cursor = conn.cursor()
    lock_resource = f"sync_lock_{idempotency_key}"[:255]
    try:
        # Lấy applock ở cấp độ Session
        cursor.execute("""
            DECLARE @res INT;
            EXEC @res = sp_getapplock @Resource = ?, @LockMode = 'Exclusive', @LockOwner = 'Session', @LockTimeout = 10000;
            SELECT @res;
        """, (lock_resource,))
        lock_res = cursor.fetchone()[0]

        if lock_res < 0:
            return {"action": "LOCK_TIMEOUT", "sync_log_id": None, "error": "Quá thời gian chờ khóa đồng bộ (Lock Timeout)."}

        try:
            # Kiểm tra xem IdempotencyKey đã có trong ExternalSyncLogs chưa
            cursor.execute("""
                SELECT TOP 1 SyncLogID, ConnectorID, JobID, IdempotencyKey, TargetSystem,
                             ActionName, PayloadHash, HTTPStatus, Status, RetryCount,
                             ErrorMessage, ExecutionTimeMs, SyncedAt
                FROM dbo.ExternalSyncLogs
                WHERE IdempotencyKey = ?
                ORDER BY SyncLogID DESC;
            """, (idempotency_key,))
            row = cursor.fetchone()

            if row:
                columns = [col[0] for col in cursor.description]
                existing_log = dict(zip(columns, row))
                conn.commit()
                return {
                    "action": "EXISTS",
                    "sync_log_id": existing_log["SyncLogID"],
                    "sync_log": existing_log
                }
            else:
                # Chưa có: Tạo bản ghi mới ở trạng thái InProgress (Claim)
                cursor.execute("""
                    INSERT INTO dbo.ExternalSyncLogs (
                        ConnectorID, JobID, IdempotencyKey, TargetSystem, ActionName,
                        PayloadHash, HTTPStatus, Status, RetryCount, ErrorMessage, ExecutionTimeMs, SyncedAt
                    )
                    OUTPUT INSERTED.SyncLogID
                    VALUES (?, ?, ?, ?, ?, ?, NULL, 'InProgress', 0, NULL, NULL, GETDATE());
                """, (connector_id, job_id, idempotency_key, target_system, action_name, payload_hash))
                new_id = cursor.fetchone()[0]
                conn.commit()
                return {
                    "action": "CLAIMED",
                    "sync_log_id": new_id,
                    "sync_log": {
                        "SyncLogID": new_id,
                        "ConnectorID": connector_id,
                        "JobID": job_id,
                        "IdempotencyKey": idempotency_key,
                        "TargetSystem": target_system,
                        "ActionName": action_name,
                        "Status": "InProgress",
                        "RetryCount": 0
                    }
                }
        finally:
            try:
                cursor.execute("EXEC sp_releaseapplock @Resource = ?, @LockOwner = 'Session';", (lock_resource,))
                conn.commit()
            except Exception:
                pass
    except Exception as e:
        conn.rollback()
        print(f"Lỗi claim_or_get_external_sync_log: {e}")
        return {"action": "ERROR", "sync_log_id": None, "error": str(e)}
    finally:
        conn.close()

def update_external_sync_log(sync_log_id: int, status: str, http_status=None, error_message=None, execution_time_ms=None, retry_count=None):
    """Cập nhật kết quả đồng bộ vào bản ghi ExternalSyncLogs"""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        set_clauses = ["Status = ?"]
        params = [status]
        if http_status is not None:
            set_clauses.append("HTTPStatus = ?")
            params.append(http_status)
        if error_message is not None:
            set_clauses.append("ErrorMessage = ?")
            params.append(error_message[:4000] if error_message else None)
        if execution_time_ms is not None:
            set_clauses.append("ExecutionTimeMs = ?")
            params.append(execution_time_ms)
        if retry_count is not None:
            set_clauses.append("RetryCount = ?")
            params.append(retry_count)

        set_sql = ", ".join(set_clauses)
        params.append(sync_log_id)

        cursor.execute(f"""
            UPDATE dbo.ExternalSyncLogs
            SET {set_sql}
            WHERE SyncLogID = ?
        """, params)
        conn.commit()
        return cursor.rowcount > 0
    except Exception as e:
        conn.rollback()
        print(f"Lỗi update_external_sync_log: {e}")
        return False
    finally:
        conn.close()

def get_external_sync_log_by_id(sync_log_id: int):
    """Lấy chi tiết một bản ghi ExternalSyncLogs theo SyncLogID"""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT l.SyncLogID, l.ConnectorID, c.ConnectorCode, c.ConnectorName, c.ConnectorType,
                   l.JobID, l.IdempotencyKey, l.TargetSystem, l.ActionName, l.PayloadHash,
                   l.HTTPStatus, l.Status, l.RetryCount, l.ErrorMessage, l.ExecutionTimeMs,
                   l.SyncedAt, c.DepartmentID
            FROM dbo.ExternalSyncLogs l
            LEFT JOIN dbo.ConnectorConfigs c ON l.ConnectorID = c.ConnectorID
            WHERE l.SyncLogID = ?
        """, (sync_log_id,))
        row = cursor.fetchone()
        if not row:
            return None
        columns = [col[0] for col in cursor.description]
        return dict(zip(columns, row))
    finally:
        conn.close()

def get_external_sync_log_by_key(idempotency_key: str):
    """Lấy bản ghi ExternalSyncLogs theo IdempotencyKey"""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT TOP 1 l.SyncLogID, l.ConnectorID, c.ConnectorCode, c.ConnectorName,
                         l.JobID, l.IdempotencyKey, l.TargetSystem, l.ActionName, l.PayloadHash,
                         l.HTTPStatus, l.Status, l.RetryCount, l.ErrorMessage, l.ExecutionTimeMs,
                         l.SyncedAt, c.DepartmentID
            FROM dbo.ExternalSyncLogs l
            LEFT JOIN dbo.ConnectorConfigs c ON l.ConnectorID = c.ConnectorID
            WHERE l.IdempotencyKey = ?
            ORDER BY l.SyncLogID DESC
        """, (idempotency_key,))
        row = cursor.fetchone()
        if not row:
            return None
        columns = [col[0] for col in cursor.description]
        return dict(zip(columns, row))
    finally:
        conn.close()

def get_external_sync_logs(department_id=None, job_id=None, connector_id=None, status=None, limit=20, offset=0):
    """Lấy danh sách nhật ký đồng bộ ngoài phân trang và lọc theo điều kiện"""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        where_clauses = []
        params = []
        if department_id is not None:
            where_clauses.append("(c.DepartmentID = ? OR c.DepartmentID IS NULL)")
            params.append(department_id)
        if job_id is not None:
            where_clauses.append("l.JobID = ?")
            params.append(job_id)
        if connector_id is not None:
            where_clauses.append("l.ConnectorID = ?")
            params.append(connector_id)
        if status:
            where_clauses.append("l.Status = ?")
            params.append(status)

        where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""

        count_sql = f"""
            SELECT COUNT(*)
            FROM dbo.ExternalSyncLogs l
            LEFT JOIN dbo.ConnectorConfigs c ON l.ConnectorID = c.ConnectorID
            {where_sql}
        """
        cursor.execute(count_sql, params)
        total = cursor.fetchone()[0]

        query = f"""
            SELECT l.SyncLogID, l.ConnectorID, c.ConnectorCode, c.ConnectorName, c.ConnectorType,
                   l.JobID, l.IdempotencyKey, l.TargetSystem, l.ActionName, l.PayloadHash,
                   l.HTTPStatus, l.Status, l.RetryCount, l.ErrorMessage, l.ExecutionTimeMs,
                   l.SyncedAt, c.DepartmentID
            FROM dbo.ExternalSyncLogs l
            LEFT JOIN dbo.ConnectorConfigs c ON l.ConnectorID = c.ConnectorID
            {where_sql}
            ORDER BY l.SyncLogID DESC
            OFFSET ? ROWS FETCH NEXT ? ROWS ONLY
        """
        params_page = list(params) + [offset, limit]
        cursor.execute(query, params_page)
        columns = [col[0] for col in cursor.description]
        rows = cursor.fetchall()
        return {"total": total, "items": [dict(zip(columns, r)) for r in rows]}
    finally:
        conn.close()


def get_agent_dashboard_stats(user_id):
    """
    Truy xuất số liệu thống kê tổng quan thực tế cho AI Agent Dashboard theo phân quyền người dùng.
    Không tạo số liệu giả lập / mock.
    """
    conn = get_connection()
    cursor = conn.cursor()
    try:
        # 1. Kiểm tra vai trò hệ thống và phòng ban
        cursor.execute("SELECT Role FROM dbo.Users WHERE UserID = ?", (user_id,))
        u_row = cursor.fetchone()
        is_admin = bool(u_row and str(u_row[0]).lower() == "admin")

        cursor.execute("""
            SELECT DepartmentID, RoleName 
            FROM dbo.UserDepartmentRoles 
            WHERE UserID = ? AND IsActive = 1
        """, (user_id,))
        dept_roles = cursor.fetchall()
        manager_dept_ids = [r[0] for r in dept_roles if str(r[1]).lower() == "manager"]
        all_user_dept_ids = [r[0] for r in dept_roles]

        # 2. Thống kê Jobs theo Status
        job_scope_sql = ""
        job_params = []
        if not is_admin:
            job_scope_sql = """
                WHERE (j.UserID = ? OR (j.DepartmentID IS NOT NULL AND j.DepartmentID IN (
                    SELECT DepartmentID FROM dbo.UserDepartmentRoles WHERE UserID = ? AND IsActive = 1
                )))
            """
            job_params = [user_id, user_id]

        cursor.execute(f"""
            SELECT j.Status, COUNT(*) 
            FROM dbo.IngestionJobs j
            {job_scope_sql}
            GROUP BY j.Status
        """, job_params)
        status_counts = {}
        total_jobs = 0
        for s, count in cursor.fetchall():
            status_counts[s] = count
            total_jobs += count

        # Số job cần người dùng kiểm tra / xử lý
        action_required_statuses = ['NeedsConfirmation', 'Unrecognized', 'MixedDataDetected', 'PartiallyValid']
        jobs_needing_action = sum(status_counts.get(s, 0) for s in action_required_statuses)

        # 3. Thống kê Phê duyệt (ApprovalRequests)
        can_view_approvals = is_admin or len(manager_dept_ids) > 0
        pending_approvals = 0
        recent_approvals = []
        if can_view_approvals:
            appr_params = []
            if is_admin:
                appr_where = "WHERE ar.Status = 'Pending'"
            else:
                placeholders = ','.join(['?'] * len(manager_dept_ids))
                appr_where = f"WHERE ar.Status = 'Pending' AND ar.DepartmentID IN ({placeholders})"
                appr_params.extend(manager_dept_ids)

            cursor.execute(f"""
                SELECT COUNT(*) FROM dbo.ApprovalRequests ar {appr_where}
            """, appr_params)
            pending_approvals = cursor.fetchone()[0] or 0

            appr_list_params = []
            if is_admin:
                appr_list_where = ""
            else:
                placeholders = ','.join(['?'] * len(manager_dept_ids))
                appr_list_where = f"WHERE ar.DepartmentID IN ({placeholders})"
                appr_list_params.extend(manager_dept_ids)

            cursor.execute(f"""
                SELECT TOP 5 ar.ApprovalID, ar.JobID, ar.ActionType, ar.Status, 
                             d.DepartmentName, ar.RequestedAt, u.FullName as RequesterName
                FROM dbo.ApprovalRequests ar
                LEFT JOIN dbo.Departments d ON ar.DepartmentID = d.DepartmentID
                LEFT JOIN dbo.Users u ON ar.RequestedBy = u.UserID
                {appr_list_where}
                ORDER BY ar.ApprovalID DESC
            """, appr_list_params)
            for r in cursor.fetchall():
                recent_approvals.append({
                    "approval_id": r[0],
                    "job_id": r[1],
                    "request_type": r[2],
                    "action_type": r[2],
                    "status": r[3],
                    "department_name": r[4],
                    "created_at": r[5].strftime("%Y-%m-%d %H:%M:%S") if r[5] else None,
                    "requested_at": r[5].strftime("%Y-%m-%d %H:%M:%S") if r[5] else None,
                    "requester_name": r[6]
                })

        # 4. Thống kê Đồng bộ ngoài (ExternalSyncLogs)
        sync_where = ""
        sync_params = []
        if not is_admin and all_user_dept_ids:
            placeholders = ','.join(['?'] * len(all_user_dept_ids))
            sync_where = f"""
                WHERE s.JobID IN (
                    SELECT JobID FROM dbo.IngestionJobs 
                    WHERE DepartmentID IN ({placeholders}) OR UserID = ?
                )
            """
            sync_params.extend(all_user_dept_ids)
            sync_params.append(user_id)
        elif not is_admin and not all_user_dept_ids:
            sync_where = "WHERE s.JobID IN (SELECT JobID FROM dbo.IngestionJobs WHERE UserID = ?)"
            sync_params.append(user_id)

        cursor.execute(f"""
            SELECT s.Status, COUNT(*) 
            FROM dbo.ExternalSyncLogs s
            {sync_where}
            GROUP BY s.Status
        """, sync_params)
        sync_counts = {
            "Succeeded": 0,
            "Failed": 0,
            "UnknownOutcome": 0,
            "InProgress": 0,
            "Pending": 0
        }
        total_syncs = 0
        for s, c in cursor.fetchall():
            sync_counts[s] = c
            total_syncs += c

        recent_syncs = []
        cursor.execute(f"""
            SELECT TOP 5 s.SyncLogID, s.JobID, c.ConnectorName, c.ConnectorType, 
                         s.Status, s.IdempotencyKey, s.SyncedAt, s.ErrorMessage, c.TargetSystem
            FROM dbo.ExternalSyncLogs s
            LEFT JOIN dbo.ConnectorConfigs c ON s.ConnectorID = c.ConnectorID
            {sync_where}
            ORDER BY s.SyncLogID DESC
        """, sync_params)
        for r in cursor.fetchall():
            recent_syncs.append({
                "sync_id": r[0],
                "job_id": r[1],
                "connector_name": r[2],
                "connector_type": r[3],
                "status": r[4],
                "remote_id": r[5],
                "synced_at": r[6].strftime("%Y-%m-%d %H:%M:%S") if r[6] else None,
                "error_message": r[7],
                "target_system": r[8]
            })

        # 5. Lấy 5 Jobs gần nhất
        recent_jobs = []
        cursor.execute(f"""
            SELECT TOP 5 j.JobID, j.FileName, j.Status, j.DetectedDataType, 
                         j.ConfidenceScore, d.DepartmentName, j.CreatedAt,
                         j.TotalRecords, j.ValidRecords, j.ExceptionRecords
            FROM dbo.IngestionJobs j
            LEFT JOIN dbo.Departments d ON j.DepartmentID = d.DepartmentID
            {job_scope_sql}
            ORDER BY j.JobID DESC
        """, job_params)
        for r in cursor.fetchall():
            recent_jobs.append({
                "job_id": r[0],
                "file_name": r[1],
                "status": r[2],
                "detected_data_type": r[3],
                "confidence_score": float(r[4]) if r[4] is not None else None,
                "department_name": r[5],
                "created_at": r[6].strftime("%Y-%m-%d %H:%M:%S") if r[6] else None,
                "total_records": r[7],
                "valid_records": r[8],
                "exception_records": r[9]
            })

        # 6. Danh sách Cảnh báo / Chú ý (Alerts)
        alerts = []
        if sync_counts.get("UnknownOutcome", 0) > 0:
            alerts.append({
                "level": "warning",
                "title": f"Có {sync_counts['UnknownOutcome']} lượt đồng bộ UnknownOutcome",
                "message": "Hệ thống đích có thể đã nhận dữ liệu nhưng chưa xác nhận hoặc timeout. Cần đối soát an toàn trước khi thử lại.",
                "type": "UnknownOutcomeSync"
            })
        if sync_counts.get("Failed", 0) > 0:
            alerts.append({
                "level": "danger",
                "title": f"Có {sync_counts['Failed']} lượt đồng bộ thất bại",
                "message": "Các lượt đồng bộ gặp lỗi gửi ra hệ thống ngoài. Kiểm tra cấu hình và thử lại có kiểm soát.",
                "type": "FailedSync"
            })
        if status_counts.get("NeedsConfirmation", 0) > 0 or status_counts.get("MixedDataDetected", 0) > 0 or status_counts.get("Unrecognized", 0) > 0:
            needs_cnt = (status_counts.get("NeedsConfirmation", 0) + 
                         status_counts.get("MixedDataDetected", 0) + 
                         status_counts.get("Unrecognized", 0))
            alerts.append({
                "level": "warning",
                "title": f"Có {needs_cnt} Job cần người dùng kiểm tra / xác nhận",
                "message": "Dữ liệu chưa thể phân loại chắc chắn hoặc chứa nhiều sheet khác loại. Vui lòng xác nhận loại dữ liệu trước khi ánh xạ.",
                "type": "NeedsConfirmation"
            })
        if pending_approvals > 0:
            alerts.append({
                "level": "info",
                "title": f"Có {pending_approvals} yêu cầu chờ phê duyệt",
                "message": "Các yêu cầu cập nhật điểm học kỳ hoặc dữ liệu nhạy cảm đang chờ xem xét phê duyệt.",
                "type": "PendingApprovals"
            })

        return {
            "total_jobs": total_jobs,
            "jobs_by_status": status_counts,
            "jobs_needing_action": jobs_needing_action,
            "can_view_approvals": can_view_approvals,
            "pending_approvals": pending_approvals,
            "sync_stats": {
                "total_syncs": total_syncs,
                "succeeded": sync_counts.get("Succeeded", 0),
                "failed": sync_counts.get("Failed", 0),
                "unknown_outcome": sync_counts.get("UnknownOutcome", 0),
                "in_progress": sync_counts.get("InProgress", 0),
                "pending": sync_counts.get("Pending", 0)
            },
            "recent_jobs": recent_jobs,
            "recent_syncs": recent_syncs,
            "recent_approvals": recent_approvals,
            "alerts": alerts
        }
    finally:
        conn.close()







# --- PHẦN 10: QUẢN LÝ NGUỒN DỮ LIỆU MẠNG XÃ HỘI TRỰC TIẾP (LIVE SOURCE CONNECTORS) ---

def _sanitize_connector_row(row_dict: dict, include_secrets: bool = False) -> dict:
    """Giải mã ConfigJSON và che giấu API Key/Token khi xuất ra ngoài."""
    raw_cfg = row_dict.get("ConfigJSON")
    cfg = {}
    if isinstance(raw_cfg, dict):
        cfg = dict(raw_cfg)
    elif isinstance(raw_cfg, str) and raw_cfg.strip():
        try:
            parsed = json.loads(raw_cfg)
            if isinstance(parsed, dict):
                cfg = parsed
        except Exception:
            cfg = {}

    if not include_secrets:
        safe_cfg = {}
        for k, v in cfg.items():
            if any(sk in k.lower() for sk in ("key", "token", "secret", "password")):
                safe_cfg[f"has_{k}"] = bool(v)
                safe_cfg[k] = "***" if v else ""
            else:
                safe_cfg[k] = v
        row_dict["ConfigJSON"] = safe_cfg
    else:
        row_dict["ConfigJSON"] = cfg

    for dt_col in ("LastRunAt", "CreatedAt"):
        if row_dict.get(dt_col) is not None and not isinstance(row_dict[dt_col], str):
            row_dict[dt_col] = str(row_dict[dt_col])
    return row_dict


def create_social_source_connector(
    user_id: int,
    connector_name: str,
    platform_type: str,
    source_target: str,
    config: dict = None,
    schedule_interval_minutes: int = 0,
):
    """Tạo cấu hình nguồn dữ liệu mạng xã hội trực tiếp (Live Source Connector)."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cfg_str = json.dumps(config or {}, ensure_ascii=False)
        cursor.execute(
            """
            INSERT INTO dbo.SocialSourceConnectors (
                UserID, ConnectorName, PlatformType, SourceTarget, ConfigJSON,
                ScheduleIntervalMinutes, IsActive, CreatedAt
            )
            OUTPUT INSERTED.ConnectorID
            VALUES (?, ?, ?, ?, ?, ?, 1, GETDATE())
            """,
            (user_id, connector_name, platform_type, source_target, cfg_str, int(schedule_interval_minutes or 0)),
        )
        cid = cursor.fetchone()[0]
        conn.commit()
        return cid
    except Exception as e:
        conn.rollback()
        print(f"Lỗi create_social_source_connector: {e}")
        return None
    finally:
        conn.close()


def get_social_source_connectors(user_id: int = None, only_due: bool = False, include_secrets: bool = False):
    """Lấy danh sách các nguồn thu thập qua link (hoặc các nguồn đã đến lịch quét tự động)."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        where_clauses = []
        params = []
        if user_id is not None:
            where_clauses.append("UserID = ?")
            params.append(user_id)
        if only_due:
            where_clauses.append(
                "IsActive = 1 AND ScheduleIntervalMinutes > 0 "
                "AND (LastRunAt IS NULL OR DATEADD(MINUTE, ScheduleIntervalMinutes, LastRunAt) <= GETDATE())"
            )
        where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""
        cursor.execute(
            f"""
            SELECT ConnectorID, UserID, ConnectorName, PlatformType, SourceTarget, ConfigJSON,
                   ScheduleIntervalMinutes, IsActive, LastRunAt, LastStatus, LastDatasetID, LastError, CreatedAt
            FROM dbo.SocialSourceConnectors
            {where_sql}
            ORDER BY ConnectorID DESC
            """,
            params,
        )
        columns = [col[0] for col in cursor.description]
        return [_sanitize_connector_row(dict(zip(columns, row)), include_secrets=include_secrets) for row in cursor.fetchall()]
    finally:
        conn.close()


def get_social_source_connector_by_id(connector_id: int, include_secrets: bool = False):
    """Lấy chi tiết một nguồn thu thập qua link theo ConnectorID."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            SELECT ConnectorID, UserID, ConnectorName, PlatformType, SourceTarget, ConfigJSON,
                   ScheduleIntervalMinutes, IsActive, LastRunAt, LastStatus, LastDatasetID, LastError, CreatedAt
            FROM dbo.SocialSourceConnectors
            WHERE ConnectorID = ?
            """,
            (connector_id,),
        )
        row = cursor.fetchone()
        if not row:
            return None
        columns = [col[0] for col in cursor.description]
        return _sanitize_connector_row(dict(zip(columns, row)), include_secrets=include_secrets)
    finally:
        conn.close()


def update_social_source_connector_run(connector_id: int, last_status: str, last_dataset_id: int = None, last_error: str = None):
    """Cập nhật trạng thái và dataset mới nhất sau khi quét nguồn trực tiếp."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            UPDATE dbo.SocialSourceConnectors
            SET LastRunAt = GETDATE(),
                LastStatus = ?,
                LastDatasetID = COALESCE(?, LastDatasetID),
                LastError = ?
            WHERE ConnectorID = ?
            """,
            (last_status, last_dataset_id, (last_error or "")[:500] if last_error else None, connector_id),
        )
        conn.commit()
        return cursor.rowcount > 0
    except Exception as e:
        conn.rollback()
        print(f"Lỗi update_social_source_connector_run: {e}")
        return False
    finally:
        conn.close()


def update_social_source_connector_schedule(connector_id: int, schedule_interval_minutes: int = None, is_active: bool = None):
    """Bật/tắt hoặc thay đổi chu kỳ quét định kỳ của Live Source Connector."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        sets = []
        params = []
        if schedule_interval_minutes is not None:
            sets.append("ScheduleIntervalMinutes = ?")
            params.append(max(0, int(schedule_interval_minutes)))
        if is_active is not None:
            sets.append("IsActive = ?")
            params.append(1 if is_active else 0)
        if not sets:
            return False
        params.append(connector_id)
        cursor.execute(
            f"UPDATE dbo.SocialSourceConnectors SET {', '.join(sets)} WHERE ConnectorID = ?",
            params,
        )
        conn.commit()
        return cursor.rowcount > 0
    except Exception as e:
        conn.rollback()
        print(f"Lỗi update_social_source_connector_schedule: {e}")
        return False
    finally:
        conn.close()


def delete_social_source_connector(connector_id: int):
    """Xóa một cấu hình Live Source Connector."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("DELETE FROM dbo.SocialSourceConnectors WHERE ConnectorID = ?", (connector_id,))
        conn.commit()
        return cursor.rowcount > 0
    except Exception as e:
        conn.rollback()
        print(f"Lỗi delete_social_source_connector: {e}")
        return False
    finally:
        conn.close()


# --- PHẦN XUẤT BẢN PHẢN HỒI TRỰC TIẾP LÊN MẠNG XÃ HỘI (SOCIAL REPLY PUBLISHES) ---

def _row_to_social_reply_publish(cols, row):
    if not row:
        return None
    d = dict(zip(cols, row))
    for dt_key in ("PublishedAt", "CreatedAt", "UpdatedAt"):
        if d.get(dt_key) is not None and hasattr(d[dt_key], "isoformat"):
            d[dt_key] = d[dt_key].isoformat()
    return d


def create_social_reply_publish(
    task_id,
    comment_id,
    approval_id,
    platform,
    external_post_id,
    external_comment_id,
    target_author,
    target_comment_text,
    target_url,
    reply_text,
    crisis_level,
    idempotency_key,
    created_by,
    status="PendingApproval",
):
    """Tạo bản ghi yêu cầu xuất bản trả lời bình luận lên MXH."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            INSERT INTO dbo.SocialReplyPublishes (
                TaskID, CommentID, ApprovalID, Platform,
                ExternalPostID, ExternalCommentID, TargetAuthor, TargetCommentText, TargetUrl,
                ReplyText, CrisisLevel, Status, IdempotencyKey, CreatedBy, CreatedAt, UpdatedAt
            )
            OUTPUT INSERTED.PublishID
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, GETDATE(), GETDATE())
            """,
            (
                task_id,
                comment_id,
                approval_id,
                platform,
                external_post_id,
                external_comment_id,
                target_author,
                target_comment_text,
                target_url,
                reply_text,
                crisis_level,
                status,
                idempotency_key,
                created_by,
            ),
        )
        row = cursor.fetchone()
        conn.commit()
        return int(row[0]) if row else None
    except Exception as e:
        conn.rollback()
        print(f"Lỗi create_social_reply_publish: {e}")
        raise
    finally:
        conn.close()


def get_social_reply_publish(publish_id: int):
    """Lấy chi tiết một bản ghi SocialReplyPublishes theo PublishID."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            SELECT p.*, t.TaskTitle, t.DepartmentID, d.DepartmentName
            FROM dbo.SocialReplyPublishes p
            LEFT JOIN dbo.DepartmentTasks t ON p.TaskID = t.TaskID
            LEFT JOIN dbo.Departments d ON t.DepartmentID = d.DepartmentID
            WHERE p.PublishID = ?
            """,
            (int(publish_id),),
        )
        cols = [c[0] for c in cursor.description]
        return _row_to_social_reply_publish(cols, cursor.fetchone())
    finally:
        conn.close()


def get_social_reply_publish_by_idempotency_key(idempotency_key: str):
    """Tìm bản ghi xuất bản theo IdempotencyKey chống đăng trùng."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "SELECT TOP 1 * FROM dbo.SocialReplyPublishes WHERE IdempotencyKey = ?",
            (idempotency_key,),
        )
        cols = [c[0] for c in cursor.description]
        return _row_to_social_reply_publish(cols, cursor.fetchone())
    finally:
        conn.close()


def get_social_reply_publish_by_approval(approval_id: int):
    """Lấy bản ghi SocialReplyPublishes gắn với ApprovalID."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "SELECT TOP 1 * FROM dbo.SocialReplyPublishes WHERE ApprovalID = ?",
            (int(approval_id),),
        )
        cols = [c[0] for c in cursor.description]
        return _row_to_social_reply_publish(cols, cursor.fetchone())
    finally:
        conn.close()


def list_social_reply_publishes(task_id=None, status=None, limit=50):
    """Liệt kê lịch sử các bình luận trả lời MXH của Agent."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        conditions = []
        params = []
        if task_id is not None:
            conditions.append("p.TaskID = ?")
            params.append(int(task_id))
        if status:
            conditions.append("p.Status = ?")
            params.append(str(status))
        where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        cursor.execute(
            f"""
            SELECT TOP {int(max(1, min(200, limit)))}
                p.*, t.TaskTitle, t.DepartmentID, d.DepartmentName
            FROM dbo.SocialReplyPublishes p
            LEFT JOIN dbo.DepartmentTasks t ON p.TaskID = t.TaskID
            LEFT JOIN dbo.Departments d ON t.DepartmentID = d.DepartmentID
            {where_clause}
            ORDER BY p.CreatedAt DESC, p.PublishID DESC
            """,
            tuple(params),
        )
        cols = [c[0] for c in cursor.description]
        return [_row_to_social_reply_publish(cols, r) for r in cursor.fetchall()]
    finally:
        conn.close()


def update_social_reply_publish_status(
    publish_id: int,
    status: str,
    approved_by=None,
    published_reply_id=None,
    published_url=None,
    error_message=None,
    expected_statuses=None,
):
    """Cập nhật trạng thái SocialReplyPublishes (hỗ trợ cập nhật có điều kiện chống tranh chấp đồng thời)."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        sets = ["Status = ?", "UpdatedAt = GETDATE()"]
        params = [status]
        if approved_by is not None:
            sets.append("ApprovedBy = ?")
            params.append(int(approved_by))
        if published_reply_id is not None:
            sets.append("PublishedReplyID = ?")
            params.append(str(published_reply_id))
        if published_url is not None:
            sets.append("PublishedUrl = ?")
            params.append(str(published_url))
        if error_message is not None:
            sets.append("ErrorMessage = ?")
            params.append(str(error_message)[:1000])
        if status == "Published":
            sets.append("PublishedAt = GETDATE()")
            sets.append("ErrorMessage = NULL")

        where_parts = ["PublishID = ?"]
        params.append(int(publish_id))
        if expected_statuses:
            ph = ",".join(["?"] * len(expected_statuses))
            where_parts.append(f"Status IN ({ph})")
            params.extend(list(expected_statuses))

        cursor.execute(
            f"UPDATE dbo.SocialReplyPublishes SET {', '.join(sets)} WHERE {' AND '.join(where_parts)}",
            tuple(params),
        )
        conn.commit()
        return cursor.rowcount > 0
    except Exception as e:
        conn.rollback()
        print(f"Lỗi update_social_reply_publish_status: {e}")
        return False
    finally:
        conn.close()


def get_candidate_comments_for_task(task_id: int, limit: int = 20):
    """
    Tìm các bình luận MXH mục tiêu (ưu tiên bình luận tiêu cực có ExternalCommentID thật)
    gắn với Job/Dataset của tác vụ phòng ban để cán bộ chọn trả lời trực tiếp.
    """
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            SELECT TOP 1 t.JobID, j.SocialDatasetID
            FROM dbo.DepartmentTasks t
            LEFT JOIN dbo.IngestionJobs j ON t.JobID = j.JobID
            WHERE t.TaskID = ?
            """,
            (int(task_id),),
        )
        row = cursor.fetchone()
        dataset_id = row[1] if row and row[1] else None

        if dataset_id:
            cursor.execute(
                f"""
                SELECT TOP {int(max(1, min(50, limit)))}
                    c.CommentID, c.PostID, c.ExternalCommentID, c.AuthorName,
                    c.CommentText, c.Sentiment, c.TopicCategory, c.CommentDate,
                    p.ExternalPostID, p.Url AS PostUrl, d.SourceType, d.DatasetID, d.DatasetName
                FROM dbo.SocialComments c
                INNER JOIN dbo.SocialPosts p ON c.PostID = p.PostID
                INNER JOIN dbo.SocialDatasets d ON p.DatasetID = d.DatasetID
                WHERE p.DatasetID = ?
                ORDER BY
                    CASE WHEN c.Sentiment = N'Negative' THEN 0 ELSE 1 END,
                    CASE WHEN c.ExternalCommentID IS NOT NULL AND LTRIM(RTRIM(c.ExternalCommentID)) <> '' THEN 0 ELSE 1 END,
                    c.CommentID DESC
                """,
                (int(dataset_id),),
            )
        else:
            cursor.execute(
                f"""
                SELECT TOP {int(max(1, min(50, limit)))}
                    c.CommentID, c.PostID, c.ExternalCommentID, c.AuthorName,
                    c.CommentText, c.Sentiment, c.TopicCategory, c.CommentDate,
                    p.ExternalPostID, p.Url AS PostUrl, d.SourceType, d.DatasetID, d.DatasetName
                FROM dbo.SocialComments c
                INNER JOIN dbo.SocialPosts p ON c.PostID = p.PostID
                INNER JOIN dbo.SocialDatasets d ON p.DatasetID = d.DatasetID
                ORDER BY
                    CASE WHEN c.Sentiment = N'Negative' THEN 0 ELSE 1 END,
                    CASE WHEN c.ExternalCommentID IS NOT NULL AND LTRIM(RTRIM(c.ExternalCommentID)) <> '' THEN 0 ELSE 1 END,
                    c.CommentID DESC
                """
            )
        cols = [c[0] for c in cursor.description]
        results = []
        for r in cursor.fetchall():
            item = dict(zip(cols, r))
            if item.get("CommentDate") is not None and hasattr(item["CommentDate"], "isoformat"):
                item["CommentDate"] = item["CommentDate"].isoformat()
            results.append(item)
        return results
    except Exception as e:
        print(f"Lỗi get_candidate_comments_for_task: {e}")
        return []
    finally:
        conn.close()


def get_social_comment_with_context(comment_id: int):
    """Lấy chi tiết 1 bình luận kèm thông tin bài viết và nền tảng nguồn."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            SELECT TOP 1
                c.CommentID, c.PostID, c.ExternalCommentID, c.AuthorName,
                c.CommentText, c.Sentiment, c.TopicCategory,
                p.ExternalPostID, p.Url AS PostUrl, p.Content AS PostContent,
                d.SourceType, d.DatasetID, d.DatasetName
            FROM dbo.SocialComments c
            INNER JOIN dbo.SocialPosts p ON c.PostID = p.PostID
            INNER JOIN dbo.SocialDatasets d ON p.DatasetID = d.DatasetID
            WHERE c.CommentID = ?
            """,
            (int(comment_id),),
        )
        row = cursor.fetchone()
        if not row:
            return None
        cols = [c[0] for c in cursor.description]
        return dict(zip(cols, row))
    finally:
        conn.close()


def set_system_config_value(config_key: str, config_value: str):
    """Lưu hoặc cập nhật 1 cấu hình hệ thống trong bảng SystemConfigs."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT TOP 1 1 FROM dbo.SystemConfigs WHERE ConfigKey = ?", (config_key,))
        if cursor.fetchone():
            cursor.execute(
                "UPDATE dbo.SystemConfigs SET ConfigValue = ? WHERE ConfigKey = ?",
                (config_value, config_key),
            )
        else:
            cursor.execute(
                "INSERT INTO dbo.SystemConfigs (ConfigKey, ConfigValue) VALUES (?, ?)",
                (config_key, config_value),
            )
        conn.commit()
        return True
    except Exception as e:
        conn.rollback()
        print(f"Lỗi set_system_config_value({config_key}): {e}")
        return False
    finally:
        conn.close()


def get_system_config_value(config_key: str, default=None):
    """Đọc 1 giá trị cấu hình từ SystemConfigs."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT TOP 1 ConfigValue FROM dbo.SystemConfigs WHERE ConfigKey = ?", (config_key,))
        row = cursor.fetchone()
        return row[0] if row and row[0] is not None else default
    except Exception:
        return default
    finally:
        conn.close()


# --- PHẦN BẢO TRÌ & DỌN DẸP HỆ THỐNG (SYSTEM MAINTENANCE) ---
from repositories.maintenance_repository import MaintenanceRepository

def purge_test_data(mode="keep_latest", user_id=None, ip_address=None):
    """Facade gọi MaintenanceRepository để dọn dẹp dữ liệu kiểm thử rác"""
    return MaintenanceRepository.purge_test_data(mode=mode, user_id=user_id, ip_address=ip_address)

def get_database_cleanup_preview():
    """Lấy thông tin tổng quan trước khi dọn dẹp"""
    return MaintenanceRepository.get_cleanup_preview()
