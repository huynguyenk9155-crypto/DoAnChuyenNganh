import os
import io
import re
import json
import hashlib
import time
from datetime import datetime, date
from typing import Dict, List, Any, Optional, Tuple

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
from services.validation_engine import ValidationEngine


# ── ĐỊNH NGHĨA TRẠNG THÁI THỰC THI (JOB EXECUTION STATUSES) ───────────────────
STATUS_VALIDATED = "Validated"
STATUS_VALIDATED_WITH_EXCEPTIONS = "ValidatedWithExceptions"
STATUS_NEEDS_REVIEW = "NeedsReview"
STATUS_EXECUTING = "Executing"
STATUS_COMPLETED = "Completed"
STATUS_PARTIALLY_COMPLETED = "PartiallyCompleted"
STATUS_PENDING_APPROVAL = "PendingApproval"
STATUS_PENDING_APPROVAL_WITH_EXCEPTIONS = "PendingApprovalWithExceptions"
STATUS_COMPLETED_NO_NEW_RECORDS = "CompletedNoNewRecords"
STATUS_EXECUTION_FAILED = "ExecutionFailed"

EXECUTABLE_PRE_STATUSES = {
    STATUS_VALIDATED,
    STATUS_VALIDATED_WITH_EXCEPTIONS,
    STATUS_NEEDS_REVIEW
}

ALREADY_EXECUTED_STATUSES = {
    STATUS_COMPLETED,
    STATUS_PARTIALLY_COMPLETED,
    STATUS_PENDING_APPROVAL,
    STATUS_PENDING_APPROVAL_WITH_EXCEPTIONS,
    STATUS_COMPLETED_NO_NEW_RECORDS
}


class ConcurrencyError(Exception):
    """Lỗi xảy ra khi hai tiến trình cố gắng thực thi cùng một Job đồng thời"""
    pass


class UnsupportedWorkflowError(Exception):
    """Lỗi xảy ra khi phân hệ chưa hỗ trợ thực thi tự động qua Workflow Executor"""
    pass


def _calculate_sha256_of_file(file_path: str) -> str:
    """Tính toán mã băm SHA-256 của file trên ổ đĩa để xác thực tính toàn vẹn"""
    sha256 = hashlib.sha256()
    with open(file_path, 'rb') as f:
        while chunk := f.read(65536):
            sha256.update(chunk)
    return sha256.hexdigest()


def _generate_record_fingerprint(data: Dict[str, Any], key_fields: List[str]) -> str:
    """Tạo chuỗi fingerprint duy nhất từ các trường khóa nghiệp vụ"""
    raw_str = "|".join(str(data.get(k, "")).strip().lower() for k in key_fields)
    return hashlib.sha256(raw_str.encode('utf-8')).hexdigest()


class WorkflowExecutor:
    """
    Workflow Executor — Tự động thực thi nghiệp vụ đa phòng ban (Giai đoạn 5).
    
    Nguyên tắc cốt lõi:
    1. Kiểm tra quyền hạn và trạng thái trước khi thực thi.
    2. Xác minh tính toàn vẹn của file nguồn qua mã băm SHA-256.
    3. Đọc dữ liệu từ file phía server, không tin tưởng payload client.
    4. Chỉ ghi các bản ghi đạt trạng thái Valid vào bảng nghiệp vụ nội bộ.
    5. Không ghi bản ghi Invalid hoặc NeedsReview như dữ liệu thành công.
    6. Tạo DepartmentTasks cho ngoại lệ và trường hợp cần nhân viên xác minh.
    7. Tạo ApprovalRequests cho các hành động nhạy cảm (Điểm số).
    8. Bảo đảm tính nguyên tử (Atomicity - Transaction Rollback) và chống chạy đồng thời.
    9. Bảo đảm tính Idempotency (chống ghi trùng khi chạy lại cùng job).
    10. Ghi AuditLogs đầy đủ và cập nhật thống kê IngestionJobs.
    """

    @classmethod
    def execute_job(
        cls,
        job_id: int,
        user_id: int,
        client_ip: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Thực thi quy trình nghiệp vụ cho IngestionJob đã qua validation.
        """
        start_time = time.time()

        # ── BƯỚC 1: KIỂM TRA JOB VÀ PHÂN QUYỀN ──────────────────────────────
        job = db.get_ingestion_job(job_id)
        if not job:
            raise ValueError(f"Không tìm thấy phiên tiếp nhận dữ liệu với JobID #{job_id}.")

        # Kiểm tra quyền: Chủ sở hữu OR vai trò phòng ban (Manager/Officer) OR Admin
        if not cls._check_user_permission(user_id, job, require_write=True):
            try:
                db.log_audit_action(
                    actor_id=user_id,
                    actor_type='User',
                    department_id=job.get("DepartmentID"),
                    action_name='UnauthorizedAccessAttempt',
                    target_entity='IngestionJobs',
                    target_id=job_id,
                    status='Denied',
                    details={"reason": "User does not have write permission to execute job"}
                )
            except Exception:
                pass
            raise PermissionError("Người dùng không có quyền thực thi nghiệp vụ trên phiên tiếp nhận này.")

        current_status = job.get("Status")

        data_type = job.get("DetectedDataType")

        # ── BƯỚC 2A: ĐIỀU PHỐI TÍCH HỢP CHO PHÂN HỆ SOCIAL ANALYTICS (MKT) ────
        if data_type == DATA_TYPE_SOCIAL_MEDIA or job.get("DepartmentCode") == "MKT":
            from services.social_agent_adapter import SocialAgentAdapter
            return SocialAgentAdapter.execute_full_social_pipeline(job_id=job_id, user_id=user_id)

        # ── BƯỚC 2B: ĐIỀU PHỐI TÍCH HỢP CHO EXCEL AGENT (GENERAL DATASET) ─────
        if data_type == DATA_TYPE_GENERAL:
            from services.excel_agent_adapter import ExcelAgentAdapter
            return ExcelAgentAdapter.import_and_profile_excel_for_job(job_id=job_id, user_id=user_id)

        # ── BƯỚC 2C: KIỂM TRA TÍNH IDEMPOTENCY CHO CÁC PHÂN HỆ NGHIỆP VỤ ──────
        if current_status in ALREADY_EXECUTED_STATUSES:
            # Job đã được thực thi thành công hoặc một phần trước đó.
            # Trả về kết quả hiện tại, không ghi trùng bản ghi mới.
            summary = cls.get_execution_results(job_id=job_id, user_id=user_id)
            return {
                "job_id": job_id,
                "status": "success",
                "is_idempotent_replay": True,
                "message": "Phiên tiếp nhận này đã được thực thi trước đó. "
                           "Hệ thống kích hoạt cơ chế Idempotency để chống ghi trùng dữ liệu.",
                "execution_summary": summary
            }

        if current_status == STATUS_EXECUTING:
            raise ConcurrencyError(
                f"Job #{job_id} hiện đang được thực thi bởi một tiến trình khác. "
                f"Vui lòng không gửi yêu cầu đồng thời."
            )

        if current_status not in EXECUTABLE_PRE_STATUSES:
            raise ValueError(
                f"Job #{job_id} đang ở trạng thái '{current_status}'. "
                f"Chỉ những job đã kiểm tra hợp lệ ({', '.join(sorted(EXECUTABLE_PRE_STATUSES))}) mới được phép thực thi."
            )

        if not data_type:
            raise ValueError("Phiên tiếp nhận chưa được xác nhận loại dữ liệu nghiệp vụ hợp lệ.")

        # ── BƯỚC 4: XÁC MINH FILE NGUỒN VÀ TÍNH TOÀN VẸN (FILE HASH) ─────────
        file_path = job.get("FilePath")
        if not file_path or not os.path.exists(file_path):
            raise FileNotFoundError(f"File dữ liệu nguồn của Job #{job_id} không tồn tại trên hệ thống lưu trữ.")

        expected_hash = job.get("FileHash")
        actual_hash = _calculate_sha256_of_file(file_path)
        if expected_hash and actual_hash != expected_hash:
            raise ValueError(
                f"Mã băm file nguồn ({actual_hash[:8]}...) không khớp với mã băm đã ghi nhận khi tải lên ({expected_hash[:8]}...). "
                f"File có dấu hiệu bị thay đổi hoặc can thiệp sau khi kiểm tra."
            )

        # ── BƯỚC 5: KHÓA TRẠNG THÁI CHỐNG CHẠY ĐỒNG THỜI (CONDITIONAL LOCK) ──
        conn_lock = db.get_connection()
        cursor_lock = conn_lock.cursor()
        try:
            cursor_lock.execute("""
                UPDATE dbo.IngestionJobs
                SET Status = 'Executing'
                WHERE JobID = ? AND Status IN ('Validated', 'ValidatedWithExceptions', 'NeedsReview')
            """, (job_id,))
            if cursor_lock.rowcount == 0:
                conn_lock.rollback()
                raise ConcurrencyError(
                    f"Không thể khóa Job #{job_id} để thực thi. "
                    f"Có thể job đã được thực thi hoặc đang được xử lý bởi tiến trình khác."
                )
            conn_lock.commit()
        finally:
            conn_lock.close()

        # ── BƯỚC 6: TẢI LẠI DỮ LIỆU TỪ SERVER VÀ TÁI KIỂM TRA (RE-VALIDATION) ──
        pre_status_to_revert = current_status
        try:
            records, columns = load_dataset_records(file_path)
            if not records:
                raise ValueError("File dữ liệu nguồn không chứa bản ghi nào để thực thi.")

            # Lấy cấu hình mapping phù hợp
            dept_id = job.get("DepartmentID")
            mapping_preview = SchemaMapper.generate_mapping_preview(
                source_columns=columns,
                data_type_name=data_type,
                department_id=dept_id,
                use_approved_mapping_if_exists=True
            )
            final_mapping = mapping_preview["mapped_fields"]

            if not mapping_preview.get("can_validate", False):
                missing = mapping_preview.get("missing_required_fields", [])
                conflicts = mapping_preview.get("conflicts", [])
                raise ValueError(
                    f"Cấu hình ánh xạ chưa đáp ứng điều kiện thực thi: "
                    f"Thiếu trường [{', '.join(missing)}], Xung đột [{len(conflicts)} trường]."
                )

            # Chạy lại Validation Engine phía server
            val_result = ValidationEngine.validate_dataset(
                records=records,
                mapping=final_mapping,
                data_type_name=data_type,
                department_code=job.get("DepartmentCode")
            )
            validated_records = val_result["validated_records"]

            valid_records = [r for r in validated_records if r["status"] == "Valid"]
            if not valid_records:
                raise ValueError(
                    f"Phiên tiếp nhận không có bản ghi nào đạt trạng thái 'Valid' "
                    f"(Tổng: {len(validated_records)}, Lỗi/Cần xem xét: {len(validated_records) - len(valid_records)}). "
                    f"Không có dữ liệu hợp lệ để thực thi."
                )

            # ── BƯỚC 7: THỰC THI GIAO DỊCH DATABASE NGUYÊN TỬ (ATOMIC TRANSACTION) ──
            exec_stats = cls._execute_business_transaction(
                job=job,
                validated_records=validated_records,
                user_id=user_id,
                data_type=data_type,
                pre_status=pre_status_to_revert
            )

            # ── BƯỚC 8: GHI AUDITLOGS VÀ HOÀN TẤT ────────────────────────────
            exec_time_ms = int((time.time() - start_time) * 1000)
            db.log_audit_action(
                actor_id=user_id,
                actor_type='User',
                department_id=dept_id,
                action_name='ExecuteWorkflow',
                target_entity='IngestionJobs',
                target_id=job_id,
                details={
                    "data_type": data_type,
                    "target_table": exec_stats["target_table"],
                    "total_source_records": exec_stats["total_records"],
                    "valid_records": exec_stats["valid_records"],
                    "inserted_records": exec_stats["inserted_records"],
                    "duplicate_skipped": exec_stats["duplicate_records"],
                    "pending_approval": exec_stats["pending_approval_records"],
                    "failed_records": exec_stats["failed_records"],
                    "needs_review_records": exec_stats["needs_review_records"],
                    "tasks_created": exec_stats["tasks_created"],
                    "approvals_created": exec_stats["approval_requests_created"],
                    "final_status": exec_stats["final_status"]
                },
                ip_address=client_ip,
                status='Success',
                execution_time_ms=exec_time_ms
            )

            return {
                "job_id": job_id,
                "status": "success",
                "message": "Thực thi quy trình nghiệp vụ thành công.",
                "data": exec_stats
            }

        except Exception as e:
            # Revert trạng thái IngestionJobs nếu có lỗi trong quá trình thực thi
            cls._revert_job_status(job_id, pre_status_to_revert, str(e))
            raise e

    @classmethod
    def _execute_business_transaction(
        cls,
        job: Dict[str, Any],
        validated_records: List[Dict[str, Any]],
        user_id: int,
        data_type: str,
        pre_status: str
    ) -> Dict[str, Any]:
        """
        Thực hiện toàn bộ nghiệp vụ ghi bảng nội bộ, tạo task, approval và cập nhật status
        trong MỘT TRANSACTION DUY NHẤT. Rollback toàn bộ nếu có bất kỳ lỗi nào xảy ra.
        """
        job_id = job["JobID"]
        dept_id = job.get("DepartmentID")
        dept_code = job.get("DepartmentCode")

        conn = db.get_connection()
        conn.autocommit = False  # Bật transaction
        cursor = conn.cursor()

        try:
            total_records = len(validated_records)
            inserted_count = 0
            duplicate_count = 0
            pending_approval_count = 0
            failed_count = sum(1 for r in validated_records if r["status"] == "Invalid")
            needs_review_count = sum(1 for r in validated_records if r["status"] == "NeedsReview")
            tasks_created = 0
            approval_requests_created = 0
            target_table = ""

            # ── 1. TUYỂN SINH (Admissions_Leads) ──────────────────────────────
            if data_type == DATA_TYPE_ADMISSIONS_LEAD:
                target_table = "Admissions_Leads"
                for rec in validated_records:
                    if rec["status"] == "Valid":
                        data = rec["target_data"]
                        row_idx = rec["row_index"]
                        full_name = data.get("FullName")
                        phone = data.get("Phone")
                        email = data.get("Email")
                        high_school = data.get("HighSchool")
                        province = data.get("Province")
                        major = data.get("InterestedMajor")
                        gpa = data.get("GPA_Score")
                        source = data.get("Source")

                        # A. Kiểm tra chống trùng cùng Job (Idempotency)
                        cursor.execute("""
                            SELECT LeadID FROM dbo.Admissions_Leads 
                            WHERE SourceJobID = ? AND SourceRowIndex = ?
                        """, (job_id, row_idx))
                        if cursor.fetchone():
                            duplicate_count += 1
                            continue

                        # B. Kiểm tra trùng dữ liệu với các hồ sơ đã có trong hệ thống (khóa SĐT hoặc Email)
                        existing_lead = None
                        if phone or email:
                            conds = []
                            params = []
                            if phone:
                                conds.append("(Phone = ? AND ? <> '')")
                                params.extend([phone, phone])
                            if email:
                                conds.append("(Email = ? AND ? <> '')")
                                params.extend([email, email])
                            query_dup = f"SELECT TOP 1 LeadID, FullName, Phone, Email FROM dbo.Admissions_Leads WHERE {' OR '.join(conds)}"
                            cursor.execute(query_dup, params)
                            existing_lead = cursor.fetchone()

                        if existing_lead:
                            # Không tự ghi đè hồ sơ có sẵn. Bỏ qua và tạo DepartmentTasks để xác minh.
                            duplicate_count += 1
                            dup_id, dup_name, dup_phone, dup_email = existing_lead
                            task_title = f"Xác minh hồ sơ tuyển sinh nghi trùng: {full_name or 'Chưa rõ tên'}"
                            task_desc = (
                                f"Hồ sơ tại dòng {row_idx} (Tên: {full_name}, SĐT: {phone}, Email: {email}) "
                                f"có khả năng trùng với Lead ID #{dup_id} ({dup_name}, SĐT: {dup_phone}, Email: {dup_email}). "
                                f"Hệ thống không tự ghi đè, yêu cầu cán bộ Tuyển sinh kiểm tra đối chiếu."
                            )
                            # Kiểm tra task chưa tồn tại cho cùng job và title
                            cursor.execute("""
                                SELECT TaskID FROM dbo.DepartmentTasks 
                                WHERE JobID = ? AND TaskType = 'DuplicateVerification' AND TaskTitle = ?
                            """, (job_id, task_title))
                            if not cursor.fetchone():
                                cursor.execute("""
                                    INSERT INTO dbo.DepartmentTasks (
                                        DepartmentID, JobID, TaskTitle, TaskDescription,
                                        TaskType, Priority, Status, CreatedAt
                                    ) VALUES (?, ?, ?, ?, 'DuplicateVerification', 'Medium', 'Pending', GETDATE())
                                """, (dept_id, job_id, task_title, task_desc))
                                tasks_created += 1
                        else:
                            # Hồ sơ hợp lệ, không trùng -> Ghi vào Admissions_Leads
                            fingerprint = _generate_record_fingerprint(data, ["FullName", "Phone", "Email"])
                            cursor.execute("""
                                INSERT INTO dbo.Admissions_Leads (
                                    FullName, Phone, Email, HighSchool, Province, InterestedMajor,
                                    GPA_Score, Source, SourceJobID, SourceRowIndex, RecordFingerprint, CreatedAt
                                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, GETDATE())
                            """, (full_name, phone, email, high_school, province, major, gpa, source, job_id, row_idx, fingerprint))
                            inserted_count += 1

                    elif rec["status"] == "NeedsReview":
                        # Tạo task cho bản ghi cần xem xét
                        row_idx = rec["row_index"]
                        task_title = f"Kiểm tra hồ sơ tuyển sinh cần xem xét dòng {row_idx}"
                        notes = "; ".join(n.get("message", "") for n in rec.get("review_notes", []))
                        cursor.execute("""
                            SELECT TaskID FROM dbo.DepartmentTasks 
                            WHERE JobID = ? AND TaskType = 'DataCorrection' AND TaskTitle = ?
                        """, (job_id, task_title))
                        if not cursor.fetchone():
                            cursor.execute("""
                                INSERT INTO dbo.DepartmentTasks (
                                    DepartmentID, JobID, TaskTitle, TaskDescription,
                                    TaskType, Priority, Status, CreatedAt
                                ) VALUES (?, ?, ?, ?, 'DataCorrection', 'Medium', 'Pending', GETDATE())
                            """, (dept_id, job_id, task_title, notes or "Cần xác minh dữ liệu"))
                            tasks_created += 1

            # ── 2. TÀI VỤ (Finance_Transactions) ──────────────────────────────
            elif data_type == DATA_TYPE_TUITION_PAYMENT:
                target_table = "Finance_Transactions"
                for rec in validated_records:
                    if rec["status"] == "Valid":
                        data = rec["target_data"]
                        row_idx = rec["row_index"]
                        student_id = data.get("StudentID")
                        amount = data.get("Amount")
                        trans_date = data.get("TransactionDate")
                        bank_ref = data.get("BankReferenceCode")
                        content = data.get("TransferContent")
                        semester = data.get("Semester")

                        # A. Chống ghi trùng cùng Job
                        cursor.execute("""
                            SELECT TransactionID FROM dbo.Finance_Transactions 
                            WHERE SourceJobID = ? AND SourceRowIndex = ?
                        """, (job_id, row_idx))
                        if cursor.fetchone():
                            duplicate_count += 1
                            continue

                        # B. Ghi nhận giao dịch vào Finance_Transactions
                        # QUY TẮC BẮT BUỘC: ReconciliationStatus MẶC ĐỊNH LÀ 'Unreconciled'
                        # Không tự động kết luận đã thu tiền thành công.
                        fingerprint = _generate_record_fingerprint(data, ["BankReferenceCode", "StudentID", "Amount"])
                        cursor.execute("""
                            INSERT INTO dbo.Finance_Transactions (
                                StudentID, Amount, TransactionDate, BankReferenceCode,
                                TransferContent, Semester, ReconciliationStatus,
                                SourceJobID, SourceRowIndex, RecordFingerprint, CreatedAt
                            ) VALUES (?, ?, ?, ?, ?, ?, 'Unreconciled', ?, ?, ?, GETDATE())
                        """, (student_id, amount, trans_date, bank_ref, content, semester, job_id, row_idx, fingerprint))
                        inserted_count += 1

                        # C. Tạo DepartmentTasks nếu thiếu mã sinh viên hoặc trùng mã giao dịch ngân hàng
                        needs_recon_task = False
                        task_desc = ""
                        if not student_id or str(student_id).strip() == "":
                            needs_recon_task = True
                            task_desc = f"Giao dịch số tiền {amount:,.0f} dòng {row_idx} thiếu Mã sinh viên xác định chủ nộp."

                        if bank_ref:
                            # Kiểm tra xem mã giao dịch này đã xuất hiện trong bảng ở các Job khác chưa
                            cursor.execute("""
                                SELECT COUNT(*) FROM dbo.Finance_Transactions 
                                WHERE BankReferenceCode = ? AND SourceJobID <> ?
                            """, (bank_ref, job_id))
                            dup_bank_count = cursor.fetchone()[0]
                            if dup_bank_count > 0:
                                needs_recon_task = True
                                task_desc += f" Mã tham chiếu ngân hàng '{bank_ref}' đã từng xuất hiện ở giao dịch khác ({dup_bank_count} lần)."

                        if needs_recon_task:
                            task_title = f"Đối soát giao dịch học phí dòng {row_idx} ({bank_ref or 'Không mã GD'})"
                            cursor.execute("""
                                SELECT TaskID FROM dbo.DepartmentTasks 
                                WHERE JobID = ? AND TaskType = 'PaymentReconciliation' AND TaskTitle = ?
                            """, (job_id, task_title))
                            if not cursor.fetchone():
                                cursor.execute("""
                                    INSERT INTO dbo.DepartmentTasks (
                                        DepartmentID, JobID, TaskTitle, TaskDescription,
                                        TaskType, Priority, Status, CreatedAt
                                    ) VALUES (?, ?, ?, ?, 'PaymentReconciliation', 'High', 'Pending', GETDATE())
                                """, (dept_id, job_id, task_title, task_desc.strip()))
                                tasks_created += 1

                    elif rec["status"] == "NeedsReview":
                        row_idx = rec["row_index"]
                        task_title = f"Đối soát khoản nộp học phí cần xem xét dòng {row_idx}"
                        notes = "; ".join(n.get("message", "") for n in rec.get("review_notes", []))
                        cursor.execute("""
                            SELECT TaskID FROM dbo.DepartmentTasks 
                            WHERE JobID = ? AND TaskType = 'PaymentReconciliation' AND TaskTitle = ?
                        """, (job_id, task_title))
                        if not cursor.fetchone():
                            cursor.execute("""
                                INSERT INTO dbo.DepartmentTasks (
                                    DepartmentID, JobID, TaskTitle, TaskDescription,
                                    TaskType, Priority, Status, CreatedAt
                                ) VALUES (?, ?, ?, ?, 'PaymentReconciliation', 'High', 'Pending', GETDATE())
                            """, (dept_id, job_id, task_title, notes or "Cần đối soát kế toán"))
                            tasks_created += 1

            # ── 3. ĐÀO TẠO (Academic_GradeProposals) ──────────────────────────
            elif data_type == DATA_TYPE_SEMESTER_GRADE:
                target_table = "Academic_GradeProposals"
                new_proposal_rows = []

                for rec in validated_records:
                    if rec["status"] == "Valid":
                        data = rec["target_data"]
                        row_idx = rec["row_index"]
                        student_id = data.get("StudentID")
                        course_code = data.get("CourseCode")
                        class_section = data.get("ClassSection")
                        attendance = data.get("AttendanceScore")
                        midterm = data.get("MidtermScore")
                        final = data.get("FinalScore")
                        total = data.get("TotalScore")
                        letter = data.get("LetterGrade")
                        semester = data.get("Semester")

                        # Chống ghi trùng cùng Job
                        cursor.execute("""
                            SELECT ProposalID FROM dbo.Academic_GradeProposals 
                            WHERE SourceJobID = ? AND SourceRowIndex = ?
                        """, (job_id, row_idx))
                        if cursor.fetchone():
                            duplicate_count += 1
                            continue

                        # QUY TẮC BẮT BUỘC: Đề xuất điểm số LƯU VÀO STAGING VỚI TRẠNG THÁI 'PendingApproval'
                        # Không tự động công bố hoặc ghi đè điểm chính thức.
                        cursor.execute("""
                            INSERT INTO dbo.Academic_GradeProposals (
                                StudentID, CourseCode, ClassSection, AttendanceScore,
                                MidtermScore, FinalScore, TotalScore, LetterGrade, Semester,
                                ApprovalStatus, SourceJobID, SourceRowIndex, CreatedAt
                            ) 
                            OUTPUT INSERTED.ProposalID
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'PendingApproval', ?, ?, GETDATE())
                        """, (student_id, course_code, class_section, attendance, midterm, final, total, letter, semester, job_id, row_idx))
                        prop_id = cursor.fetchone()[0]
                        new_proposal_rows.append(prop_id)
                        pending_approval_count += 1

                    elif rec["status"] == "NeedsReview":
                        row_idx = rec["row_index"]
                        task_title = f"Xác minh thông tin bảng điểm dòng {row_idx}"
                        notes = "; ".join(n.get("message", "") for n in rec.get("review_notes", []))
                        cursor.execute("""
                            SELECT TaskID FROM dbo.DepartmentTasks 
                            WHERE JobID = ? AND TaskType = 'GradeVerification' AND TaskTitle = ?
                        """, (job_id, task_title))
                        if not cursor.fetchone():
                            cursor.execute("""
                                INSERT INTO dbo.DepartmentTasks (
                                    DepartmentID, JobID, TaskTitle, TaskDescription,
                                    TaskType, Priority, Status, CreatedAt
                                ) VALUES (?, ?, ?, ?, 'GradeVerification', 'High', 'Pending', GETDATE())
                            """, (dept_id, job_id, task_title, notes or "Cần xác minh dữ liệu điểm"))
                            tasks_created += 1

                # Nếu có đề xuất điểm được lưu -> BẮT BUỘC TẠO APPROVALREQUESTS
                if pending_approval_count > 0:
                    action_details = {
                        "job_id": job_id,
                        "proposal_count": pending_approval_count,
                        "proposal_ids": new_proposal_rows[:50],
                        "sample_course": validated_records[0]["target_data"].get("CourseCode") if validated_records else None
                    }
                    action_details_json = json.dumps(action_details, ensure_ascii=False)
                    reason_text = f"Đề xuất phê duyệt nhập bảng điểm học kỳ gồm {pending_approval_count} bản ghi từ Job #{job_id}"

                    cursor.execute("""
                        INSERT INTO dbo.ApprovalRequests (
                            JobID, DepartmentID, ActionType, ActionDetailsJSON, RequestedBy,
                            Reason, Status, RequestedAt
                        )
                        OUTPUT INSERTED.ApprovalID
                        VALUES (?, ?, 'GradeImportApproval', ?, ?, ?, 'Pending', GETDATE())
                    """, (job_id, dept_id, action_details_json, user_id, reason_text))
                    appr_id = cursor.fetchone()[0]
                    approval_requests_created += 1

                    # Cập nhật ApprovalID cho các đề xuất điểm vừa thêm
                    cursor.execute("""
                        UPDATE dbo.Academic_GradeProposals
                        SET ApprovalID = ?
                        WHERE SourceJobID = ? AND ApprovalID IS NULL
                    """, (appr_id, job_id))

            # ── 4. CÔNG TÁC SINH VIÊN (StudentAffairs_Records) ─────────────────
            elif data_type == DATA_TYPE_STUDENT_AFFAIRS:
                target_table = "StudentAffairs_Records"
                for rec in validated_records:
                    if rec["status"] == "Valid":
                        data = rec["target_data"]
                        row_idx = rec["row_index"]
                        student_id = data.get("StudentID")
                        semester = data.get("Semester")
                        academic = data.get("AcademicScore")
                        training = data.get("TrainingScore")
                        scholarship = data.get("ScholarshipLevel")
                        disciplinary = data.get("DisciplinaryStatus")
                        eligibility = data.get("EligibilityStatus")

                        # Chống ghi trùng cùng Job
                        cursor.execute("""
                            SELECT RecordID FROM dbo.StudentAffairs_Records 
                            WHERE SourceJobID = ? AND SourceRowIndex = ?
                        """, (job_id, row_idx))
                        if cursor.fetchone():
                            duplicate_count += 1
                            continue

                        # QUY TẮC BẮT BUỘC: LƯU VỚI TRẠNG THÁI 'PendingReview'
                        # Không tự quyết định khen thưởng / kỷ luật
                        cursor.execute("""
                            INSERT INTO dbo.StudentAffairs_Records (
                                StudentID, Semester, AcademicScore, TrainingScore,
                                ScholarshipLevel, DisciplinaryStatus, EligibilityStatus,
                                ReviewStatus, SourceJobID, SourceRowIndex, CreatedAt
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'PendingReview', ?, ?, GETDATE())
                        """, (student_id, semester, academic, training, scholarship, disciplinary, eligibility, job_id, row_idx))
                        inserted_count += 1

                        # Tạo DepartmentTasks nếu có thông tin khen thưởng học bổng hoặc kỷ luật
                        has_scholarship = bool(scholarship and str(scholarship).strip() and str(scholarship).strip().lower() not in ['khong', 'none', 'k', '0', 'không'])
                        has_discipline = bool(disciplinary and str(disciplinary).strip() and str(disciplinary).strip().lower() not in ['khong', 'none', 'k', '0', 'binh thuong', 'không'])

                        if has_scholarship or has_discipline:
                            task_type = "PolicyVerification" if has_scholarship else "DisciplinaryReview"
                            task_title = f"Thẩm định chính sách CTSV cho sinh viên {student_id} dòng {row_idx}"
                            task_desc = (
                                f"Hồ sơ sinh viên {student_id} có thông tin xét duyệt: "
                                f"Học bổng='{scholarship}', Kỷ luật='{disciplinary}', ĐRL={training}. "
                                f"Cần cán bộ CTSV đối chiếu quy chế và hồ sơ minh chứng trước khi ra quyết định."
                            )
                            cursor.execute("""
                                SELECT TaskID FROM dbo.DepartmentTasks 
                                WHERE JobID = ? AND TaskTitle = ?
                            """, (job_id, task_title))
                            if not cursor.fetchone():
                                cursor.execute("""
                                    INSERT INTO dbo.DepartmentTasks (
                                        DepartmentID, JobID, TaskTitle, TaskDescription,
                                        TaskType, Priority, Status, CreatedAt
                                    ) VALUES (?, ?, ?, ?, ?, 'Medium', 'Pending', GETDATE())
                                """, (dept_id, job_id, task_title, task_desc, task_type))
                                tasks_created += 1

                    elif rec["status"] == "NeedsReview":
                        row_idx = rec["row_index"]
                        task_title = f"Kiểm tra hồ sơ CTSV cần xem xét dòng {row_idx}"
                        notes = "; ".join(n.get("message", "") for n in rec.get("review_notes", []))
                        cursor.execute("""
                            SELECT TaskID FROM dbo.DepartmentTasks 
                            WHERE JobID = ? AND TaskType = 'DataCorrection' AND TaskTitle = ?
                        """, (job_id, task_title))
                        if not cursor.fetchone():
                            cursor.execute("""
                                INSERT INTO dbo.DepartmentTasks (
                                    DepartmentID, JobID, TaskTitle, TaskDescription,
                                    TaskType, Priority, Status, CreatedAt
                                ) VALUES (?, ?, ?, ?, 'DataCorrection', 'Medium', 'Pending', GETDATE())
                            """, (dept_id, job_id, task_title, notes or "Cần xác minh hồ sơ CTSV"))
                            tasks_created += 1

            # ── 5. XÁC ĐỊNH TRẠNG THÁI JOB CUỐI CÙNG (FINAL JOB STATUS) ────────
            # Không được đánh dấu Completed khi còn các bản ghi chưa xử lý hoặc đang chờ duyệt
            if data_type == DATA_TYPE_SEMESTER_GRADE:
                if failed_count == 0 and needs_review_count == 0:
                    final_status = STATUS_PENDING_APPROVAL
                else:
                    final_status = STATUS_PENDING_APPROVAL_WITH_EXCEPTIONS
            else:
                if inserted_count == 0 and duplicate_count > 0 and failed_count == 0 and needs_review_count == 0:
                    final_status = STATUS_COMPLETED_NO_NEW_RECORDS
                elif failed_count == 0 and needs_review_count == 0 and duplicate_count == 0:
                    final_status = STATUS_COMPLETED
                else:
                    final_status = STATUS_PARTIALLY_COMPLETED

            # Cập nhật IngestionJobs
            cursor.execute("""
                UPDATE dbo.IngestionJobs
                SET Status = ?,
                    ValidRecords = ?,
                    ExceptionRecords = ?,
                    CompletedAt = GETDATE()
                WHERE JobID = ?
            """, (final_status, inserted_count + pending_approval_count, failed_count + needs_review_count, job_id))

            # Commit toàn bộ transaction
            conn.commit()

            return {
                "job_id": job_id,
                "final_status": final_status,
                "target_table": target_table,
                "total_records": total_records,
                "valid_records": len([r for r in validated_records if r["status"] == "Valid"]),
                "inserted_records": inserted_count,
                "duplicate_records": duplicate_count,
                "pending_approval_records": pending_approval_count,
                "failed_records": failed_count,
                "needs_review_records": needs_review_count,
                "tasks_created": tasks_created,
                "approval_requests_created": approval_requests_created
            }

        except Exception as e:
            conn.rollback()
            raise e
        finally:
            conn.close()

    @classmethod
    def get_execution_results(cls, job_id: int, user_id: int) -> Dict[str, Any]:
        """
        API B — Lấy kết quả thực thi và báo cáo chi tiết của một IngestionJob.
        Bảo mật: Không trả toàn bộ thông tin cá nhân PII khi không cần thiết.
        """
        job = db.get_ingestion_job(job_id)
        if not job:
            raise ValueError(f"Không tìm thấy phiên tiếp nhận với JobID #{job_id}.")

        if not cls._check_user_permission(user_id, job):
            raise PermissionError("Bạn không có quyền xem kết quả thực thi của phiên tiếp nhận này.")

        data_type = job.get("DetectedDataType")

        # Nếu là job Social Media hoặc đã có SocialDatasetID
        if data_type == DATA_TYPE_SOCIAL_MEDIA or job.get("DepartmentCode") == "MKT" or job.get("SocialDatasetID"):
            from services.social_agent_adapter import SocialAgentAdapter
            return SocialAgentAdapter.get_social_results_for_job(job_id=job_id, user_id=user_id)

        # Nếu là job Excel tổng hợp hoặc đã có ExcelFileID
        if data_type == DATA_TYPE_GENERAL or job.get("ExcelFileID"):
            from services.excel_agent_adapter import ExcelAgentAdapter
            return ExcelAgentAdapter.get_excel_results_for_job(job_id=job_id, user_id=user_id)

        target_table = ""
        inserted_items_count = 0

        if data_type == DATA_TYPE_ADMISSIONS_LEAD:
            target_table = "Admissions_Leads"
            leads = db.get_admissions_leads_by_job(job_id)
            inserted_items_count = len(leads)
        elif data_type == DATA_TYPE_TUITION_PAYMENT:
            target_table = "Finance_Transactions"
            trans = db.get_finance_transactions_by_job(job_id)
            inserted_items_count = len(trans)
        elif data_type == DATA_TYPE_SEMESTER_GRADE:
            target_table = "Academic_GradeProposals"
            grades = db.get_grade_proposals_by_job(job_id)
            inserted_items_count = len(grades)
        elif data_type == DATA_TYPE_STUDENT_AFFAIRS:
            target_table = "StudentAffairs_Records"
            records = db.get_student_affairs_records_by_job(job_id)
            inserted_items_count = len(records)

        tasks = db.get_department_tasks_by_job(job_id)
        approvals = db.get_approval_requests_by_job(job_id)

        # Trả về thống kê an toàn, che thông tin nhạy cảm
        safe_tasks = []
        for t in tasks:
            safe_tasks.append({
                "task_id": t.get("TaskID"),
                "task_title": t.get("TaskTitle"),
                "task_type": t.get("TaskType"),
                "priority": t.get("Priority"),
                "status": t.get("Status"),
                "created_at": str(t.get("CreatedAt"))
            })

        safe_approvals = []
        for a in approvals:
            safe_approvals.append({
                "approval_id": a.get("ApprovalID"),
                "action_type": a.get("ActionType"),
                "reason": a.get("Reason"),
                "status": a.get("Status"),
                "requested_at": str(a.get("RequestedAt"))
            })

        return {
            "job_id": job_id,
            "status": job.get("Status"),
            "data_type": data_type,
            "department_code": job.get("DepartmentCode"),
            "target_table": target_table,
            "total_records": job.get("TotalRecords", 0),
            "valid_records": job.get("ValidRecords", 0),
            "inserted_records": inserted_items_count,
            "exception_records": job.get("ExceptionRecords", 0),
            "tasks_count": len(tasks),
            "approvals_count": len(approvals),
            "tasks": safe_tasks,
            "approval_requests": safe_approvals
        }

    @classmethod
    def _check_user_permission(cls, user_id: int, job: Dict[str, Any], require_write: bool = False) -> bool:
        """Kiểm tra quyền người dùng đối với Job"""
        if job.get("UserID") == user_id:
            return True

        # Kiểm tra Admin
        conn = db.get_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("SELECT Role FROM dbo.Users WHERE UserID = ?", (user_id,))
            r = cursor.fetchone()
            if r and str(r[0]).lower() == 'admin':
                return True
        finally:
            conn.close()

        # Kiểm tra vai trò phòng ban tương ứng
        dept_id = job.get("DepartmentID")
        if dept_id:
            roles = db.get_user_department_role_level(user_id, dept_id)
            if roles:
                if require_write:
                    return bool("Manager" in roles or "Officer" in roles)
                return True

        return False

    @classmethod
    def _revert_job_status(cls, job_id: int, revert_to_status: str, error_msg: str):
        """Khôi phục trạng thái IngestionJobs về trạng thái trước khi thực thi nếu gặp lỗi"""
        try:
            conn = db.get_connection()
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE dbo.IngestionJobs
                SET Status = ?, ErrorMessage = ?
                WHERE JobID = ?
            """, (revert_to_status, error_msg[:500], job_id))
            conn.commit()
            conn.close()
        except Exception as e:
            print(f"[WorkflowExecutor] Lỗi revert job status: {e}")

    @classmethod
    def sync_job_to_external(
        cls,
        job_id: int,
        connector_id: int,
        user_id: int,
        action_name: Optional[str] = None,
        custom_idempotency_key: Optional[str] = None,
        client_ip: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Gửi dữ liệu đã được xác thực và cho phép của Job ra hệ thống ngoài thông qua External Integration Gateway (Giai đoạn 8).
        """
        from services.external_gateway.external_integration_gateway import ExternalIntegrationGateway
        return ExternalIntegrationGateway.sync_job(
            job_id=job_id,
            connector_id=connector_id,
            user_id=user_id,
            action_name=action_name,
            custom_idempotency_key=custom_idempotency_key,
            client_ip=client_ip
        )

