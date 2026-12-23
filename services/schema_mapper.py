import os
import io
import re
import json
import unicodedata
from typing import Dict, List, Any, Optional, Tuple
import pandas as pd
import numpy as np

import database as db
from services.data_understanding_agent import (
    DATA_TYPE_ADMISSIONS_LEAD,
    DATA_TYPE_TUITION_PAYMENT,
    DATA_TYPE_SEMESTER_GRADE,
    DATA_TYPE_STUDENT_AFFAIRS,
    DATA_TYPE_SOCIAL_MEDIA,
    DATA_TYPE_GENERAL,
    ALLOWED_DATA_TYPES
)
from services.social_data_importer import (
    POST_CONTENT_ALIASES,
    POST_ID_ALIASES,
    POST_AUTHOR_ALIASES,
    POST_DATE_ALIASES,
    POST_URL_ALIASES,
    POST_LIKE_ALIASES,
    POST_COMMENT_COUNT_ALIASES,
    POST_SHARE_ALIASES,
    COMMENT_TEXT_ALIASES,
    COMMENT_ID_ALIASES,
    COMMENT_AUTHOR_ALIASES,
    COMMENT_DATE_ALIASES,
    COMMENT_LIKE_ALIASES
)


def remove_accents(text: str) -> str:
    """Loại bỏ dấu tiếng Việt để chuẩn hóa tên cột (bao gồm xử lý đ/Đ)"""
    if not isinstance(text, str):
        text = str(text)
    text = text.replace('đ', 'd').replace('Đ', 'd')
    nfkd = unicodedata.normalize('NFD', text.strip().lower())
    return ''.join(c for c in nfkd if unicodedata.category(c) != 'Mn')


def normalize_column_name(col: str) -> str:
    """Chuẩn hóa tên cột: chữ thường, không dấu, bỏ khoảng trắng và ký tự đặc biệt"""
    if not isinstance(col, str):
        col = str(col)
    no_acc = remove_accents(col)
    return re.sub(r'[^a-z0-9]', '', no_acc)


# ── CẤU HÌNH SCHEMA CHUẨN CHO TỪNG LOẠI NGHIỆP VỤ ────────────────────────────
STANDARD_SCHEMAS: Dict[str, Dict[str, Any]] = {
    DATA_TYPE_ADMISSIONS_LEAD: {
        "department_code": "TS",
        "name": "Tuyển sinh - AdmissionsLead",
        "fields": {
            "FullName": {"type": "string", "required": True, "description": "Họ và tên thí sinh / người đăng ký"},
            "Phone": {"type": "string", "required": False, "description": "Số điện thoại liên hệ"},
            "Email": {"type": "string", "required": False, "description": "Địa chỉ thư điện tử"},
            "HighSchool": {"type": "string", "required": False, "description": "Trường THPT đã học"},
            "Province": {"type": "string", "required": False, "description": "Tỉnh / Thành phố cư trú"},
            "InterestedMajor": {"type": "string", "required": False, "description": "Ngành học quan tâm / đăng ký"},
            "GPA_Score": {"type": "number", "required": False, "description": "Điểm xét tuyển / Điểm trung bình"},
            "Source": {"type": "string", "required": False, "description": "Nguồn tiếp cận lead"}
        },
        "conditional_requirements": [
            {
                "rule": "at_least_one",
                "fields": ["Phone", "Email"],
                "message": "Hồ sơ tuyển sinh bắt buộc phải có ít nhất một trong hai thông tin liên hệ: Số điện thoại hoặc Email."
            }
        ],
        "business_key_candidates": [["Phone"], ["Email"]]
    },
    DATA_TYPE_TUITION_PAYMENT: {
        "department_code": "TV",
        "name": "Tài vụ - TuitionPayment",
        "fields": {
            "StudentID": {"type": "string", "required": False, "description": "Mã số sinh viên"},
            "Amount": {"type": "number", "required": True, "description": "Số tiền thanh toán (> 0)"},
            "TransactionDate": {"type": "datetime", "required": True, "description": "Ngày giờ thực hiện giao dịch"},
            "BankReferenceCode": {"type": "string", "required": False, "description": "Mã giao dịch ngân hàng / Số biên lai"},
            "TransferContent": {"type": "string", "required": False, "description": "Nội dung chuyển khoản"},
            "Semester": {"type": "string", "required": False, "description": "Học kỳ thu phí"},
            "Status": {"type": "string", "required": False, "description": "Trạng thái giao dịch"}
        },
        "conditional_requirements": [
            {
                "rule": "reconciliation_warning",
                "fields": ["StudentID"],
                "message": "Thiếu mã sinh viên hoặc thông tin xác minh chủ khoản nộp; cần đánh dấu đối soát kế toán."
            }
        ],
        "business_key_candidates": [["BankReferenceCode"], ["StudentID", "Amount", "TransactionDate"]]
    },
    DATA_TYPE_SEMESTER_GRADE: {
        "department_code": "DT",
        "name": "Đào tạo - SemesterGrade",
        "fields": {
            "StudentID": {"type": "string", "required": True, "description": "Mã số sinh viên"},
            "CourseCode": {"type": "string", "required": True, "description": "Mã học phần / môn học"},
            "ClassSection": {"type": "string", "required": False, "description": "Lớp học phần / nhóm lớp"},
            "AttendanceScore": {"type": "number", "required": False, "description": "Điểm chuyên cần (thang 10)"},
            "MidtermScore": {"type": "number", "required": False, "description": "Điểm giữa kỳ (thang 10)"},
            "FinalScore": {"type": "number", "required": False, "description": "Điểm cuối kỳ / thi (thang 10)"},
            "TotalScore": {"type": "number", "required": False, "description": "Điểm tổng kết học phần"},
            "LetterGrade": {"type": "string", "required": False, "description": "Điểm chữ (A, B, C, D, F...)"},
            "Semester": {"type": "string", "required": False, "description": "Học kỳ"}
        },
        "conditional_requirements": [
            {
                "rule": "at_least_one",
                "fields": ["TotalScore", "FinalScore", "MidtermScore", "AttendanceScore", "LetterGrade"],
                "message": "Bảng điểm phải chứa ít nhất một cột điểm số hoặc điểm chữ."
            }
        ],
        "business_key_candidates": [["StudentID", "CourseCode", "Semester", "ClassSection"], ["StudentID", "CourseCode"]]
    },
    DATA_TYPE_STUDENT_AFFAIRS: {
        "department_code": "CTSV",
        "name": "Công tác sinh viên - StudentAffairsRecord",
        "fields": {
            "StudentID": {"type": "string", "required": True, "description": "Mã số sinh viên"},
            "Semester": {"type": "string", "required": False, "description": "Học kỳ áp dụng"},
            "AcademicScore": {"type": "number", "required": False, "description": "Điểm học tập (GPA)"},
            "TrainingScore": {"type": "number", "required": False, "description": "Điểm rèn luyện (thang 0-100)"},
            "ScholarshipLevel": {"type": "string", "required": False, "description": "Mức học bổng đề xuất/xét duyệt"},
            "DisciplinaryStatus": {"type": "string", "required": False, "description": "Tình trạng kỷ luật / vi phạm"},
            "EligibilityStatus": {"type": "string", "required": False, "description": "Tình trạng đủ điều kiện hồ sơ"}
        },
        "conditional_requirements": [],
        "business_key_candidates": [["StudentID", "Semester"], ["StudentID"]]
    },
    DATA_TYPE_SOCIAL_MEDIA: {
        "department_code": "MKT",
        "name": "Marketing - SocialMediaDataset",
        "fields": {
            "external_post_id": {"type": "string", "required": False, "description": "Mã định danh bài viết"},
            "content": {"type": "string", "required": False, "description": "Nội dung bài viết"},
            "author": {"type": "string", "required": False, "description": "Tác giả / người đăng"},
            "posted_date": {"type": "datetime", "required": False, "description": "Ngày giờ đăng bài"},
            "like_count": {"type": "number", "required": False, "description": "Lượt thích bài viết"},
            "comment_count": {"type": "number", "required": False, "description": "Lượt bình luận"},
            "share_count": {"type": "number", "required": False, "description": "Lượt chia sẻ"},
            "url": {"type": "string", "required": False, "description": "Đường dẫn bài viết"},
            "external_comment_id": {"type": "string", "required": False, "description": "Mã định danh bình luận"},
            "comment_text": {"type": "string", "required": False, "description": "Nội dung bình luận"},
            "comment_author": {"type": "string", "required": False, "description": "Người bình luận"},
            "comment_date": {"type": "datetime", "required": False, "description": "Ngày giờ bình luận"},
            "comment_likes": {"type": "number", "required": False, "description": "Lượt thích bình luận"}
        },
        "conditional_requirements": [
            {
                "rule": "at_least_one",
                "fields": ["content", "comment_text"],
                "message": "Dữ liệu mạng xã hội phải có nội dung bài viết hoặc nội dung bình luận."
            }
        ],
        "business_key_candidates": [["external_post_id"], ["external_comment_id"], ["content"]]
    },
    DATA_TYPE_GENERAL: {
        "department_code": None,
        "name": "Dữ liệu chung - GeneralDataset",
        "fields": {},
        "conditional_requirements": [],
        "business_key_candidates": []
    }
}


# ── TỪ ĐIỂN ALIAS TOÀN DIỆN CHO TỪNG LOẠI DỮ LIỆU (VIỆT & ANH) ─────────────
DOMAIN_FIELD_ALIASES: Dict[str, Dict[str, List[str]]] = {
    DATA_TYPE_ADMISSIONS_LEAD: {
        "FullName": [
            "hoten", "fullname", "name", "hotenthisinh", "tenthisinh", "hotenhocsinh",
            "tenhocsinh", "thisinh", "hocsinh", "hovaten", "tenkhachhang", "leadname",
            "full_name", "candidate_name", "student_name", "contact_name", "ten"
        ],
        "Phone": [
            "sodienthoai", "sdt", "phone", "phonenumber", "telephone", "mobile",
            "dienthoai", "tel", "cellphone", "contactnumber", "so_dien_thoai", "phone_number"
        ],
        "Email": [
            "email", "thudientu", "emailaddress", "mail", "diachiemail", "e_mail",
            "email_address", "thu_dien_tu", "student_email"
        ],
        "HighSchool": [
            "truongthpt", "thpt", "highschool", "truongcap3", "cap3", "truong",
            "school", "high_school", "secondary_school", "ten_truong_thpt", "truong_thpt"
        ],
        "Province": [
            "tinhthanh", "tinh", "thanhpho", "province", "city", "quequan",
            "diaphuong", "tinh_thanh", "tinh_tp", "hokhau", "location"
        ],
        "InterestedMajor": [
            "nganhquantam", "nganhdangky", "nganhhoc", "chuyennganh", "major",
            "program", "interestedmajor", "nganh_hoc", "nganh_dang_ky", "nganh_quan_tam",
            "khoahocquantam", "nganh"
        ],
        "GPA_Score": [
            "gpa", "diemxettuyen", "diemgpa", "diemtb", "diemtrungbinh", "score",
            "diem_xet_tuyen", "diem_thpt", "diemtongkettotnghiep", "gpa_score", "diem"
        ],
        "Source": [
            "nguonlead", "nguon", "kenhtiepcan", "utmsource", "leadsource", "source",
            "campaign", "nguon_lead", "kenh", "lead_source", "utm_source"
        ]
    },
    DATA_TYPE_TUITION_PAYMENT: {
        "StudentID": [
            "masinhvien", "mssv", "studentid", "masv", "student_id", "ma_sv",
            "ma_sinh_vien", "id_sinhvien", "ma_hoc_sinh", "mahocsinh"
        ],
        "Amount": [
            "sotien", "amount", "sotiennop", "tienhoc", "hocphi", "tongtien",
            "thanhtien", "sotienphainop", "tuition", "paymentamount", "tien",
            "so_tien", "so_tien_nop", "amount_paid", "total_amount"
        ],
        "TransactionDate": [
            "ngaygiaodich", "ngaythanhtoan", "ngaynop", "transactiondate", "paymentdate",
            "date", "transdate", "ngay_nop", "ngay_gd", "ngay_thanh_toan", "ngay",
            "transaction_date", "payment_date"
        ],
        "BankReferenceCode": [
            "magiaodich", "transactionid", "bankreferencecode", "bankref", "transid",
            "sobienlai", "receiptno", "receipt", "hoadon", "invoiceno", "ma_gd",
            "so_bien_lai", "transaction_id", "ref_code", "reference_number"
        ],
        "TransferContent": [
            "noidungchuyenkhoan", "transfercontent", "noidung", "description",
            "noidungck", "memo", "content", "noi_dung_chuyen_khoan", "noi_dung_ck"
        ],
        "Semester": [
            "hocky", "semester", "namhoc", "term", "hoc_ky", "dotthu", "ky_hoc"
        ],
        "Status": [
            "trangthai", "status", "tinhtrang", "paymentstatus", "trang_thai"
        ]
    },
    DATA_TYPE_SEMESTER_GRADE: {
        "StudentID": [
            "masinhvien", "mssv", "studentid", "masv", "student_id", "ma_sv",
            "ma_sinh_vien", "id_sinhvien"
        ],
        "CourseCode": [
            "mamonhoc", "mamon", "mahocphan", "coursecode", "subjectcode", "subjectid",
            "mhp", "ma_mon_hoc", "ma_hoc_phan", "course_code", "subject_code"
        ],
        "ClassSection": [
            "lophocphan", "malop", "classsection", "lop", "section", "nhommonhoc",
            "lop_hoc_phan", "class_section", "ma_lop"
        ],
        "AttendanceScore": [
            "diemchuyencan", "chuyencan", "attendancescore", "diemcc", "cc",
            "diem_chuyen_can", "attendance_score", "attendance"
        ],
        "MidtermScore": [
            "diemgiuaky", "giuaky", "midtermscore", "diemgk", "gk",
            "diem_giua_ky", "midterm_score", "midterm"
        ],
        "FinalScore": [
            "diemcuoiky", "cuoiky", "finalscore", "diemthi", "diemck", "ck",
            "diem_cuoi_ky", "final_score", "examscore", "diem_thi"
        ],
        "TotalScore": [
            "diemtongket", "tongket", "totalscore", "diemhp", "diemmonhoc",
            "diemhe10", "tk", "diem_tong_ket", "total_score", "diem_hp"
        ],
        "LetterGrade": [
            "diemchu", "lettergrade", "grade", "diem_chu", "letter_grade"
        ],
        "Semester": [
            "hocky", "semester", "namhoc", "hoc_ky", "term"
        ]
    },
    DATA_TYPE_STUDENT_AFFAIRS: {
        "StudentID": [
            "masinhvien", "mssv", "studentid", "masv", "student_id", "ma_sv",
            "ma_sinh_vien"
        ],
        "Semester": [
            "hocky", "semester", "namhoc", "hoc_ky", "term"
        ],
        "AcademicScore": [
            "diemhoctap", "academicscore", "gpa", "diemtb", "diem_hoc_tap"
        ],
        "TrainingScore": [
            "diemrenluyen", "drl", "renluyen", "conductscore", "trainingscore",
            "diem_ren_luyen", "training_score", "conduct_score"
        ],
        "ScholarshipLevel": [
            "hocbong", "scholarship", "mucdohocbong", "loaihocbong",
            "scholarshiplevel", "muc_hoc_bong", "loai_hoc_bong"
        ],
        "DisciplinaryStatus": [
            "kyluat", "disciplinary", "vipham", "hinhthuckyluat",
            "disciplinarystatus", "ky_luat", "vi_pham"
        ],
        "EligibilityStatus": [
            "trangthai", "xetduyet", "eligibility", "eligibilitystatus",
            "dieukien", "trang_thai"
        ]
    },
    DATA_TYPE_SOCIAL_MEDIA: {
        "external_post_id": list(POST_ID_ALIASES),
        "content": list(POST_CONTENT_ALIASES),
        "author": list(POST_AUTHOR_ALIASES),
        "posted_date": list(POST_DATE_ALIASES),
        "like_count": list(POST_LIKE_ALIASES),
        "comment_count": list(POST_COMMENT_COUNT_ALIASES),
        "share_count": list(POST_SHARE_ALIASES),
        "url": list(POST_URL_ALIASES),
        "external_comment_id": list(COMMENT_ID_ALIASES),
        "comment_text": list(COMMENT_TEXT_ALIASES),
        "comment_author": list(COMMENT_AUTHOR_ALIASES),
        "comment_date": list(COMMENT_DATE_ALIASES),
        "comment_likes": list(COMMENT_LIKE_ALIASES)
    }
}


def _is_empty_or_na(val: Any) -> bool:
    """
    Kiểm tra an toàn giá trị có rỗng hoặc NA hay không,
    tránh hoàn toàn lỗi ambiguous truth value với numpy array, list hoặc dict.
    """
    if val is None:
        return True
    if isinstance(val, (list, tuple, dict, set)):
        return len(val) == 0
    if hasattr(val, 'size'):
        try:
            if val.size == 0:
                return True
        except Exception:
            pass
    if isinstance(val, (str, bytes)):
        return len(str(val).strip()) == 0
    try:
        res = pd.isna(val)
        if hasattr(res, 'size'):
            if res.size == 0:
                return True
        if hasattr(res, 'all'):
            return bool(res.all())
        return bool(res)
    except Exception:
        return False


def load_dataset_records(file_path: str, sheet_name: Optional[str] = None) -> Tuple[List[Dict[str, Any]], List[str]]:
    """
    Đọc dữ liệu nguồn an toàn từ file (CSV, Excel, JSON).
    Trả về: (danh_sách_bản_ghi_kèm_row_index, danh_sách_cột_nguồn)
    Hàng đầu tiên trong bảng tính tương ứng với row_index = 2 (do row 1 là header).
    """
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"Không tìm thấy file nguồn tại đường dẫn: {file_path}")

    ext = os.path.splitext(file_path)[1].lower()
    df = None

    if ext == '.csv':
        encodings = ['utf-8-sig', 'utf-8', 'cp1252', 'latin1']
        for enc in encodings:
            try:
                df = pd.read_csv(file_path, encoding=enc, dtype=str)
                break
            except Exception:
                continue
        if df is None:
            raise ValueError("Không thể đọc file CSV. Vui lòng kiểm tra định dạng và mã hóa UTF-8.")

    elif ext in ['.xlsx', '.xls']:
        try:
            excel_file = pd.ExcelFile(file_path)
            target_sheet = sheet_name if (sheet_name and sheet_name in excel_file.sheet_names) else excel_file.sheet_names[0]
            df = pd.read_excel(excel_file, sheet_name=target_sheet, dtype=str)
        except Exception as e:
            raise ValueError(f"Không thể đọc file Excel: {str(e)}")

    elif ext == '.json':
        try:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                json_data = json.load(f)
            if isinstance(json_data, list):
                df = pd.json_normalize(json_data)
            elif isinstance(json_data, dict):
                for key in ['posts', 'comments', 'data', 'items', 'records', 'results']:
                    if key in json_data and isinstance(json_data[key], list):
                        df = pd.json_normalize(json_data[key])
                        break
                if df is None:
                    df = pd.json_normalize([json_data])
            else:
                df = pd.DataFrame()
        except Exception as e:
            raise ValueError(f"Không thể đọc file JSON: {str(e)}")
    else:
        raise ValueError(f"Định dạng file '{ext}' chưa được hỗ trợ.")

    if df is None or df.empty:
        return [], []

    columns = [str(c).strip() for c in df.columns]
    records = []
    
    # Duyệt từng dòng và gắn row_index (Excel/CSV thường tính row 2 là dòng dữ liệu đầu tiên)
    for idx, row in df.iterrows():
        row_dict = {}
        for col in columns:
            val = row[col]
            if _is_empty_or_na(val):
                row_dict[col] = None
            elif isinstance(val, (dict, list)):
                try:
                    row_dict[col] = json.dumps(val, ensure_ascii=False)
                except Exception:
                    row_dict[col] = str(val).strip()
            elif isinstance(val, np.ndarray):
                try:
                    row_dict[col] = json.dumps(val.tolist(), ensure_ascii=False)
                except Exception:
                    row_dict[col] = str(val).strip()
            else:
                s_val = str(val).strip()
                row_dict[col] = s_val if s_val != "" else None

        records.append({
            "_row_index": int(idx) + 2,  # row 2 trong bảng tính
            **row_dict
        })

    return records, columns


class SchemaMapper:
    """
    Bộ ánh xạ cột nguồn sang các trường dữ liệu chuẩn của nghiệp vụ.
    Hỗ trợ chuẩn hóa tên cột, alias đa ngữ, phân loại chắc chắn/đề xuất/chưa xác định,
    phát hiện xung đột nhiều cột vào 1 trường, phát hiện thiếu trường bắt buộc,
    và tích hợp với cấu hình SchemaMappings trong SQL Server.
    """

    @classmethod
    def get_standard_schema(cls, data_type_name: str) -> Dict[str, Any]:
        """Lấy cấu hình schema chuẩn cho một loại dữ liệu nghiệp vụ"""
        return STANDARD_SCHEMAS.get(data_type_name, STANDARD_SCHEMAS[DATA_TYPE_GENERAL])

    @classmethod
    def match_column_to_target_field(
        cls,
        source_col: str,
        data_type_name: str
    ) -> Tuple[Optional[str], float, str]:
        """
        Khớp một cột nguồn với một trường đích của nghiệp vụ:
        Trả về: (target_field, confidence, match_type)
        match_type: 'exact' (chắc chắn), 'suggested' (đề xuất), 'unmapped' (chưa khớp)
        """
        aliases_map = DOMAIN_FIELD_ALIASES.get(data_type_name, {})
        norm_source = normalize_column_name(source_col)
        if not norm_source:
            return None, 0.0, "unmapped"

        # 1. Khớp chính xác với tên trường chuẩn hoặc alias (Exact match)
        for target_field, alias_list in aliases_map.items():
            norm_target = normalize_column_name(target_field)
            if norm_source == norm_target:
                return target_field, 1.0, "exact"

            for alias in alias_list:
                if norm_source == normalize_column_name(alias):
                    return target_field, 1.0, "exact"

        # 2. Khớp đề xuất theo chuỗi con hoặc từ khóa chính (Suggested match)
        best_candidate = None
        best_conf = 0.0

        for target_field, alias_list in aliases_map.items():
            norm_target = normalize_column_name(target_field)
            if len(norm_source) >= 4 and (norm_source in norm_target or norm_target in norm_source):
                conf = 0.85
                if conf > best_conf:
                    best_conf = conf
                    best_candidate = target_field

            for alias in alias_list:
                norm_alias = normalize_column_name(alias)
                if len(norm_alias) >= 4:
                    if norm_source in norm_alias or norm_alias in norm_source:
                        conf = 0.82
                        if conf > best_conf:
                            best_conf = conf
                            best_candidate = target_field

        if best_candidate and best_conf >= 0.70:
            return best_candidate, best_conf, "suggested"

        return None, 0.0, "unmapped"

    @classmethod
    def generate_mapping_preview(
        cls,
        source_columns: List[str],
        data_type_name: str,
        department_id: Optional[int] = None,
        use_approved_mapping_if_exists: bool = True
    ) -> Dict[str, Any]:
        """
        Sinh bản xem trước ánh xạ cột nguồn:
        - Sử dụng mapping đã được phê duyệt trong DB nếu có.
        - Đề xuất tự động theo quy tắc và alias.
        - Phân loại rõ: chắc chắn, đề xuất, chưa xác định.
        - Phát hiện xung đột nhiều cột ánh xạ vào cùng một trường đích.
        - Báo cáo trường bắt buộc còn thiếu và các cột nguồn chưa ánh xạ.
        """
        schema_def = cls.get_standard_schema(data_type_name)
        target_fields_def = schema_def.get("fields", {})
        dept_code = schema_def.get("department_code")
        warnings = []
        is_approved_used = False
        approved_mapping_id = None
        mapping_version = 1

        # 1. Kiểm tra mapping đã phê duyệt trong DB (dbo.SchemaMappings)
        if use_approved_mapping_if_exists and department_id:
            approved_map = db.get_latest_approved_schema_mapping(department_id, data_type_name)
            if approved_map:
                is_approved_used = True
                approved_mapping_id = approved_map["MappingID"]
                mapping_version = approved_map["Version"]
                db_source_cols = approved_map.get("SourceColumnsJSON", [])
                db_target_fields = approved_map.get("TargetFieldsJSON", {})

                # Ghép theo mapping đã phê duyệt
                mapped_fields = {}
                field_to_source_cols: Dict[str, List[str]] = {}
                col_mappings = []
                unmapped_cols = []

                for col in source_columns:
                    target_field = db_target_fields.get(col)
                    if target_field and target_field in target_fields_def:
                        mapped_fields[col] = target_field
                        field_to_source_cols.setdefault(target_field, []).append(col)
                        col_mappings.append({
                            "source_column": col,
                            "target_field": target_field,
                            "confidence": 1.0,
                            "match_type": "exact",
                            "source": "ApprovedSchemaMapping"
                        })
                    else:
                        unmapped_cols.append(col)
                        col_mappings.append({
                            "source_column": col,
                            "target_field": None,
                            "confidence": 0.0,
                            "match_type": "unmapped",
                            "source": "ApprovedSchemaMapping"
                        })

                # Kiểm tra xung đột & trường thiếu
                conflicts = []
                for t_field, s_cols in field_to_source_cols.items():
                    if len(s_cols) > 1:
                        conflicts.append({
                            "target_field": t_field,
                            "source_columns": s_cols,
                            "message": f"Nhiều cột nguồn ({', '.join(s_cols)}) cùng ánh xạ vào trường '{t_field}'."
                        })
                        warnings.append(f"Xung đột: {len(s_cols)} cột cùng ánh xạ vào trường {t_field}.")

                missing_required = []
                for f_name, f_spec in target_fields_def.items():
                    if f_spec.get("required", False) and f_name not in field_to_source_cols:
                        missing_required.append(f_name)

                return {
                    "data_type": data_type_name,
                    "department_code": dept_code,
                    "is_approved_mapping_used": True,
                    "mapping_id": approved_mapping_id,
                    "mapping_version": mapping_version,
                    "mapped_fields": mapped_fields,
                    "column_mappings": col_mappings,
                    "unmapped_source_columns": unmapped_cols,
                    "missing_required_fields": missing_required,
                    "conflicts": conflicts,
                    "warnings": warnings,
                    "can_validate": len(missing_required) == 0 and len(conflicts) == 0
                }

        # 2. Tự động đề xuất ánh xạ nếu chưa có mapping phê duyệt hoặc là bản xem trước
        mapped_fields = {}
        field_to_source_cols: Dict[str, List[str]] = {}
        col_mappings = []
        unmapped_cols = []

        if data_type_name == DATA_TYPE_GENERAL:
            warnings.append("Dữ liệu chung (GeneralDataset) chưa có schema chuẩn. Cần cấu hình ánh xạ thủ công.")
            for col in source_columns:
                col_mappings.append({
                    "source_column": col,
                    "target_field": None,
                    "confidence": 0.0,
                    "match_type": "unmapped",
                    "source": "AutoSuggestion"
                })
                unmapped_cols.append(col)
            return {
                "data_type": data_type_name,
                "department_code": None,
                "is_approved_mapping_used": False,
                "mapping_id": None,
                "mapping_version": 1,
                "mapped_fields": {},
                "column_mappings": col_mappings,
                "unmapped_source_columns": unmapped_cols,
                "missing_required_fields": [],
                "conflicts": [],
                "warnings": warnings,
                "can_validate": False
            }

        # Bước A: Khớp sơ bộ tất cả các cột với trường đích
        by_target: Dict[str, List[Dict[str, Any]]] = {}
        for col in source_columns:
            target_field, conf, match_type = cls.match_column_to_target_field(col, data_type_name)
            if target_field:
                by_target.setdefault(target_field, []).append({
                    "source_column": col,
                    "target_field": target_field,
                    "confidence": conf,
                    "match_type": match_type,
                    "source": "AutoSuggestion"
                })

        # Bước B: Áp dụng thuật toán Best-Match Ranking để tự động giải quyết xung đột
        # Cho mỗi trường đích, chọn 1 cột tốt nhất (exact > suggested, điểm tin cậy cao nhất, độ dài gần nhất)
        resolved_by_col: Dict[str, Dict[str, Any]] = {}
        for t_field, cands in by_target.items():
            if len(cands) == 1:
                winner = cands[0]
                resolved_by_col[winner["source_column"]] = winner
            else:
                norm_target = normalize_column_name(t_field)
                cands.sort(key=lambda c: (
                    0 if c["match_type"] == "exact" else 1,
                    -c["confidence"],
                    abs(len(normalize_column_name(c["source_column"])) - len(norm_target))
                ))
                winner = cands[0]
                resolved_by_col[winner["source_column"]] = winner
                winner_col = winner["source_column"]

                for loser in cands[1:]:
                    l_col = loser["source_column"]
                    resolved_by_col[l_col] = {
                        "source_column": l_col,
                        "target_field": None,
                        "confidence": 0.0,
                        "match_type": "unmapped",
                        "source": "AutoSuggestion",
                        "description": f"Bỏ qua để tránh xung đột với cột chính '{winner_col}'"
                    }

        # Bước C: Xây dựng mapped_fields, field_to_source_cols, col_mappings và unmapped_cols theo đúng thứ tự cột nguồn
        for col in source_columns:
            if col in resolved_by_col and resolved_by_col[col].get("target_field"):
                match_info = resolved_by_col[col]
                t_field = match_info["target_field"]
                mapped_fields[col] = t_field
                field_to_source_cols.setdefault(t_field, []).append(col)
                col_mappings.append(match_info)
            else:
                unmapped_cols.append(col)
                desc = resolved_by_col[col].get("description") if col in resolved_by_col else "Chưa có quy tắc khớp"
                col_mappings.append({
                    "source_column": col,
                    "target_field": None,
                    "confidence": 0.0,
                    "match_type": "unmapped",
                    "source": "AutoSuggestion",
                    "description": desc
                })

        # 3. Phát hiện xung đột: Nhiều cột nguồn cùng ánh xạ vào 1 trường đích
        conflicts = []
        for t_field, s_cols in field_to_source_cols.items():
            if len(s_cols) > 1:
                conflicts.append({
                    "target_field": t_field,
                    "source_columns": s_cols,
                    "message": f"Phát hiện {len(s_cols)} cột nguồn ({', '.join(s_cols)}) cùng ánh xạ vào trường '{t_field}'."
                })
                warnings.append(f"Xung đột ánh xạ: Các cột [{', '.join(s_cols)}] cùng trỏ vào trường '{t_field}'.")

        # 4. Phát hiện trường bắt buộc còn thiếu
        missing_required = []
        for f_name, f_spec in target_fields_def.items():
            if f_spec.get("required", False) and f_name not in field_to_source_cols:
                missing_required.append(f_name)

        # Kiểm tra các điều kiện bắt buộc có điều kiện (conditional requirements)
        for cond in schema_def.get("conditional_requirements", []):
            rule = cond.get("rule")
            if rule == "at_least_one":
                c_fields = cond.get("fields", [])
                has_any = any(f in field_to_source_cols for f in c_fields)
                if not has_any:
                    msg = cond.get("message", f"Cần ít nhất một trong các trường: {', '.join(c_fields)}")
                    warnings.append(msg)
                    for cf in c_fields:
                        if cf not in missing_required:
                            missing_required.append(f"AtLeastOne({', '.join(c_fields)})")
                            break

        if unmapped_cols:
            warnings.append(f"Có {len(unmapped_cols)} cột nguồn chưa được ánh xạ: {', '.join(unmapped_cols[:5])}.")

        can_validate = len(missing_required) == 0 and len(conflicts) == 0

        return {
            "data_type": data_type_name,
            "department_code": dept_code,
            "is_approved_mapping_used": False,
            "mapping_id": None,
            "mapping_version": 1,
            "mapped_fields": mapped_fields,
            "column_mappings": col_mappings,
            "unmapped_source_columns": unmapped_cols,
            "missing_required_fields": missing_required,
            "conflicts": conflicts,
            "warnings": warnings,
            "can_validate": can_validate
        }
