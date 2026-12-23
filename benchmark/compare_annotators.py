# -*- coding: utf-8 -*-
"""
benchmark/compare_annotators.py
================================
Công cụ đối soát độc lập và đo lường độ đồng thuận (Inter-Annotator Agreement)
giữa hai người đánh giá mù đôi (Annotator A và Annotator B).

Chức năng chính:
1. Đọc và kiểm tra cấu trúc 2 tệp CSV blind review (bằng csv.DictReader).
2. Phát hiện lỗi kỹ thuật: ID trùng lặp, ID thiếu/thừa, văn bản (text) không khớp.
3. Kiểm tra tính hợp lệ của nhãn:
   - Sentiment thuộc {'Positive', 'Negative', 'Neutral'}
   - Topic thuộc 6 chủ đề giáo dục chính thức
4. Nhận diện trạng thái dữ liệu:
   - Nếu dữ liệu còn trống: Báo trạng thái 'NOT READY' và dừng tính chỉ số,
     TUYỆT ĐỐI KHÔNG TẠO RA SỐ LIỆU ĐỒNG THUẬN GIẢ.
   - Nếu dữ liệu thiếu nhãn một phần: Thống kê và cảnh báo 'PARTIAL DATA'.
   - Nếu dữ liệu đã điền đủ: Tiến hành đối soát chi tiết.
5. So sánh độc lập Cảm xúc và Chủ đề theo 4 nhóm bất đồng:
   - 'None': Đồng thuận cả cảm xúc và chủ đề
   - 'SentimentOnly': Bất đồng cảm xúc, đồng thuận chủ đề
   - 'TopicOnly': Bất đồng chủ đề, đồng thuận cảm xúc
   - 'Both': Bất đồng cả cảm xúc và chủ đề
6. Tính toán hệ số Cohen's Kappa riêng biệt cho Cảm xúc và Chủ đề:
   - Observed Agreement (P_o)
   - Expected Chance Agreement (P_e)
   - Cohen's Kappa (kappa) kèm thang đo diễn giải Landis & Koch (1977).
7. Xuất danh sách mẫu đồng thuận và mẫu cần hội đồng thẩm định chốt nhãn.
8. Tuyệt đối không tự gán nhãn, không chuyển mẫu sang 'Approved'.

Ràng buộc an toàn:
- 100% In-Memory / File Read-Only.
- Không import main.py, không chạy Flask, không kết nối SQL Server, không gọi AI API.
"""

import sys
import io
import os
import csv
import json
import argparse
from pathlib import Path
from typing import Dict, List, Tuple, Any, Optional, Set, Union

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

# Import chỉ các hằng số nhãn hợp lệ từ service (Read-Only)
from services.social_ai_analyzer import ALLOWED_SENTIMENTS, ALLOWED_TOPICS

# Danh mục cột chuẩn trong tệp Blind Review
EXPECTED_CSV_COLUMNS = [
    "item_id",
    "text",
    "annotator_sentiment",
    "annotator_topic",
    "needs_human_review",
    "reviewer_notes"
]

REQUIRED_LABEL_FIELDS = [
    "annotator_sentiment",
    "annotator_topic"
]

# Các loại trạng thái bất đồng theo GROUND_TRUTH_ADJUDICATION_README.md
DISAGREEMENT_NONE = "None"
DISAGREEMENT_SENTIMENT_ONLY = "SentimentOnly"
DISAGREEMENT_TOPIC_ONLY = "TopicOnly"
DISAGREEMENT_BOTH = "Both"

# Trạng thái sẵn sàng của công cụ
STATUS_NOT_READY = "NOT READY"
STATUS_PARTIAL_DATA = "PARTIAL DATA"
STATUS_VALIDATION_ERROR = "VALIDATION ERROR"
STATUS_READY = "READY"


def interpret_cohen_kappa(kappa: Optional[float]) -> str:
    """
    Diễn giải hệ số Cohen's Kappa theo thang đo chuẩn Landis & Koch (1977).
    """
    if kappa is None:
        return "Chưa xác định (Không đủ dữ liệu hoặc biến thiên bằng 0)"
    if kappa < 0.00:
        return "Poor (Kém / Bất đồng hơn ngẫu nhiên)"
    elif kappa <= 0.20:
        return "Slight (Đồng thuận rất thấp)"
    elif kappa <= 0.40:
        return "Fair (Đồng thuận tương đối thấp / Mức sơ bộ)"
    elif kappa <= 0.60:
        return "Moderate (Đồng thuận trung bình / Vừa phải)"
    elif kappa <= 0.80:
        return "Substantial (Đồng thuận đáng kể / Tốt)"
    else:
        return "Almost Perfect (Gần như hoàn hảo)"


def calculate_cohen_kappa(
    labels_a: List[str],
    labels_b: List[str],
    all_categories: Optional[Set[str]] = None
) -> Dict[str, Any]:
    """
    Tính hệ số Cohen's Kappa giữa hai danh sách nhãn.
    Formula:
      P_o = sum(I(a_i == b_i)) / N
      P_e = sum_k (freq_A(k) * freq_B(k)) / N^2
      kappa = (P_o - P_e) / (1 - P_e)
    """
    n = len(labels_a)
    if n != len(labels_b):
        raise ValueError(f"Độ dài danh sách nhãn không khớp: {n} != {len(labels_b)}")

    if n == 0:
        return {
            "n_samples": 0,
            "observed_agreement": None,
            "expected_agreement": None,
            "kappa": None,
            "interpretation": "Không có mẫu hợp lệ để tính toán",
            "is_valid": False
        }

    # Tập các nhãn thực tế xuất hiện hoặc tập định sẵn
    categories = set(labels_a) | set(labels_b)
    if all_categories:
        categories = categories | set(all_categories)

    # 1. Tính Observed Agreement (P_o)
    matches = sum(1 for a, b in zip(labels_a, labels_b) if a == b)
    p_o = matches / float(n)

    # 2. Tính Expected Agreement by Chance (P_e)
    counts_a = {cat: 0 for cat in categories}
    counts_b = {cat: 0 for cat in categories}
    for a in labels_a:
        counts_a[a] = counts_a.get(a, 0) + 1
    for b in labels_b:
        counts_b[b] = counts_b.get(b, 0) + 1

    p_e = 0.0
    for cat in categories:
        p_e += (counts_a[cat] * counts_b[cat]) / float(n * n)

    # 3. Tính Kappa
    # Xử lý trường hợp đặc biệt: 1 - P_e == 0 (cả hai chỉ gán duy nhất 1 lớp giống nhau hoàn toàn)
    if abs(1.0 - p_e) < 1e-9:
        if abs(p_o - 1.0) < 1e-9:
            kappa = 1.0
        else:
            kappa = 0.0
    else:
        kappa = (p_o - p_e) / (1.0 - p_e)

    # Ràng buộc kappa trong [-1.0, 1.0] phòng sai số số học dấu phẩy động
    kappa = max(-1.0, min(1.0, kappa))

    return {
        "n_samples": n,
        "observed_agreement": round(p_o, 4),
        "expected_agreement": round(p_e, 4),
        "kappa": round(kappa, 4),
        "interpretation": interpret_cohen_kappa(kappa),
        "is_valid": True
    }


def read_annotator_csv(
    source: Union[str, Path, io.StringIO, io.TextIOBase]
) -> Tuple[List[Dict[str, str]], List[str]]:
    """
    Đọc tệp CSV blind review bằng csv.DictReader và kiểm tra cấu trúc cơ bản.
    Trả về: (rows, list_of_errors)
    """
    errors: List[str] = []
    rows: List[Dict[str, str]] = []

    try:
        if isinstance(source, (str, Path)):
            p = Path(source)
            if not p.exists():
                return [], [f"Không tìm thấy tệp: {source}"]
            with open(p, "r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                header = reader.fieldnames or []
                raw_rows = list(reader)
        else:
            reader = csv.DictReader(source)
            header = reader.fieldnames or []
            raw_rows = list(reader)
    except Exception as e:
        return [], [f"Lỗi khi đọc file CSV: {str(e)}"]

    # Kiểm tra thiếu cột
    missing_cols = set(EXPECTED_CSV_COLUMNS) - set(header)
    if missing_cols:
        errors.append(f"Thiếu các cột bắt buộc: {sorted(missing_cols)}")

    # Kiểm tra trùng lặp ID trong cùng tệp
    seen_ids = set()
    dup_ids = set()
    for idx, r in enumerate(raw_rows):
        item_id = (r.get("item_id") or "").strip()
        if not item_id:
            errors.append(f"Dòng {idx + 2} có item_id bị rỗng!")
            continue
        if item_id in seen_ids:
            dup_ids.add(item_id)
        seen_ids.add(item_id)
        rows.append(r)

    if dup_ids:
        errors.append(f"Phát hiện item_id bị trùng lặp trong tệp: {sorted(dup_ids)}")

    return rows, errors


def compare_annotators(
    source_a: Union[str, Path, io.StringIO, io.TextIOBase],
    source_b: Union[str, Path, io.StringIO, io.TextIOBase],
    allow_partial: bool = False,
    strict_text_match: bool = True
) -> Dict[str, Any]:
    """
    Thực hiện đối soát độc lập toàn diện giữa hai bộ dữ liệu đánh giá:
    - Kiểm tra cấu trúc, ID, Text
    - Kiểm tra tính hợp lệ của nhãn
    - Đo lường độ đồng thuận và tính Cohen's Kappa
    """
    rows_a, errors_a = read_annotator_csv(source_a)
    rows_b, errors_b = read_annotator_csv(source_b)

    all_errors = []
    if errors_a:
        all_errors.extend([f"[Annotator A] {e}" for e in errors_a])
    if errors_b:
        all_errors.extend([f"[Annotator B] {e}" for e in errors_b])

    if all_errors:
        return {
            "status": STATUS_VALIDATION_ERROR,
            "is_ready": False,
            "message": "Phát hiện lỗi cấu trúc tệp đầu vào.",
            "errors": all_errors,
            "metrics": None,
            "items_summary": None
        }

    # Ánh xạ theo item_id
    map_a = {r["item_id"].strip(): r for r in rows_a}
    map_b = {r["item_id"].strip(): r for r in rows_b}

    ids_a = list(map_a.keys())
    ids_b = list(map_b.keys())

    # Kiểm tra khớp ID
    set_a = set(ids_a)
    set_b = set(ids_b)
    missing_in_b = set_a - set_b
    missing_in_a = set_b - set_a

    if missing_in_b or missing_in_a:
        errs = []
        if missing_in_b:
            errs.append(f"Các ID có trong A nhưng thiếu trong B: {sorted(missing_in_b)}")
        if missing_in_a:
            errs.append(f"Các ID có trong B nhưng thiếu trong A: {sorted(missing_in_a)}")
        return {
            "status": STATUS_VALIDATION_ERROR,
            "is_ready": False,
            "message": "Danh sách item_id giữa hai người đánh giá không khớp.",
            "errors": errs,
            "metrics": None,
            "items_summary": None
        }

    # Kiểm tra khớp nội dung text
    text_mismatches = []
    if strict_text_match:
        for item_id in ids_a:
            text_a = (map_a[item_id].get("text") or "").strip()
            text_b = (map_b[item_id].get("text") or "").strip()
            if text_a != text_b:
                text_mismatches.append(item_id)

    if text_mismatches:
        return {
            "status": STATUS_VALIDATION_ERROR,
            "is_ready": False,
            "message": f"Nội dung văn bản (text) không khớp giữa A và B tại {len(text_mismatches)} mẫu: {text_mismatches}",
            "errors": [f"Văn bản không khớp tại mẫu {mid}" for mid in text_mismatches],
            "metrics": None,
            "items_summary": None
        }

    total_items = len(ids_a)
    if total_items == 0:
        return {
            "status": STATUS_NOT_READY,
            "is_ready": False,
            "message": "Không có bản ghi nào trong tệp dữ liệu.",
            "errors": ["Tệp dữ liệu rỗng."],
            "metrics": None,
            "items_summary": None
        }

    # Phân loại trạng thái điền nhãn từng bản ghi
    unlabeled_items_a = []
    unlabeled_items_b = []
    invalid_sentiment_items = []
    invalid_topic_items = []

    valid_pairs = []

    for item_id in ids_a:
        ra = map_a[item_id]
        rb = map_b[item_id]

        sent_a = (ra.get("annotator_sentiment") or "").strip()
        topic_a = (ra.get("annotator_topic") or "").strip()
        sent_b = (rb.get("annotator_sentiment") or "").strip()
        topic_b = (rb.get("annotator_topic") or "").strip()

        # Kiểm tra trống nhãn
        a_is_blank = (not sent_a and not topic_a)
        b_is_blank = (not sent_b and not topic_b)
        a_is_partial = (not sent_a or not topic_a)
        b_is_partial = (not sent_b or not topic_b)

        if a_is_blank:
            unlabeled_items_a.append(item_id)
        elif a_is_partial:
            unlabeled_items_a.append(item_id)

        if b_is_blank:
            unlabeled_items_b.append(item_id)
        elif b_is_partial:
            unlabeled_items_b.append(item_id)

        # Nếu một trong hai bên chưa điền hoặc điền thiếu
        if a_is_partial or b_is_partial:
            continue

        # Kiểm tra tính hợp lệ của nhãn
        has_invalid = False
        if sent_a not in ALLOWED_SENTIMENTS:
            invalid_sentiment_items.append((item_id, "A", sent_a))
            has_invalid = True
        if sent_b not in ALLOWED_SENTIMENTS:
            invalid_sentiment_items.append((item_id, "B", sent_b))
            has_invalid = True
        if topic_a not in ALLOWED_TOPICS:
            invalid_topic_items.append((item_id, "A", topic_a))
            has_invalid = True
        if topic_b not in ALLOWED_TOPICS:
            invalid_topic_items.append((item_id, "B", topic_b))
            has_invalid = True

        if not has_invalid:
            valid_pairs.append({
                "item_id": item_id,
                "text": ra.get("text", ""),
                "sent_a": sent_a,
                "topic_a": topic_a,
                "needs_review_a": (ra.get("needs_human_review") or "").strip().lower() in ["true", "1"],
                "notes_a": (ra.get("reviewer_notes") or "").strip(),
                "sent_b": sent_b,
                "topic_b": topic_b,
                "needs_review_b": (rb.get("needs_human_review") or "").strip().lower() in ["true", "1"],
                "notes_b": (rb.get("reviewer_notes") or "").strip(),
            })

    # TRƯỜNG HỢP 1: TOÀN BỘ 100% CÁC DÒNG ĐỀU TRỐNG (TRẠNG THÁI HIỆN TẠI GIAI ĐOẠN 6.6)
    if len(unlabeled_items_a) == total_items and len(unlabeled_items_b) == total_items:
        return {
            "status": STATUS_NOT_READY,
            "is_ready": False,
            "message": (
                "Cả hai tệp blind review đều trống (chưa có kết quả đánh giá của con người). "
                "Hệ thống dừng tính chỉ số, tuyệt đối không tạo ra số liệu đồng thuận giả."
            ),
            "total_items": total_items,
            "unlabeled_count_a": len(unlabeled_items_a),
            "unlabeled_count_b": len(unlabeled_items_b),
            "valid_evaluated_count": 0,
            "metrics": None,
            "items_summary": None
        }

    # TRƯỜNG HỢP 2: DỮ LIỆU ĐIỀN DỞ DANG HOẶC CÓ LỖI NHÃN
    has_unlabeled = (len(unlabeled_items_a) > 0 or len(unlabeled_items_b) > 0)
    has_invalid_labels = (len(invalid_sentiment_items) > 0 or len(invalid_topic_items) > 0)

    if (has_unlabeled or has_invalid_labels) and not allow_partial:
        return {
            "status": STATUS_PARTIAL_DATA,
            "is_ready": False,
            "message": (
                f"Dữ liệu chưa hoàn tất: Có {len(set(unlabeled_items_a) | set(unlabeled_items_b))} mẫu thiếu nhãn, "
                f"{len(invalid_sentiment_items)} nhãn sentiment không hợp lệ, "
                f"{len(invalid_topic_items)} nhãn topic không hợp lệ. "
                "Yêu cầu hoàn thiện 100% trước khi tính chỉ số chính thức (hoặc sử dụng cờ allow_partial=True)."
            ),
            "total_items": total_items,
            "valid_evaluated_count": len(valid_pairs),
            "unlabeled_items_a": unlabeled_items_a,
            "unlabeled_items_b": unlabeled_items_b,
            "invalid_sentiment_items": invalid_sentiment_items,
            "invalid_topic_items": invalid_topic_items,
            "metrics": None,
            "items_summary": None
        }

    # TRƯỜNG HỢP 3: DỮ LIỆU ĐỦ ĐIỀU KIỆN ĐỐI SOÁT (HOẶC CHẤP NHẬN TẬP CON ĐÃ ĐIỀN)
    agreements: List[Dict[str, Any]] = []
    disagreements: List[Dict[str, Any]] = []

    sentiments_a = []
    sentiments_b = []
    topics_a = []
    topics_b = []

    sentiment_matches = 0
    topic_matches = 0
    full_matches = 0

    disagreement_counts = {
        DISAGREEMENT_NONE: 0,
        DISAGREEMENT_SENTIMENT_ONLY: 0,
        DISAGREEMENT_TOPIC_ONLY: 0,
        DISAGREEMENT_BOTH: 0
    }

    for p in valid_pairs:
        sent_a = p["sent_a"]
        sent_b = p["sent_b"]
        topic_a = p["topic_a"]
        topic_b = p["topic_b"]

        sentiments_a.append(sent_a)
        sentiments_b.append(sent_b)
        topics_a.append(topic_a)
        topics_b.append(topic_b)

        sent_match = (sent_a == sent_b)
        topic_match = (topic_a == topic_b)

        if sent_match:
            sentiment_matches += 1
        if topic_match:
            topic_matches += 1

        if sent_match and topic_match:
            dis_type = DISAGREEMENT_NONE
            full_matches += 1
            agreements.append({
                "item_id": p["item_id"],
                "text": p["text"],
                "sentiment": sent_a,
                "topic": topic_a,
                "disagreement": dis_type,
                "needs_review": p["needs_review_a"] or p["needs_review_b"],
                "notes_a": p["notes_a"],
                "notes_b": p["notes_b"]
            })
        elif not sent_match and topic_match:
            dis_type = DISAGREEMENT_SENTIMENT_ONLY
            disagreements.append({
                "item_id": p["item_id"],
                "text": p["text"],
                "sent_a": sent_a,
                "sent_b": sent_b,
                "topic": topic_a,
                "disagreement": dis_type,
                "needs_review": True,
                "notes_a": p["notes_a"],
                "notes_b": p["notes_b"]
            })
        elif sent_match and not topic_match:
            dis_type = DISAGREEMENT_TOPIC_ONLY
            disagreements.append({
                "item_id": p["item_id"],
                "text": p["text"],
                "sentiment": sent_a,
                "topic_a": topic_a,
                "topic_b": topic_b,
                "disagreement": dis_type,
                "needs_review": True,
                "notes_a": p["notes_a"],
                "notes_b": p["notes_b"]
            })
        else:
            dis_type = DISAGREEMENT_BOTH
            disagreements.append({
                "item_id": p["item_id"],
                "text": p["text"],
                "sent_a": sent_a,
                "sent_b": sent_b,
                "topic_a": topic_a,
                "topic_b": topic_b,
                "disagreement": dis_type,
                "needs_review": True,
                "notes_a": p["notes_a"],
                "notes_b": p["notes_b"]
            })

        disagreement_counts[dis_type] += 1

    n_valid = len(valid_pairs)
    kappa_sent = calculate_cohen_kappa(sentiments_a, sentiments_b, ALLOWED_SENTIMENTS)
    kappa_topic = calculate_cohen_kappa(topics_a, topics_b, ALLOWED_TOPICS)

    return {
        "status": STATUS_READY,
        "is_ready": True,
        "message": f"Đối soát thành công trên {n_valid}/{total_items} mẫu.",
        "total_items": total_items,
        "valid_evaluated_count": n_valid,
        "unlabeled_count": total_items - n_valid,
        "metrics": {
            "sentiment": {
                "matches": sentiment_matches,
                "accuracy": round(sentiment_matches / float(n_valid), 4) if n_valid else 0.0,
                "cohen_kappa": kappa_sent["kappa"],
                "observed_agreement": kappa_sent["observed_agreement"],
                "expected_agreement": kappa_sent["expected_agreement"],
                "interpretation": kappa_sent["interpretation"]
            },
            "topic": {
                "matches": topic_matches,
                "accuracy": round(topic_matches / float(n_valid), 4) if n_valid else 0.0,
                "cohen_kappa": kappa_topic["kappa"],
                "observed_agreement": kappa_topic["observed_agreement"],
                "expected_agreement": kappa_topic["expected_agreement"],
                "interpretation": kappa_topic["interpretation"]
            },
            "overall": {
                "full_matches": full_matches,
                "full_agreement_rate": round(full_matches / float(n_valid), 4) if n_valid else 0.0,
                "disagreement_counts": disagreement_counts
            }
        },
        "items_summary": {
            "agreements_count": len(agreements),
            "disagreements_count": len(disagreements),
            "agreements": agreements,
            "disagreements": disagreements
        }
    }


def format_cli_report(res: Dict[str, Any]) -> str:
    """Định dạng báo cáo ra console hiển thị rõ ràng cho người dùng."""
    lines = []
    lines.append("=" * 75)
    lines.append("BÁO CÁO ĐỐI SOÁT ĐỒNG THUẬN GIỮA HAI NGƯỜI ĐÁNH GIÁ (INTER-ANNOTATOR AGREEMENT)")
    lines.append("=" * 75)
    lines.append(f"Trạng thái tổng thể: {res.get('status')}")
    lines.append(f"Thông điệp: {res.get('message')}")
    lines.append(f"Tổng số mẫu trong tệp: {res.get('total_items', 0)}")
    lines.append(f"Số mẫu hợp lệ được đưa vào tính toán: {res.get('valid_evaluated_count', 0)}")

    if not res.get("is_ready"):
        lines.append("-" * 75)
        lines.append("LƯU Ý QUAN TRỌNG:")
        if res.get("status") == STATUS_NOT_READY:
            lines.append(">> Dữ liệu blind review hiện ĐANG TRỐNG hoặc CHƯA ĐƯỢC ĐIỀN.")
            lines.append(">> Hệ thống dừng xử lý theo đúng nguyên tắc kiểm toán; KHÔNG tạo số liệu giả.")
        elif res.get("status") == STATUS_PARTIAL_DATA:
            lines.append(">> Dữ liệu chưa hoàn tất. Có mẫu thiếu nhãn hoặc không hợp lệ.")
            if res.get("unlabeled_items_a"):
                lines.append(f">> Annotator A thiếu nhãn tại: {res.get('unlabeled_items_a')}")
            if res.get("unlabeled_items_b"):
                lines.append(f">> Annotator B thiếu nhãn tại: {res.get('unlabeled_items_b')}")
        elif res.get("status") == STATUS_VALIDATION_ERROR:
            lines.append(">> Phát hiện lỗi cấu trúc dữ liệu:")
            for err in res.get("errors", []):
                lines.append(f"   * {err}")
        lines.append("=" * 75)
        return "\n".join(lines)

    metrics = res["metrics"]
    sent = metrics["sentiment"]
    topic = metrics["topic"]
    overall = metrics["overall"]

    lines.append("-" * 75)
    lines.append("1. KẾT QUẢ ĐỐI SOÁT CẢM XÚC (SENTIMENT):")
    lines.append(f"   - Số lượng trùng khớp: {sent['matches']}/{res['valid_evaluated_count']} ({sent['accuracy'] * 100:.2f}%)")
    lines.append(f"   - Tỷ lệ quan sát (P_o): {sent['observed_agreement']}")
    lines.append(f"   - Tỷ lệ ngẫu nhiên kỳ vọng (P_e): {sent['expected_agreement']}")
    lines.append(f"   - Hệ số Cohen's Kappa: {sent['cohen_kappa']}")
    lines.append(f"   - Diễn giải mức độ đồng thuận: {sent['interpretation']}")

    lines.append("\n2. KẾT QUẢ ĐỐI SOÁT CHỦ ĐỀ (TOPIC):")
    lines.append(f"   - Số lượng trùng khớp: {topic['matches']}/{res['valid_evaluated_count']} ({topic['accuracy'] * 100:.2f}%)")
    lines.append(f"   - Tỷ lệ quan sát (P_o): {topic['observed_agreement']}")
    lines.append(f"   - Tỷ lệ ngẫu nhiên kỳ vọng (P_e): {topic['expected_agreement']}")
    lines.append(f"   - Hệ số Cohen's Kappa: {topic['cohen_kappa']}")
    lines.append(f"   - Diễn giải mức độ đồng thuận: {topic['interpretation']}")

    lines.append("\n3. PHÂN BỐ CÁC NHÓM BẤT ĐỒNG (DISAGREEMENT BREAKDOWN):")
    dis_counts = overall["disagreement_counts"]
    lines.append(f"   - [None] Đồng thuận hoàn toàn cả 2 nhãn: {dis_counts[DISAGREEMENT_NONE]} mẫu ({overall['full_agreement_rate'] * 100:.2f}%)")
    lines.append(f"   - [SentimentOnly] Bất đồng cảm xúc, trùng chủ đề: {dis_counts[DISAGREEMENT_SENTIMENT_ONLY]} mẫu")
    lines.append(f"   - [TopicOnly] Bất đồng chủ đề, trùng cảm xúc: {dis_counts[DISAGREEMENT_TOPIC_ONLY]} mẫu")
    lines.append(f"   - [Both] Bất đồng cả cảm xúc và chủ đề: {dis_counts[DISAGREEMENT_BOTH]} mẫu")

    items_sum = res.get("items_summary") or {}
    dis_list = items_sum.get("disagreements", [])
    if dis_list:
        lines.append(f"\n4. DANH SÁCH {len(dis_list)} MẪU CẦN HỘI CHẨN (ADJUDICATION REQUIRED):")
        for d in dis_list:
            lines.append(f"   * #{d['item_id']} [{d['disagreement']}]: \"{d['text'][:40]}...\"")
            if d['disagreement'] == DISAGREEMENT_SENTIMENT_ONLY:
                lines.append(f"     -> Cảm xúc: A='{d['sent_a']}' vs B='{d['sent_b']}' | Chủ đề đồng thuận: '{d['topic']}'")
            elif d['disagreement'] == DISAGREEMENT_TOPIC_ONLY:
                lines.append(f"     -> Cảm xúc đồng thuận: '{d['sentiment']}' | Chủ đề: A='{d['topic_a']}' vs B='{d['topic_b']}'")
            else:
                lines.append(f"     -> Cảm xúc: A='{d['sent_a']}' vs B='{d['sent_b']}' | Chủ đề: A='{d['topic_a']}' vs B='{d['topic_b']}'")

    lines.append("=" * 75)
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(
        description="Đối soát nhãn mù đôi và tính toán Cohen's Kappa giữa hai người đánh giá."
    )
    parser.add_argument(
        "--file-a",
        type=str,
        default="benchmark/ANNOTATOR_A_BLIND_REVIEW.csv",
        help="Đường dẫn tệp CSV của Annotator A (mặc định: benchmark/ANNOTATOR_A_BLIND_REVIEW.csv)"
    )
    parser.add_argument(
        "--file-b",
        type=str,
        default="benchmark/ANNOTATOR_B_BLIND_REVIEW.csv",
        help="Đường dẫn tệp CSV của Annotator B (mặc định: benchmark/ANNOTATOR_B_BLIND_REVIEW.csv)"
    )
    parser.add_argument(
        "--allow-partial",
        action="store_true",
        help="Cho phép tính toán thử nghiệm trên các mẫu đã điền dù tệp chưa hoàn tất 100%%."
    )
    parser.add_argument(
        "--output-json",
        type=str,
        default=None,
        help="Xuất toàn bộ kết quả phân tích ra file JSON."
    )

    args = parser.parse_args()

    result = compare_annotators(
        source_a=args.file_a,
        source_b=args.file_b,
        allow_partial=args.allow_partial
    )

    print(format_cli_report(result))

    if args.output_json:
        out_p = Path(args.output_json)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        with open(out_p, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        print(f"\nĐã xuất kết quả JSON thành công: {out_p.resolve()}")

    # Mã thoát:
    # 0 nếu READY hoặc NOT_READY (hoạt động đúng theo dự kiến an toàn)
    # 1 nếu VALIDATION_ERROR hoặc PARTIAL_DATA (khi không cho phép partial)
    if result["status"] in [STATUS_READY, STATUS_NOT_READY]:
        sys.exit(0)
    else:
        sys.exit(1)


if __name__ == "__main__":
    main()
