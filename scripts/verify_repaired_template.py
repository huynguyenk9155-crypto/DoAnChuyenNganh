# -*- coding: utf-8 -*-
"""
scripts/verify_repaired_template.py
===================================
Script độc lập kiểm tra toàn diện tính toàn vẹn và chuẩn hóa của tệp
benchmark/GROUND_TRUTH_ADJUDICATION_TEMPLATE.csv sau khi đã sửa chữa ở Giai đoạn 6.5.
"""

import sys
import csv
import hashlib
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
BENCHMARK_DIR = PROJECT_ROOT / "benchmark"
TEMPLATE_PATH = BENCHMARK_DIR / "GROUND_TRUTH_ADJUDICATION_TEMPLATE.csv"
GROUND_TRUTH_PATH = BENCHMARK_DIR / "ground_truth.csv"
EVAL_INPUTS_PATH = BENCHMARK_DIR / "eval_inputs.csv"
FPT_DATA_PATH = PROJECT_ROOT / "test_data" / "fpt-comments-sentiment" / "test.csv"

EXPECTED_HEADER = [
    "item_id",
    "original_sentiment",
    "original_topic",
    "annotator_a_sentiment",
    "annotator_a_topic",
    "annotator_b_sentiment",
    "annotator_b_topic",
    "disagreement",
    "final_sentiment",
    "final_topic",
    "decision_status",
    "decision_rationale",
    "reviewer_notes"
]

EMPTY_FIELDS = [
    "annotator_a_sentiment",
    "annotator_a_topic",
    "annotator_b_sentiment",
    "annotator_b_topic",
    "disagreement",
    "final_sentiment",
    "final_topic",
    "decision_rationale",
    "reviewer_notes"
]


def compute_sha256(filepath: Path) -> str:
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def verify_template() -> bool:
    print("=" * 70)
    print("KIỂM TRA TÍNH TOÀN VẸN CỦA TEMPLATE THẨM ĐỊNH GROUND TRUTH (POST-REPAIR)")
    print("=" * 70)

    if not TEMPLATE_PATH.exists():
        print(f"[THẤT BẠI] File không tồn tại: {TEMPLATE_PATH}")
        return False

    with open(TEMPLATE_PATH, "r", encoding="utf-8") as f:
        reader = csv.reader(f)
        rows = [row for row in reader if row]

    header = rows[0]
    data_rows = rows[1:]

    # 1. Header 13 cột
    c1 = (header == EXPECTED_HEADER)
    print(f"1. Header có đúng 13 cột chuẩn: {'[ĐẠT]' if c1 else '[KHÔNG ĐẠT]'}")

    # 2. Đúng 36 dòng dữ liệu, ID duy nhất BM_001 -> BM_036
    ids = [r[0] for r in data_rows]
    expected_ids = [f"BM_{i:03d}" for i in range(1, 37)]
    c2 = (len(data_rows) == 36 and len(set(ids)) == 36 and ids == expected_ids)
    print(f"2. Đúng 36 dòng dữ liệu, ID duy nhất BM_001 -> BM_036: {'[ĐẠT]' if c2 else '[KHÔNG ĐẠT]'}")

    # 3. Mỗi dòng có đúng 13 trường
    field_counts = {len(r) for r in data_rows}
    c3 = (field_counts == {13})
    print(f"3. Mỗi dòng có đúng 13 trường dữ liệu: {'[ĐẠT]' if c3 else '[KHÔNG ĐẠT]'} (Tập số trường: {field_counts})")

    # Đọc bằng DictReader để kiểm tra nội dung
    with open(TEMPLATE_PATH, "r", encoding="utf-8") as f:
        dict_rows = list(csv.DictReader(f))

    # 4. decision_status là PendingReview
    c4 = all(r["decision_status"] == "PendingReview" for r in dict_rows)
    print(f"4. decision_status của cả 36 dòng là 'PendingReview': {'[ĐẠT]' if c4 else '[KHÔNG ĐẠT]'}")

    # 5. Các trường người duyệt để trống
    empty_res = [all(r[field] == "" for r in dict_rows) for field in EMPTY_FIELDS]
    c5 = all(empty_res)
    print(f"5. Tất cả 9 trường dành cho người duyệt đều để trống: {'[ĐẠT]' if c5 else '[KHÔNG ĐẠT]'}")

    # 6. Khớp nhãn gốc với ground_truth.csv
    with open(GROUND_TRUTH_PATH, "r", encoding="utf-8") as f:
        gt_rows = list(csv.DictReader(f))
    gt_map = {r["item_id"]: (r["expected_sentiment"], r["expected_topic"]) for r in gt_rows}
    c6 = all(gt_map.get(r["item_id"]) == (r["original_sentiment"], r["original_topic"]) for r in dict_rows)
    print(f"6. Hai trường nhãn gốc khớp 100% với ground_truth.csv: {'[ĐẠT]' if c6 else '[KHÔNG ĐẠT]'}")

    # 7. Khớp ID với eval_inputs.csv
    with open(EVAL_INPUTS_PATH, "r", encoding="utf-8") as f:
        eval_rows = list(csv.DictReader(f))
    eval_ids = [r["item_id"] for r in eval_rows]
    c7 = (ids == eval_ids)
    print(f"7. ID khớp 100% theo thứ tự với eval_inputs.csv: {'[ĐẠT]' if c7 else '[KHÔNG ĐẠT]'}")

    # 8. Checksum các tệp nguồn
    print(f"8. Checksum hiện tại của các tệp nguồn:")
    print(f"   - ground_truth.csv: {compute_sha256(GROUND_TRUTH_PATH)}")
    print(f"   - eval_inputs.csv: {compute_sha256(EVAL_INPUTS_PATH)}")
    print(f"   - fpt dataset: {compute_sha256(FPT_DATA_PATH)}")

    all_passed = c1 and c2 and c3 and c4 and c5 and c6 and c7
    print("=" * 70)
    print(f"KẾT QUẢ TỔNG THỂ: {'TẤT CẢ TIÊU CHÍ ĐẠT 100%' if all_passed else 'CÓ TIÊU CHÍ KHÔNG ĐẠT'}")
    print("=" * 70)
    return all_passed


if __name__ == "__main__":
    success = verify_template()
    sys.exit(0 if success else 1)
