# BỘ BENCHMARK NỘI BỘ: ĐÁNH GIÁ PHÂN LOẠI BÌNH LUẬN GIÁO DỤC
## (INTERNAL SYNTHETIC BENCHMARK FOR SOCIAL AI ANALYZER)

---

## 1. Giới thiệu
Bộ dữ liệu benchmark nội bộ này được xây dựng độc lập nhằm mục đích kiểm thử năng lực phân loại của module `services/social_ai_analyzer.py` theo đúng hệ nhãn chính thức của hệ thống:
- **Hệ nhãn Cảm xúc (Sentiment):** `Positive`, `Negative`, `Neutral`
- **Hệ nhãn Chủ đề (Topic):** `Tuyển sinh`, `Học phí và học bổng`, `Chất lượng đào tạo`, `Cơ sở vật chất`, `Trải nghiệm sinh viên`, `Khác`

Bộ dữ liệu này **HOÀN TOÀN ĐỘC LẬP** và **KHÔNG phụ thuộc** vào việc suy đoán mã nhãn (0–3 hoặc 0–9) từ dataset FPT.

---

## 2. Cấu trúc Tệp
Bộ benchmark được tách thành hai tệp hoàn toàn độc lập để phòng chống rò rỉ dữ liệu (Data Leakage):

1. `eval_inputs.csv`:
   - Chỉ gồm 2 cột: `item_id`, `text`.
   - **Tuyệt đối không chứa bất kỳ nhãn nào**. Đây là đầu vào duy nhất được đưa vào AI Agent trong các kịch bản kiểm thử.

2. `ground_truth.csv`:
   - Gồm 6 cột: `item_id`, `expected_sentiment`, `expected_topic`, `needs_human_review`, `scenario_category`, `notes`.
   - Khóa trong bộ nhớ kiểm chứng, chỉ dùng để đối soát sau khi AI đã hoàn tất sinh dự đoán.

---

## 3. Phân loại Kịch bản Kiểm thử (`scenario_category`)

Bộ dữ liệu gồm 36 bình luận tiếng Việt giả lập, bao phủ 4 nhóm tình huống thực tế:

| Nhóm kịch bản | Số lượng | `needs_human_review` | Đặc điểm ngữ nghĩa |
| :--- | :---: | :---: | :--- |
| `clear` | 18 mẫu | `False` | Rõ ràng, tường minh về cảm xúc và đúng 6 chủ đề giáo dục của hệ thống. |
| `ambiguous` | 6 mẫu | `True` | Mơ hồ, mỉa mai/châm biếm, cảm xúc trái chiều hoặc giao thoa đa chủ đề. |
| `insufficient_context` | 6 mẫu | `True` | Quá ngắn, teencode, tiếng lóng mạng xã hội hoặc thiếu bối cảnh hội thoại. |
| `out_of_domain` | 6 mẫu | `False` | Ngoài phạm vi giáo dục (mua bán, phòng trọ, tuyển dụng ngoài, đời sống). Thuộc chủ đề `Khác`. |

---

## 4. Tuyên bố Giới hạn Dữ liệu Giả lập & Quy trình Duyệt Thủ công

> [!IMPORTANT]
> **TUYÊN BỐ GIỚI HẠN DỮ LIỆU:**
> 1. Toàn bộ các bình luận trong bộ dữ liệu này là **dữ liệu giả lập do nhóm kỹ thuật xây dựng** dựa trên các tình huống mạng xã hội điển hình, **KHÔNG PHẢI là dữ liệu được các chuyên gia ngôn ngữ học hay hội đồng chuyên gia giáo dục chính thức thẩm định**.
> 2. Các nhãn trong `ground_truth.csv` đại diện cho giả định thiết kế ban đầu để kiểm tra hành vi biên (edge cases) của thuật toán.
> 3. Các mẫu có cờ `needs_human_review = True` (12 mẫu thuộc nhóm `ambiguous` và `insufficient_context`) **bắt buộc phải có sự tham gia của con người** (Human-in-the-loop) để thống nhất nhãn đồng thuận trước khi đưa vào tính điểm benchmark chính thức.

### Quy trình duyệt thủ công (Human Verification Workflow):
1. **Bước 1 (Reviewer Panel):** Tối thiểu 2 đánh giá viên độc lập xem xét các dòng có `needs_human_review = True`.
2. **Bước 2 (Consensus):** Nếu 2 đánh giá viên đồng thuận nhãn, cập nhật `needs_human_review = False` kèm biên bản đồng thuận.
3. **Bước 3 (Disagreement):** Nếu có bất đồng (ví dụ câu mỉa mai BM_019 thuộc CSVC hay Học phí), mẫu sẽ được ghi nhận là nhãn đa lớp (multi-label) hoặc loại khỏi tập benchmark cốt lõi (Core Benchmark Set) để tránh gây sai lệch chỉ số.
