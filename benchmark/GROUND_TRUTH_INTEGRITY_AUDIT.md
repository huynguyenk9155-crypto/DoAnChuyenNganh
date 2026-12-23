# BÁO CÁO KIỂM TRA TOÀN VẸN HỒ SƠ THẨM ĐỊNH GROUND TRUTH
## GIAI ĐOẠN 6.4 — ĐỐI SOÁT ĐỘC LẬP TÍNH NHẤT QUÁN VÀ TOÀN VẸN HỒ SƠ ADJUDICATION

---

## 1. Mục Tiêu và Phạm Vi Đối Soát

### 1.1. Mục tiêu
Thực hiện kiểm tra độc lập tính toàn vẹn kỹ thuật, cấu trúc trường dữ liệu, tính khớp nối định danh và tính chặt chẽ về quy trình của bộ hồ sơ thẩm định Ground Truth vừa thiết lập ở Giai đoạn 6.3. Đây là bước kiểm tra chất lượng hồ sơ kiểm toán, **chưa phải là bước phê duyệt nhãn** và **chưa chạy benchmark AI**.

### 1.2. Phạm vi tài liệu và dữ liệu kiểm tra
1. [benchmark/GROUND_TRUTH_ADJUDICATION_TEMPLATE.csv](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/benchmark/GROUND_TRUTH_ADJUDICATION_TEMPLATE.csv)
2. [benchmark/GROUND_TRUTH_ADJUDICATION_README.md](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/benchmark/GROUND_TRUTH_ADJUDICATION_README.md)
3. [benchmark/ANNOTATION_GUIDELINES.md](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/benchmark/ANNOTATION_GUIDELINES.md)
4. [benchmark/GROUND_TRUTH_REVIEW_REPORT.md](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/benchmark/GROUND_TRUTH_REVIEW_REPORT.md)
5. [benchmark/eval_inputs.csv](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/benchmark/eval_inputs.csv)
6. [benchmark/ground_truth.csv](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/benchmark/ground_truth.csv)

---

## 2. Báo Cáo Phân Định Minh Bạch Kết Quả Kiểm Tra

### 2.1. Đã kiểm tra và ĐẠT (Passed Checks)

| STT | Nội dung kiểm tra | Dữ liệu đối chiếu | Kết quả | Chi tiết chứng cứ kỹ thuật |
| :---: | :--- | :--- | :---: | :--- |
| **01** | **Số lượng và tính duy nhất của mã mẫu** | Template vs Chuẩn thiết kế | **ĐẠT** | Đúng 36 dòng dữ liệu tương ứng 36 mã mẫu từ `BM_001` đến `BM_036`. Toàn bộ 36 ID là duy nhất, không trùng lặp (`len(set(ids)) == 36`). |
| **02** | **Khớp nối định danh 1-1 giữa các tệp** | Template vs `eval_inputs.csv` vs `ground_truth.csv` | **ĐẠT** | 100% ID và thứ tự xuất hiện khớp tuyệt đối giữa cả 3 tệp. Không có ID nào bị thừa, thiếu hay sai lệch thứ tự. |
| **03** | **Khớp nhãn gốc đối chiếu (`original_*`)** | Template vs `ground_truth.csv` | **ĐẠT** | 36/36 cặp `(original_sentiment, original_topic)` khớp 100% với `(expected_sentiment, expected_topic)` trong `ground_truth.csv`. |
| **04** | **Tính bất biến của văn bản đầu vào** | `eval_inputs.csv` | **ĐẠT** | Toàn bộ 36 chuỗi văn bản tiếng Việt nguyên bản được giữ nguyên vẹn 100%, không bị sửa đổi, không bị rỗng. |
| **05** | **Tính bất biến của Ground Truth nguồn** | `ground_truth.csv` | **ĐẠT** | Tệp Ground Truth gốc được bảo toàn nguyên trạng, không bị chỉnh sửa hay ghi đè. |
| **06** | **Tiêu đề cột thiết kế (Header Row)** | Dòng 1 của Template CSV | **ĐẠT** | Dòng tiêu đề có đúng 13 cột theo đúng quy cách thiết kế: `item_id`, `original_sentiment`, `original_topic`, `annotator_a_sentiment`, `annotator_a_topic`, `annotator_b_sentiment`, `annotator_b_topic`, `disagreement`, `final_sentiment`, `final_topic`, `decision_status`, `decision_rationale`, `reviewer_notes`. |
| **07** | **Tính nhất quán của định nghĩa trạng thái** | README vs Guidelines vs Template | **ĐẠT** | Toàn bộ 5 trạng thái (`PendingReview`, `InReview`, `PendingAdjudication`, `Approved`, `ExcludedFromScoring`) được định nghĩa đồng nhất về ngữ nghĩa kỹ thuật và vai trò trong vòng đời quyết định. |
| **08** | **Bộ kiểm thử tự động offline** | `tests/test_*.py` | **ĐẠT** | **38/38 unit tests chạy thành công (100% PASSED)** trong thời gian 0.308 giây. |

---

### 2.2. Đã kiểm tra và KHÔNG ĐẠT (Failed Checks & Discrepancies Found)

> [!WARNING]
> **PHÁT HIỆN LỆCH CẤU TRÚC CỘT TRONG CÁC DÒNG DỮ LIỆU CỦA TEMPLATE CSV:**
> Qua script phân tích đối soát độc lập, phát hiện **lỗi cú pháp phân tách dấu phẩy (delimiter shift)** trong toàn bộ 36 dòng dữ liệu của tệp [benchmark/GROUND_TRUTH_ADJUDICATION_TEMPLATE.csv](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/benchmark/GROUND_TRUTH_ADJUDICATION_TEMPLATE.csv).

#### Bằng chứng kỹ thuật chi tiết:
1. **Số lượng cột không khớp giữa Header và Data:**
   - Dòng tiêu đề (Header): Có đúng **13 cột** (12 dấu phẩy phân tách).
   - Dòng dữ liệu thực tế (36 dòng từ BM_001 đến BM_036): Mỗi dòng chỉ có **11 dấu phẩy**, tạo thành **12 trường dữ liệu** (thiếu 1 cột so với header).
2. **Hiện tượng lệch cột (Column Misalignment) thực tế trong từng dòng:**
   - Cú pháp thực tế hiện tại:
     ```csv
     BM_001,Positive,Tuyển sinh,,,,,,,PendingReview,,
     ```
   - Bảng phân bổ trường thực tế do trình đọc CSV ghi nhận:
     - `Col 00 (item_id)`: `'BM_001'` $\rightarrow$ Đúng
     - `Col 01 (original_sentiment)`: `'Positive'` $\rightarrow$ Đúng
     - `Col 02 (original_topic)`: `'Tuyển sinh'` $\rightarrow$ Đúng
     - `Col 03 (annotator_a_sentiment)`: `''` $\rightarrow$ Trống (Đúng)
     - `Col 04 (annotator_a_topic)`: `''` $\rightarrow$ Trống (Đúng)
     - `Col 05 (annotator_b_sentiment)`: `''` $\rightarrow$ Trống (Đúng)
     - `Col 06 (annotator_b_topic)`: `''` $\rightarrow$ Trống (Đúng)
     - `Col 07 (disagreement)`: `''` $\rightarrow$ Trống (Đúng)
     - `Col 08 (final_sentiment)`: `''` $\rightarrow$ Trống (Đúng)
     - **`Col 09 (final_topic)`**: **`'PendingReview'`** $\rightarrow$ **SAI (Bị lệch từ cột decision_status sang cột final_topic)**
     - **`Col 10 (decision_status)`**: **`''`** $\rightarrow$ **SAI (Bị rỗng thay vì mang giá trị 'PendingReview')**
     - `Col 11 (decision_rationale)`: `''` $\rightarrow$ Trống (Đúng)
     - **`Col 12 (reviewer_notes)`**: **`<MISSING_FIELD>`** $\rightarrow$ **SAI (Thiếu trường dữ liệu thứ 13)**

#### Nguyên nhân:
- Giữa trường `original_topic` (Col 02) và `decision_status` (Col 10) có 7 trường dữ liệu trống (`annotator_a_sentiment`, `annotator_a_topic`, `annotator_b_sentiment`, `annotator_b_topic`, `disagreement`, `final_sentiment`, `final_topic`), tương ứng phải có **8 dấu phẩy**.
- Tuy nhiên trong tệp template hiện tại chỉ có **7 dấu phẩy** trước chuỗi `PendingReview`, khiến chuỗi này rơi vào Cột 09 (`final_topic`).

#### Đề xuất cách sửa (Fix Proposal):
*(Tuân thủ quy định không tự ý sửa đổi file dữ liệu trong giai đoạn kiểm toán, đề xuất giải pháp để nhóm phê duyệt thực hiện ở bước tiếp theo)*:
- Cập nhật mỗi dòng trong `benchmark/GROUND_TRUTH_ADJUDICATION_TEMPLATE.csv` bằng cách thêm đúng 1 dấu phẩy trước `PendingReview` để đủ 12 dấu phẩy (13 cột):
  ```csv
  BM_001,Positive,Tuyển sinh,,,,,,,,PendingReview,,
  ```
- Khi đó phân bổ trường sẽ chuẩn xác 100%:
  - Col 08 (`final_sentiment`): `''`
  - Col 09 (`final_topic`): `''`
  - Col 10 (`decision_status`): `'PendingReview'`
  - Col 11 (`decision_rationale`): `''`
  - Col 12 (`reviewer_notes`): `''`

---

### 2.3. Chưa thể xác minh (Inconclusive Points)

1. **Hiệu năng phân loại AI thực tế:**
   - Chưa chạy mô hình AI thật trên bộ benchmark; chưa có dữ liệu đo lường thực tế về độ chính xác, thời gian phản hồi hay độ ổn định.
2. **Mức độ tương đồng giữa Người duyệt thật (Human Annotator Agreement):**
   - Chưa thể tính hệ số tương quan (Cohen's Kappa) vì chưa có đánh giá viên con người nào thực hiện gán nhãn thực tế.
3. **Ý định ngữ cảnh của các bình luận cụt:**
   - Các mẫu `BM_025` ("inbox mình") và `BM_026` ("vcl =)))") không thể xác minh ngữ cảnh gốc nếu không liên kết với bài đăng cha trên mạng xã hội.

---

### 2.4. Các bước vẫn cần người thật thực hiện (Human Execution Pending)

1. **Phê duyệt sửa lỗi dấu phẩy trong template:** Nhóm phê duyệt việc cập nhật bổ sung 1 dấu phẩy trong `GROUND_TRUTH_ADJUDICATION_TEMPLATE.csv` theo phân tích ở Mục 2.2.
2. **Chỉ định Người duyệt A và Người duyệt B:** Ban hành quyết định phân công 2 chuyên gia/đánh giá viên độc lập.
3. **Cung cấp tệp chấm điểm mù đôi:** Bàn giao bản sao của `eval_inputs.csv` (chỉ gồm `item_id` và `text`) cho Người duyệt A và B.
4. **Thực hiện gán nhãn độc lập:** Người duyệt A và B tiến hành đánh giá và nộp lại bảng nhãn độc lập.
5. **Tổng hợp đối soát bất đồng:** Thư ký đối soát điền kết quả vào template, ghi nhận trạng thái `disagreement`.
6. **Họp Hội đồng Thẩm định (Adjudication Panel):** Chủ tịch hội đồng cùng 2 người duyệt họp xử lý các mẫu bất đồng và 12 mẫu biên (`BM_019` đến `BM_030`) theo quy tắc tại `ANNOTATION_GUIDELINES.md`.
7. **Ký biên bản đồng thuận và cập nhật Ground Truth:** Sau khi toàn bộ 36 mẫu đạt trạng thái `Approved` hoặc `ExcludedFromScoring`, thư ký cập nhật tệp `ground_truth.csv` với `needs_human_review = False`.

---

## 3. Phân Tích Rủi Ro Rò Rỉ Thiên Kiến Gán Nhãn (Bias & Leakage Risk Analysis)

Qua việc đối soát tệp [benchmark/GROUND_TRUTH_ADJUDICATION_README.md](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/benchmark/GROUND_TRUTH_ADJUDICATION_README.md), báo cáo làm rõ cơ chế phòng ngừa rò rỉ thiên kiến:

```
┌──────────────────────────────────────────────────────────────────────────────┐
│                    BẢO MẬT GÁN NHÃN ĐỘC LẬP MÙ ĐÔI                           │
├────────────────────────────────────────┬─────────────────────────────────────┤
│  TỆP NGƯỜI DUYỆT ĐƯỢC PHÉP NHẬN        │  TỆP CÓ NGUY CƠ RÒ RỈ THIÊN KIẾN    │
│  (Blind Annotation Input)              │  (Phải cách ly khỏi người duyệt)    │
├────────────────────────────────────────┼─────────────────────────────────────┤
│ - eval_inputs.csv:                     │ - ground_truth.csv:                 │
│   + Chỉ có 2 cột: item_id, text        │   + Chứa expected_sentiment/topic   │
│   + Không có bất kỳ nhãn nào           │ - GROUND_TRUTH_ADJUDICATION_TEMPLATE:│
│   + Bảo đảm tính khách quan 100%       │   + Chứa original_sentiment/topic   │
│                                        │ - GROUND_TRUTH_REVIEW_REPORT.md     │
│                                        │ - ANNOTATION_GUIDELINES.md          │
│                                        │   (Các phân tích ca biên cụ thể)    │
└────────────────────────────────────────┴─────────────────────────────────────┘
```

- **Nguy cơ rò rỉ (Anchor Bias):** Nếu Người duyệt A hoặc B được gửi tệp `GROUND_TRUTH_ADJUDICATION_TEMPLATE.csv` trước khi chấm, họ sẽ nhìn thấy `original_sentiment` và `original_topic` ở Cột 1 và 2. Điều này dẫn tới hiện tượng "neo tâm lý" (Anchoring Effect), làm mất đi tính độc lập khách quan của quy trình mù đôi.
- **Biện pháp bắt buộc:** Người duyệt chỉ được nhận duy nhất tệp [benchmark/eval_inputs.csv](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/benchmark/eval_inputs.csv) (hoặc biểu mẫu chấm độc lập chỉ có ID và Text).

---

## 4. Xác Nhận Kiểm Thử Tự Động và Tính Toàn Vẹn Hệ Thống

### 4.1. Kết quả thực thi bộ test offline
Đã thực thi toàn bộ test suite của dự án bằng lệnh:
`.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py" -v`

- **Tổng số bài test đã chạy:** **38 tests**
- **Kết quả:** **38/38 bài test PASSED (Thành công 100%)**
- **Thời gian thực thi:** 0.308 giây
- **Chi tiết các nhóm kiểm thử:**
  - `TestBenchmarkEvaluator`: 10/10 tests PASSED (kiểm tra ma trận nhầm lẫn, macro-F1, xử lý ngoại lệ, cờ review).
  - `TestFPTDatasetValidation`: 10/10 tests PASSED (kiểm tra schema CSV, dữ liệu rỗng, nhãn ngoài miền, cách ly Ground Truth).
  - `TestFPTDuplicateAnalysis`: 10/10 tests PASSED (kiểm tra nhóm trùng lặp, tính nhất quán nhãn, xuất JSON).
  - `TestInternalBenchmarkSuite`: 8/8 tests PASSED (kiểm tra tính toàn vẹn 2 tệp benchmark, không leak nhãn, khớp ID).

### 4.2. Cam kết ranh giới an toàn
- Không chỉnh sửa bất kỳ tệp dữ liệu nào (`ground_truth.csv`, `eval_inputs.csv`, `test.csv` FPT, template CSV giữ nguyên trạng).
- Không sửa đổi mã nguồn service, controller, database schema hay cấu hình hệ thống.
- Không import `main.py`, không khởi động Flask server, không kết nối cơ sở dữ liệu SQL Server.
- Không gọi Gemini, Apify hay bất kỳ API bên ngoài nào.
- **Tuyệt đối không tuyên bố Ground Truth đã được con người phê duyệt.**

---

## 5. Đề Xuất Bước Tiếp Theo (Next Steps)

1. **Hiệu chỉnh cú pháp template CSV:** Người phụ trách cập nhật bổ sung 1 dấu phẩy phân tách cho 36 dòng trong [benchmark/GROUND_TRUTH_ADJUDICATION_TEMPLATE.csv](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/benchmark/GROUND_TRUTH_ADJUDICATION_TEMPLATE.csv) theo đúng phân tích tại Mục 2.2.
2. **Ban hành biểu mẫu chấm độc lập cho Người duyệt A và B:** Trích xuất biểu mẫu chấm mù đôi từ [eval_inputs.csv](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/benchmark/eval_inputs.csv) để chuẩn bị cho Giai đoạn đánh giá thực tế của con người.
3. **Thành lập Hội đồng Thẩm định:** Phân công Lead Adjudicator và 2 chuyên gia đánh giá viên độc lập.
