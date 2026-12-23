# -*- coding: utf-8 -*-
"""
scripts/repair_and_verify_adjudication_template.py
===================================================
Script thực thi Giai đoạn 6.5:
1. Bước 1: Kiểm tra trước khi sửa (Pre-repair check) bằng Python csv parser.
2. Bước 2: Sửa có kiểm soát (Controlled repair) với backup an toàn.
3. Bước 3: Kiểm tra toàn diện sau sửa (Post-repair verification).

Tuân thủ nghiêm ngặt:
- Không chỉnh sửa ground_truth.csv, eval_inputs.csv hoặc dữ liệu FPT.
- Không thay đổi nhãn gốc và không tự phê duyệt Ground Truth.
- Không import main.py, không chạy Flask, không kết nối DB, không gọi AI API.
"""

import sys
import os
import csv
import hashlib
import shutil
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
BACKUP_PATH = BENCHMARK_DIR / "GROUND_TRUTH_ADJUDICATION_TEMPLATE.csv.bak"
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
    """Tính SHA256 checksum của file."""
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def run_pre_repair_check() -> bool:
    """Bước 1: Kiểm tra trước khi sửa."""
    print("=" * 70)
    print("BƯỚC 1: KIỂM TRA TRƯỚC KHI SỬA (PRE-REPAIR CHECK)")
    print("=" * 70)

    if not TEMPLATE_PATH.exists():
        print(f"[LỖI] File không tồn tại: {TEMPLATE_PATH}")
        return False

    with open(TEMPLATE_PATH, "r", encoding="utf-8") as f:
        reader = csv.reader(f)
        rows = [row for row in reader if row]

    if not rows:
        print("[LỖI] File template rỗng!")
        return False

    header = rows[0]
    data_rows = rows[1:]

    print(f"1. Header đọc được ({len(header)} cột):")
    print(f"   {header}")
    header_match = (header == EXPECTED_HEADER)
    print(f"   Khớp với header kỳ vọng (13 cột): {header_match}")

    print(f"\n2. Tổng số dòng dữ liệu: {len(data_rows)} dòng (kỳ vọng 36)")
    field_counts = [len(r) for r in data_rows]
    field_counts_set = set(field_counts)
    print(f"   Tập số lượng trường trong các dòng dữ liệu: {field_counts_set}")

    # In ra cấu trúc ít nhất 3 dòng: BM_001, BM_018/BM_019, BM_036
    sample_indices = [0, len(data_rows) // 2, len(data_rows) - 1]
    print("\n3. Cấu trúc chi tiết của 3 dòng mẫu:")
    for idx in sample_indices:
        r = data_rows[idx]
        print(f"\n   --- Mẫu index {idx} ({r[0] if r else 'EMPTY'}) ---")
        print(f"   Số trường: {len(r)}")
        for i, val in enumerate(r):
            col_name = header[i] if i < len(header) else f"<EXTRA_COL_{i}>"
            print(f"     [{i:02d}] {col_name:<25}: {repr(val)}")
        if len(r) < len(header):
            for i in range(len(r), len(header)):
                print(f"     [{i:02d}] {header[i]:<25}: <MISSING_FIELD>")

    # Đối chiếu vị trí thực tế của 'PendingReview'
    print("\n4. Đối chiếu vị trí thực tế của 'PendingReview':")
    pending_positions = {}
    for idx, r in enumerate(data_rows):
        item_id = r[0] if r else f"row_{idx}"
        if "PendingReview" in r:
            pos = r.index("PendingReview")
            pending_positions.setdefault(pos, []).append(item_id)
        else:
            pending_positions.setdefault("NOT_FOUND", []).append(item_id)

    expected_pos = EXPECTED_HEADER.index("decision_status")
    print(f"   Vị trí kỳ vọng của 'decision_status': Cột index {expected_pos} ('{EXPECTED_HEADER[expected_pos]}')")
    for pos, ids in pending_positions.items():
        if isinstance(pos, int) and pos < len(header):
            col_at_pos = header[pos]
            print(f"   Thực tế: {len(ids)} dòng có 'PendingReview' tại index {pos} ('{col_at_pos}')")
        else:
            print(f"   Thực tế: {len(ids)} dòng có vị trí {pos}")

    # Xác nhận lỗi
    is_shifted = (
        len(header) == 13
        and field_counts_set == {12}
        and len(data_rows) == 36
        and 9 in pending_positions
        and len(pending_positions[9]) == 36
    )

    if is_shifted:
        print("\n[KẾT LUẬN BƯỚC 1] XÁC NHẬN CHÍNH XÁC LỖI LỆCH CỘT ĐÃ ĐƯỢC BÁO CÁO:")
        print(" - Header có 13 cột, nhưng 36 dòng dữ liệu chỉ có 12 trường (thiếu 1 trường).")
        print(" - 'PendingReview' đang nằm ở cột index 09 ('final_topic') thay vì index 10 ('decision_status').")
        print(" - Cột index 10 ('decision_status') đang bị rỗng.")
        print(" - Cột index 12 ('reviewer_notes') hoàn toàn bị thiếu trên tất cả 36 dòng.")
        return True
    else:
        print("\n[CẢNH BÁO BƯỚC 1] Tệp hiện tại KHÔNG khớp mô tả lỗi. Dừng sửa để bảo toàn dữ liệu!")
        return False


def run_controlled_repair():
    """Bước 2: Sửa có kiểm soát."""
    print("\n" + "=" * 70)
    print("BƯỚC 2: TIẾN HÀNH SỬA CÓ KIỂM SOÁT (CONTROLLED REPAIR)")
    print("=" * 70)

    # 1. Tạo bản sao lưu template trước khi ghi
    print(f"1. Tạo bản sao lưu tại: {BACKUP_PATH}")
    shutil.copy2(TEMPLATE_PATH, BACKUP_PATH)
    orig_backup_hash = compute_sha256(BACKUP_PATH)
    print(f"   SHA256 bản sao lưu: {orig_backup_hash}")

    # 2. Đọc file CSV bằng csv.reader
    print("2. Đọc CSV bằng csv.reader")
    with open(TEMPLATE_PATH, "r", encoding="utf-8") as f:
        reader = csv.reader(f)
        raw_rows = [row for row in reader if row]

    header = raw_rows[0]
    data_rows = raw_rows[1:]

    # 3. Chuẩn hóa từng dòng dữ liệu:
    # item_id: row[0]
    # original_sentiment: row[1]
    # original_topic: row[2]
    # annotator_a_sentiment: ""
    # annotator_a_topic: ""
    # annotator_b_sentiment: ""
    # annotator_b_topic: ""
    # disagreement: ""
    # final_sentiment: ""
    # final_topic: ""
    # decision_status: "PendingReview"
    # decision_rationale: ""
    # reviewer_notes: ""
    repaired_rows = []
    for idx, row in enumerate(data_rows):
        item_id = row[0].strip()
        orig_sent = row[1].strip()
        orig_topic = row[2].strip()

        new_row = [
            item_id,
            orig_sent,
            orig_topic,
            "",  # annotator_a_sentiment
            "",  # annotator_a_topic
            "",  # annotator_b_sentiment
            "",  # annotator_b_topic
            "",  # disagreement
            "",  # final_sentiment
            "",  # final_topic
            "PendingReview",  # decision_status
            "",  # decision_rationale
            ""   # reviewer_notes
        ]
        assert len(new_row) == 13, f"Dòng {idx} không đủ 13 trường"
        repaired_rows.append(new_row)

    print(f"3. Đã cấu trúc lại {len(repaired_rows)} dòng dữ liệu với chính xác 13 trường.")

    # Ghi lại template với csv.writer
    with open(TEMPLATE_PATH, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(EXPECTED_HEADER)
        writer.writerows(repaired_rows)

    repaired_hash = compute_sha256(TEMPLATE_PATH)
    print(f"4. Đã ghi đè file template an toàn. SHA256 mới: {repaired_hash}")


def run_post_repair_verification(hashes_before: dict) -> bool:
    """Bước 3: Kiểm tra toàn diện sau sửa."""
    print("\n" + "=" * 70)
    print("BƯỚC 3: KIỂM TRA TOÀN DIỆN SAU SỬA (POST-REPAIR VERIFICATION)")
    print("=" * 70)

    all_passed = True

    # Đọc lại bằng csv module
    with open(TEMPLATE_PATH, "r", encoding="utf-8") as f:
        reader = csv.reader(f)
        rows = [row for row in reader if row]

    header = rows[0]
    data_rows = rows[1:]

    # Kiểm tra 1: Header có đúng 13 cột
    c1 = (header == EXPECTED_HEADER and len(header) == 13)
    print(f"1. Header có đúng 13 cột: {'[ĐẠT]' if c1 else '[KHÔNG ĐẠT]'}")
    if not c1:
        all_passed = False

    # Kiểm tra 2: Đúng 36 dòng dữ liệu, ID duy nhất từ BM_001 đến BM_036
    ids = [r[0] for r in data_rows]
    expected_ids = [f"BM_{i:03d}" for i in range(1, 37)]
    c2_count = (len(data_rows) == 36)
    c2_unique = (len(set(ids)) == 36)
    c2_ids = (ids == expected_ids)
    c2 = c2_count and c2_unique and c2_ids
    print(f"2. Có đúng 36 dòng, ID duy nhất BM_001 -> BM_036: {'[ĐẠT]' if c2 else '[KHÔNG ĐẠT]'}")
    if not c2:
        all_passed = False

    # Kiểm tra 3: Mỗi dòng có đúng 13 trường
    counts = {len(r) for r in data_rows}
    c3 = (counts == {13})
    print(f"3. Mỗi dòng có đúng 13 trường: {'[ĐẠT]' if c3 else '[KHÔNG ĐẠT]'} (Tập số trường: {counts})")
    if not c3:
        all_passed = False

    # Đọc bằng DictReader để kiểm tra ngữ nghĩa các cột
    with open(TEMPLATE_PATH, "r", encoding="utf-8") as f:
        dict_reader = list(csv.DictReader(f))

    # Kiểm tra 4: decision_status của cả 36 dòng là PendingReview
    c4 = all(r["decision_status"] == "PendingReview" for r in dict_reader)
    print(f"4. decision_status của cả 36 dòng là 'PendingReview': {'[ĐẠT]' if c4 else '[KHÔNG ĐẠT]'}")
    if not c4:
        all_passed = False

    # Kiểm tra 5: Các trường người duyệt đều trống
    empty_checks = {}
    for col in EMPTY_FIELDS:
        all_empty = all(r[col] == "" for r in dict_reader)
        empty_checks[col] = all_empty
    c5 = all(empty_checks.values())
    print(f"5. Tất cả 9 trường người duyệt đều trống: {'[ĐẠT]' if c5 else '[KHÔNG ĐẠT]'}")
    for col, res in empty_checks.items():
        if not res:
            print(f"   - Cột {col} không trống!")
            all_passed = False

    # Kiểm tra 6: Hai trường nhãn gốc vẫn khớp với ground_truth.csv
    with open(GROUND_TRUTH_PATH, "r", encoding="utf-8") as f:
        gt_reader = list(csv.DictReader(f))
    gt_map = {r["item_id"]: (r["expected_sentiment"], r["expected_topic"]) for r in gt_reader}
    template_labels = {r["item_id"]: (r["original_sentiment"], r["original_topic"]) for r in dict_reader}

    label_mismatches = []
    for item_id, labels in template_labels.items():
        if item_id not in gt_map or gt_map[item_id] != labels:
            label_mismatches.append((item_id, labels, gt_map.get(item_id)))

    c6 = (len(label_mismatches) == 0)
    print(f"6. Hai trường nhãn gốc khớp 100% với ground_truth.csv: {'[ĐẠT]' if c6 else '[KHÔNG ĐẠT]'}")
    if not c6:
        print(f"   Sai lệch nhãn: {label_mismatches}")
        all_passed = False

    # Kiểm tra 7: ID vẫn khớp với eval_inputs.csv
    with open(EVAL_INPUTS_PATH, "r", encoding="utf-8") as f:
        eval_reader = list(csv.DictReader(f))
    eval_ids = [r["item_id"] for r in eval_reader]
    c7 = (ids == eval_ids)
    print(f"7. ID khớp 100% theo thứ tự với eval_inputs.csv: {'[ĐẠT]' if c7 else '[KHÔNG ĐẠT]'}")
    if not c7:
        all_passed = False

    # Kiểm tra 8: Bất biến của ground_truth.csv, eval_inputs.csv, FPT dataset
    hashes_after = {
        "ground_truth.csv": compute_sha256(GROUND_TRUTH_PATH),
        "eval_inputs.csv": compute_sha256(EVAL_INPUTS_PATH),
        "fpt_dataset/test.csv": compute_sha256(FPT_DATA_PATH)
    }

    c8_gt = (hashes_before["ground_truth.csv"] == hashes_after["ground_truth.csv"])
    c8_eval = (hashes_before["eval_inputs.csv"] == hashes_after["eval_inputs.csv"])
    c8_fpt = (hashes_before["fpt_dataset/test.csv"] == hashes_after["fpt_dataset/test.csv"])
    c8 = c8_gt and c8_eval and c8_fpt

    print(f"8. Bất biến tuyệt đối của các tệp nguồn:")
    print(f"   - ground_truth.csv: {'[BẢO TOÀN]' if c8_gt else '[BỊ ĐỔI]'}")
    print(f"   - eval_inputs.csv: {'[BẢO TOÀN]' if c8_eval else '[BỊ ĐỔI]'}")
    print(f"   - FPT dataset test.csv: {'[BẢO TOÀN]' if c8_fpt else '[BỊ ĐỔI]'}")
    if not c8:
        all_passed = False

    print("\n9. In lại cấu trúc 3 dòng mẫu sau sửa:")
    for idx in [0, len(dict_reader) // 2, len(dict_reader) - 1]:
        r = dict_reader[idx]
        print(f"\n   --- Mẫu index {idx} ({r['item_id']}) ---")
        for k, v in r.items():
            print(f"     {k:<25}: {repr(v)}")

    return all_passed


def main():
    hashes_before = {
        "ground_truth.csv": compute_sha256(GROUND_TRUTH_PATH),
        "eval_inputs.csv": compute_sha256(EVAL_INPUTS_PATH),
        "fpt_dataset/test.csv": compute_sha256(FPT_DATA_PATH)
    }

    print("Khởi chạy kiểm tra và sửa cấu trúc Template Ground Truth...")
    is_error_confirmed = run_pre_repair_check()
    if not is_error_confirmed:
        print("[DỪNG] Không tiến hành sửa do kiểm tra trước sửa không khớp lỗi.")
        sys.exit(1)

    run_controlled_repair()

    verification_ok = run_post_repair_verification(hashes_before)
    if verification_ok:
        print("\n" + "=" * 70)
        print("KẾT QUẢ CUỐI CÙNG: TẤT CẢ CÁC ĐIỀU KIỆN ĐỀU ĐẠT 100%!")
        print("=" * 70)
        sys.exit(0)
    else:
        print("\n" + "=" * 70)
        print("[LỖI] CÓ ĐIỀU KIỆN KIỂM TRA KHÔNG ĐẠT!")
        print("=" * 70)
        sys.exit(2)


if __name__ == "__main__":
    main()
