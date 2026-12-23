# -*- coding: utf-8 -*-
"""
scripts/verify_fpt_dataset.py
=============================
Module và CLI kiểm tra, thẩm định tệp dữ liệu FPT Comments Sentiment.
Tuân thủ nghiêm ngặt các nguyên tắc an toàn:
1. Chỉ đọc (READ-ONLY), xử lý dữ liệu hoàn toàn trong RAM.
2. Không kết nối CSDL SQL Server, không import main.py, không chạy Flask.
3. Không gọi bất kỳ API bên ngoài nào (Gemini, Apify,...).
4. Tách biệt hoàn toàn nội dung văn bản (đầu vào dự đoán AI) và nhãn Ground Truth.
5. Giữ nguyên mã số nhãn thô (Sentiment 0-3, Classification 0-9), không tự ý ánh xạ
   khi chưa có codebook chính thức.
"""

import sys
import io
import os
import argparse
import json
from pathlib import Path
from typing import Dict, List, Tuple, Any, Union, Optional
import pandas as pd

# Thiết lập encoding UTF-8 cho console Windows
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

# Định nghĩa tập nhãn hợp lệ theo đặc tả
REQUIRED_COLUMNS = {"Text", "Sentiment", "Classification"}
VALID_SENTIMENT_VALUES = {0, 1, 2, 3}
VALID_CLASSIFICATION_VALUES = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9}


class FPTDatasetValidationResult:
    """Cấu trúc dữ liệu chứa kết quả kiểm tra chất lượng tệp CSV."""

    def __init__(self):
        self.total_records: int = 0
        self.valid_records: int = 0
        self.empty_text_records: int = 0
        self.duplicate_records: int = 0
        self.duplicate_texts: int = 0
        self.invalid_sentiment_records: int = 0
        self.invalid_classification_records: int = 0
        self.sentiment_distribution: Dict[int, int] = {}
        self.classification_distribution: Dict[int, int] = {}
        self.issues: List[str] = []
        self.is_valid: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return {
            "is_valid": self.is_valid,
            "total_records": self.total_records,
            "valid_records": self.valid_records,
            "empty_text_records": self.empty_text_records,
            "duplicate_records": self.duplicate_records,
            "duplicate_texts": self.duplicate_texts,
            "invalid_sentiment_records": self.invalid_sentiment_records,
            "invalid_classification_records": self.invalid_classification_records,
            "sentiment_distribution": self.sentiment_distribution,
            "classification_distribution": self.classification_distribution,
            "issues": self.issues
        }


def load_and_validate_fpt_csv(
    file_input: Union[str, Path, io.StringIO, io.BytesIO]
) -> Tuple[pd.DataFrame, FPTDatasetValidationResult]:
    """
    Đọc và kiểm tra tính hợp lệ của tệp CSV FPT Comments Sentiment.
    
    Args:
        file_input: Đường dẫn tệp CSV hoặc đối tượng stream (BytesIO/StringIO).
        
    Returns:
        Tuple (DataFrame đã được làm sạch nhẹ, FPTDatasetValidationResult).
        
    Raises:
        FileNotFoundError: Nếu tệp đường dẫn không tồn tại.
        ValueError: Nếu tệp thiếu các cột bắt buộc.
    """
    result = FPTDatasetValidationResult()

    # 1. Kiểm tra sự tồn tại của tệp (nếu là đường dẫn)
    if isinstance(file_input, (str, Path)):
        path_obj = Path(file_input)
        if not path_obj.exists():
            raise FileNotFoundError(f"Không tìm thấy file dataset tại đường dẫn: {path_obj.resolve()}")
        # Đọc CSV với encoding UTF-8 an toàn
        try:
            df = pd.read_csv(path_obj, encoding="utf-8")
        except UnicodeDecodeError:
            df = pd.read_csv(path_obj, encoding="utf-8-sig")
    else:
        # Nếu là stream bộ nhớ
        df = pd.read_csv(file_input)

    # 2. Xác thực các cột bắt buộc
    columns_set = set(df.columns)
    missing_columns = REQUIRED_COLUMNS - columns_set
    if missing_columns:
        err_msg = f"Dataset thiếu các cột bắt buộc: {sorted(list(missing_columns))}. Các cột hiện có: {list(df.columns)}"
        result.issues.append(err_msg)
        result.is_valid = False
        raise ValueError(err_msg)

    result.total_records = len(df)

    # 3. Kiểm tra dữ liệu rỗng ở cột Text
    null_texts_mask = df["Text"].isna()
    whitespace_mask = df["Text"].dropna().astype(str).str.strip() == ""
    empty_indices = set(df[null_texts_mask].index).union(set(df.loc[whitespace_mask.index[whitespace_mask]].index))
    result.empty_text_records = len(empty_indices)
    if result.empty_text_records > 0:
        result.issues.append(f"Phát hiện {result.empty_text_records} bản ghi có nội dung Text rỗng hoặc chỉ chứa khoảng trắng.")

    # 4. Kiểm tra bản ghi trùng lặp
    exact_duplicates = df.duplicated().sum()
    text_duplicates = df.duplicated(subset=["Text"]).sum()
    result.duplicate_records = int(exact_duplicates)
    result.duplicate_texts = int(text_duplicates)
    if result.duplicate_records > 0:
        result.issues.append(f"Phát hiện {result.duplicate_records} bản ghi trùng lặp hoàn toàn (cả Text, Sentiment, Classification).")

    # 5. Kiểm tra tính hợp lệ của nhãn Sentiment (phải là số nguyên trong {0, 1, 2, 3})
    invalid_sent_mask = ~df["Sentiment"].isin(VALID_SENTIMENT_VALUES)
    result.invalid_sentiment_records = int(invalid_sent_mask.sum())
    if result.invalid_sentiment_records > 0:
        invalid_vals = df.loc[invalid_sent_mask, "Sentiment"].unique().tolist()
        result.issues.append(f"Phát hiện {result.invalid_sentiment_records} bản ghi có Sentiment ngoài phạm vi [0, 3]: {invalid_vals}")

    # 6. Kiểm tra tính hợp lệ của nhãn Classification (phải là số nguyên trong {0..9})
    invalid_class_mask = ~df["Classification"].isin(VALID_CLASSIFICATION_VALUES)
    result.invalid_classification_records = int(invalid_class_mask.sum())
    if result.invalid_classification_records > 0:
        invalid_c_vals = df.loc[invalid_class_mask, "Classification"].unique().tolist()
        result.issues.append(f"Phát hiện {result.invalid_classification_records} bản ghi có Classification ngoài phạm vi [0, 9]: {invalid_c_vals}")

    # Đếm phân bố các nhãn hợp lệ
    sentiment_counts = df["Sentiment"].value_counts().to_dict()
    result.sentiment_distribution = {int(k): int(v) for k, v in sorted(sentiment_counts.items())}

    classification_counts = df["Classification"].value_counts().to_dict()
    result.classification_distribution = {int(k): int(v) for k, v in sorted(classification_counts.items())}

    # Đánh giá số bản ghi hợp lệ hoàn toàn
    valid_mask = (~null_texts_mask) & (~df.index.isin(empty_indices)) & (~invalid_sent_mask) & (~invalid_class_mask)
    result.valid_records = int(valid_mask.sum())
    
    if result.empty_text_records > 0 or result.invalid_sentiment_records > 0 or result.invalid_classification_records > 0:
        result.is_valid = False

    return df, result


def extract_unlabeled_inputs(df: pd.DataFrame) -> List[Dict[str, Any]]:
    """
    Tách nội dung bình luận để làm đầu vào cho mô hình AI / pipeline phân tích.
    TUYỆT ĐỐI KHÔNG chứa nhãn Ground Truth (Sentiment, Classification).
    
    Returns:
        Danh sách dict chỉ có:
        [
            {"item_id": "FPT_00001", "text": "nội dung bình luận..."},
            ...
        ]
    """
    unlabeled_inputs = []
    for idx, row in df.iterrows():
        text_val = "" if pd.isna(row.get("Text")) else str(row.get("Text")).strip()
        item = {
            "item_id": f"FPT_{idx + 1:05d}",
            "text": text_val
        }
        # Kiểm tra phòng thủ: Chắc chắn không có bất kỳ nhãn nào lọt vào
        assert "sentiment" not in item and "Sentiment" not in item
        assert "classification" not in item and "Classification" not in item
        unlabeled_inputs.append(item)
    return unlabeled_inputs


def extract_ground_truth(df: pd.DataFrame) -> List[Dict[str, Any]]:
    """
    Tách riêng nhãn Ground Truth dùng cho bộ kiểm thử đánh giá độc lập (Evaluation Harness).
    BẢO TOÀN NGUYÊN VẸN MÃ SỐ NHÃN THÔ (0-3 và 0-9), KHÔNG TỰ Ý ÁNH XẠ CHUỖI.
    
    Returns:
        Danh sách dict chứa nhãn kiểm chứng:
        [
            {"item_id": "FPT_00001", "raw_sentiment": 1, "raw_classification": 2},
            ...
        ]
    """
    ground_truth = []
    for idx, row in df.iterrows():
        gt = {
            "item_id": f"FPT_{idx + 1:05d}",
            "raw_sentiment": int(row.get("Sentiment")) if pd.notna(row.get("Sentiment")) and isinstance(row.get("Sentiment"), (int, float)) else row.get("Sentiment"),
            "raw_classification": int(row.get("Classification")) if pd.notna(row.get("Classification")) and isinstance(row.get("Classification"), (int, float)) else row.get("Classification")
        }
        ground_truth.append(gt)
    return ground_truth


def print_validation_report(csv_path: str, result: FPTDatasetValidationResult, sample_df: Optional[pd.DataFrame] = None):
    """In báo cáo thẩm định dataset ra console một cách trực quan."""
    print("=" * 70)
    print(" BÁO CÁO THẨM ĐỊNH DATASET FPT COMMENTS SENTIMENT (READ-ONLY)")
    print("=" * 70)
    print(f"Đường dẫn file:       {csv_path}")
    print(f"Tổng số bản ghi:      {result.total_records:,}")
    print(f"Bản ghi hợp lệ:       {result.valid_records:,} ({(result.valid_records/result.total_records*100):.2f}%)" if result.total_records else "Bản ghi hợp lệ: 0")
    print(f"Bình luận trống:      {result.empty_text_records:,}")
    print(f"Bản ghi trùng hoàn toàn: {result.duplicate_records:,}")
    print(f"Bình luận trùng lặp text: {result.duplicate_texts:,}")
    print(f"Sentiment sai miền:   {result.invalid_sentiment_records:,}")
    print(f"Classification sai miền: {result.invalid_classification_records:,}")
    print(f"Trạng thái tổng thể:  {'[ĐẠT CHUẨN]' if result.is_valid else '[CẦN LƯU Ý / CÓ DỮ LIỆU LỖI]'}")
    
    print("\n--- PHÂN BỐ NHÃN CẢM XÚC THÔ (SENTIMENT 0-3) ---")
    for s_code, cnt in result.sentiment_distribution.items():
        pct = (cnt / result.total_records * 100) if result.total_records else 0
        print(f"  Mã {s_code}: {cnt:>6,} bản ghi ({pct:>5.2f}%)")

    print("\n--- PHÂN BỐ NHÃN CHỦ ĐỀ THÔ (CLASSIFICATION 0-9) ---")
    for c_code, cnt in result.classification_distribution.items():
        pct = (cnt / result.total_records * 100) if result.total_records else 0
        print(f"  Mã {c_code}: {cnt:>6,} bản ghi ({pct:>5.2f}%)")

    if result.issues:
        print("\n--- CÁC VẤN ĐỀ GHI NHẬN ---")
        for i, issue in enumerate(result.issues, 1):
            print(f"  {i}. {issue}")

    if sample_df is not None and not sample_df.empty:
        print("\n--- 5 BẢN GHI MẪU (ĐẦU VÀO) ---")
        for idx, row in sample_df.head(5).iterrows():
            txt = str(row['Text'])
            snippet = (txt[:75] + '...') if len(txt) > 75 else txt
            print(f"  [#{idx+1:04d}] Sent={row['Sentiment']} | Class={row['Classification']} | Text: {snippet}")

    print("=" * 70)


def main():
    default_dataset_path = Path(__file__).resolve().parents[1] / "test_data" / "fpt-comments-sentiment" / "test.csv"
    
    parser = argparse.ArgumentParser(
        description="Kiểm tra và thẩm định dataset FPT Comments Sentiment trong RAM (Read-Only)."
    )
    parser.add_argument(
        "--csv-path",
        type=str,
        default=str(default_dataset_path) if default_dataset_path.exists() else None,
        help="Đường dẫn đến file CSV cần thẩm định (Mặc định: test_data/fpt-comments-sentiment/test.csv nếu có)"
    )
    parser.add_argument(
        "--output-json",
        type=str,
        default=None,
        help="Đường dẫn lưu kết quả thẩm định dưới dạng tệp JSON (Tùy chọn)"
    )

    args = parser.parse_args()

    if not args.csv_path:
        print("LỖI: Chưa chỉ định đường dẫn file CSV. Vui lòng truyền tham số --csv-path <duong_dan_file_csv>")
        sys.exit(1)

    try:
        df, result = load_and_validate_fpt_csv(args.csv_path)
        print_validation_report(args.csv_path, result, df)

        if args.output_json:
            with open(args.output_json, "w", encoding="utf-8") as f:
                json.dump(result.to_dict(), f, ensure_ascii=False, indent=2)
            print(f"\nĐã xuất kết quả kiểm tra ra: {args.output_json}")

    except Exception as e:
        print(f"\n[THẤT BẠI] Lỗi khi xử lý file CSV: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
