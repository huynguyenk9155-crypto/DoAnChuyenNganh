# BIỂU MẪU VÀ HƯỚNG DẪN BÁO CÁO ĐỐI SOÁT ĐỒNG THUẬN LIÊN ĐÁNH GIÁ VIÊN
## (INTER-ANNOTATOR AGREEMENT REPORT TEMPLATE & INTERPRETATION GUIDE)
### DỰ ÁN HỆ THỐNG PHÂN TÍCH MẠNG XÃ HỘI GIÁO DỤC (`AI_Agent_Project`) — GIAI ĐOẠN 6.7

---

## 1. Giới Thiệu và Mục Đích

Tài liệu này cung cấp **khung báo cáo chuẩn hóa (Report Template)** và **hướng dẫn diễn giải chuyên môn (Interpretation Guidelines)** để đối soát kết quả gán nhãn mù đôi giữa Người đánh giá A và Người đánh giá B sau khi hoàn thành việc gán nhãn độc lập trên hai tệp:
- [benchmark/ANNOTATOR_A_BLIND_REVIEW.csv](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/benchmark/ANNOTATOR_A_BLIND_REVIEW.csv)
- [benchmark/ANNOTATOR_B_BLIND_REVIEW.csv](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/benchmark/ANNOTATOR_B_BLIND_REVIEW.csv)

Công cụ thực thi đối soát và xuất dữ liệu là:
[benchmark/compare_annotators.py](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/benchmark/compare_annotators.py).

---

## 2. Khung Biểu Mẫu Báo Cáo Chuẩn (Report Template)

*(Khi hai người đánh giá hoàn tất và nộp kết quả, Thư ký dự án chạy script `compare_annotators.py` và điền dữ liệu thực tế vào biểu mẫu dưới đây)*

```markdown
# BÁO CÁO ĐỐI SOÁT ĐỒNG THUẬN GÁN NHÃN MÙ ĐÔI
## PHIÊN ĐỐI SOÁT: [GHI RÕ NGÀY THỰC HIỆN - VD: 2026-10-29]

### 1. Thông Tin Phiên Đối Soát
- **Dự án:** AI_Agent_Project
- **Người đánh giá A (Annotator A):** [Họ và tên / Mã chuyên viên]
- **Người đánh giá B (Annotator B):** [Họ và tên / Mã chuyên viên]
- **Tập dữ liệu đầu vào:** 36 mẫu bình luận tiếng Việt (BM_001 -> BM_036)
- **Công cụ đối soát:** benchmark/compare_annotators.py
- **Trạng thái thực thi:** READY (Dữ liệu đã điền đủ 100%)

---

### 2. Bảng Chỉ Số Đo Lường Độ Đồng Thuận (Agreement Metrics)

| Khía cạnh đánh giá | Số mẫu hợp lệ | Tỷ lệ trùng khớp quan sát (P_o) | Tỷ lệ ngẫu nhiên kỳ vọng (P_e) | Hệ số Cohen's Kappa (κ) | Mức độ đồng thuận (Landis & Koch, 1977) |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Cảm xúc (Sentiment)** | 36 / 36 | [Điền %] | [Điền %] | **[Điền κ]** | [VD: Substantial / Almost Perfect] |
| **Chủ đề (Topic)** | 36 / 36 | [Điền %] | [Điền %] | **[Điền κ]** | [VD: Moderate / Substantial] |
| **Đồng thuận toàn diện (Cả 2)** | 36 / 36 | [Điền %] | — | — | [Tỷ lệ khớp tuyệt đối cả 2 nhãn] |

---

### 3. Phân Bổ Các Nhóm Bất Đồng (Disagreement Breakdown)

| Mã phân loại | Định nghĩa kỹ thuật | Số lượng mẫu | Tỷ lệ (%) | Hướng xử lý tiếp theo |
| :--- | :--- | :---: | :---: | :--- |
| **`None`** | Đồng thuận 100% cả Cảm xúc và Chủ đề | [X] | [X%] | Chuyển thẳng sang Giai đoạn 3A (Phê duyệt nhanh, Approved) |
| **`SentimentOnly`** | Trùng Chủ đề, khác Cảm xúc | [X] | [X%] | Chuyển sang Giai đoạn 3B (Hội đồng hội chẩn mỉa mai/khen-chê) |
| **`TopicOnly`** | Trùng Cảm xúc, khác Chủ đề | [X] | [X%] | Chuyển sang Giai đoạn 3B (Áp dụng Precedence Rules phân định chủ đề) |
| **`Both`** | Bất đồng cả Cảm xúc lẫn Chủ đề | [X] | [X%] | Chuyển sang Giai đoạn 3B (Hội đồng hội chẩn chuyên sâu) |
| **Tổng cộng** | | **36** | **100.0%** | |

---

### 4. Danh Sách Chi Tiết Các Mẫu Cần Hội Chẩn (Adjudication Queue)

| item_id | Trích dẫn nội dung bình luận (`text`) | Nhãn Annotator A (Sent / Topic) | Nhãn Annotator B (Sent / Topic) | Phân loại bất đồng | Căn cứ hội chẩn (ANNOTATION_GUIDELINES.md) |
| :--- | :--- | :---: | :---: | :---: | :--- |
| **BM_...** | "..." | ... / ... | ... / ... | SentimentOnly | [Mục 4.1: Câu mỉa mai châm biếm] |
| **BM_...** | "..." | ... / ... | ... / ... | TopicOnly | [Mục 5: Thứ tự ưu tiên tác nhân khởi phát] |
| **BM_...** | "..." | ... / ... | ... / ... | Both | [Mục 4.2: Câu khen chê hỗn hợp] |
```

---

## 3. Cơ Sở Toán Học và Công Thức Tính Cohen's Kappa ($\kappa$)

Hệ số Cohen's Kappa ($\kappa$) là thước đo thống kê kinh điển dùng để đo lường mức độ đồng thuận giữa hai người đánh giá đối với các biến định danh (categorical items), loại trừ yếu tố trùng hợp ngẫu nhiên.

### 3.1. Công thức tính toán
$$\kappa = \frac{P_o - P_e}{1 - P_e}$$

Trong đó:
- $N$: Tổng số mẫu dữ liệu hợp lệ ($N = 36$).
- $P_o$ (Observed Agreement): Tỷ lệ các mẫu mà Annotator A và Annotator B đưa ra cùng nhãn:
  $$P_o = \frac{\sum_{i=1}^{N} \mathbb{I}(y_{A,i} == y_{B,i})}{N}$$
- $P_e$ (Expected Agreement by Chance): Tỷ lệ đồng thuận kỳ vọng nếu hai người gán nhãn ngẫu nhiên độc lập dựa trên tần suất biên (marginal proportions):
  $$P_e = \sum_{k \in \text{Categories}} \frac{\text{Count}_A(k) \times \text{Count}_B(k)}{N^2}$$

### 3.2. Thang đo diễn giải Landis & Koch (1977)

| Khoảng giá trị của $\kappa$ | Mức độ đồng thuận (Strength of Agreement) | Khuyến nghị hành động kỹ thuật |
| :---: | :--- | :--- |
| **$< 0.00$** | **Poor (Kém)** | Bất đồng mang tính hệ thống; người đánh giá hiểu ngược hướng dẫn. Bắt buộc đào tạo lại. |
| **$0.00 - 0.20$** | **Slight (Rất thấp)** | Mức độ đồng thuận tương đương chọn ngẫu nhiên. Bộ hướng dẫn chưa rõ ràng. |
| **$0.21 - 0.40$** | **Fair (Tương đối thấp)** | Chấp nhận ở mức thử nghiệm sơ bộ; cần rà soát lại các ca biên (edge cases). |
| **$0.41 - 0.60$** | **Moderate (Trung bình)** | Mức độ chấp nhận được đối với tác vụ phân loại chủ đề mạng xã hội phức tạp. |
| **$0.61 - 0.80$** | **Substantial (Đáng kể / Tốt)** | Mức đồng thuận cao, phản ánh độ tin cậy vững chắc của bộ hướng dẫn gán nhãn. |
| **$0.81 - 1.00$** | **Almost Perfect (Gần như hoàn hảo)** | Đồng thuận gần như tuyệt đối; dữ liệu rất rõ ràng và người duyệt hiểu đồng nhất. |

---

## 4. Các Giới Hạn Lý Thuyết Của Cohen's Kappa và Cách Diễn Giải Thận Trọng

Mặc dù Cohen's Kappa là chỉ số tiêu chuẩn trong xử lý ngôn ngữ tự nhiên (NLP) và thẩm định dữ liệu, việc diễn giải Kappa đòi hỏi phải nhận thức rõ các giới hạn toán học và thực tiễn sau:

### 4.1. Nghịch lý Kappa (The Kappa Paradox — Feinstein & Cicchetti, 1990)
1. **Nghịch lý 1 (Prevalence Problem - Lệch phân bố nhãn):**
   - Khi một nhãn chiếm tỷ lệ áp đảo trong tập dữ liệu (ví dụ nhãn `Khác` hoặc nhãn `Positive`), xác suất ngẫu nhiên kỳ vọng $P_e$ sẽ rất lớn.
   - Khi $P_e$ quá cao (ví dụ $P_e = 0.85$), dù tỷ lệ đồng thuận thực tế rất cao (ví dụ $P_o = 0.90$), giá trị Kappa tính ra có thể rất thấp ($\kappa = \frac{0.90 - 0.85}{1 - 0.85} = 0.33 \rightarrow$ chỉ ở mức "Fair").
   - **Cách diễn giải thận trọng:** Luôn quan sát đồng thời cả $P_o$ và $\kappa$. Không vội kết luận người đánh giá bất đồng nếu $P_o$ thực tế rất cao nhưng bị ảnh hưởng bởi phân bố nhãn lệch.
2. **Nghịch lý 2 (Bias Problem - Thiên lệch biên):**
   - Sự khác biệt về xu hướng gán nhãn của từng người (một người có xu hướng khắt khe gán `Negative`, người kia có xu hướng lạc quan gán `Positive`) làm biến dạng mẫu số $(1 - P_e)$ và phóng đại giá trị Kappa.

### 4.2. Độ tin cậy (Reliability) KHÔNG ĐỒNG NGHĨA VỚI Tính chân lý (Validity)
- **Kappa chỉ đo lường tính nhất quán giữa 2 cá nhân (Inter-rater Reliability)**, hoàn toàn **không chứng minh nhãn đó là đúng với thực tế khách quan (Ground Truth Validity)**.
- *Ví dụ:* Nếu cả hai người đánh giá đều hiểu sai câu châm biếm `BM_019` là khen ngợi và cùng gán `Positive`, Kappa của mẫu này sẽ là 1.0 (hoàn hảo), nhưng thực tế nhãn đó là SAI so với bản chất ngôn ngữ.
- **Cách diễn giải thận trọng:** Hội đồng thẩm định (Adjudication Panel) vẫn phải xem xét độc lập các mẫu, đặc biệt là nhóm 12 mẫu phức tạp đã được gắn cờ `needs_human_review = True`.

### 4.3. Giới hạn kích thước mẫu nhỏ ($N = 36$)
- Trong tập benchmark nội bộ gồm 36 mẫu, mỗi một mẫu bình luận chiếm khoảng $2.78\%$ tỷ trọng.
- Chỉ cần phát sinh 3 đến 4 mẫu bất đồng đã có thể làm suy giảm đáng kể giá trị Kappa.
- **Cách diễn giải thận trọng:** Giá trị Kappa trên 36 mẫu cần được xem như một **chỉ báo định hướng (Diagnostic Indicator)** để phát hiện các nhóm chủ đề gây tranh cãi, không coi là thước đo tuyệt đối của toàn bộ tập dữ liệu lớn.

---

## 5. Quy Trình Xử Lý Sau Khi Có Kết Quả Đối Soát

```mermaid
graph TD
    A[Chạy benchmark/compare_annotators.py] --> B{Trạng thái kết quả}
    B -->|NOT READY| C[DỪNG: Chờ Annotator A và B hoàn tất gán nhãn thực tế]
    B -->|PARTIAL DATA| D[CẢNH BÁO: Yêu cầu Annotator bổ sung các mẫu thiếu nhãn]
    B -->|READY| E[Phân loại danh sách mẫu]
    E --> F[Nhóm Đồng thuận: None]
    E --> G[Nhóm Bất đồng: SentimentOnly, TopicOnly, Both]
    F --> H[Giai đoạn 3A: Phê duyệt nhanh sang Approved]
    G --> I[Giai đoạn 3B: Triệu tập Hội đồng Adjudication Panel]
    I --> J[Áp dụng ANNOTATION_GUIDELINES.md phân giải]
    J --> K[Chốt nhãn cuối và cập nhật GROUND_TRUTH_ADJUDICATION_TEMPLATE.csv]
```

1. **Tuyệt đối không tự ý lấy kết quả của một bên:** Nếu Annotator A và B bất đồng, thư ký không được tự ý chọn nhãn của A hoặc B mà bắt buộc phải ghi nhận vào danh sách chờ hội chẩn.
2. **Phiên họp hội chẩn do Lead Adjudicator chủ trì:** Áp dụng nghiêm ngặt các quy tắc ưu tiên tại [benchmark/ANNOTATION_GUIDELINES.md](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/benchmark/ANNOTATION_GUIDELINES.md) để phân giải từng mẫu bất đồng.
3. **Cập nhật hồ sơ kiểm toán:** Điền kết quả cuối cùng vào tệp [benchmark/GROUND_TRUTH_ADJUDICATION_TEMPLATE.csv](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/benchmark/GROUND_TRUTH_ADJUDICATION_TEMPLATE.csv) kèm lý do quyết định (`decision_rationale`) trước khi chuyển trạng thái sang `Approved`.
