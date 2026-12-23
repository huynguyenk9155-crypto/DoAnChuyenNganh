# HƯỚNG DẪN THỰC HIỆN GÁN NHÃN MÙ ĐÔI (BLIND REVIEW INSTRUCTIONS)
## DỰ ÁN HỆ THỐNG PHÂN TÍCH MẠNG XÃ HỘI GIÁO DỤC (`AI_Agent_Project`)
### BỘ DỮ LIỆU ĐỐI SOÁT CHUẨN BENCHMARK NỘI BỘ — GIAI ĐOẠN 6.6

---

## 1. Giới Thiệu và Mục Tiêu Quy Trình

Tài liệu này cung cấp hướng dẫn bắt buộc dành cho **Người đánh giá A (Annotator A)** và **Người đánh giá B (Annotator B)** trong quy trình gán nhãn độc lập mù đôi (Double-Blind Annotation).

Mục tiêu của quy trình là thu thập đánh giá độc lập, trung thực của con người trên 36 mẫu bình luận tiếng Việt giả lập thuộc tập benchmark nội bộ, làm cơ sở khoa học để thiết lập Ground Truth chuẩn tắc mà **không bị chi phối hay định kiến** bởi nhãn hệ thống ban đầu.

> [!IMPORTANT]
> **TÀI LIỆU QUY CHUẨN GỐC:**
> Mọi tiêu chí phân định ngữ nghĩa chuyên môn chi tiết, các ví dụ điển hình và thứ tự ưu tiên gán nhãn tuân thủ theo:
> [benchmark/ANNOTATION_GUIDELINES.md](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/benchmark/ANNOTATION_GUIDELINES.md).

---

## 2. Nguyên Tắc Mù Đôi và Độc Lập Tuyệt Đối (Double-Blind Protocol)

1. **Làm việc độc lập 100%:**
   - Người đánh giá A chỉ mở và làm việc trên tệp [benchmark/ANNOTATOR_A_BLIND_REVIEW.csv](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/benchmark/ANNOTATOR_A_BLIND_REVIEW.csv).
   - Người đánh giá B chỉ mở và làm việc trên tệp [benchmark/ANNOTATOR_B_BLIND_REVIEW.csv](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/benchmark/ANNOTATOR_B_BLIND_REVIEW.csv).
   - Tuyệt đối **không trao đổi, thảo luận, so sánh hay gửi nhãn** cho nhau trong suốt quá trình đánh giá trước khi nộp kết quả cho Hội đồng thẩm định.
2. **Không tra cứu hoặc sử dụng nhãn Ground Truth làm đáp án tham khảo:**
   - Các tệp blind review được thiết kế chỉ chứa `item_id` và `text`.
   - Người đánh giá tuyệt đối không mở tệp `ground_truth.csv` hoặc `GROUND_TRUTH_ADJUDICATION_TEMPLATE.csv` để tra cứu nhãn gốc giả định ban đầu.
3. **Không tự động phê duyệt mẫu:**
   - Người đánh giá chỉ có nhiệm vụ đưa ra quan điểm cá nhân khách quan dựa trên câu chữ.
   - Quyết định phê duyệt chính thức (`Approved`) thuộc thẩm quyền duy nhất của Hội đồng thẩm định (Adjudication Panel) tại phiên họp hội chẩn sau khi hoàn thành đối soát bất đồng.

---

## 3. Cấu Trúc Tệp Gán Nhãn CSV

Tệp CSV gán nhãn gồm đúng 6 cột:

| Tên cột | Ý nghĩa | Ai điền / Định dạng hợp lệ |
| :--- | :--- | :--- |
| `item_id` | Mã định danh mẫu bình luận (`BM_001` đến `BM_036`) | Hệ thống cung cấp sẵn (Không chỉnh sửa) |
| `text` | Nội dung văn bản bình luận tiếng Việt | Hệ thống cung cấp sẵn (Không chỉnh sửa) |
| `annotator_sentiment` | Nhãn cảm xúc đánh giá | **Người đánh giá điền:** `Positive`, `Negative`, hoặc `Neutral` |
| `annotator_topic` | Nhãn chủ đề đánh giá | **Người đánh giá điền:** Chọn đúng 1 trong 6 chủ đề hợp lệ |
| `needs_human_review` | Đánh dấu bản ghi phức tạp/mơ hồ | **Người đánh giá điền:** `True` nếu cần hội chẩn, để trống hoặc `False` nếu rõ ràng |
| `reviewer_notes` | Ghi chú lý do, từ lóng, bối cảnh | **Người đánh giá điền:** Tùy chọn (khuyến nghị điền khi `needs_human_review = True`) |

---

## 4. Hệ Nhãn Hợp Lệ

Người đánh giá chỉ được phép sử dụng danh mục nhãn chuẩn tắc sau (phân biệt hoa thường, đúng chính tả tiếng Anh và tiếng Việt):

### 4.1. Nhãn Cảm Xúc (Sentiment - Đúng 3 nhãn)
- **`Positive` (Tích cực):** Bình luận khen ngợi, hài lòng, tán thưởng, ủng hộ, biết ơn, khích lệ hoặc đánh giá cao nhà trường, thầy cô, dịch vụ.
  - *Ví dụ:* "Thủ tục xét tuyển học bạ nhanh gọn tư vấn nhiệt tình", "Thư viện điều hòa mát rượi PC cấu hình cao".
- **`Negative` (Tiêu cực):** Bình luận chê bai, bức xúc, phàn nàn, thất vọng, chỉ trích khuyết điểm, cảnh báo sự cố bất cập hoặc hoài nghi nghiêm trọng.
  - *Ví dụ:* "Điểm chuẩn thông báo mập mờ gọi hotline không ai nhấc máy", "Học phí tăng 15% không báo trước".
- **`Neutral` (Trung tính):** Bình luận khách quan, không chứa thái độ khen chê; thuần túy hỏi đáp thông tin, rao vặt khách quan hoặc tương tác xã giao không có đánh giá chất lượng.
  - *Ví dụ:* "Hạn nộp hồ sơ xét tuyển là ngày nào ạ?", "Pass lại áo hoodie local brand size L".

### 4.2. Nhãn Chủ Đề Giáo Dục (Topic - Đúng 6 nhóm)

| Tên chủ đề | Phạm vi nội dung | Ví dụ từ khóa nhận diện |
| :--- | :--- | :--- |
| **`Tuyển sinh`** | Thủ tục xét tuyển, học bạ, điểm chuẩn, chỉ tiêu, tư vấn ngành học, hotline tuyển sinh, nhập học. | *xét tuyển, học bạ, điểm chuẩn, tư vấn ngành, hotline tuyển sinh...* |
| **`Học phí và học bổng`** | Học phí, tín chỉ, tăng học phí, hạn nộp học phí, số tài khoản tài vụ, học bổng khuyến khích, miễn giảm học phí. | *học phí, 30 củ, tăng học phí, học bổng 100%, phòng tài vụ...* |
| **`Chất lượng đào tạo`** | Giảng viên, phương pháp dạy, giáo trình, bài giảng, slide, khối lượng bài học, cơ hội việc làm đầu ra. | *thầy cô dạy có tâm, bám sát thực tế, nặng lý thuyết, đọc slide, ra trường xin việc...* |
| **`Cơ sở vật chất`** | Phòng học, giảng đường, điều hòa, quạt trần, phòng lab PC, thư viện, nhà vệ sinh, thang máy, bãi giữ xe, wifi. | *thư viện, phòng lab, máy lạnh, quạt trần, nhà vệ sinh, thang máy, bãi xe...* |
| **`Trải nghiệm sinh viên`** | CLB sinh viên, chuỗi sự kiện chào tân sinh viên, phong trào Đoàn - Hội, hoạt động ngoại khóa, điểm rèn luyện. | *câu lạc bộ, tân sinh viên, sự kiện gắn kết, đoàn hội, phong trào, điểm rèn luyện...* |
| **`Khác`** | 1. Nội dung hành chính chung: Lịch học, phòng một cửa, lễ kỷ niệm 20 năm thành lập trường.<br>2. Nội dung ngoài trường: Rao vặt mua bán, thuê trọ, việc làm thêm quán xá, cảnh báo đồ ăn ôi thiu. | *lịch học nhảy cóc, phòng một cửa, kỷ niệm thành lập, pass áo hoodie, thuê phòng trọ, quán cơm...* |

---

## 5. Hướng Dẫn Xử Lý Các Trường Hợp Ngôn Ngữ Phức Tạp

### 5.1. Câu mỉa mai, châm biếm (Sarcasm / Irony)
- **Quy tắc:** Bắt buộc giải mã theo **nghĩa tiêu cực thực tế (Negative)**, không gán theo từ ngữ khen ngợi bề mặt.
- **Gắn cờ:** Đánh dấu `needs_human_review = True` và ghi chú rõ lý do vào cột `reviewer_notes`.
- *Ví dụ mẫu (`BM_019`):*
  - Văn bản: *"Trường tuyệt vời thật đấy, đóng 30 củ tiền học phí xong vào học phòng quạt trần quay cọt kẹt."*
  - Gán: Sentiment = `Negative`, Topic = `Cơ sở vật chất` (hoặc `Học phí và học bổng`), `needs_human_review = True`.

### 5.2. Nội dung pha trộn cảm xúc (Mixed Sentiment: Vừa khen vừa chê)
- **Trường hợp hai vế cân bằng:**
  - Do hệ thống hỗ trợ 3 nhãn đơn, gán tạm thời **`Neutral`** (đại diện cho trạng thái trung hòa, bù trừ giữa 2 thái cực).
  - Bắt buộc đánh dấu `needs_human_review = True` để Hội đồng quyết định.
  - *Ví dụ mẫu (`BM_020`):* *"Thầy dạy thì đỉnh thật nhưng chấm điểm bài thi gắt như chanh vắt."* $\rightarrow$ Gán `Neutral`, `Chất lượng đào tạo`, `needs_human_review = True`.
- **Trường hợp một vế chiếm ưu thế chính:** Gán cảm xúc theo mệnh đề chính (kết luận trọng tâm của câu).

### 5.3. Tiếng lóng, Teencode và Từ viết tắt (Slang & Teencode)
- **Tiếng lóng có nghĩa rõ ràng:** Giải mã theo đúng ngữ cảnh thực tế của sinh viên:
  - *"đỉnh chóp"*, *"đỉnh vl"* $\rightarrow$ khen ngợi xuất sắc (`Positive`).
  - *"30 củ"* $\rightarrow$ 30 triệu đồng (`Học phí và học bổng`).
  - *"gắt như chanh vắt"* $\rightarrow$ quá khắt khe (`Chất lượng đào tạo`).
- **Từ cảm thán mơ hồ, không có ngữ cảnh (`BM_026`):**
  - Văn bản: *"vcl =)))"*
  - Không đủ dữ kiện để khẳng định là khen hay chê. Gán tạm thời `Neutral`, Topic `Khác`, đánh dấu `needs_human_review = True`.

### 5.4. Văn bản thiếu ngữ cảnh (Context-Deficient Comments)
- **Bình luận cụt dưới 4 từ:**
  - *"inbox mình"* (`BM_025`): Chỉ là lời mời nhắn tin riêng, không rõ về tuyển sinh hay mua bán. Gán `Neutral`, `Khác`, đánh dấu `needs_human_review = True`.
  - *"chấm hóng review"* (`BM_028`): Tương tác giữ chỗ mạng xã hội. Gán `Neutral`, `Khác`.
  - *"ok cảm ơn b"* (`BM_029`): Lời cảm ơn xã giao đơn thuần không đánh giá dịch vụ. Gán `Neutral`, `Khác`, đánh dấu `needs_human_review = True` để đối soát.
  - *"đắt xắt ra miếng"* (`BM_030`): Thành ngữ chi phí cao đi liền với chất lượng tốt. Gán `Positive`, Topic `Học phí và học bổng` (hoặc `Chất lượng đào tạo`), đánh dấu `needs_human_review = True`.

---

## 6. Quy Tắc Gắn Cờ `needs_human_review`

Người đánh giá chỉ đánh dấu `needs_human_review = True` khi gặp các tình huống sau:
1. Bình luận châm biếm, mỉa mai đa tầng nghĩa.
2. Bình luận xung đột khen-chê cân bằng giữa hai mệnh đề.
3. Bình luận đề cập giao thoa nhiều chủ đề lớn và khó xác định chủ đề nào là trọng tâm khởi phát cảm xúc.
4. Bình luận cụt, teencode, thiếu ngữ cảnh trầm trọng.

Nếu bình luận hoàn toàn rõ ràng, mạch lạc, trực tiếp thì để trống hoặc điền `False`.

---

## 7. Quy Trình Nộp và Phối Hợp Sau Khi Hoàn Thành

1. Sau khi hoàn thành đủ 36 dòng, kiểm tra lại tệp CSV bảo đảm:
   - Đủ 36 dòng dữ liệu.
   - Cột `annotator_sentiment` và `annotator_topic` đã được điền 100%.
   - Không bị sai lỗi chính tả trong tên nhãn.
2. Lưu tệp với encoding **UTF-8**.
3. Nộp tệp cho Thư ký / Quản trị viên dự án để chạy script đối soát tự động so khớp bất đồng (Disagreement Analysis) tại Giai đoạn 6.7.
