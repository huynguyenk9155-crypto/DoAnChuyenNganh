# TÀI LIỆU KHẢO SÁT & ĐẶC TẢ THIẾT KẾ BENCHMARK ĐÁNH GIÁ AI
## DATASET: FPT COMMENTS SENTIMENT (BƯỚC 3)

---

## 1. Mục đích và Phạm vi tài liệu
Tài liệu này xác lập đặc tả kiến trúc kỹ thuật để xây dựng bộ benchmark độc lập cho việc đánh giá năng lực phân loại của AI Agent trên tập dữ liệu FPT Comments Sentiment.
**Nguyên tắc cốt lõi:**
- Khảo sát và thiết kế kiến trúc chuẩn mực trước khi chạy đánh giá thực tế.
- Tuyệt đối không tự ý suy diễn hoặc ánh xạ nhãn khi chưa có codebook chính thức từ đơn vị cung cấp dữ liệu.
- Đảm bảo an toàn 100%: Read-only trên dữ liệu gốc, không kết nối CSDL, không tiêu tốn token API.

---

## 2. Hiện trạng Dữ liệu và Khoảng trống Nhãn (Label Gap)

### 2.1. Số liệu tổng hợp từ các báo cáo trước đó
Căn cứ vào `test_data/fpt-comments-sentiment/validation_report.json` và `test_data/fpt-comments-sentiment/duplicate_analysis_report.json`:
- **Quy mô tập dữ liệu:** 1,092 dòng bình luận.
- **Dữ liệu duy nhất:** 1,017 chuỗi `Text` độc lập (75 dòng trùng lặp hoàn toàn, 62 nhóm trùng).
- **Tính nhất quán của dữ liệu trùng:** 100% các nhóm trùng lặp đều có nhãn Ground Truth đồng nhất tuyệt đối (0 nhóm mâu thuẫn).
- **Phân bố nhãn cảm xúc thô (Sentiment):**
  - Nhãn `0`: 693 bản ghi (63.46%) — Chiếm đa số tuyệt đối.
  - Nhãn `1`: 221 bản ghi (20.24%).
  - Nhãn `2`: 171 bản ghi (15.66%).
  - Nhãn `3`: 7 bản ghi (0.64%) — Nhóm thiểu số cực hiếm.
- **Phân bố nhãn chủ đề thô (Classification):**
  - Nhãn `3`: 468 bản ghi (42.86%) — Chiếm đa số.
  - Nhãn `2`: 353 bản ghi (32.33%) — Nhóm lớn thứ hai.
  - Nhãn `8`: 96 bản ghi (8.79%).
  - Nhãn `4`: 91 bản ghi (8.33%).
  - Nhãn `5`: 33 bản ghi (3.02%).
  - Nhãn `6`: 14 bản ghi (1.28%).
  - Nhãn `9`: 14 bản ghi (1.28%).
  - Nhãn `7`: 12 bản ghi (1.10%).
  - Nhãn `0`: 9 bản ghi (0.82%).
  - Nhãn `1`: 2 bản ghi (0.18%) — Cực hiếm.

### 2.2. So sánh Định dạng Đầu ra: AI Agent vs Dataset FPT

| Thuộc tính | Đầu ra của AI Agent (`social_ai_analyzer.py`) | Định dạng trong Dataset FPT | Khoảng cách Kỹ thuật |
| :--- | :--- | :--- | :--- |
| **Cảm xúc (Sentiment)** | Chuỗi 3 lớp: `Positive`, `Negative`, `Neutral` | 4 mã số nguyên: `0, 1, 2, 3` | Thiếu ánh xạ 4 số sang 3 chuỗi. Không rõ nhãn 3 là Mixed, Feedback hay nhãn khác. |
| **Chủ đề (Topic / Classification)** | Đúng 6 chủ đề giáo dục: `'Tuyển sinh'`, `'Học phí và học bổng'`, `'Chất lượng đào tạo'`, `'Cơ sở vật chất'`, `'Trải nghiệm sinh viên'`, `'Khác'` | 10 mã số nguyên: `0, 1, 2, 3, 4, 5, 6, 7, 8, 9` | Thiếu định nghĩa ngữ nghĩa cho 10 mã số. Không thể đối chiếu nếu không có bảng quy chiếu chuẩn. |

### 2.3. Tình trạng Codebook trong Repository
- **Kết quả rà soát toàn bộ repository:** KHÔNG tìm thấy bất kỳ tệp tài liệu, bảng tra cứu, hoặc chú giải nào định nghĩa ý nghĩa của các mã số `Sentiment` 0–3 và `Classification` 0–9.
- **Quyết định an toàn:** Ghi nhận rõ tình trạng **"Chưa xác minh được codebook"**. Tuyệt đối không tính điểm hoặc xếp hạng mô hình dựa trên các giả định gán nhãn tự phát.

---

## 3. Kiến trúc Thiết kế Benchmark Độc lập

```mermaid
flowchart TD
    RawCSV["Dataset Gốc: test.csv (1,092 dòng)"] --> Loader["Harness DataLoader (In-RAM)"]
    
    subgraph AirGap ["1. Tách biệt Dữ liệu (Air-Gapped Separation)"]
        Loader --> |Loại bỏ hoàn toàn nhãn| EvalInputs["eval_inputs.json (Chỉ có item_id & text)"]
        Loader --> |Khóa trong bộ nhớ kiểm chứng| GroundTruthRef["gt_reference.json (item_id, raw_sentiment, raw_classification)"]
    end
    
    subgraph DedupCtrl ["2. Kiểm soát Trùng lặp (Duplicate Control)"]
        EvalInputs --> SplitDedup["Tập A: 1,017 Unique Texts (Khuyến nghị chính)"]
        EvalInputs --> SplitFull["Tập B: 1,092 Full Texts (Đánh giá phân bố thực tế)"]
    end

    subgraph PredictEngine ["3. Tiến trình Dự đoán AI (Mock / Sandbox)"]
        SplitDedup --> AIModel["AI Agent Pipeline / Model Adapter"]
        AIModel --> Predictions["predictions.json (item_id, pred_sentiment, pred_topic)"]
    end

    subgraph EvalEngine ["4. Bộ Đánh giá & Đối chiếu (Evaluation Harness)"]
        Predictions --> MetricCalc["Engine Tính toán Chỉ số"]
        GroundTruthRef --> MetricCalc
        CodebookConfig["Codebook Config (Khi có tài liệu chính thức)"] -.-> MetricCalc
        MetricCalc --> MetricsResult["benchmark_report.json (Macro-F1, Balanced Acc, Confusion Matrix)"]
    end
```

---

## 4. Chi tiết 4 Thành phần Thiết kế Benchmark

### 4.1. Tách đầu vào văn bản khỏi Ground Truth (Air-gapped Input Separation)
- **Mục tiêu:** Đảm bảo tính khách quan tuyệt đối, ngăn chặn 100% hiện tượng rò rỉ dữ liệu (data leakage) vào prompt hoặc ngữ cảnh của mô hình.
- **Cơ chế:**
  1. Trích xuất `eval_inputs`: Mỗi bản ghi chỉ chứa duy nhất 2 trường:
     ```json
     {
       "item_id": "FPT_00001",
       "text": "Nội dung bình luận của sinh viên..."
     }
     ```
     Toàn bộ các khóa `Sentiment`, `Classification`, `label` đều bị loại bỏ và kiểm tra bằng assertion.
  2. Khóa `gt_reference`: Được lưu trong một đối tượng độc lập, chỉ được mở ra khi tiến hành đối soát ở bước cuối:
     ```json
     {
       "item_id": "FPT_00001",
       "raw_sentiment": 1,
       "raw_classification": 2
     }
     ```

### 4.2. Kiểm soát nội dung trùng lặp giữa các tập đánh giá
- **Thực trạng dữ liệu:** 62 nhóm nội dung lặp lại (chiếm 137 dòng, 75 dòng dư).
- **Rủi ro:** Các câu ngắn lặp lại nhiều lần (ví dụ: `"#prf193 em xin slot a"` lặp 4 lần, `"Tức sao bạn"` lặp 3 lần) sẽ làm sai lệch trọng số đánh giá nếu không kiểm soát.
- **Giải pháp thiết kế 2 tập đánh giá song song:**
  - **Tập Benchmark Chính (Deduplicated Benchmark - 1,017 mẫu):** Đánh giá trên tập duy nhất. Mỗi mẫu văn bản chỉ được chấm điểm đúng 1 lần. Phản ánh chính xác khả năng khái quát hóa ngôn ngữ của AI trên các câu khác nhau.
  - **Tập Benchmark Mở rộng (Full Distribution Benchmark - 1,092 mẫu):** Giữ nguyên phân bố thực tế nhưng áp dụng cơ chế `Group-Aware Splitting` (không bao giờ đưa cùng một nội dung vào cả prompt ví dụ few-shot và câu hỏi test).

### 4.3. Thiết lập Baseline và Chỉ số đánh giá cho Dữ liệu Mất Cân Bằng Cực Lớn
Vì dữ liệu có độ lệch rất cao (Sentiment 0 chiếm 63.46%, Classification 3 chiếm 42.86%), việc dùng độ chính xác tổng thể (Accuracy) là hoàn toàn vô nghĩa và gây hiểu lầm.

#### A. Các chỉ số bắt buộc sử dụng:
1. **Macro-averaged F1-Score (Macro F1):**
   $$\text{Macro F1} = \frac{1}{K} \sum_{k=1}^K F1_k$$
   Trọng số của nhãn thiểu số (như Sentiment 3 có 7 mẫu, Classification 1 có 2 mẫu) bình đẳng với nhãn đa số. Mô hình nếu bỏ qua nhãn hiếm sẽ bị phạt nặng.
2. **Balanced Accuracy:**
   $$\text{Balanced Accuracy} = \frac{1}{K} \sum_{k=1}^K \text{Recall}_k$$
   Đo lường trung bình tỷ lệ phát hiện đúng trên từng lớp, không bị ảnh hưởng bởi quy mô mẫu của lớp đa số.
3. **Per-Class Precision, Recall, F1:**
   Bảng chi tiết chỉ số của từng mã nhãn từ 0 đến 3 (Sentiment) và 0 đến 9 (Classification).
4. **Confusion Matrix (Ma trận nhầm lẫn):**
   Trực quan hóa xem mô hình có xu hướng đoán gộp các nhãn hiếm về nhãn đa số hay không.

#### B. Các Baseline tối thiểu cần so sánh:
1. **Majority Class Baseline:** Luôn dự đoán nhãn đa số (Sentiment: 0, Classification: 3). Mọi mô hình AI đạt chuẩn phải vượt trội rõ rệt so với baseline này về Macro F1.
2. **Stratified Random Baseline:** Dự đoán ngẫu nhiên theo đúng tỷ lệ phân bố thực tế của tập dữ liệu.
3. **Uniform Random Baseline:** Dự đoán ngẫu nhiên đều giữa các nhãn ($1/4$ cho Sentiment, $1/10$ cho Classification).

### 4.4. Cơ chế Lưu trữ Dự đoán và Đối chiếu Nhãn Chuẩn (Evaluation Harness)
- **Tệp lưu dự đoán trung gian (`predictions_{run_id}.json`):**
  Lưu lại toàn bộ phản hồi thô của mô hình để có thể tái thẩm định mà không cần gọi lại AI:
  ```json
  [
    {
      "item_id": "FPT_00001",
      "text": "=)))))) vcl ông vào nhóm zalo lớp chưa v",
      "predicted_sentiment": "Neutral",
      "predicted_sentiment_score": 0.0,
      "predicted_topic": "Khác",
      "latency_ms": 250,
      "timestamp": "2026-10-28T12:00:00"
    }
  ]
  ```
- **Cơ chế nạp Codebook độc lập (`CodebookConfig`):**
  Khi nhận được tài liệu codebook chính thức từ FPT, bảng ánh xạ sẽ được truyền vào Engine đánh giá qua tệp cấu hình JSON bên ngoài mà **không cần sửa đổi bất kỳ dòng mã nguồn nào của pipeline hay dataset**.

---

## 5. Kế hoạch Triển khai Tiếp theo khi có Codebook
1. Tiếp nhận tài liệu codebook chính thức cho Sentiment (0–3) và Classification (0–9).
2. Tạo tệp cấu hình `config/fpt_codebook.json`.
3. Viết script tính điểm benchmark đối chiếu `scripts/run_fpt_benchmark.py` dựa trên đúng kiến trúc đã thiết kế trong tài liệu này.
4. Chạy đánh giá trên Sandbox / Mock Environment và xuất bảng số liệu khoa học.
