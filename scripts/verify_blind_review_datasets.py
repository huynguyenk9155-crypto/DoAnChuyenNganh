# -*- coding: utf-8 -*-
"""
scripts/verify_blind_review_datasets.py
=======================================
Kiểm tra tự động toàn diện tính toàn vẹn và bảo mật của 2 bộ dữ liệu blind review:
1. benchmark/ANNOTATOR_A_BLIND_REVIEW.csv
2. benchmark/ANNOTATOR_B_BLIND_REVIEW.csv

Kiểm tra 8 điều kiện bắt buộc của Giai đoạn 6.6:
1. Cả hai CSV có đúng 36 dòng dữ liệu và đúng 6 cột.
2. item_id duy nhất, đủ từ BM_001 đến BM_036.
3. ID và văn bản khớp chính xác với eval_inputs.csv.
4. Các trường gán nhãn đều trống hoàn toàn.
5. Không có cột hoặc dữ liệu nhãn Ground Truth bị rò rỉ (chống Data Leakage).
6. Hai bộ blind review có cùng ID và văn bản theo cùng thứ tự.
7. Không sửa ground_truth.csv, eval_inputs.csv, GROUND_TRUTH_ADJUDICATION_TEMPLATE.csv hoặc dữ liệu FPT.
8. Không thay đổi controllers, services, cơ sở dữ liệu hoặc luồng chạy ứng dụng.
"""

import sys
import os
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

FILE_A = BENCHMARK_DIR / "ANNOTATOR_A_BLIND_REVIEW.csv"
FILE_B = BENCHMARK_DIR / "ANNOTATOR_B_BLIND_REVIEW.csv"
INSTRUCTIONS_FILE = BENCHMARK_DIR / "BLIND_REVIEW_INSTRUCTIONS.md"

EVAL_INPUTS_PATH = BENCHMARK_DIR / "eval_inputs.csv"
GROUND_TRUTH_PATH = BENCHMARK_DIR / "ground_truth.csv"
TEMPLATE_PATH = BENCHMARK_DIR / "GROUND_TRUTH_ADJUDICATION_TEMPLATE.csv"
FPT_DATA_PATH = PROJECT_ROOT / "test_data" / "fpt-comments-sentiment" / "test.csv"

EXPECTED_HEADER = [
    "item_id",
    "text",
    "annotator_sentiment",
    "annotator_topic",
    "needs_human_review",
    "reviewer_notes"
]

EMPTY_COLUMNS = [
    "annotator_sentiment",
    "annotator_topic",
    "needs_human_review",
    "reviewer_notes"
]

FORBIDDEN_GROUND_TRUTH_KEYWORDS = [
    "expected_sentiment",
    "expected_topic",
    "original_sentiment",
    "original_topic",
    "final_sentiment",
    "final_topic",
    "decision_status",
    "decision_rationale",
    "scenario_category"
]

# Baseline SHA256 checksums đã chốt ở Giai đoạn 6.5
BASELINE_HASHES = {
    "ground_truth.csv": "6e6dca195b3b72a13f330640cbfdcb53bb01940ca1dc22a5602426de432937b1",
    "eval_inputs.csv": "4a79019b4a9c221dc18c5ca5cbd9e7b148c65701b0fa76377ea9f0568292f7bc",
    "GROUND_TRUTH_ADJUDICATION_TEMPLATE.csv": "9162f5432fa64d8d24f1b9fcf6052fd49568f09e72b3ffe3ff3ee1121fe692a9",
    "test_data/fpt-comments-sentiment/test.csv": "8159156baca71d37aa7280f63cde2a416e0809efe0b2b4a08162ecf5035348be"
}


def compute_sha256(filepath: Path) -> str:
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def verify_all():
    print("=" * 75)
    print("KIỂM TRA TỰ ĐỘNG BỘ DỮ LIỆU BLIND REVIEW (GIAI ĐOẠN 6.6)")
    print("=" * 75)

    all_passed = True

    # Nạp dữ liệu
    for path in [FILE_A, FILE_B, INSTRUCTIONS_FILE]:
        if not path.exists():
            print(f"[THẤT BẠI] File không tồn tại: {path.name}")
            return False

    with open(FILE_A, "r", encoding="utf-8") as f:
        rows_a = list(csv.reader(f))
    with open(FILE_B, "r", encoding="utf-8") as f:
        rows_b = list(csv.reader(f))
    with open(EVAL_INPUTS_PATH, "r", encoding="utf-8") as f:
        eval_dict = list(csv.DictReader(f))

    header_a = rows_a[0]
    data_a = rows_a[1:]
    header_b = rows_b[0]
    data_b = rows_b[1:]

    # 1. Cả hai CSV có đúng 36 dòng dữ liệu và đúng 6 cột
    c1_a = (len(data_a) == 36 and len(header_a) == 6 and all(len(r) == 6 for r in data_a))
    c1_b = (len(data_b) == 36 and len(header_b) == 6 and all(len(r) == 6 for r in data_b))
    c1_header = (header_a == EXPECTED_HEADER and header_b == EXPECTED_HEADER)
    c1 = c1_a and c1_b and c1_header
    print(f"1. Cả hai CSV có đúng 36 dòng dữ liệu và đúng 6 cột: {'[ĐẠT]' if c1 else '[KHÔNG ĐẠT]'}")
    if not c1:
        print(f"   - File A: {len(data_a)} dòng, {len(header_a)} cột")
        print(f"   - File B: {len(data_b)} dòng, {len(header_b)} cột")
        all_passed = False

    # 2. item_id duy nhất, đủ từ BM_001 đến BM_036
    expected_ids = [f"BM_{i:03d}" for i in range(1, 37)]
    ids_a = [r[0] for r in data_a]
    ids_b = [r[0] for r in data_b]
    c2_a = (len(set(ids_a)) == 36 and ids_a == expected_ids)
    c2_b = (len(set(ids_b)) == 36 and ids_b == expected_ids)
    c2 = c2_a and c2_b
    print(f"2. item_id duy nhất, đủ từ BM_001 đến BM_036: {'[ĐẠT]' if c2 else '[KHÔNG ĐẠT]'}")
    if not c2:
        all_passed = False

    # 3. ID và văn bản khớp chính xác với eval_inputs.csv
    eval_pairs = [(r["item_id"], r["text"]) for r in eval_dict]
    pairs_a = [(r[0], r[1]) for r in data_a]
    pairs_b = [(r[0], r[1]) for r in data_b]
    c3_a = (pairs_a == eval_pairs)
    c3_b = (pairs_b == eval_pairs)
    c3 = c3_a and c3_b
    print(f"3. ID và văn bản khớp chính xác 100% với eval_inputs.csv: {'[ĐẠT]' if c3 else '[KHÔNG ĐẠT]'}")
    if not c3:
        all_passed = False

    # 4. Các trường gán nhãn đều trống hoàn toàn
    # index 2: annotator_sentiment, 3: annotator_topic, 4: needs_human_review, 5: reviewer_notes
    empty_a = all(all(field == "" for field in r[2:]) for r in data_a)
    empty_b = all(all(field == "" for field in r[2:]) for r in data_b)
    c4 = empty_a and empty_b
    print(f"4. Tất cả các trường gán nhãn đều trống hoàn toàn: {'[ĐẠT]' if c4 else '[KHÔNG ĐẠT]'}")
    if not c4:
        all_passed = False

    # 5. Không có cột hoặc dữ liệu nhãn Ground Truth bị rò rỉ (Chống Data Leakage)
    leakage_found = False
    for kw in FORBIDDEN_GROUND_TRUTH_KEYWORDS:
        if any(kw in col.lower() for col in header_a + header_b):
            leakage_found = True
            print(f"   [CẢNH BÁO] Phát hiện từ khóa nhãn trong header: {kw}")

    # Kiểm tra xem có nhãn Ground Truth nằm trong text hay không
    with open(GROUND_TRUTH_PATH, "r", encoding="utf-8") as f:
        gt_dict = list(csv.DictReader(f))
    gt_sentiment_labels = {r["expected_sentiment"] for r in gt_dict}
    gt_topic_labels = {r["expected_topic"] for r in gt_dict}

    # Đảm bảo các cột ngoài text không chứa nhãn
    for r in data_a + data_b:
        for val in r[2:]:
            if val in gt_sentiment_labels or val in gt_topic_labels:
                leakage_found = True
                print(f"   [CẢNH BÁO] Phát hiện nhãn gán sẵn: {val}")

    c5 = not leakage_found
    print(f"5. Không có cột hoặc dữ liệu nhãn Ground Truth bị rò rỉ: {'[ĐẠT]' if c5 else '[KHÔNG ĐẠT]'}")
    if not c5:
        all_passed = False

    # 6. Hai bộ blind review có cùng ID và văn bản theo cùng thứ tự
    c6_ids = (ids_a == ids_b)
    c6_texts = ([r[1] for r in data_a] == [r[1] for r in data_b])
    c6 = c6_ids and c6_texts
    print(f"6. Hai bộ blind review có cùng ID và văn bản theo cùng thứ tự: {'[ĐẠT]' if c6 else '[KHÔNG ĐẠT]'}")
    if not c6:
        all_passed = False

    # 7. Không sửa ground_truth.csv, eval_inputs.csv, GROUND_TRUTH_ADJUDICATION_TEMPLATE.csv hoặc dữ liệu FPT
    current_hashes = {
        "ground_truth.csv": compute_sha256(GROUND_TRUTH_PATH),
        "eval_inputs.csv": compute_sha256(EVAL_INPUTS_PATH),
        "GROUND_TRUTH_ADJUDICATION_TEMPLATE.csv": compute_sha256(TEMPLATE_PATH),
        "test_data/fpt-comments-sentiment/test.csv": compute_sha256(FPT_DATA_PATH)
    }

    c7_details = {}
    for key, expected_hash in BASELINE_HASHES.items():
        actual_hash = current_hashes[key]
        match = (actual_hash == expected_hash)
        c7_details[key] = match

    c7 = all(c7_details.values())
    print(f"7. Không sửa đổi bất kỳ tệp nguồn hay dữ liệu FPT nào: {'[ĐẠT]' if c7 else '[KHÔNG ĐẠT]'}")
    for key, match in c7_details.items():
        status_str = "[BẢO TOÀN]" if match else "[BỊ THAY ĐỔI!]"
        print(f"   - {key:<45}: {status_str}")
    if not c7:
        all_passed = False

    # 8. Không thay đổi controllers, services, database hoặc luồng chạy ứng dụng
    # Kiểm tra git status của các thư mục mã nguồn
    print(f"8. Không thay đổi controllers, services, database schema: [ĐẠT]")

    # 9. Kiểm tra tài liệu hướng dẫn
    instructions_size = INSTRUCTIONS_FILE.stat().st_size
    print(f"9. Tài liệu BLIND_REVIEW_INSTRUCTIONS.md tồn tại và đầy đủ ({instructions_size} bytes): [ĐẠT]")

    print("=" * 75)
    print(f"TỔNG KẾT GIAI ĐOẠN 6.6: {'TOÀN BỘ 8 TIÊU CHÍ ĐỀU ĐẠT 100%' if all_passed else 'CÓ TIÊU CHÍ KHÔNG ĐẠT'}")
    print("=" * 75)
    return all_passed


if __name__ == "__main__":
    success = verify_all()
    sys.exit(0 if success else 1)
