# -*- coding: utf-8 -*-
"""
tests/test_internal_benchmark_suite.py
======================================
Bộ Unit Test kiểm thử tính hợp lệ và an toàn của bộ benchmark nội bộ:
1. Kiểm tra 1-1 khớp ID giữa eval_inputs.csv và ground_truth.csv.
2. Kiểm tra triệt tiêu 100% nhãn Ground Truth khỏi tệp eval_inputs.csv (chống data leakage).
3. Kiểm tra tính duy nhất của ID (không trùng lặp ID).
4. Kiểm tra toàn bộ nhãn tuân thủ đúng hệ nhãn chính thức của services/social_ai_analyzer.py.
5. Kiểm tra các trường hợp mơ hồ/thiếu ngữ cảnh được đánh dấu needs_human_review chuẩn xác.
6. Kiểm tra độ phủ 4 nhóm kịch bản: clear, ambiguous, insufficient_context, out_of_domain.

Tuân thủ an toàn:
- Không import main.py, không chạy Flask, không kết nối SQL Server, không gọi AI API.
"""

import sys
import os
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

# Import chỉ các hằng số hệ nhãn từ service (Read-Only)
from services.social_ai_analyzer import ALLOWED_SENTIMENTS, ALLOWED_TOPICS

BENCHMARK_DIR = PROJECT_ROOT / "benchmark"
INPUTS_FILE = BENCHMARK_DIR / "eval_inputs.csv"
GROUND_TRUTH_FILE = BENCHMARK_DIR / "ground_truth.csv"


class TestInternalBenchmarkSuite(unittest.TestCase):
    """Kiểm thử tính toàn vẹn của bộ benchmark nội bộ."""

    @classmethod
    def setUpClass(cls):
        """Nạp dữ liệu từ 2 tệp CSV benchmark."""
        if not INPUTS_FILE.exists():
            raise FileNotFoundError(f"Không tìm thấy file: {INPUTS_FILE}")
        if not GROUND_TRUTH_FILE.exists():
            raise FileNotFoundError(f"Không tìm thấy file: {GROUND_TRUTH_FILE}")

        cls.df_inputs = pd.read_csv(INPUTS_FILE, encoding="utf-8")
        cls.df_gt = pd.read_csv(GROUND_TRUTH_FILE, encoding="utf-8")

    def test_01_files_exist_and_non_empty(self):
        """1. Xác nhận 2 file benchmark tồn tại, đọc được và có dữ liệu."""
        self.assertGreater(len(self.df_inputs), 0)
        self.assertGreater(len(self.df_gt), 0)
        self.assertEqual(len(self.df_inputs), len(self.df_gt))

    def test_02_id_perfect_alignment(self):
        """2. Xác nhận khớp 1-1 về danh sách ID và thứ tự giữa 2 tệp."""
        input_ids = list(self.df_inputs["item_id"])
        gt_ids = list(self.df_gt["item_id"])

        self.assertEqual(input_ids, gt_ids, "Danh sách item_id giữa eval_inputs và ground_truth phải khớp 100% theo thứ tự!")

    def test_03_no_ground_truth_in_inputs(self):
        """3. Xác nhận tệp eval_inputs.csv TUYỆT ĐỐI KHÔNG chứa nhãn Ground Truth (chống Data Leakage)."""
        input_columns = set(self.df_inputs.columns)

        # eval_inputs chỉ được có đúng 2 cột
        self.assertEqual(input_columns, {"item_id", "text"}, "eval_inputs.csv chỉ được phép chứa duy nhất 2 cột: item_id và text!")

        forbidden_keywords = [
            "sentiment", "topic", "label", "classification",
            "ground_truth", "expected", "review", "category"
        ]
        for col in input_columns:
            for kw in forbidden_keywords:
                self.assertNotIn(kw, col.lower(), f"Phát hiện cột mang thông tin nhãn: '{col}' trong eval_inputs.csv!")

    def test_04_no_duplicate_ids(self):
        """4. Xác nhận không có ID nào bị trùng lặp trong cả 2 tệp."""
        self.assertEqual(
            self.df_inputs["item_id"].nunique(),
            len(self.df_inputs),
            "Phát hiện item_id bị trùng trong eval_inputs.csv!"
        )
        self.assertEqual(
            self.df_gt["item_id"].nunique(),
            len(self.df_gt),
            "Phát hiện item_id bị trùng trong ground_truth.csv!"
        )

    def test_05_valid_system_labels(self):
        """5. Xác nhận toàn bộ nhãn trong ground_truth.csv tuân thủ đúng hệ nhãn của services/social_ai_analyzer.py."""
        # Kiểm tra nhãn Sentiment
        actual_sentiments = set(self.df_gt["expected_sentiment"].unique())
        invalid_sentiments = actual_sentiments - ALLOWED_SENTIMENTS
        self.assertEqual(
            len(invalid_sentiments), 0,
            f"Phát hiện nhãn cảm xúc không hợp lệ: {invalid_sentiments}. Cho phép: {ALLOWED_SENTIMENTS}"
        )

        # Kiểm tra nhãn Topic
        actual_topics = set(self.df_gt["expected_topic"].unique())
        invalid_topics = actual_topics - ALLOWED_TOPICS
        self.assertEqual(
            len(invalid_topics), 0,
            f"Phát hiện nhãn chủ đề không hợp lệ: {invalid_topics}. Cho phép: {ALLOWED_TOPICS}"
        )

    def test_06_human_review_cases_identified(self):
        """6. Xác nhận các trường hợp mơ hồ và thiếu ngữ cảnh được đánh dấu needs_human_review = True."""
        # Chuyển đổi an toàn sang boolean (xử lý cả dạng str 'True'/'False')
        review_series = self.df_gt["needs_human_review"].astype(str).str.lower().isin(["true", "1"])

        # Các kịch bản mơ hồ và thiếu ngữ cảnh bắt buộc phải cần người duyệt
        ambiguous_rows = self.df_gt[self.df_gt["scenario_category"] == "ambiguous"]
        for _, row in ambiguous_rows.iterrows():
            is_review = str(row["needs_human_review"]).strip().lower() in ["true", "1"]
            self.assertTrue(
                is_review,
                f"Bản ghi mơ hồ #{row['item_id']} bắt buộc phải có needs_human_review = True!"
            )
            self.assertTrue(
                pd.notna(row["notes"]) and str(row["notes"]).strip() != "",
                f"Bản ghi #{row['item_id']} cần có ghi chú (notes) giải thích lý do cần duyệt!"
            )

        insufficient_rows = self.df_gt[self.df_gt["scenario_category"] == "insufficient_context"]
        for _, row in insufficient_rows.iterrows():
            is_review = str(row["needs_human_review"]).strip().lower() in ["true", "1"]
            self.assertTrue(
                is_review,
                f"Bản ghi thiếu ngữ cảnh #{row['item_id']} bắt buộc phải có needs_human_review = True!"
            )
            self.assertTrue(
                pd.notna(row["notes"]) and str(row["notes"]).strip() != "",
                f"Bản ghi #{row['item_id']} cần có ghi chú (notes) giải thích lý do cần duyệt!"
            )

        # Các kịch bản rõ ràng (clear) và ngoài phạm vi (out_of_domain) không cần người duyệt
        clear_rows = self.df_gt[self.df_gt["scenario_category"] == "clear"]
        for _, row in clear_rows.iterrows():
            is_review = str(row["needs_human_review"]).strip().lower() in ["true", "1"]
            self.assertFalse(
                is_review,
                f"Bản ghi rõ ràng #{row['item_id']} không được gắn needs_human_review = True!"
            )

    def test_07_scenario_category_coverage(self):
        """7. Xác nhận dữ liệu bao phủ đầy đủ 4 nhóm kịch bản kiểm thử."""
        expected_categories = {"clear", "ambiguous", "insufficient_context", "out_of_domain"}
        actual_categories = set(self.df_gt["scenario_category"].unique())

        self.assertEqual(
            expected_categories, actual_categories,
            f"Các kịch bản hiện có {actual_categories} chưa đủ 4 nhóm {expected_categories}"
        )

    def test_08_no_empty_texts(self):
        """8. Xác nhận toàn bộ nội dung văn bản trong eval_inputs.csv là chuỗi hợp lệ, không rỗng."""
        null_texts = self.df_inputs["text"].isna().sum()
        self.assertEqual(null_texts, 0, "Không được có giá trị null ở cột text!")

        empty_texts = (self.df_inputs["text"].astype(str).str.strip() == "").sum()
        self.assertEqual(empty_texts, 0, "Không được có chuỗi rỗng ở cột text!")


class TestExtendedContextualBenchmarkSuite(unittest.TestCase):
    """Kiểm thử tính toàn vẹn của bộ benchmark mở rộng 72 mẫu kèm ngữ cảnh bài viết."""

    @classmethod
    def setUpClass(cls):
        cls.inputs_file = BENCHMARK_DIR / "extended_contextual_eval_inputs.csv"
        cls.gt_file = BENCHMARK_DIR / "extended_contextual_ground_truth.csv"
        cls.df_in = pd.read_csv(cls.inputs_file, encoding="utf-8")
        cls.df_gt = pd.read_csv(cls.gt_file, encoding="utf-8")

    def test_01_alignment_and_size(self):
        self.assertEqual(len(self.df_in), 72)
        self.assertEqual(len(self.df_gt), 72)
        self.assertEqual(list(self.df_in["item_id"]), list(self.df_gt["item_id"]))
        self.assertEqual(self.df_in["item_id"].nunique(), 72)

    def test_02_no_data_leakage_in_inputs(self):
        self.assertEqual(set(self.df_in.columns), {"item_id", "post_context", "text"})
        self.assertEqual(self.df_in["post_context"].isna().sum(), 0)
        self.assertEqual(self.df_in["text"].isna().sum(), 0)

    def test_03_perfect_stratified_balance(self):
        self.assertEqual(set(self.df_gt["expected_sentiment"].unique()), ALLOWED_SENTIMENTS)
        self.assertEqual(set(self.df_gt["expected_topic"].unique()), ALLOWED_TOPICS)
        # 24 mẫu mỗi cảm xúc, 12 mẫu mỗi chủ đề
        for s in ALLOWED_SENTIMENTS:
            self.assertEqual((self.df_gt["expected_sentiment"] == s).sum(), 24)
        for t in ALLOWED_TOPICS:
            self.assertEqual((self.df_gt["expected_topic"] == t).sum(), 12)
        # 36 mẫu phụ thuộc ngữ cảnh bài viết
        ctx_count = self.df_gt["context_dependent"].astype(str).str.lower().isin(["true", "1"]).sum()
        self.assertEqual(ctx_count, 36)

    def test_04_post_context_grounding_in_analyzer(self):
        from services.social_ai_analyzer import SocialAIAnalyzer

        item_noctx = {"id": "C_1", "db_id": 1, "type": "comment", "text": "Lại tăng nữa sao chịu nổi trời ơi, giá chát quá!"}
        item_withctx = {
            **item_noctx,
            "post_context": "Thông báo điều chỉnh mức thu học phí áp dụng từ năm học 2026-2027",
        }
        _, res_noctx = SocialAIAnalyzer._fallback_nlp_batch([item_noctx])
        _, res_withctx = SocialAIAnalyzer._fallback_nlp_batch([item_withctx])

        self.assertEqual(res_withctx[0]["topic"], "Học phí và học bổng")
        self.assertNotEqual(res_noctx[0]["topic"], "Học phí và học bổng")

        prompt = SocialAIAnalyzer.build_batch_prompt([item_withctx])
        self.assertIn("post_context", prompt)
        self.assertIn("điều chỉnh mức thu học phí", prompt)


if __name__ == "__main__":
    unittest.main(verbosity=2)
