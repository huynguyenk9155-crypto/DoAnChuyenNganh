# -*- coding: utf-8 -*-
"""
tests/test_benchmark_evaluator.py
=================================
Bộ Unit Test kiểm thử toàn diện module chấm điểm benchmark offline (evaluate_predictions.py).

Kiểm tra:
1. Dự đoán đúng hoàn hảo (Perfect Match).
2. Dự đoán sai lệch (Imperfect Predictions / Confusion Matrix có phần tử lệch đường chéo).
3. Thiếu ID dự đoán (Missing IDs).
4. Dư thừa ID không xác định (Extraneous / Extra IDs).
5. Nhãn dự đoán không hợp lệ (Invalid Sentiment / Topic).
6. Không đủ dữ liệu để tính điểm (0 mẫu được chấm, không lỗi ZeroDivisionError).
7. Lớp có Support = 0 (xử lý chia cho 0 an toàn).
8. Cờ include_review_needed.
9. Tuyên bố từ chối trách nhiệm (Disclaimer) hiển thị trong báo cáo JSON.
10. Tính toàn vẹn của Ma trận nhầm lẫn (tổng hàng = support, tổng ma trận = tổng mẫu).

Tuân thủ an toàn:
- Không kết nối SQL Server, không import main.py, không chạy Flask, không gọi AI API.
"""

import sys
import os
import io
import json
import tempfile
import unittest
from pathlib import Path
import pandas as pd

# Thiết lập encoding UTF-8
if hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
if hasattr(sys.stderr, 'reconfigure'):
    try:
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from benchmark.evaluate_predictions import (
    evaluate_benchmark,
    load_predictions,
    load_ground_truth,
    export_report_json,
    DISCLAIMER_TEXT,
    BenchmarkScoringReport
)
from services.social_ai_analyzer import ALLOWED_SENTIMENTS, ALLOWED_TOPICS


class TestBenchmarkEvaluator(unittest.TestCase):
    """Kiểm thử độ chính xác và tính bền bỉ của bộ chấm điểm benchmark."""

    @classmethod
    def setUpClass(cls):
        """Khởi tạo Ground Truth mẫu nhỏ in-memory phục vụ kiểm thử nhanh."""
        cls.gt_csv = """item_id,expected_sentiment,expected_topic,needs_human_review,scenario_category,notes
BM_01,Positive,Tuyển sinh,False,clear,Khen tuyển sinh
BM_02,Negative,Học phí và học bổng,False,clear,Chê học phí
BM_03,Neutral,Chất lượng đào tạo,False,clear,Hỏi môn học
BM_04,Positive,Cơ sở vật chất,False,clear,Khen thư viện
BM_05,Negative,Trải nghiệm sinh viên,False,clear,Chê đoàn hội
BM_06,Neutral,Khác,False,clear,Hỏi giờ làm việc
BM_07,Negative,Cơ sở vật chất,True,ambiguous,Mơ hồ quạt trần
BM_08,Neutral,Khác,True,insufficient_context,Quá ngắn
"""
        cls.df_gt = pd.read_csv(io.StringIO(cls.gt_csv))

    # ══════════════════════════════════════════════════════════════════════════
    # 1. TRƯỜNG HỢP DỰ ĐOÁN ĐÚNG HOÀN HẢO (PERFECT PREDICTIONS)
    # ══════════════════════════════════════════════════════════════════════════

    def test_01_perfect_predictions(self):
        """1. Kiểm tra dự đoán đúng 100% trên các mẫu không cần người duyệt."""
        predictions = [
            {"item_id": "BM_01", "predicted_sentiment": "Positive", "predicted_topic": "Tuyển sinh"},
            {"item_id": "BM_02", "predicted_sentiment": "Negative", "predicted_topic": "Học phí và học bổng"},
            {"item_id": "BM_03", "predicted_sentiment": "Neutral", "predicted_topic": "Chất lượng đào tạo"},
            {"item_id": "BM_04", "predicted_sentiment": "Positive", "predicted_topic": "Cơ sở vật chất"},
            {"item_id": "BM_05", "predicted_sentiment": "Negative", "predicted_topic": "Trải nghiệm sinh viên"},
            {"item_id": "BM_06", "predicted_sentiment": "Neutral", "predicted_topic": "Khác"},
            {"item_id": "BM_07", "predicted_sentiment": "Negative", "predicted_topic": "Cơ sở vật chất"},
            {"item_id": "BM_08", "predicted_sentiment": "Neutral", "predicted_topic": "Khác"},
        ]

        report = evaluate_benchmark(self.df_gt, predictions)

        # 8 mẫu GT, nhưng 2 mẫu cần người duyệt bị loại -> chỉ chấm 6 mẫu
        self.assertEqual(report.total_gt_items, 8)
        self.assertEqual(report.scored_items_count, 6)
        self.assertEqual(report.excluded_items_count, 2)
        self.assertEqual(report.excluded_human_review_count, 2)

        # Cả 6 mẫu đều đúng 100%
        self.assertEqual(report.sentiment_evaluation.overall_accuracy, 1.0)
        self.assertEqual(report.sentiment_evaluation.macro_f1, 1.0)
        self.assertEqual(report.topic_evaluation.overall_accuracy, 1.0)
        self.assertEqual(report.topic_evaluation.macro_f1, 1.0)

    # ══════════════════════════════════════════════════════════════════════════
    # 2. TRƯỜNG HỢP DỰ ĐOÁN SAI LỆCH (IMPERFECT PREDICTIONS)
    # ══════════════════════════════════════════════════════════════════════════

    def test_02_imperfect_predictions(self):
        """2. Kiểm tra dự đoán sai lệch một số lớp và ma trận nhầm lẫn ghi nhận đúng."""
        predictions = [
            {"item_id": "BM_01", "predicted_sentiment": "Negative", "predicted_topic": "Khác"},       # Sai cả 2
            {"item_id": "BM_02", "predicted_sentiment": "Negative", "predicted_topic": "Học phí và học bổng"}, # Đúng cả 2
            {"item_id": "BM_03", "predicted_sentiment": "Neutral", "predicted_topic": "Chất lượng đào tạo"},   # Đúng cả 2
            {"item_id": "BM_04", "predicted_sentiment": "Positive", "predicted_topic": "Cơ sở vật chất"},    # Đúng cả 2
            {"item_id": "BM_05", "predicted_sentiment": "Positive", "predicted_topic": "Trải nghiệm sinh viên"}, # Sai Sentiment (Positive thay vì Negative)
            {"item_id": "BM_06", "predicted_sentiment": "Neutral", "predicted_topic": "Khác"},       # Đúng cả 2
        ]

        report = evaluate_benchmark(self.df_gt, predictions)

        self.assertEqual(report.scored_items_count, 6)

        # Sentiment: Đúng 4/6 (BM_02, BM_03, BM_04, BM_06) -> Accuracy ~ 0.6667
        self.assertEqual(report.sentiment_evaluation.correct_predictions_count, 4)
        self.assertAlmostEqual(report.sentiment_evaluation.overall_accuracy, 0.6667, places=3)
        self.assertLess(report.sentiment_evaluation.macro_f1, 1.0)

        # Topic: Đúng 5/6 (chỉ BM_01 sai: Khác thay vì Tuyển sinh) -> Accuracy ~ 0.8333
        self.assertEqual(report.topic_evaluation.correct_predictions_count, 5)
        self.assertAlmostEqual(report.topic_evaluation.overall_accuracy, 0.8333, places=3)

        # Kiểm tra ma trận nhầm lẫn của Topic tại hàng 'Tuyển sinh' và cột 'Khác' có giá trị 1
        cm_topic = report.topic_evaluation.confusion_matrix
        self.assertEqual(cm_topic["Tuyển sinh"]["Khác"], 1)

    # ══════════════════════════════════════════════════════════════════════════
    # 3. TRƯỜNG HỢP THIẾU ID DỰ ĐOÁN (MISSING IDS)
    # ══════════════════════════════════════════════════════════════════════════

    def test_03_missing_prediction_ids(self):
        """3. Kiểm tra phát hiện và phân loại các ID bị thiếu trong tệp dự đoán."""
        # Chỉ dự đoán cho BM_01 và BM_02, thiếu BM_03 đến BM_06
        predictions = [
            {"item_id": "BM_01", "predicted_sentiment": "Positive", "predicted_topic": "Tuyển sinh"},
            {"item_id": "BM_02", "predicted_sentiment": "Negative", "predicted_topic": "Học phí và học bổng"}
        ]

        report = evaluate_benchmark(self.df_gt, predictions)

        # Chấm được 2 mẫu, thiếu 4 mẫu (BM_03, BM_04, BM_05, BM_06)
        self.assertEqual(report.scored_items_count, 2)
        self.assertEqual(report.missing_prediction_count, 4)
        self.assertIn("BM_03", report.missing_item_ids)
        self.assertIn("BM_06", report.missing_item_ids)

    # ══════════════════════════════════════════════════════════════════════════
    # 4. TRƯỜNG HỢP DƯ THỪA ID KHÔNG XÁC ĐỊNH (EXTRA IDS)
    # ══════════════════════════════════════════════════════════════════════════

    def test_04_extra_prediction_ids(self):
        """4. Kiểm tra phát hiện các ID lạ không có trong Ground Truth."""
        predictions = [
            {"item_id": "BM_01", "predicted_sentiment": "Positive", "predicted_topic": "Tuyển sinh"},
            {"item_id": "EXTRA_ID_999", "predicted_sentiment": "Neutral", "predicted_topic": "Khác"},
            {"item_id": "UNKNOWN_ID_888", "predicted_sentiment": "Positive", "predicted_topic": "Tuyển sinh"}
        ]

        report = evaluate_benchmark(self.df_gt, predictions)

        self.assertEqual(len(report.extra_item_ids), 2)
        self.assertIn("EXTRA_ID_999", report.extra_item_ids)
        self.assertIn("UNKNOWN_ID_888", report.extra_item_ids)

    # ══════════════════════════════════════════════════════════════════════════
    # 5. TRƯỜNG HỢP NHÃN DỰ ĐOÁN KHÔNG HỢP LỆ (INVALID LABELS)
    # ══════════════════════════════════════════════════════════════════════════

    def test_05_invalid_prediction_labels(self):
        """5. Kiểm tra phát hiện và loại bỏ các bản ghi có nhãn dự đoán sai danh mục cho phép."""
        predictions = [
            # BM_01: nhãn sentiment sai ("Rất tích cực" không nằm trong ALLOWED_SENTIMENTS)
            {"item_id": "BM_01", "predicted_sentiment": "Rất tích cực", "predicted_topic": "Tuyển sinh"},
            # BM_02: nhãn topic sai ("Bóng đá" không nằm trong ALLOWED_TOPICS)
            {"item_id": "BM_02", "predicted_sentiment": "Negative", "predicted_topic": "Bóng đá"},
            # BM_03: hợp lệ
            {"item_id": "BM_03", "predicted_sentiment": "Neutral", "predicted_topic": "Chất lượng đào tạo"}
        ]

        report = evaluate_benchmark(self.df_gt, predictions)

        # BM_01 và BM_02 bị loại do nhãn không hợp lệ, chỉ có BM_03 được chấm
        self.assertEqual(report.invalid_sentiment_pred_count, 1)
        self.assertEqual(report.invalid_topic_pred_count, 1)
        self.assertEqual(report.scored_items_count, 1)
        self.assertEqual(len(report.invalid_prediction_records), 2)

    # ══════════════════════════════════════════════════════════════════════════
    # 6. TRƯỜNG HỢP KHÔNG ĐỦ DỮ LIỆU ĐỂ TÍNH ĐIỂM (0 MẪU ĐƯỢC CHẤM)
    # ══════════════════════════════════════════════════════════════════════════

    def test_06_insufficient_data_zero_scored(self):
        """6. Kiểm tra xử lý an toàn khi 0 mẫu được chấm (không phát sinh lỗi ZeroDivisionError)."""
        # File dự đoán rỗng
        predictions_empty = []
        report = evaluate_benchmark(self.df_gt, predictions_empty)

        self.assertEqual(report.scored_items_count, 0)
        self.assertEqual(report.sentiment_evaluation.total_evaluated_samples, 0)
        self.assertEqual(report.sentiment_evaluation.overall_accuracy, 0.0)
        self.assertEqual(report.sentiment_evaluation.macro_f1, 0.0)

    # ══════════════════════════════════════════════════════════════════════════
    # 7. TRƯỜNG HỢP LỚP CÓ SUPPORT = 0 (TÍNH TOÁN AN TOÀN)
    # ══════════════════════════════════════════════════════════════════════════

    def test_07_class_with_zero_support(self):
        """7. Kiểm tra tính chỉ số an toàn khi một lớp hoàn toàn không có mẫu thực tế trong tập test."""
        # Chỉ có mẫu thuộc 'Tuyển sinh', không có mẫu 'Cơ sở vật chất'
        single_class_gt = pd.DataFrame([
            {"item_id": "T_1", "expected_sentiment": "Positive", "expected_topic": "Tuyển sinh", "needs_human_review": False},
            {"item_id": "T_2", "expected_sentiment": "Positive", "expected_topic": "Tuyển sinh", "needs_human_review": False}
        ])
        predictions = [
            {"item_id": "T_1", "predicted_sentiment": "Positive", "predicted_topic": "Tuyển sinh"},
            {"item_id": "T_2", "predicted_sentiment": "Positive", "predicted_topic": "Tuyển sinh"}
        ]

        report = evaluate_benchmark(single_class_gt, predictions)

        # Lớp 'Cơ sở vật chất' có support = 0 -> precision, recall, f1 phải là 0.0 an toàn
        cm_facility = report.topic_evaluation.per_class_metrics["Cơ sở vật chất"]
        self.assertEqual(cm_facility.support, 0)
        self.assertEqual(cm_facility.precision, 0.0)
        self.assertEqual(cm_facility.recall, 0.0)
        self.assertEqual(cm_facility.f1, 0.0)

    # ══════════════════════════════════════════════════════════════════════════
    # 8. CỜ INCLUDE_REVIEW_NEEDED ĐƯỢC BẬT
    # ══════════════════════════════════════════════════════════════════════════

    def test_08_include_review_needed_flag(self):
        """8. Kiểm tra khi bật cờ include_review_needed=True, các mẫu mơ hồ vẫn được đưa vào chấm điểm."""
        predictions = [
            {"item_id": f"BM_0{i}", "predicted_sentiment": "Neutral", "predicted_topic": "Khác"}
            for i in range(1, 9)
        ]

        report = evaluate_benchmark(self.df_gt, predictions, include_review_needed=True)

        # Toàn bộ 8 mẫu đều được chấm
        self.assertEqual(report.scored_items_count, 8)
        self.assertEqual(report.excluded_human_review_count, 0)

    # ══════════════════════════════════════════════════════════════════════════
    # 9. TUYÊN BỐ DISCLAIMER VÀ XUẤT JSON
    # ══════════════════════════════════════════════════════════════════════════

    def test_09_disclaimer_and_json_export(self):
        """9. Xác nhận báo cáo JSON bắt buộc chứa câu cảnh báo (Disclaimer) mô phỏng."""
        predictions = [
            {"item_id": "BM_01", "predicted_sentiment": "Positive", "predicted_topic": "Tuyển sinh"}
        ]
        report = evaluate_benchmark(self.df_gt, predictions)
        data_dict = report.to_dict()

        self.assertIn("disclaimer", data_dict)
        self.assertEqual(data_dict["disclaimer"], DISCLAIMER_TEXT)

        with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as tmp:
            tmp_path = Path(tmp.name)
        try:
            export_report_json(report, tmp_path)
            with open(tmp_path, "r", encoding="utf-8") as f:
                saved_json = json.load(f)
            self.assertIn("disclaimer", saved_json)
            self.assertEqual(saved_json["summary"]["scored_items_count"], 1)
        finally:
            if tmp_path.exists():
                os.remove(tmp_path)

    # ══════════════════════════════════════════════════════════════════════════
    # 10. TÍNH TOÀN VẸN CỦA MA TRẬN NHẦM LẪN (CONFUSION MATRIX INTEGRITY)
    # ══════════════════════════════════════════════════════════════════════════

    def test_10_confusion_matrix_row_sum_equals_support(self):
        """10. Xác nhận tổng số phần tử trên mỗi hàng của ma trận nhầm lẫn bằng đúng Support của lớp đó."""
        predictions = [
            {"item_id": "BM_01", "predicted_sentiment": "Positive", "predicted_topic": "Tuyển sinh"},
            {"item_id": "BM_02", "predicted_sentiment": "Positive", "predicted_topic": "Tuyển sinh"},  # dự đoán nhầm
            {"item_id": "BM_03", "predicted_sentiment": "Negative", "predicted_topic": "Khác"},        # dự đoán nhầm
            {"item_id": "BM_04", "predicted_sentiment": "Positive", "predicted_topic": "Cơ sở vật chất"},
            {"item_id": "BM_05", "predicted_sentiment": "Negative", "predicted_topic": "Trải nghiệm sinh viên"},
            {"item_id": "BM_06", "predicted_sentiment": "Neutral", "predicted_topic": "Khác"}
        ]

        report = evaluate_benchmark(self.df_gt, predictions)
        s_eval = report.sentiment_evaluation

        total_matrix_sum = 0
        for c_actual, row_dict in s_eval.confusion_matrix.items():
            row_sum = sum(row_dict.values())
            expected_support = s_eval.per_class_metrics[c_actual].support
            self.assertEqual(row_sum, expected_support, f"Tổng hàng {c_actual} phải bằng Support ({expected_support})")
            total_matrix_sum += row_sum

        self.assertEqual(total_matrix_sum, s_eval.total_evaluated_samples)


if __name__ == "__main__":
    unittest.main(verbosity=2)
