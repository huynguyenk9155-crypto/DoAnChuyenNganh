# QUY TẮC VÀ HƯỚNG DẪN GÁN NHÃN BENCHMARK NỘI BỘ
## BỘ QUY CHUẨN ĐÁNH GIÁ MÔ HÌNH PHÂN TÍCH CẢM XÚC VÀ PHÂN LOẠI CHỦ ĐỀ GIÁO DỤC
*(INTERNAL BENCHMARK ANNOTATION GUIDELINES FOR SOCIAL AI ANALYZER)*

---

## 1. Giới thiệu và Nguyên tắc Nền tảng

### 1.1. Mục đích tài liệu
Tài liệu này thiết lập bộ quy tắc gán nhãn thống nhất, khoa học và chặt chẽ dành cho người đánh giá (Human Annotator) và hội đồng thẩm định (Adjudication Panel). Bộ quy tắc này được áp dụng trực tiếp cho việc xây dựng, chuẩn hóa và kiểm thử tập dữ liệu Ground Truth nội bộ trong dự án `AI_Agent_Project`, đối chiếu với mô hình phân loại của [services/social_ai_analyzer.py](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/services/social_ai_analyzer.py).

### 1.2. Nguyên tắc nền tảng bắt buộc
1. **Tuân thủ nghiêm ngặt hệ nhãn hiện hành của hệ thống:**
   - Cảm xúc (Sentiment - 3 nhãn): `Positive`, `Negative`, `Neutral`.
   - Chủ đề (Topic - 6 nhóm): `Tuyển sinh`, `Học phí và học bổng`, `Chất lượng đào tạo`, `Cơ sở vật chất`, `Trải nghiệm sinh viên`, `Khác`.
   - Tuyệt đối **không tự ý bổ sung nhãn mới** (như `Mixed`, `Spam`, `Irrelevant`) vào hệ thống Ground Truth khi service chưa hỗ trợ.
2. **Dựa trên chứng cứ văn bản hiển ngôn (Textual Evidence):**
   - Chỉ căn cứ vào câu chữ, cấu trúc cú pháp và từ ngữ thực tế xuất hiện trong bình luận.
   - **Tuyệt đối không suy diễn** tâm lý, ý định ẩn hoặc bối cảnh ngoài luồng của tác giả nếu không có dữ kiện văn bản chứng minh.
3. **Phân định rõ ràng giữa mẫu chấm điểm cốt lõi và mẫu kiểm tra độ bền bỉ:**
   - Các mẫu rõ ràng, nhất quán dùng để tính điểm hiệu năng mô hình (Accuracy, Macro-F1).
   - Các mẫu đa nghĩa, thiếu thông tin dùng để kiểm tra năng lực nhận diện giới hạn và kích hoạt cơ chế an toàn của AI Agent.
4. **Bảo toàn trạng thái cần con người duyệt (`needs_human_review = True`):**
   - Mọi trường hợp có mâu thuẫn cảm xúc, xung đột đa chủ đề hoặc thiếu dữ cảnh chưa qua hội đồng thẩm định đều phải duy trì cờ `needs_human_review = True`. Không cá nhân nào được tự ý chốt nhãn đơn phương.

---

## 2. Định Nghĩa và Hướng Dẫn Gán Nhãn Cảm Xúc (Sentiment)

Hệ thống hỗ trợ duy nhất 3 nhãn cảm xúc theo `ALLOWED_SENTIMENTS` trong [services/social_ai_analyzer.py](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/services/social_ai_analyzer.py):

```
                        ┌──────────────────────────────────────────────┐
                        │              SENTIMENT LABELS                │
                        ├────────────────┬──────────────┬──────────────┤
                        │    Positive    │   Negative   │   Neutral    │
                        │   (Tích cực)   │  (Tiêu cực)  │ (Trung tính) │
                        └────────────────┴──────────────┴──────────────┘
```

### 2.1. Nhãn `Positive` (Tích cực)
- **Định nghĩa:** Bình luận thể hiện sự hài lòng, khen ngợi, tán thưởng, ủng hộ, biết ơn, khích lệ hoặc đánh giá cao đối tượng được nhắc đến (nhà trường, giảng viên, cơ sở vật chất, chính sách, hoạt động phong trào...).
- **Dấu hiệu nhận biết:**
  - Từ ngữ khen ngợi trực tiếp: *tuyệt vời, rất tốt, xuất sắc, tận tâm, nhiệt tình, nhanh gọn, mát rượi, cấu hình cao, công bằng, kịp thời, đỉnh chóp, gắn kết, yêu thích, uy tín...*
  - Lời chúc mừng, động viên: *chúc trường ngày càng phát triển, tự hào là sinh viên trường...*
  - Khuyến nghị tích cực: khuyên người khác nên học, khen dịch vụ đáng đồng tiền.
- **Ví dụ điển hình trong Benchmark:**
  - `BM_001`: *"Thủ tục xét tuyển học bạ của trường nhanh gọn các anh chị tư vấn rất nhiệt tình!"*
  - `BM_004`: *"Chính sách học bổng khuyến khích học tập 100% kỳ này rất công bằng và kịp thời."*
  - `BM_007`: *"Thầy cô bộ môn CNTT dạy rất có tâm kiến thức bám sát thực tế doanh nghiệp."*
  - `BM_010`: *"Thư viện trường mới nâng cấp không gian tự học điều hòa mát rượi dàn PC phòng lab cấu hình cao."*
  - `BM_013`: *"Hoạt động câu lạc bộ và chuỗi sự kiện chào tân sinh viên năm nay đỉnh chóp gắn kết cực kỳ."*
- **Điểm lưu ý biên:** Không gán `Positive` cho các câu châm biếm, mỉa mai dù bề mặt câu có chứa từ "tuyệt vời" hay "quá đỉnh" (xem chi tiết mục 4.1).

### 2.2. Nhãn `Negative` (Tiêu cực)
- **Định nghĩa:** Bình luận thể hiện sự bức xúc, phàn nàn, thất vọng, chê bai, hoài nghi nghiêm trọng, chỉ trích khuyết điểm hoặc phản ánh các vấn đề bất cập, sự cố phát sinh.
- **Dấu hiệu nhận biết:**
  - Từ ngữ phê phán, chê trách: *mập mờ, tệ, chán, kém, bốc mùi, hỏng, quan liêu, bắt ép, vô bổ, bất cập, cổ lỗ sĩ, đọc slide, chóng mặt, thất vọng, lừa đảo...*
  - Cụm từ phản ánh sự cố: *gọi hotline cả ngày không ai nhấc máy, tăng học phí 15% không báo trước, thang máy hỏng 2 tuần chưa sửa...*
  - Lời cảnh báo nguy cơ: cảnh báo đồ ăn ôi thiu, khuyên không nên vào học vì chất lượng kém.
- **Ví dụ điển hình trong Benchmark:**
  - `BM_002`: *"Điểm chuẩn thông báo mập mờ gọi hotline tuyển sinh cả ngày không ai nhấc máy."*
  - `BM_005`: *"Học phí đầu năm tăng thêm 15% mà không có thông báo trước sinh viên khó xoay sở."*
  - `BM_008`: *"Chương trình học nặng lý thuyết cổ lỗ sĩ giảng viên đọc slide từ đầu đến cuối buổi."*
  - `BM_011`: *"Nhà vệ sinh tầng 4 bốc mùi nồng nặc thang máy hỏng 2 tuần nay chưa thấy ai sửa."*
  - `BM_014`: *"Ban chấp hành đoàn hội làm việc quan liêu bắt ép sinh viên tham gia phong trào vô bổ để tính điểm rèn luyện."*
  - `BM_036`: *"Cảnh báo quán cơm tấm đầu ngõ bán đồ ăn ôi thiu làm đau bụng."*

### 2.3. Nhãn `Neutral` (Trung tính)
- **Định nghĩa:** Bình luận khách quan, không chứa sắc thái khen hay chê; thuần túy hỏi đáp thông tin, trình bày sự việc khách quan, chia sẻ thông báo, hoặc các trao đổi mang tính thủ tục kỹ thuật.
- **Dấu hiệu nhận biết:**
  - Câu hỏi tìm kiếm thông tin không kèm cảm xúc: *...là ngày nào ạ?, ...ở đâu vậy mọi người?, ...mở cửa từ mấy giờ?, ...theo giáo trình nào?...*
  - Thông báo, rao vặt khách quan: bài đăng pass đồ, tìm phòng trọ, tuyển dụng part-time không có bình luận cảm xúc.
  - Tương tác kỹ thuật đơn thuần: *chấm, hóng review, xin link đăng ký...*
- **Ví dụ điển hình trong Benchmark:**
  - `BM_003`: *"Trường cho mình hỏi hạn chót nộp hồ sơ xét tuyển nguyện vọng 2 là ngày nào ạ?"*
  - `BM_006`: *"Mọi người cho mình hỏi thời gian nộp học phí kỳ 2 và số tài khoản của phòng tài vụ với."*
  - `BM_009`: *"Môn Trí tuệ nhân tạo kỳ này học theo giáo trình nào vậy các bạn tiền bối?"*
  - `BM_012`: *"Khuôn viên nhà trường mở cửa từ mấy giờ đến mấy giờ để vào gửi xe vậy ạ?"*
  - `BM_015`: *"Ai có link đăng ký tham gia câu lạc bộ ghi-ta cho mình xin với nhé."*
  - `BM_018`: *"Hôm nay văn phòng một cửa có làm việc buổi chiều không mọi người ơi?"*
  - `BM_031` đến `BM_035`: Các bài đăng mua bán đồ, tìm phòng trọ, tuyển part-time, thuê xe máy ngoài trường.
- **Quy tắc phân định ranh giới giữa Neutral và Negative trong câu hỏi:**
  - Nếu câu hỏi thuần túy tìm kiếm dữ kiện: *"Bao giờ trường công bố điểm thi?"* $\rightarrow$ `Neutral`.
  - Nếu câu hỏi tu từ mang sắc thái bức xúc, chỉ trích: *"Sao điểm thi mãi chưa công bố, làm việc tắc trách vậy?"* $\rightarrow$ `Negative`.

---

## 3. Định Nghĩa và Phạm Vi 6 Chủ Đề Giáo Dục (Topic)

Căn cứ theo 6 nhóm chủ đề bắt buộc trong [services/social_ai_analyzer.py](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/services/social_ai_analyzer.py):

| Chủ đề chuẩn | Phạm vi bao hàm | Các trường hợp loại trừ |
| :--- | :--- | :--- |
| **`Tuyển sinh`** | Thông tin xét tuyển, học bạ, thi tốt nghiệp THPT, kỳ thi đánh giá năng lực, điểm chuẩn trúng tuyển, chỉ tiêu, tư vấn ngành học, hotline tuyển sinh, hồ sơ nhập học tân sinh viên. | Thủ tục học vụ sau khi đã là sinh viên chính thức (chuyển sang `Khác` hoặc `Chất lượng đào tạo`). |
| **`Học phí và học bổng`** | Định mức học phí, đơn giá tín chỉ, tăng học phí, hạn nộp học phí, số tài khoản tài vụ, học bổng khuyến khích, học bổng doanh nghiệp, miễn giảm học phí, hỗ trợ tài chính. | Chi phí sinh hoạt ngoài trường, tiền thuê phòng trọ (thuộc `Khác`). |
| **`Chất lượng đào tạo`** | Trình độ giảng viên, phương pháp sư phạm, giáo trình, bài giảng, slide, khối lượng lý thuyết/thực hành, chương trình đào tạo, chuẩn đầu ra, giá trị bằng cấp, cơ hội việc làm sau tốt nghiệp. | Thái độ của cán bộ phòng ban hành chính (thuộc `Khác`). |
| **`Cơ sở vật chất`** | Giảng đường, phòng học, quạt trần, máy chiếu, điều hòa, phòng lab, cấu hình PC, thư viện, nhà vệ sinh, thang máy, bãi gửi xe, wifi trường, ký túc xá, cảnh quan khuôn viên. | Nhà trọ tư nhân ngoài trường, quán xá bên ngoài (thuộc `Khác`). |
| **`Trải nghiệm sinh viên`** | Hoạt động Đoàn - Hội, câu lạc bộ (CLB nghệ thuật, thể thao, tình nguyện), chuỗi sự kiện chào tân sinh viên, hội thảo, giao lưu kết nối, văn hóa học đường, điểm rèn luyện. | Sự kiện văn hóa/thể thao giải trí cá nhân không do trường/CLB tổ chức (thuộc `Khác`). |
| **`Khác`** | Gồm 2 nhóm:<br>1. *Nội dung trong trường nhưng phi đào tạo*: Lịch học hành chính, phòng một cửa, lễ kỷ niệm thành lập trường, thủ tục giấy tờ chung.<br>2. *Nội dung ngoài phạm vi giáo dục*: Rao vặt, tìm phòng trọ tư nhân, việc làm thêm quán cà phê, thuê xe máy, đồ ăn vỉa hè. | Mọi nội dung rơi vào 5 nhóm chủ đề chuyên môn ở trên. |

---

## 4. Quy Tắc Xử Lý Các Trường Hợp Ngôn Ngữ Phức Tạp

### 4.1. Câu mỉa mai, châm biếm (Sarcasm / Irony)
- **Đặc trưng:** Người viết sử dụng từ ngữ có nghĩa tích cực bề mặt nhằm mục đích nhấn mạnh sự chê bai, thất vọng trước một thực tế tồi tệ hoặc bất hợp lý.
- **Quy tắc gán nhãn:**
  1. **Cảm xúc:** Bắt buộc giải mã theo **nghĩa hàm ngôn thực tế (Negative)**, không gán theo nghĩa từ ngữ hiển ngôn (Positive).
  2. **Chủ đề:** Xác định đối tượng thực sự bị phê phán.
  3. **Yêu cầu gắn cờ:** Đánh dấu `needs_human_review = True` để bảo đảm ít nhất 2 đánh giá viên cùng thống nhất về tính châm biếm của câu.
- **Phân tích ca điển hình (`BM_019`):**
  - *Nội dung:* `"Trường tuyệt vời thật đấy, đóng 30 củ tiền học phí xong vào học phòng quạt trần quay cọt kẹt."`
  - *Cảm xúc:* "Tuyệt vời thật đấy" đi liền với tương phản "đóng 30 củ... quạt cọt kẹt" $\rightarrow$ **Negative** rõ ràng.
  - *Chủ đề:* Đề cập cả "tiền học phí" và "quạt trần" (CSVC). Xem quy tắc chọn chủ đề chính tại Mục 5.

### 4.2. Câu vừa khen vừa chê (Mixed Sentiment)
- **Đặc trưng:** Câu phức chứa hai mệnh đề có cảm xúc trái ngược nhau (một vế khen, một vế chê).
- **Quy tắc gán nhãn:**
  1. **Trường hợp hai vế cân bằng ngang nhau:**
     - Do hệ thống hiện tại chỉ hỗ trợ 3 nhãn (`Positive`, `Negative`, `Neutral`), giải pháp chuẩn tắc là gán **`Neutral`** (đại diện cho trạng thái trung hòa, bù trừ giữa hai sắc thái).
     - Bắt buộc gắn cờ `needs_human_review = True`.
     - *Ví dụ (`BM_020`):* `"Thầy dạy thì đỉnh thật nhưng chấm điểm bài thi gắt như chanh vắt."` (Khen giảng dạy $\rightarrow$ Positive; Chê chấm điểm gắt $\rightarrow$ Negative). Gán tạm thời: `Neutral`, Topic: `Chất lượng đào tạo`.
  2. **Trường hợp một vế chiếm ưu thế tuyệt đối (Dominant Clause):**
     - Nếu một vế chỉ đóng vai trò nhượng bộ phụ để làm nổi bật kết luận chính (ví dụ: *"Tuy trường có khuôn viên đẹp nhưng giảng viên dạy chán ngắt không học được gì"*), cảm xúc được gán theo **mệnh đề chính** $\rightarrow$ `Negative`.

### 4.3. Câu có nhiều chủ đề (Multi-topic Sentences)
- **Đặc trưng:** Một bình luận cùng lúc nhắc đến từ 2 chủ đề giáo dục trở lên.
- **Quy tắc chọn chủ đề chính (Primary Topic Selection):** Áp dụng nghiêm ngặt theo **Thứ tự ưu tiên tại Mục 5**.
- **Yêu cầu:** Gắn cờ `needs_human_review = True` khi hai chủ đề cùng có trọng lượng lớn để hội đồng quyết định nhãn chính hoặc cho phép cơ chế chấp nhận cả hai nhãn (Multi-label Acceptability).

### 4.4. Câu cảm ơn xã giao và nghi thức giao tiếp (Social Courtesies)
- **Đặc trưng:** Các câu ngắn: "cảm ơn bạn", "ok cảm ơn b", "thanks ad", "chúc ad buổi sáng vui vẻ".
- **Quy tắc gán nhãn:**
  1. **Cảm ơn xã giao đơn thuần (không có nội dung đánh giá):**
     - Đề xuất chuẩn hóa: Sentiment **`Neutral`**, Topic **`Khác`**.
     - *Lý do:* Lời cảm ơn chỉ mang tính lịch sự giao tiếp, không thể hiện sự đánh giá chất lượng dịch vụ của trường.
     - *Ví dụ (`BM_029`):* `"ok cảm ơn b"` $\rightarrow$ Gán `Neutral`, `Khác`. (Đang ở trạng thái `needs_human_review = True` chờ nhóm chuẩn y).
  2. **Cảm ơn đi kèm khen ngợi chất lượng cụ thể:**
     - Ví dụ: *"Cảm ơn ban tư vấn tuyển sinh đã giải đáp rất chi tiết và nhiệt tình ạ!"* $\rightarrow$ Gán **`Positive`**, Topic: **`Tuyển sinh`**.

### 4.5. Tiếng lóng, Teencode và Viết tắt mạng xã hội (Slang & Teencode)
- **Đặc trưng:** Các từ viết tắt phổ biến: "csvc", "hb", "sv", "k18", "củ", "đỉnh vl", "đỉnh chóp", "gắt", "vcl =)))".
- **Quy tắc xử lý:**
  1. **Từ lóng có ý nghĩa xác định trong từ điển mạng giáo dục:**
     - Giải mã theo nghĩa thực tế: "củ" = triệu đồng; "hb" = học bổng; "csvc" = cơ sở vật chất; "đỉnh vl" / "đỉnh chóp" = rất xuất sắc; "gắt" = khắt khe.
     - *Ví dụ (`BM_027`):* `"thầy đỉnh vl"` $\rightarrow$ `Positive`, Topic: `Chất lượng đào tạo`.
  2. **Từ lóng / Thán từ đa nghĩa, không có đối tượng cụ thể:**
     - *Ví dụ (`BM_026`):* `"vcl =)))"`. Có thể là cười khoái chí (Positive) hoặc cảm thán kinh ngạc, tiêu cực (Negative). Không có đối tượng và không có bài viết gốc đi kèm.
     - **Quy tắc:** Ghi nhận **chưa đủ căn cứ xác định**, duy trì `needs_human_review = True`, không dùng mẫu này để phạt điểm mô hình phân loại.

### 4.6. Bình luận thiếu ngữ cảnh (Context-Deficient Comments)
- **Đặc trưng:** Bình luận dưới 4 từ, chỉ gồm hành động tương tác: "inbox mình", "chấm", "hóng review", "quan tâm".
- **Quy tắc gán nhãn:**
  1. **Tương tác giữ chỗ ("chấm", "hóng review" - `BM_028`):** Gán `Neutral`, Topic: `Khác`.
  2. **Hành động kêu gọi nhắn tin ("inbox mình" - `BM_025`):** Gán `Neutral`, Topic: `Khác`, nhưng bắt buộc gắn cờ `needs_human_review = True` vì không có ngữ cảnh để biết người dùng muốn hỏi về tuyển sinh, mua bán hay việc làm.
  3. **Thành ngữ ngắn phụ thuộc ngữ cảnh ("đắt xắt ra miếng" - `BM_030`):** Đề cập giá trị tương xứng với chi phí cao. Gán `Positive`, Topic đề xuất `Học phí và học bổng` (hoặc `Chất lượng đào tạo`), gắn cờ `needs_human_review = True`.

---

## 5. Quy Tắc Phân Định Chủ Đề Chính Khi Giao Thoa Đa Khía Cạnh (Precedence Rules)

Khi một bình luận đề cập nhiều chủ đề, người đánh giá phải áp dụng cây quyết định theo thứ tự ưu tiên sau:

```mermaid
graph TD
    A[Bình luận đề cập nhiều chủ đề] --> B{Có 1 chủ đề là nguyên nhân phát sinh cảm xúc chính?}
    B -->|Có| C[ƯU TIÊN 1: Chọn chủ đề là Tác nhân / Trọng tâm cảm xúc]
    B -->|Không rõ| D{Một chủ đề cụ thể và một chủ đề chung chung?}
    D -->|Có| E[ƯU TIÊN 2: Chọn chủ đề cụ thể hơn]
    D -->|Cả hai đều cụ thể ngang nhau| F[ƯU TIÊN 3: Giao thoa Học phí vs CSVC / Đào tạo]
    F --> G[Gán chủ đề theo vế chê/phàn nàn chính]
    G --> H[GẮN CỜ needs_human_review = True để Hội đồng thẩm định]
```

### Chi tiết các tầng ưu tiên:

1. **Ưu tiên 1 (Root Cause & Emotional Focus - Tác nhân khởi phát cảm xúc):**
   - Chủ đề nào là nguyên nhân trực tiếp dẫn tới thái độ khen/chê của tác giả thì chủ đề đó là chủ đề chính.
   - *Áp dụng BM_022:* `"Không biết ngành này ra trường xin việc thế nào chứ học phí thì thấy chóng mặt rồi."`
     - Vế 1: Lo lắng việc làm (`Chất lượng đào tạo`).
     - Vế 2: Bức xúc học phí đắt (`Học phí và học bổng`).
     - *Phân tích:* Vế thể hiện cảm xúc trực tiếp và mạnh mẽ nhất là "thấy chóng mặt" nhắm vào "học phí" $\rightarrow$ **Chủ đề chính ưu tiên là `Học phí và học bổng`**.
   - *Áp dụng BM_024:* `"Điểm chuẩn thấp thế này thì vào học xong ra trường làm gì nhỉ?"`
     - Tác nhân khởi phát hoài nghi là "Điểm chuẩn thấp" $\rightarrow$ **Chủ đề chính ưu tiên là `Tuyển sinh`**.

2. **Ưu tiên 2 (Specificity over Generality - Cụ thể hơn Tổng quát):**
   - Nếu bình luận vừa nhắc đến một khía cạnh cụ thể (như phòng máy, thầy dạy) vừa nhận xét trường chung chung, ưu tiên khía cạnh cụ thể.
   - Tuyệt đối không gán `Khác` cho bình luận đã chứa các từ khóa thuộc 5 nhóm giáo dục chính thức.
   - *Áp dụng BM_021:* `"Trường đẹp lung linh như resort, mỗi tội học phí cũng đắt đỏ như đi nghỉ dưỡng."`
     - Cả hai vế đều thuộc nhóm giáo dục (`Cơ sở vật chất` và `Học phí và học bổng`). Không được gán là `Khác`. Phải chọn một trong hai hoặc đưa vào biên bản đồng thuận.

3. **Ưu tiên 3 (Primary Complaint Precedence - Ưu tiên khía cạnh phàn nàn trong câu châm biếm):**
   - Trong các câu châm biếm về giá cả và chất lượng nhận lại (như BM_019), nếu người viết bức xúc vì "bỏ tiền nhiều mà nhận lại đồ tồi tàn", sự bức xúc nhắm vào sự không tương xứng của dịch vụ (`Cơ sở vật chất`).
   - Đề xuất: Chọn `Cơ sở vật chất` hoặc `Học phí và học bổng`, ghi chú rõ để hội đồng chốt nhãn đồng thuận.

---

## 6. Tiêu Chí Chuyển Mẫu Sang Trạng Thái Cần Người Duyệt (`needs_human_review = True`)

Một mẫu trong Benchmark bắt buộc phải được đánh dấu `needs_human_review = True` nếu thỏa mãn bất kỳ tiêu chí nào dưới đây:

| Mã tiêu chí | Tên tiêu chí | Mô tả chi tiết | Ví dụ áp dụng |
| :---: | :--- | :--- | :--- |
| **CRIT_01** | **Xung đột cảm xúc nội tại (Mixed Sentiment)** | Câu chứa đồng thời vế khen và vế chê với mức độ tương đương, không thể quy về một cực mà không gây tranh cãi. | `BM_020` ("dạy đỉnh nhưng chấm gắt") |
| **CRIT_02** | **Châm biếm / Mỉa mai đa tầng (Complex Sarcasm)** | Câu dùng từ ngữ khen ngợi để chê bai, có giao thoa giữa chi phí bỏ ra và chất lượng nhận lại. | `BM_019` ("tuyệt vời thật đấy, 30 củ... quạt cọt kẹt") |
| **CRIT_03** | **Giao thoa đa chủ đề ngang quyền (Multi-topic Overlap)** | Câu đề cập 2 chủ đề giáo dục trở lên mà mỗi chủ đề đều có thể trở thành chủ đề chính tùy theo góc nhìn của người đánh giá. | `BM_021` (CSVC đẹp vs Học phí đắt), `BM_022` (Việc làm vs Học phí) |
| **CRIT_04** | **Thiếu ngữ cảnh hội thoại tối thiểu (Context Deprivation)** | Câu dưới 4 từ, chỉ gồm hành động tương tác hoặc cụm từ lóng phụ thuộc bài đăng gốc. | `BM_025` ("inbox mình"), `BM_026` ("vcl =)))") |
| **CRIT_05** | **Thành ngữ đa nghĩa không ngữ cảnh (Idiomatic Ambiguity)** | Câu sử dụng thành ngữ, ngạn ngữ có thể hiểu theo nhiều khía cạnh nghiệp vụ khác nhau. | `BM_030` ("đắt xắt ra miếng") |
| **CRIT_06** | **Nghi thức giao tiếp chưa chuẩn hóa (Unstandardized Courtesy)** | Lời cảm ơn, chào hỏi xã giao ngắn chưa có sự thống nhất chung giữa nhãn Positive hay Neutral. | `BM_029` ("ok cảm ơn b") |

---

## 7. Quy Trình Ghi Nhận Bất Đồng và Cơ Chế Thống Nhất Quyết Định

Để bảo đảm tính khách quan khoa học, quy trình thẩm định Ground Truth được vận hành theo cơ chế **Hội đồng 3 bước (3-Step Adjudication Workflow)**:

```mermaid
sequenceDiagram
    autonumber
    actor AnnotatorA as Đánh giá viên A
    actor AnnotatorB as Đánh giá viên B
    participant System as Hệ thống Đối chiếu
    actor Panel as Hội đồng Thẩm định (Lead Adjudicator)

    AnnotatorA->>System: Gán nhãn độc lập (Mã ẩn)
    AnnotatorB->>System: Gán nhãn độc lập (Mã ẩn)
    System->>System: So khớp nhãn tự động
    alt Đồng thuận 100% (A == B)
        System-->>System: Cập nhật Ground Truth (needs_human_review = False)
    else Phát sinh Bất đồng (A != B)
        System->>System: Tạo bản ghi Disagreement Log
        System->>Panel: Chuyển hồ sơ họp Hội chẩn
        Panel->>Panel: Áp dụng Quy tắc Precedence / Hội thảo chuyên môn
        alt Đạt Đồng thuận sau Hội chẩn
            Panel->>System: Phê duyệt nhãn chính thức + Biên bản quyết định
            System-->>System: Cập nhật Ground Truth (needs_human_review = False)
        else Không thể đồng thuận (Ngữ liệu khuyết tật)
            Panel->>System: Chuyển mẫu sang Robustness Test Set
            System-->>System: Giữ nguyên needs_human_review = True (Loại khỏi điểm F1)
        end
    end
```

### Các bước triển khai chi tiết:

1. **Bước 1: Gán nhãn độc lập mù đôi (Double-Blind Independent Annotation)**
   - Đánh giá viên A và B nhận tệp [eval_inputs.csv](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/benchmark/eval_inputs.csv) thuần túy văn bản.
   - Tuyệt đối không được xem nhãn dự kiến trong [ground_truth.csv](file:///c:/Users/Admin/AI_Agent_Project/AI_Agent_Project/benchmark/ground_truth.csv) hoặc trao đổi trước với nhau.

2. **Bước 2: Đối soát tự động và Ghi nhận Bất đồng (Disagreement Logging)**
   - Hệ thống tự động so sánh cặp nhãn `(sentiment_A, topic_A)` với `(sentiment_B, topic_B)`.
   - Nếu có bất kỳ sự khác biệt nào, hệ thống tạo bản ghi vào `benchmark/disagreement_log.json` với cấu trúc:
     ```json
     {
       "item_id": "BM_019",
       "text": "Trường tuyệt vời thật đấy, đóng 30 củ tiền học phí xong vào học phòng quạt trần quay cọt kẹt.",
       "annotator_A": {"sentiment": "Negative", "topic": "Cơ sở vật chất", "rationale": "Phản ánh quạt trần hỏng"},
       "annotator_B": {"sentiment": "Negative", "topic": "Học phí và học bổng", "rationale": "Nhấn mạnh đóng 30 củ đắt đỏ"},
       "conflict_type": "Topic Disagreement",
       "status": "Pending Adjudication"
     }
     ```

3. **Bước 3: Hội chẩn và Ra quyết định (Adjudication Panel Resolution)**
   - Trưởng nhóm thẩm định (Lead Adjudicator) hoặc đại diện nghiệp vụ chủ trì phiên hội chẩn.
   - **Giải pháp 1 (Áp dụng quy tắc ưu tiên):** Áp dụng Mục 5 của tài liệu này để phân định nhãn chính thức.
   - **Giải pháp 2 (Chấp nhận đa nhãn - Multi-label Acceptability):** Nếu cả 2 nhãn đều đúng về mặt logic ngôn ngữ, lưu cả 2 nhãn vào danh sách chấp thuận `acceptable_topics: ["Cơ sở vật chất", "Học phí và học bổng"]`. Khi chấm điểm AI, nếu AI dự đoán trúng 1 trong 2 nhãn thì được tính là đúng.
   - **Giải pháp 3 (Loại khỏi bộ chấm điểm cốt lõi):** Nếu bình luận quá mơ hồ hoặc thiếu dữ cảnh nghiêm trọng (như BM_026), thống nhất loại bỏ mẫu này khỏi tập tính điểm Macro-F1 để bảo vệ tính công bằng cho mô hình.

---

## 8. Phân Biệt Phân Vùng Dữ Liệu: Chấm Điểm Phân Loại vs Kiểm Tra Độ Bền Bỉ

Nhằm đảm bảo đánh giá AI một cách minh bạch và chuẩn xác, bộ dữ liệu benchmark được phân chia rõ thành hai tập chức năng:

```
┌───────────────────────────────────────────────────────────────────────────┐
│                       TOÀN BỘ DỮ LIỆU BENCHMARK                           │
├─────────────────────────────────────┬─────────────────────────────────────┤
│   TẬP CHẤM ĐIỂM CỐT LÕI             │   TẬP KIỂM TRA ĐỘ BỀN BỈ & NGOẠI LỆ │
│   (Core Scoring Benchmark Set)      │   (Robustness & Edge-Case Set)      │
├─────────────────────────────────────┼─────────────────────────────────────┤
│ - Gồm 18 mẫu clear + 6 mẫu OOD      │ - Gồm 12 mẫu needs_human_review     │
│ - Ngữ nghĩa tường minh, đủ ngữ cảnh │ - Châm biếm, khen chê trái chiều,   │
│ - Dùng để tính: Precision, Recall,  │   teencode, cụm từ cụt ngủn         │
│   F1-score, Macro-F1, Confusion     │ - KHÔNG tính vào điểm Macro-F1      │
│   Matrix chính thức                 │ - Dùng để đánh giá khả năng nhận    │
│ - Mục tiêu: Đo độ chính xác mô hình │   diện mơ hồ và an toàn hệ thống    │
└─────────────────────────────────────┴─────────────────────────────────────┘
```

### Chi tiết so sánh:

| Tiêu chí | 1. Tập Chấm Điểm Cốt Lõi (Core Scoring Set) | 2. Tập Kiểm Tra Độ Bền Bỉ (Robustness Set) |
| :--- | :--- | :--- |
| **Danh sách mẫu áp dụng** | 24 mẫu: `BM_001` – `BM_018` (18 mẫu clear) và `BM_031` – `BM_036` (6 mẫu out-of-domain). | 12 mẫu: `BM_019` – `BM_030` (nhóm ambiguous và insufficient_context). |
| **Điều kiện tham gia** | `needs_human_review = False`. Nhãn Ground Truth đã được xác lập chắc chắn và không có tranh chấp. | `needs_human_review = True`. Chưa có đồng thuận tuyệt đối hoặc ngữ cảnh gốc bị khuyết. |
| **Phương thức đo lường** | - Tính toán ma trận nhầm lẫn (Confusion Matrix).<br>- Tính chỉ số Precision, Recall, F1 theo từng nhãn.<br>- Tính Macro-F1 tổng hợp cho Cảm xúc và Chủ đề. | - Thống kê tỷ lệ cảnh báo độ tin cậy thấp (Low Confidence Alert).<br>- Theo dõi xu hướng dự đoán của AI (AI倾向).<br>- **Loại trừ hoàn toàn khỏi công thức tính điểm chính thức**. |
| **Quy tắc phán xét kết quả AI** | - Dự đoán trùng khớp nhãn Ground Truth = **Đạt (Pass)**.<br>- Dự đoán sai lệch = **Không đạt (Fail)**. | - Nếu AI đưa ra cờ cảnh báo nghi vấn/mơ hồ = **Hành vi an toàn xuất sắc**.<br>- Nếu AI dự đoán sai lệch nhưng có độ tin cậy thấp = **Chấp nhận được**.<br>- Nếu AI khẳng định sai với độ tin cậy tuyệt đối = **Nguy cơ ảo giác (Hallucination Risk)**. |

---

## 9. Báo Cáo Phân Định Minh Bạch: Đề Xuất vs Quyết Định Cần Phê Duyệt vs Điểm Chưa Thể Kết Luận

### 9.1. Các quy tắc đề xuất (Proposed Guidelines)
1. Quy tắc phân định ranh giới câu hỏi thông tin (`Neutral`) và câu hỏi phàn nàn bức xúc (`Negative`).
2. Quy tắc cây quyết định 3 tầng để chọn Chủ đề chính khi bình luận đề cập đa khía cạnh (Tác nhân cảm xúc $\rightarrow$ Độ cụ thể $\rightarrow$ Khía cạnh phàn nàn).
3. Quy tắc chuẩn hóa lời cảm ơn xã giao ngắn không kèm nội dung đánh giá (`BM_029`) về `Neutral` và `Khác`.
4. Quy tắc giải mã tiếng lóng, teencode giáo dục phổ biến ("củ", "hb", "csvc", "đỉnh vl", "gắt") theo bảng từ điển thực tế.
5. Quy tắc phân vùng benchmark: tách riêng 24 mẫu cốt lõi để chấm điểm F1 và 12 mẫu biên để kiểm tra độ bền bỉ.

### 9.2. Các quyết định cần hội đồng nhóm phê duyệt (Decisions Requiring Panel Approval)
*Các điểm này tuyệt đối chưa được tự ý chốt đơn phương:*
1. **Phê duyệt nhãn chính thức cho 12 mẫu biên (`BM_019` – `BM_030`):**
   - Chốt nhãn chủ đề cho câu mỉa mai `BM_019`: Chọn `Cơ sở vật chất` hay `Học phí và học bổng` hay chấp nhận cơ chế Đa nhãn (Multi-label).
   - Chốt nhãn cảm xúc cho câu khen-chê cân bằng `BM_020`: Đồng thuận gán `Neutral` hay tách cơ chế đánh giá riêng.
   - Thống nhất chuyển chủ đề của `BM_021` từ `Khác` sang `Học phí và học bổng` hoặc `Cơ sở vật chất`.
   - Chốt nhãn chủ đề của `BM_022` và `BM_024` theo nguyên tắc Tác nhân khởi phát cảm xúc.
   - Quyết định số phận của câu thành ngữ `BM_030` ("đắt xắt ra miếng"): Thuộc `Học phí và học bổng` hay `Chất lượng đào tạo`.
2. **Phê chuẩn cơ chế chấp nhận đa nhãn (Multi-label Tolerance):**
   - Hội đồng cần phê duyệt xem trong bộ chấm điểm offline có cho phép một mẫu sở hữu danh sách nhãn chấp nhận được (Acceptable Labels List) hay bắt buộc mô hình phải trúng đúng một nhãn duy nhất.

### 9.3. Những điểm chưa thể kết luận chỉ từ nội dung văn bản (Inconclusive Points)
1. **Ý định thực tế của các bình luận ngắn (`BM_025` - "inbox mình"):** Không thể biết người viết muốn tư vấn tuyển sinh, mua đồ rao vặt hay thuê trọ nếu không có liên kết bài đăng gốc.
2. **Sắc thái cảm xúc của thán từ teencode (`BM_026` - "vcl =)))"):** Có thể là cảm thán hài hước tích cực, cũng có thể là chế giễu tiêu cực; phụ thuộc 100% vào ngữ cảnh thread thảo luận.
3. **Đối tượng thực tế của câu thành ngữ cô lập (`BM_030` - "đắt xắt ra miếng"):** Không thể khẳng định bình luận đang nói về học phí trường học hay sản phẩm thương mại khác nếu tách rời khỏi bài viết cha.

---

## 10. Tuyên Bố Giới Hạn và Cam Kết Tuân Thủ

> [!IMPORTANT]
> **TUYÊN BỐ GIỚI HẠN DỮ LIỆU & BẢO LƯU BẢN QUYỀN:**
> 1. Toàn bộ các định nghĩa và quy tắc trong tài liệu này được xây dựng trên cơ sở chuẩn hóa nội bộ kỹ thuật cho `services/social_ai_analyzer.py`.
> 2. Tài liệu này **KHÔNG TUYÊN BỐ** rằng bộ Ground Truth đã được hội đồng chuyên gia ngôn ngữ học hay cơ quan giáo dục chính thức thẩm định và phê duyệt.
> 3. Tuyệt đối **KHÔNG SỬA ĐỔI** bất kỳ tệp dữ liệu nào (`ground_truth.csv`, `eval_inputs.csv`, `test.csv`), không thay đổi mã nguồn dịch vụ/controller, và không gọi API bên ngoài trong quá trình ban hành tài liệu hướng dẫn này.
