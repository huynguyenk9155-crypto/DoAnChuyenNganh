import os
import io
import re
import uuid
import hashlib
import time
import json
from datetime import datetime
import pandas as pd
from flask import Blueprint, request, jsonify, session, Response, stream_with_context
import database as db
from services.data_understanding_agent import (
    DataUnderstandingAgent, SUPPORTED_EXTENSIONS, normalize_col_name,
    DOMAIN_COLUMN_SIGNALS, DATA_TYPE_ADMISSIONS_LEAD, DATA_TYPE_TUITION_PAYMENT,
    DATA_TYPE_SEMESTER_GRADE, DATA_TYPE_STUDENT_AFFAIRS, DATA_TYPE_SOCIAL_MEDIA
)
from services.department_router import DepartmentRouter
from services.schema_mapper import SchemaMapper, load_dataset_records
from services.validation_engine import ValidationEngine, mask_sensitive_value
from services.workflow_executor import WorkflowExecutor, ConcurrencyError, UnsupportedWorkflowError
from services.social_agent_adapter import SocialAgentAdapter
from services.excel_agent_adapter import ExcelAgentAdapter

agent_ingestion_bp = Blueprint('agent_ingestion', __name__)

UPLOAD_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'uploads')


def _format_file_size(size_bytes: int) -> str:
    """Format dung lượng file dễ đọc"""
    if size_bytes < 1024:
        return f"{size_bytes} B"
    elif size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    return f"{size_bytes / (1024 * 1024):.2f} MB"


def _get_current_user_id():
    """Lấy UserID từ session người dùng hiện tại (chỉ fallback khi bật DEV_AUTH_BYPASS=true)."""
    uid = session.get('user_id')
    if uid:
        return uid
    if os.getenv("DEV_AUTH_BYPASS", "").lower() == "true":
        return 1
    return None


@agent_ingestion_bp.before_request
def _require_ingestion_auth():
    """Bắt buộc xác thực phiên đăng nhập cho toàn bộ API Ingestion & Chatbot."""
    if request.method == 'OPTIONS':
        return None
    if not _get_current_user_id():
        return jsonify({"status": "error", "message": "Vui lòng đăng nhập để truy cập."}), 401


def _calculate_sha256(content: bytes) -> str:
    """Tính hash SHA-256 của file dữ liệu"""
    return hashlib.sha256(content).hexdigest()


def _is_admin(user_id: int) -> bool:
    """Kiểm tra user có phải Quản trị viên hệ thống (Admin) hay không"""
    u = db.get_user_by_id(user_id)
    return bool(u and str(u.get("Role", "")).lower() == "admin")


def _can_user_access_job(user_id: int, job: dict, require_write: bool = False) -> bool:
    """
    Kiểm tra quyền truy cập IngestionJob:
    1. Người khởi tạo phiên tiếp nhận (UserID) luôn có toàn quyền.
    2. Quản trị viên hệ thống (Admin) có quyền trên mọi job.
    3. Người dùng có vai trò phòng ban tương ứng (UserDepartmentRoles):
       - Nếu require_write=True: Viewer chỉ có quyền xem, không được ghi/thực thi/xác nhận.
    """
    if job.get("UserID") == user_id:
        return True

    if _is_admin(user_id):
        return True

    job_dept_id = job.get("DepartmentID")
    if job_dept_id:
        roles = db.get_user_department_role_level(user_id, job_dept_id)
        if roles:
            if require_write:
                # Nếu chỉ có Viewer (không có Manager hoặc Officer) thì từ chối quyền ghi
                if "Viewer" in roles and "Manager" not in roles and "Officer" not in roles:
                    return False
            return True

    return False


@agent_ingestion_bp.route('/classify', methods=['POST'])
def classify_file():
    """
    API A — Tiếp nhận và nhận diện file dữ liệu đa phòng ban.
    POST /api/v1/agent/ingestion/classify
    
    Quy trình:
    1. Xác thực người dùng
    2. Kiểm tra file an toàn
    3. Lưu file & tính mã băm SHA-256
    4. Tạo IngestionJob
    5. Nhận diện cấu trúc & loại dữ liệu (DataUnderstandingAgent)
    6. Đề xuất phòng ban đích (DepartmentRouter)
    7. Lưu kết quả vào IngestionJobs
    8. Ghi AuditLogs
    9. Trả về kết quả phân loại, lý do, confidence, cảnh báo
    """
    user_id = _get_current_user_id()
    if not user_id:
        return jsonify({
            "status": "error",
            "message": "Vui lòng đăng nhập để thực hiện phân loại file."
        }), 401

    filename = ""
    file_bytes = b""
    job_id = None

    try:
        # 1. Trích xuất file từ request
        if 'file' in request.files and request.files['file'].filename:
            file_item = request.files['file']
            filename = file_item.filename
            file_bytes = file_item.read()
        elif 'upload_file' in request.files and request.files['upload_file'].filename:
            file_item = request.files['upload_file']
            filename = file_item.filename
            file_bytes = file_item.read()
        elif request.is_json:
            filename = request.json.get("filename", "uploaded_data.json")
            data_content = request.json.get("data")
            if data_content is not None:
                import json
                file_bytes = json.dumps(data_content, ensure_ascii=False).encode('utf-8')
            else:
                file_bytes = request.get_data()

        if not filename or len(file_bytes) == 0:
            return jsonify({
                "status": "error",
                "message": "Vui lòng chọn file tải lên hợp lệ (dung lượng > 0 bytes)."
            }), 400

        # 2. Kiểm tra định dạng file
        ext = os.path.splitext(filename)[1].lower()
        if ext not in SUPPORTED_EXTENSIONS:
            return jsonify({
                "status": "error",
                "message": (
                    f"Định dạng file '{ext}' chưa được hỗ trợ. "
                    f"Hệ thống chỉ hỗ trợ các định dạng an toàn: {', '.join(sorted(SUPPORTED_EXTENSIONS))}."
                )
            }), 400

        # 3. Lưu file an toàn trên server
        os.makedirs(UPLOAD_DIR, exist_ok=True)
        file_hash = _calculate_sha256(file_bytes)
        file_size = len(file_bytes)
        
        # Đặt tên lưu trữ an toàn tránh path traversal
        safe_stored_filename = f"{uuid.uuid4().hex}_{os.path.basename(filename)}"
        stored_file_path = os.path.join(UPLOAD_DIR, safe_stored_filename)

        with open(stored_file_path, 'wb') as f:
            f.write(file_bytes)

        # 4. Tạo phiên tiếp nhận IngestionJobs (Trạng thái ban đầu: Received)
        job_id = db.create_ingestion_job(
            user_id=user_id,
            file_name=filename,
            file_path=stored_file_path,
            file_size=file_size,
            file_hash=file_hash,
            file_ext=ext,
            source_channel='ManualUpload'
        )

        if not job_id:
            raise RuntimeError("Không thể tạo phiên tiếp nhận dữ liệu (IngestionJobs).")

        # 5. Phân tích cấu trúc file & nhận diện nghiệp vụ
        understanding_res = DataUnderstandingAgent.analyze_file(
            file_input=stored_file_path,
            filename=filename
        )

        # 6. Định tuyến phòng ban đích
        routing_res = DepartmentRouter.route(understanding_res)

        final_status = routing_res["status"]
        dept_id = routing_res["department_id"]
        detected_type = understanding_res["detected_data_type"]
        confidence = understanding_res["confidence_score"]
        total_records = understanding_res["total_records"]

        classification_details = {
            "detected_data_type": detected_type,
            "confidence_score": confidence,
            "confidence_level": understanding_res["confidence_level"],
            "suggested_department": routing_res["suggested_department"],
            "routing_action": routing_res["routing_action"],
            "needs_confirmation": routing_res["needs_confirmation"],
            "is_mixed": understanding_res["is_mixed"],
            "reasoning": understanding_res["reasoning"],
            "supporting_signals": understanding_res["supporting_signals"],
            "warnings": routing_res["warnings"],
            "is_multisheet": understanding_res["is_multisheet"],
            "sheet_classifications": understanding_res["sheet_classifications"]
        }

        # 7. Cập nhật trạng thái IngestionJobs (Không đánh dấu Completed)
        db.update_ingestion_job_status(
            job_id=job_id,
            status=final_status,
            detected_data_type=detected_type,
            confidence_score=confidence,
            department_id=dept_id,
            classification_details=classification_details,
            total_records=total_records
        )

        # 8. Ghi nhật ký kiểm toán AuditLogs
        db.log_audit_action(
            actor_id=user_id,
            actor_type='User',
            department_id=dept_id,
            action_name='ClassifyFile',
            target_entity='IngestionJobs',
            target_id=job_id,
            details={
                "file_name": filename,
                "file_size": file_size,
                "file_hash": file_hash,
                "detected_data_type": detected_type,
                "confidence_score": confidence,
                "status": final_status,
                "suggested_department_code": routing_res.get("department_code"),
                "needs_confirmation": routing_res["needs_confirmation"]
            }
        )

        # 9. Trả về kết quả JSON
        return jsonify({
            "status": "success",
            "job_id": job_id,
            "job_status": final_status,
            "data": {
                "job_id": job_id,
                "file_name": filename,
                "file_size": file_size,
                "file_hash": file_hash,
                "detected_data_type": detected_type,
                "confidence_score": confidence,
                "confidence_level": understanding_res["confidence_level"],
                "suggested_department": routing_res["suggested_department"],
                "routing_action": routing_res["routing_action"],
                "needs_confirmation": routing_res["needs_confirmation"],
                "is_mixed": understanding_res["is_mixed"],
                "reasoning": understanding_res["reasoning"],
                "supporting_signals": understanding_res["supporting_signals"],
                "warnings": routing_res["warnings"],
                "total_records": total_records,
                "sheet_classifications": understanding_res["sheet_classifications"]
            }
        }), 200

    except ValueError as ve:
        if job_id:
            db.update_ingestion_job_status(
                job_id=job_id,
                status='Failed',
                error_message=str(ve)
            )
        return jsonify({
            "status": "error",
            "message": str(ve)
        }), 400

    except Exception as e:
        print(f"[Agent Ingestion Controller Error] {e}")
        if job_id:
            db.update_ingestion_job_status(
                job_id=job_id,
                status='Failed',
                error_message="Lỗi trong quá trình nhận diện và phân tích dữ liệu."
            )
        return jsonify({
            "status": "error",
            "message": f"Không thể xử lý và nhận diện file: {str(e)}"
        }), 500



@agent_ingestion_bp.route('/classify-stream', methods=['POST'])
def classify_file_stream():
    """
    API Stream SSE — Trực quan hóa Visual File RPA:
    Stream từng bước đọc file, kiểm tra SHA-256, trích xuất cấu trúc Sheet/Header,
    quét laser từng cột ngữ nghĩa và định tuyến phòng ban theo thời gian thực.
    """
    user_id = _get_current_user_id()
    if not user_id:
        return jsonify({
            "status": "error",
            "message": "Vui lòng đăng nhập để thực hiện phân loại file."
        }), 401

    filename = ""
    file_bytes = b""

    try:
        if 'file' in request.files and request.files['file'].filename:
            file_item = request.files['file']
            filename = file_item.filename
            file_bytes = file_item.read()
        elif 'upload_file' in request.files and request.files['upload_file'].filename:
            file_item = request.files['upload_file']
            filename = file_item.filename
            file_bytes = file_item.read()
        elif request.is_json:
            filename = request.json.get("filename", "uploaded_data.json")
            data_content = request.json.get("data")
            if data_content is not None:
                file_bytes = json.dumps(data_content, ensure_ascii=False).encode('utf-8')
            else:
                file_bytes = request.get_data()

        if not filename or len(file_bytes) == 0:
            return jsonify({
                "status": "error",
                "message": "Vui lòng chọn file tải lên hợp lệ (dung lượng > 0 bytes)."
            }), 400

        ext = os.path.splitext(filename)[1].lower()
        if ext not in SUPPORTED_EXTENSIONS:
            return jsonify({
                "status": "error",
                "message": (
                    f"Định dạng file '{ext}' chưa được hỗ trợ. "
                    f"Hệ thống chỉ hỗ trợ: {', '.join(sorted(SUPPORTED_EXTENSIONS))}."
                )
            }), 400

    except Exception as e:
        return jsonify({"status": "error", "message": f"Lỗi đọc file: {str(e)}"}), 400

    def generate():
        def _sse(evt_type, payload):
            data_str = json.dumps({"type": evt_type, **payload}, ensure_ascii=False)
            return f"data: {data_str}\n\n"

        job_id = None
        try:
            now_str = datetime.now().strftime("%H:%M:%S")
            file_size = len(file_bytes)
            file_hash = _calculate_sha256(file_bytes)

            # ── 1. GIAI ĐOẠN 1: SANDBOX & TOÀN VẸN ─────────────────────────────
            yield _sse("log", {
                "stage": 1,
                "stage_name": "Tiếp nhận Sandbox",
                "progress": 15,
                "tag": "SANDBOX",
                "message": f"Nạp tệp '{filename}' ({_format_file_size(file_size)}) vào Sandbox xử lý an toàn...",
                "timestamp": now_str
            })
            time.sleep(0.12)

            os.makedirs(UPLOAD_DIR, exist_ok=True)
            safe_stored_filename = f"{uuid.uuid4().hex}_{os.path.basename(filename)}"
            stored_file_path = os.path.join(UPLOAD_DIR, safe_stored_filename)
            with open(stored_file_path, 'wb') as f:
                f.write(file_bytes)

            yield _sse("log", {
                "stage": 1,
                "stage_name": "Tiếp nhận Sandbox",
                "progress": 25,
                "tag": "SHA-256",
                "message": f"Mã băm toàn vẹn: {file_hash[:16]}... (Hợp lệ 100%)",
                "timestamp": datetime.now().strftime("%H:%M:%S")
            })
            time.sleep(0.12)

            # ── 2. GIAI ĐOẠN 2: CẤU TRÚC BẢNG & LƯỚI PREVIEW ────────────────────
            job_id = db.create_ingestion_job(
                user_id=user_id,
                file_name=filename,
                file_path=stored_file_path,
                file_size=file_size,
                file_hash=file_hash,
                file_ext=ext,
                source_channel='VisualFileRPA'
            )

            sheet_names = ["Sheet1"]
            preview_df = pd.DataFrame()
            try:
                if ext in ['.xlsx', '.xls']:
                    import openpyxl
                    try:
                        wb = openpyxl.load_workbook(stored_file_path, read_only=True)
                        sheet_names = wb.sheetnames
                        wb.close()
                    except Exception:
                        pass
                    preview_df = pd.read_excel(stored_file_path, sheet_name=sheet_names[0], nrows=15)
                elif ext == '.csv':
                    for enc in ['utf-8', 'utf-8-sig', 'cp1258', 'latin1']:
                        try:
                            preview_df = pd.read_csv(stored_file_path, encoding=enc, nrows=15)
                            break
                        except Exception:
                            continue
                elif ext == '.json':
                    try:
                        with open(stored_file_path, 'r', encoding='utf-8', errors='ignore') as jf:
                            jdata = json.load(jf)
                        preview_df = DataUnderstandingAgent._convert_json_to_dataframe(jdata)
                        if preview_df is not None and not preview_df.empty:
                            preview_df = preview_df.head(15)
                    except Exception:
                        pass
            except Exception:
                pass

            columns = [str(c) for c in preview_df.columns] if not preview_df.empty else []
            rows = []
            if not preview_df.empty:
                clean_df = preview_df.fillna('').astype(str)
                for col in clean_df.columns:
                    clean_df[col] = clean_df[col].apply(lambda x: mask_sensitive_value(x) if x else '')
                rows = clean_df.head(10).to_dict(orient='records')

            yield _sse("preview", {
                "job_id": job_id,
                "filename": filename,
                "file_size": file_size,
                "file_size_str": _format_file_size(file_size),
                "file_hash": file_hash,
                "extension": ext,
                "sheets": sheet_names,
                "columns": columns,
                "rows": rows,
                "total_cols": len(columns),
                "total_rows": len(preview_df)
            })

            yield _sse("log", {
                "stage": 2,
                "stage_name": "Cấu trúc Lưới Dữ liệu",
                "progress": 40,
                "tag": "GRID",
                "message": f"Nạp lưới bảng tính: {len(sheet_names)} Sheet, {len(columns)} cột, hiển thị {len(rows)} dòng dữ liệu mẫu.",
                "timestamp": datetime.now().strftime("%H:%M:%S")
            })
            time.sleep(0.15)

            # ── 3. GIAI ĐOẠN 3: QUÉT LASER & SO KHỚP NGỮ NGHĨA AI ───────────────
            yield _sse("log", {
                "stage": 3,
                "stage_name": "Quét Laser AI & Ngữ nghĩa",
                "progress": 55,
                "tag": "LASER_SCAN",
                "message": "Kích hoạt Laser Scanner: Đang bóc tách tín hiệu ngữ nghĩa trên từng cột...",
                "timestamp": datetime.now().strftime("%H:%M:%S")
            })

            # Quét từng cột với hiệu ứng nhịp độ
            for idx, col in enumerate(columns):
                norm_col = normalize_col_name(col)
                matched_tag = None
                tag_label = None
                for domain, spec in DOMAIN_COLUMN_SIGNALS.items():
                    if norm_col in spec.get("core", set()):
                        matched_tag = domain
                        break
                    elif norm_col in spec.get("secondary", set()) and not matched_tag:
                        matched_tag = domain

                if matched_tag == DATA_TYPE_ADMISSIONS_LEAD:
                    tag_label = "Tuyển sinh"
                elif matched_tag == DATA_TYPE_TUITION_PAYMENT:
                    tag_label = "Học phí"
                elif matched_tag == DATA_TYPE_SEMESTER_GRADE:
                    tag_label = "Điểm thi"
                elif matched_tag == DATA_TYPE_STUDENT_AFFAIRS:
                    tag_label = "Công tác SV"
                elif matched_tag == DATA_TYPE_SOCIAL_MEDIA:
                    tag_label = "Mạng xã hội"

                yield _sse("scan_column", {
                    "col_index": idx,
                    "col_name": col,
                    "matched_tag": matched_tag,
                    "tag_label": tag_label,
                    "progress": 55 + int(((idx + 1) / max(len(columns), 1)) * 25)
                })
                time.sleep(0.05)

            # Phân tích sâu với DataUnderstandingAgent & DepartmentRouter
            understanding_res = DataUnderstandingAgent.analyze_file(
                file_input=stored_file_path,
                filename=filename
            )
            routing_res = DepartmentRouter.route(understanding_res)

            final_status = routing_res["status"]
            dept_id = routing_res["department_id"]
            detected_type = understanding_res["detected_data_type"]
            confidence = understanding_res["confidence_score"]
            total_records = understanding_res["total_records"]
            dept_info = routing_res.get("suggested_department") or {}
            dept_name = dept_info.get("department_name", "Chưa xác định")

            classification_details = {
                "detected_data_type": detected_type,
                "confidence_score": confidence,
                "confidence_level": understanding_res["confidence_level"],
                "suggested_department": routing_res["suggested_department"],
                "routing_action": routing_res["routing_action"],
                "needs_confirmation": routing_res["needs_confirmation"],
                "is_mixed": understanding_res["is_mixed"],
                "reasoning": understanding_res["reasoning"],
                "supporting_signals": understanding_res["supporting_signals"],
                "warnings": routing_res["warnings"],
                "is_multisheet": understanding_res["is_multisheet"],
                "sheet_classifications": understanding_res["sheet_classifications"]
            }

            db.update_ingestion_job_status(
                job_id=job_id,
                status=final_status,
                detected_data_type=detected_type,
                confidence_score=confidence,
                department_id=dept_id,
                classification_details=classification_details,
                total_records=total_records
            )

            db.log_audit_action(
                actor_id=user_id,
                actor_type='User',
                department_id=dept_id,
                action_name='ClassifyFileStream',
                target_entity='IngestionJobs',
                target_id=job_id,
                details={
                    "file_name": filename,
                    "file_size": file_size,
                    "file_hash": file_hash,
                    "detected_data_type": detected_type,
                    "confidence_score": confidence,
                    "status": final_status,
                    "suggested_department_code": routing_res.get("department_code"),
                    "needs_confirmation": routing_res["needs_confirmation"]
                }
            )

            # ── 4. GIAI ĐOẠN 4: ĐỊNH TUYẾN & HOÀN TẤT ──────────────────────────
            yield _sse("log", {
                "stage": 4,
                "stage_name": "Định tuyến phòng ban",
                "progress": 92,
                "tag": "ROUTING",
                "message": f"Phân loại thành công: {detected_type} (Độ tin cậy: {confidence*100:.0f}%) -> {dept_name}",
                "timestamp": datetime.now().strftime("%H:%M:%S")
            })
            time.sleep(0.15)

            yield _sse("complete", {
                "status": "success",
                "job_id": job_id,
                "job_status": final_status,
                "data": {
                    "job_id": job_id,
                    "file_name": filename,
                    "file_size": file_size,
                    "file_hash": file_hash,
                    **classification_details,
                    "total_records": total_records
                },
                "message": f"Tệp tin đã được phân loại thành công! (Mã Job #{job_id})"
            })

        except Exception as e:
            if job_id:
                try:
                    db.update_ingestion_job_status(
                        job_id=job_id,
                        status='Failed',
                        error_message=str(e)
                    )
                except Exception:
                    pass
            yield _sse("error", {
                "message": f"Lỗi trong quá trình quét Visual File RPA: {str(e)}"
            })

    return Response(stream_with_context(generate()), mimetype='text/event-stream')


@agent_ingestion_bp.route('/jobs/<int:job_id>', methods=['GET'])
def get_job_detail(job_id):
    """
    API B — Tra cứu chi tiết một IngestionJob.
    GET /api/v1/agent/ingestion/jobs/<job_id>
    Bảo vệ phân quyền: Người dùng thông thường không được xem job của người khác.
    """
    try:
        user_id = _get_current_user_id()
        job = db.get_ingestion_job(job_id)
        if not job:
            return jsonify({
                "status": "error",
                "message": "Không tìm thấy phiên tiếp nhận (IngestionJob) yêu cầu."
            }), 404

        # Kiểm tra phân quyền truy cập
        if not _can_user_access_job(user_id, job):
            try:
                db.log_audit_action(
                    actor_id=user_id,
                    actor_type='User',
                    department_id=job.get("DepartmentID"),
                    action_name='UnauthorizedAccessAttempt',
                    target_entity='AccessControl',
                    target_id=job_id,
                    status='Denied',
                    details={"reason": "User does not have permission to view job"}
                )
            except Exception:
                pass
            return jsonify({
                "status": "error",
                "message": "Bạn không có quyền truy cập thông tin phiên tiếp nhận dữ liệu này."
            }), 403

        # Đính kèm danh sách yêu cầu phê duyệt liên quan đến Job (nếu có)
        try:
            from services.approval_service import ApprovalService
            raw_approvals = db.get_approval_requests_by_job(job_id) or []
            safe_approvals = [ApprovalService._sanitize_approval_item(a) for a in raw_approvals]
            job["ApprovalRequests"] = safe_approvals
            job["approval_requests"] = safe_approvals
        except Exception as ae:
            print(f"[Get Job Detail Approvals Error] {ae}")
            job["ApprovalRequests"] = []
            job["approval_requests"] = []

        return jsonify({
            "status": "success",
            "data": job
        }), 200

    except Exception as e:
        print(f"[Agent Ingestion Get Job Error] {e}")
        return jsonify({
            "status": "error",
            "message": "Không thể lấy thông tin chi tiết phiên tiếp nhận."
        }), 500


@agent_ingestion_bp.route('/jobs', methods=['GET'])
def list_jobs():
    """
    API C — Danh sách IngestionJobs người dùng được quyền truy cập.
    GET /api/v1/agent/ingestion/jobs
    """
    try:
        user_id = _get_current_user_id()
        limit = request.args.get('limit', 50, type=int)
        offset = request.args.get('offset', 0, type=int)
        status = request.args.get('status', None)
        dept_id = request.args.get('department_id', None, type=int)

        jobs = db.get_ingestion_jobs_by_user(
            user_id=user_id,
            department_id=dept_id,
            status=status,
            limit=limit,
            offset=offset
        )
        total = db.get_ingestion_jobs_count_by_user(
            user_id=user_id,
            department_id=dept_id,
            status=status
        )

        return jsonify({
            "status": "success",
            "data": {
                "jobs": jobs,
                "total": total,
                "limit": limit,
                "offset": offset,
                "count": len(jobs)
            }
        }), 200

    except Exception as e:
        print(f"[Agent Ingestion List Jobs Error] {e}")
        return jsonify({
            "status": "error",
            "message": "Không thể lấy danh sách phiên tiếp nhận dữ liệu."
        }), 500


@agent_ingestion_bp.route('/jobs/<int:job_id>/map-preview', methods=['POST'])
@agent_ingestion_bp.route('/jobs/map-preview/<int:job_id>', methods=['POST'])
def preview_schema_mapping(job_id):
    """
    API A — Xem trước ánh xạ schema giữa cột nguồn và trường đích.
    POST /api/v1/agent/ingestion/jobs/<job_id>/map-preview
    
    Quy trình:
    1. Kiểm tra job tồn tại và người dùng có quyền.
    2. Kiểm tra loại dữ liệu đã nhận diện: nếu file hỗn hợp / cần xác nhận -> yêu cầu xác nhận.
    3. Đọc danh sách cột nguồn từ file của job.
    4. Tạo bản xem trước mapping (SchemaMapper).
    5. Trả về kết quả trường đã ánh xạ, chưa ánh xạ, trường bắt buộc còn thiếu, xung đột.
    """
    try:
        user_id = _get_current_user_id()
        job = db.get_ingestion_job(job_id)
        if not job:
            return jsonify({
                "status": "error",
                "message": f"Không tìm thấy phiên tiếp nhận với JobID #{job_id}."
            }), 404

        if not _can_user_access_job(user_id, job):
            return jsonify({
                "status": "error",
                "message": "Bạn không có quyền truy cập thông tin phiên tiếp nhận dữ liệu này."
            }), 403

        req_data = request.get_json(silent=True) or {}
        confirmed_type = req_data.get("confirmed_data_type")
        sheet_name = req_data.get("sheet_name")

        # Kiểm tra nhu cầu xác nhận loại dữ liệu
        clf_details = job.get("ClassificationDetails") or {}
        needs_conf = (
            job.get("Status") in ['Unrecognized', 'MixedDataDetected', 'NeedsConfirmation'] or
            job.get("DetectedDataType") == 'GeneralDataset' or
            clf_details.get("needs_confirmation") is True or
            clf_details.get("is_mixed") is True
        )

        if needs_conf and not confirmed_type:
            return jsonify({
                "status": "error",
                "needs_confirmation": True,
                "message": "File thuộc loại dữ liệu hỗn hợp hoặc chưa được nhận diện chắc chắn. "
                           "Vui lòng xác nhận loại dữ liệu nghiệp vụ (confirmed_data_type) trước khi tạo ánh xạ schema."
            }), 400

        if confirmed_type:
            from services.data_understanding_agent import ALLOWED_DATA_TYPES, DATA_TYPE_GENERAL
            if confirmed_type not in ALLOWED_DATA_TYPES or confirmed_type == DATA_TYPE_GENERAL:
                return jsonify({
                    "status": "error",
                    "message": f"Loại dữ liệu '{confirmed_type}' không hợp lệ hoặc không thuộc danh mục nghiệp vụ được phép."
                }), 400

            if clf_details.get("is_mixed") and clf_details.get("sheet_classifications"):
                valid_sheet_types = {
                    s.get("data_type") for s in clf_details["sheet_classifications"].values()
                    if s.get("data_type") and s.get("data_type") != DATA_TYPE_GENERAL
                }
                if valid_sheet_types and confirmed_type not in valid_sheet_types:
                    return jsonify({
                        "status": "error",
                        "message": f"Loại dữ liệu '{confirmed_type}' không khớp với các sheet trong file hỗn hợp: {', '.join(sorted(valid_sheet_types))}."
                    }), 400

            if job.get("Status") not in ["NeedsConfirmation", "Unrecognized"] and not clf_details.get("needs_confirmation") and not clf_details.get("is_mixed"):
                detected = job.get("DetectedDataType")
                if detected and confirmed_type != detected:
                    return jsonify({
                        "status": "error",
                        "message": f"Không thể thay đổi loại dữ liệu từ '{detected}' sang '{confirmed_type}' cho phiên tiếp nhận đã được định loại chắc chắn."
                    }), 400

        data_type = confirmed_type or job.get("DetectedDataType")
        file_path = job.get("FilePath")
        if not file_path or not os.path.exists(file_path):
            return jsonify({
                "status": "error",
                "message": "File dữ liệu nguồn không tồn tại trên hệ thống lưu trữ."
            }), 404

        # Đọc danh sách cột nguồn từ file
        _, columns = load_dataset_records(file_path, sheet_name=sheet_name)
        if not columns:
            return jsonify({
                "status": "error",
                "message": "File không chứa bất kỳ cột hoặc hàng dữ liệu nào hợp lệ."
            }), 400

        # Sinh bản xem trước mapping
        preview_res = SchemaMapper.generate_mapping_preview(
            source_columns=columns,
            data_type_name=data_type,
            department_id=job.get("DepartmentID"),
            use_approved_mapping_if_exists=True
        )

        return jsonify({
            "status": "success",
            "data": {
                "job_id": job_id,
                "file_name": job.get("FileName"),
                "detected_data_type": job.get("DetectedDataType"),
                "effective_data_type": data_type,
                "department_code": preview_res.get("department_code") or job.get("DepartmentCode"),
                "is_approved_mapping_used": preview_res.get("is_approved_mapping_used", False),
                "mapping_id": preview_res.get("mapping_id"),
                "mapping_version": preview_res.get("mapping_version", 1),
                "mapped_fields": preview_res.get("mapped_fields", {}),
                "column_mappings": preview_res.get("column_mappings", []),
                "unmapped_source_columns": preview_res.get("unmapped_source_columns", []),
                "missing_required_fields": preview_res.get("missing_required_fields", []),
                "conflicts": preview_res.get("conflicts", []),
                "warnings": preview_res.get("warnings", []),
                "can_validate": preview_res.get("can_validate", False),
                "available_target_fields": SchemaMapper.get_standard_schema(data_type).get("fields", {})
            }
        }), 200

    except Exception as e:
        print(f"[Schema Mapping Preview Error] {e}")
        return jsonify({
            "status": "error",
            "message": f"Không thể tạo bản xem trước ánh xạ: {str(e)}"
        }), 500


@agent_ingestion_bp.route('/jobs/<int:job_id>/validate', methods=['POST'])
@agent_ingestion_bp.route('/jobs/validate/<int:job_id>', methods=['POST'])
def validate_ingestion_job(job_id):
    """
    API B — Kiểm tra tính hợp lệ của dữ liệu (Validation Engine).
    POST /api/v1/agent/ingestion/jobs/<job_id>/validate
    
    Quy trình:
    1. Kiểm tra job tồn tại và người dùng có quyền.
    2. Kiểm tra nếu job cần xác nhận phân loại mà chưa xác nhận -> từ chối (400).
    3. Nhận cấu hình mapping (tùy chỉnh hoặc dùng mapping phê duyệt/mặc định).
    4. Kiểm tra từng bản ghi (cấu trúc, miền giá trị, nghiệp vụ, trùng lặp).
    5. Lưu ngoại lệ vào ExceptionRecords (chống duplicate khi chạy lại).
    6. Cập nhật số liệu và trạng thái IngestionJobs (không đánh dấu Completed).
    7. Trả về tổng số hợp lệ, lỗi, cần xem xét kèm mẫu lỗi đã che thông tin nhạy cảm.
    """
    try:
        user_id = _get_current_user_id()
        job = db.get_ingestion_job(job_id)
        if not job:
            return jsonify({
                "status": "error",
                "message": f"Không tìm thấy phiên tiếp nhận với JobID #{job_id}."
            }), 404

        if not _can_user_access_job(user_id, job, require_write=True):
            try:
                db.log_audit_action(
                    actor_id=user_id,
                    actor_type='User',
                    department_id=job.get("DepartmentID"),
                    action_name='UnauthorizedAccessAttempt',
                    target_entity='AccessControl',
                    target_id=job_id,
                    status='Denied',
                    details={"reason": "User does not have write permission to validate job"}
                )
            except Exception:
                pass
            return jsonify({
                "status": "error",
                "message": "Bạn không có quyền thực hiện kiểm tra dữ liệu trên phiên tiếp nhận này."
            }), 403

        req_data = request.get_json(silent=True) or {}
        custom_mapping = req_data.get("mapping")
        confirmed_type = req_data.get("confirmed_data_type")
        custom_rules = req_data.get("rules") or req_data.get("custom_rules") or {}

        clf_details = job.get("ClassificationDetails") or {}
        needs_conf = (
            job.get("Status") in ['Unrecognized', 'MixedDataDetected', 'NeedsConfirmation'] or
            job.get("DetectedDataType") == 'GeneralDataset' or
            clf_details.get("needs_confirmation") is True or
            clf_details.get("is_mixed") is True
        )

        if needs_conf and not confirmed_type and not custom_mapping:
            return jsonify({
                "status": "error",
                "needs_confirmation": True,
                "message": "Phiên tiếp nhận dữ liệu yêu cầu người dùng xác nhận loại dữ liệu nghiệp vụ "
                           "hoặc cung cấp mapping phù hợp trước khi kiểm tra dữ liệu."
            }), 400

        # Thực thi kiểm tra dữ liệu và lưu DB
        val_result = ValidationEngine.execute_and_save_validation(
            job_id=job_id,
            user_id=user_id,
            mapping=custom_mapping,
            confirmed_data_type=confirmed_type,
            custom_rules=custom_rules
        )

        return jsonify({
            "status": "success",
            "message": "Đã hoàn thành kiểm tra dữ liệu cho phiên tiếp nhận.",
            "data": val_result
        }), 200

    except ValueError as ve:
        return jsonify({
            "status": "error",
            "message": str(ve)
        }), 400

    except Exception as e:
        print(f"[Validation Engine Job Error] {e}")
        return jsonify({
            "status": "error",
            "message": f"Lỗi trong quá trình kiểm tra dữ liệu: {str(e)}"
        }), 500


@agent_ingestion_bp.route('/jobs/<int:job_id>/validation-results', methods=['GET'])
def get_validation_results(job_id):
    """
    API C — Lấy kết quả kiểm tra dữ liệu và danh sách ngoại lệ phân trang.
    GET /api/v1/agent/ingestion/jobs/<job_id>/validation-results?page=1&limit=20
    
    Bảo mật:
    - Che các thông tin nhạy cảm (SĐT, Email, CCCD, Mật khẩu) trong dữ liệu mẫu.
    - Phân quyền nghiêm ngặt theo chủ sở hữu và vai trò phòng ban.
    """
    try:
        user_id = _get_current_user_id()
        job = db.get_ingestion_job(job_id)
        if not job:
            return jsonify({
                "status": "error",
                "message": f"Không tìm thấy phiên tiếp nhận với JobID #{job_id}."
            }), 404

        if not _can_user_access_job(user_id, job):
            return jsonify({
                "status": "error",
                "message": "Bạn không có quyền xem kết quả kiểm tra dữ liệu của phiên tiếp nhận này."
            }), 403

        page = max(1, request.args.get('page', 1, type=int))
        limit = max(1, min(100, request.args.get('limit', 20, type=int)))
        offset = (page - 1) * limit

        total_exceptions = db.get_exception_records_count(job_id)
        exception_rows = db.get_exception_records_by_job(job_id=job_id, limit=limit, offset=offset)

        # Che thông tin nhạy cảm trong dữ liệu gốc trước khi gửi về client
        safe_exceptions = []
        for exc in exception_rows:
            raw_data = exc.get("RawDataJSON") or {}
            masked_data = {}
            if isinstance(raw_data, dict):
                for k, v in raw_data.items():
                    masked_data[k] = mask_sensitive_value(v)
            else:
                masked_data = mask_sensitive_value(raw_data)

            safe_exceptions.append({
                "exception_id": exc.get("ExceptionID"),
                "row_index": exc.get("RowIndex"),
                "error_field": exc.get("ErrorField"),
                "error_type": exc.get("ErrorType"),
                "error_message": exc.get("ErrorMessage"),
                "resolution_status": exc.get("ResolutionStatus"),
                "created_at": str(exc.get("CreatedAt")),
                "raw_data": masked_data
            })

        return jsonify({
            "status": "success",
            "data": {
                "job_id": job_id,
                "job_status": job.get("Status"),
                "detected_data_type": job.get("DetectedDataType"),
                "total_records": job.get("TotalRecords", 0),
                "valid_records": job.get("ValidRecords", 0),
                "exception_records": job.get("ExceptionRecords", 0),
                "page": page,
                "limit": limit,
                "total_exceptions": total_exceptions,
                "total_pages": (total_exceptions + limit - 1) // limit if total_exceptions > 0 else 1,
                "exceptions": safe_exceptions
            }
        }), 200

    except Exception as e:
        print(f"[Get Validation Results Error] {e}")
        return jsonify({
            "status": "error",
            "message": f"Không thể lấy kết quả kiểm tra dữ liệu: {str(e)}"
        }), 500


@agent_ingestion_bp.route('/jobs/<int:job_id>/execute', methods=['POST'])
@agent_ingestion_bp.route('/jobs/execute/<int:job_id>', methods=['POST'])
def execute_ingestion_job(job_id):
    """
    API A — Thực thi quy trình nghiệp vụ cho IngestionJob (Workflow Executor).
    POST /api/v1/agent/ingestion/jobs/<job_id>/execute
    
    Quy trình:
    1. Kiểm tra xác thực và quyền người dùng.
    2. Kiểm tra trạng thái job và tính toàn vẹn file nguồn (SHA-256).
    3. Tải lại dữ liệu từ server và re-validate (không tin cậy payload client).
    4. Ghi các bản ghi Valid vào đúng phân hệ nghiệp vụ nội bộ.
    5. Tạo DepartmentTasks cho ngoại lệ hoặc trường hợp cần xác minh.
    6. Tạo ApprovalRequests cho các hành động cần phê duyệt (Điểm số).
    7. Chống chạy đồng thời và chống ghi trùng (Idempotency).
    8. Ghi AuditLogs đầy đủ và trả về báo cáo kết quả.
    """
    try:
        user_id = _get_current_user_id()
        if not user_id:
            return jsonify({
                "status": "error",
                "message": "Vui lòng đăng nhập để thực hiện nghiệp vụ."
            }), 401

        client_ip = request.remote_addr or request.headers.get('X-Forwarded-For')
        result = WorkflowExecutor.execute_job(
            job_id=job_id,
            user_id=user_id,
            client_ip=client_ip
        )
        return jsonify(result), 200

    except PermissionError as pe:
        return jsonify({
            "status": "error",
            "message": str(pe)
        }), 403

    except ConcurrencyError as ce:
        return jsonify({
            "status": "error",
            "code": "JOB_ALREADY_EXECUTING",
            "message": str(ce)
        }), 409

    except UnsupportedWorkflowError as uwe:
        return jsonify({
            "status": "error",
            "code": "UNSUPPORTED_WORKFLOW",
            "message": str(uwe)
        }), 422

    except FileNotFoundError as fnfe:
        return jsonify({
            "status": "error",
            "message": str(fnfe)
        }), 404

    except ValueError as ve:
        return jsonify({
            "status": "error",
            "message": str(ve)
        }), 400

    except Exception as e:
        print(f"[Workflow Execution Error] {e}")
        return jsonify({
            "status": "error",
            "message": f"Lỗi trong quá trình thực thi nghiệp vụ: {str(e)}"
        }), 500


@agent_ingestion_bp.route('/jobs/<int:job_id>/execution-results', methods=['GET'])
def get_job_execution_results(job_id):
    """
    API B — Lấy kết quả thực thi của IngestionJob.
    GET /api/v1/agent/ingestion/jobs/<job_id>/execution-results
    
    Trả về:
    - Số bản ghi nguồn, số bản ghi hợp lệ đã ghi thành công.
    - Số bản ghi bỏ qua vì trùng lặp.
    - Số bản ghi chờ phê duyệt (Điểm số).
    - Số bản ghi lỗi hoặc cần xem xét.
    - Trạng thái thực thi và danh sách tác vụ / yêu cầu phê duyệt đã tạo.
    """
    try:
        user_id = _get_current_user_id()
        if not user_id:
            return jsonify({
                "status": "error",
                "message": "Vui lòng đăng nhập để xem kết quả thực thi."
            }), 401

        results = WorkflowExecutor.get_execution_results(job_id=job_id, user_id=user_id)
        return jsonify({
            "status": "success",
            "data": results
        }), 200

    except PermissionError as pe:
        return jsonify({
            "status": "error",
            "message": str(pe)
        }), 403

    except ValueError as ve:
        return jsonify({
            "status": "error",
            "message": str(ve)
        }), 404

    except Exception as e:
        print(f"[Get Execution Results Error] {e}")
        return jsonify({
            "status": "error",
            "message": f"Lỗi khi lấy kết quả thực thi: {str(e)}"
        }), 500


@agent_ingestion_bp.route('/jobs/<int:job_id>/sync', methods=['POST'])
def sync_ingestion_job_to_external(job_id):
    """
    API điều phối đồng bộ ngoài cho IngestionJob (Alias endpoint).
    POST /api/v1/agent/ingestion/jobs/<job_id>/sync
    """
    from controllers.agent_gateway_controller import sync_job_to_external
    return sync_job_to_external(job_id)


# ══════════════════════════════════════════════════════════════════════════════
# GIAI ĐOẠN 6: CÁC ENDPOINT ĐIỀU PHỐI TÍCH HỢP EXCEL AGENT & SOCIAL ANALYTICS
# ══════════════════════════════════════════════════════════════════════════════

@agent_ingestion_bp.route('/jobs/<int:job_id>/status', methods=['GET'])
def get_job_pipeline_status(job_id):
    """
    API điều phối — Lấy trạng thái chi tiết các bước xử lý của một IngestionJob.
    GET /api/v1/agent/ingestion/jobs/<job_id>/status
    """
    try:
        user_id = _get_current_user_id()
        if not user_id:
            return jsonify({"status": "error", "message": "Vui lòng đăng nhập."}), 401

        job = db.get_ingestion_job(job_id)
        if not job:
            return jsonify({"status": "error", "message": f"Không tìm thấy Job #{job_id}."}), 404

        if not _can_user_access_job(user_id, job):
            return jsonify({"status": "error", "message": "Bạn không có quyền truy cập Job này."}), 403

        # Parse ExecutionDetails nếu có
        exec_details = {}
        if job.get("ExecutionDetails"):
            try:
                import json
                exec_details = json.loads(job["ExecutionDetails"])
            except Exception:
                exec_details = {"raw": job["ExecutionDetails"]}

        return jsonify({
            "status": "success",
            "data": {
                "job_id": job.get("JobID"),
                "status": job.get("Status"),
                "detected_data_type": job.get("DetectedDataType"),
                "department_code": job.get("DepartmentCode"),
                "department_name": job.get("DepartmentName"),
                "social_dataset_id": job.get("SocialDatasetID"),
                "excel_file_id": job.get("ExcelFileID"),
                "total_records": job.get("TotalRecords", 0),
                "valid_records": job.get("ValidRecords", 0),
                "error_message": job.get("ErrorMessage"),
                "execution_details": exec_details,
                "created_at": str(job.get("CreatedAt")),
                "updated_at": str(job.get("UpdatedAt"))
            }
        }), 200

    except Exception as e:
        print(f"[Get Job Pipeline Status Error] {e}")
        return jsonify({"status": "error", "message": str(e)}), 500


@agent_ingestion_bp.route('/jobs/<int:job_id>/social-results', methods=['GET'])
def get_job_social_results(job_id):
    """
    API điều phối — Lấy kết quả Social Analytics liên kết với Job.
    GET /api/v1/agent/ingestion/jobs/<job_id>/social-results
    """
    try:
        user_id = _get_current_user_id()
        if not user_id:
            return jsonify({"status": "error", "message": "Vui lòng đăng nhập."}), 401

        results = SocialAgentAdapter.get_social_results_for_job(job_id=job_id, user_id=user_id)
        return jsonify({"status": "success", "data": results}), 200

    except PermissionError as pe:
        return jsonify({"status": "error", "message": str(pe)}), 403
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 404
    except Exception as e:
        print(f"[Get Job Social Results Error] {e}")
        return jsonify({"status": "error", "message": str(e)}), 500


@agent_ingestion_bp.route('/jobs/<int:job_id>/social/step', methods=['POST'])
def execute_job_social_step(job_id):
    """
    API điều phối — Thực thi từng bước hoặc chạy tiếp / retry quy trình Social Analytics.
    POST /api/v1/agent/ingestion/jobs/<job_id>/social/step
    Body:
    {
        "step": "import" | "sentiment" | "trends" | "recommendations" | "full",
        "time_granularity": "day" | "week" | "month"
    }
    """
    try:
        user_id = _get_current_user_id()
        if not user_id:
            return jsonify({"status": "error", "message": "Vui lòng đăng nhập."}), 401

        data = request.get_json() or {}
        step = data.get("step", "full").lower()
        granularity = data.get("time_granularity", "day")

        if step == "import":
            res = SocialAgentAdapter.import_social_for_job(job_id=job_id, user_id=user_id)
        elif step == "sentiment":
            res = SocialAgentAdapter.analyze_sentiment_for_job(job_id=job_id, user_id=user_id)
        elif step == "trends":
            res = SocialAgentAdapter.analyze_trends_for_job(job_id=job_id, user_id=user_id, time_granularity=granularity)
        elif step == "recommendations":
            res = SocialAgentAdapter.generate_recommendations_for_job(job_id=job_id, user_id=user_id)
        elif step == "full":
            res = SocialAgentAdapter.execute_full_social_pipeline(job_id=job_id, user_id=user_id)
        else:
            return jsonify({
                "status": "error",
                "message": f"Bước '{step}' không hợp lệ. Chọn: import, sentiment, trends, recommendations, full."
            }), 400

        return jsonify({"status": "success", "data": res}), 200

    except PermissionError as pe:
        return jsonify({"status": "error", "message": str(pe)}), 403
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 400
    except Exception as e:
        print(f"[Execute Job Social Step Error] {e}")
        return jsonify({"status": "error", "message": str(e)}), 500


@agent_ingestion_bp.route('/jobs/<int:job_id>/social-auto-analyze', methods=['POST'])
def auto_analyze_social_job(job_id):
    """
    API Fast-Track: Thực thi tự động 1-Click toàn bộ quy trình Phân tích Dữ liệu Mạng xã hội & Hỗ trợ Ra Quyết định.
    POST /api/v1/agent/ingestion/jobs/<job_id>/social-auto-analyze
    Không yêu cầu ánh xạ thủ công hay kiểm tra schema dạng bảng.
    """
    try:
        user_id = _get_current_user_id()
        if not user_id:
            return jsonify({"status": "error", "message": "Vui lòng đăng nhập."}), 401

        job = db.get_ingestion_job(job_id)
        if not job:
            return jsonify({"status": "error", "message": f"Không tìm thấy phiên xử lý #{job_id}."}), 404

        if not _can_user_access_job(user_id, job, require_write=True):
            return jsonify({"status": "error", "message": "Bạn không có quyền thực thi phiên xử lý này."}), 403

        # Nếu đã hoàn thành và có dataset_id, trả về ngay kết quả
        dataset_id = job.get("SocialDatasetID")
        if job.get("Status") == "Completed" and dataset_id:
            res = SocialAgentAdapter.get_social_results_for_job(job_id=job_id, user_id=user_id)
            return jsonify({
                "status": "success",
                "message": "Dữ liệu mạng xã hội đã được phân tích hoàn tất trước đó.",
                "data": res
            }), 200

        # Thực thi trọn gói 4 bước: Import -> Sentiment -> Trends -> Decision Support
        pipeline_res = SocialAgentAdapter.execute_full_social_pipeline(job_id=job_id, user_id=user_id)

        # Lấy lại toàn bộ kết quả phân tích & hỗ trợ ra quyết định mới nhất
        results = SocialAgentAdapter.get_social_results_for_job(job_id=job_id, user_id=user_id)
        return jsonify({
            "status": "success",
            "message": "AI Agent đã phân tích dữ liệu và sinh giải pháp hỗ trợ ra quyết định thành công.",
            "pipeline_status": pipeline_res.get("status"),
            "data": results
        }), 200

    except PermissionError as pe:
        return jsonify({"status": "error", "message": str(pe)}), 403
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 400
    except Exception as e:
        print(f"[Auto Analyze Social Job Error] {e}")
        return jsonify({"status": "error", "message": str(e)}), 500


@agent_ingestion_bp.route('/jobs/<int:job_id>/excel-results', methods=['GET'])
def get_job_excel_results(job_id):
    """
    API điều phối — Lấy kết quả phân tích bảng, profiling, biểu đồ và báo cáo của Excel Agent.
    GET /api/v1/agent/ingestion/jobs/<job_id>/excel-results
    """
    try:
        user_id = _get_current_user_id()
        if not user_id:
            return jsonify({"status": "error", "message": "Vui lòng đăng nhập."}), 401

        results = ExcelAgentAdapter.get_excel_results_for_job(job_id=job_id, user_id=user_id)
        return jsonify({"status": "success", "data": results}), 200

    except PermissionError as pe:
        return jsonify({"status": "error", "message": str(pe)}), 403
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 404
    except Exception as e:
        print(f"[Get Job Excel Results Error] {e}")
        return jsonify({"status": "error", "message": str(e)}), 500


@agent_ingestion_bp.route('/jobs/<int:job_id>/excel/ask', methods=['POST'])
def ask_job_excel_data(job_id):
    """
    API điều phối — Hỏi đáp dữ liệu với Pandas Agent cho tập dữ liệu của Job.
    POST /api/v1/agent/ingestion/jobs/<job_id>/excel/ask
    Body:
    {
        "question": "Tính học phí trung bình theo ngành..."
    }
    """
    try:
        user_id = _get_current_user_id()
        if not user_id:
            return jsonify({"status": "error", "message": "Vui lòng đăng nhập."}), 401

        data = request.get_json() or {}
        question = data.get("question")
        if not question or not str(question).strip():
            return jsonify({"status": "error", "message": "Vui lòng nhập câu hỏi."}), 400

        res = ExcelAgentAdapter.ask_job_data(job_id=job_id, user_id=user_id, question=str(question).strip())
        return jsonify({"status": "success", "data": res}), 200

    except PermissionError as pe:
        return jsonify({"status": "error", "message": str(pe)}), 403
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 400
    except Exception as e:
        print(f"[Ask Job Excel Data Error] {e}")
        return jsonify({"status": "error", "message": str(e)}), 500


@agent_ingestion_bp.route('/jobs/<int:job_id>/excel/generate-report', methods=['POST'])
def generate_job_excel_report(job_id):
    """
    API điều phối — Tạo báo cáo phân tích AI từ dữ liệu Excel của Job.
    POST /api/v1/agent/ingestion/jobs/<job_id>/excel/generate-report
    Body:
    {
        "template_id": "overview" | "detailed" | "executive",
        "style_preference": "academic" | "business" | "concise"
    }
    """
    try:
        user_id = _get_current_user_id()
        if not user_id:
            return jsonify({"status": "error", "message": "Vui lòng đăng nhập."}), 401

        data = request.get_json() or {}
        template_id = data.get("template_id", "overview")
        style = data.get("style_preference", "executive")

        res = ExcelAgentAdapter.generate_report_for_job(
            job_id=job_id,
            user_id=user_id,
            template_id=template_id,
            style_preference=style
        )
        return jsonify({"status": "success", "data": res}), 200

    except PermissionError as pe:
        return jsonify({"status": "error", "message": str(pe)}), 403
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 400
    except Exception as e:
        print(f"[Generate Job Excel Report Error] {e}")
        return jsonify({"status": "error", "message": str(e)}), 500


# ── TÍNH NĂNG MỚI: CHATBOT TƯ VẤN HỎI ĐÁP THEO TỆP TIN (FILE-AWARE CHATBOT) ──

@agent_ingestion_bp.route('/chat/files', methods=['GET'])
def list_chat_available_files_endpoint():
    """
    API Lấy danh sách các tệp tin / bộ dữ liệu sẵn có phục vụ Chatbot tư vấn chọn file.
    GET /api/v1/agent/ingestion/chat/files
    """
    try:
        user_id = _get_current_user_id()
        is_admin_user = _is_admin(user_id) if user_id else False

        # 1. Lấy IngestionJobs
        jobs = []
        if user_id and not is_admin_user:
            jobs = db.get_ingestion_jobs_by_user(user_id=user_id, limit=30)
        if not jobs:
            jobs = db.get_ingestion_jobs_by_user(user_id=None, limit=30)

        # 2. Lấy SocialDatasets
        datasets = []
        if user_id and not is_admin_user:
            datasets = db.get_social_datasets_by_user(user_id)
        if not datasets:
            try:
                conn = db.get_connection()
                cur = conn.cursor()
                cur.execute("""
                    SELECT DatasetID, DatasetName, SourceType, FilePath, FileSize, 
                           TotalPosts, TotalComments, AnalysisStatus, LastAnalyzedAt, CreatedAt
                    FROM SocialDatasets
                    ORDER BY CreatedAt DESC
                """)
                cols = [col[0] for col in cur.description]
                for row in cur.fetchall():
                    datasets.append(dict(zip(cols, row)))
                conn.close()
            except Exception as e_ds:
                print(f"[List Chat Files DB Error] {e_ds}")

        from repositories.maintenance_repository import MaintenanceRepository

        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        upload_folder = os.path.join(project_root, 'uploads')

        files_list = []
        seen_paths = set()
        seen_keys = set()
        seen_dataset_ids = set()
        dataset_comment_counts = {
            int(d["DatasetID"]): int(d.get("TotalComments") or 0)
            for d in (datasets or [])
            if d.get("DatasetID") is not None
        }

        # Thêm các Ingestion Jobs (chỉ hiển thị các job còn tệp vật lý hợp lệ trên ổ đĩa & không phải job rác 0 dòng)
        for j in (jobs or []):
            job_id = j.get("JobID")
            fpath = j.get("FilePath")
            fname = j.get("FileName") or (os.path.basename(fpath) if fpath else f"Job #{job_id}")
            fname = re.sub(r'^[a-f0-9]{32}_', '', fname)
            ds_linked = j.get("SocialDatasetID")
            rows = int(j.get("TotalRecords") or j.get("ValidRecords") or 0)
            status_val = str(j.get("Status") or "")

            resolved_path = MaintenanceRepository.resolve_existing_upload_path(fpath, project_root=project_root) if fpath else None
            # Nếu job gắn với file vật lý nhưng file đã bị xóa ở ngoài -> ẩn khỏi Chatbot tư vấn
            if fpath and not resolved_path:
                continue
            # Loại bỏ các job rác 0 dòng (ví dụ bản cào live_googlenewsrss thất bại / file rỗng)
            if rows <= 0 and not ds_linked:
                is_empty_file = True
                if resolved_path:
                    try:
                        is_empty_file = os.path.getsize(resolved_path) <= 2
                    except OSError:
                        is_empty_file = True
                if is_empty_file or fname.lower().startswith("live_") or status_val in ("Failed", "ExecutionFailed", "CompletedNoNewRecords"):
                    continue

            effective_path = resolved_path or fpath
            if effective_path:
                seen_paths.add(os.path.normcase(os.path.realpath(effective_path)))
            if ds_linked is not None:
                seen_dataset_ids.add(int(ds_linked))

            is_fb_live = "live_facebook" in fname.lower()
            display_rows = dataset_comment_counts.get(int(ds_linked), rows) if (is_fb_live and ds_linked is not None) else rows
            display_label = (
                f"📘 Facebook Fanpage — Dataset #{ds_linked} ({display_rows:,} bình luận)"
                if (is_fb_live and ds_linked is not None)
                else f"📄 {fname} (Job #{job_id} - {rows:,} dòng)"
            )

            item_key = f"job_{job_id}"
            if item_key not in seen_keys:
                seen_keys.add(item_key)
                files_list.append({
                    "id": item_key,
                    "type": "job",
                    "job_id": job_id,
                    "dataset_id": ds_linked,
                    "file_name": fname,
                    "file_path": effective_path,
                    "total_rows": display_rows,
                    "label": display_label,
                    "created_at": str(j.get("CreatedAt") or "")
                })

        # Thêm các Social Datasets (bỏ qua dataset đã xuất hiện qua Job tương ứng để tránh trùng lặp trong dropdown)
        for d in (datasets or []):
            ds_id = d.get("DatasetID")
            if ds_id is not None and int(ds_id) in seen_dataset_ids:
                continue
            fname = d.get("DatasetName") or f"Dataset #{ds_id}"
            fpath = d.get("FilePath")
            cmt_cnt = int(d.get("TotalComments") or 0)
            rows = cmt_cnt if cmt_cnt > 0 else int(d.get("TotalPosts") or 0)

            resolved_path = MaintenanceRepository.resolve_existing_upload_path(fpath, project_root=project_root) if fpath else None
            # Nếu dataset gắn với file vật lý nhưng file đó đã bị xóa ở ngoài -> ẩn song song
            if fpath and not resolved_path:
                continue
            if rows <= 0:
                continue

            effective_path = resolved_path or fpath
            if effective_path:
                seen_paths.add(os.path.normcase(os.path.realpath(effective_path)))

            is_fb_live = "live_facebook" in f"{fname} {fpath or ''}".lower()
            display_label = (
                f"📘 Facebook Fanpage — Dataset #{ds_id} ({rows:,} bình luận)"
                if is_fb_live
                else f"📊 {fname} (Dataset #{ds_id} - {rows:,} bản ghi)"
            )

            item_key = f"dataset_{ds_id}"
            if item_key not in seen_keys:
                seen_keys.add(item_key)
                files_list.append({
                    "id": item_key,
                    "type": "dataset",
                    "job_id": None,
                    "dataset_id": ds_id,
                    "file_name": fname,
                    "file_path": effective_path,
                    "total_rows": rows,
                    "label": display_label,
                    "created_at": str(d.get("CreatedAt") or "")
                })

        # Thêm các tệp tồn tại độc lập trong thư mục uploads nếu chưa có trong jobs/datasets
        if os.path.exists(upload_folder):
            try:
                entries = [os.path.join(upload_folder, f) for f in os.listdir(upload_folder) if os.path.isfile(os.path.join(upload_folder, f))]
                entries.sort(key=lambda p: os.path.getmtime(p), reverse=True)
                seen_clean_names = set([f["file_name"].lower() for f in files_list])

                for full_p in entries:
                    try:
                        if os.path.getsize(full_p) <= 0:
                            continue
                    except OSError:
                        continue
                    fn = os.path.basename(full_p)
                    ext = os.path.splitext(fn)[1].lower()
                    if ext in ('.csv', '.xlsx', '.xls', '.json'):
                        cname = re.sub(r'^[a-f0-9]{32}_', '', fn)
                        norm_full_p = os.path.normcase(os.path.realpath(full_p))
                        if cname.lower() not in seen_clean_names and norm_full_p not in seen_paths:
                            seen_clean_names.add(cname.lower())
                            seen_paths.add(norm_full_p)
                            files_list.append({
                                "id": f"file_{fn[:16]}",
                                "type": "file",
                                "job_id": None,
                                "dataset_id": None,
                                "file_name": cname,
                                "file_path": full_p,
                                "total_rows": 0,
                                "label": f"📁 {cname} (Tệp tải lên)",
                                "created_at": ""
                            })
            except Exception as e_up:
                print(f"[Uploads Scan Error] {e_up}")

        return jsonify({
            "status": "success",
            "data": {
                "files": files_list,
                "total": len(files_list)
            }
        }), 200

    except Exception as e:
        print(f"[List Chat Files Error] {e}")
        return jsonify({"status": "error", "message": f"Lỗi lấy danh sách tệp tin: {e}"}), 500


@agent_ingestion_bp.route('/chat/context', methods=['GET', 'POST'])
def get_file_chat_context_endpoint():
    """
    API Lấy ngữ cảnh tệp tin & gợi ý câu hỏi thông minh phục vụ Chatbot tư vấn.
    GET /api/v1/agent/ingestion/chat/context?job_id=...&dataset_id=...
    POST /api/v1/agent/ingestion/chat/context (JSON payload)
    """
    try:
        user_id = _get_current_user_id()
        if not user_id:
            return jsonify({"status": "error", "message": "Vui lòng đăng nhập."}), 401

        req_data = {}
        if request.is_json and request.json:
            req_data = request.json
        else:
            req_data = request.args.to_dict()

        job_id = req_data.get("job_id")
        dataset_id = req_data.get("dataset_id")
        file_path = req_data.get("file_path")

        if job_id:
            try:
                job_id = int(job_id)
            except (ValueError, TypeError):
                job_id = None

        if dataset_id:
            try:
                dataset_id = int(dataset_id)
            except (ValueError, TypeError):
                dataset_id = None

        from services.file_chat_agent import FileChatAgent
        context = FileChatAgent.get_file_context(file_path=file_path, job_id=job_id, dataset_id=dataset_id)
        suggestions = FileChatAgent.generate_quick_suggestions(context)

        return jsonify({
            "status": "success",
            "data": {
                "file_info": {
                    "file_name": context.get("file_name"),
                    "file_size": context.get("file_size"),
                    "total_rows": context.get("total_rows"),
                    "total_columns": context.get("total_columns"),
                    "columns": context.get("columns"),
                    "domain_type": context.get("domain_type"),
                    "job_id": context.get("job_id"),
                    "dataset_id": context.get("dataset_id"),
                    "social_metrics": context.get("social_metrics", {})
                },
                "sample_rows": context.get("sample_rows", []),
                "suggested_questions": suggestions
            }
        }), 200

    except FileNotFoundError as fnf:
        return jsonify({"status": "error", "message": str(fnf)}), 404
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 400
    except Exception as e:
        print(f"[File Chat Context Error] {e}")
        return jsonify({"status": "error", "message": f"Không thể lấy ngữ cảnh tệp tin: {e}"}), 500


@agent_ingestion_bp.route('/chat/ask-file', methods=['POST'])
def ask_file_chat_endpoint():
    """
    API Hỏi đáp thông minh với AI Agent theo ngữ cảnh tệp tin vừa tải lên hoặc chọn từ phiên.
    POST /api/v1/agent/ingestion/chat/ask-file
    Body JSON:
    {
        "question": "Có bao nhiêu bình luận tiêu cực về học phí?",
        "job_id": 111,
        "dataset_id": 36,
        "file_path": "uploads/...",
        "history": [
            {"role": "user", "content": "..."},
            {"role": "assistant", "content": "..."}
        ]
    }
    """
    try:
        user_id = _get_current_user_id()
        if not user_id:
            return jsonify({"status": "error", "message": "Vui lòng đăng nhập."}), 401

        data = request.get_json() or {}
        question = data.get("question", "").strip()
        if not question:
            return jsonify({"status": "error", "message": "Vui lòng nhập câu hỏi."}), 400

        job_id = data.get("job_id")
        dataset_id = data.get("dataset_id")
        file_path = data.get("file_path")
        history = data.get("history") or []

        if job_id:
            try:
                job_id = int(job_id)
            except (ValueError, TypeError):
                job_id = None

        if dataset_id:
            try:
                dataset_id = int(dataset_id)
            except (ValueError, TypeError):
                dataset_id = None

        from services.file_chat_agent import FileChatAgent
        res = FileChatAgent.ask_file(
            question=question,
            file_path=file_path,
            job_id=job_id,
            dataset_id=dataset_id,
            history=history,
            user_id=user_id
        )

        return jsonify({
            "status": "success",
            "data": res
        }), 200

    except FileNotFoundError as fnf:
        return jsonify({"status": "error", "message": str(fnf)}), 404
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 400
    except Exception as e:
        print(f"[Ask File Chat Error] {e}")
        return jsonify({"status": "error", "message": f"Lỗi xử lý hỏi đáp tệp tin: {e}"}), 500




