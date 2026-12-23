# HƯỚNG DẪN QUY TRÌNH THẨM ĐỊNH VÀ PHÊ DUYỆT GROUND TRUTH
## (GROUND TRUTH ADJUDICATION WORKFLOW & PROTOCOL)

---

## 1. Mục Đích và Phạm Vi Áp Dụng

Tài liệu này hướng dẫn chi tiết quy trình tổ chức thẩm định độc lập kép (Double-Blind Annotation) và hội chẩn thống nhất nhãn (Adjudication Consensus) cho tập dữ liệu Ground Truth benchmark nội bộ của hệ thống phân loại bình luận mạng xã hội giáo dục (`AI_Agent_Project`).

Tệp theo dõi trực tiếp quá trình thẩm định là:
[benchmark/GROUND_TRUTH_ADJUDICATION_TEMPLATE.csv](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/benchmark/GROUND_TRUTH_ADJUDICATION_TEMPLATE.csv).

Toàn bộ quy tắc chuyên môn dùng để đối chiếu, phân giải bất đồng tuân thủ theo:
[benchmark/ANNOTATION_GUIDELINES.md](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/benchmark/ANNOTATION_GUIDELINES.md).

---

## 2. Cấu Trúc Hồ Sơ Thẩm Định (`GROUND_TRUTH_ADJUDICATION_TEMPLATE.csv`)

Tệp CSV mẫu gồm 13 cột chuẩn hóa:

| Tên cột | Ý nghĩa | Ai điền / Nguồn dữ liệu | Giá trị hợp lệ |
| :--- | :--- | :--- | :--- |
| `item_id` | Mã định danh mẫu bình luận | Hệ thống thiết lập sẵn | `BM_001` đến `BM_036` |
| `original_sentiment` | Nhãn cảm xúc giả định ban đầu | Sao chép từ `ground_truth.csv` | `Positive`, `Negative`, `Neutral` |
| `original_topic` | Nhãn chủ đề giả định ban đầu | Sao chép từ `ground_truth.csv` | 6 chủ đề giáo dục chính thức |
| `annotator_a_sentiment` | Cảm xúc do Người duyệt A đánh giá | **Người duyệt A** điền độc lập | `Positive`, `Negative`, `Neutral` |
| `annotator_a_topic` | Chủ đề do Người duyệt A đánh giá | **Người duyệt A** điền độc lập | 6 chủ đề giáo dục chính thức |
| `annotator_b_sentiment` | Cảm xúc do Người duyệt B đánh giá | **Người duyệt B** điền độc lập | `Positive`, `Negative`, `Neutral` |
| `annotator_b_topic` | Chủ đề do Người duyệt B đánh giá | **Người duyệt B** điền độc lập | 6 chủ đề giáo dục chính thức |
| `disagreement` | Trạng thái bất đồng ý kiến giữa A và B | Hệ thống / Thư ký đối chiếu điền | `None`, `SentimentOnly`, `TopicOnly`, `Both` |
| `final_sentiment` | Nhãn cảm xúc chính thức sau phê duyệt | **Chủ tịch Hội đồng / Lead Adjudicator** | `Positive`, `Negative`, `Neutral` (hoặc để trống nếu loại) |
| `final_topic` | Nhãn chủ đề chính thức sau phê duyệt | **Chủ tịch Hội đồng / Lead Adjudicator** | 6 chủ đề giáo dục chính thức (hoặc để trống nếu loại) |
| `decision_status` | Trạng thái phê duyệt của bản ghi | Cập nhật theo tiến độ hội đồng | `PendingReview`, `InReview`, `PendingAdjudication`, `Approved`, `ExcludedFromScoring` |
| `decision_rationale` | Căn cứ / Lý do đưa ra quyết định cuối | **Chủ tịch Hội đồng** ghi chú | Dẫn chiếu quy tắc trong `ANNOTATION_GUIDELINES.md` |
| `reviewer_notes` | Ghi chú thêm của người đánh giá | Người duyệt A, B hoặc Hội đồng | Bất kỳ lưu ý về từ lóng, bối cảnh thiếu hụt... |

---

## 3. Quy Trình Thẩm Định 4 Giai Đoạn (4-Stage Adjudication Workflow)

```mermaid
graph TD
    Start([Bắt đầu: Template ở trạng thái PendingReview]) --> Stage1[GIAI ĐOẠN 1: Gán nhãn độc lập mù đôi<br/>Annotator A & B chấm riêng trên eval_inputs.csv]
    Stage1 --> StatusInReview[Cập nhật decision_status = InReview]
    StatusInReview --> Stage2[GIAI ĐOẠN 2: Đối soát và Phân loại Bất đồng<br/>So khớp nhãn A và B]
    Stage2 --> CheckDisagreement{Có bất đồng ý kiến?}
    CheckDisagreement -->|Không: A và B trùng 100%| DirectApprove[GIAI ĐOẠN 3A: Phê duyệt nhanh<br/>final_* = nhãn đồng thuận<br/>decision_status = Approved]
    CheckDisagreement -->|Có: Khác Sentiment hoặc Topic| FlagPending[Cập nhật disagreement = SentimentOnly / TopicOnly / Both<br/>decision_status = PendingAdjudication]
    FlagPending --> Stage3B[GIAI ĐOẠN 3B: Phiên họp Hội chẩn Adjudication Panel<br/>Chủ tịch hội đồng chủ trì]
    Stage3B --> ResolutionChoice{Biện pháp giải quyết}
    ResolutionChoice -->|Áp dụng Quy tắc Precedence| PanelApprove[Chốt nhãn theo Quy tắc ưu tiên<br/>decision_status = Approved]
    ResolutionChoice -->|Chấp nhận Cơ chế Đa nhãn| MultiLabelApprove[Chốt nhãn chính + ghi chú Acceptable Topic<br/>decision_status = Approved]
    ResolutionChoice -->|Ngữ liệu khuyết tật / Thiếu dữ cảnh trầm trọng| ExcludeScoring[Loại khỏi bộ chấm điểm cốt lõi<br/>decision_status = ExcludedFromScoring]
    DirectApprove --> Stage4[GIAI ĐOẠN 4: Đồng bộ hóa sang ground_truth.csv<br/>Cập nhật needs_human_review = False<br/>Lưu biên bản phê duyệt]
    PanelApprove --> Stage4
    MultiLabelApprove --> Stage4
    ExcludeScoring --> Stage4
    Stage4 --> End([Hoàn tất phê duyệt Ground Truth])
```

---

## 4. Hướng Dẫn Chi Tiết Từng Giai Đoạn

### Giai đoạn 1: Gán nhãn độc lập mù đôi (Double-Blind Independent Annotation)
1. Thư ký dự án cung cấp tệp [benchmark/eval_inputs.csv](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/benchmark/eval_inputs.csv) cho Người duyệt A và Người duyệt B.
2. **Nguyên tắc bảo mật thông tin:**
   - Người duyệt A và B **chỉ nhìn thấy `item_id` và `text`**.
   - Tuyệt đối không nhìn thấy các cột `original_*` và không nhìn thấy đánh giá của người còn lại.
   - Không thảo luận, trao đổi về các mẫu bình luận trước khi nộp kết quả.
3. Người duyệt A điền vào cột `annotator_a_sentiment` và `annotator_a_topic`.
4. Người duyệt B điền vào cột `annotator_b_sentiment` và `annotator_b_topic`.
5. Khi bắt đầu gán nhãn, chuyển `decision_status` từ `PendingReview` sang `InReview`.

### Giai đoạn 2: Tự động đối soát và Ghi nhận Bất đồng (Disagreement Logging)
Thư ký / Hệ thống kiểm tra so khớp cặp nhãn giữa A và B:
- **Trường hợp 1 (Đồng thuận hoàn toàn):**
  - `annotator_a_sentiment == annotator_b_sentiment` VÀ `annotator_a_topic == annotator_b_topic`.
  - Cột `disagreement` ghi: `None`.
- **Trường hợp 2 (Bất đồng cảm xúc):**
  - Khác nhau về cảm xúc, giống nhau về chủ đề.
  - Cột `disagreement` ghi: `SentimentOnly`.
- **Trường hợp 3 (Bất đồng chủ đề):**
  - Giống nhau về cảm xúc, khác nhau về chủ đề.
  - Cột `disagreement` ghi: `TopicOnly`.
- **Trường hợp 4 (Bất đồng cả hai):**
  - Khác nhau cả về cảm xúc lẫn chủ đề.
  - Cột `disagreement` ghi: `Both`.

### Giai đoạn 3: Hội chẩn và Chốt nhãn cuối cùng (Panel Adjudication)

#### 3.1. Các mẫu đồng thuận hoàn toàn (`disagreement == None`)
- Chủ tịch hội đồng thẩm định xem xét nhanh tính hợp lý.
- Sao chép nhãn đồng thuận sang `final_sentiment` và `final_topic`.
- Cập nhật `decision_status = Approved`.
- `decision_rationale`: Ghi rõ *"Đồng thuận 100% giữa 2 người duyệt độc lập"*.

#### 3.2. Các mẫu phát sinh bất đồng (`disagreement != None`)
- Chuyển `decision_status = PendingAdjudication`.
- Triệu tập phiên họp hội chẩn gồm: Người duyệt A, Người duyệt B và Chủ tịch Hội đồng (Lead Adjudicator).
- Hội đồng áp dụng trực tiếp các quy tắc trong [benchmark/ANNOTATION_GUIDELINES.md](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/benchmark/ANNOTATION_GUIDELINES.md):
  1. **Quy tắc Tác nhân khởi phát cảm xúc (Root Cause Precedence):** Áp dụng giải quyết các câu giao thoa chủ đề (ví dụ BM_022 ưu tiên `Học phí và học bổng`; BM_024 ưu tiên `Tuyển sinh`).
  2. **Quy tắc Độ cụ thể (Specificity):** Ưu tiên chủ đề giáo dục cụ thể thay vì gán `Khác` (ví dụ BM_021).
  3. **Quy tắc Mỉa mai / Khen chê hỗn hợp:** Giải mã cảm xúc hàm ngôn (BM_019 $\rightarrow$ `Negative`; BM_020 $\rightarrow$ `Neutral`).
  4. **Quy tắc Nghi thức xã giao:** Chuẩn hóa câu cảm ơn ngắn không đánh giá (BM_029 $\rightarrow$ `Neutral`, `Khác`).

#### 3.3. Xử lý các mẫu ngôn ngữ khuyết tật hoặc thiếu dữ cảnh
- Đối với các mẫu như `BM_026` ("vcl =)))") hoặc `BM_025` ("inbox mình"):
  - Nếu hội đồng thống nhất rằng việc thiếu bài viết gốc khiến nhãn không thể xác định khách quan:
  - Cập nhật `decision_status = ExcludedFromScoring`.
  - `decision_rationale`: Ghi rõ *"Ngữ liệu thiếu ngữ cảnh tối thiểu; không đưa vào tập tính điểm F1 cốt lõi; lưu giữ trong tập kiểm thử độ bền bỉ (Robustness Test Set)"*.

---

## 5. Vòng Đời Trạng Thái Quyết Định (`decision_status`)

```
   [PendingReview]  (Khởi tạo ban đầu, chưa có đánh giá viên nào thực hiện)
          │
          ▼
     [InReview]     (Người duyệt A và B đang thực hiện gán nhãn độc lập)
          │
          ├───────────────────────────────────┐
          ▼ (Đồng thuận 100%)                 ▼ (Phát sinh bất đồng)
     [Approved]                     [PendingAdjudication]
                                              │
                         ┌────────────────────┴────────────────────┐
                         ▼ (Sau hội chẩn thống nhất)               ▼ (Khuyết tật/Thiếu ngữ cảnh)
                    [Approved]                            [ExcludedFromScoring]
```

### Bảng định nghĩa các trạng thái:

| Mã trạng thái | Ý nghĩa kỹ thuật | Bước tiếp theo |
| :--- | :--- | :--- |
| `PendingReview` | Trạng thái xuất phát điểm. Tệp template vừa được khởi tạo, chưa có dữ liệu gán nhãn thực tế. | Phân công Người duyệt A và B bắt đầu chấm độc lập. |
| `InReview` | Đang trong quá trình đánh giá viên A và B hoàn thiện bảng chấm độc lập. | Chờ cả 2 người nộp kết quả đối soát. |
| `PendingAdjudication` | Đã phát hiện bất đồng giữa A và B; hồ sơ đang chờ phiên họp hội đồng thẩm định. | Lên lịch họp hội chẩn do Lead Adjudicator chủ trì. |
| `Approved` | Nhãn cuối cùng đã được chốt và ký duyệt đồng thuận bởi hội đồng. | Sẵn sàng đồng bộ hóa sang `ground_truth.csv`. |
| `ExcludedFromScoring` | Hội đồng quyết định loại mẫu khỏi tập tính điểm F1 chính thức do thiếu thông tin ngữ cảnh. | Chuyển mẫu sang tập đánh giá độ bền bỉ (Robustness Set). |

---

## 6. Quy Định Bảo Toàn và Đồng Bộ Dữ Liệu

1. **Tuyệt đối không sửa đổi cột `original_*`:**
   - Các cột `original_sentiment` và `original_topic` đại diện cho giả định thiết kế ban đầu để đối chiếu sai khác và kiểm toán lịch sử.
2. **Quy tắc chuyển tiếp sang `ground_truth.csv`:**
   - Chỉ khi 100% các dòng trong tệp template đạt trạng thái `Approved` hoặc `ExcludedFromScoring`, thư ký dự án mới được cập nhật tệp [benchmark/ground_truth.csv](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/benchmark/ground_truth.csv):
     - Mẫu `Approved`: Cập nhật `expected_sentiment = final_sentiment`, `expected_topic = final_topic`, đặt `needs_human_review = False`.
     - Mẫu `ExcludedFromScoring`: Giữ `needs_human_review = True`, cập nhật `scenario_category = robustness_excluded`.
3. **Lưu trữ biên bản phê duyệt:**
   - Phiên họp hội đồng phải lập biên bản phê duyệt chính thức (có chữ ký xác nhận của đại diện nghiệp vụ và nhóm kỹ thuật) trước khi công bố bộ Ground Truth chính thức.
