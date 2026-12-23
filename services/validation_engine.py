import os
import re
import json
from datetime import datetime, date
from typing import Dict, List, Any, Optional, Tuple, Set
import pandas as pd

import database as db
from services.data_understanding_agent import (
    DATA_TYPE_ADMISSIONS_LEAD,
    DATA_TYPE_TUITION_PAYMENT,
    DATA_TYPE_SEMESTER_GRADE,
    DATA_TYPE_STUDENT_AFFAIRS,
    DATA_TYPE_SOCIAL_MEDIA,
    DATA_TYPE_GENERAL,
    ALLOWED_DATA_TYPES,
    mask_sensitive_value
)
from services.schema_mapper import SchemaMapper, STANDARD_SCHEMAS, load_dataset_records


# ── BIỂU THỨC CHÍNH QUY KIỂM TRA ĐỊNH DẠNG ──────────────────────────────────
EMAIL_REGEX = re.compile(r'^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$')
# Số điện thoại VN: 10 chữ số bắt đầu bằng 0, hoặc dạng quốc tế +84 theo sau 9 chữ số
VIETNAMESE_PHONE_REGEX = re.compile(r'^(0|\+84)[0-9]{9}$')
ALLOWED_LETTER_GRADES = {'A', 'B', 'C', 'D', 'F', 'A+', 'B+', 'C+', 'D+', 'PASS', 'FAIL', 'P', 'M'}


def _parse_float(val: Any) -> Optional[float]:
    """Chuyển đổi giá trị sang float an toàn"""
    if val is None or isinstance(val, (list, tuple, dict, set)):
        return None
    if hasattr(val, 'size'):
        return None
    try:
        res = pd.isna(val)
        if hasattr(res, 'size'):
            return None
        if hasattr(res, 'all'):
            return None if res.all() else None
        if bool(res):
            return None
    except Exception:
        return None
    if isinstance(val, (int, float)):
        return float(val)
    try:
        clean_s = str(val).replace(',', '.').strip()
        # Nếu có nhiều dấu chấm (ví dụ: 1.000.000), loại bỏ dấu phân cách hàng nghìn
        if clean_s.count('.') > 1:
            clean_s = clean_s.replace('.', '')
        return float(clean_s)
    except (ValueError, TypeError):
        return None


def _parse_datetime(val: Any) -> Optional[datetime]:
    """Chuyển đổi giá trị sang datetime an toàn"""
    if val is None or isinstance(val, (list, tuple, dict, set)):
        return None
    if hasattr(val, 'size'):
        return None
    try:
        res = pd.isna(val)
        if hasattr(res, 'size'):
            return None
        if hasattr(res, 'all'):
            return None if res.all() else None
        if bool(res):
            return None
    except Exception:
        return None
    if isinstance(val, datetime):
        return val
    if isinstance(val, date):
        return datetime.combine(val, datetime.min.time())
    try:
        # Hỗ trợ định dạng ngày VN (ngày/tháng/năm) và chuẩn quốc tế
        parsed = pd.to_datetime(val, dayfirst=True, errors='coerce')
        if hasattr(parsed, 'size') and parsed.size == 0:
            return None
        try:
            if pd.isna(parsed):
                return None
        except Exception:
            return None
        return parsed.to_pydatetime()
    except Exception:
        return None


class ValidationEngine:
    """
    Validation Engine kiểm tra từng bản ghi theo schema và quy tắc nghiệp vụ.
    Phân loại bản ghi thành: Valid, Invalid, NeedsReview.
    Phát hiện dữ liệu trùng lặp trong file theo khóa nghiệp vụ cấu hình.
    Lưu ngoại lệ vào ExceptionRecords và cập nhật IngestionJobs.
    """

    @classmethod
    def validate_dataset(
        cls,
        records: List[Dict[str, Any]],
        mapping: Dict[str, str],
        data_type_name: str,
        department_code: Optional[str] = None,
        custom_rules: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Kiểm tra toàn bộ danh sách bản ghi:
        1. Ánh xạ các cột nguồn sang trường đích theo `mapping`.
        2. Kiểm tra cấu trúc, kiểu dữ liệu, miền giá trị.
        3. Kiểm tra quy tắc nghiệp vụ chuyên biệt từng phòng ban.
        4. Phát hiện trùng lặp trong cùng file theo khóa nghiệp vụ.
        5. Phân loại Valid, Invalid, NeedsReview.
        """
        if not custom_rules:
            custom_rules = {}

        schema_def = STANDARD_SCHEMAS.get(data_type_name, STANDARD_SCHEMAS[DATA_TYPE_GENERAL])
        fields_def = schema_def.get("fields", {})

        # Đảo ngược mapping: target_field -> source_column
        target_to_source: Dict[str, List[str]] = {}
        for s_col, t_field in mapping.items():
            if t_field:
                target_to_source.setdefault(t_field, []).append(s_col)

        # Kiểm tra xung đột nhiều cột cùng ánh xạ vào 1 trường
        conflict_fields = {t_field: s_cols for t_field, s_cols in target_to_source.items() if len(s_cols) > 1}

        # 1. Khởi tạo theo dõi trùng lặp theo khóa nghiệp vụ
        business_key_seen: Dict[Any, int] = {}
        validated_records = []
        all_exceptions = []

        valid_count = 0
        invalid_count = 0
        needs_review_count = 0

        for r_idx, raw_row in enumerate(records):
            row_index = raw_row.get("_row_index", r_idx + 2)
            
            # Tạo target record từ mapping
            target_data = {}
            for s_col, t_field in mapping.items():
                if t_field and s_col in raw_row:
                    target_data[t_field] = raw_row.get(s_col)

            row_errors: List[Dict[str, Any]] = []
            row_needs_review: List[Dict[str, Any]] = []

            # ── BƯỚC 1: KIỂM TRA XUNG ĐỘT CỘT ──────────────────────────────
            if conflict_fields:
                for c_field, s_cols in conflict_fields.items():
                    row_errors.append({
                        "field": c_field,
                        "type": "MultipleColumnsConflict",
                        "message": f"Nhiều cột nguồn ({', '.join(s_cols)}) cùng ánh xạ vào trường đích '{c_field}'."
                    })

            # ── BƯỚC 2: KIỂM TRA TRƯỜNG BẮT BUỘC CHUNG ────────────────────
            for field_name, field_spec in fields_def.items():
                if field_spec.get("required", False):
                    val = target_data.get(field_name)
                    if val is None or str(val).strip() == "":
                        row_errors.append({
                            "field": field_name,
                            "type": "MissingRequiredField",
                            "message": f"Trường bắt buộc '{field_name}' ({field_spec.get('description', '')}) bị thiếu hoặc rỗng."
                        })

            # ── BƯỚC 3: KIỂM TRA THEO NGHIỆP VỤ CHUYÊN BIỆT ───────────────
            if data_type_name == DATA_TYPE_ADMISSIONS_LEAD:
                cls._validate_admissions_lead(target_data, row_errors, row_needs_review, custom_rules)

            elif data_type_name == DATA_TYPE_TUITION_PAYMENT:
                cls._validate_tuition_payment(target_data, row_errors, row_needs_review, custom_rules)

            elif data_type_name == DATA_TYPE_SEMESTER_GRADE:
                cls._validate_semester_grade(target_data, row_errors, row_needs_review, custom_rules)

            elif data_type_name == DATA_TYPE_STUDENT_AFFAIRS:
                cls._validate_student_affairs(target_data, row_errors, row_needs_review, custom_rules)

            elif data_type_name == DATA_TYPE_SOCIAL_MEDIA:
                cls._validate_social_media(target_data, row_errors, row_needs_review, custom_rules)

            elif data_type_name == DATA_TYPE_GENERAL:
                row_needs_review.append({
                    "field": None,
                    "type": "GeneralDatasetUnconfirmed",
                    "message": "Dữ liệu chung cần được người dùng cấu hình quy tắc và xác nhận nghiệp vụ."
                })

            # ── BƯỚC 4: PHÁT HIỆN TRÙNG LẶP THEO KHÓA NGHIỆP VỤ ─────────────
            b_key = cls._extract_business_key(target_data, data_type_name)
            if b_key is not None:
                if b_key in business_key_seen:
                    prev_row = business_key_seen[b_key]
                    row_errors.append({
                        "field": "BusinessKey",
                        "type": "DuplicateRecordInFile",
                        "message": f"Bản ghi trùng lặp trong cùng file theo khóa nghiệp vụ với dòng #{prev_row} (Khóa: {b_key})."
                    })
                else:
                    business_key_seen[b_key] = row_index

            # ── BƯỚC 5: PHÂN LOẠI KẾT QUẢ CHO DÒNG NÀY ──────────────────────
            # Quy tắc nghiêm ngặt:
            # - Có row_errors -> Invalid
            # - Không có row_errors nhưng có row_needs_review -> NeedsReview
            # - Không có lỗi nào -> Valid
            if row_errors:
                status = "Invalid"
                invalid_count += 1
                for err in row_errors:
                    all_exceptions.append({
                        "row_index": row_index,
                        "raw_data": {k: v for k, v in raw_row.items() if not k.startswith('_')},
                        "error_field": err.get("field"),
                        "error_type": err.get("type", "ValidationError"),
                        "error_message": err.get("message", "Lỗi dữ liệu"),
                        "resolution_status": "Unresolved"
                    })
            elif row_needs_review:
                status = "NeedsReview"
                needs_review_count += 1
                for rev in row_needs_review:
                    all_exceptions.append({
                        "row_index": row_index,
                        "raw_data": {k: v for k, v in raw_row.items() if not k.startswith('_')},
                        "error_field": rev.get("field"),
                        "error_type": rev.get("type", "NeedsReview"),
                        "error_message": rev.get("message", "Cần xác minh dữ liệu"),
                        "resolution_status": "NeedsReview"
                    })
            else:
                status = "Valid"
                valid_count += 1

            validated_records.append({
                "row_index": row_index,
                "status": status,
                "target_data": target_data,
                "errors": row_errors,
                "review_notes": row_needs_review
            })

        total_records = len(records)

        return {
            "data_type": data_type_name,
            "department_code": department_code,
            "total_records": total_records,
            "valid_records": valid_count,
            "invalid_records": invalid_count,
            "needs_review_records": needs_review_count,
            "exception_count": len(all_exceptions),
            "exceptions": all_exceptions,
            "validated_records": validated_records
        }

    # ── LOGIC KIỂM TRA CHI TIẾT TỪNG NGHIỆP VỤ ──────────────────────────────
    @classmethod
    def _validate_admissions_lead(
        cls,
        data: Dict[str, Any],
        errors: List[Dict[str, Any]],
        needs_review: List[Dict[str, Any]],
        rules: Dict[str, Any]
    ):
        """Tuyển sinh: họ tên, ít nhất SĐT hoặc Email, chuẩn định dạng SĐT/Email, điểm thi"""
        full_name = data.get("FullName")
        phone = data.get("Phone")
        email = data.get("Email")
        gpa = data.get("GPA_Score")

        # 1. Kiểm tra họ tên
        if full_name:
            fn_str = str(full_name).strip()
            if len(fn_str) < 2:
                errors.append({
                    "field": "FullName",
                    "type": "InvalidNameFormat",
                    "message": "Họ và tên thí sinh quá ngắn hoặc không hợp lệ."
                })
            elif re.search(r'[0-9]', fn_str):
                errors.append({
                    "field": "FullName",
                    "type": "InvalidNameFormat",
                    "message": "Họ và tên thí sinh chứa ký tự số không hợp lệ."
                })

        # 2. Bắt buộc có ít nhất SĐT hoặc Email
        has_phone = bool(phone and str(phone).strip())
        has_email = bool(email and str(email).strip())
        if not has_phone and not has_email:
            errors.append({
                "field": "ContactInfo",
                "type": "MissingContactInfo",
                "message": "Hồ sơ tuyển sinh bắt buộc phải có ít nhất Số điện thoại hoặc Email liên hệ."
            })

        # 3. Định dạng SĐT nếu có
        if has_phone:
            clean_phone = re.sub(r'[\s\.\-\(\)]', '', str(phone).strip())
            if not VIETNAMESE_PHONE_REGEX.match(clean_phone):
                errors.append({
                    "field": "Phone",
                    "type": "InvalidPhoneFormat",
                    "message": f"Số điện thoại '{phone}' không đúng định dạng chuẩn Việt Nam (10 chữ số bắt đầu bằng 0)."
                })

        # 4. Định dạng Email nếu có
        if has_email:
            email_str = str(email).strip()
            if not EMAIL_REGEX.match(email_str):
                errors.append({
                    "field": "Email",
                    "type": "InvalidEmailFormat",
                    "message": f"Địa chỉ email '{email}' không đúng định dạng chuẩn."
                })

        # 5. Điểm xét tuyển / GPA
        if gpa is not None and str(gpa).strip() != "":
            parsed_gpa = _parse_float(gpa)
            if parsed_gpa is None:
                errors.append({
                    "field": "GPA_Score",
                    "type": "InvalidNumberFormat",
                    "message": f"Điểm xét tuyển '{gpa}' không thể chuyển đổi thành số."
                })
            else:
                max_score = rules.get("max_gpa_score", 30.0)  # Có thể thang 10 hoặc thang 30 (xét tuyển 3 môn)
                min_score = rules.get("min_gpa_score", 0.0)
                if parsed_gpa < min_score or parsed_gpa > max_score:
                    errors.append({
                        "field": "GPA_Score",
                        "type": "ScoreOutOfRange",
                        "message": f"Điểm xét tuyển ({parsed_gpa}) nằm ngoài miền cho phép ({min_score} - {max_score})."
                    })

    @classmethod
    def _validate_tuition_payment(
        cls,
        data: Dict[str, Any],
        errors: List[Dict[str, Any]],
        needs_review: List[Dict[str, Any]],
        rules: Dict[str, Any]
    ):
        """Tài vụ: Số tiền phải > 0, ngày giao dịch hợp lệ, thiếu mã sinh viên cần đối soát"""
        amount_raw = data.get("Amount")
        date_raw = data.get("TransactionDate")
        student_id = data.get("StudentID")

        # 1. Số tiền bắt buộc và phải là số dương
        if amount_raw is not None and str(amount_raw).strip() != "":
            amount = _parse_float(amount_raw)
            if amount is None:
                errors.append({
                    "field": "Amount",
                    "type": "InvalidNumberFormat",
                    "message": f"Số tiền '{amount_raw}' không thể chuyển đổi thành số hợp lệ."
                })
            elif amount <= 0:
                errors.append({
                    "field": "Amount",
                    "type": "InvalidPaymentAmount",
                    "message": f"Số tiền nộp phải là số dương lớn hơn 0 (Giá trị hiện tại: {amount})."
                })
        else:
            errors.append({
                "field": "Amount",
                "type": "MissingRequiredField",
                "message": "Số tiền giao dịch không được để trống."
            })

        # 2. Ngày giao dịch
        if date_raw is not None and str(date_raw).strip() != "":
            parsed_date = _parse_datetime(date_raw)
            if parsed_date is None:
                errors.append({
                    "field": "TransactionDate",
                    "type": "InvalidDateFormat",
                    "message": f"Ngày giao dịch '{date_raw}' không đúng định dạng ngày tháng hợp lệ."
                })
            else:
                # Không được là ngày quá xa trong tương lai (cho phép lệch 1 ngày do múi giờ)
                now = datetime.now()
                if (parsed_date - now).days > 1:
                    errors.append({
                        "field": "TransactionDate",
                        "type": "FutureTransactionDate",
                        "message": f"Ngày giao dịch ({parsed_date.strftime('%Y-%m-%d')}) không thể vượt quá thời gian hiện tại."
                    })
        else:
            errors.append({
                "field": "TransactionDate",
                "type": "MissingRequiredField",
                "message": "Ngày giao dịch không được để trống."
            })

        # 3. Cần đối soát nếu thiếu mã sinh viên
        if not student_id or str(student_id).strip() == "":
            needs_review.append({
                "field": "StudentID",
                "type": "ReconciliationNeeded",
                "message": "Giao dịch thiếu Mã sinh viên xác định chủ khoản nộp; cần kế toán đối chiếu đối soát."
            })

    @classmethod
    def _validate_semester_grade(
        cls,
        data: Dict[str, Any],
        errors: List[Dict[str, Any]],
        needs_review: List[Dict[str, Any]],
        rules: Dict[str, Any]
    ):
        """Đào tạo: Điểm số thang 10 (0-10), điểm chữ, KHÔNG tự áp đặt công thức khi chưa có trọng số"""
        score_fields = ["AttendanceScore", "MidtermScore", "FinalScore", "TotalScore"]
        parsed_scores: Dict[str, float] = {}

        for sf in score_fields:
            val = data.get(sf)
            if val is not None and str(val).strip() != "":
                f_val = _parse_float(val)
                if f_val is None:
                    errors.append({
                        "field": sf,
                        "type": "InvalidNumberFormat",
                        "message": f"Giá trị điểm '{val}' tại trường '{sf}' không phải là số hợp lệ."
                    })
                elif f_val < 0.0 or f_val > 10.0:
                    errors.append({
                        "field": sf,
                        "type": "ScoreOutOfRange",
                        "message": f"Điểm '{sf}' ({f_val}) nằm ngoài thang điểm 10 (0.0 - 10.0)."
                    })
                else:
                    parsed_scores[sf] = f_val

        # Kiểm tra điểm chữ nếu có
        letter = data.get("LetterGrade")
        if letter and str(letter).strip():
            l_str = str(letter).strip().upper()
            if l_str not in ALLOWED_LETTER_GRADES:
                errors.append({
                    "field": "LetterGrade",
                    "type": "InvalidLetterGrade",
                    "message": f"Điểm chữ '{letter}' không thuộc danh mục điểm chữ hợp lệ ({', '.join(sorted(ALLOWED_LETTER_GRADES))})."
                })

        # CHỈ kiểm tra công thức tính điểm nếu có cấu hình trọng số cụ thể
        weights = rules.get("score_weights")
        if weights and isinstance(weights, dict):
            # Ví dụ: {"AttendanceScore": 0.1, "MidtermScore": 0.3, "FinalScore": 0.6}
            # Kiểm tra xem có đủ các điểm thành phần để tính không
            has_all_components = all(comp in parsed_scores for comp in weights.keys())
            if has_all_components and "TotalScore" in parsed_scores:
                expected_total = sum(parsed_scores[comp] * w for comp, w in weights.items())
                actual_total = parsed_scores["TotalScore"]
                # Cho phép dung sai làm tròn 0.2
                if abs(expected_total - actual_total) > 0.2:
                    errors.append({
                        "field": "TotalScore",
                        "type": "FormulaMismatch",
                        "message": f"Điểm tổng kết ({actual_total}) không khớp với công thức trọng số cấu hình (Kỳ vọng: {expected_total:.2f})."
                    })

    @classmethod
    def _validate_student_affairs(
        cls,
        data: Dict[str, Any],
        errors: List[Dict[str, Any]],
        needs_review: List[Dict[str, Any]],
        rules: Dict[str, Any]
    ):
        """Công tác sinh viên: Điểm rèn luyện 0-100, học tập, các trường chế độ chỉ ghi nhận đánh dấu review"""
        drl_raw = data.get("TrainingScore")
        gpa_raw = data.get("AcademicScore")

        if drl_raw is not None and str(drl_raw).strip() != "":
            drl = _parse_float(drl_raw)
            if drl is None:
                errors.append({
                    "field": "TrainingScore",
                    "type": "InvalidNumberFormat",
                    "message": f"Điểm rèn luyện '{drl_raw}' không thể chuyển đổi thành số."
                })
            elif drl < 0.0 or drl > 100.0:
                errors.append({
                    "field": "TrainingScore",
                    "type": "ScoreOutOfRange",
                    "message": f"Điểm rèn luyện ({drl}) nằm ngoài thang điểm 0 - 100."
                })

        if gpa_raw is not None and str(gpa_raw).strip() != "":
            gpa = _parse_float(gpa_raw)
            if gpa is None:
                errors.append({
                    "field": "AcademicScore",
                    "type": "InvalidNumberFormat",
                    "message": f"Điểm học tập '{gpa_raw}' không thể chuyển đổi thành số."
                })
            elif gpa < 0.0 or gpa > 10.0:
                errors.append({
                    "field": "AcademicScore",
                    "type": "ScoreOutOfRange",
                    "message": f"Điểm học tập ({gpa}) nằm ngoài thang điểm 10."
                })

        # Học bổng hoặc kỷ luật: Không tự quyết định, đánh dấu cần xác minh nếu có dữ liệu
        disc = data.get("DisciplinaryStatus")
        if disc and str(disc).strip() and str(disc).strip().lower() not in ['khong', 'none', 'k', '0', 'binh thuong']:
            needs_review.append({
                "field": "DisciplinaryStatus",
                "type": "DisciplinaryVerificationNeeded",
                "message": f"Hồ sơ có thông tin kỷ luật/vi phạm ('{disc}'); cần CTSV xác minh văn bản chính thức."
            })

    @classmethod
    def _validate_social_media(
        cls,
        data: Dict[str, Any],
        errors: List[Dict[str, Any]],
        needs_review: List[Dict[str, Any]],
        rules: Dict[str, Any]
    ):
        """Marketing: Nội dung không rỗng, các trường số đếm không âm, ngày hợp lệ"""
        content = data.get("content")
        comment_text = data.get("comment_text")

        has_content = bool(content and str(content).strip())
        has_comment = bool(comment_text and str(comment_text).strip())

        if not has_content and not has_comment:
            errors.append({
                "field": "Content",
                "type": "MissingContent",
                "message": "Bản ghi mạng xã hội không có nội dung bài viết hoặc nội dung bình luận."
            })

        for count_field in ["like_count", "comment_count", "share_count", "comment_likes"]:
            val = data.get(count_field)
            if val is not None and str(val).strip() != "":
                c_val = _parse_float(val)
                if c_val is None or c_val < 0:
                    errors.append({
                        "field": count_field,
                        "type": "InvalidCountNumber",
                        "message": f"Trường số đếm '{count_field}' ({val}) phải là số không âm."
                    })

    # ── TRÍCH XUẤT KHÓA NGHIỆP VỤ ĐỂ PHÁT HIỆN TRÙNG LẶP ────────────────────
    @classmethod
    def _extract_business_key(cls, data: Dict[str, Any], data_type_name: str) -> Optional[str]:
        """
        Trích xuất khóa nghiệp vụ duy nhất trong file:
        - AdmissionsLead: Phone (hoặc Email nếu không có Phone)
        - TuitionPayment: BankReferenceCode
        - SemesterGrade: StudentID + CourseCode + Semester
        - StudentAffairsRecord: StudentID + Semester
        - SocialMediaDataset: external_post_id hoặc external_comment_id
        """
        if data_type_name == DATA_TYPE_ADMISSIONS_LEAD:
            phone = data.get("Phone")
            if phone and str(phone).strip():
                clean_p = re.sub(r'[\s\.\-\(\)]', '', str(phone).strip())
                return f"Phone:{clean_p}"
            email = data.get("Email")
            if email and str(email).strip():
                return f"Email:{str(email).strip().lower()}"
            return None

        elif data_type_name == DATA_TYPE_TUITION_PAYMENT:
            ref = data.get("BankReferenceCode")
            if ref and str(ref).strip():
                return f"BankRef:{str(ref).strip().upper()}"
            return None

        elif data_type_name == DATA_TYPE_SEMESTER_GRADE:
            sid = data.get("StudentID")
            cc = data.get("CourseCode")
            sem = data.get("Semester") or "Default"
            sec = data.get("ClassSection") or "Default"
            if sid and cc and str(sid).strip() and str(cc).strip():
                return f"Grade:{str(sid).strip().upper()}_{str(cc).strip().upper()}_{str(sem).strip()}_{str(sec).strip()}"
            return None

        elif data_type_name == DATA_TYPE_STUDENT_AFFAIRS:
            sid = data.get("StudentID")
            sem = data.get("Semester") or "Default"
            if sid and str(sid).strip():
                return f"SA:{str(sid).strip().upper()}_{str(sem).strip()}"
            return None

        elif data_type_name == DATA_TYPE_SOCIAL_MEDIA:
            pid = data.get("external_post_id")
            cid = data.get("external_comment_id")
            if pid and str(pid).strip():
                return f"Post:{str(pid).strip()}"
            if cid and str(cid).strip():
                return f"Comment:{str(cid).strip()}"
            return None

        return None

    @classmethod
    def sanitize_custom_rules(cls, data_type_name: str, rules: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Kiểm soát và làm sạch các quy tắc tùy chỉnh do client gửi:
        - Giới hạn danh sách các trường được phép cấu hình theo từng loại nghiệp vụ.
        - Kiểm tra biên giá trị hợp lệ (bounds check do backend kiểm soát).
        - Tuyệt đối không cho phép client vô hiệu hóa các ràng buộc bắt buộc (như Amount > 0, Phone format...).
        """
        if not rules or not isinstance(rules, dict):
            return {}

        clean_rules = {}

        if data_type_name == DATA_TYPE_ADMISSIONS_LEAD:
            # Cho phép cấu hình thang điểm GPA / Xét tuyển trong ngưỡng an toàn [0, 30]
            if "min_gpa_score" in rules:
                try:
                    min_gpa = float(rules["min_gpa_score"])
                    clean_rules["min_gpa_score"] = max(0.0, min(min_gpa, 10.0))
                except (ValueError, TypeError):
                    pass

            if "max_gpa_score" in rules:
                try:
                    max_gpa = float(rules["max_gpa_score"])
                    clean_rules["max_gpa_score"] = max(1.0, min(max_gpa, 30.0))
                except (ValueError, TypeError):
                    pass

            if "min_gpa_score" in clean_rules and "max_gpa_score" in clean_rules:
                if clean_rules["min_gpa_score"] >= clean_rules["max_gpa_score"]:
                    clean_rules.pop("min_gpa_score", None)
                    clean_rules.pop("max_gpa_score", None)

        elif data_type_name == DATA_TYPE_SEMESTER_GRADE:
            # Cho phép cấu hình trọng số điểm thành phần (score_weights)
            if "score_weights" in rules and isinstance(rules["score_weights"], dict):
                allowed_components = {"AttendanceScore", "MidtermScore", "FinalScore"}
                weights = {}
                for comp, w in rules["score_weights"].items():
                    if comp in allowed_components:
                        try:
                            w_float = float(w)
                            if 0.0 < w_float < 1.0:
                                weights[comp] = round(w_float, 2)
                        except (ValueError, TypeError):
                            pass
                # Tổng trọng số phải xấp xỉ 1.0 (cho phép dung sai 0.95 - 1.05)
                if weights and 0.95 <= sum(weights.values()) <= 1.05:
                    clean_rules["score_weights"] = weights

        return clean_rules

    # ── LƯU NGOẠI LỆ VÀ CẬP NHẬT TRẠNG THÁI INGESTION JOBS ───────────────────
    @classmethod
    def execute_and_save_validation(
        cls,
        job_id: int,
        user_id: int,
        mapping: Optional[Dict[str, str]] = None,
        confirmed_data_type: Optional[str] = None,
        custom_rules: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Thực thi kiểm tra dữ liệu cho IngestionJob và cập nhật DB nguyên tử (Atomic Transaction):
        1. Kiểm tra job và xác thực quyền.
        2. Kiểm tra tính hợp lệ của confirmed_data_type và mapping gửi từ client.
        3. Làm sạch custom_rules chống vô hiệu hóa kiểm tra bắt buộc.
        4. Đọc dữ liệu từ file lưu trữ của job.
        5. Chạy validate_dataset.
        6. Lưu ngoại lệ mới và cập nhật IngestionJobs trong CÙNG 1 GIAO DỊCH (rollback nếu lỗi).
        7. Ghi AuditLogs.
        """
        job = db.get_ingestion_job(job_id)
        if not job:
            raise ValueError(f"Không tìm thấy phiên tiếp nhận dữ liệu với JobID #{job_id}.")

        file_path = job.get("FilePath")
        if not file_path or not os.path.exists(file_path):
            raise FileNotFoundError(f"File nguồn của Job #{job_id} không tồn tại trên hệ thống.")

        clf_details = job.get("ClassificationDetails") or {}
        detected_type = job.get("DetectedDataType")
        job_status_orig = job.get("Status")

        # 1. Kiểm soát chặt chẽ confirmed_data_type
        if confirmed_data_type:
            if confirmed_data_type not in ALLOWED_DATA_TYPES:
                raise ValueError(f"Loại dữ liệu '{confirmed_data_type}' không hợp lệ hoặc không thuộc danh mục hệ thống.")
            if confirmed_data_type == DATA_TYPE_GENERAL:
                raise ValueError("Không thể xác nhận loại dữ liệu thành GeneralDataset để kiểm tra nghiệp vụ.")

            # File hỗn hợp: phải khớp với 1 trong các sheet nghiệp vụ đã nhận diện
            if clf_details.get("is_mixed") and clf_details.get("sheet_classifications"):
                valid_sheet_types = {
                    s.get("data_type") for s in clf_details["sheet_classifications"].values()
                    if s.get("data_type") and s.get("data_type") != DATA_TYPE_GENERAL
                }
                if valid_sheet_types and confirmed_data_type not in valid_sheet_types:
                    raise ValueError(
                        f"Loại dữ liệu '{confirmed_data_type}' không khớp với các nghiệp vụ được nhận diện trong file hỗn hợp: "
                        f"{', '.join(sorted(valid_sheet_types))}."
                    )

            # Job đã phân loại chắc chắn và không có cảnh báo: không cho phép tự ý đổi data_type nhằm lách luật
            if job_status_orig not in ["NeedsConfirmation", "Unrecognized"] and not clf_details.get("needs_confirmation") and not clf_details.get("is_mixed"):
                if detected_type and confirmed_data_type != detected_type:
                    raise ValueError(
                        f"Không thể thay đổi loại dữ liệu từ '{detected_type}' sang '{confirmed_data_type}' "
                        f"cho phiên tiếp nhận đã được định loại chắc chắn."
                    )

            data_type = confirmed_data_type
        else:
            data_type = detected_type

        if not data_type or data_type == DATA_TYPE_GENERAL:
            raise ValueError("Chưa xác nhận loại dữ liệu nghiệp vụ cho file. Vui lòng xác nhận trước khi validate.")

        dept_id = job.get("DepartmentID")

        # 2. Đọc dữ liệu từ file
        records, columns = load_dataset_records(file_path)
        if not records:
            raise ValueError("File tải lên không có bản ghi dữ liệu nào để kiểm tra.")

        # 3. Kiểm soát cấu hình mapping gửi từ client
        final_mapping = mapping
        if final_mapping:
            if not isinstance(final_mapping, dict):
                raise ValueError("Cấu hình mapping phải là một JSON object dạng {cột_nguồn: trường_đích}.")

            schema_fields = STANDARD_SCHEMAS.get(data_type, {}).get("fields", {})
            invalid_targets = [t for t in final_mapping.values() if t and t not in schema_fields]
            if invalid_targets:
                raise ValueError(
                    f"Các trường đích sau không thuộc schema chuẩn của '{data_type}': "
                    f"{', '.join(sorted(set(invalid_targets)))}."
                )
        else:
            preview = SchemaMapper.generate_mapping_preview(
                source_columns=columns,
                data_type_name=data_type,
                department_id=dept_id,
                use_approved_mapping_if_exists=True
            )
            final_mapping = preview["mapped_fields"]

            if not preview.get("can_validate", False) and data_type != DATA_TYPE_SOCIAL_MEDIA:
                missing = preview.get("missing_required_fields", [])
                conflicts = preview.get("conflicts", [])
                raise ValueError(
                    f"Cấu hình ánh xạ chưa đủ điều kiện kiểm tra: "
                    f"Thiếu trường bắt buộc [{', '.join(missing)}], "
                    f"Xung đột [{len(conflicts)} trường]. Vui lòng cung cấp mapping hợp lệ."
                )

        # 4. Làm sạch rules từ client qua danh mục giới hạn backend kiểm soát
        sanitized_rules = cls.sanitize_custom_rules(data_type, custom_rules)

        # 5. Chạy validation
        val_result = cls.validate_dataset(
            records=records,
            mapping=final_mapping,
            data_type_name=data_type,
            department_code=job.get("DepartmentCode"),
            custom_rules=sanitized_rules
        )

        total_rec = val_result["total_records"]
        valid_rec = val_result["valid_records"]
        invalid_rec = val_result["invalid_records"]
        needs_review_rec = val_result["needs_review_records"]
        exceptions = val_result["exceptions"]

        # Trạng thái job mới (TUYỆT ĐỐI không phải Completed trong Giai đoạn 4)
        if invalid_rec == 0 and needs_review_rec == 0:
            job_status = "Validated"
        elif invalid_rec == 0 and needs_review_rec > 0:
            job_status = "NeedsReview"
        else:
            job_status = "ValidationFailed" if valid_rec == 0 else "ValidatedWithExceptions"

        # 6. Thay thế ngoại lệ và cập nhật IngestionJobs NGUYÊN TỬ (Atomic Transaction)
        # Nếu bất kỳ câu lệnh nào thất bại -> rollback toàn bộ, giữ nguyên ngoại lệ cũ
        db.save_validation_results_atomic(
            job_id=job_id,
            status=job_status,
            total_records=total_rec,
            valid_records=valid_rec,
            exception_records_count=len(exceptions),
            exception_items=exceptions
        )

        # 7. Ghi AuditLogs
        db.log_audit_action(
            actor_id=user_id,
            actor_type='User',
            department_id=dept_id,
            action_name='ValidateDataset',
            target_entity='IngestionJobs',
            target_id=job_id,
            details={
                "data_type": data_type,
                "total_records": total_rec,
                "valid_records": valid_rec,
                "invalid_records": invalid_rec,
                "needs_review_records": needs_review_rec,
                "status": job_status
            }
        )

        # Chuẩn bị mẫu ngoại lệ đã che thông tin nhạy cảm để trả về API an toàn
        masked_samples = []
        for exc in exceptions[:10]:
            masked_raw = {}
            for k, v in exc["raw_data"].items():
                masked_raw[k] = mask_sensitive_value(v)
            masked_samples.append({
                "row_index": exc["row_index"],
                "error_field": exc["error_field"],
                "error_type": exc["error_type"],
                "error_message": exc["error_message"],
                "resolution_status": exc["resolution_status"],
                "sample_data": masked_raw
            })

        return {
            "job_id": job_id,
            "status": job_status,
            "data_type": data_type,
            "total_records": total_rec,
            "valid_records": valid_rec,
            "invalid_records": invalid_rec,
            "needs_review_records": needs_review_rec,
            "exception_count": len(exceptions),
            "exceptions_sample": masked_samples
        }
