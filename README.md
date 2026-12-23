# Hệ thống AI Agent Phân tích Dữ liệu Mạng Xã Hội & Điều phối Nghiệp vụ Doanh nghiệp Giáo dục

> **Đồ án Chuyên ngành Công nghệ Phần mềm**  
> Hệ sinh thái Multi-Agent tích hợp thu thập dữ liệu mạng xã hội đa nguồn, phân tích cảm xúc & xu hướng theo 6 chủ đề giáo dục, hỗ trợ ra quyết định có dẫn chứng (Explainable Decision Support), điều phối phiếu liên phòng ban, phê duyệt 4 mắt (Four-Eyes / SoD), và Chatbot tư vấn đa tệp tin.

---

## 1. Kiến trúc Hệ thống & Các Phân hệ Chính

1. **Thu thập Dữ liệu Đa kênh (`LiveSocialConnector`, `VisualBrowserCrawler`, `SocialDataImporter`)**
   - Hỗ trợ nhập dữ liệu từ file `CSV`, `XLSX`, `JSON`.
   - Tích hợp thu thập trực tiếp từ **YouTube**, **Google News RSS**, **TikTok**, **Facebook** (qua API/Apify hoặc Headed Playwright Visual RPA), kèm cơ chế kiểm tra URL công khai chống **SSRF**.
2. **Tiếp nhận & Thấu hiểu Dữ liệu (`DataUnderstandingAgent`, `SchemaMapper`, `ValidationEngine`)**
   - Tự động nhận diện miền nghiệp vụ (Mạng xã hội, Tuyển sinh, Tài vụ - Học phí, Đào tạo - Điểm số, Công tác sinh viên) và ánh xạ cột tự động.
3. **Phân tích Cảm xúc & Xu hướng MXH (`SocialAIAnalyzer`, `SocialTrendAnalyzer`)**
   - **Kiến trúc Dual-Engine:** Cloud Gemini LLM (`GeminiKeyRotator` xoay vòng key + circuit breaker) kết hợp Local Contextual NLP Fallback (chạy offline 0đ khi mất mạng/hết quota).
   - Phân loại 3 lớp cảm xúc (`Positive`, `Negative`, `Neutral`) và **6 chủ đề giáo dục chuẩn hóa** (*Tuyển sinh, Học phí và học bổng, Chất lượng đào tạo, Cơ sở vật chất, Trải nghiệm sinh viên, Khác*).
   - Phát hiện tín hiệu rủi ro truyền thông theo chuỗi thời gian.
4. **Hỗ trợ Ra Quyết định & Điều phối Phòng ban (`DecisionSupportAgent`, `DepartmentRouter`, `DepartmentTaskService`)**
   - Tách bạch 3 tầng suy luận (**Facts / Inferences / Proposals**) kèm trích dẫn bằng chứng (`Evidence Citations`), tránh bịa đặt số liệu.
   - Chuyển khuyến nghị thành **Phiếu điều phối (Tickets)** tới 11 phòng/ban/trung tâm trong trường học.
   - Hỗ trợ **Live Inference Playground** giả lập suy luận AI tức thì.
5. **Kiểm soát Bảo mật & Phê duyệt 4 mắt (`ApprovalService`, `agent_security_controller`)**
   - Nguyên tắc **Human-in-the-Loop** & **Segregation of Duties (SoD)**: Hành động điều phối của AI phải qua bước duyệt của nhân sự có thẩm quyền trước khi thực thi.
   - Lưu vết toàn bộ thao tác vào bảng `AuditLogs`.
6. **Chatbot Tư Vấn Đa Tệp (`FileChatAgent`) & Cổng Tích hợp (`ExternalIntegrationGateway`)**
   - Cho phép chọn bất kỳ tệp dữ liệu / Social Dataset nào qua dropdown để hỏi đáp thống kê theo thời gian thực.
   - Hỗ trợ xuất báo cáo lãnh đạo và kết nối REST API / Webhook / File Export.

---

## 2. Yêu cầu Môi trường

- **Python:** `>= 3.14` (khuyến nghị chạy qua môi trường ảo `.venv` / `uv`)
- **Cơ sở dữ liệu:** Microsoft SQL Server (driver `{SQL Server}` qua `pyodbc`)
- **Biến môi trường:** Cấu hình theo file mẫu `.env.example`

---

## 3. Hướng dẫn Cài đặt & Chạy Hệ thống

### Bước 1: Tạo file `.env`
Sao chép file `.env.example` thành `.env` và điền thông tin kết nối SQL Server, `FLASK_SECRET_KEY`, `GEMINI_API_KEYS`:

```powershell
copy .env.example .env
```

### Bước 2: Cài đặt thư viện (nếu chưa có `.venv`)
```powershell
uv sync
# hoặc dùng pip trong .venv:
# .venv\Scripts\pip install -e .
```

### Bước 3: Khởi chạy Ứng dụng
```powershell
.venv\Scripts\python.exe main.py
```
- Ứng dụng tự động kiểm tra/khởi tạo schema SQL Server (`init_db_schema()`) và chạy mặc định tại `http://127.0.0.1:5000` (tự chuyển `5001` nếu cổng `5000` đang bận).
- Sau khi đăng nhập, hệ thống điều hướng tới **Trung tâm Điều hành AI Agent** (`/agent/dashboard`).

---

## 4. Kiểm thử & Đánh giá Khoa học

### Chạy toàn bộ Unit & Integration Tests
```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

### Chạy Benchmark Đối chứng Mô hình AI (Local NLP Baseline vs Cloud Gemini)
```powershell
# Chạy thực tế (hoặc thêm --use-cache để dùng lại kết quả Gemini đã lưu)
.venv\Scripts\python.exe scripts\evaluate_model_performance.py
```
Kết quả đo lường định lượng (Accuracy, Precision, Recall, F1-Score, Confusion Matrix) được xuất ra tại `docs/AI_MODEL_EVALUATION_REPORT.md`.

---

## 5. Cấu trúc Thư mục Chính

```text
├── main.py                     # Khởi tạo Flask app, đăng ký Blueprints & Scheduler
├── database.py                 # Kết nối SQL Server, migrations & truy vấn dữ liệu
├── core/                       # Tiện ích lõi (db_connection, gemini_rotator)
├── controllers/                # REST API & UI Controllers (auth, agent_*, social, ai, admin)
├── services/                   # AI Agents, Social Analyzers, Crawlers, Approvals & Gateway
├── repositories/               # Lớp truy vấn dữ liệu tách riêng (Social, Maintenance)
├── templates/ & static/        # Giao diện Dashboard HTML/CSS/JS
├── tests/                      # Bộ kiểm thử đơn vị & tích hợp (unittest)
├── benchmark/                  # Bộ benchmark & ground truth kiểm định mô hình
├── scripts/                    # Scripts đánh giá hiệu năng & kiểm tra dữ liệu
└── docs/                       # Tài liệu kỹ thuật & Báo cáo đánh giá mô hình AI
```
