# -*- coding: utf-8 -*-
"""
tests/test_compare_annotators.py
=================================
Bộ Unit Test kiểm thử toàn diện công cụ đối soát nhãn mù đôi (benchmark/compare_annotators.py).

Kiểm tra:
1. Hai tệp đầu vào còn trống nhãn (như trạng thái Giai đoạn 6.6) -> Báo NOT READY, không tính chỉ số giả.
2. Đồng thuận hoàn hảo (100% agreement, Cohen's Kappa = 1.0).
3. Bất đồng cảm xúc (SentimentOnly).
4. Bất đồng chủ đề (TopicOnly).
5. Bất đồng cả cảm xúc và chủ đề (Both).
6. Thiếu nhãn một phần (Partial data / Unlabeled samples).
7. Nhãn không hợp lệ (Invalid sentiment / topic).
8. ID thiếu / thừa giữa hai tệp (Mismatched IDs).
9. ID trùng lặp trong cùng tệp (Duplicate IDs).
10. Văn bản không khớp giữa hai tệp (Text mismatch).
11. Độ chính xác toán học của hàm tính Cohen's Kappa trên phân bố chuẩn.
12. Kiểm tra trực tiếp trên hai tệp blind review thực tế của Giai đoạn 6.6.

Tuân thủ an toàn:
- Không import main.py, không chạy Flask, không kết nối SQL Server, không gọi AI API.
"""

import sys
import os
import io
import unittest
from pathlib import Path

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

from benchmark.compare_annotators import (
    compare_annotators,
    calculate_cohen_kappa,
    interpret_cohen_kappa,
    STATUS_NOT_READY,
    STATUS_PARTIAL_DATA,
    STATUS_VALIDATION_ERROR,
    STATUS_READY,
    DISAGREEMENT_NONE,
    DISAGREEMENT_SENTIMENT_ONLY,
    DISAGREEMENT_TOPIC_ONLY,
    DISAGREEMENT_BOTH
)


class TestCompareAnnotators(unittest.TestCase):
    """Kiểm thử độ chính xác và tính an toàn của công cụ đối soát nhãn mù đôi."""

    def test_01_both_files_empty_returns_not_ready(self):
        """1. Kiểm tra khi cả hai tệp đều để trống các trường gán nhãn -> Phải báo NOT READY."""
        csv_a = (
            "item_id,text,annotator_sentiment,annotator_topic,needs_human_review,reviewer_notes\n"
            "BM_001,Test text 1,,,,\n"
            "BM_002,Test text 2,,,,\n"
        )
        csv_b = (
            "item_id,text,annotator_sentiment,annotator_topic,needs_human_review,reviewer_notes\n"
            "BM_001,Test text 1,,,,\n"
            "BM_002,Test text 2,,,,\n"
        )
        res = compare_annotators(io.StringIO(csv_a), io.StringIO(csv_b))
        self.assertEqual(res["status"], STATUS_NOT_READY)
        self.assertFalse(res["is_ready"])
        self.assertIsNone(res["metrics"])
        self.assertEqual(res["valid_evaluated_count"], 0)
        self.assertIn("trống", res["message"].lower())

    def test_02_perfect_agreement(self):
        """2. Kiểm tra khi hai người đánh giá đồng thuận 100% -> Cohen's Kappa = 1.0, 0 bất đồng."""
        csv_a = (
            "item_id,text,annotator_sentiment,annotator_topic,needs_human_review,reviewer_notes\n"
            "BM_001,Văn bản 1,Positive,Tuyển sinh,,\n"
            "BM_002,Văn bản 2,Negative,Cơ sở vật chất,,\n"
            "BM_003,Văn bản 3,Neutral,Khác,,\n"
        )
        csv_b = (
            "item_id,text,annotator_sentiment,annotator_topic,needs_human_review,reviewer_notes\n"
            "BM_001,Văn bản 1,Positive,Tuyển sinh,,\n"
            "BM_002,Văn bản 2,Negative,Cơ sở vật chất,,\n"
            "BM_003,Văn bản 3,Neutral,Khác,,\n"
        )
        res = compare_annotators(io.StringIO(csv_a), io.StringIO(csv_b))
        self.assertEqual(res["status"], STATUS_READY)
        self.assertTrue(res["is_ready"])

        metrics = res["metrics"]
        self.assertEqual(metrics["sentiment"]["matches"], 3)
        self.assertEqual(metrics["sentiment"]["cohen_kappa"], 1.0)
        self.assertEqual(metrics["topic"]["matches"], 3)
        self.assertEqual(metrics["topic"]["cohen_kappa"], 1.0)

        dis_counts = metrics["overall"]["disagreement_counts"]
        self.assertEqual(dis_counts[DISAGREEMENT_NONE], 3)
        self.assertEqual(dis_counts[DISAGREEMENT_SENTIMENT_ONLY], 0)
        self.assertEqual(dis_counts[DISAGREEMENT_TOPIC_ONLY], 0)
        self.assertEqual(dis_counts[DISAGREEMENT_BOTH], 0)

    def test_03_sentiment_only_disagreement(self):
        """3. Kiểm tra phát hiện bất đồng chỉ ở nhãn cảm xúc (SentimentOnly)."""
        csv_a = (
            "item_id,text,annotator_sentiment,annotator_topic,needs_human_review,reviewer_notes\n"
            "BM_001,Văn bản 1,Positive,Tuyển sinh,,\n"
            "BM_002,Văn bản 2,Negative,Cơ sở vật chất,,\n"
        )
        csv_b = (
            "item_id,text,annotator_sentiment,annotator_topic,needs_human_review,reviewer_notes\n"
            "BM_001,Văn bản 1,Neutral,Tuyển sinh,,\n"  # Khác sentiment
            "BM_002,Văn bản 2,Negative,Cơ sở vật chất,,\n"
        )
        res = compare_annotators(io.StringIO(csv_a), io.StringIO(csv_b))
        self.assertEqual(res["status"], STATUS_READY)

        dis_counts = res["metrics"]["overall"]["disagreement_counts"]
        self.assertEqual(dis_counts[DISAGREEMENT_NONE], 1)
        self.assertEqual(dis_counts[DISAGREEMENT_SENTIMENT_ONLY], 1)
        self.assertEqual(dis_counts[DISAGREEMENT_TOPIC_ONLY], 0)
        self.assertEqual(dis_counts[DISAGREEMENT_BOTH], 0)

        dis_items = res["items_summary"]["disagreements"]
        self.assertEqual(len(dis_items), 1)
        self.assertEqual(dis_items[0]["item_id"], "BM_001")
        self.assertEqual(dis_items[0]["disagreement"], DISAGREEMENT_SENTIMENT_ONLY)

    def test_04_topic_only_disagreement(self):
        """4. Kiểm tra phát hiện bất đồng chỉ ở nhãn chủ đề (TopicOnly)."""
        csv_a = (
            "item_id,text,annotator_sentiment,annotator_topic,needs_human_review,reviewer_notes\n"
            "BM_001,Văn bản 1,Positive,Tuyển sinh,,\n"
            "BM_002,Văn bản 2,Negative,Cơ sở vật chất,,\n"
        )
        csv_b = (
            "item_id,text,annotator_sentiment,annotator_topic,needs_human_review,reviewer_notes\n"
            "BM_001,Văn bản 1,Positive,Tuyển sinh,,\n"
            "BM_002,Văn bản 2,Negative,Học phí và học bổng,,\n"  # Khác topic
        )
        res = compare_annotators(io.StringIO(csv_a), io.StringIO(csv_b))
        self.assertEqual(res["status"], STATUS_READY)

        dis_counts = res["metrics"]["overall"]["disagreement_counts"]
        self.assertEqual(dis_counts[DISAGREEMENT_NONE], 1)
        self.assertEqual(dis_counts[DISAGREEMENT_TOPIC_ONLY], 1)
        self.assertEqual(dis_counts[DISAGREEMENT_SENTIMENT_ONLY], 0)
        self.assertEqual(dis_counts[DISAGREEMENT_BOTH], 0)

        dis_items = res["items_summary"]["disagreements"]
        self.assertEqual(len(dis_items), 1)
        self.assertEqual(dis_items[0]["item_id"], "BM_002")
        self.assertEqual(dis_items[0]["disagreement"], DISAGREEMENT_TOPIC_ONLY)

    def test_05_both_disagreement(self):
        """5. Kiểm tra phát hiện bất đồng cả cảm xúc và chủ đề (Both)."""
        csv_a = (
            "item_id,text,annotator_sentiment,annotator_topic,needs_human_review,reviewer_notes\n"
            "BM_001,Văn bản 1,Positive,Tuyển sinh,,\n"
        )
        csv_b = (
            "item_id,text,annotator_sentiment,annotator_topic,needs_human_review,reviewer_notes\n"
            "BM_001,Văn bản 1,Negative,Chất lượng đào tạo,,\n"
        )
        res = compare_annotators(io.StringIO(csv_a), io.StringIO(csv_b))
        self.assertEqual(res["status"], STATUS_READY)

        dis_counts = res["metrics"]["overall"]["disagreement_counts"]
        self.assertEqual(dis_counts[DISAGREEMENT_BOTH], 1)

    def test_06_missing_labels_returns_partial_data(self):
        """6. Kiểm tra phát hiện mẫu bị thiếu nhãn -> Báo PARTIAL DATA khi allow_partial=False."""
        csv_a = (
            "item_id,text,annotator_sentiment,annotator_topic,needs_human_review,reviewer_notes\n"
            "BM_001,Văn bản 1,Positive,Tuyển sinh,,\n"
            "BM_002,Văn bản 2,,,, \n"  # Thiếu nhãn
        )
        csv_b = (
            "item_id,text,annotator_sentiment,annotator_topic,needs_human_review,reviewer_notes\n"
            "BM_001,Văn bản 1,Positive,Tuyển sinh,,\n"
            "BM_002,Văn bản 2,Negative,Cơ sở vật chất,,\n"
        )
        res = compare_annotators(io.StringIO(csv_a), io.StringIO(csv_b), allow_partial=False)
        self.assertEqual(res["status"], STATUS_PARTIAL_DATA)
        self.assertFalse(res["is_ready"])
        self.assertIsNone(res["metrics"])
        self.assertIn("BM_002", res["unlabeled_items_a"])

        # Nếu bật allow_partial=True thì chỉ tính trên mẫu hợp lệ BM_001
        res_partial = compare_annotators(io.StringIO(csv_a), io.StringIO(csv_b), allow_partial=True)
        self.assertEqual(res_partial["status"], STATUS_READY)
        self.assertEqual(res_partial["valid_evaluated_count"], 1)

    def test_07_invalid_labels_detected(self):
        """7. Kiểm tra phát hiện nhãn không hợp lệ ngoài hệ nhãn quy chuẩn."""
        csv_a = (
            "item_id,text,annotator_sentiment,annotator_topic,needs_human_review,reviewer_notes\n"
            "BM_001,Văn bản 1,ExtremelyHappy,Tuyển sinh,,\n"  # Sai sentiment
        )
        csv_b = (
            "item_id,text,annotator_sentiment,annotator_topic,needs_human_review,reviewer_notes\n"
            "BM_001,Văn bản 1,Positive,ChuDeSaiTuyetDoi,,\n"   # Sai topic
        )
        res = compare_annotators(io.StringIO(csv_a), io.StringIO(csv_b), allow_partial=False)
        self.assertEqual(res["status"], STATUS_PARTIAL_DATA)
        self.assertFalse(res["is_ready"])
        self.assertEqual(len(res["invalid_sentiment_items"]), 1)
        self.assertEqual(len(res["invalid_topic_items"]), 1)

    def test_08_missing_or_extra_ids_detected(self):
        """8. Kiểm tra bắt lỗi khi danh sách item_id giữa hai người không khớp."""
        csv_a = (
            "item_id,text,annotator_sentiment,annotator_topic,needs_human_review,reviewer_notes\n"
            "BM_001,Văn bản 1,Positive,Tuyển sinh,,\n"
            "BM_002,Văn bản 2,Negative,Cơ sở vật chất,,\n"
        )
        csv_b = (
            "item_id,text,annotator_sentiment,annotator_topic,needs_human_review,reviewer_notes\n"
            "BM_001,Văn bản 1,Positive,Tuyển sinh,,\n"
            "BM_999,Văn bản 2,Negative,Cơ sở vật chất,,\n"  # Lệch ID
        )
        res = compare_annotators(io.StringIO(csv_a), io.StringIO(csv_b))
        self.assertEqual(res["status"], STATUS_VALIDATION_ERROR)
        self.assertFalse(res["is_ready"])
        self.assertTrue(any("không khớp" in e.lower() or "thiếu" in e.lower() for e in res["errors"]))

    def test_09_duplicate_ids_detected(self):
        """9. Kiểm tra bắt lỗi khi trong một tệp có item_id bị trùng lặp."""
        csv_a = (
            "item_id,text,annotator_sentiment,annotator_topic,needs_human_review,reviewer_notes\n"
            "BM_001,Văn bản 1,Positive,Tuyển sinh,,\n"
            "BM_001,Văn bản 1 bị trùng,Positive,Tuyển sinh,,\n"
        )
        csv_b = (
            "item_id,text,annotator_sentiment,annotator_topic,needs_human_review,reviewer_notes\n"
            "BM_001,Văn bản 1,Positive,Tuyển sinh,,\n"
        )
        res = compare_annotators(io.StringIO(csv_a), io.StringIO(csv_b))
        self.assertEqual(res["status"], STATUS_VALIDATION_ERROR)
        self.assertTrue(any("trùng lặp" in e.lower() for e in res["errors"]))

    def test_10_text_mismatch_detected(self):
        """10. Kiểm tra bắt lỗi khi cùng ID nhưng nội dung văn bản text bị lệch giữa hai bên."""
        csv_a = (
            "item_id,text,annotator_sentiment,annotator_topic,needs_human_review,reviewer_notes\n"
            "BM_001,Thủ tục xét tuyển rất nhanh gọn,Positive,Tuyển sinh,,\n"
        )
        csv_b = (
            "item_id,text,annotator_sentiment,annotator_topic,needs_human_review,reviewer_notes\n"
            "BM_001,Văn bản hoàn toàn khác biệt,Positive,Tuyển sinh,,\n"
        )
        res = compare_annotators(io.StringIO(csv_a), io.StringIO(csv_b))
        self.assertEqual(res["status"], STATUS_VALIDATION_ERROR)
        self.assertTrue(any("văn bản" in e.lower() for e in res["errors"]))

    def test_11_cohen_kappa_formula_accuracy(self):
        """11. Kiểm tra độ chính xác của công thức Cohen's Kappa trên tập vector đã tính tay."""
        # 10 mẫu: A có 6 Pos, 4 Neg; B có 4 Pos, 6 Neg. Trùng 3 Pos, 3 Neg (tổng trùng 6).
        # P_o = 6/10 = 0.6
        # P_e = (6*4 + 4*6) / 100 = 48/100 = 0.48
        # Kappa = (0.6 - 0.48) / (1 - 0.48) = 0.12 / 0.52 = 0.230769...
        labels_a = ["Pos", "Pos", "Pos", "Pos", "Pos", "Pos", "Neg", "Neg", "Neg", "Neg"]
        labels_b = ["Pos", "Pos", "Pos", "Neg", "Neg", "Neg", "Neg", "Neg", "Neg", "Pos"]
        res = calculate_cohen_kappa(labels_a, labels_b)

        self.assertEqual(res["n_samples"], 10)
        self.assertEqual(res["observed_agreement"], 0.6)
        self.assertEqual(res["expected_agreement"], 0.48)
        self.assertAlmostEqual(res["kappa"], 0.2308, places=4)
        self.assertEqual(res["interpretation"], "Fair (Đồng thuận tương đối thấp / Mức sơ bộ)")

    def test_12_actual_phase_6_6_files_are_not_ready(self):
        """12. Kiểm tra trực tiếp trên hai tệp blind review thực tế của Giai đoạn 6.6 -> Phải trả về NOT READY."""
        path_a = PROJECT_ROOT / "benchmark" / "ANNOTATOR_A_BLIND_REVIEW.csv"
        path_b = PROJECT_ROOT / "benchmark" / "ANNOTATOR_B_BLIND_REVIEW.csv"

        self.assertTrue(path_a.exists(), f"Không tìm thấy: {path_a}")
        self.assertTrue(path_b.exists(), f"Không tìm thấy: {path_b}")

        res = compare_annotators(path_a, path_b)
        self.assertEqual(res["status"], STATUS_NOT_READY, "Hai tệp hiện tại đang trống phải trả về STATUS_NOT_READY!")
        self.assertFalse(res["is_ready"])
        self.assertIsNone(res["metrics"], "Tuyệt đối không được tính số liệu kappa trên dữ liệu trống!")
        self.assertEqual(res["total_items"], 36)
        self.assertEqual(res["unlabeled_count_a"], 36)
        self.assertEqual(res["unlabeled_count_b"], 36)


if __name__ == "__main__":
    unittest.main(verbosity=2)
