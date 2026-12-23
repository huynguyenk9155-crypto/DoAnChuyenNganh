# -*- coding: utf-8 -*-
"""
tests/test_fpt_dataset_validation.py
====================================
Bộ Unit Test độc lập kiểm tra và thẩm định dataset FPT Comments Sentiment.
Tuân thủ nghiêm ngặt các nguyên tắc an toàn:
1. 100% In-Memory / Dữ liệu mẫu nhỏ tự sinh trong thư mục tạm (tempfile).
2. Không import main.py, không khởi động Flask, không gọi CSDL SQL Server (0% DB mutation).
3. Không gọi bất kỳ AI API bên ngoài nào (0 token tiêu thụ).
4. Kiểm tra đầy đủ: CSV hợp lệ, thiếu cột, dữ liệu rỗng, nhãn không hợp lệ,
   file không tồn tại, khử trùng lặp và tính cô lập của Ground Truth.
"""

import sys
import io
import os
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

# Thêm đường dẫn gốc của project vào sys.path để import scripts
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.verify_fpt_dataset import (
    load_and_validate_fpt_csv,
    extract_unlabeled_inputs,
    extract_ground_truth,
    REQUIRED_COLUMNS,
    VALID_SENTIMENT_VALUES,
    VALID_CLASSIFICATION_VALUES,
    FPTDatasetValidationResult
)


class TestFPTDatasetValidation(unittest.TestCase):
    """Bộ kiểm thử unit test cho logic thẩm định và tách nhãn dataset FPT."""

    def setUp(self):
        """Khởi tạo thư mục tạm cô lập cho mỗi bài test."""
        self.temp_dir = tempfile.TemporaryDirectory()
        self.temp_path = Path(self.temp_dir.name)

    def tearDown(self):
        """Dọn dẹp thư mục tạm sau khi test xong."""
        self.temp_dir.cleanup()

    def _create_temp_csv(self, filename: str, content: str) -> Path:
        """Hàm trợ giúp tạo tệp CSV mẫu nhỏ trong thư mục tạm."""
        file_path = self.temp_path / filename
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(content.strip())
        return file_path

    # ══════════════════════════════════════════════════════════════════════════
    # NHÓM 1: KIỂM THỬ TRƯỜNG HỢP CSV HỢP LỆ & PHÂN BỐ NHÃN
    # ══════════════════════════════════════════════════════════════════════════

    def test_01_valid_small_csv(self):
        """1. Kiểm tra CSV hợp lệ với dữ liệu mẫu nhỏ gồm đầy đủ 4 nhãn sentiment và 4 nhãn topic."""
        sample_csv = """Text,Sentiment,Classification
"Trường đào tạo rất tốt, giảng viên nhiệt tình",2,2
"Học phí kỳ này tăng cao quá, không đủ điều kiện",0,1
"Cho mình hỏi thủ tục nộp hồ sơ xét tuyển học bạ",1,0
"Môi trường học tập bình thường",1,4
"""
        csv_file = self._create_temp_csv("valid_sample.csv", sample_csv)
        df, result = load_and_validate_fpt_csv(csv_file)

        self.assertTrue(result.is_valid)
        self.assertEqual(result.total_records, 4)
        self.assertEqual(result.valid_records, 4)
        self.assertEqual(result.empty_text_records, 0)
        self.assertEqual(result.duplicate_records, 0)
        self.assertEqual(result.invalid_sentiment_records, 0)
        self.assertEqual(result.invalid_classification_records, 0)

        # Kiểm tra phân bố nhãn Sentiment
        self.assertEqual(result.sentiment_distribution.get(0), 1)
        self.assertEqual(result.sentiment_distribution.get(1), 2)
        self.assertEqual(result.sentiment_distribution.get(2), 1)

        # Kiểm tra phân bố nhãn Classification
        self.assertEqual(result.classification_distribution.get(0), 1)
        self.assertEqual(result.classification_distribution.get(1), 1)
        self.assertEqual(result.classification_distribution.get(2), 1)
        self.assertEqual(result.classification_distribution.get(4), 1)

    # ══════════════════════════════════════════════════════════════════════════
    # NHÓM 2: KIỂM THỬ THIẾU CỘT BẮT BUỘC
    # ══════════════════════════════════════════════════════════════════════════

    def test_02_missing_required_columns(self):
        """2. Kiểm tra bắt lỗi khi tệp CSV thiếu một hoặc nhiều cột bắt buộc."""
        # Thiếu cột Sentiment
        csv_missing_sent = """Text,Classification
"Nội dung bình luận mẫu",2
"""
        f1 = self._create_temp_csv("missing_sent.csv", csv_missing_sent)
        with self.assertRaises(ValueError) as ctx1:
            load_and_validate_fpt_csv(f1)
        self.assertIn("Sentiment", str(ctx1.exception))

        # Thiếu cột Classification
        csv_missing_class = """Text,Sentiment
"Nội dung bình luận mẫu",1
"""
        f2 = self._create_temp_csv("missing_class.csv", csv_missing_class)
        with self.assertRaises(ValueError) as ctx2:
            load_and_validate_fpt_csv(f2)
        self.assertIn("Classification", str(ctx2.exception))

        # Thiếu cột Text
        csv_missing_text = """Sentiment,Classification
1,2
"""
        f3 = self._create_temp_csv("missing_text.csv", csv_missing_text)
        with self.assertRaises(ValueError) as ctx3:
            load_and_validate_fpt_csv(f3)
        self.assertIn("Text", str(ctx3.exception))

    # ══════════════════════════════════════════════════════════════════════════
    # NHÓM 3: KIỂM THỬ DỮ LIỆU RỖNG / KHOẢNG TRẮNG
    # ══════════════════════════════════════════════════════════════════════════

    def test_03_empty_and_whitespace_texts(self):
        """3. Kiểm tra phát hiện và ghi nhận bản ghi có Text bị rỗng hoặc chỉ có khoảng trắng."""
        sample_csv = """Text,Sentiment,Classification
"Bình luận chuẩn số 1",2,2
"",1,0
"   ",0,1
,2,3
"Bình luận chuẩn số 2",1,2
"""
        csv_file = self._create_temp_csv("empty_texts.csv", sample_csv)
        df, result = load_and_validate_fpt_csv(csv_file)

        self.assertFalse(result.is_valid)
        self.assertEqual(result.total_records, 5)
        self.assertEqual(result.empty_text_records, 3)  # Dòng 2 ("",), dòng 3 ("   "), dòng 4 (null)
        self.assertEqual(result.valid_records, 2)
        self.assertTrue(any("rỗng hoặc chỉ chứa khoảng trắng" in issue for issue in result.issues))

    # ══════════════════════════════════════════════════════════════════════════
    # NHÓM 4: KIỂM THỬ NHÃN SENTIMENT / CLASSIFICATION KHÔNG HỢP LỆ
    # ══════════════════════════════════════════════════════════════════════════

    def test_04_invalid_sentiment_values(self):
        """4. Kiểm tra phát hiện nhãn Sentiment ngoài miền [0, 3] (ví dụ: -1, 4, 99)."""
        sample_csv = """Text,Sentiment,Classification
"Bình luận hợp lệ",1,2
"Sentiment âm ngoài phạm vi",-1,2
"Sentiment 4 ngoài phạm vi [0..3]",4,2
"Sentiment 99",99,2
"""
        csv_file = self._create_temp_csv("invalid_sent.csv", sample_csv)
        df, result = load_and_validate_fpt_csv(csv_file)

        self.assertFalse(result.is_valid)
        self.assertEqual(result.invalid_sentiment_records, 3)
        self.assertEqual(result.valid_records, 1)
        self.assertTrue(any("Sentiment ngoài phạm vi [0, 3]" in issue for issue in result.issues))

    def test_05_invalid_classification_values(self):
        """5. Kiểm tra phát hiện nhãn Classification ngoài miền [0, 9] (ví dụ: 10, -1, 99)."""
        sample_csv = """Text,Sentiment,Classification
"Bình luận hợp lệ",1,5
"Classification 10 ngoài phạm vi [0..9]",1,10
"Classification âm",1,-1
"Classification 99",1,99
"""
        csv_file = self._create_temp_csv("invalid_class.csv", sample_csv)
        df, result = load_and_validate_fpt_csv(csv_file)

        self.assertFalse(result.is_valid)
        self.assertEqual(result.invalid_classification_records, 3)
        self.assertEqual(result.valid_records, 1)
        self.assertTrue(any("Classification ngoài phạm vi [0, 9]" in issue for issue in result.issues))

    # ══════════════════════════════════════════════════════════════════════════
    # NHÓM 5: KIỂM THỬ FILE KHÔNG TỒN TẠI & TRÙNG LẶP
    # ══════════════════════════════════════════════════════════════════════════

    def test_06_nonexistent_file(self):
        """6. Kiểm tra xử lý ngoại lệ FileNotFoundError khi đường dẫn không tồn tại."""
        fake_path = self.temp_path / "definitely_non_existent_file.csv"
        with self.assertRaises(FileNotFoundError) as ctx:
            load_and_validate_fpt_csv(fake_path)
        self.assertIn("Không tìm thấy file dataset", str(ctx.exception))

    def test_07_duplicate_records_detection(self):
        """7. Kiểm tra phát hiện các bản ghi trùng lặp."""
        sample_csv = """Text,Sentiment,Classification
"Bình luận lặp lại A",1,2
"Bình luận lặp lại A",1,2
"Bình luận lặp lại A",1,2
"Bình luận duy nhất B",2,3
"""
        csv_file = self._create_temp_csv("duplicates.csv", sample_csv)
        df, result = load_and_validate_fpt_csv(csv_file)

        self.assertEqual(result.total_records, 4)
        self.assertEqual(result.duplicate_records, 2)  # 2 dòng lặp lại của dòng đầu
        self.assertEqual(result.duplicate_texts, 2)

    # ══════════════════════════════════════════════════════════════════════════
    # NHÓM 6: KIỂM THỬ TÁCH NỘI DUNG & BẢO VỆ GROUND TRUTH (ZERO LEAKAGE)
    # ══════════════════════════════════════════════════════════════════════════

    def test_08_ground_truth_isolation_no_leak(self):
        """8. Xác thực tách hoàn toàn nội dung bình luận khỏi Ground Truth; không leak nhãn sang đầu vào AI."""
        sample_csv = """Text,Sentiment,Classification
"Khoa CNTT giảng dạy rất tốt",2,2
"Học phí quá cao so với chất lượng",0,1
"""
        csv_file = self._create_temp_csv("isolation.csv", sample_csv)
        df, _ = load_and_validate_fpt_csv(csv_file)

        unlabeled = extract_unlabeled_inputs(df)

        self.assertEqual(len(unlabeled), 2)
        for item in unlabeled:
            # Chỉ được phép có item_id và text
            self.assertIn("item_id", item)
            self.assertIn("text", item)
            self.assertEqual(len(item.keys()), 2)

            # Khẳng định tuyệt đối KHÔNG có nhãn Ground Truth
            self.assertNotIn("Sentiment", item)
            self.assertNotIn("sentiment", item)
            self.assertNotIn("Classification", item)
            self.assertNotIn("classification", item)
            self.assertNotIn("label", item)
            self.assertNotIn("ground_truth", item)

    def test_09_ground_truth_preserves_raw_numeric_codes(self):
        """9. Xác thực Ground Truth bảo toàn nguyên vẹn mã số 0-3 và 0-9 thô, không tự ý ánh xạ chuỗi."""
        sample_csv = """Text,Sentiment,Classification
"Bình luận 1",0,9
"Bình luận 2",3,0
"""
        csv_file = self._create_temp_csv("raw_gt.csv", sample_csv)
        df, _ = load_and_validate_fpt_csv(csv_file)

        gt = extract_ground_truth(df)

        self.assertEqual(len(gt), 2)
        self.assertEqual(gt[0]["raw_sentiment"], 0)
        self.assertEqual(gt[0]["raw_classification"], 9)
        self.assertEqual(gt[1]["raw_sentiment"], 3)
        self.assertEqual(gt[1]["raw_classification"], 0)

        # Đảm bảo vẫn là kiểu số nguyên thô, không bị biến thành chuỗi (vd "Positive", "Tuyển sinh")
        self.assertIsInstance(gt[0]["raw_sentiment"], int)
        self.assertIsInstance(gt[0]["raw_classification"], int)

    # ══════════════════════════════════════════════════════════════════════════
    # NHÓM 7: KIỂM THỬ XỬ LÝ TRỰC TIẾP QUA IN-MEMORY STREAM (IO.STRINGIO)
    # ══════════════════════════════════════════════════════════════════════════

    def test_10_in_memory_stream_processing(self):
        """10. Kiểm tra khả năng xử lý hoàn toàn trong RAM qua đối tượng StringIO không cần ghi ra đĩa."""
        stream_content = """Text,Sentiment,Classification
"Bình luận từ luồng RAM",1,3
"""
        stream = io.StringIO(stream_content)
        df, result = load_and_validate_fpt_csv(stream)

        self.assertTrue(result.is_valid)
        self.assertEqual(result.total_records, 1)
        self.assertEqual(df.iloc[0]["Text"], "Bình luận từ luồng RAM")


if __name__ == "__main__":
    unittest.main(verbosity=2)
