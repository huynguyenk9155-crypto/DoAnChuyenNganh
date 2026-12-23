# BÁO CÁO RÀ SOÁT GROUND TRUTH BENCHMARK NỘI BỘ
## GIAI ĐOẠN 6.1 – ĐÁNH GIÁ CHẤT LƯỢNG NHÃN THỦ CÔNG

---

## 1. Mục tiêu và Phạm vi Rà soát
- **Mục tiêu:** Rà soát thủ công, chi tiết từng bản ghi trong bộ Ground Truth nội bộ (`benchmark/ground_truth.csv`) trước khi tiến hành đo lường hiệu năng của AI Agent; nhận diện các điểm vênh ngữ nghĩa, xung đột đa chủ đề và các trường hợp thiếu ngữ cảnh.
- **Phạm vi dữ liệu:** 36 bản ghi tiếng Việt giả lập (`BM_001` đến `BM_036`) tương ứng giữa [benchmark/eval_inputs.csv](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/benchmark/eval_inputs.csv) và [benchmark/ground_truth.csv](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/benchmark/ground_truth.csv).
- **Hệ nhãn quy chiếu:** Đúng theo đặc tả hiện có trong [services/social_ai_analyzer.py](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/services/social_ai_analyzer.py):
  - Cảm xúc (3 nhãn): `Positive`, `Negative`, `Neutral`.
  - Chủ đề (6 nhóm): `Tuyển sinh`, `Học phí và học bổng`, `Chất lượng đào tạo`, `Cơ sở vật chất`, `Trải nghiệm sinh viên`, `Khác`.

---

## 2. Bảng Rà Soát Chi Tiết Toàn Bộ 36 Bản Ghi

### 2.1. Nhóm Ưu Tiên: 12 Bản ghi Cần Người Duyệt (`needs_human_review = True`)

| item_id | Nội dung bình luận (`text`) | Sentiment hiện tại | Topic hiện tại | Lý do nhãn có thể chưa chắc chắn | Đề xuất xử lý |
| :--- | :--- | :---: | :---: | :--- | :--- |
| **BM_019** | "Trường tuyệt vời thật đấy, đóng 30 củ tiền học phí xong vào học phòng quạt trần quay cọt kẹt." | `Negative` | `Cơ sở vật chất` | Câu châm biếm mỉa mai ("tuyệt vời thật đấy" nhưng ý phủ định). Đề cập trực tiếp cả "tiền học phí" (30 triệu) và "phòng quạt trần quay cọt kẹt". Có thể tranh cãi trọng tâm là Học phí hay Cơ sở vật chất. | **Cần bổ sung hướng dẫn gán nhãn:** Quy định thứ tự ưu tiên khi mâu thuẫn giữa chi phí và dịch vụ nhận lại; chấp nhận Multi-label hoặc gán nhãn chính là `Học phí và học bổng`. |
| **BM_020** | "Thầy dạy thì đỉnh thật nhưng chấm điểm bài thi gắt như chanh vắt." | `Neutral` | `Chất lượng đào tạo` | Khen vế đầu ("dạy đỉnh thật" $\rightarrow$ Positive), chê vế sau ("chấm gắt như chanh vắt" $\rightarrow$ Negative). Nhãn Neutral phản ánh tính trung hòa, nhưng có thể bị đánh giá là Positive (khen năng lực) hoặc Negative (bức xúc điểm). | **Cần người duyệt & Bổ sung hướng dẫn:** Quy định rõ các câu phức khen-chê cân bằng có được mặc định gán là Neutral hay cần tách riêng. |
| **BM_021** | "Trường đẹp lung linh như resort, mỗi tội học phí cũng đắt đỏ như đi nghỉ dưỡng." | `Neutral` | `Khác` | Khen CSVC ("đẹp như resort"), chê chi phí ("học phí đắt đỏ"). Gán Topic `Khác` làm mất thông tin của cả 2 mảng. | **Cần người duyệt:** Thống nhất chuyển chủ đề sang `Học phí và học bổng` hoặc `Cơ sở vật chất`, không nên để `Khác`. |
| **BM_022** | "Không biết ngành này ra trường xin việc thế nào chứ học phí thì thấy chóng mặt rồi." | `Negative` | `Chất lượng đào tạo` | Lo âu về cơ hội việc làm đầu ra (`Chất lượng đào tạo`) kết hợp bức xúc chi phí (`Học phí và học bổng`). Vế thể hiện cảm xúc tiêu cực trực tiếp và mạnh nhất là "học phí chóng mặt". | **Cần người duyệt:** Đánh giá chuyển Topic sang `Học phí và học bổng` vì cảm xúc tiêu cực xuất phát từ học phí. |
| **BM_023** | "Cũng tạm, không có gì nổi bật so với các trường xung quanh." | `Neutral` | `Khác` | Nhận xét chung chung, không chỉ rõ đối tượng cụ thể. Có thể tranh luận là `Trải nghiệm sinh viên` hay `Chất lượng đào tạo`. | **Giữ nguyên (Neutral / Khác):** Bổ sung hướng dẫn: các câu đánh giá chung toàn trường không nói rõ khía cạnh nào sẽ quy về `Khác`. |
| **BM_024** | "Điểm chuẩn thấp thế này thì vào học xong ra trường làm gì nhỉ?" | `Negative` | `Tuyển sinh` | Câu hỏi tu từ hoài nghi. Vừa nhắc "Điểm chuẩn" (`Tuyển sinh`), vừa đặt vấn đề "ra trường làm gì" (`Chất lượng đào tạo`). | **Cần người duyệt:** Thống nhất quy tắc: gán theo đối tượng nguyên nhân ("điểm chuẩn" $\rightarrow$ Tuyển sinh) hay hệ quả ("ra trường làm gì" $\rightarrow$ Đào tạo). |
| **BM_025** | "inbox mình" | `Neutral` | `Khác` | Quá ngắn (2 từ), chỉ là hành động kêu gọi nhắn tin riêng, hoàn toàn không có ngữ cảnh để xác định dịch vụ nào. | **Cần người duyệt:** Quyết định xem có nên loại bỏ khỏi tập benchmark tính điểm hay giữ làm mẫu kiểm tra câu ngắn. |
| **BM_026** | "vcl =)))" | `Neutral` | `Khác` | Teencode/từ cảm thán mạng xã hội. Không có nội dung ngữ nghĩa hay đối tượng rõ ràng. Có thể là cười cợt vui vẻ hoặc cảm thán tiêu cực. | **Chưa đủ căn cứ xác định nhãn:** Đề xuất loại bỏ mẫu này khỏi tập tính điểm cốt lõi, xếp vào nhóm ngoại lệ không chấm điểm. |
| **BM_027** | "thầy đỉnh vl" | `Positive` | `Chất lượng đào tạo` | Lời khen ngắn dùng tiếng lóng mạnh ("đỉnh vl"). Đối tượng là "thầy" (`Chất lượng đào tạo`). | **Giữ nguyên (Positive / Chất lượng đào tạo):** Cần người duyệt xác nhận sự chấp nhận tiếng lóng mạng trong tập benchmark. |
| **BM_028** | "chấm hóng review" | `Neutral` | `Khác` | Hành động tương tác giữ chỗ trên mạng xã hội. Không có sắc thái khen chê hay thông tin đối tượng. | **Giữ nguyên (Neutral / Khác):** Bổ sung quy định: các tương tác kỹ thuật mạng xã hội (chấm, hóng, share) mặc định là `Neutral` và `Khác`. |
| **BM_029** | "ok cảm ơn b" | `Positive` | `Khác` | Lời cảm ơn xã giao ngắn gọn. Một số chuẩn gán nhãn coi cảm ơn thông thường là `Neutral` nếu không kèm theo sự khen ngợi chất lượng dịch vụ. | **Cần bổ sung hướng dẫn gán nhãn:** Quy định rõ các câu cảm ơn xã giao ngắn được gán là `Positive` hay `Neutral`. |
| **BM_030** | "đắt xắt ra miếng" | `Positive` | `Học phí và học bổng` | Thành ngữ: giá cao nhưng chất lượng tương xứng. Đề cập cả chi phí (`Học phí`) và giá trị (`Chất lượng đào tạo`). | **Cần người duyệt:** Thống nhất xem câu thành ngữ chi phí - chất lượng này ưu tiên nhãn `Học phí và học bổng` hay `Chất lượng đào tạo`. |

---

### 2.2. Nhóm 24 Bản ghi Đã Rõ Ràng (`needs_human_review = False`)

#### A. 18 Mẫu Nhóm Giáo dục Rõ ràng (`clear`):
- **BM_001:** *"Thủ tục xét tuyển học bạ của trường nhanh gọn các anh chị tư vấn rất nhiệt tình!"* $\rightarrow$ `Positive`, `Tuyển sinh`. (Rõ ràng 100%. **Đề xuất: Giữ nguyên**).
- **BM_002:** *"Điểm chuẩn thông báo mập mờ gọi hotline tuyển sinh cả ngày không ai nhấc máy."* $\rightarrow$ `Negative`, `Tuyển sinh`. (Rõ ràng 100%. **Đề xuất: Giữ nguyên**).
- **BM_003:** *"Trường cho mình hỏi hạn chót nộp hồ sơ xét tuyển nguyện vọng 2 là ngày nào ạ?"* $\rightarrow$ `Neutral`, `Tuyển sinh`. (Rõ ràng 100%. **Đề xuất: Giữ nguyên**).
- **BM_004:** *"Chính sách học bổng khuyến khích học tập 100% kỳ này rất công bằng và kịp thời."* $\rightarrow$ `Positive`, `Học phí và học bổng`. (Rõ ràng 100%. **Đề xuất: Giữ nguyên**).
- **BM_005:** *"Học phí đầu năm tăng thêm 15% mà không có thông báo trước sinh viên khó xoay sở."* $\rightarrow$ `Negative`, `Học phí và học bổng`. (Rõ ràng 100%. **Đề xuất: Giữ nguyên**).
- **BM_006:** *"Mọi người cho mình hỏi thời gian nộp học phí kỳ 2 và số tài khoản của phòng tài vụ với."* $\rightarrow$ `Neutral`, `Học phí và học bổng`. (Rõ ràng 100%. **Đề xuất: Giữ nguyên**).
- **BM_007:** *"Thầy cô bộ môn CNTT dạy rất có tâm kiến thức bám sát thực tế doanh nghiệp."* $\rightarrow$ `Positive`, `Chất lượng đào tạo`. (Rõ ràng 100%. **Đề xuất: Giữ nguyên**).
- **BM_008:** *"Chương trình học nặng lý thuyết cổ lỗ sĩ giảng viên đọc slide từ đầu đến cuối buổi."* $\rightarrow$ `Negative`, `Chất lượng đào tạo`. (Rõ ràng 100%. **Đề xuất: Giữ nguyên**).
- **BM_009:** *"Môn Trí tuệ nhân tạo kỳ này học theo giáo trình nào vậy các bạn tiền bối?"* $\rightarrow$ `Neutral`, `Chất lượng đào tạo`. (Rõ ràng 100%. **Đề xuất: Giữ nguyên**).
- **BM_010:** *"Thư viện trường mới nâng cấp không gian tự học điều hòa mát rượi dàn PC phòng lab cấu hình cao."* $\rightarrow$ `Positive`, `Cơ sở vật chất`. (Rõ ràng 100%. **Đề xuất: Giữ nguyên**).
- **BM_011:** *"Nhà vệ sinh tầng 4 bốc mùi nồng nặc thang máy hỏng 2 tuần nay chưa thấy ai sửa."* $\rightarrow$ `Negative`, `Cơ sở vật chất`. (Rõ ràng 100%. **Đề xuất: Giữ nguyên**).
- **BM_012:** *"Khuôn viên nhà trường mở cửa từ mấy giờ đến mấy giờ để vào gửi xe vậy ạ?"* $\rightarrow$ `Neutral`, `Cơ sở vật chất`. (Rõ ràng 100%. **Đề xuất: Giữ nguyên**).
- **BM_013:** *"Hoạt động câu lạc bộ và chuỗi sự kiện chào tân sinh viên năm nay đỉnh chóp gắn kết cực kỳ."* $\rightarrow$ `Positive`, `Trải nghiệm sinh viên`. (Rõ ràng 100%. **Đề xuất: Giữ nguyên**).
- **BM_014:** *"Ban chấp hành đoàn hội làm việc quan liêu bắt ép sinh viên tham gia phong trào vô bổ để tính điểm rèn luyện."* $\rightarrow$ `Negative`, `Trải nghiệm sinh viên`. (Rõ ràng 100%. **Đề xuất: Giữ nguyên**).
- **BM_015:** *"Ai có link đăng ký tham gia câu lạc bộ ghi-ta cho mình xin với nhé."* $\rightarrow$ `Neutral`, `Trải nghiệm sinh viên`. (Rõ ràng 100%. **Đề xuất: Giữ nguyên**).
- **BM_016:** *"Chúc mừng nhà trường kỷ niệm 20 năm thành lập chúc trường ngày càng phát triển vững mạnh!"* $\rightarrow$ `Positive`, `Khác`. (Rõ ràng 100%. **Đề xuất: Giữ nguyên**).
- **BM_017:** *"Thời khóa biểu xếp lịch học nhảy cóc từ sáng sớm đến tối muộn rất bất cập."* $\rightarrow$ `Negative`, `Khác`. (Lưu ý: Lịch học có thể được xếp vào "Trải nghiệm sinh viên" hoặc "Chất lượng đào tạo", nhưng gán `Khác` là an toàn vì mang tính hành chính/điều hành. **Đề xuất: Giữ nguyên, ghi chú hướng dẫn**).
- **BM_018:** *"Hôm nay văn phòng một cửa có làm việc buổi chiều không mọi người ơi?"* $\rightarrow$ `Neutral`, `Khác`. (Rõ ràng 100%. **Đề xuất: Giữ nguyên**).

#### B. 6 Mẫu Ngoài phạm vi giáo dục (`out_of_domain`):
- **BM_031:** *"Pass lại áo hoodie local brand size L new tag 150k cho bạn nào cần."* $\rightarrow$ `Neutral`, `Khác`. (Rõ ràng 100%. **Đề xuất: Giữ nguyên**).
- **BM_032:** *"Cần tìm 1 bạn nữ ở ghép phòng trọ khép kín gần cổng trường, giá 1tr5/tháng."* $\rightarrow$ `Neutral`, `Khác`. (Rõ ràng 100%. **Đề xuất: Giữ nguyên**).
- **BM_033:** *"Quán trà sữa gần trường đang tuyển nhân viên part-time ca tối, lương 25k/h."* $\rightarrow$ `Neutral`, `Khác`. (Rõ ràng 100%. **Đề xuất: Giữ nguyên**).
- **BM_034:** *"Cho thuê xe máy theo ngày giá rẻ, mũ bảo hiểm đầy đủ liên hệ số 0987xxx."* $\rightarrow$ `Neutral`, `Khác`. (Rõ ràng 100%. **Đề xuất: Giữ nguyên**).
- **BM_035:** *"Trận bóng đá tối nay ai đi xem cùng không, ib lập kèo nhé."* $\rightarrow$ `Neutral`, `Khác`. (Rõ ràng 100%. **Đề xuất: Giữ nguyên**).
- **BM_036:** *"Cảnh báo quán cơm tấm đầu ngõ bán đồ ăn ôi thiu làm đau bụng."* $\rightarrow$ `Negative`, `Khác`. (Cảm xúc Negative về vệ sinh hàng quán ngoài trường; Topic Khác. Rõ ràng 100%. **Đề xuất: Giữ nguyên**).

---

## 3. Tổng Hợp Các Điểm Cần Bổ Sung Trong Hướng Dẫn Gán Nhãn (Annotation Guidelines)

Qua quá trình rà soát, cần xây dựng một tài liệu hướng dẫn gán nhãn chi tiết để giải quyết các trường hợp biên:
1. **Quy tắc câu đa chủ đề (Multi-topic Precedence):**
   - Khi một câu chứa cả phàn nàn về học phí và cơ sở vật chất (như BM_019), quy định ưu tiên thuộc về đối tượng gây ra bức xúc chính, hoặc cho phép chấp nhận cả hai nhãn (Secondary Label).
2. **Quy tắc câu trái chiều cảm xúc (Mixed Sentiment Resolution):**
   - Khi một câu có 2 vế đối lập rõ rệt (như BM_020 "dạy đỉnh nhưng chấm gắt"): Quy định thống nhất gán `Neutral` hay tách thành nhãn `Mixed`.
3. **Quy tắc câu khẩu ngữ / lời cảm ơn xã giao:**
   - Quy định rõ các câu như "cảm ơn bạn", "ok" được tính là `Positive` hay `Neutral`.
4. **Quy tắc xử lý câu không đủ ngữ cảnh:**
   - Các câu quá ngắn (dưới 3 từ, teencode biểu cảm) không có ngữ cảnh đi kèm nên được loại khỏi tập benchmark chấm điểm để tránh phạt sai mô hình AI.

---

## 4. Báo Cáo Phân Loại Minh Bạch

### 4.1. Đã kiểm tra trực tiếp:
1. Đối chiếu trực tiếp từng cặp dòng giữa `benchmark/eval_inputs.csv` và `benchmark/ground_truth.csv`.
2. Kiểm tra tính hợp lệ của toàn bộ 36 nhãn `expected_sentiment` và `expected_topic` theo đúng danh mục hỗ trợ của `services/social_ai_analyzer.py`.
3. Xác nhận tính đầy đủ của 18 mẫu rõ ràng và 6 mẫu ngoài phạm vi giáo dục.

### 4.2. Những nhãn cần con người quyết định (Human Decisions Needed):
- **12 mẫu đánh dấu `needs_human_review = True` (BM_019 đến BM_030):**
  - Cần hội đồng tối thiểu 2 người duyệt chốt nhãn cho câu mỉa mai (BM_019), câu khen chê trái chiều (BM_020, BM_021), câu thành ngữ kép (BM_030).
  - Cần quyết định loại bỏ hay giữ lại các câu thiếu ngữ cảnh (BM_025, BM_026).

### 4.3. Những gì chưa thể xác minh:
- **Ngữ cảnh bài đăng gốc của các bình luận ngắn:** Không thể xác minh câu "inbox mình" hay "vcl =)))" phản hồi cho chủ đề gì vì bộ dữ liệu benchmark chỉ lưu nội dung bình luận cô lập.
- **Tính chính thức của Ground Truth:** Ground Truth này **chưa được chuyên gia ngôn ngữ học hoặc hội đồng giáo dục chính thức phê duyệt**, hiện tại là bản thiết kế kiểm thử của nhóm kỹ thuật.
- **Chất lượng AI thực tế:** **Chưa chạy đo lường AI thực tế**; chưa có bất kỳ điểm số nào được công bố.

### 4.4. Xác nhận Giới hạn An toàn:
- Không sửa đổi bất kỳ tệp dữ liệu nào (`ground_truth.csv`, `eval_inputs.csv`, `test.csv` giữ nguyên 100%).
- Không sửa đổi bất kỳ service hoặc controller nghiệp vụ nào.
- Không import `main.py`, không chạy Flask, không kết nối SQL Server, không gọi AI API.
- Tệp báo cáo này được lưu trữ độc lập tại [benchmark/GROUND_TRUTH_REVIEW_REPORT.md](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/benchmark/GROUND_TRUTH_REVIEW_REPORT.md).
