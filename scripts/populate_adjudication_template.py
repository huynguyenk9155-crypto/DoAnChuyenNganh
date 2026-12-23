# -*- coding: utf-8 -*-
"""
scripts/populate_adjudication_template.py
=========================================
Tiện ích tự động hóa Giai đoạn 6.8.1:
Ghép nối an toàn dữ liệu gán nhãn mù đôi từ Annotator A và Annotator B
vào hồ sơ thẩm định benchmark/GROUND_TRUTH_ADJUDICATION_TEMPLATE.csv.

Quy tắc và Ràng buộc an toàn:
1. Ghép nối strictly theo `item_id`, đối chiếu toàn diện với eval_inputs.csv.
2. Kiểm tra tính hợp lệ: đủ 36 IDs, không trùng lặp, không thừa/thiếu ID,
   text khớp tuyệt đối, nhãn không được trống và phải thuộc danh mục hợp lệ.
3. Bảo toàn 100% cột `original_sentiment` và `original_topic`.
4. Không tự ý điền các trường của Hội đồng: `final_sentiment`, `final_topic`,
   `decision_rationale` (để trống "").
5. Không tự động đặt `decision_status = Approved`:
   - Mẫu đồng thuận (None): đặt `decision_status = InReview` (chờ Lead Adjudicator ký duyệt).
   - Mẫu bất đồng (SentimentOnly/TopicOnly/Both): đặt `decision_status = PendingAdjudication`.
6. Hợp nhất ghi chú `reviewer_notes` có phân biệt nguồn rõ ràng.
7. Hỗ trợ cờ `--dry-run`. Mặc định không ghi đè template gốc.
8. Ghi tệp an toàn qua tệp tạm (.tmp), kiểm tra lại cấu trúc 13 cột và hoàn nguyên nếu có lỗi.
"""

import sys
import io
import os
import csv
import json
import uuid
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

# Import module đối soát sẵn có
from benchmark.compare_annotators import (
    compare_annotators,
    STATUS_READY,
    DISAGREEMENT_NONE,
    DISAGREEMENT_SENTIMENT_ONLY,
    DISAGREEMENT_TOPIC_ONLY,
    DISAGREEMENT_BOTH
)

# Cấu trúc tiêu đề 13 cột của tệp template thẩm định
EXPECTED_TEMPLATE_HEADER = [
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

# Cấu trúc tiêu đề tệp Blind Review
EXPECTED_BLIND_HEADER = [
    "item_id",
    "text",
    "annotator_sentiment",
    "annotator_topic",
    "needs_human_review",
    "reviewer_notes"
]

# Trạng thái quyết định sau khi điền
STATUS_IN_REVIEW = "InReview"
STATUS_PENDING_ADJUDICATION = "PendingAdjudication"

VALID_DISAGREEMENT_TYPES = {
    DISAGREEMENT_NONE,
    DISAGREEMENT_SENTIMENT_ONLY,
    DISAGREEMENT_TOPIC_ONLY,
    DISAGREEMENT_BOTH
}


def merge_reviewer_notes(notes_a: Optional[str], notes_b: Optional[str]) -> str:
    """
    Hợp nhất ghi chú của hai người đánh giá với định danh nguồn rõ ràng.
    """
    na = (notes_a or "").strip()
    nb = (notes_b or "").strip()

    if na and nb:
        return f"[Annotator A: {na}] | [Annotator B: {nb}]"
    elif na:
        return f"[Annotator A: {na}]"
    elif nb:
        return f"[Annotator B: {nb}]"
    else:
        return ""


def validate_eval_inputs(
    source: Union[str, Path, io.StringIO, io.TextIOBase],
    expected_count: Optional[int] = 36
) -> Tuple[Dict[str, str], List[str]]:
    """
    Đọc và xác thực tệp eval_inputs.csv.
    Trả về: (eval_map: {item_id: text}, errors)
    """
    errors = []
    eval_map = {}

    try:
        if isinstance(source, (str, Path)):
            p = Path(source)
            if not p.exists():
                return {}, [f"Không tìm thấy tệp eval_inputs: {p}"]
            with open(p, "r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                rows = list(reader)
        else:
            if hasattr(source, "seek"):
                source.seek(0)
            reader = csv.DictReader(source)
            rows = list(reader)
    except Exception as e:
        return {}, [f"Lỗi khi đọc tệp eval_inputs: {str(e)}"]

    for idx, r in enumerate(rows):
        item_id = (r.get("item_id") or "").strip()
        text = r.get("text", "")
        if not item_id:
            errors.append(f"[eval_inputs] Dòng {idx + 2} có item_id bị rỗng!")
            continue
        if item_id in eval_map:
            errors.append(f"[eval_inputs] Phát hiện item_id bị trùng lặp: '{item_id}'")
        eval_map[item_id] = text

    if expected_count is not None and len(eval_map) != expected_count:
        errors.append(f"[eval_inputs] Số lượng mẫu khác {expected_count} (thực tế: {len(eval_map)})")

    return eval_map, errors


def validate_blind_review_file(
    source: Union[str, Path, io.StringIO, io.TextIOBase],
    annotator_name: str,
    eval_map: Dict[str, str]
) -> Tuple[Dict[str, Dict[str, Any]], List[str]]:
    """
    Đọc và xác thực tệp blind review của một người đánh giá.
    Đối chiếu 1-1 với eval_map:
    - ID tồn tại trong eval_map, không thừa/thiếu
    - Text khớp tuyệt đối với eval_map
    - Nhãn không được để trống và phải thuộc tập nhãn hợp lệ
    """
    errors = []
    annotator_map = {}

    try:
        if isinstance(source, (str, Path)):
            p = Path(source)
            if not p.exists():
                return {}, [f"Không tìm thấy tệp {annotator_name}: {p}"]
            with open(p, "r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                header = reader.fieldnames or []
                rows = list(reader)
        else:
            if hasattr(source, "seek"):
                source.seek(0)
            reader = csv.DictReader(source)
            header = reader.fieldnames or []
            rows = list(reader)
    except Exception as e:
        return {}, [f"Lỗi khi đọc tệp {annotator_name}: {str(e)}"]

    missing_cols = set(EXPECTED_BLIND_HEADER) - set(header)
    if missing_cols:
        errors.append(f"[{annotator_name}] Thiếu các cột bắt buộc: {sorted(missing_cols)}")

    seen_ids = set()
    for idx, r in enumerate(rows):
        item_id = (r.get("item_id") or "").strip()
        text = r.get("text", "")
        sent = (r.get("annotator_sentiment") or "").strip()
        top = (r.get("annotator_topic") or "").strip()
        notes = (r.get("reviewer_notes") or "").strip()
        needs_rev = (r.get("needs_human_review") or "").strip()

        if not item_id:
            errors.append(f"[{annotator_name}] Dòng {idx + 2} có item_id rỗng!")
            continue
        if item_id in seen_ids:
            errors.append(f"[{annotator_name}] Phát hiện trùng lặp item_id: '{item_id}'")
        seen_ids.add(item_id)

        # Đối chiếu với eval_inputs
        if item_id not in eval_map:
            errors.append(f"[{annotator_name}] item_id '{item_id}' không tồn tại trong eval_inputs.csv!")
        else:
            exp_text = eval_map[item_id]
            if text.strip() != exp_text.strip():
                errors.append(f"[{annotator_name}] Mẫu #{item_id} có văn bản text không khớp với eval_inputs.csv!")

        # Kiểm tra tính đầy đủ của nhãn (không được rỗng)
        if not sent:
            errors.append(f"[{annotator_name}] Mẫu #{item_id} chưa điền annotator_sentiment!")
        elif sent not in ALLOWED_SENTIMENTS:
            errors.append(f"[{annotator_name}] Mẫu #{item_id} có nhãn cảm xúc không hợp lệ: '{sent}'")

        if not top:
            errors.append(f"[{annotator_name}] Mẫu #{item_id} chưa điền annotator_topic!")
        elif top not in ALLOWED_TOPICS:
            errors.append(f"[{annotator_name}] Mẫu #{item_id} có nhãn chủ đề không hợp lệ: '{top}'")

        annotator_map[item_id] = {
            "item_id": item_id,
            "text": text,
            "annotator_sentiment": sent,
            "annotator_topic": top,
            "needs_human_review": needs_rev,
            "reviewer_notes": notes
        }

    # Kiểm tra thiếu ID
    missing_ids = set(eval_map.keys()) - seen_ids
    if missing_ids:
        errors.append(f"[{annotator_name}] Thiếu các ID so với eval_inputs: {sorted(missing_ids)}")

    return annotator_map, errors


def validate_template_in(
    source: Union[str, Path, io.StringIO, io.TextIOBase],
    expected_ids: Set[str]
) -> Tuple[Dict[str, Dict[str, str]], List[str]]:
    """
    Đọc và xác thực tệp template ban đầu (GROUND_TRUTH_ADJUDICATION_TEMPLATE.csv).
    Bảo đảm:
    - Đúng 13 cột tiêu đề
    - Đủ 36 IDs và không trùng
    - Có nhãn original_sentiment và original_topic hợp lệ
    """
    errors = []
    template_map = {}

    try:
        if isinstance(source, (str, Path)):
            p = Path(source)
            if not p.exists():
                return {}, [f"Không tìm thấy tệp template gốc: {p}"]
            with open(p, "r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                header = reader.fieldnames or []
                rows = list(reader)
        else:
            if hasattr(source, "seek"):
                source.seek(0)
            reader = csv.DictReader(source)
            header = reader.fieldnames or []
            rows = list(reader)
    except Exception as e:
        return {}, [f"Lỗi khi đọc tệp template: {str(e)}"]

    if header != EXPECTED_TEMPLATE_HEADER:
        errors.append(
            f"[Template In] Tiêu đề không khớp 13 cột chuẩn. Nhận được: {header}"
        )

    seen_ids = set()
    for idx, r in enumerate(rows):
        item_id = (r.get("item_id") or "").strip()
        orig_sent = (r.get("original_sentiment") or "").strip()
        orig_topic = (r.get("original_topic") or "").strip()

        if not item_id:
            errors.append(f"[Template In] Dòng {idx + 2} có item_id rỗng!")
            continue
        if item_id in seen_ids:
            errors.append(f"[Template In] Trùng lặp item_id '{item_id}'")
        seen_ids.add(item_id)

        if orig_sent not in ALLOWED_SENTIMENTS:
            errors.append(f"[Template In] Mẫu #{item_id} có original_sentiment không hợp lệ: '{orig_sent}'")
        if orig_topic not in ALLOWED_TOPICS:
            errors.append(f"[Template In] Mẫu #{item_id} có original_topic không hợp lệ: '{orig_topic}'")

        template_map[item_id] = r

    missing_ids = expected_ids - seen_ids
    if missing_ids:
        errors.append(f"[Template In] Thiếu các ID so với danh sách mẫu: {sorted(missing_ids)}")

    extra_ids = seen_ids - expected_ids
    if extra_ids:
        errors.append(f"[Template In] Có các ID lạ ngoài danh sách mẫu: {sorted(extra_ids)}")

    return template_map, errors


def validate_comparison_data(
    comparison_data: Dict[str, Any],
    expected_ids: Set[str]
) -> Tuple[Dict[str, str], List[str]]:
    """
    Xác thực cấu trúc JSON của kết quả đối soát:
    - status == 'READY' và is_ready == True
    - Có items_summary chứa agreements và disagreements
    - Đủ 36 item_id với giá trị disagreement hợp lệ
    Trả về: (disagreement_map: {item_id: disagreement_type}, errors)
    """
    errors = []
    disagreement_map = {}

    if not isinstance(comparison_data, dict):
        return {}, ["Kết quả đối soát không phải là một đối tượng JSON hợp lệ."]

    status = comparison_data.get("status")
    is_ready = comparison_data.get("is_ready")

    if status != STATUS_READY or not is_ready:
        return {}, [
            f"Kết quả đối soát chưa ở trạng thái sẵn sàng (status='{status}', is_ready={is_ready}). "
            "Yêu cầu cả hai bên điền đủ 100% trước khi ghép dữ liệu."
        ]

    items_sum = comparison_data.get("items_summary")
    if not isinstance(items_sum, dict):
        return {}, ["Thiếu trường 'items_summary' trong kết quả đối soát JSON."]

    agreements = items_sum.get("agreements", [])
    disagreements = items_sum.get("disagreements", [])

    if not isinstance(agreements, list) or not isinstance(disagreements, list):
        return {}, ["Các trường 'agreements' hoặc 'disagreements' không phải dạng danh sách."]

    for item in agreements:
        item_id = item.get("item_id")
        dis = item.get("disagreement")
        if not item_id or dis != DISAGREEMENT_NONE:
            errors.append(f"Mẫu #{item_id} trong danh sách đồng thuận có trạng thái bất đồng không hợp lệ: '{dis}'")
        if item_id in disagreement_map:
            errors.append(f"Mẫu #{item_id} xuất hiện nhiều lần trong danh sách đối soát!")
        disagreement_map[item_id] = dis

    for item in disagreements:
        item_id = item.get("item_id")
        dis = item.get("disagreement")
        if not item_id or dis not in [DISAGREEMENT_SENTIMENT_ONLY, DISAGREEMENT_TOPIC_ONLY, DISAGREEMENT_BOTH]:
            errors.append(f"Mẫu #{item_id} trong danh sách bất đồng có loại bất đồng không hợp lệ: '{dis}'")
        if item_id in disagreement_map:
            errors.append(f"Mẫu #{item_id} xuất hiện nhiều lần trong danh sách đối soát!")
        disagreement_map[item_id] = dis

    missing_ids = expected_ids - set(disagreement_map.keys())
    if missing_ids:
        errors.append(f"Kết quả đối soát thiếu thông tin của các ID: {sorted(missing_ids)}")

    extra_ids = set(disagreement_map.keys()) - expected_ids
    if extra_ids:
        errors.append(f"Kết quả đối soát chứa các ID lạ ngoài danh sách: {sorted(extra_ids)}")

    return disagreement_map, errors


def populate_adjudication_template(
    template_in_src: Union[str, Path, io.StringIO, io.TextIOBase],
    file_a_src: Union[str, Path, io.StringIO, io.TextIOBase],
    file_b_src: Union[str, Path, io.StringIO, io.TextIOBase],
    eval_inputs_src: Union[str, Path, io.StringIO, io.TextIOBase],
    comparison_src: Optional[Union[str, Path, io.StringIO, io.TextIOBase, Dict[str, Any]]] = None,
    dry_run: bool = False,
    template_out_path: Optional[Union[str, Path]] = None,
    allow_overwrite: bool = False,
    expected_sample_count: Optional[int] = 36
) -> Dict[str, Any]:
    """
    Hàm thực thi cốt lõi việc điền hồ sơ thẩm định:
    1. Xác thực toàn bộ đầu vào.
    2. Ghép nối theo item_id.
    3. Bảo toàn nguyên trạng 100% cột original_*.
    4. Không tự động đặt Approved; đặt InReview (trùng) hoặc PendingAdjudication (lệch).
    5. Hợp nhất reviewer_notes có phân biệt nguồn.
    6. Ghi an toàn nguyên tử (atomic write qua .tmp).
    """
    all_errors = []

    # 1. Đọc và xác thực eval_inputs.csv
    eval_map, eval_errors = validate_eval_inputs(eval_inputs_src, expected_count=expected_sample_count)
    if eval_errors:
        all_errors.extend(eval_errors)
    expected_ids = set(eval_map.keys())

    # 2. Đọc và xác thực hai tệp blind review
    map_a, errs_a = validate_blind_review_file(file_a_src, "Annotator A", eval_map)
    map_b, errs_b = validate_blind_review_file(file_b_src, "Annotator B", eval_map)
    if errs_a:
        all_errors.extend(errs_a)
    if errs_b:
        all_errors.extend(errs_b)

    # 3. Đọc và xác thực template gốc
    template_map, template_errors = validate_template_in(template_in_src, expected_ids)
    if template_errors:
        all_errors.extend(template_errors)

    # 4. Xác thực kết quả đối soát
    if comparison_src is None:
        # Nếu không cung cấp comparison_src, gọi trực tiếp compare_annotators
        if hasattr(file_a_src, "seek"):
            file_a_src.seek(0)
        if hasattr(file_b_src, "seek"):
            file_b_src.seek(0)
        comp_res = compare_annotators(file_a_src, file_b_src)
        disagreement_map, comp_errors = validate_comparison_data(comp_res, expected_ids)
    elif isinstance(comparison_src, dict):
        disagreement_map, comp_errors = validate_comparison_data(comparison_src, expected_ids)
    else:
        try:
            if isinstance(comparison_src, (str, Path)):
                cp = Path(comparison_src)
                if not cp.exists():
                    comp_errors = [f"Không tìm thấy tệp kết quả đối soát JSON: {cp}"]
                    disagreement_map = {}
                else:
                    with open(cp, "r", encoding="utf-8") as f:
                        raw_json = json.load(f)
                    disagreement_map, comp_errors = validate_comparison_data(raw_json, expected_ids)
            else:
                if hasattr(comparison_src, "seek"):
                    comparison_src.seek(0)
                raw_json = json.load(comparison_src)
                disagreement_map, comp_errors = validate_comparison_data(raw_json, expected_ids)
        except Exception as e:
            comp_errors = [f"Lỗi khi đọc kết quả đối soát JSON: {str(e)}"]
            disagreement_map = {}

    if comp_errors:
        all_errors.extend(comp_errors)

    # Nếu có bất kỳ lỗi xác thực nào, dừng ngay lập tức
    if all_errors:
        return {
            "success": False,
            "status": "VALIDATION_FAILED",
            "message": f"Phát hiện {len(all_errors)} lỗi xác thực. Dừng tiến trình ghép dữ liệu để bảo vệ dữ liệu.",
            "errors": all_errors,
            "populated_rows": None,
            "summary": None
        }

    # 5. Ghép nối dữ liệu từng dòng theo thứ tự chuẩn trong eval_inputs
    sorted_item_ids = sorted(list(expected_ids), key=lambda x: int(x.split("_")[1]) if "_" in x and x.split("_")[1].isdigit() else x)

    populated_rows: List[List[str]] = []
    summary_counts = {
        "total": len(sorted_item_ids),
        DISAGREEMENT_NONE: 0,
        DISAGREEMENT_SENTIMENT_ONLY: 0,
        DISAGREEMENT_TOPIC_ONLY: 0,
        DISAGREEMENT_BOTH: 0,
        STATUS_IN_REVIEW: 0,
        STATUS_PENDING_ADJUDICATION: 0
    }

    for item_id in sorted_item_ids:
        orig_row = template_map[item_id]
        rec_a = map_a[item_id]
        rec_b = map_b[item_id]
        dis = disagreement_map[item_id]

        # Bảo toàn 100% cột nhãn gốc
        orig_sent = orig_row["original_sentiment"].strip()
        orig_topic = orig_row["original_topic"].strip()

        # Nhãn của hai đánh giá viên
        sent_a = rec_a["annotator_sentiment"].strip()
        top_a = rec_a["annotator_topic"].strip()
        sent_b = rec_b["annotator_sentiment"].strip()
        top_b = rec_b["annotator_topic"].strip()

        # Xác định trạng thái phê duyệt (TUYỆT ĐỐI KHÔNG ĐẶT APPROVED)
        if dis == DISAGREEMENT_NONE:
            decision_status = STATUS_IN_REVIEW  # Chờ Lead Adjudicator ký duyệt
            summary_counts[STATUS_IN_REVIEW] += 1
        else:
            decision_status = STATUS_PENDING_ADJUDICATION  # Chờ hội đồng thẩm định
            summary_counts[STATUS_PENDING_ADJUDICATION] += 1

        summary_counts[dis] += 1

        # Hợp nhất ghi chú
        merged_notes = merge_reviewer_notes(rec_a["reviewer_notes"], rec_b["reviewer_notes"])

        # Tạo dòng 13 cột: final_* và decision_rationale bắt buộc để trống
        row_13 = [
            item_id,
            orig_sent,
            orig_topic,
            sent_a,
            top_a,
            sent_b,
            top_b,
            dis,
            "",  # final_sentiment (để trống)
            "",  # final_topic (để trống)
            decision_status,
            "",  # decision_rationale (để trống)
            merged_notes
        ]
        assert len(row_13) == 13, f"Dòng #{item_id} không đủ 13 cột"
        populated_rows.append(row_13)

    summary = {
        "total_items": summary_counts["total"],
        "agreed_count": summary_counts[DISAGREEMENT_NONE],
        "disagreed_count": (
            summary_counts[DISAGREEMENT_SENTIMENT_ONLY]
            + summary_counts[DISAGREEMENT_TOPIC_ONLY]
            + summary_counts[DISAGREEMENT_BOTH]
        ),
        "disagreement_breakdown": {
            DISAGREEMENT_NONE: summary_counts[DISAGREEMENT_NONE],
            DISAGREEMENT_SENTIMENT_ONLY: summary_counts[DISAGREEMENT_SENTIMENT_ONLY],
            DISAGREEMENT_TOPIC_ONLY: summary_counts[DISAGREEMENT_TOPIC_ONLY],
            DISAGREEMENT_BOTH: summary_counts[DISAGREEMENT_BOTH]
        },
        "assigned_decision_status": {
            STATUS_IN_REVIEW: summary_counts[STATUS_IN_REVIEW],
            STATUS_PENDING_ADJUDICATION: summary_counts[STATUS_PENDING_ADJUDICATION],
            "Approved": 0  # Luôn bằng 0 vì không tự ý phê duyệt
        }
    }

    # 6. Xử lý ghi ra tệp an toàn
    if dry_run:
        return {
            "success": True,
            "status": "DRY_RUN_COMPLETED",
            "message": "Chạy chế độ xem trước (Dry-Run) thành công. Không có tệp nào bị thay đổi.",
            "dry_run": True,
            "summary": summary,
            "populated_rows": populated_rows,
            "output_path": None
        }

    # Nếu không phải dry_run, bắt buộc phải có template_out_path rõ ràng
    if template_out_path is None:
        return {
            "success": False,
            "status": "OUTPUT_PATH_REQUIRED",
            "message": (
                "Chưa chỉ định đường dẫn --template-out. Mặc định hệ thống không tự ý ghi đè template gốc. "
                "Vui lòng cung cấp --template-out <đường dẫn> hoặc dùng cờ --dry-run để xem trước."
            ),
            "errors": ["Thiếu tham số --template-out khi không chạy dry-run."],
            "summary": summary,
            "populated_rows": populated_rows
        }

    target_path = Path(template_out_path)

    # Nếu đường dẫn đích trùng với template gốc mà không có cờ allow_overwrite
    if isinstance(template_in_src, (str, Path)):
        src_path = Path(template_in_src).resolve()
        if target_path.resolve() == src_path and not allow_overwrite:
            return {
                "success": False,
                "status": "OVERWRITE_BLOCKED",
                "message": (
                    f"Đường dẫn đầu ra trùng với template gốc ({src_path}). "
                    "Để ghi đè tệp gốc, bắt buộc phải cung cấp cờ --allow-overwrite."
                ),
                "errors": ["Ghi đè tệp gốc bị chặn do thiếu cờ --allow-overwrite."],
                "summary": summary,
                "populated_rows": populated_rows
            }

    # Ghi tệp an toàn nguyên tử qua .tmp
    target_path.parent.mkdir(parents=True, exist_ok=True)
    temp_file = target_path.with_name(f"{target_path.stem}.tmp_{uuid.uuid4().hex[:8]}{target_path.suffix}")

    try:
        with open(temp_file, "w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(EXPECTED_TEMPLATE_HEADER)
            writer.writerows(populated_rows)

        # Kiểm tra lại tính hợp lệ của tệp tạm trước khi hoán đổi
        with open(temp_file, "r", encoding="utf-8") as f:
            check_rows = list(csv.reader(f))

        exp_total_rows = (expected_sample_count + 1) if expected_sample_count is not None else (len(populated_rows) + 1)
        if len(check_rows) != exp_total_rows:
            raise ValueError(f"Tệp tạm không đủ {exp_total_rows} dòng (nhận được {len(check_rows)})")
        if check_rows[0] != EXPECTED_TEMPLATE_HEADER:
            raise ValueError("Header trong tệp tạm không khớp 13 cột chuẩn")
        for idx, row in enumerate(check_rows[1:]):
            if len(row) != 13:
                raise ValueError(f"Dòng {idx + 2} trong tệp tạm không có đúng 13 cột (có {len(row)})")
            if row[10] == "Approved":
                raise ValueError(f"Dòng #{row[0]} bị gán nhầm Approved trái phép!")

        # Hoán đổi nguyên tử (Atomic replace)
        os.replace(temp_file, target_path)

    except Exception as e:
        if temp_file.exists():
            try:
                temp_file.unlink()
            except Exception:
                pass
        return {
            "success": False,
            "status": "WRITE_FAILED",
            "message": f"Quá trình ghi tệp an toàn thất bại: {str(e)}. Tệp đích được bảo toàn nguyên vẹn.",
            "errors": [str(e)],
            "summary": None,
            "populated_rows": None
        }

    return {
        "success": True,
        "status": "SUCCESS",
        "message": f"Đã điền và ghi hồ sơ thẩm định thành công ra tệp: {target_path}",
        "dry_run": False,
        "output_path": str(target_path),
        "summary": summary,
        "populated_rows": populated_rows
    }


def format_cli_report(res: Dict[str, Any]) -> str:
    """Định dạng báo cáo ra console."""
    lines = []
    lines.append("=" * 75)
    lines.append("BÁO CÁO ĐIỀN HỒ SƠ THẨM ĐỊNH GROUND TRUTH (POPULATE ADJUDICATION TEMPLATE)")
    lines.append("=" * 75)
    lines.append(f"Trạng thái: {res.get('status')}")
    lines.append(f"Thông điệp: {res.get('message')}")

    if not res.get("success"):
        lines.append("-" * 75)
        lines.append("DANH SÁCH LỖI PHÁT HIỆN:")
        for err in res.get("errors", []):
            lines.append(f" * {err}")
        lines.append("=" * 75)
        return "\n".join(lines)

    summary = res.get("summary") or {}
    lines.append("-" * 75)
    lines.append(f"1. Tổng số mẫu đã xử lý: {summary.get('total_items', 0)} mẫu")
    lines.append(f"2. Số mẫu đồng thuận (None): {summary.get('agreed_count', 0)} mẫu -> Gán decision_status = InReview")
    lines.append(f"3. Số mẫu bất đồng: {summary.get('disagreed_count', 0)} mẫu -> Gán decision_status = PendingAdjudication")

    bk = summary.get("disagreement_breakdown") or {}
    lines.append("\nPhân bổ chi tiết loại bất đồng:")
    lines.append(f" - [None] Đồng thuận hoàn toàn: {bk.get(DISAGREEMENT_NONE, 0)}")
    lines.append(f" - [SentimentOnly] Bất đồng cảm xúc: {bk.get(DISAGREEMENT_SENTIMENT_ONLY, 0)}")
    lines.append(f" - [TopicOnly] Bất đồng chủ đề: {bk.get(DISAGREEMENT_TOPIC_ONLY, 0)}")
    lines.append(f" - [Both] Bất đồng cả cảm xúc và chủ đề: {bk.get(DISAGREEMENT_BOTH, 0)}")

    st = summary.get("assigned_decision_status") or {}
    lines.append("\nPhân bổ trạng thái phê duyệt khởi tạo:")
    lines.append(f" - InReview (Chờ Lead Adjudicator ký duyệt): {st.get(STATUS_IN_REVIEW, 0)}")
    lines.append(f" - PendingAdjudication (Chờ Hội đồng hội chẩn): {st.get(STATUS_PENDING_ADJUDICATION, 0)}")
    lines.append(f" - Approved (Tự động duyệt): {st.get('Approved', 0)} (Cam kết KHÔNG tự động duyệt)")

    if res.get("dry_run"):
        lines.append("\n>> ĐANG CHẠY Ở CHẾ ĐỘ XEM TRƯỚC (DRY-RUN): KHÔNG CÓ TỆP NÀO BỊ THAY ĐỔI.")
    else:
        lines.append(f"\n>> ĐÃ XUẤT TỆP THÀNH CÔNG: {res.get('output_path')}")

    lines.append("=" * 75)
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(
        description="Ghép nối dữ liệu gán nhãn mù đôi vào tệp GROUND_TRUTH_ADJUDICATION_TEMPLATE.csv."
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
        "--template-in",
        type=str,
        default="benchmark/GROUND_TRUTH_ADJUDICATION_TEMPLATE.csv",
        help="Đường dẫn tệp template gốc (mặc định: benchmark/GROUND_TRUTH_ADJUDICATION_TEMPLATE.csv)"
    )
    parser.add_argument(
        "--eval-inputs",
        type=str,
        default="benchmark/eval_inputs.csv",
        help="Đường dẫn tệp eval_inputs.csv đối chiếu (mặc định: benchmark/eval_inputs.csv)"
    )
    parser.add_argument(
        "--comparison-json",
        type=str,
        default=None,
        help="Đường dẫn tệp kết quả đối soát JSON (tùy chọn; nếu không cung cấp, tiện ích tự gọi compare_annotators)"
    )
    parser.add_argument(
        "--template-out",
        type=str,
        default=None,
        help="Đường dẫn tệp template đầu ra sau khi điền (bắt buộc khi không chạy dry-run)"
    )
    parser.add_argument(
        "--allow-overwrite",
        action="store_true",
        help="Cho phép ghi đè tệp template-in nếu template-out trùng với template-in."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Chạy xem trước mà không ghi bất kỳ tệp nào ra đĩa."
    )

    args = parser.parse_args()

    # Nếu không cung cấp template-out và không có cờ dry-run, tự động bật dry-run và thông báo
    dry_run = args.dry_run
    if args.template_out is None and not dry_run:
        print("[LƯU Ý] Chưa cung cấp --template-out. Tự động chuyển sang chế độ xem trước (--dry-run).\n")
        dry_run = True

    result = populate_adjudication_template(
        template_in_src=args.template_in,
        file_a_src=args.file_a,
        file_b_src=args.file_b,
        eval_inputs_src=args.eval_inputs,
        comparison_src=args.comparison_json,
        dry_run=dry_run,
        template_out_path=args.template_out,
        allow_overwrite=args.allow_overwrite
    )

    print(format_cli_report(result))

    if result.get("success"):
        sys.exit(0)
    else:
        sys.exit(1)


if __name__ == "__main__":
    main()
