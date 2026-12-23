# -*- coding: utf-8 -*-
"""
tests/test_fpt_duplicate_analysis.py
====================================
Bộ Unit Test độc lập kiểm tra logic phân tích bản ghi trùng lặp và tính nhất quán nhãn.

Tuân thủ nghiêm ngặt các nguyên tắc an toàn:
1. 100% In-Memory / Dữ liệu giả lập tự sinh bằng StringIO và thư mục tạm tempfile.
2. Không kết nối SQL Server, không import main.py, không chạy Flask (0% DB mutation).
3. Không gọi bất kỳ AI API nào (0 token tiêu thụ).
4. Bao phủ toàn diện:
   - Dữ liệu không trùng (no duplicates).
   - Trùng hoàn toàn & nhất quán nhãn (consistent duplicates).
   - Trùng nhưng khác nhãn Sentiment (conflicting sentiment).
   - Trùng nhưng khác nhãn Classification (conflicting classification).
   - Trùng nhưng mâu thuẫn cả 2 nhãn (conflicting both).
   - Kiểm tra tính chính xác của chỉ số dòng CSV (csv_line_number 1-indexed).
   - Xuất JSON báo cáo và kiểm tra ngoại lệ thiếu cột/file không tồn tại.
"""

import sys
import io
import os
import tempfile
import json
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

from scripts.analyze_fpt_duplicates import (
    analyze_duplicates,
    export_report_json,
    DuplicateAnalysisReport,
    DuplicateGroupDetail
)


class TestFPTDuplicateAnalysis(unittest.TestCase):
    """Bộ kiểm thử unit test cho phân tích bản ghi trùng lặp và nhất quán nhãn."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.temp_path = Path(self.temp_dir.name)

    def tearDown(self):
        self.temp_dir.cleanup()

    def _create_temp_csv(self, filename: str, content: str) -> Path:
        file_path = self.temp_path / filename
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(content.strip())
        return file_path

    # ══════════════════════════════════════════════════════════════════════════
    # 1. TRƯỜNG HỢP DỮ LIỆU KHÔNG CÓ TRÙNG LẶP (ALL UNIQUE)
    # ══════════════════════════════════════════════════════════════════════════

    def test_01_no_duplicates(self):
        """1. Kiểm tra trường hợp dữ liệu hoàn toàn không có bản ghi trùng lặp."""
        csv_data = """Text,Sentiment,Classification
"Bình luận duy nhất 1",1,2
"Bình luận duy nhất 2",0,3
"Bình luận duy nhất 3",2,1
"""
        stream = io.StringIO(csv_data)
        report = analyze_duplicates(stream)

        self.assertEqual(report.total_rows, 3)
        self.assertEqual(report.unique_texts, 3)
        self.assertEqual(report.exact_duplicate_rows, 0)
        self.assertEqual(report.exact_duplicate_total_rows, 0)
        self.assertEqual(report.duplicate_text_groups_count, 0)
        self.assertEqual(report.consistent_groups_count, 0)
        self.assertEqual(report.conflicting_groups_count, 0)
        self.assertEqual(len(report.groups), 0)

    # ══════════════════════════════════════════════════════════════════════════
    # 2. TRƯỜNG HỢP TRÙNG HOÀN TOÀN VÀ NHÃN NHẤT QUÁN (CONSISTENT)
    # ══════════════════════════════════════════════════════════════════════════

    def test_02_consistent_duplicates(self):
        """2. Kiểm tra trường hợp trùng lặp với nhãn hoàn toàn nhất quán (cùng Sentiment, cùng Classification)."""
        csv_data = """Text,Sentiment,Classification
"Thầy dạy rất hay",2,2
"Bình luận khác A",1,0
"Thầy dạy rất hay",2,2
"Thầy dạy rất hay",2,2
"Bình luận khác B",0,4
"""
        stream = io.StringIO(csv_data)
        report = analyze_duplicates(stream)

        self.assertEqual(report.total_rows, 5)
        self.assertEqual(report.unique_texts, 3)
        self.assertEqual(report.exact_duplicate_rows, 2)  # 2 dòng dư của "Thầy dạy rất hay"
        self.assertEqual(report.exact_duplicate_total_rows, 3)  # cả 3 dòng đều thuộc tập trùng hoàn toàn
        self.assertEqual(report.duplicate_text_groups_count, 1)
        self.assertEqual(report.consistent_groups_count, 1)
        self.assertEqual(report.conflicting_groups_count, 0)

        group = report.groups[0]
        self.assertEqual(group.text, "Thầy dạy rất hay")
        self.assertEqual(group.occurrence_count, 3)
        self.assertTrue(group.is_consistent)
        self.assertIsNone(group.conflict_type)
        self.assertEqual(group.unique_sentiments, [2])
        self.assertEqual(group.unique_classifications, [2])

    # ══════════════════════════════════════════════════════════════════════════
    # 3. TRƯỜNG HỢP TRÙNG NỘI DUNG NHƯNG KHÁC NHÃN SENTIMENT
    # ══════════════════════════════════════════════════════════════════════════

    def test_03_conflicting_sentiment_only(self):
        """3. Kiểm tra phát hiện mâu thuẫn chỉ ở nhãn Sentiment (cùng Text, cùng Classification nhưng khác Sentiment)."""
        csv_data = """Text,Sentiment,Classification
"Học phí trường",0,1
"Học phí trường",2,1
"Bình luận độc lập",1,3
"""
        stream = io.StringIO(csv_data)
        report = analyze_duplicates(stream)

        self.assertEqual(report.total_rows, 3)
        self.assertEqual(report.duplicate_text_groups_count, 1)
        self.assertEqual(report.consistent_groups_count, 0)
        self.assertEqual(report.conflicting_groups_count, 1)
        self.assertEqual(report.conflicting_sentiment_only, 1)
        self.assertEqual(report.conflicting_classification_only, 0)
        self.assertEqual(report.conflicting_both, 0)

        group = report.groups[0]
        self.assertFalse(group.is_consistent)
        self.assertEqual(group.conflict_type, "Sentiment")
        self.assertEqual(sorted(group.unique_sentiments), [0, 2])
        self.assertEqual(group.unique_classifications, [1])

    # ══════════════════════════════════════════════════════════════════════════
    # 4. TRƯỜNG HỢP TRÙNG NỘI DUNG NHƯNG KHÁC NHÃN CLASSIFICATION
    # ══════════════════════════════════════════════════════════════════════════

    def test_04_conflicting_classification_only(self):
        """4. Kiểm tra phát hiện mâu thuẫn chỉ ở nhãn Classification (cùng Text, cùng Sentiment nhưng khác Classification)."""
        csv_data = """Text,Sentiment,Classification
"Tư vấn giúp mình với",1,0
"Tư vấn giúp mình với",1,8
"""
        stream = io.StringIO(csv_data)
        report = analyze_duplicates(stream)

        self.assertEqual(report.duplicate_text_groups_count, 1)
        self.assertEqual(report.consistent_groups_count, 0)
        self.assertEqual(report.conflicting_groups_count, 1)
        self.assertEqual(report.conflicting_sentiment_only, 0)
        self.assertEqual(report.conflicting_classification_only, 1)
        self.assertEqual(report.conflicting_both, 0)

        group = report.groups[0]
        self.assertFalse(group.is_consistent)
        self.assertEqual(group.conflict_type, "Classification")
        self.assertEqual(group.unique_sentiments, [1])
        self.assertEqual(sorted(group.unique_classifications), [0, 8])

    # ══════════════════════════════════════════════════════════════════════════
    # 5. TRƯỜNG HỢP TRÙNG NỘI DUNG NHƯNG MÂU THUẪN CẢ 2 NHÃN
    # ══════════════════════════════════════════════════════════════════════════

    def test_05_conflicting_both_labels(self):
        """5. Kiểm tra phát hiện mâu thuẫn cả Sentiment và Classification."""
        csv_data = """Text,Sentiment,Classification
"Cơ sở vật chất thế nào",0,3
"Cơ sở vật chất thế nào",2,4
"""
        stream = io.StringIO(csv_data)
        report = analyze_duplicates(stream)

        self.assertEqual(report.duplicate_text_groups_count, 1)
        self.assertEqual(report.conflicting_groups_count, 1)
        self.assertEqual(report.conflicting_both, 1)

        group = report.groups[0]
        self.assertFalse(group.is_consistent)
        self.assertEqual(group.conflict_type, "Both")
        self.assertEqual(sorted(group.unique_sentiments), [0, 2])
        self.assertEqual(sorted(group.unique_classifications), [3, 4])

    # ══════════════════════════════════════════════════════════════════════════
    # 6. TẬP DỮ LIỆU KẾT HỢP ĐẦY ĐỦ CÁC TRƯỜNG HỢP
    # ══════════════════════════════════════════════════════════════════════════

    def test_06_mixed_complex_dataset(self):
        """6. Kiểm tra tập dữ liệu hỗn hợp: dòng đơn, nhóm nhất quán, nhóm mâu thuẫn."""
        csv_data = """Text,Sentiment,Classification
"Đơn 1",1,1
"Trùng Nhất Quán",0,2
"Trùng Nhất Quán",0,2
"Trùng Lệch Sent",0,5
"Trùng Lệch Sent",1,5
"Đơn 2",2,4
"Trùng Lệch Class",1,2
"Trùng Lệch Class",1,9
"""
        stream = io.StringIO(csv_data)
        report = analyze_duplicates(stream)

        self.assertEqual(report.total_rows, 8)
        self.assertEqual(report.unique_texts, 5)
        self.assertEqual(report.duplicate_text_groups_count, 3)
        self.assertEqual(report.consistent_groups_count, 1)
        self.assertEqual(report.conflicting_groups_count, 2)
        self.assertEqual(report.conflicting_sentiment_only, 1)
        self.assertEqual(report.conflicting_classification_only, 1)
        self.assertEqual(report.conflicting_both, 0)

    # ══════════════════════════════════════════════════════════════════════════
    # 7. KIỂM THỬ TÍNH CHÍNH XÁC CỦA CHỈ SỐ DÒNG CSV (1-INDEXED)
    # ══════════════════════════════════════════════════════════════════════════

    def test_07_csv_line_numbers_accuracy(self):
        """7. Xác thực chỉ số dòng csv_line_number khớp chuẩn xác với số dòng trong file CSV gốc."""
        csv_data = """Text,Sentiment,Classification
"Dòng 2 data",1,2
"Dòng 3 data",0,1
"Nội dung trùng",2,3
"Dòng 5 khác",1,4
"Nội dung trùng",2,3
"""
        stream = io.StringIO(csv_data)
        report = analyze_duplicates(stream)

        self.assertEqual(report.duplicate_text_groups_count, 1)
        group = report.groups[0]
        self.assertEqual(group.text, "Nội dung trùng")  # chính là text trùng
        lines = [occ["csv_line_number"] for occ in group.occurrences]
        # Dòng 4 và dòng 6 trong CSV (tính cả header ở dòng 1)
        self.assertEqual(lines, [4, 6])
        self.assertEqual(group.occurrences[0]["row_index"], 2)
        self.assertEqual(group.occurrences[1]["row_index"], 4)

    # ══════════════════════════════════════════════════════════════════════════
    # 8. KIỂM THỬ TÙY CHỌN STRIP_TEXT
    # ══════════════════════════════════════════════════════════════════════════

    def test_08_strip_text_option(self):
        """8. Kiểm tra tùy chọn strip_text: phân biệt hoặc bỏ qua khoảng trắng đầu/cuối."""
        csv_data = """Text,Sentiment,Classification
"Học phí",0,1
" Học phí ",0,1
"""
        # Khi strip_text=False (mặc định): 2 chuỗi khác nhau vì có khoảng trắng
        stream_raw = io.StringIO(csv_data)
        report_raw = analyze_duplicates(stream_raw, strip_text=False)
        self.assertEqual(report_raw.duplicate_text_groups_count, 0)

        # Khi strip_text=True: 2 chuỗi được chuẩn hóa về "Học phí" và gom thành 1 nhóm trùng
        stream_strip = io.StringIO(csv_data)
        report_strip = analyze_duplicates(stream_strip, strip_text=True)
        self.assertEqual(report_strip.duplicate_text_groups_count, 1)
        self.assertEqual(report_strip.consistent_groups_count, 1)

    # ══════════════════════════════════════════════════════════════════════════
    # 9. KIỂM THỬ XUẤT BÁO CÁO JSON VÀ NGOẠI LỆ ĐẦU VÀO
    # ══════════════════════════════════════════════════════════════════════════

    def test_09_export_json_serialization(self):
        """9. Kiểm tra tính toàn vẹn khi xuất báo cáo ra file JSON (không lỗi kiểu numpy/int64)."""
        csv_data = """Text,Sentiment,Classification
"Lặp 1",0,2
"Lặp 1",0,2
"""
        csv_path = self._create_temp_csv("test_export.csv", csv_data)
        report = analyze_duplicates(csv_path)

        output_json = self.temp_path / "report.json"
        export_report_json(report, output_json)

        self.assertTrue(output_json.exists())
        with open(output_json, "r", encoding="utf-8") as f:
            data = json.load(f)

        self.assertEqual(data["summary"]["total_rows"], 2)
        self.assertEqual(data["summary"]["duplicate_text_groups_count"], 1)
        self.assertEqual(len(data["duplicate_groups"]), 1)
        self.assertEqual(data["duplicate_groups"][0]["text"], "Lặp 1")

    def test_10_missing_columns_and_file_not_found(self):
        """10. Kiểm tra xử lý ngoại lệ khi thiếu cột hoặc đường dẫn tệp không tồn tại."""
        # File không tồn tại
        with self.assertRaises(FileNotFoundError):
            analyze_duplicates(self.temp_path / "nonexistent.csv")

        # Thiếu cột
        bad_csv = io.StringIO("Text,Sentiment\n'A',1\n")
        with self.assertRaises(ValueError) as ctx:
            analyze_duplicates(bad_csv)
        self.assertIn("Classification", str(ctx.exception))


if __name__ == "__main__":
    unittest.main(verbosity=2)
