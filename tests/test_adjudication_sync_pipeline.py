# -*- coding: utf-8 -*-
"""
tests/test_adjudication_sync_pipeline.py
========================================
Bộ Unit Test kiểm thử toàn diện quy trình điền hồ sơ thẩm định Ground Truth
(scripts/populate_adjudication_template.py) cho Phase 6.8.1.

Các trường hợp kiểm thử:
1. Luồng thành công (Happy Path) đủ 36 mẫu:
   - Mẫu đồng thuận (None) -> gán InReview.
   - Mẫu bất đồng (SentimentOnly, TopicOnly, Both) -> gán PendingAdjudication.
   - original_sentiment và original_topic được bảo toàn 100%.
   - final_sentiment, final_topic, decision_rationale rỗng.
   - Tuyệt đối không có trạng thái Approved.
   - Đúng cấu trúc 13 cột và 37 dòng (1 header + 36 dòng dữ liệu).
2. Xáo trộn thứ tự ID (Out-of-order IDs resilience):
   - Thứ tự các dòng trong File B bị xáo trộn/đảo ngược; kiểm tra ghép đúng theo item_id.
3. Thiếu ID (Missing ID):
   - File A hoặc B chỉ có 35 mẫu; bắt lỗi VALIDATION_FAILED.
4. Thừa ID (Extra ID):
   - Chứa ID lạ không nằm trong eval_inputs (ví dụ BM_999); bắt lỗi.
5. Trùng lặp ID (Duplicate ID):
   - Xuất hiện ID lặp lại trong File A, B hoặc template; bắt lỗi.
6. Text mismatch:
   - Nội dung text trong blind review bị sửa đổi lệch so với eval_inputs; bắt lỗi.
7. Nhãn không hợp lệ (Invalid labels):
   - Nhãn cảm xúc hoặc chủ đề nằm ngoài danh mục hệ thống; bắt lỗi.
8. Nhãn rỗng (Empty/missing labels):
   - Đánh giá viên để trống nhãn; bắt lỗi.
9. Kết quả đối soát JSON sai cấu trúc:
   - JSON có status chưa READY, thiếu items_summary, hoặc chứa loại bất đồng lạ.
10. Chế độ xem trước (--dry-run):
    - Chạy thành công nhưng không tạo hoặc ghi đè file trên đĩa.
11. Cơ chế ghi an toàn (Atomic write & Overwrite protection):
    - Bắt buộc có đường dẫn --template-out khi không chạy dry-run.
    - Chặn ghi đè template_in nếu không có cờ --allow-overwrite.
    - Ghi qua tệp tạm .tmp và hoàn nguyên nếu có lỗi.
12. Hợp nhất ghi chú (Reviewer notes merging & attribution):
    - Phân biệt rõ nguồn [Annotator A: ...] | [Annotator B: ...] và các trường hợp chỉ có một bên hoặc cả hai để trống.
13. Tính bất biến của các tệp nguồn gốc dự án (Source files immutability):
    - Xác nhận SHA256 của các tệp gốc không bị thay đổi.
14. Tích hợp trực tiếp với compare_annotators khi comparison_src=None.

Tuân thủ nghiêm ngặt:
- Không kết nối SQL Server, không gọi API, không chạy mô hình AI thật.
- Không import main.py, không chạy Flask server.
"""

import sys
import os
import io
import csv
import json
import uuid
import shutil
import hashlib
import tempfile
import unittest
from pathlib import Path
from typing import Dict, List, Tuple, Any, Optional

# Thiết lập encoding UTF-8 cho console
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

from services.social_ai_analyzer import ALLOWED_SENTIMENTS, ALLOWED_TOPICS
from benchmark.compare_annotators import (
    DISAGREEMENT_NONE,
    DISAGREEMENT_SENTIMENT_ONLY,
    DISAGREEMENT_TOPIC_ONLY,
    DISAGREEMENT_BOTH,
    STATUS_READY,
    STATUS_NOT_READY
)
from scripts.populate_adjudication_template import (
    populate_adjudication_template,
    merge_reviewer_notes,
    validate_eval_inputs,
    validate_blind_review_file,
    validate_template_in,
    validate_comparison_data,
    EXPECTED_TEMPLATE_HEADER,
    EXPECTED_BLIND_HEADER,
    STATUS_IN_REVIEW,
    STATUS_PENDING_ADJUDICATION
)


def create_mock_benchmark_dataset(
    count: int = 36,
    disagreement_distribution: Optional[Dict[str, int]] = None
) -> Tuple[str, str, str, str, Dict[str, Any]]:
    """
    Tạo bộ dữ liệu giả lập đầy đủ cho mục đích kiểm thử.
    Trả về: (eval_inputs_csv, template_in_csv, file_a_csv, file_b_csv, comparison_json)
    """
    if disagreement_distribution is None:
        # Mặc định: 30 None, 2 SentimentOnly, 2 TopicOnly, 2 Both = 36
        disagreement_distribution = {
            DISAGREEMENT_NONE: 30,
            DISAGREEMENT_SENTIMENT_ONLY: 2,
            DISAGREEMENT_TOPIC_ONLY: 2,
            DISAGREEMENT_BOTH: 2
        }

    sentiments = ["Positive", "Negative", "Neutral"]
    topics = [
        "Tuyển sinh",
        "Học phí và học bổng",
        "Chất lượng đào tạo",
        "Cơ sở vật chất",
        "Trải nghiệm sinh viên",
        "Khác"
    ]

    eval_rows = [["item_id", "text"]]
    template_rows = [EXPECTED_TEMPLATE_HEADER]
    file_a_rows = [EXPECTED_BLIND_HEADER]
    file_b_rows = [EXPECTED_BLIND_HEADER]

    agreements_json = []
    disagreements_json = []

    # Danh sách loại bất đồng cho từng mẫu
    dis_plan = []
    for dis_type, cnt in disagreement_distribution.items():
        dis_plan.extend([dis_type] * cnt)

    # Đảm bảo đủ số lượng
    while len(dis_plan) < count:
        dis_plan.append(DISAGREEMENT_NONE)
    dis_plan = dis_plan[:count]

    for idx in range(1, count + 1):
        item_id = f"BM_{idx:03d}"
        text = f"Đoạn văn bản đánh giá mẫu số {idx} của người dùng."

        orig_sent = sentiments[(idx - 1) % len(sentiments)]
        orig_topic = topics[(idx - 1) % len(topics)]

        eval_rows.append([item_id, text])

        # Hàng trong template gốc: để trống kết quả thẩm định
        template_rows.append([
            item_id,
            orig_sent,
            orig_topic,
            "", "", "", "", "", "", "",
            "PendingReview",
            "",
            ""
        ])

        # Quyết định nhãn cho A và B dựa trên loại bất đồng
        dis = dis_plan[idx - 1]
        sent_a = orig_sent
        top_a = orig_topic

        if dis == DISAGREEMENT_NONE:
            sent_b = sent_a
            top_b = top_a
            agreements_json.append({
                "item_id": item_id,
                "text": text,
                "sentiment": sent_a,
                "topic": top_a,
                "disagreement": dis,
                "needs_review": False,
                "notes_a": f"Ghi chú A cho {item_id}" if idx % 3 == 0 else "",
                "notes_b": f"Ghi chú B cho {item_id}" if idx % 2 == 0 else ""
            })
        elif dis == DISAGREEMENT_SENTIMENT_ONLY:
            sent_b = sentiments[(sentiments.index(sent_a) + 1) % len(sentiments)]
            top_b = top_a
            disagreements_json.append({
                "item_id": item_id,
                "text": text,
                "sentiment_a": sent_a,
                "sentiment_b": sent_b,
                "topic_a": top_a,
                "topic_b": top_b,
                "disagreement": dis,
                "needs_review": True,
                "notes_a": f"Ý kiến A: {sent_a}",
                "notes_b": f"Ý kiến B: {sent_b}"
            })
        elif dis == DISAGREEMENT_TOPIC_ONLY:
            sent_b = sent_a
            top_b = topics[(topics.index(top_a) + 1) % len(topics)]
            disagreements_json.append({
                "item_id": item_id,
                "text": text,
                "sentiment_a": sent_a,
                "sentiment_b": sent_b,
                "topic_a": top_a,
                "topic_b": top_b,
                "disagreement": dis,
                "needs_review": True,
                "notes_a": f"Chủ đề theo A: {top_a}",
                "notes_b": f"Chủ đề theo B: {top_b}"
            })
        else:  # DISAGREEMENT_BOTH
            sent_b = sentiments[(sentiments.index(sent_a) + 1) % len(sentiments)]
            top_b = topics[(topics.index(top_a) + 1) % len(topics)]
            disagreements_json.append({
                "item_id": item_id,
                "text": text,
                "sentiment_a": sent_a,
                "sentiment_b": sent_b,
                "topic_a": top_a,
                "topic_b": top_b,
                "disagreement": dis,
                "needs_review": True,
                "notes_a": "A thấy khác hoàn toàn",
                "notes_b": "B thấy khác hoàn toàn"
            })

        notes_a = f"Ghi chú A cho {item_id}" if idx % 3 == 0 else ""
        notes_b = f"Ghi chú B cho {item_id}" if idx % 2 == 0 else ""

        file_a_rows.append([item_id, text, sent_a, top_a, "", notes_a])
        file_b_rows.append([item_id, text, sent_b, top_b, "", notes_b])

    def to_csv_str(rows_list):
        sio = io.StringIO()
        writer = csv.writer(sio)
        writer.writerows(rows_list)
        return sio.getvalue()

    eval_inputs_csv = to_csv_str(eval_rows)
    template_in_csv = to_csv_str(template_rows)
    file_a_csv = to_csv_str(file_a_rows)
    file_b_csv = to_csv_str(file_b_rows)

    comparison_json = {
        "status": STATUS_READY,
        "is_ready": True,
        "message": "Đối soát thành công",
        "total_items": count,
        "valid_evaluated_count": count,
        "items_summary": {
            "agreements": agreements_json,
            "disagreements": disagreements_json
        }
    }

    return eval_inputs_csv, template_in_csv, file_a_csv, file_b_csv, comparison_json


class TestAdjudicationSyncPipeline(unittest.TestCase):
    """Kiểm thử toàn diện tiện ích ghép hồ sơ thẩm định Ground Truth."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="adj_test_")
        self.temp_path = Path(self.temp_dir)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_01_success_happy_path_with_agreements_and_disagreements(self):
        """1. Kiểm tra luồng chuẩn thành công: 36 mẫu với cả đồng thuận và bất đồng."""
        eval_csv, tmpl_csv, file_a_csv, file_b_csv, comp_json = create_mock_benchmark_dataset(
            count=36,
            disagreement_distribution={
                DISAGREEMENT_NONE: 28,
                DISAGREEMENT_SENTIMENT_ONLY: 3,
                DISAGREEMENT_TOPIC_ONLY: 3,
                DISAGREEMENT_BOTH: 2
            }
        )

        out_file = self.temp_path / "populated_adjudication.csv"

        res = populate_adjudication_template(
            template_in_src=io.StringIO(tmpl_csv),
            file_a_src=io.StringIO(file_a_csv),
            file_b_src=io.StringIO(file_b_csv),
            eval_inputs_src=io.StringIO(eval_csv),
            comparison_src=comp_json,
            dry_run=False,
            template_out_path=out_file,
            allow_overwrite=False
        )

        self.assertTrue(res["success"])
        self.assertEqual(res["status"], "SUCCESS")
        self.assertIsNotNone(res["populated_rows"])
        self.assertEqual(len(res["populated_rows"]), 36)

        summary = res["summary"]
        self.assertEqual(summary["total_items"], 36)
        self.assertEqual(summary["agreed_count"], 28)
        self.assertEqual(summary["disagreed_count"], 8)
        self.assertEqual(summary["assigned_decision_status"][STATUS_IN_REVIEW], 28)
        self.assertEqual(summary["assigned_decision_status"][STATUS_PENDING_ADJUDICATION], 8)
        self.assertEqual(summary["assigned_decision_status"]["Approved"], 0)

        # Kiểm tra từng dòng đầu ra
        rows = res["populated_rows"]
        for r in rows:
            self.assertEqual(len(r), 13)
            item_id = r[0]
            orig_sent = r[1]
            orig_topic = r[2]
            sent_a = r[3]
            top_a = r[4]
            sent_b = r[5]
            top_b = r[6]
            dis = r[7]
            final_sent = r[8]
            final_top = r[9]
            status = r[10]
            rationale = r[11]

            # Cam kết 1: final_* và rationale phải để trống
            self.assertEqual(final_sent, "")
            self.assertEqual(final_top, "")
            self.assertEqual(rationale, "")

            # Cam kết 2: Tuyệt đối không tự động duyệt
            self.assertNotEqual(status, "Approved")

            # Cam kết 3: Phân loại trạng thái theo đồng thuận
            if dis == DISAGREEMENT_NONE:
                self.assertEqual(status, STATUS_IN_REVIEW)
                self.assertEqual(sent_a, sent_b)
                self.assertEqual(top_a, top_b)
            else:
                self.assertEqual(status, STATUS_PENDING_ADJUDICATION)

            # Cam kết 4: original_* được bảo toàn
            self.assertIn(orig_sent, ALLOWED_SENTIMENTS)
            self.assertIn(orig_topic, ALLOWED_TOPICS)

        # Kiểm tra tệp ghi trên đĩa
        self.assertTrue(out_file.exists())
        with open(out_file, "r", encoding="utf-8") as f:
            disk_rows = list(csv.reader(f))
        self.assertEqual(len(disk_rows), 37)  # 1 header + 36 data rows
        self.assertEqual(disk_rows[0], EXPECTED_TEMPLATE_HEADER)

    def test_02_id_shuffled_order_resilience(self):
        """2. Kiểm tra ghép nối chuẩn xác theo item_id khi thứ tự dòng File B bị xáo trộn."""
        eval_csv, tmpl_csv, file_a_csv, file_b_csv, comp_json = create_mock_benchmark_dataset(count=36)

        # Xáo trộn thứ tự các dòng dữ liệu trong File B (đảo ngược dòng)
        b_lines = file_b_csv.strip().split("\n")
        header = b_lines[0]
        data_rows = b_lines[1:]
        data_rows_reversed = list(reversed(data_rows))
        shuffled_file_b_csv = header + "\n" + "\n".join(data_rows_reversed) + "\n"

        out_file = self.temp_path / "shuffled_test.csv"

        res = populate_adjudication_template(
            template_in_src=io.StringIO(tmpl_csv),
            file_a_src=io.StringIO(file_a_csv),
            file_b_src=io.StringIO(shuffled_file_b_csv),
            eval_inputs_src=io.StringIO(eval_csv),
            comparison_src=comp_json,
            dry_run=False,
            template_out_path=out_file
        )

        self.assertTrue(res["success"])
        # Kiểm tra thứ tự đầu ra phải theo thứ tự chuẩn BM_001 -> BM_036
        rows = res["populated_rows"]
        for idx, r in enumerate(rows, start=1):
            expected_id = f"BM_{idx:03d}"
            self.assertEqual(r[0], expected_id)
            # Nhãn của Annotator B phải đúng với ID đó chứ không bị ăn theo chỉ số dòng
            if r[7] == DISAGREEMENT_NONE:
                self.assertEqual(r[3], r[5], f"Mẫu {expected_id} bị lệch sentiment giữa A và B!")
                self.assertEqual(r[4], r[6], f"Mẫu {expected_id} bị lệch topic giữa A và B!")

    def test_03_missing_id_aborts(self):
        """3. Kiểm tra bắt lỗi khi thiếu ID so với 36 mẫu chuẩn."""
        eval_csv, tmpl_csv, file_a_csv, file_b_csv, comp_json = create_mock_benchmark_dataset(count=36)

        # Cắt bỏ BM_020 khỏi File A (còn 35 mẫu)
        lines_a = [l for l in file_a_csv.split("\n") if "BM_020" not in l]
        bad_file_a = "\n".join(lines_a)

        out_file = self.temp_path / "should_not_exist.csv"

        res = populate_adjudication_template(
            template_in_src=io.StringIO(tmpl_csv),
            file_a_src=io.StringIO(bad_file_a),
            file_b_src=io.StringIO(file_b_csv),
            eval_inputs_src=io.StringIO(eval_csv),
            comparison_src=comp_json,
            dry_run=False,
            template_out_path=out_file
        )

        self.assertFalse(res["success"])
        self.assertEqual(res["status"], "VALIDATION_FAILED")
        self.assertTrue(any("Thiếu các ID" in err for err in res["errors"]))
        self.assertFalse(out_file.exists())

    def test_04_extra_id_aborts(self):
        """4. Kiểm tra bắt lỗi khi có ID lạ không tồn tại trong eval_inputs."""
        eval_csv, tmpl_csv, file_a_csv, file_b_csv, comp_json = create_mock_benchmark_dataset(count=36)

        # Thêm BM_999 vào File B
        bad_file_b = file_b_csv + "BM_999,Text lạ,Positive,Tuyển sinh,,\n"

        out_file = self.temp_path / "should_not_exist.csv"

        res = populate_adjudication_template(
            template_in_src=io.StringIO(tmpl_csv),
            file_a_src=io.StringIO(file_a_csv),
            file_b_src=io.StringIO(bad_file_b),
            eval_inputs_src=io.StringIO(eval_csv),
            comparison_src=comp_json,
            dry_run=False,
            template_out_path=out_file
        )

        self.assertFalse(res["success"])
        self.assertEqual(res["status"], "VALIDATION_FAILED")
        self.assertTrue(any("không tồn tại trong eval_inputs.csv" in err for err in res["errors"]))
        self.assertFalse(out_file.exists())

    def test_05_duplicate_id_aborts(self):
        """5. Kiểm tra bắt lỗi khi có ID bị lặp lại trong tệp blind review."""
        eval_csv, tmpl_csv, file_a_csv, file_b_csv, comp_json = create_mock_benchmark_dataset(count=36)

        # Lặp lại dòng BM_001 ở cuối File A
        bad_file_a = file_a_csv + "BM_001,Đoạn văn bản đánh giá mẫu số 1 của người dùng.,Positive,Tuyển sinh,,\n"

        out_file = self.temp_path / "should_not_exist.csv"

        res = populate_adjudication_template(
            template_in_src=io.StringIO(tmpl_csv),
            file_a_src=io.StringIO(bad_file_a),
            file_b_src=io.StringIO(file_b_csv),
            eval_inputs_src=io.StringIO(eval_csv),
            comparison_src=comp_json,
            dry_run=False,
            template_out_path=out_file
        )

        self.assertFalse(res["success"])
        self.assertEqual(res["status"], "VALIDATION_FAILED")
        self.assertTrue(any("trùng lặp item_id: 'BM_001'" in err for err in res["errors"]))
        self.assertFalse(out_file.exists())

    def test_06_text_mismatch_with_eval_inputs_aborts(self):
        """6. Kiểm tra bắt lỗi khi nội dung text bị sai lệch so với eval_inputs."""
        eval_csv, tmpl_csv, file_a_csv, file_b_csv, comp_json = create_mock_benchmark_dataset(count=36)

        # Sửa nội dung văn bản của BM_007 trong File A
        bad_file_a = file_a_csv.replace(
            "Đoạn văn bản đánh giá mẫu số 7 của người dùng.",
            "Văn bản đã bị sửa đổi trái phép một vài ký tự."
        )

        out_file = self.temp_path / "should_not_exist.csv"

        res = populate_adjudication_template(
            template_in_src=io.StringIO(tmpl_csv),
            file_a_src=io.StringIO(bad_file_a),
            file_b_src=io.StringIO(file_b_csv),
            eval_inputs_src=io.StringIO(eval_csv),
            comparison_src=comp_json,
            dry_run=False,
            template_out_path=out_file
        )

        self.assertFalse(res["success"])
        self.assertEqual(res["status"], "VALIDATION_FAILED")
        self.assertTrue(any("văn bản text không khớp với eval_inputs.csv" in err for err in res["errors"]))
        self.assertFalse(out_file.exists())

    def test_07_invalid_labels_aborts(self):
        """7. Kiểm tra bắt lỗi khi nhãn không thuộc hệ thống (Allowed Sentiments / Topics)."""
        eval_csv, tmpl_csv, file_a_csv, file_b_csv, comp_json = create_mock_benchmark_dataset(count=36)

        # Nhãn sentiment sai: SuperPositive
        bad_file_a = file_a_csv.replace(",Positive,", ",SuperPositive,")

        res = populate_adjudication_template(
            template_in_src=io.StringIO(tmpl_csv),
            file_a_src=io.StringIO(bad_file_a),
            file_b_src=io.StringIO(file_b_csv),
            eval_inputs_src=io.StringIO(eval_csv),
            comparison_src=comp_json,
            dry_run=True
        )

        self.assertFalse(res["success"])
        self.assertEqual(res["status"], "VALIDATION_FAILED")
        self.assertTrue(any("nhãn cảm xúc không hợp lệ" in err for err in res["errors"]))

        # Nhãn topic sai: Học phí VIP
        bad_file_b = file_b_csv.replace(",Tuyển sinh,", ",Học phí VIP,")
        res_b = populate_adjudication_template(
            template_in_src=io.StringIO(tmpl_csv),
            file_a_src=io.StringIO(file_a_csv),
            file_b_src=io.StringIO(bad_file_b),
            eval_inputs_src=io.StringIO(eval_csv),
            comparison_src=comp_json,
            dry_run=True
        )
        self.assertFalse(res_b["success"])
        self.assertTrue(any("nhãn chủ đề không hợp lệ" in err for err in res_b["errors"]))

    def test_08_empty_labels_aborts(self):
        """8. Kiểm tra bắt lỗi khi người đánh giá bỏ trống nhãn (chưa hoàn thành)."""
        eval_csv, tmpl_csv, file_a_csv, file_b_csv, comp_json = create_mock_benchmark_dataset(count=36)

        # Bỏ trống nhãn của BM_010 trong File A
        lines = file_a_csv.split("\n")
        new_lines = []
        for l in lines:
            if l.startswith("BM_010,"):
                parts = l.split(",")
                parts[2] = ""  # sentiment rỗng
                new_lines.append(",".join(parts))
            else:
                new_lines.append(l)
        bad_file_a = "\n".join(new_lines)

        res = populate_adjudication_template(
            template_in_src=io.StringIO(tmpl_csv),
            file_a_src=io.StringIO(bad_file_a),
            file_b_src=io.StringIO(file_b_csv),
            eval_inputs_src=io.StringIO(eval_csv),
            comparison_src=comp_json,
            dry_run=True
        )

        self.assertFalse(res["success"])
        self.assertEqual(res["status"], "VALIDATION_FAILED")
        self.assertTrue(any("chưa điền annotator_sentiment" in err for err in res["errors"]))

    def test_09_malformed_comparison_json_aborts(self):
        """9. Kiểm tra bắt lỗi khi kết quả đối soát JSON có cấu trúc sai hoặc chưa sẵn sàng."""
        eval_csv, tmpl_csv, file_a_csv, file_b_csv, comp_json = create_mock_benchmark_dataset(count=36)

        # 9a: Trạng thái NOT READY
        bad_json_1 = dict(comp_json)
        bad_json_1["status"] = STATUS_NOT_READY
        bad_json_1["is_ready"] = False

        res_1 = populate_adjudication_template(
            template_in_src=io.StringIO(tmpl_csv),
            file_a_src=io.StringIO(file_a_csv),
            file_b_src=io.StringIO(file_b_csv),
            eval_inputs_src=io.StringIO(eval_csv),
            comparison_src=bad_json_1,
            dry_run=True
        )
        self.assertFalse(res_1["success"])
        self.assertTrue(any("chưa ở trạng thái sẵn sàng" in err for err in res_1["errors"]))

        # 9b: Thiếu items_summary
        bad_json_2 = {"status": STATUS_READY, "is_ready": True}
        res_2 = populate_adjudication_template(
            template_in_src=io.StringIO(tmpl_csv),
            file_a_src=io.StringIO(file_a_csv),
            file_b_src=io.StringIO(file_b_csv),
            eval_inputs_src=io.StringIO(eval_csv),
            comparison_src=bad_json_2,
            dry_run=True
        )
        self.assertFalse(res_2["success"])
        self.assertTrue(any("Thiếu trường 'items_summary'" in err for err in res_2["errors"]))

        # 9c: Loại bất đồng không hợp lệ trong disagreements
        bad_json_3 = dict(comp_json)
        bad_json_3["items_summary"] = {
            "agreements": comp_json["items_summary"]["agreements"][:-1],
            "disagreements": comp_json["items_summary"]["disagreements"] + [{
                "item_id": comp_json["items_summary"]["agreements"][-1]["item_id"],
                "disagreement": "UnknownDisagreementType"
            }]
        }
        res_3 = populate_adjudication_template(
            template_in_src=io.StringIO(tmpl_csv),
            file_a_src=io.StringIO(file_a_csv),
            file_b_src=io.StringIO(file_b_csv),
            eval_inputs_src=io.StringIO(eval_csv),
            comparison_src=bad_json_3,
            dry_run=True
        )
        self.assertFalse(res_3["success"])
        self.assertTrue(any("loại bất đồng không hợp lệ" in err for err in res_3["errors"]))

    def test_10_dry_run_mode_does_not_write_to_disk(self):
        """10. Kiểm tra chế độ --dry-run: tính toán dữ liệu nhưng không ghi ra đĩa."""
        eval_csv, tmpl_csv, file_a_csv, file_b_csv, comp_json = create_mock_benchmark_dataset(count=36)

        target_file = self.temp_path / "dry_run_target.csv"

        res = populate_adjudication_template(
            template_in_src=io.StringIO(tmpl_csv),
            file_a_src=io.StringIO(file_a_csv),
            file_b_src=io.StringIO(file_b_csv),
            eval_inputs_src=io.StringIO(eval_csv),
            comparison_src=comp_json,
            dry_run=True,
            template_out_path=target_file
        )

        self.assertTrue(res["success"])
        self.assertEqual(res["status"], "DRY_RUN_COMPLETED")
        self.assertTrue(res["dry_run"])
        self.assertIsNone(res["output_path"])
        self.assertFalse(target_file.exists())
        self.assertIsNotNone(res["populated_rows"])
        self.assertEqual(len(res["populated_rows"]), 36)

    def test_11_target_path_safety_and_overwrite_protection(self):
        """11. Kiểm tra các ràng buộc an toàn đường dẫn và chống ghi đè vô ý."""
        eval_csv, tmpl_csv, file_a_csv, file_b_csv, comp_json = create_mock_benchmark_dataset(count=36)

        # 11a: Khi không dry-run, không truyền template_out_path -> Phải bị chặn
        res_1 = populate_adjudication_template(
            template_in_src=io.StringIO(tmpl_csv),
            file_a_src=io.StringIO(file_a_csv),
            file_b_src=io.StringIO(file_b_csv),
            eval_inputs_src=io.StringIO(eval_csv),
            comparison_src=comp_json,
            dry_run=False,
            template_out_path=None
        )
        self.assertFalse(res_1["success"])
        self.assertEqual(res_1["status"], "OUTPUT_PATH_REQUIRED")

        # 11b: Trùng file template_in mà không có allow_overwrite=True -> Phải bị chặn
        template_file = self.temp_path / "original_template.csv"
        template_file.write_text(tmpl_csv, encoding="utf-8")

        res_2 = populate_adjudication_template(
            template_in_src=template_file,
            file_a_src=io.StringIO(file_a_csv),
            file_b_src=io.StringIO(file_b_csv),
            eval_inputs_src=io.StringIO(eval_csv),
            comparison_src=comp_json,
            dry_run=False,
            template_out_path=template_file,
            allow_overwrite=False
        )
        self.assertFalse(res_2["success"])
        self.assertEqual(res_2["status"], "OVERWRITE_BLOCKED")

        # 11c: Cho phép ghi đè khi có cờ allow_overwrite=True
        res_3 = populate_adjudication_template(
            template_in_src=template_file,
            file_a_src=io.StringIO(file_a_csv),
            file_b_src=io.StringIO(file_b_csv),
            eval_inputs_src=io.StringIO(eval_csv),
            comparison_src=comp_json,
            dry_run=False,
            template_out_path=template_file,
            allow_overwrite=True
        )
        self.assertTrue(res_3["success"])
        self.assertEqual(res_3["status"], "SUCCESS")

    def test_12_reviewer_notes_merging_attribution(self):
        """12. Kiểm tra hàm merge_reviewer_notes và việc tích hợp ghi chú phân biệt nguồn."""
        # Kiểm tra hàm đơn vị merge_reviewer_notes
        self.assertEqual(
            merge_reviewer_notes("Ghi chú A", "Ghi chú B"),
            "[Annotator A: Ghi chú A] | [Annotator B: Ghi chú B]"
        )
        self.assertEqual(
            merge_reviewer_notes("Ghi chú A", ""),
            "[Annotator A: Ghi chú A]"
        )
        self.assertEqual(
            merge_reviewer_notes("", "Ghi chú B"),
            "[Annotator B: Ghi chú B]"
        )
        self.assertEqual(
            merge_reviewer_notes(None, None),
            ""
        )
        self.assertEqual(
            merge_reviewer_notes("   ", "   "),
            ""
        )

        # Kiểm tra tích hợp trong populated_rows
        eval_csv, tmpl_csv, file_a_csv, file_b_csv, comp_json = create_mock_benchmark_dataset(count=36)
        res = populate_adjudication_template(
            template_in_src=io.StringIO(tmpl_csv),
            file_a_src=io.StringIO(file_a_csv),
            file_b_src=io.StringIO(file_b_csv),
            eval_inputs_src=io.StringIO(eval_csv),
            comparison_src=comp_json,
            dry_run=True
        )
        self.assertTrue(res["success"])
        rows = res["populated_rows"]
        # Mẫu số 6 (chỉ số 5): idx=6 chia hết cho 3 và cho 2 -> Cả 2 có ghi chú
        row_6 = rows[5]
        self.assertIn("[Annotator A: Ghi chú A cho BM_006] | [Annotator B: Ghi chú B cho BM_006]", row_6[12])

    def test_13_direct_compare_annotators_integration(self):
        """13. Kiểm tra khi comparison_src=None thì populate tự động gọi compare_annotators."""
        eval_csv, tmpl_csv, file_a_csv, file_b_csv, _ = create_mock_benchmark_dataset(count=36)

        out_file = self.temp_path / "direct_comp_test.csv"

        res = populate_adjudication_template(
            template_in_src=io.StringIO(tmpl_csv),
            file_a_src=io.StringIO(file_a_csv),
            file_b_src=io.StringIO(file_b_csv),
            eval_inputs_src=io.StringIO(eval_csv),
            comparison_src=None,  # Tự động tính qua compare_annotators
            dry_run=False,
            template_out_path=out_file
        )

        self.assertTrue(res["success"])
        self.assertEqual(res["status"], "SUCCESS")
        self.assertEqual(len(res["populated_rows"]), 36)
        self.assertTrue(out_file.exists())

    def test_14_source_files_immutability(self):
        """14. Đảm bảo toàn bộ tệp nguồn dự án không bị xâm phạm hay thay đổi."""
        baseline_files = [
            "benchmark/ground_truth.csv",
            "benchmark/eval_inputs.csv",
            "benchmark/GROUND_TRUTH_ADJUDICATION_TEMPLATE.csv",
            "benchmark/ANNOTATOR_A_BLIND_REVIEW.csv",
            "benchmark/ANNOTATOR_B_BLIND_REVIEW.csv",
            "test_data/fpt-comments-sentiment/test.csv"
        ]

        expected_hashes = {
            "benchmark/ground_truth.csv": "6e6dca195b3b72a13f330640cbfdcb53bb01940ca1dc22a5602426de432937b1",
            "benchmark/eval_inputs.csv": "4a79019b4a9c221dc18c5ca5cbd9e7b148c65701b0fa76377ea9f0568292f7bc",
            "benchmark/GROUND_TRUTH_ADJUDICATION_TEMPLATE.csv": "9162f5432fa64d8d24f1b9fcf6052fd49568f09e72b3ffe3ff3ee1121fe692a9",
            "benchmark/ANNOTATOR_A_BLIND_REVIEW.csv": "2f3c54918f6f338d7cbeb8283a70d33c8bdc9403a1c91078642867d58ab7a023",
            "benchmark/ANNOTATOR_B_BLIND_REVIEW.csv": "2f3c54918f6f338d7cbeb8283a70d33c8bdc9403a1c91078642867d58ab7a023",
            "test_data/fpt-comments-sentiment/test.csv": "8159156baca71d37aa7280f63cde2a416e0809efe0b2b4a08162ecf5035348be"
        }

        for rel_path in baseline_files:
            abs_p = PROJECT_ROOT / rel_path
            self.assertTrue(abs_p.exists(), f"Không tìm thấy tệp {rel_path}")
            current_hash = hashlib.sha256(abs_p.read_bytes()).hexdigest().lower()
            exp_hash = expected_hashes[rel_path].lower()
            self.assertEqual(
                current_hash,
                exp_hash,
                f"Tệp {rel_path} đã bị thay đổi! Hash thực tế: {current_hash}, kỳ vọng: {exp_hash}"
            )

    def test_15_atomic_write_failure_preserves_target_and_cleans_tmp(self):
        """15. Kiểm tra cơ chế atomic write: khi gặp lỗi ghi, file đích được bảo toàn và temp_file được dọn dẹp."""
        from unittest.mock import patch

        eval_csv, tmpl_csv, file_a_csv, file_b_csv, comp_json = create_mock_benchmark_dataset(count=36)

        target_file = self.temp_path / "protected_target.csv"
        original_content = "ORIGINAL_CONTENT_THAT_MUST_NOT_BE_OVERWRITTEN\n"
        target_file.write_text(original_content, encoding="utf-8")

        # Giả lập lỗi tại bước os.replace
        with patch("os.replace", side_effect=OSError("Mô phỏng lỗi ghi đĩa hoặc khóa tệp")):
            res = populate_adjudication_template(
                template_in_src=io.StringIO(tmpl_csv),
                file_a_src=io.StringIO(file_a_csv),
                file_b_src=io.StringIO(file_b_csv),
                eval_inputs_src=io.StringIO(eval_csv),
                comparison_src=comp_json,
                dry_run=False,
                template_out_path=target_file,
                allow_overwrite=True
            )

        self.assertFalse(res["success"])
        self.assertEqual(res["status"], "WRITE_FAILED")
        self.assertIn("Mô phỏng lỗi ghi đĩa", res["message"])

        # Kiểm tra file đích không bị biến dạng
        self.assertEqual(target_file.read_text(encoding="utf-8"), original_content)

        # Kiểm tra không còn file .tmp mồ côi
        tmp_files = list(self.temp_path.glob("*.tmp_*"))
        self.assertEqual(len(tmp_files), 0, f"Vẫn còn tệp tạm chưa dọn dẹp: {tmp_files}")

    def test_16_cli_dry_run_and_help(self):
        """16. Kiểm tra giao diện dòng lệnh CLI (scripts/populate_adjudication_template.py)."""
        import subprocess

        py_exe = sys.executable
        script_path = PROJECT_ROOT / "scripts" / "populate_adjudication_template.py"

        # 16a: Kiểm tra --help
        help_proc = subprocess.run(
            [py_exe, str(script_path), "--help"],
            capture_output=True,
            text=True,
            encoding="utf-8"
        )
        self.assertEqual(help_proc.returncode, 0)
        self.assertIn("--file-a", help_proc.stdout)
        self.assertIn("--template-out", help_proc.stdout)
        self.assertIn("--dry-run", help_proc.stdout)

        # 16b: Chạy CLI với --dry-run trên các file mock thực tế
        eval_csv, tmpl_csv, file_a_csv, file_b_csv, comp_json = create_mock_benchmark_dataset(count=36)
        mock_a = self.temp_path / "mock_a.csv"
        mock_b = self.temp_path / "mock_b.csv"
        mock_tmpl = self.temp_path / "mock_tmpl.csv"
        mock_eval = self.temp_path / "mock_eval.csv"
        mock_comp = self.temp_path / "mock_comp.json"

        mock_a.write_text(file_a_csv, encoding="utf-8")
        mock_b.write_text(file_b_csv, encoding="utf-8")
        mock_tmpl.write_text(tmpl_csv, encoding="utf-8")
        mock_eval.write_text(eval_csv, encoding="utf-8")
        with open(mock_comp, "w", encoding="utf-8") as f:
            json.dump(comp_json, f)

        cli_proc = subprocess.run(
            [
                py_exe, str(script_path),
                "--file-a", str(mock_a),
                "--file-b", str(mock_b),
                "--template-in", str(mock_tmpl),
                "--eval-inputs", str(mock_eval),
                "--comparison-json", str(mock_comp),
                "--dry-run"
            ],
            capture_output=True,
            text=True,
            encoding="utf-8"
        )
        self.assertEqual(cli_proc.returncode, 0)
        self.assertIn("DRY_RUN_COMPLETED", cli_proc.stdout)
        self.assertIn("Tổng số mẫu đã xử lý: 36 mẫu", cli_proc.stdout)
        self.assertIn("InReview (Chờ Lead Adjudicator ký duyệt)", cli_proc.stdout)
        self.assertIn("Approved (Tự động duyệt): 0", cli_proc.stdout)


if __name__ == "__main__":
    unittest.main()
