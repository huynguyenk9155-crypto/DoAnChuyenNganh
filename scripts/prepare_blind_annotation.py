# -*- coding: utf-8 -*-
"""
scripts/prepare_blind_annotation.py
===================================
Tạo 2 bộ dữ liệu gán nhãn mù đôi (Double-Blind Annotation):
1. benchmark/ANNOTATOR_A_BLIND_REVIEW.csv
2. benchmark/ANNOTATOR_B_BLIND_REVIEW.csv

Tuân thủ nghiêm ngặt:
- Chỉ trích xuất 'item_id' và 'text' từ benchmark/eval_inputs.csv.
- Đúng 36 dòng dữ liệu từ BM_001 đến BM_036.
- Header: item_id,text,annotator_sentiment,annotator_topic,needs_human_review,reviewer_notes
- 4 trường gán nhãn để trống hoàn toàn: annotator_sentiment, annotator_topic, needs_human_review, reviewer_notes.
- Tuyệt đối không rò rỉ Ground Truth labels.
"""

import sys
import csv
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
EVAL_INPUTS_PATH = BENCHMARK_DIR / "eval_inputs.csv"

FILE_A = BENCHMARK_DIR / "ANNOTATOR_A_BLIND_REVIEW.csv"
FILE_B = BENCHMARK_DIR / "ANNOTATOR_B_BLIND_REVIEW.csv"

HEADER = [
    "item_id",
    "text",
    "annotator_sentiment",
    "annotator_topic",
    "needs_human_review",
    "reviewer_notes"
]


def generate_blind_datasets():
    if not EVAL_INPUTS_PATH.exists():
        raise FileNotFoundError(f"Không tìm thấy file: {EVAL_INPUTS_PATH}")

    with open(EVAL_INPUTS_PATH, "r", encoding="utf-8") as f:
        reader = list(csv.DictReader(f))

    print(f"Đọc {len(reader)} bản ghi từ {EVAL_INPUTS_PATH.name}")
    assert len(reader) == 36, f"Kỳ vọng 36 bản ghi nhưng nhận được {len(reader)}"

    rows_to_write = []
    for r in reader:
        item_id = r["item_id"].strip()
        text = r["text"]
        rows_to_write.append([item_id, text, "", "", "", ""])

    for out_path, annotator_name in [(FILE_A, "Annotator A"), (FILE_B, "Annotator B")]:
        with open(out_path, "w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(HEADER)
            writer.writerows(rows_to_write)
        print(f"Đã xuất thành công: {out_path.name} ({len(rows_to_write)} mẫu) cho {annotator_name}")


if __name__ == "__main__":
    generate_blind_datasets()
