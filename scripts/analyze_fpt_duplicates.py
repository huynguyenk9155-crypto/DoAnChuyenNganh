# -*- coding: utf-8 -*-
"""
scripts/analyze_fpt_duplicates.py
=================================
Script độc lập phân tích chuyên sâu các bản ghi trùng lặp trong dataset FPT Comments Sentiment.

Chức năng:
1. Đọc file CSV trong RAM (chế độ READ-ONLY), không sửa hay xóa dữ liệu gốc.
2. Thống kê:
   - Số dòng trùng hoàn toàn (tất cả các cột Text, Sentiment, Classification trùng nhau).
   - Số nhóm nội dung Text trùng nhau.
   - Kiểm tra tính nhất quán nhãn trong từng nhóm (Sentiment và Classification có đồng nhất không).
   - Số nhóm trùng nội dung nhưng mâu thuẫn nhãn (khác Sentiment hoặc khác Classification).
3. Xuất báo cáo JSON chi tiết kèm chỉ số dòng (line numbers 1-indexed) để phục vụ kiểm tra thủ công.
4. Giữ nguyên mã số nhãn thô (0-3 và 0-9), không tự ý mapping hay suy diễn ý nghĩa.

Tuân thủ an toàn:
- Không import main.py, không chạy Flask, không kết nối CSDL, không gọi AI API.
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

REQUIRED_COLUMNS = {"Text", "Sentiment", "Classification"}


class DuplicateGroupDetail:
    """Chi tiết về một nhóm các bình luận có nội dung Text trùng lặp."""

    def __init__(
        self,
        group_id: int,
        text: str,
        occurrence_count: int,
        is_consistent: bool,
        unique_sentiments: List[int],
        unique_classifications: List[int],
        conflict_type: Optional[str],
        occurrences: List[Dict[str, Any]]
    ):
        self.group_id = group_id
        self.text = text
        self.occurrence_count = occurrence_count
        self.is_consistent = is_consistent
        self.unique_sentiments = unique_sentiments
        self.unique_classifications = unique_classifications
        self.conflict_type = conflict_type  # None, "Sentiment", "Classification", "Both"
        self.occurrences = occurrences

    def to_dict(self) -> Dict[str, Any]:
        return {
            "group_id": self.group_id,
            "text": self.text,
            "occurrence_count": self.occurrence_count,
            "is_consistent": self.is_consistent,
            "conflict_type": self.conflict_type,
            "unique_sentiments": self.unique_sentiments,
            "unique_classifications": self.unique_classifications,
            "occurrences": self.occurrences
        }


class DuplicateAnalysisReport:
    """Báo cáo tổng hợp toàn diện về các bản ghi trùng lặp trong dataset."""

    def __init__(self):
        self.total_rows: int = 0
        self.unique_texts: int = 0
        self.exact_duplicate_rows: int = 0          # Số dòng trùng lặp hoàn toàn dư thừa (df.duplicated())
        self.exact_duplicate_total_rows: int = 0    # Tổng số dòng thuộc các bản ghi trùng hoàn toàn (keep=False)
        self.duplicate_text_groups_count: int = 0   # Số nhóm nội dung Text xuất hiện > 1 lần
        self.consistent_groups_count: int = 0       # Nhóm có nhãn hoàn toàn nhất quán
        self.conflicting_groups_count: int = 0      # Nhóm có nhãn mâu thuẫn
        self.conflicting_sentiment_only: int = 0    # Chỉ mâu thuẫn nhãn Sentiment
        self.conflicting_classification_only: int = 0  # Chỉ mâu thuẫn nhãn Classification
        self.conflicting_both: int = 0              # Mâu thuẫn cả Sentiment và Classification
        self.groups: List[DuplicateGroupDetail] = []
        self.source_path: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "source_path": self.source_path,
            "summary": {
                "total_rows": self.total_rows,
                "unique_texts": self.unique_texts,
                "exact_duplicate_rows_surplus": self.exact_duplicate_rows,
                "exact_duplicate_total_occurrences": self.exact_duplicate_total_rows,
                "duplicate_text_groups_count": self.duplicate_text_groups_count,
                "consistent_groups_count": self.consistent_groups_count,
                "conflicting_groups_count": self.conflicting_groups_count,
                "conflicting_breakdown": {
                    "sentiment_only": self.conflicting_sentiment_only,
                    "classification_only": self.conflicting_classification_only,
                    "both_sentiment_and_classification": self.conflicting_both
                }
            },
            "duplicate_groups": [g.to_dict() for g in self.groups]
        }


def analyze_duplicates(
    file_input: Union[str, Path, io.StringIO, io.BytesIO],
    strip_text: bool = False
) -> DuplicateAnalysisReport:
    """
    Phân tích các bản ghi trùng lặp trong tệp CSV FPT Comments.

    Args:
        file_input: Đường dẫn file CSV hoặc stream in-memory.
        strip_text: Nếu True, loại bỏ khoảng trắng đầu/cuối chuỗi Text khi nhóm. Mặc định False.

    Returns:
        DuplicateAnalysisReport chứa thống kê tổng quát và danh sách từng nhóm trùng.

    Raises:
        FileNotFoundError: Nếu tệp đường dẫn không tồn tại.
        ValueError: Nếu tệp thiếu các cột bắt buộc.
    """
    report = DuplicateAnalysisReport()

    # 1. Nạp dữ liệu an toàn
    if isinstance(file_input, (str, Path)):
        path_obj = Path(file_input)
        if not path_obj.exists():
            raise FileNotFoundError(f"Không tìm thấy file dataset: {path_obj.resolve()}")
        report.source_path = str(path_obj.resolve())
        try:
            df = pd.read_csv(path_obj, encoding="utf-8")
        except UnicodeDecodeError:
            df = pd.read_csv(path_obj, encoding="utf-8-sig")
    else:
        report.source_path = "<in-memory-stream>"
        df = pd.read_csv(file_input)

    # 2. Kiểm tra cột bắt buộc
    missing_cols = REQUIRED_COLUMNS - set(df.columns)
    if missing_cols:
        raise ValueError(f"Dataset thiếu cột bắt buộc: {sorted(list(missing_cols))}")

    report.total_rows = len(df)
    if report.total_rows == 0:
        return report

    # 3. Tính toán dòng trùng hoàn toàn (tất cả 3 cột Text, Sentiment, Classification)
    exact_dup_mask_extra = df.duplicated(subset=["Text", "Sentiment", "Classification"])
    exact_dup_mask_all = df.duplicated(subset=["Text", "Sentiment", "Classification"], keep=False)
    report.exact_duplicate_rows = int(exact_dup_mask_extra.sum())
    report.exact_duplicate_total_rows = int(exact_dup_mask_all.sum())

    # Tạo cột group_key để gom nhóm
    if strip_text:
        group_series = df["Text"].fillna("").astype(str).str.strip()
    else:
        group_series = df["Text"].fillna("").astype(str)

    report.unique_texts = int(group_series.nunique())

    # 4. Gom nhóm theo nội dung Text
    # Gắn thêm chỉ số dòng thực tế trong file CSV (1-indexed, header ở dòng 1 -> dòng dữ liệu bắt đầu từ dòng 2)
    df_with_meta = df.copy()
    df_with_meta["_csv_line_number"] = df_with_meta.index + 2
    df_with_meta["_row_index"] = df_with_meta.index
    df_with_meta["_group_key"] = group_series

    grouped = df_with_meta.groupby("_group_key", sort=False)

    group_id_counter = 1
    for key_text, group_df in grouped:
        occ_count = len(group_df)
        if occ_count <= 1:
            continue  # Bỏ qua các bình luận xuất hiện duy nhất 1 lần

        report.duplicate_text_groups_count += 1

        # Trích xuất nhãn Sentiment và Classification trong nhóm
        # Ép kiểu an toàn sang Python native int
        unique_sents = []
        for s in group_df["Sentiment"].dropna().unique():
            val = s.item() if hasattr(s, 'item') else s
            try:
                unique_sents.append(int(val))
            except (ValueError, TypeError):
                unique_sents.append(val)
        unique_sents = sorted(list(set(unique_sents)))

        unique_classes = []
        for c in group_df["Classification"].dropna().unique():
            val = c.item() if hasattr(c, 'item') else c
            try:
                unique_classes.append(int(val))
            except (ValueError, TypeError):
                unique_classes.append(val)
        unique_classes = sorted(list(set(unique_classes)))

        # Kiểm tra tính nhất quán nhãn
        sent_consistent = (len(unique_sents) == 1)
        class_consistent = (len(unique_classes) == 1)
        is_consistent = sent_consistent and class_consistent

        conflict_type = None
        if is_consistent:
            report.consistent_groups_count += 1
        else:
            report.conflicting_groups_count += 1
            if not sent_consistent and not class_consistent:
                conflict_type = "Both"
                report.conflicting_both += 1
            elif not sent_consistent:
                conflict_type = "Sentiment"
                report.conflicting_sentiment_only += 1
            else:
                conflict_type = "Classification"
                report.conflicting_classification_only += 1

        # Thu thập chi tiết từng lần xuất hiện (occurrences)
        occurrences = []
        for _, row in group_df.iterrows():
            s_raw = row["Sentiment"]
            c_raw = row["Classification"]
            s_clean = s_raw.item() if hasattr(s_raw, 'item') else s_raw
            c_clean = c_raw.item() if hasattr(c_raw, 'item') else c_raw
            try:
                s_final = int(s_clean)
            except (ValueError, TypeError):
                s_final = s_clean
            try:
                c_final = int(c_clean)
            except (ValueError, TypeError):
                c_final = c_clean

            occurrences.append({
                "csv_line_number": int(row["_csv_line_number"]),
                "row_index": int(row["_row_index"]),
                "raw_sentiment": s_final,
                "raw_classification": c_final
            })

        detail = DuplicateGroupDetail(
            group_id=group_id_counter,
            text=str(key_text),
            occurrence_count=occ_count,
            is_consistent=is_consistent,
            unique_sentiments=unique_sents,
            unique_classifications=unique_classes,
            conflict_type=conflict_type,
            occurrences=occurrences
        )
        report.groups.append(detail)
        group_id_counter += 1

    return report


def print_duplicate_report(report: DuplicateAnalysisReport, max_display_groups: int = 10):
    """In báo cáo phân tích trùng lặp chi tiết ra console."""
    print("=" * 75)
    print(" BÁO CÁO PHÂN TÍCH BẢN GHI TRÙNG LẶP DATASET FPT COMMENTS (READ-ONLY)")
    print("=" * 75)
    print(f"Tệp nguồn:                       {report.source_path}")
    print(f"Tổng số dòng trong CSV:          {report.total_rows:,}")
    print(f"Số lượng nội dung Text duy nhất: {report.unique_texts:,}")
    print(f"Số dòng trùng hoàn toàn (dư):    {report.exact_duplicate_rows:,}")
    print(f"Tổng số dòng liên quan trùng:    {report.exact_duplicate_total_rows:,}")
    print("-" * 75)
    print(f"Số nhóm nội dung trùng nhau:     {report.duplicate_text_groups_count:,}")
    print(f"  + Nhóm có nhãn NHẤT QUÁN:      {report.consistent_groups_count:,} ({report.consistent_groups_count / report.duplicate_text_groups_count * 100:.1f}%)" if report.duplicate_text_groups_count else "  + Nhóm có nhãn NHẤT QUÁN: 0")
    print(f"  + Nhóm có nhãn MÂU THUẪN:      {report.conflicting_groups_count:,} ({report.conflicting_groups_count / report.duplicate_text_groups_count * 100:.1f}%)" if report.duplicate_text_groups_count else "  + Nhóm có nhãn MÂU THUẪN: 0")
    if report.conflicting_groups_count > 0:
        print(f"      - Chỉ mâu thuẫn Sentiment:      {report.conflicting_sentiment_only}")
        print(f"      - Chỉ mâu thuẫn Classification: {report.conflicting_classification_only}")
        print(f"      - Mâu thuẫn cả 2 nhãn:          {report.conflicting_both}")
    print("=" * 75)

    if report.conflicting_groups_count > 0:
        print("\n[CẢNH BÁO] CÁC NHÓM MÂU THUẪN NHÃN (CẦN KIỂM TRA THỦ CÔNG):")
        conflicts = [g for g in report.groups if not g.is_consistent]
        for g in conflicts[:max_display_groups]:
            snippet = g.text[:60] + "..." if len(g.text) > 60 else g.text
            lines = [str(occ["csv_line_number"]) for occ in g.occurrences]
            print(f"  * Nhóm #{g.group_id} (Dòng CSV: {', '.join(lines)}):")
            print(f"    - Text: '{snippet}'")
            print(f"    - Loại mâu thuẫn: {g.conflict_type}")
            print(f"    - Sentiment xuất hiện:      {g.unique_sentiments}")
            print(f"    - Classification xuất hiện: {g.unique_classifications}")
    else:
        print("\n[KẾT LUẬN] 100% các nhóm nội dung trùng lặp đều có nhãn hoàn toàn nhất quán!")
        print("          Không có hiện tượng cùng một nội dung nhưng bị gán nhãn khác nhau.")

    print(f"\n--- MẪU MỘT SỐ NHÓM TRÙNG TIÊU BIỂU (HIỂN THỊ TỐI ĐA {min(max_display_groups, len(report.groups))}/{len(report.groups)}) ---")
    for g in report.groups[:max_display_groups]:
        snippet = g.text[:55] + "..." if len(g.text) > 55 else g.text
        lines = [str(occ["csv_line_number"]) for occ in g.occurrences]
        status_tag = "[NHẤT QUÁN]" if g.is_consistent else f"[MÂU THUẪN: {g.conflict_type}]"
        print(f"  Nhóm #{g.group_id:>2} ({g.occurrence_count} lần, Dòng CSV: {', '.join(lines)}): {status_tag}")
        print(f"    Text: \"{snippet}\"")
        print(f"    Nhãn: Sent={g.unique_sentiments} | Class={g.unique_classifications}")

    print("=" * 75)


def export_report_json(report: DuplicateAnalysisReport, output_path: Union[str, Path]):
    """Ghi báo cáo đầy đủ ra tệp JSON để phục vụ lưu trữ và đối soát."""
    path_obj = Path(output_path)
    path_obj.parent.mkdir(parents=True, exist_ok=True)
    with open(path_obj, "w", encoding="utf-8") as f:
        json.dump(report.to_dict(), f, ensure_ascii=False, indent=2)
    print(f"\nĐã xuất báo cáo chi tiết ra file JSON: {path_obj.resolve()}")


def main():
    default_csv = Path(__file__).resolve().parents[1] / "test_data" / "fpt-comments-sentiment" / "test.csv"
    default_json = Path(__file__).resolve().parents[1] / "test_data" / "fpt-comments-sentiment" / "duplicate_analysis_report.json"

    parser = argparse.ArgumentParser(
        description="Phân tích bản ghi trùng lặp trong dataset FPT Comments Sentiment (Read-Only)."
    )
    parser.add_argument(
        "--csv-path",
        type=str,
        default=str(default_csv) if default_csv.exists() else None,
        help="Đường dẫn đến file CSV cần phân tích."
    )
    parser.add_argument(
        "--output-json",
        type=str,
        default=str(default_json),
        help="Đường dẫn xuất báo cáo JSON chi tiết (mặc định: duplicate_analysis_report.json)."
    )
    parser.add_argument(
        "--strip-text",
        action="store_true",
        help="Loại bỏ khoảng trắng đầu/cuối chuỗi Text khi nhóm trùng."
    )
    parser.add_argument(
        "--max-display",
        type=int,
        default=10,
        help="Số lượng nhóm mẫu hiển thị trên màn hình console."
    )

    args = parser.parse_args()

    if not args.csv_path:
        print("LỖI: Chưa chỉ định đường dẫn CSV. Vui lòng truyền tham số --csv-path <duong_dan_file_csv>")
        sys.exit(1)

    try:
        report = analyze_duplicates(args.csv_path, strip_text=args.strip_text)
        print_duplicate_report(report, max_display_groups=args.max_display)

        if args.output_json:
            export_report_json(report, args.output_json)

    except Exception as e:
        print(f"\n[LỖI] Xử lý phân tích trùng lặp thất bại: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
