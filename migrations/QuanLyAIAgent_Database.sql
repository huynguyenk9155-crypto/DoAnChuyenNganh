-- =============================================================================
-- HỆ THỐNG AI AGENT PHÂN TÍCH DỮ LIỆU MẠNG XÃ HỘI CHO GIÁO DỤC (HUTECH)
-- File: QuanLyAIAgent_Database.sql
-- Cơ sở dữ liệu: SQL Server (tương thích SQL Server 2016 / 2019 / 2022)
-- Nội dung: Toàn bộ 32 bảng, Khóa chính (PK), Ràng buộc duy nhất (UQ),
--           Ràng buộc kiểm tra (CHECK), Giá trị mặc định (DEFAULT),
--           50 Khóa ngoại (FK), 35 Chỉ mục (INDEX) và dữ liệu danh mục 14 Phòng ban.
-- Bảo mật: KHÔNG chứa mật khẩu, email cá nhân hay khóa API/OAuth thật.
-- Hướng dẫn: Mở file này trong SQL Server Management Studio (SSMS) và nhấn F5.
-- =============================================================================

SET ANSI_NULLS ON;
SET QUOTED_IDENTIFIER ON;
GO

-- 1. TẠO CƠ SỞ DỮ LIỆU NẾU CHƯA TỒN TẠI
IF DB_ID(N'QuanLyAIAgent') IS NULL
BEGIN
    CREATE DATABASE [QuanLyAIAgent];
END
GO

USE [QuanLyAIAgent];
GO

SET ANSI_NULLS ON;
SET QUOTED_IDENTIFIER ON;
GO

-- =============================================================================
-- 2. TẠO TOÀN BỘ 32 BẢNG (IDEMPOTENT - AN TOÀN KHI CHẠY LẠI)
-- =============================================================================

-- Bảng [dbo].[Departments]
IF OBJECT_ID(N'[dbo].[Departments]', N'U') IS NULL
BEGIN
    CREATE TABLE [dbo].[Departments] (
        [DepartmentID] [int] IDENTITY(1,1) NOT NULL,
        [DepartmentCode] [nvarchar](50) NOT NULL,
        [DepartmentName] [nvarchar](150) NOT NULL,
        [Description] [nvarchar](500) NULL,
        [IsActive] [bit] NOT NULL CONSTRAINT [DF_Departments_IsActive] DEFAULT ((1)),
        [CreatedAt] [datetime] NOT NULL CONSTRAINT [DF_Departments_CreatedAt] DEFAULT (getdate()),
        CONSTRAINT [PK_Departments_ID] PRIMARY KEY CLUSTERED ([DepartmentID] ASC),
        CONSTRAINT [UQ_Departments_DepartmentCode] UNIQUE NONCLUSTERED ([DepartmentCode] ASC)
    );
END
GO

-- Bảng [dbo].[SystemConfigs]
IF OBJECT_ID(N'[dbo].[SystemConfigs]', N'U') IS NULL
BEGIN
    CREATE TABLE [dbo].[SystemConfigs] (
        [ConfigKey] [varchar](50) NOT NULL,
        [ConfigValue] [nvarchar](MAX) NULL,
        CONSTRAINT [PK_SystemConfigs_ID] PRIMARY KEY CLUSTERED ([ConfigKey] ASC)
    );
END
GO

-- Bảng [dbo].[Users]
IF OBJECT_ID(N'[dbo].[Users]', N'U') IS NULL
BEGIN
    CREATE TABLE [dbo].[Users] (
        [UserID] [int] IDENTITY(1,1) NOT NULL,
        [Username] [nvarchar](50) NOT NULL,
        [Password] [nvarchar](255) NOT NULL,
        [FullName] [nvarchar](100) NULL,
        [Email] [nvarchar](100) NULL,
        [Role] [nvarchar](20) NULL CONSTRAINT [DF_Users_Role] DEFAULT ('User'),
        [Avatar] [nvarchar](MAX) NULL,
        [CreatedAt] [datetime] NULL CONSTRAINT [DF_Users_CreatedAt] DEFAULT (getdate()),
        CONSTRAINT [PK_Users_ID] PRIMARY KEY CLUSTERED ([UserID] ASC),
        CONSTRAINT [UQ_Users_Username] UNIQUE NONCLUSTERED ([Username] ASC)
    );
END
GO

-- Bảng [dbo].[AuditLogs]
IF OBJECT_ID(N'[dbo].[AuditLogs]', N'U') IS NULL
BEGIN
    CREATE TABLE [dbo].[AuditLogs] (
        [AuditID] [int] IDENTITY(1,1) NOT NULL,
        [ActorID] [int] NULL,
        [ActorType] [nvarchar](50) NOT NULL CONSTRAINT [DF_AuditLogs_ActorType] DEFAULT (N'User'),
        [DepartmentID] [int] NULL,
        [ActionName] [nvarchar](100) NOT NULL,
        [TargetEntity] [nvarchar](100) NULL,
        [TargetID] [nvarchar](100) NULL,
        [DetailsJSON] [nvarchar](MAX) NULL,
        [IPAddress] [nvarchar](50) NULL,
        [Status] [nvarchar](20) NOT NULL CONSTRAINT [DF_AuditLogs_Status] DEFAULT (N'Success'),
        [ExecutionTimeMs] [int] NULL,
        [Timestamp] [datetime] NOT NULL CONSTRAINT [DF_AuditLogs_Timestamp] DEFAULT (getdate()),
        CONSTRAINT [PK_AuditLogs_ID] PRIMARY KEY CLUSTERED ([AuditID] ASC)
    );
END
GO

-- Bảng [dbo].[ConnectorConfigs]
IF OBJECT_ID(N'[dbo].[ConnectorConfigs]', N'U') IS NULL
BEGIN
    CREATE TABLE [dbo].[ConnectorConfigs] (
        [ConnectorID] [int] IDENTITY(1,1) NOT NULL,
        [ConnectorCode] [nvarchar](50) NOT NULL,
        [ConnectorName] [nvarchar](150) NOT NULL,
        [ConnectorType] [nvarchar](50) NOT NULL,
        [DepartmentID] [int] NULL,
        [TargetSystem] [nvarchar](100) NOT NULL,
        [BaseURL] [nvarchar](500) NULL,
        [AuthType] [nvarchar](50) NOT NULL CONSTRAINT [DF_ConnectorConfigs_AuthType] DEFAULT (N'BearerToken'),
        [SecretReferenceKey] [nvarchar](100) NULL,
        [HeadersJSON] [nvarchar](MAX) NULL,
        [IsEnabled] [bit] NOT NULL CONSTRAINT [DF_ConnectorConfigs_IsEnabled] DEFAULT ((0)),
        [TimeoutSeconds] [int] NOT NULL CONSTRAINT [DF_ConnectorConfigs_TimeoutSeconds] DEFAULT ((30)),
        [MaxRetries] [int] NOT NULL CONSTRAINT [DF_ConnectorConfigs_MaxRetries] DEFAULT ((3)),
        [CreatedAt] [datetime] NOT NULL CONSTRAINT [DF_ConnectorConfigs_CreatedAt] DEFAULT (getdate()),
        [UpdatedAt] [datetime] NOT NULL CONSTRAINT [DF_ConnectorConfigs_UpdatedAt] DEFAULT (getdate()),
        CONSTRAINT [PK_ConnectorConfigs_ID] PRIMARY KEY CLUSTERED ([ConnectorID] ASC),
        CONSTRAINT [UQ_ConnectorConfigs_ConnectorCode] UNIQUE NONCLUSTERED ([ConnectorCode] ASC)
    );
END
GO

-- Bảng [dbo].[ExcelFiles]
IF OBJECT_ID(N'[dbo].[ExcelFiles]', N'U') IS NULL
BEGIN
    CREATE TABLE [dbo].[ExcelFiles] (
        [FileID] [int] IDENTITY(1,1) NOT NULL,
        [UserID] [int] NULL,
        [FileName] [nvarchar](255) NULL,
        [FilePath] [nvarchar](MAX) NULL,
        [UploadDate] [datetime] NULL CONSTRAINT [DF_ExcelFiles_UploadDate] DEFAULT (getdate()),
        [IsCleaned] [bit] NULL CONSTRAINT [DF_ExcelFiles_IsCleaned] DEFAULT ((0)),
        [Status] [nvarchar](50) NULL,
        [FileHash] [nvarchar](MAX) NULL,
        [FileSize] [bigint] NULL CONSTRAINT [DF_ExcelFiles_FileSize] DEFAULT ((0)),
        CONSTRAINT [PK_ExcelFiles_ID] PRIMARY KEY CLUSTERED ([FileID] ASC)
    );
END
GO

-- Bảng [dbo].[GoogleAccounts]
IF OBJECT_ID(N'[dbo].[GoogleAccounts]', N'U') IS NULL
BEGIN
    CREATE TABLE [dbo].[GoogleAccounts] (
        [GoogleID] [varchar](255) NOT NULL,
        [UserID] [int] NOT NULL,
        [Email] [nvarchar](100) NULL,
        [AvatarURL] [nvarchar](MAX) NULL,
        [LinkedAt] [datetime] NULL CONSTRAINT [DF_GoogleAccounts_LinkedAt] DEFAULT (getdate()),
        CONSTRAINT [PK_GoogleAccounts_ID] PRIMARY KEY CLUSTERED ([GoogleID] ASC)
    );
END
GO

-- Bảng [dbo].[SchemaMappings]
IF OBJECT_ID(N'[dbo].[SchemaMappings]', N'U') IS NULL
BEGIN
    CREATE TABLE [dbo].[SchemaMappings] (
        [MappingID] [int] IDENTITY(1,1) NOT NULL,
        [DepartmentID] [int] NOT NULL,
        [DataTypeName] [nvarchar](100) NOT NULL,
        [MappingName] [nvarchar](150) NOT NULL,
        [Version] [int] NOT NULL CONSTRAINT [DF_SchemaMappings_Version] DEFAULT ((1)),
        [SourceColumnsJSON] [nvarchar](MAX) NOT NULL,
        [TargetFieldsJSON] [nvarchar](MAX) NOT NULL,
        [TransformationRulesJSON] [nvarchar](MAX) NULL,
        [IsApproved] [bit] NOT NULL CONSTRAINT [DF_SchemaMappings_IsApproved] DEFAULT ((0)),
        [IsActive] [bit] NOT NULL CONSTRAINT [DF_SchemaMappings_IsActive] DEFAULT ((1)),
        [CreatedBy] [int] NULL,
        [CreatedAt] [datetime] NOT NULL CONSTRAINT [DF_SchemaMappings_CreatedAt] DEFAULT (getdate()),
        [UpdatedAt] [datetime] NOT NULL CONSTRAINT [DF_SchemaMappings_UpdatedAt] DEFAULT (getdate()),
        CONSTRAINT [PK_SchemaMappings_ID] PRIMARY KEY CLUSTERED ([MappingID] ASC),
        CONSTRAINT [UQ_SchemaMappings_Dept_DataType_Version] UNIQUE NONCLUSTERED ([DepartmentID] ASC, [DataTypeName] ASC, [Version] ASC)
    );
END
GO

-- Bảng [dbo].[SocialDatasets]
IF OBJECT_ID(N'[dbo].[SocialDatasets]', N'U') IS NULL
BEGIN
    CREATE TABLE [dbo].[SocialDatasets] (
        [DatasetID] [int] IDENTITY(1,1) NOT NULL,
        [UserID] [int] NOT NULL,
        [DatasetName] [nvarchar](255) NOT NULL,
        [SourceType] [nvarchar](50) NULL CONSTRAINT [DF_SocialDatasets_SourceType] DEFAULT (N'CSV'),
        [FilePath] [nvarchar](500) NULL,
        [FileSize] [bigint] NULL CONSTRAINT [DF_SocialDatasets_FileSize] DEFAULT ((0)),
        [TotalPosts] [int] NULL CONSTRAINT [DF_SocialDatasets_TotalPosts] DEFAULT ((0)),
        [TotalComments] [int] NULL CONSTRAINT [DF_SocialDatasets_TotalComments] DEFAULT ((0)),
        [AnalysisStatus] [nvarchar](50) NULL CONSTRAINT [DF_SocialDatasets_AnalysisStatus] DEFAULT (N'Pending'),
        [LastAnalyzedAt] [datetime] NULL,
        [CreatedAt] [datetime] NULL CONSTRAINT [DF_SocialDatasets_CreatedAt] DEFAULT (getdate()),
        CONSTRAINT [PK_SocialDatasets_ID] PRIMARY KEY CLUSTERED ([DatasetID] ASC)
    );
END
GO

-- Bảng [dbo].[TokenLogs]
IF OBJECT_ID(N'[dbo].[TokenLogs]', N'U') IS NULL
BEGIN
    CREATE TABLE [dbo].[TokenLogs] (
        [LogID] [int] IDENTITY(1,1) NOT NULL,
        [UserID] [int] NULL,
        [TokensUsed] [int] NULL,
        [ActionName] [nvarchar](100) NULL,
        [LogTime] [datetime] NULL CONSTRAINT [DF_TokenLogs_LogTime] DEFAULT (getdate()),
        CONSTRAINT [PK_TokenLogs_ID] PRIMARY KEY CLUSTERED ([LogID] ASC)
    );
END
GO

-- Bảng [dbo].[UserDepartmentRoles]
IF OBJECT_ID(N'[dbo].[UserDepartmentRoles]', N'U') IS NULL
BEGIN
    CREATE TABLE [dbo].[UserDepartmentRoles] (
        [UserDeptRoleID] [int] IDENTITY(1,1) NOT NULL,
        [UserID] [int] NOT NULL,
        [DepartmentID] [int] NOT NULL,
        [RoleName] [nvarchar](50) NOT NULL,
        [AssignedAt] [datetime] NOT NULL CONSTRAINT [DF_UserDeptRoles_AssignedAt] DEFAULT (getdate()),
        [IsActive] [bit] NOT NULL CONSTRAINT [DF_UserDeptRoles_IsActive] DEFAULT ((1)),
        CONSTRAINT [PK_UserDepartmentRoles_ID] PRIMARY KEY CLUSTERED ([UserDeptRoleID] ASC),
        CONSTRAINT [UQ_UserDepartmentRoles_User_Dept_Role] UNIQUE NONCLUSTERED ([UserID] ASC, [DepartmentID] ASC, [RoleName] ASC)
    );
END
GO

-- Bảng [dbo].[ChatSessions]
IF OBJECT_ID(N'[dbo].[ChatSessions]', N'U') IS NULL
BEGIN
    CREATE TABLE [dbo].[ChatSessions] (
        [SessionID] [int] IDENTITY(1,1) NOT NULL,
        [UserID] [int] NULL,
        [FileID] [int] NULL,
        [StartTime] [datetime] NULL CONSTRAINT [DF_ChatSessions_StartTime] DEFAULT (getdate()),
        [SessionTitle] [nvarchar](255) NULL,
        [DatasetID] [int] NULL,
        CONSTRAINT [PK_ChatSessions_ID] PRIMARY KEY CLUSTERED ([SessionID] ASC)
    );
END
GO

-- Bảng [dbo].[IngestionJobs]
IF OBJECT_ID(N'[dbo].[IngestionJobs]', N'U') IS NULL
BEGIN
    CREATE TABLE [dbo].[IngestionJobs] (
        [JobID] [int] IDENTITY(1,1) NOT NULL,
        [UserID] [int] NOT NULL,
        [DepartmentID] [int] NULL,
        [FileName] [nvarchar](255) NOT NULL,
        [FilePath] [nvarchar](500) NULL,
        [FileSize] [bigint] NOT NULL CONSTRAINT [DF_IngestionJobs_FileSize] DEFAULT ((0)),
        [FileHash] [nvarchar](64) NULL,
        [FileExtension] [nvarchar](20) NULL,
        [SourceChannel] [nvarchar](50) NOT NULL CONSTRAINT [DF_IngestionJobs_SourceChannel] DEFAULT (N'ManualUpload'),
        [Status] [nvarchar](50) NOT NULL CONSTRAINT [DF_IngestionJobs_Status] DEFAULT (N'Received'),
        [DetectedDataType] [nvarchar](100) NULL,
        [ConfidenceScore] [float] NULL,
        [TotalRecords] [int] NOT NULL CONSTRAINT [DF_IngestionJobs_TotalRecords] DEFAULT ((0)),
        [ValidRecords] [int] NOT NULL CONSTRAINT [DF_IngestionJobs_ValidRecords] DEFAULT ((0)),
        [ExceptionRecords] [int] NOT NULL CONSTRAINT [DF_IngestionJobs_ExceptionRecords] DEFAULT ((0)),
        [ErrorMessage] [nvarchar](MAX) NULL,
        [CreatedAt] [datetime] NOT NULL CONSTRAINT [DF_IngestionJobs_CreatedAt] DEFAULT (getdate()),
        [CompletedAt] [datetime] NULL,
        [ClassificationDetails] [nvarchar](MAX) NULL,
        [SocialDatasetID] [int] NULL,
        [ExcelFileID] [int] NULL,
        [ExecutionDetails] [nvarchar](MAX) NULL,
        CONSTRAINT [PK_IngestionJobs_ID] PRIMARY KEY CLUSTERED ([JobID] ASC)
    );
END
GO

-- Bảng [dbo].[Reports]
IF OBJECT_ID(N'[dbo].[Reports]', N'U') IS NULL
BEGIN
    CREATE TABLE [dbo].[Reports] (
        [ReportID] [int] IDENTITY(1,1) NOT NULL,
        [FileID] [int] NULL,
        [Content] [nvarchar](MAX) NULL,
        [ChartData] [nvarchar](MAX) NULL,
        [CreatedDate] [datetime] NULL CONSTRAINT [DF_Reports_CreatedDate] DEFAULT (getdate()),
        [Summary] [nvarchar](MAX) NULL,
        [IsPublic] [bit] NULL CONSTRAINT [DF_Reports_IsPublic] DEFAULT ((0)),
        [ShareToken] [nvarchar](100) NULL,
        [PlotlyJSON] [nvarchar](MAX) NULL,
        [DatasetID] [int] NULL,
        CONSTRAINT [PK_Reports_ID] PRIMARY KEY CLUSTERED ([ReportID] ASC)
    );
END
GO

-- Bảng [dbo].[SentimentResults]
IF OBJECT_ID(N'[dbo].[SentimentResults]', N'U') IS NULL
BEGIN
    CREATE TABLE [dbo].[SentimentResults] (
        [SentimentID] [int] IDENTITY(1,1) NOT NULL,
        [DatasetID] [int] NOT NULL,
        [PositiveCount] [int] NULL CONSTRAINT [DF_SentimentResults_PositiveCount] DEFAULT ((0)),
        [NegativeCount] [int] NULL CONSTRAINT [DF_SentimentResults_NegativeCount] DEFAULT ((0)),
        [NeutralCount] [int] NULL CONSTRAINT [DF_SentimentResults_NeutralCount] DEFAULT ((0)),
        [PositiveRatio] [float] NULL CONSTRAINT [DF_SentimentResults_PositiveRatio] DEFAULT ((0.0)),
        [NegativeRatio] [float] NULL CONSTRAINT [DF_SentimentResults_NegativeRatio] DEFAULT ((0.0)),
        [NeutralRatio] [float] NULL CONSTRAINT [DF_SentimentResults_NeutralRatio] DEFAULT ((0.0)),
        [SummaryText] [nvarchar](MAX) NULL,
        [AnalyzedAt] [datetime] NULL CONSTRAINT [DF_SentimentResults_AnalyzedAt] DEFAULT (getdate()),
        CONSTRAINT [PK_SentimentResults_ID] PRIMARY KEY CLUSTERED ([SentimentID] ASC),
        CONSTRAINT [UQ_SentimentResults_DatasetID] UNIQUE NONCLUSTERED ([DatasetID] ASC)
    );
END
GO

-- Bảng [dbo].[SocialPosts]
IF OBJECT_ID(N'[dbo].[SocialPosts]', N'U') IS NULL
BEGIN
    CREATE TABLE [dbo].[SocialPosts] (
        [PostID] [int] IDENTITY(1,1) NOT NULL,
        [DatasetID] [int] NOT NULL,
        [ExternalPostID] [nvarchar](100) NULL,
        [AuthorName] [nvarchar](150) NULL,
        [Content] [nvarchar](MAX) NOT NULL,
        [PostedDate] [datetime] NULL,
        [Url] [nvarchar](500) NULL,
        [LikeCount] [int] NULL CONSTRAINT [DF_SocialPosts_LikeCount] DEFAULT ((0)),
        [CommentCount] [int] NULL CONSTRAINT [DF_SocialPosts_CommentCount] DEFAULT ((0)),
        [ShareCount] [int] NULL CONSTRAINT [DF_SocialPosts_ShareCount] DEFAULT ((0)),
        [OverallSentiment] [nvarchar](20) NULL CONSTRAINT [DF_SocialPosts_OverallSentiment] DEFAULT (N'Neutral'),
        [PrimaryTopic] [nvarchar](100) NULL CONSTRAINT [DF_SocialPosts_PrimaryTopic] DEFAULT (N'Chung'),
        CONSTRAINT [PK_SocialPosts_ID] PRIMARY KEY CLUSTERED ([PostID] ASC)
    );
END
GO

-- Bảng [dbo].[SocialRecommendations]
IF OBJECT_ID(N'[dbo].[SocialRecommendations]', N'U') IS NULL
BEGIN
    CREATE TABLE [dbo].[SocialRecommendations] (
        [RecommendationID] [int] IDENTITY(1,1) NOT NULL,
        [DatasetID] [int] NOT NULL,
        [Title] [nvarchar](255) NOT NULL,
        [Observation] [nvarchar](MAX) NULL,
        [Evidence] [nvarchar](MAX) NULL,
        [Priority] [nvarchar](20) NULL CONSTRAINT [DF_SocialRecommendations_Priority] DEFAULT (N'Medium'),
        [PossibleImpact] [nvarchar](MAX) NULL,
        [RecommendedActions] [nvarchar](MAX) NULL,
        [TargetDepartment] [nvarchar](100) NULL,
        [Timeframe] [nvarchar](100) NULL,
        [Confidence] [nvarchar](20) NULL CONSTRAINT [DF_SocialRecommendations_Confidence] DEFAULT (N'Medium'),
        [GeneratedAt] [datetime] NULL CONSTRAINT [DF_SocialRecommendations_GeneratedAt] DEFAULT (getdate()),
        [Status] [nvarchar](50) NULL CONSTRAINT [DF_SocialRecommendations_Status] DEFAULT ('Proposed'),
        [ResolvedAt] [datetime] NULL,
        [TicketCode] [nvarchar](50) NULL,
        [DispatchedAt] [datetime] NULL,
        [DispatchedTo] [nvarchar](150) NULL,
        [DispatchNotes] [nvarchar](500) NULL,
        CONSTRAINT [PK_SocialRecommendations_ID] PRIMARY KEY CLUSTERED ([RecommendationID] ASC)
    );
END
GO

-- Bảng [dbo].[SocialSourceConnectors]
IF OBJECT_ID(N'[dbo].[SocialSourceConnectors]', N'U') IS NULL
BEGIN
    CREATE TABLE [dbo].[SocialSourceConnectors] (
        [ConnectorID] [int] IDENTITY(1,1) NOT NULL,
        [UserID] [int] NOT NULL,
        [ConnectorName] [nvarchar](200) NOT NULL,
        [PlatformType] [nvarchar](50) NOT NULL,
        [SourceTarget] [nvarchar](1000) NOT NULL,
        [ConfigJSON] [nvarchar](MAX) NULL,
        [ScheduleIntervalMinutes] [int] NOT NULL CONSTRAINT [DF_SocialSourceConnectors_Interval] DEFAULT ((0)),
        [IsActive] [bit] NOT NULL CONSTRAINT [DF_SocialSourceConnectors_IsActive] DEFAULT ((1)),
        [LastRunAt] [datetime] NULL,
        [LastStatus] [nvarchar](50) NULL,
        [LastDatasetID] [int] NULL,
        [LastError] [nvarchar](500) NULL,
        [CreatedAt] [datetime] NOT NULL CONSTRAINT [DF_SocialSourceConnectors_CreatedAt] DEFAULT (getdate()),
        CONSTRAINT [PK_SocialSourceConnectors_ID] PRIMARY KEY CLUSTERED ([ConnectorID] ASC)
    );
END
GO

-- Bảng [dbo].[SocialTrendResults]
IF OBJECT_ID(N'[dbo].[SocialTrendResults]', N'U') IS NULL
BEGIN
    CREATE TABLE [dbo].[SocialTrendResults] (
        [TrendID] [int] IDENTITY(1,1) NOT NULL,
        [DatasetID] [int] NOT NULL,
        [TimeGranularity] [nvarchar](20) NULL CONSTRAINT [DF_SocialTrendResults_TimeGranularity] DEFAULT (N'Day'),
        [TimeStatsJSON] [nvarchar](MAX) NULL,
        [TopTopicsJSON] [nvarchar](MAX) NULL,
        [RiskSignalsJSON] [nvarchar](MAX) NULL,
        [AnalyzedAt] [datetime] NULL CONSTRAINT [DF_SocialTrendResults_AnalyzedAt] DEFAULT (getdate()),
        CONSTRAINT [PK_SocialTrendResults_ID] PRIMARY KEY CLUSTERED ([TrendID] ASC),
        CONSTRAINT [UQ_SocialTrendResults_DatasetID] UNIQUE NONCLUSTERED ([DatasetID] ASC)
    );
END
GO

-- Bảng [dbo].[TopicResults]
IF OBJECT_ID(N'[dbo].[TopicResults]', N'U') IS NULL
BEGIN
    CREATE TABLE [dbo].[TopicResults] (
        [TopicID] [int] IDENTITY(1,1) NOT NULL,
        [DatasetID] [int] NOT NULL,
        [TopicName] [nvarchar](100) NOT NULL,
        [PostCount] [int] NULL CONSTRAINT [DF_TopicResults_PostCount] DEFAULT ((0)),
        [CommentCount] [int] NULL CONSTRAINT [DF_TopicResults_CommentCount] DEFAULT ((0)),
        [PositiveCount] [int] NULL CONSTRAINT [DF_TopicResults_PositiveCount] DEFAULT ((0)),
        [NegativeCount] [int] NULL CONSTRAINT [DF_TopicResults_NegativeCount] DEFAULT ((0)),
        [NeutralCount] [int] NULL CONSTRAINT [DF_TopicResults_NeutralCount] DEFAULT ((0)),
        [TopKeywords] [nvarchar](MAX) NULL,
        [RiskLevel] [nvarchar](20) NULL CONSTRAINT [DF_TopicResults_RiskLevel] DEFAULT (N'Low'),
        [AnalyzedAt] [datetime] NULL CONSTRAINT [DF_TopicResults_AnalyzedAt] DEFAULT (getdate()),
        CONSTRAINT [PK_TopicResults_ID] PRIMARY KEY CLUSTERED ([TopicID] ASC),
        CONSTRAINT [UQ_TopicResults_Dataset_Topic] UNIQUE NONCLUSTERED ([DatasetID] ASC, [TopicName] ASC)
    );
END
GO

-- Bảng [dbo].[Admissions_Leads]
IF OBJECT_ID(N'[dbo].[Admissions_Leads]', N'U') IS NULL
BEGIN
    CREATE TABLE [dbo].[Admissions_Leads] (
        [LeadID] [int] IDENTITY(1,1) NOT NULL,
        [FullName] [nvarchar](150) NOT NULL,
        [Phone] [nvarchar](50) NULL,
        [Email] [nvarchar](150) NULL,
        [HighSchool] [nvarchar](255) NULL,
        [Province] [nvarchar](100) NULL,
        [InterestedMajor] [nvarchar](150) NULL,
        [GPA_Score] [float] NULL,
        [Source] [nvarchar](100) NULL,
        [SourceJobID] [int] NULL,
        [SourceRowIndex] [int] NULL,
        [RecordFingerprint] [nvarchar](64) NULL,
        [CreatedAt] [datetime] NOT NULL CONSTRAINT [DF_AdmissionsLeads_CreatedAt] DEFAULT (getdate()),
        CONSTRAINT [PK_Admissions_Leads_ID] PRIMARY KEY CLUSTERED ([LeadID] ASC)
    );
END
GO

-- Bảng [dbo].[ApprovalRequests]
IF OBJECT_ID(N'[dbo].[ApprovalRequests]', N'U') IS NULL
BEGIN
    CREATE TABLE [dbo].[ApprovalRequests] (
        [ApprovalID] [int] IDENTITY(1,1) NOT NULL,
        [JobID] [int] NULL,
        [DepartmentID] [int] NOT NULL,
        [ActionType] [nvarchar](100) NOT NULL,
        [ActionDetailsJSON] [nvarchar](MAX) NOT NULL,
        [RequestedBy] [int] NOT NULL,
        [ApprovedBy] [int] NULL,
        [Reason] [nvarchar](500) NULL,
        [Status] [nvarchar](50) NOT NULL CONSTRAINT [DF_ApprovalRequests_Status] DEFAULT (N'Pending'),
        [Comments] [nvarchar](MAX) NULL,
        [RequestedAt] [datetime] NOT NULL CONSTRAINT [DF_ApprovalRequests_RequestedAt] DEFAULT (getdate()),
        [DecidedAt] [datetime] NULL,
        CONSTRAINT [PK_ApprovalRequests_ID] PRIMARY KEY CLUSTERED ([ApprovalID] ASC)
    );
END
GO

-- Bảng [dbo].[ChatMessages]
IF OBJECT_ID(N'[dbo].[ChatMessages]', N'U') IS NULL
BEGIN
    CREATE TABLE [dbo].[ChatMessages] (
        [MessageID] [int] IDENTITY(1,1) NOT NULL,
        [SessionID] [int] NULL,
        [Role] [nvarchar](20) NULL,
        [Content] [nvarchar](MAX) NULL,
        [CreatedAt] [datetime] NULL CONSTRAINT [DF_ChatMessages_CreatedAt] DEFAULT (getdate()),
        CONSTRAINT [PK_ChatMessages_ID] PRIMARY KEY CLUSTERED ([MessageID] ASC)
    );
END
GO

-- Bảng [dbo].[DepartmentTasks]
IF OBJECT_ID(N'[dbo].[DepartmentTasks]', N'U') IS NULL
BEGIN
    CREATE TABLE [dbo].[DepartmentTasks] (
        [TaskID] [int] IDENTITY(1,1) NOT NULL,
        [DepartmentID] [int] NOT NULL,
        [JobID] [int] NULL,
        [AssignedTo] [int] NULL,
        [TaskTitle] [nvarchar](255) NOT NULL,
        [TaskDescription] [nvarchar](MAX) NULL,
        [TaskType] [nvarchar](50) NOT NULL CONSTRAINT [DF_DepartmentTasks_TaskType] DEFAULT (N'DataCorrection'),
        [Priority] [nvarchar](20) NOT NULL CONSTRAINT [DF_DepartmentTasks_Priority] DEFAULT (N'Medium'),
        [Status] [nvarchar](50) NOT NULL CONSTRAINT [DF_DepartmentTasks_Status] DEFAULT (N'Pending'),
        [DueDate] [datetime] NULL,
        [CreatedAt] [datetime] NOT NULL CONSTRAINT [DF_DepartmentTasks_CreatedAt] DEFAULT (getdate()),
        [CompletedAt] [datetime] NULL,
        CONSTRAINT [PK_DepartmentTasks_ID] PRIMARY KEY CLUSTERED ([TaskID] ASC)
    );
END
GO

-- Bảng [dbo].[ExceptionRecords]
IF OBJECT_ID(N'[dbo].[ExceptionRecords]', N'U') IS NULL
BEGIN
    CREATE TABLE [dbo].[ExceptionRecords] (
        [ExceptionID] [int] IDENTITY(1,1) NOT NULL,
        [JobID] [int] NOT NULL,
        [RowIndex] [int] NOT NULL,
        [RawDataJSON] [nvarchar](MAX) NOT NULL,
        [ErrorField] [nvarchar](100) NULL,
        [ErrorType] [nvarchar](50) NOT NULL,
        [ErrorMessage] [nvarchar](500) NOT NULL,
        [ResolutionStatus] [nvarchar](50) NOT NULL CONSTRAINT [DF_ExceptionRecords_ResolutionStatus] DEFAULT (N'Unresolved'),
        [CorrectedDataJSON] [nvarchar](MAX) NULL,
        [ResolvedBy] [int] NULL,
        [ResolvedAt] [datetime] NULL,
        [CreatedAt] [datetime] NOT NULL CONSTRAINT [DF_ExceptionRecords_CreatedAt] DEFAULT (getdate()),
        CONSTRAINT [PK_ExceptionRecords_ID] PRIMARY KEY CLUSTERED ([ExceptionID] ASC)
    );
END
GO

-- Bảng [dbo].[ExternalSyncLogs]
IF OBJECT_ID(N'[dbo].[ExternalSyncLogs]', N'U') IS NULL
BEGIN
    CREATE TABLE [dbo].[ExternalSyncLogs] (
        [SyncLogID] [int] IDENTITY(1,1) NOT NULL,
        [ConnectorID] [int] NOT NULL,
        [JobID] [int] NULL,
        [IdempotencyKey] [nvarchar](128) NOT NULL,
        [TargetSystem] [nvarchar](100) NOT NULL,
        [ActionName] [nvarchar](100) NOT NULL,
        [PayloadHash] [nvarchar](64) NULL,
        [HTTPStatus] [int] NULL,
        [Status] [nvarchar](50) NOT NULL,
        [RetryCount] [int] NOT NULL CONSTRAINT [DF_ExternalSyncLogs_RetryCount] DEFAULT ((0)),
        [ErrorMessage] [nvarchar](MAX) NULL,
        [ExecutionTimeMs] [int] NULL,
        [SyncedAt] [datetime] NOT NULL CONSTRAINT [DF_ExternalSyncLogs_SyncedAt] DEFAULT (getdate()),
        CONSTRAINT [PK_ExternalSyncLogs_ID] PRIMARY KEY CLUSTERED ([SyncLogID] ASC)
    );
END
GO

-- Bảng [dbo].[Feedbacks]
IF OBJECT_ID(N'[dbo].[Feedbacks]', N'U') IS NULL
BEGIN
    CREATE TABLE [dbo].[Feedbacks] (
        [FeedbackID] [int] IDENTITY(1,1) NOT NULL,
        [UserID] [int] NOT NULL,
        [SessionID] [int] NULL,
        [Rating] [int] NULL,
        [Category] [nvarchar](100) NULL,
        [Comment] [nvarchar](MAX) NULL,
        [Status] [nvarchar](50) NULL CONSTRAINT [DF_Feedbacks_Status] DEFAULT ('Pending'),
        [AdminNote] [nvarchar](MAX) NULL,
        [CreatedAt] [datetime] NULL CONSTRAINT [DF_Feedbacks_CreatedAt] DEFAULT (getdate()),
        [UpdatedAt] [datetime] NULL CONSTRAINT [DF_Feedbacks_UpdatedAt] DEFAULT (getdate()),
        CONSTRAINT [PK_Feedbacks_ID] PRIMARY KEY CLUSTERED ([FeedbackID] ASC),
        CONSTRAINT [CK_Feedbacks_Rule] CHECK ([Rating]>=(1) AND [Rating]<=(5))
    );
END
GO

-- Bảng [dbo].[Finance_Transactions]
IF OBJECT_ID(N'[dbo].[Finance_Transactions]', N'U') IS NULL
BEGIN
    CREATE TABLE [dbo].[Finance_Transactions] (
        [TransactionID] [int] IDENTITY(1,1) NOT NULL,
        [StudentID] [nvarchar](50) NULL,
        [Amount] [decimal](18, 2) NOT NULL,
        [TransactionDate] [datetime] NOT NULL,
        [BankReferenceCode] [nvarchar](100) NULL,
        [TransferContent] [nvarchar](500) NULL,
        [Semester] [nvarchar](50) NULL,
        [ReconciliationStatus] [nvarchar](50) NOT NULL CONSTRAINT [DF_FinanceTransactions_ReconciliationStatus] DEFAULT (N'Unreconciled'),
        [SourceJobID] [int] NULL,
        [SourceRowIndex] [int] NULL,
        [RecordFingerprint] [nvarchar](64) NULL,
        [CreatedAt] [datetime] NOT NULL CONSTRAINT [DF_FinanceTransactions_CreatedAt] DEFAULT (getdate()),
        CONSTRAINT [PK_Finance_Transactions_ID] PRIMARY KEY CLUSTERED ([TransactionID] ASC)
    );
END
GO

-- Bảng [dbo].[SocialComments]
IF OBJECT_ID(N'[dbo].[SocialComments]', N'U') IS NULL
BEGIN
    CREATE TABLE [dbo].[SocialComments] (
        [CommentID] [int] IDENTITY(1,1) NOT NULL,
        [PostID] [int] NOT NULL,
        [ExternalCommentID] [nvarchar](100) NULL,
        [AuthorName] [nvarchar](150) NULL,
        [CommentText] [nvarchar](MAX) NOT NULL,
        [CommentDate] [datetime] NULL,
        [LikeCount] [int] NULL CONSTRAINT [DF_SocialComments_LikeCount] DEFAULT ((0)),
        [Sentiment] [nvarchar](20) NULL CONSTRAINT [DF_SocialComments_Sentiment] DEFAULT (N'Neutral'),
        [SentimentScore] [float] NULL CONSTRAINT [DF_SocialComments_SentimentScore] DEFAULT ((0.0)),
        [TopicCategory] [nvarchar](100) NULL CONSTRAINT [DF_SocialComments_TopicCategory] DEFAULT (N'Chung'),
        [Keywords] [nvarchar](MAX) NULL,
        CONSTRAINT [PK_SocialComments_ID] PRIMARY KEY CLUSTERED ([CommentID] ASC)
    );
END
GO

-- Bảng [dbo].[StudentAffairs_Records]
IF OBJECT_ID(N'[dbo].[StudentAffairs_Records]', N'U') IS NULL
BEGIN
    CREATE TABLE [dbo].[StudentAffairs_Records] (
        [RecordID] [int] IDENTITY(1,1) NOT NULL,
        [StudentID] [nvarchar](50) NOT NULL,
        [Semester] [nvarchar](50) NULL,
        [AcademicScore] [float] NULL,
        [TrainingScore] [float] NULL,
        [ScholarshipLevel] [nvarchar](100) NULL,
        [DisciplinaryStatus] [nvarchar](100) NULL,
        [EligibilityStatus] [nvarchar](50) NULL,
        [ReviewStatus] [nvarchar](50) NOT NULL CONSTRAINT [DF_StudentAffairs_ReviewStatus] DEFAULT (N'PendingReview'),
        [SourceJobID] [int] NULL,
        [SourceRowIndex] [int] NULL,
        [CreatedAt] [datetime] NOT NULL CONSTRAINT [DF_StudentAffairs_CreatedAt] DEFAULT (getdate()),
        CONSTRAINT [PK_StudentAffairs_Records_ID] PRIMARY KEY CLUSTERED ([RecordID] ASC)
    );
END
GO

-- Bảng [dbo].[Academic_GradeProposals]
IF OBJECT_ID(N'[dbo].[Academic_GradeProposals]', N'U') IS NULL
BEGIN
    CREATE TABLE [dbo].[Academic_GradeProposals] (
        [ProposalID] [int] IDENTITY(1,1) NOT NULL,
        [StudentID] [nvarchar](50) NOT NULL,
        [CourseCode] [nvarchar](50) NOT NULL,
        [ClassSection] [nvarchar](50) NULL,
        [AttendanceScore] [float] NULL,
        [MidtermScore] [float] NULL,
        [FinalScore] [float] NULL,
        [TotalScore] [float] NULL,
        [LetterGrade] [nvarchar](10) NULL,
        [Semester] [nvarchar](50) NULL,
        [ApprovalStatus] [nvarchar](50) NOT NULL CONSTRAINT [DF_AcademicGradeProposals_ApprovalStatus] DEFAULT (N'PendingApproval'),
        [ApprovalID] [int] NULL,
        [SourceJobID] [int] NULL,
        [SourceRowIndex] [int] NULL,
        [CreatedAt] [datetime] NOT NULL CONSTRAINT [DF_AcademicGradeProposals_CreatedAt] DEFAULT (getdate()),
        CONSTRAINT [PK_Academic_GradeProposals_ID] PRIMARY KEY CLUSTERED ([ProposalID] ASC)
    );
END
GO

-- Bảng [dbo].[SocialReplyPublishes]
IF OBJECT_ID(N'[dbo].[SocialReplyPublishes]', N'U') IS NULL
BEGIN
    CREATE TABLE [dbo].[SocialReplyPublishes] (
        [PublishID] [int] IDENTITY(1,1) NOT NULL,
        [TaskID] [int] NULL,
        [CommentID] [int] NULL,
        [ApprovalID] [int] NULL,
        [Platform] [nvarchar](40) NOT NULL CONSTRAINT [DF_SocialReplyPublishes_Platform] DEFAULT (N'Sandbox'),
        [ExternalPostID] [nvarchar](150) NULL,
        [ExternalCommentID] [nvarchar](150) NULL,
        [TargetAuthor] [nvarchar](150) NULL,
        [TargetCommentText] [nvarchar](MAX) NULL,
        [TargetUrl] [nvarchar](500) NULL,
        [ReplyText] [nvarchar](MAX) NOT NULL,
        [CrisisLevel] [nvarchar](40) NULL,
        [Status] [nvarchar](40) NOT NULL CONSTRAINT [DF_SocialReplyPublishes_Status] DEFAULT (N'PendingApproval'),
        [IdempotencyKey] [nvarchar](128) NOT NULL,
        [PublishedReplyID] [nvarchar](150) NULL,
        [PublishedUrl] [nvarchar](500) NULL,
        [ErrorMessage] [nvarchar](1000) NULL,
        [CreatedBy] [int] NULL,
        [ApprovedBy] [int] NULL,
        [PublishedAt] [datetime] NULL,
        [CreatedAt] [datetime] NOT NULL CONSTRAINT [DF_SocialReplyPublishes_CreatedAt] DEFAULT (getdate()),
        [UpdatedAt] [datetime] NOT NULL CONSTRAINT [DF_SocialReplyPublishes_UpdatedAt] DEFAULT (getdate()),
        CONSTRAINT [PK_SocialReplyPublishes_ID] PRIMARY KEY CLUSTERED ([PublishID] ASC),
        CONSTRAINT [UQ_SocialReplyPublishes_IdempotencyKey] UNIQUE NONCLUSTERED ([IdempotencyKey] ASC)
    );
END
GO

-- =============================================================================
-- 3. THÊM TOÀN BỘ KHÓA NGOẠI (FOREIGN KEYS)
-- =============================================================================

IF OBJECT_ID(N'[dbo].[FK_AcademicGradeProposals_ApprovalRequests]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[Academic_GradeProposals] WITH CHECK ADD CONSTRAINT [FK_AcademicGradeProposals_ApprovalRequests]
        FOREIGN KEY ([ApprovalID]) REFERENCES [dbo].[ApprovalRequests] ([ApprovalID]) ON DELETE SET NULL;
    ALTER TABLE [dbo].[Academic_GradeProposals] CHECK CONSTRAINT [FK_AcademicGradeProposals_ApprovalRequests];
END
GO
IF OBJECT_ID(N'[dbo].[FK_AcademicGradeProposals_IngestionJobs]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[Academic_GradeProposals] WITH CHECK ADD CONSTRAINT [FK_AcademicGradeProposals_IngestionJobs]
        FOREIGN KEY ([SourceJobID]) REFERENCES [dbo].[IngestionJobs] ([JobID]) ON DELETE SET NULL;
    ALTER TABLE [dbo].[Academic_GradeProposals] CHECK CONSTRAINT [FK_AcademicGradeProposals_IngestionJobs];
END
GO
IF OBJECT_ID(N'[dbo].[FK_AdmissionsLeads_IngestionJobs]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[Admissions_Leads] WITH CHECK ADD CONSTRAINT [FK_AdmissionsLeads_IngestionJobs]
        FOREIGN KEY ([SourceJobID]) REFERENCES [dbo].[IngestionJobs] ([JobID]) ON DELETE SET NULL;
    ALTER TABLE [dbo].[Admissions_Leads] CHECK CONSTRAINT [FK_AdmissionsLeads_IngestionJobs];
END
GO
IF OBJECT_ID(N'[dbo].[FK_ApprovalRequests_ApprovedBy]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[ApprovalRequests] WITH CHECK ADD CONSTRAINT [FK_ApprovalRequests_ApprovedBy]
        FOREIGN KEY ([ApprovedBy]) REFERENCES [dbo].[Users] ([UserID]);
    ALTER TABLE [dbo].[ApprovalRequests] CHECK CONSTRAINT [FK_ApprovalRequests_ApprovedBy];
END
GO
IF OBJECT_ID(N'[dbo].[FK_ApprovalRequests_Departments]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[ApprovalRequests] WITH CHECK ADD CONSTRAINT [FK_ApprovalRequests_Departments]
        FOREIGN KEY ([DepartmentID]) REFERENCES [dbo].[Departments] ([DepartmentID]);
    ALTER TABLE [dbo].[ApprovalRequests] CHECK CONSTRAINT [FK_ApprovalRequests_Departments];
END
GO
IF OBJECT_ID(N'[dbo].[FK_ApprovalRequests_IngestionJobs]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[ApprovalRequests] WITH CHECK ADD CONSTRAINT [FK_ApprovalRequests_IngestionJobs]
        FOREIGN KEY ([JobID]) REFERENCES [dbo].[IngestionJobs] ([JobID]) ON DELETE SET NULL;
    ALTER TABLE [dbo].[ApprovalRequests] CHECK CONSTRAINT [FK_ApprovalRequests_IngestionJobs];
END
GO
IF OBJECT_ID(N'[dbo].[FK_ApprovalRequests_RequestedBy]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[ApprovalRequests] WITH CHECK ADD CONSTRAINT [FK_ApprovalRequests_RequestedBy]
        FOREIGN KEY ([RequestedBy]) REFERENCES [dbo].[Users] ([UserID]);
    ALTER TABLE [dbo].[ApprovalRequests] CHECK CONSTRAINT [FK_ApprovalRequests_RequestedBy];
END
GO
IF OBJECT_ID(N'[dbo].[FK_AuditLogs_Departments]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[AuditLogs] WITH CHECK ADD CONSTRAINT [FK_AuditLogs_Departments]
        FOREIGN KEY ([DepartmentID]) REFERENCES [dbo].[Departments] ([DepartmentID]) ON DELETE SET NULL;
    ALTER TABLE [dbo].[AuditLogs] CHECK CONSTRAINT [FK_AuditLogs_Departments];
END
GO
IF OBJECT_ID(N'[dbo].[FK_AuditLogs_Users]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[AuditLogs] WITH CHECK ADD CONSTRAINT [FK_AuditLogs_Users]
        FOREIGN KEY ([ActorID]) REFERENCES [dbo].[Users] ([UserID]) ON DELETE SET NULL;
    ALTER TABLE [dbo].[AuditLogs] CHECK CONSTRAINT [FK_AuditLogs_Users];
END
GO
IF OBJECT_ID(N'[dbo].[FK_ChatMessages_ChatSessions_SessionID]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[ChatMessages] WITH CHECK ADD CONSTRAINT [FK_ChatMessages_ChatSessions_SessionID]
        FOREIGN KEY ([SessionID]) REFERENCES [dbo].[ChatSessions] ([SessionID]) ON DELETE CASCADE;
    ALTER TABLE [dbo].[ChatMessages] CHECK CONSTRAINT [FK_ChatMessages_ChatSessions_SessionID];
END
GO
IF OBJECT_ID(N'[dbo].[FK_ChatSessions_SocialDatasets_DatasetID]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[ChatSessions] WITH CHECK ADD CONSTRAINT [FK_ChatSessions_SocialDatasets_DatasetID]
        FOREIGN KEY ([DatasetID]) REFERENCES [dbo].[SocialDatasets] ([DatasetID]);
    ALTER TABLE [dbo].[ChatSessions] CHECK CONSTRAINT [FK_ChatSessions_SocialDatasets_DatasetID];
END
GO
IF OBJECT_ID(N'[dbo].[FK_ChatSessions_ExcelFiles_FileID]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[ChatSessions] WITH CHECK ADD CONSTRAINT [FK_ChatSessions_ExcelFiles_FileID]
        FOREIGN KEY ([FileID]) REFERENCES [dbo].[ExcelFiles] ([FileID]);
    ALTER TABLE [dbo].[ChatSessions] CHECK CONSTRAINT [FK_ChatSessions_ExcelFiles_FileID];
END
GO
IF OBJECT_ID(N'[dbo].[FK_ChatSessions_Users_UserID]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[ChatSessions] WITH CHECK ADD CONSTRAINT [FK_ChatSessions_Users_UserID]
        FOREIGN KEY ([UserID]) REFERENCES [dbo].[Users] ([UserID]) ON DELETE CASCADE;
    ALTER TABLE [dbo].[ChatSessions] CHECK CONSTRAINT [FK_ChatSessions_Users_UserID];
END
GO
IF OBJECT_ID(N'[dbo].[FK_ConnectorConfigs_Departments]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[ConnectorConfigs] WITH CHECK ADD CONSTRAINT [FK_ConnectorConfigs_Departments]
        FOREIGN KEY ([DepartmentID]) REFERENCES [dbo].[Departments] ([DepartmentID]) ON DELETE SET NULL;
    ALTER TABLE [dbo].[ConnectorConfigs] CHECK CONSTRAINT [FK_ConnectorConfigs_Departments];
END
GO
IF OBJECT_ID(N'[dbo].[FK_DepartmentTasks_Departments]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[DepartmentTasks] WITH CHECK ADD CONSTRAINT [FK_DepartmentTasks_Departments]
        FOREIGN KEY ([DepartmentID]) REFERENCES [dbo].[Departments] ([DepartmentID]);
    ALTER TABLE [dbo].[DepartmentTasks] CHECK CONSTRAINT [FK_DepartmentTasks_Departments];
END
GO
IF OBJECT_ID(N'[dbo].[FK_DepartmentTasks_IngestionJobs]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[DepartmentTasks] WITH CHECK ADD CONSTRAINT [FK_DepartmentTasks_IngestionJobs]
        FOREIGN KEY ([JobID]) REFERENCES [dbo].[IngestionJobs] ([JobID]) ON DELETE SET NULL;
    ALTER TABLE [dbo].[DepartmentTasks] CHECK CONSTRAINT [FK_DepartmentTasks_IngestionJobs];
END
GO
IF OBJECT_ID(N'[dbo].[FK_DepartmentTasks_Users]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[DepartmentTasks] WITH CHECK ADD CONSTRAINT [FK_DepartmentTasks_Users]
        FOREIGN KEY ([AssignedTo]) REFERENCES [dbo].[Users] ([UserID]) ON DELETE SET NULL;
    ALTER TABLE [dbo].[DepartmentTasks] CHECK CONSTRAINT [FK_DepartmentTasks_Users];
END
GO
IF OBJECT_ID(N'[dbo].[FK_ExcelFiles_Users_UserID]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[ExcelFiles] WITH CHECK ADD CONSTRAINT [FK_ExcelFiles_Users_UserID]
        FOREIGN KEY ([UserID]) REFERENCES [dbo].[Users] ([UserID]) ON DELETE CASCADE;
    ALTER TABLE [dbo].[ExcelFiles] CHECK CONSTRAINT [FK_ExcelFiles_Users_UserID];
END
GO
IF OBJECT_ID(N'[dbo].[FK_ExceptionRecords_IngestionJobs]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[ExceptionRecords] WITH CHECK ADD CONSTRAINT [FK_ExceptionRecords_IngestionJobs]
        FOREIGN KEY ([JobID]) REFERENCES [dbo].[IngestionJobs] ([JobID]) ON DELETE CASCADE;
    ALTER TABLE [dbo].[ExceptionRecords] CHECK CONSTRAINT [FK_ExceptionRecords_IngestionJobs];
END
GO
IF OBJECT_ID(N'[dbo].[FK_ExceptionRecords_Users]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[ExceptionRecords] WITH CHECK ADD CONSTRAINT [FK_ExceptionRecords_Users]
        FOREIGN KEY ([ResolvedBy]) REFERENCES [dbo].[Users] ([UserID]) ON DELETE SET NULL;
    ALTER TABLE [dbo].[ExceptionRecords] CHECK CONSTRAINT [FK_ExceptionRecords_Users];
END
GO
IF OBJECT_ID(N'[dbo].[FK_ExternalSyncLogs_ConnectorConfigs]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[ExternalSyncLogs] WITH CHECK ADD CONSTRAINT [FK_ExternalSyncLogs_ConnectorConfigs]
        FOREIGN KEY ([ConnectorID]) REFERENCES [dbo].[ConnectorConfigs] ([ConnectorID]);
    ALTER TABLE [dbo].[ExternalSyncLogs] CHECK CONSTRAINT [FK_ExternalSyncLogs_ConnectorConfigs];
END
GO
IF OBJECT_ID(N'[dbo].[FK_ExternalSyncLogs_IngestionJobs]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[ExternalSyncLogs] WITH CHECK ADD CONSTRAINT [FK_ExternalSyncLogs_IngestionJobs]
        FOREIGN KEY ([JobID]) REFERENCES [dbo].[IngestionJobs] ([JobID]) ON DELETE SET NULL;
    ALTER TABLE [dbo].[ExternalSyncLogs] CHECK CONSTRAINT [FK_ExternalSyncLogs_IngestionJobs];
END
GO
IF OBJECT_ID(N'[dbo].[FK_Feedbacks_ChatSessions_SessionID]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[Feedbacks] WITH CHECK ADD CONSTRAINT [FK_Feedbacks_ChatSessions_SessionID]
        FOREIGN KEY ([SessionID]) REFERENCES [dbo].[ChatSessions] ([SessionID]);
    ALTER TABLE [dbo].[Feedbacks] CHECK CONSTRAINT [FK_Feedbacks_ChatSessions_SessionID];
END
GO
IF OBJECT_ID(N'[dbo].[FK_Feedbacks_Users_UserID]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[Feedbacks] WITH CHECK ADD CONSTRAINT [FK_Feedbacks_Users_UserID]
        FOREIGN KEY ([UserID]) REFERENCES [dbo].[Users] ([UserID]);
    ALTER TABLE [dbo].[Feedbacks] CHECK CONSTRAINT [FK_Feedbacks_Users_UserID];
END
GO
IF OBJECT_ID(N'[dbo].[FK_FinanceTransactions_IngestionJobs]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[Finance_Transactions] WITH CHECK ADD CONSTRAINT [FK_FinanceTransactions_IngestionJobs]
        FOREIGN KEY ([SourceJobID]) REFERENCES [dbo].[IngestionJobs] ([JobID]) ON DELETE SET NULL;
    ALTER TABLE [dbo].[Finance_Transactions] CHECK CONSTRAINT [FK_FinanceTransactions_IngestionJobs];
END
GO
IF OBJECT_ID(N'[dbo].[FK_User_Google]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[GoogleAccounts] WITH CHECK ADD CONSTRAINT [FK_User_Google]
        FOREIGN KEY ([UserID]) REFERENCES [dbo].[Users] ([UserID]) ON DELETE CASCADE;
    ALTER TABLE [dbo].[GoogleAccounts] CHECK CONSTRAINT [FK_User_Google];
END
GO
IF OBJECT_ID(N'[dbo].[FK_IngestionJobs_Departments]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[IngestionJobs] WITH CHECK ADD CONSTRAINT [FK_IngestionJobs_Departments]
        FOREIGN KEY ([DepartmentID]) REFERENCES [dbo].[Departments] ([DepartmentID]) ON DELETE SET NULL;
    ALTER TABLE [dbo].[IngestionJobs] CHECK CONSTRAINT [FK_IngestionJobs_Departments];
END
GO
IF OBJECT_ID(N'[dbo].[FK_IngestionJobs_ExcelFiles]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[IngestionJobs] WITH CHECK ADD CONSTRAINT [FK_IngestionJobs_ExcelFiles]
        FOREIGN KEY ([ExcelFileID]) REFERENCES [dbo].[ExcelFiles] ([FileID]) ON DELETE SET NULL;
    ALTER TABLE [dbo].[IngestionJobs] CHECK CONSTRAINT [FK_IngestionJobs_ExcelFiles];
END
GO
IF OBJECT_ID(N'[dbo].[FK_IngestionJobs_SocialDatasets]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[IngestionJobs] WITH CHECK ADD CONSTRAINT [FK_IngestionJobs_SocialDatasets]
        FOREIGN KEY ([SocialDatasetID]) REFERENCES [dbo].[SocialDatasets] ([DatasetID]) ON DELETE SET NULL;
    ALTER TABLE [dbo].[IngestionJobs] CHECK CONSTRAINT [FK_IngestionJobs_SocialDatasets];
END
GO
IF OBJECT_ID(N'[dbo].[FK_IngestionJobs_Users]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[IngestionJobs] WITH CHECK ADD CONSTRAINT [FK_IngestionJobs_Users]
        FOREIGN KEY ([UserID]) REFERENCES [dbo].[Users] ([UserID]);
    ALTER TABLE [dbo].[IngestionJobs] CHECK CONSTRAINT [FK_IngestionJobs_Users];
END
GO
IF OBJECT_ID(N'[dbo].[FK_Reports_SocialDatasets_DatasetID]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[Reports] WITH CHECK ADD CONSTRAINT [FK_Reports_SocialDatasets_DatasetID]
        FOREIGN KEY ([DatasetID]) REFERENCES [dbo].[SocialDatasets] ([DatasetID]);
    ALTER TABLE [dbo].[Reports] CHECK CONSTRAINT [FK_Reports_SocialDatasets_DatasetID];
END
GO
IF OBJECT_ID(N'[dbo].[FK_Reports_ExcelFiles_FileID]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[Reports] WITH CHECK ADD CONSTRAINT [FK_Reports_ExcelFiles_FileID]
        FOREIGN KEY ([FileID]) REFERENCES [dbo].[ExcelFiles] ([FileID]) ON DELETE CASCADE;
    ALTER TABLE [dbo].[Reports] CHECK CONSTRAINT [FK_Reports_ExcelFiles_FileID];
END
GO
IF OBJECT_ID(N'[dbo].[FK_SchemaMappings_Departments]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[SchemaMappings] WITH CHECK ADD CONSTRAINT [FK_SchemaMappings_Departments]
        FOREIGN KEY ([DepartmentID]) REFERENCES [dbo].[Departments] ([DepartmentID]);
    ALTER TABLE [dbo].[SchemaMappings] CHECK CONSTRAINT [FK_SchemaMappings_Departments];
END
GO
IF OBJECT_ID(N'[dbo].[FK_SchemaMappings_Users]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[SchemaMappings] WITH CHECK ADD CONSTRAINT [FK_SchemaMappings_Users]
        FOREIGN KEY ([CreatedBy]) REFERENCES [dbo].[Users] ([UserID]) ON DELETE SET NULL;
    ALTER TABLE [dbo].[SchemaMappings] CHECK CONSTRAINT [FK_SchemaMappings_Users];
END
GO
IF OBJECT_ID(N'[dbo].[FK_SentimentResults_SocialDatasets_DatasetID]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[SentimentResults] WITH CHECK ADD CONSTRAINT [FK_SentimentResults_SocialDatasets_DatasetID]
        FOREIGN KEY ([DatasetID]) REFERENCES [dbo].[SocialDatasets] ([DatasetID]) ON DELETE CASCADE;
    ALTER TABLE [dbo].[SentimentResults] CHECK CONSTRAINT [FK_SentimentResults_SocialDatasets_DatasetID];
END
GO
IF OBJECT_ID(N'[dbo].[FK_SocialComments_SocialPosts_PostID]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[SocialComments] WITH CHECK ADD CONSTRAINT [FK_SocialComments_SocialPosts_PostID]
        FOREIGN KEY ([PostID]) REFERENCES [dbo].[SocialPosts] ([PostID]) ON DELETE CASCADE;
    ALTER TABLE [dbo].[SocialComments] CHECK CONSTRAINT [FK_SocialComments_SocialPosts_PostID];
END
GO
IF OBJECT_ID(N'[dbo].[FK_SocialDatasets_Users_UserID]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[SocialDatasets] WITH CHECK ADD CONSTRAINT [FK_SocialDatasets_Users_UserID]
        FOREIGN KEY ([UserID]) REFERENCES [dbo].[Users] ([UserID]);
    ALTER TABLE [dbo].[SocialDatasets] CHECK CONSTRAINT [FK_SocialDatasets_Users_UserID];
END
GO
IF OBJECT_ID(N'[dbo].[FK_SocialPosts_SocialDatasets_DatasetID]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[SocialPosts] WITH CHECK ADD CONSTRAINT [FK_SocialPosts_SocialDatasets_DatasetID]
        FOREIGN KEY ([DatasetID]) REFERENCES [dbo].[SocialDatasets] ([DatasetID]) ON DELETE CASCADE;
    ALTER TABLE [dbo].[SocialPosts] CHECK CONSTRAINT [FK_SocialPosts_SocialDatasets_DatasetID];
END
GO
IF OBJECT_ID(N'[dbo].[FK_SocialRecommendations_SocialDatasets_DatasetID]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[SocialRecommendations] WITH CHECK ADD CONSTRAINT [FK_SocialRecommendations_SocialDatasets_DatasetID]
        FOREIGN KEY ([DatasetID]) REFERENCES [dbo].[SocialDatasets] ([DatasetID]) ON DELETE CASCADE;
    ALTER TABLE [dbo].[SocialRecommendations] CHECK CONSTRAINT [FK_SocialRecommendations_SocialDatasets_DatasetID];
END
GO
IF OBJECT_ID(N'[dbo].[FK_SocialReplyPublishes_Approval]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[SocialReplyPublishes] WITH CHECK ADD CONSTRAINT [FK_SocialReplyPublishes_Approval]
        FOREIGN KEY ([ApprovalID]) REFERENCES [dbo].[ApprovalRequests] ([ApprovalID]) ON DELETE SET NULL;
    ALTER TABLE [dbo].[SocialReplyPublishes] CHECK CONSTRAINT [FK_SocialReplyPublishes_Approval];
END
GO
IF OBJECT_ID(N'[dbo].[FK_SocialReplyPublishes_Comment]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[SocialReplyPublishes] WITH CHECK ADD CONSTRAINT [FK_SocialReplyPublishes_Comment]
        FOREIGN KEY ([CommentID]) REFERENCES [dbo].[SocialComments] ([CommentID]) ON DELETE SET NULL;
    ALTER TABLE [dbo].[SocialReplyPublishes] CHECK CONSTRAINT [FK_SocialReplyPublishes_Comment];
END
GO
IF OBJECT_ID(N'[dbo].[FK_SocialReplyPublishes_Task]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[SocialReplyPublishes] WITH CHECK ADD CONSTRAINT [FK_SocialReplyPublishes_Task]
        FOREIGN KEY ([TaskID]) REFERENCES [dbo].[DepartmentTasks] ([TaskID]) ON DELETE SET NULL;
    ALTER TABLE [dbo].[SocialReplyPublishes] CHECK CONSTRAINT [FK_SocialReplyPublishes_Task];
END
GO
IF OBJECT_ID(N'[dbo].[FK_SocialSourceConnectors_SocialDatasets]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[SocialSourceConnectors] WITH CHECK ADD CONSTRAINT [FK_SocialSourceConnectors_SocialDatasets]
        FOREIGN KEY ([LastDatasetID]) REFERENCES [dbo].[SocialDatasets] ([DatasetID]) ON DELETE SET NULL;
    ALTER TABLE [dbo].[SocialSourceConnectors] CHECK CONSTRAINT [FK_SocialSourceConnectors_SocialDatasets];
END
GO
IF OBJECT_ID(N'[dbo].[FK_SocialSourceConnectors_Users]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[SocialSourceConnectors] WITH CHECK ADD CONSTRAINT [FK_SocialSourceConnectors_Users]
        FOREIGN KEY ([UserID]) REFERENCES [dbo].[Users] ([UserID]) ON DELETE CASCADE;
    ALTER TABLE [dbo].[SocialSourceConnectors] CHECK CONSTRAINT [FK_SocialSourceConnectors_Users];
END
GO
IF OBJECT_ID(N'[dbo].[FK_SocialTrendResults_SocialDatasets_DatasetID]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[SocialTrendResults] WITH CHECK ADD CONSTRAINT [FK_SocialTrendResults_SocialDatasets_DatasetID]
        FOREIGN KEY ([DatasetID]) REFERENCES [dbo].[SocialDatasets] ([DatasetID]) ON DELETE CASCADE;
    ALTER TABLE [dbo].[SocialTrendResults] CHECK CONSTRAINT [FK_SocialTrendResults_SocialDatasets_DatasetID];
END
GO
IF OBJECT_ID(N'[dbo].[FK_StudentAffairs_IngestionJobs]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[StudentAffairs_Records] WITH CHECK ADD CONSTRAINT [FK_StudentAffairs_IngestionJobs]
        FOREIGN KEY ([SourceJobID]) REFERENCES [dbo].[IngestionJobs] ([JobID]) ON DELETE SET NULL;
    ALTER TABLE [dbo].[StudentAffairs_Records] CHECK CONSTRAINT [FK_StudentAffairs_IngestionJobs];
END
GO
IF OBJECT_ID(N'[dbo].[FK_TokenLogs_Users_UserID]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[TokenLogs] WITH CHECK ADD CONSTRAINT [FK_TokenLogs_Users_UserID]
        FOREIGN KEY ([UserID]) REFERENCES [dbo].[Users] ([UserID]);
    ALTER TABLE [dbo].[TokenLogs] CHECK CONSTRAINT [FK_TokenLogs_Users_UserID];
END
GO
IF OBJECT_ID(N'[dbo].[FK_TopicResults_SocialDatasets_DatasetID]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[TopicResults] WITH CHECK ADD CONSTRAINT [FK_TopicResults_SocialDatasets_DatasetID]
        FOREIGN KEY ([DatasetID]) REFERENCES [dbo].[SocialDatasets] ([DatasetID]) ON DELETE CASCADE;
    ALTER TABLE [dbo].[TopicResults] CHECK CONSTRAINT [FK_TopicResults_SocialDatasets_DatasetID];
END
GO
IF OBJECT_ID(N'[dbo].[FK_UserDeptRoles_Departments]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[UserDepartmentRoles] WITH CHECK ADD CONSTRAINT [FK_UserDeptRoles_Departments]
        FOREIGN KEY ([DepartmentID]) REFERENCES [dbo].[Departments] ([DepartmentID]) ON DELETE CASCADE;
    ALTER TABLE [dbo].[UserDepartmentRoles] CHECK CONSTRAINT [FK_UserDeptRoles_Departments];
END
GO
IF OBJECT_ID(N'[dbo].[FK_UserDeptRoles_Users]', N'F') IS NULL
BEGIN
    ALTER TABLE [dbo].[UserDepartmentRoles] WITH CHECK ADD CONSTRAINT [FK_UserDeptRoles_Users]
        FOREIGN KEY ([UserID]) REFERENCES [dbo].[Users] ([UserID]) ON DELETE CASCADE;
    ALTER TABLE [dbo].[UserDepartmentRoles] CHECK CONSTRAINT [FK_UserDeptRoles_Users];
END
GO

-- =============================================================================
-- 4. TẠO TOÀN BỘ CHỈ MỤC TỐI ƯU TRUY VẤN (INDEXES)
-- =============================================================================

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_AcademicGradeProposals_Job' AND object_id = OBJECT_ID(N'[dbo].[Academic_GradeProposals]'))
BEGIN
    CREATE NONCLUSTERED INDEX [IX_AcademicGradeProposals_Job] ON [dbo].[Academic_GradeProposals] ([SourceJobID] ASC);
END
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_AcademicGradeProposals_StudentID' AND object_id = OBJECT_ID(N'[dbo].[Academic_GradeProposals]'))
BEGIN
    CREATE NONCLUSTERED INDEX [IX_AcademicGradeProposals_StudentID] ON [dbo].[Academic_GradeProposals] ([StudentID] ASC, [CourseCode] ASC);
END
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'UQ_AcademicGradeProposals_Job_Row' AND object_id = OBJECT_ID(N'[dbo].[Academic_GradeProposals]'))
BEGIN
    CREATE UNIQUE NONCLUSTERED INDEX [UQ_AcademicGradeProposals_Job_Row] ON [dbo].[Academic_GradeProposals] ([SourceJobID] ASC, [SourceRowIndex] ASC) WHERE ([SourceJobID] IS NOT NULL AND [SourceRowIndex] IS NOT NULL);
END
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_AdmissionsLeads_Email' AND object_id = OBJECT_ID(N'[dbo].[Admissions_Leads]'))
BEGIN
    CREATE NONCLUSTERED INDEX [IX_AdmissionsLeads_Email] ON [dbo].[Admissions_Leads] ([Email] ASC);
END
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_AdmissionsLeads_Job' AND object_id = OBJECT_ID(N'[dbo].[Admissions_Leads]'))
BEGIN
    CREATE NONCLUSTERED INDEX [IX_AdmissionsLeads_Job] ON [dbo].[Admissions_Leads] ([SourceJobID] ASC);
END
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_AdmissionsLeads_Phone' AND object_id = OBJECT_ID(N'[dbo].[Admissions_Leads]'))
BEGIN
    CREATE NONCLUSTERED INDEX [IX_AdmissionsLeads_Phone] ON [dbo].[Admissions_Leads] ([Phone] ASC);
END
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'UQ_AdmissionsLeads_Job_Row' AND object_id = OBJECT_ID(N'[dbo].[Admissions_Leads]'))
BEGIN
    CREATE UNIQUE NONCLUSTERED INDEX [UQ_AdmissionsLeads_Job_Row] ON [dbo].[Admissions_Leads] ([SourceJobID] ASC, [SourceRowIndex] ASC) WHERE ([SourceJobID] IS NOT NULL AND [SourceRowIndex] IS NOT NULL);
END
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_ApprovalRequests_Dept_Status' AND object_id = OBJECT_ID(N'[dbo].[ApprovalRequests]'))
BEGIN
    CREATE NONCLUSTERED INDEX [IX_ApprovalRequests_Dept_Status] ON [dbo].[ApprovalRequests] ([DepartmentID] ASC, [Status] ASC);
END
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_ApprovalRequests_RequestedBy' AND object_id = OBJECT_ID(N'[dbo].[ApprovalRequests]'))
BEGIN
    CREATE NONCLUSTERED INDEX [IX_ApprovalRequests_RequestedBy] ON [dbo].[ApprovalRequests] ([RequestedBy] ASC);
END
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_AuditLogs_ActionName' AND object_id = OBJECT_ID(N'[dbo].[AuditLogs]'))
BEGIN
    CREATE NONCLUSTERED INDEX [IX_AuditLogs_ActionName] ON [dbo].[AuditLogs] ([ActionName] ASC);
END
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_AuditLogs_DepartmentID' AND object_id = OBJECT_ID(N'[dbo].[AuditLogs]'))
BEGIN
    CREATE NONCLUSTERED INDEX [IX_AuditLogs_DepartmentID] ON [dbo].[AuditLogs] ([DepartmentID] ASC);
END
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_AuditLogs_Timestamp' AND object_id = OBJECT_ID(N'[dbo].[AuditLogs]'))
BEGIN
    CREATE NONCLUSTERED INDEX [IX_AuditLogs_Timestamp] ON [dbo].[AuditLogs] ([Timestamp] DESC);
END
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_DepartmentTasks_AssignedTo' AND object_id = OBJECT_ID(N'[dbo].[DepartmentTasks]'))
BEGIN
    CREATE NONCLUSTERED INDEX [IX_DepartmentTasks_AssignedTo] ON [dbo].[DepartmentTasks] ([AssignedTo] ASC);
END
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_DepartmentTasks_Dept_Status' AND object_id = OBJECT_ID(N'[dbo].[DepartmentTasks]'))
BEGIN
    CREATE NONCLUSTERED INDEX [IX_DepartmentTasks_Dept_Status] ON [dbo].[DepartmentTasks] ([DepartmentID] ASC, [Status] ASC);
END
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_ExceptionRecords_JobID' AND object_id = OBJECT_ID(N'[dbo].[ExceptionRecords]'))
BEGIN
    CREATE NONCLUSTERED INDEX [IX_ExceptionRecords_JobID] ON [dbo].[ExceptionRecords] ([JobID] ASC, [ResolutionStatus] ASC);
END
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_ExternalSyncLogs_ConnectorID' AND object_id = OBJECT_ID(N'[dbo].[ExternalSyncLogs]'))
BEGIN
    CREATE NONCLUSTERED INDEX [IX_ExternalSyncLogs_ConnectorID] ON [dbo].[ExternalSyncLogs] ([ConnectorID] ASC);
END
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_ExternalSyncLogs_IdempotencyKey' AND object_id = OBJECT_ID(N'[dbo].[ExternalSyncLogs]'))
BEGIN
    CREATE NONCLUSTERED INDEX [IX_ExternalSyncLogs_IdempotencyKey] ON [dbo].[ExternalSyncLogs] ([IdempotencyKey] ASC);
END
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_ExternalSyncLogs_SyncedAt' AND object_id = OBJECT_ID(N'[dbo].[ExternalSyncLogs]'))
BEGIN
    CREATE NONCLUSTERED INDEX [IX_ExternalSyncLogs_SyncedAt] ON [dbo].[ExternalSyncLogs] ([SyncedAt] DESC);
END
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_FinanceTransactions_BankRef' AND object_id = OBJECT_ID(N'[dbo].[Finance_Transactions]'))
BEGIN
    CREATE NONCLUSTERED INDEX [IX_FinanceTransactions_BankRef] ON [dbo].[Finance_Transactions] ([BankReferenceCode] ASC);
END
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_FinanceTransactions_Job' AND object_id = OBJECT_ID(N'[dbo].[Finance_Transactions]'))
BEGIN
    CREATE NONCLUSTERED INDEX [IX_FinanceTransactions_Job] ON [dbo].[Finance_Transactions] ([SourceJobID] ASC);
END
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_FinanceTransactions_StudentID' AND object_id = OBJECT_ID(N'[dbo].[Finance_Transactions]'))
BEGIN
    CREATE NONCLUSTERED INDEX [IX_FinanceTransactions_StudentID] ON [dbo].[Finance_Transactions] ([StudentID] ASC);
END
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'UQ_FinanceTransactions_Job_Row' AND object_id = OBJECT_ID(N'[dbo].[Finance_Transactions]'))
BEGIN
    CREATE UNIQUE NONCLUSTERED INDEX [UQ_FinanceTransactions_Job_Row] ON [dbo].[Finance_Transactions] ([SourceJobID] ASC, [SourceRowIndex] ASC) WHERE ([SourceJobID] IS NOT NULL AND [SourceRowIndex] IS NOT NULL);
END
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_IngestionJobs_DepartmentID' AND object_id = OBJECT_ID(N'[dbo].[IngestionJobs]'))
BEGIN
    CREATE NONCLUSTERED INDEX [IX_IngestionJobs_DepartmentID] ON [dbo].[IngestionJobs] ([DepartmentID] ASC);
END
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_IngestionJobs_ExcelFileID' AND object_id = OBJECT_ID(N'[dbo].[IngestionJobs]'))
BEGIN
    CREATE NONCLUSTERED INDEX [IX_IngestionJobs_ExcelFileID] ON [dbo].[IngestionJobs] ([ExcelFileID] ASC);
END
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_IngestionJobs_FileHash' AND object_id = OBJECT_ID(N'[dbo].[IngestionJobs]'))
BEGIN
    CREATE NONCLUSTERED INDEX [IX_IngestionJobs_FileHash] ON [dbo].[IngestionJobs] ([FileHash] ASC);
END
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_IngestionJobs_SocialDatasetID' AND object_id = OBJECT_ID(N'[dbo].[IngestionJobs]'))
BEGIN
    CREATE NONCLUSTERED INDEX [IX_IngestionJobs_SocialDatasetID] ON [dbo].[IngestionJobs] ([SocialDatasetID] ASC);
END
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_IngestionJobs_Status' AND object_id = OBJECT_ID(N'[dbo].[IngestionJobs]'))
BEGIN
    CREATE NONCLUSTERED INDEX [IX_IngestionJobs_Status] ON [dbo].[IngestionJobs] ([Status] ASC);
END
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_IngestionJobs_UserID' AND object_id = OBJECT_ID(N'[dbo].[IngestionJobs]'))
BEGIN
    CREATE NONCLUSTERED INDEX [IX_IngestionJobs_UserID] ON [dbo].[IngestionJobs] ([UserID] ASC);
END
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_SchemaMappings_Dept_DataType' AND object_id = OBJECT_ID(N'[dbo].[SchemaMappings]'))
BEGIN
    CREATE NONCLUSTERED INDEX [IX_SchemaMappings_Dept_DataType] ON [dbo].[SchemaMappings] ([DepartmentID] ASC, [DataTypeName] ASC, [IsActive] ASC, [IsApproved] ASC);
END
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_SocialReplyPublishes_Approval' AND object_id = OBJECT_ID(N'[dbo].[SocialReplyPublishes]'))
BEGIN
    CREATE NONCLUSTERED INDEX [IX_SocialReplyPublishes_Approval] ON [dbo].[SocialReplyPublishes] ([ApprovalID] ASC);
END
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_SocialReplyPublishes_Task_Status' AND object_id = OBJECT_ID(N'[dbo].[SocialReplyPublishes]'))
BEGIN
    CREATE NONCLUSTERED INDEX [IX_SocialReplyPublishes_Task_Status] ON [dbo].[SocialReplyPublishes] ([TaskID] ASC, [Status] ASC);
END
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_SocialSourceConnectors_User_Active' AND object_id = OBJECT_ID(N'[dbo].[SocialSourceConnectors]'))
BEGIN
    CREATE NONCLUSTERED INDEX [IX_SocialSourceConnectors_User_Active] ON [dbo].[SocialSourceConnectors] ([UserID] ASC, [IsActive] ASC);
END
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_StudentAffairs_Job' AND object_id = OBJECT_ID(N'[dbo].[StudentAffairs_Records]'))
BEGIN
    CREATE NONCLUSTERED INDEX [IX_StudentAffairs_Job] ON [dbo].[StudentAffairs_Records] ([SourceJobID] ASC);
END
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_StudentAffairs_StudentID' AND object_id = OBJECT_ID(N'[dbo].[StudentAffairs_Records]'))
BEGIN
    CREATE NONCLUSTERED INDEX [IX_StudentAffairs_StudentID] ON [dbo].[StudentAffairs_Records] ([StudentID] ASC, [Semester] ASC);
END
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'UQ_StudentAffairs_Job_Row' AND object_id = OBJECT_ID(N'[dbo].[StudentAffairs_Records]'))
BEGIN
    CREATE UNIQUE NONCLUSTERED INDEX [UQ_StudentAffairs_Job_Row] ON [dbo].[StudentAffairs_Records] ([SourceJobID] ASC, [SourceRowIndex] ASC) WHERE ([SourceJobID] IS NOT NULL AND [SourceRowIndex] IS NOT NULL);
END
GO

-- =============================================================================
-- 5. DỮ LIỆU DANH MỤC MẶC ĐỊNH: 14 PHÒNG BAN TRONG HỆ THỐNG GIÁO DỤC
-- =============================================================================

IF NOT EXISTS (SELECT 1 FROM [dbo].[Departments] WHERE [DepartmentCode] = N'TS')
    INSERT INTO [dbo].[Departments] ([DepartmentCode], [DepartmentName], [Description], [IsActive])
    VALUES (N'TS', N'Trung tâm Tư vấn Tuyển sinh', N'Cung cấp thông tin tuyển sinh, ngành nghề và quy định xét tuyển.', 1);
IF NOT EXISTS (SELECT 1 FROM [dbo].[Departments] WHERE [DepartmentCode] = N'TC')
    INSERT INTO [dbo].[Departments] ([DepartmentCode], [DepartmentName], [Description], [IsActive])
    VALUES (N'TC', N'Phòng Tài chính', N'Giải quyết các vấn đề liên quan đến học phí, biên lai và các khoản thu/chi tài chính của sinh viên.', 1);
IF NOT EXISTS (SELECT 1 FROM [dbo].[Departments] WHERE [DepartmentCode] = N'DT')
    INSERT INTO [dbo].[Departments] ([DepartmentCode], [DepartmentName], [Description], [IsActive])
    VALUES (N'DT', N'Phòng Đào tạo - Khảo thí', N'Quản lý các thủ tục học tập, đăng ký môn học, lịch thi cử và xét tốt nghiệp.', 1);
IF NOT EXISTS (SELECT 1 FROM [dbo].[Departments] WHERE [DepartmentCode] = N'CTSV')
    INSERT INTO [dbo].[Departments] ([DepartmentCode], [DepartmentName], [Description], [IsActive])
    VALUES (N'CTSV', N'Phòng Công tác Sinh viên', N'Hỗ trợ giấy xác nhận sinh viên, thẻ BHYT, học bổng, ký túc xá và hoạt động câu lạc bộ.', 1);
IF NOT EXISTS (SELECT 1 FROM [dbo].[Departments] WHERE [DepartmentCode] = N'TCHC')
    INSERT INTO [dbo].[Departments] ([DepartmentCode], [DepartmentName], [Description], [IsActive])
    VALUES (N'TCHC', N'Văn phòng trường (Tổ chức - Hành chính)', N'Quản lý công tác hành chính, văn thư và nhân sự chung của trường.', 1);
IF NOT EXISTS (SELECT 1 FROM [dbo].[Departments] WHERE [DepartmentCode] = N'QLDA')
    INSERT INTO [dbo].[Departments] ([DepartmentCode], [DepartmentName], [Description], [IsActive])
    VALUES (N'QLDA', N'Phòng Quản lý dự án - Quản trị', N'Phụ trách cơ sở vật chất, trang thiết bị và dự án đầu tư.', 1);
IF NOT EXISTS (SELECT 1 FROM [dbo].[Departments] WHERE [DepartmentCode] = N'HTDN')
    INSERT INTO [dbo].[Departments] ([DepartmentCode], [DepartmentName], [Description], [IsActive])
    VALUES (N'HTDN', N'Trung tâm Hợp tác Doanh nghiệp', N'Hỗ trợ kết nối việc làm, thực tập và kỹ năng tuyển dụng cho sinh viên.', 1);
IF NOT EXISTS (SELECT 1 FROM [dbo].[Departments] WHERE [DepartmentCode] = N'THNN')
    INSERT INTO [dbo].[Departments] ([DepartmentCode], [DepartmentName], [Description], [IsActive])
    VALUES (N'THNN', N'Trung tâm Tin học - Ngoại ngữ - Kỹ năng', N'Quản lý các chứng chỉ tin học, ngoại ngữ và kỹ năng mềm.', 1);
IF NOT EXISTS (SELECT 1 FROM [dbo].[Departments] WHERE [DepartmentCode] = N'VHNT')
    INSERT INTO [dbo].[Departments] ([DepartmentCode], [DepartmentName], [Description], [IsActive])
    VALUES (N'VHNT', N'Trung tâm Văn hóa - Nghệ thuật', N'Tổ chức hoạt động năng khiếu và các phong trào văn nghệ.', 1);
IF NOT EXISTS (SELECT 1 FROM [dbo].[Departments] WHERE [DepartmentCode] = N'YT')
    INSERT INTO [dbo].[Departments] ([DepartmentCode], [DepartmentName], [Description], [IsActive])
    VALUES (N'YT', N'Trung tâm Y tế', N'Chăm sóc sức khỏe ban đầu cho sinh viên và cán bộ giảng viên.', 1);
IF NOT EXISTS (SELECT 1 FROM [dbo].[Departments] WHERE [DepartmentCode] = N'QPAN')
    INSERT INTO [dbo].[Departments] ([DepartmentCode], [DepartmentName], [Description], [IsActive])
    VALUES (N'QPAN', N'Trung tâm Giáo dục Chính trị - Quốc phòng', N'Giảng dạy môn học Giáo dục Quốc phòng và An ninh.', 1);
IF NOT EXISTS (SELECT 1 FROM [dbo].[Departments] WHERE [DepartmentCode] = N'CHUNG')
    INSERT INTO [dbo].[Departments] ([DepartmentCode], [DepartmentName], [Description], [IsActive])
    VALUES (N'CHUNG', N'Chung (Toàn trường)', N'Vấn đề tổng hợp, Ban giám hiệu và chiến lược chung toàn trường.', 1);
IF NOT EXISTS (SELECT 1 FROM [dbo].[Departments] WHERE [DepartmentCode] = N'TV')
    INSERT INTO [dbo].[Departments] ([DepartmentCode], [DepartmentName], [Description], [IsActive])
    VALUES (N'TV', N'Tài vụ', N'Phòng Tài vụ - Kế toán, quản lý học phí và các khoản thu chi', 1);
IF NOT EXISTS (SELECT 1 FROM [dbo].[Departments] WHERE [DepartmentCode] = N'MKT')
    INSERT INTO [dbo].[Departments] ([DepartmentCode], [DepartmentName], [Description], [IsActive])
    VALUES (N'MKT', N'Marketing', N'Phòng Marketing và Quản trị truyền thông mạng xã hội', 1);
GO

PRINT N'Khởi tạo cơ sở dữ liệu QuanLyAIAgent thành công (32 bảng, 50 khóa ngoại, 35 chỉ mục, 14 phòng ban)!';
GO
