import os
import re
import json
import time
import hashlib
from typing import Dict, List, Any, Optional, Tuple, Union

import database as db
from services.approval_service import (
    ApprovalService,
    ROLE_ADMIN,
    ROLE_MANAGER,
    ROLE_OFFICER,
    ROLE_VIEWER,
    STATUS_APPROVED
)
from services.data_understanding_agent import (
    DATA_TYPE_ADMISSIONS_LEAD,
    DATA_TYPE_TUITION_PAYMENT,
    DATA_TYPE_SEMESTER_GRADE,
    DATA_TYPE_STUDENT_AFFAIRS,
    DATA_TYPE_SOCIAL_MEDIA,
    DATA_TYPE_GENERAL,
    mask_sensitive_value
)
from services.external_gateway.base_connector import (
    BaseConnector,
    ConnectorResult,
    SSRFValidationError,
    ConnectorConfigurationError,
    validate_target_url,
    sanitize_sensitive_data,
    SYNC_STATUS_PENDING,
    SYNC_STATUS_IN_PROGRESS,
    SYNC_STATUS_SUCCEEDED,
    SYNC_STATUS_FAILED,
    SYNC_STATUS_UNKNOWN_OUTCOME,
    SYNC_STATUS_EXPORTED,
    SYNC_STATUS_RETRY_SCHEDULED
)
from services.external_gateway.rest_api_connector import RestApiConnector
from services.external_gateway.webhook_connector import WebhookConnector
from services.external_gateway.file_export_connector import FileExportConnector


class ConcurrencyConflictError(Exception):
    """Lỗi khi có tiến trình đồng bộ khác đang chạy cùng một IdempotencyKey"""
    pass


class SyncPrerequisiteError(Exception):
    """Lỗi khi điều kiện phê duyệt hoặc trạng thái nghiệp vụ chưa thỏa mãn để đồng bộ ngoài"""
    pass


def _make_json_safe(val: Any) -> Any:
    """Chuyển đổi an toàn các kiểu dữ liệu phức tạp (datetime, date, Decimal) sang dạng JSON-safe primitive"""
    if isinstance(val, dict):
        return {k: _make_json_safe(v) for k, v in val.items()}
    elif isinstance(val, list):
        return [_make_json_safe(item) for item in val]
    elif hasattr(val, "isoformat"):
        return val.isoformat()
    elif isinstance(val, (int, float, bool, str)) or val is None:
        return val
    else:
        return str(val)


class ExternalIntegrationGateway:
    """
    ExternalIntegrationGateway — Cổng điều phối tích hợp hệ thống ngoài cho AI Agent (Giai đoạn 8).
    
    Nguyên tắc cốt lõi:
    1. Lớp kết nối độc lập: Tách biệt chi tiết giao tiếp của từng hệ thống ngoài khỏi Workflow Executor.
    2. Quản lý cấu hình & Quản trị bí mật:
       - Chỉ Quản trị viên hệ thống (Admin) mới có quyền tạo/sửa/bật/tắt Connector.
       - Connector mới tạo mặc định tắt (IsEnabled=0).
       - SecretReferenceKey chỉ tham chiếu nơi lưu bí mật (biến môi trường), không lưu plaintext trong DB.
       - Không trả về token/secret qua bất kỳ API quản trị nào.
    3. Kiểm soát an toàn SSRF:
       - Kiểm tra URL và phân giải IP trước khi gửi request.
       - Chặn cloud metadata endpoints và các địa chỉ nội bộ không được phép.
    4. Điều kiện phê duyệt & Phân quyền nghiệp vụ nghiêm ngặt:
       - Dữ liệu điểm số (Academic / SemesterGrade): BẮT BUỘC phải có ApprovalRequest ở trạng thái
         'Approved' mới được phép đồng bộ ra ngoài. Tuyệt đối không tự động đồng bộ khi chưa duyệt.
       - Dữ liệu tài vụ (Finance): Gửi connector thành công KHÔNG đồng nghĩa với việc đã đối soát.
       - Người dùng phòng ban chỉ được dùng Connector được phân công cho phòng ban mình (hoặc Admin).
    5. Chống gửi trùng lặp & Idempotency:
       - Khóa nguyên tử (Atomic Lock/Claim) qua SQL Server sp_getapplock trên ExternalSyncLogs.
       - Không gọi lại hệ thống đích nếu yêu cầu đồng bộ đã thành công trước đó (Idempotent Replay).
       - Xử lý xung đột đồng thời an toàn (Concurrency Conflict).
    6. Khôi phục sau lỗi & Retry có kiểm soát:
       - Phân biệt rõ ràng: Pending, InProgress, Succeeded, Failed, UnknownOutcome, RetryScheduled.
       - Retry sử dụng lại cùng IdempotencyKey và tôn trọng MaxRetries.
    7. Nhật ký kiểm toán đầy đủ: Ghi nhận actor, connector, kết quả và che thông tin nhạy cảm.
    """

    @classmethod
    def get_connector_instance(cls, connector_id: int, allow_local: Optional[bool] = None) -> BaseConnector:
        """
        Khởi tạo đối tượng Connector tương ứng theo ConnectorType từ cấu hình lưu trong cơ sở dữ liệu.
        """
        config = db.get_connector_config_by_id(connector_id)
        if not config:
            raise ValueError(f"Không tìm thấy cấu hình Connector với ConnectorID #{connector_id}.")

        c_type = str(config.get("ConnectorType", "")).upper()

        if c_type in ("REST_API", "REST", "API"):
            return RestApiConnector(config, allow_local=allow_local)
        elif c_type in ("WEBHOOK", "HOOK"):
            return WebhookConnector(config, allow_local=allow_local)
        elif c_type in ("FILE_EXPORT", "FILE", "CSV", "EXCEL"):
            return FileExportConnector(config, allow_local=allow_local)
        else:
            raise ValueError(f"Loại Connector '{c_type}' chưa được hệ thống hỗ trợ.")

    # ══════════════════════════════════════════════════════════════════════════
    # PHẦN 1: QUẢN LÝ CẤU HÌNH CONNECTOR (ADMIN ONLY)
    # ══════════════════════════════════════════════════════════════════════════

    @classmethod
    def list_connectors(cls, user_id: int, department_id: Optional[int] = None) -> List[Dict[str, Any]]:
        """
        Danh sách các Connector đã cấu hình.
        - Admin: Xem được tất cả connector.
        - Cán bộ phòng ban: Chỉ xem được connector thuộc phòng ban mình hoặc connector chung (DepartmentID IS NULL).
        - Bảo mật: Luôn che/loại bỏ thông tin bí mật (không trả về secret token).
        """
        is_admin = ApprovalService.is_system_admin(user_id)
        user_dept_roles = db.get_user_department_roles(user_id)
        user_dept_ids = {r["DepartmentID"] for r in user_dept_roles if r.get("IsActive")}

        effective_dept_id = department_id
        if not is_admin:
            if department_id is not None and department_id not in user_dept_ids:
                raise PermissionError("Bạn không có quyền xem cấu hình connector của phòng ban này.")
            if department_id is None and user_dept_ids:
                # Nếu không chọn cụ thể, lọc theo phòng ban của user
                connectors = []
                for d_id in user_dept_ids:
                    connectors.extend(db.list_connector_configs(department_id=d_id))
                # Thêm connectors dùng chung
                connectors.extend(db.list_connector_configs(department_id=None))
                # Loại bỏ trùng
                seen_ids = set()
                unique_conn = []
                for c in connectors:
                    if c["ConnectorID"] not in seen_ids:
                        seen_ids.add(c["ConnectorID"])
                        unique_conn.append(cls._sanitize_connector_dict(c))
                return unique_conn

        connectors = db.list_connector_configs(department_id=effective_dept_id)
        return [cls._sanitize_connector_dict(c) for c in connectors]

    @classmethod
    def get_connector(cls, connector_id: int, user_id: int) -> Dict[str, Any]:
        """Lấy chi tiết cấu hình của một Connector (đã che bí mật)"""
        c = db.get_connector_config_by_id(connector_id)
        if not c:
            raise ValueError(f"Không tìm thấy Connector với ID #{connector_id}.")

        is_admin = ApprovalService.is_system_admin(user_id)
        c_dept_id = c.get("DepartmentID")
        user_dept_roles = db.get_user_department_role_level(user_id, c_dept_id) if c_dept_id else []

        if not is_admin and c_dept_id and not user_dept_roles:
            raise PermissionError("Bạn không có quyền xem cấu hình của Connector này.")

        return cls._sanitize_connector_dict(c)

    @classmethod
    def create_connector(cls, data: Dict[str, Any], user_id: int, client_ip: Optional[str] = None) -> Dict[str, Any]:
        """
        Tạo mới cấu hình Connector (Chỉ Quản trị viên hệ thống - Admin).
        Connector mới luôn mặc định ở trạng thái TẮT (IsEnabled = 0).
        """
        if not ApprovalService.is_system_admin(user_id):
            db.log_audit_action(
                actor_id=user_id,
                action_name="UnauthorizedConnectorCreation",
                target_entity="ConnectorConfigs",
                details={"reason": "Non-admin attempted to create connector config"},
                ip_address=client_ip,
                status="Denied"
            )
            raise PermissionError("Chỉ Quản trị viên hệ thống (Admin) mới có quyền tạo mới cấu hình Connector.")

        code = str(data.get("connector_code", "")).strip()
        name = str(data.get("connector_name", "")).strip()
        c_type = str(data.get("connector_type", "REST_API")).strip().upper()
        target = str(data.get("target_system", "")).strip()
        base_url = str(data.get("base_url", "")).strip() or None
        dept_id = data.get("department_id")
        auth_type = str(data.get("auth_type", "BearerToken")).strip()
        secret_ref = str(data.get("secret_reference_key", "")).strip() or None
        headers = data.get("headers")
        timeout_sec = int(data.get("timeout_seconds", 30))
        max_retries = int(data.get("max_retries", 3))

        if not code or not name or not target:
            raise ValueError("Vui lòng cung cấp đầy đủ: connector_code, connector_name và target_system.")

        # Kiểm tra SSRF nếu có BaseURL
        if base_url:
            is_safe, reason = validate_target_url(base_url)
            if not is_safe:
                raise SSRFValidationError(f"URL đích không hợp lệ theo chính sách SSRF: {reason}")

        # Tạo mới: Mặc định tắt (IsEnabled=False) theo quy tắc bảo mật
        connector_id = db.create_connector_config(
            connector_code=code,
            connector_name=name,
            connector_type=c_type,
            target_system=target,
            department_id=dept_id,
            base_url=base_url,
            auth_type=auth_type,
            secret_reference_key=secret_ref,
            headers=headers,
            is_enabled=False,  # Bắt buộc mặc định TẮT
            timeout_seconds=timeout_sec,
            max_retries=max_retries
        )

        if not connector_id:
            raise RuntimeError("Không thể tạo cấu hình Connector vào cơ sở dữ liệu.")

        db.log_audit_action(
            actor_id=user_id,
            department_id=dept_id,
            action_name="CreateConnectorConfig",
            target_entity="ConnectorConfigs",
            target_id=str(connector_id),
            details={
                "connector_code": code,
                "connector_name": name,
                "connector_type": c_type,
                "target_system": target,
                "is_enabled": False
            },
            ip_address=client_ip,
            status="Success"
        )

        return cls.get_connector(connector_id, user_id)

    @classmethod
    def update_connector(cls, connector_id: int, data: Dict[str, Any], user_id: int, client_ip: Optional[str] = None) -> Dict[str, Any]:
        """Cập nhật cấu hình Connector (Chỉ Quản trị viên hệ thống - Admin)"""
        if not ApprovalService.is_system_admin(user_id):
            raise PermissionError("Chỉ Quản trị viên hệ thống (Admin) mới có quyền chỉnh sửa cấu hình Connector.")

        c = db.get_connector_config_by_id(connector_id)
        if not c:
            raise ValueError(f"Không tìm thấy Connector với ID #{connector_id}.")

        update_fields = {}
        if "connector_name" in data: update_fields["ConnectorName"] = str(data["connector_name"]).strip()
        if "connector_type" in data: update_fields["ConnectorType"] = str(data["connector_type"]).strip().upper()
        if "target_system" in data: update_fields["TargetSystem"] = str(data["target_system"]).strip()
        if "department_id" in data: update_fields["DepartmentID"] = data["department_id"]
        if "auth_type" in data: update_fields["AuthType"] = str(data["auth_type"]).strip()
        if "secret_reference_key" in data: update_fields["SecretReferenceKey"] = str(data["secret_reference_key"]).strip() or None
        if "headers" in data: update_fields["HeadersJSON"] = data["headers"]
        if "timeout_seconds" in data: update_fields["TimeoutSeconds"] = int(data["timeout_seconds"])
        if "max_retries" in data: update_fields["MaxRetries"] = int(data["max_retries"])

        if "base_url" in data:
            new_url = str(data["base_url"]).strip() or None
            if new_url:
                is_safe, reason = validate_target_url(new_url)
                if not is_safe:
                    raise SSRFValidationError(f"URL đích mới không hợp lệ theo chính sách SSRF: {reason}")
            update_fields["BaseURL"] = new_url

        success = db.update_connector_config(connector_id, **update_fields)
        if not success:
            raise RuntimeError(f"Không thể cập nhật cấu hình cho Connector #{connector_id}.")

        db.log_audit_action(
            actor_id=user_id,
            department_id=c.get("DepartmentID"),
            action_name="UpdateConnectorConfig",
            target_entity="ConnectorConfigs",
            target_id=str(connector_id),
            details={"updated_fields": list(update_fields.keys())},
            ip_address=client_ip,
            status="Success"
        )

        return cls.get_connector(connector_id, user_id)

    @classmethod
    def toggle_connector(cls, connector_id: int, is_enabled: bool, user_id: int, client_ip: Optional[str] = None) -> Dict[str, Any]:
        """Bật hoặc tắt trạng thái hoạt động của Connector (Admin only)"""
        if not ApprovalService.is_system_admin(user_id):
            raise PermissionError("Chỉ Quản trị viên hệ thống (Admin) mới có quyền bật/tắt hoạt động của Connector.")

        c = db.get_connector_config_by_id(connector_id)
        if not c:
            raise ValueError(f"Không tìm thấy Connector với ID #{connector_id}.")

        # Nếu bật, kiểm tra xem cấu hình cơ bản đã đủ chưa
        if is_enabled:
            c_type = c.get("ConnectorType")
            if c_type in ("REST_API", "WEBHOOK"):
                base_url = c.get("BaseURL")
                if not base_url:
                    raise ValueError("Không thể kích hoạt Connector khi chưa cấu hình BaseURL.")
                is_safe, reason = validate_target_url(base_url)
                if not is_safe:
                    raise SSRFValidationError(f"Không thể kích hoạt Connector: URL không an toàn ({reason}).")

        success = db.toggle_connector_status(connector_id, is_enabled)
        if not success:
            raise RuntimeError(f"Không thể thay đổi trạng thái kích hoạt của Connector #{connector_id}.")

        db.log_audit_action(
            actor_id=user_id,
            department_id=c.get("DepartmentID"),
            action_name="ToggleConnectorStatus",
            target_entity="ConnectorConfigs",
            target_id=str(connector_id),
            details={"is_enabled": is_enabled},
            ip_address=client_ip,
            status="Success"
        )

        return {
            "connector_id": connector_id,
            "connector_code": c.get("ConnectorCode"),
            "is_enabled": is_enabled,
            "message": f"Connector #{connector_id} đã được {'kích hoạt' if is_enabled else 'vô hiệu hóa'} thành công."
        }

    @classmethod
    def test_connector(cls, connector_id: int, user_id: int, client_ip: Optional[str] = None) -> Dict[str, Any]:
        """
        Kiểm tra kết nối thực tế tới hệ thống đích (Admin hoặc Manager phòng ban).
        Không làm thay đổi dữ liệu của hệ thống ngoài.
        """
        c = db.get_connector_config_by_id(connector_id)
        if not c:
            raise ValueError(f"Không tìm thấy Connector với ID #{connector_id}.")

        is_admin = ApprovalService.is_system_admin(user_id)
        c_dept_id = c.get("DepartmentID")
        user_roles = db.get_user_department_role_level(user_id, c_dept_id) if c_dept_id else []

        if not is_admin and ROLE_MANAGER not in user_roles:
            raise PermissionError("Chỉ Admin hoặc Quản lý (Manager) của phòng ban mới có quyền kiểm tra kết nối Connector.")

        connector = cls.get_connector_instance(connector_id)
        result = connector.test_connection()

        db.log_audit_action(
            actor_id=user_id,
            department_id=c_dept_id,
            action_name="TestConnectorConnection",
            target_entity="ConnectorConfigs",
            target_id=str(connector_id),
            details={
                "success": result.success,
                "status": result.status,
                "http_status": result.http_status,
                "execution_time_ms": result.execution_time_ms
            },
            ip_address=client_ip,
            status="Success" if result.success else "Failed"
        )

        return result.to_dict()

    # ══════════════════════════════════════════════════════════════════════════
    # PHẦN 2: THỰC THI ĐỒNG BỘ DỮ LIỆU NGHIỆP VỤ (SYNC EXECUTION)
    # ══════════════════════════════════════════════════════════════════════════

    @classmethod
    def sync_job(
        cls,
        job_id: int,
        connector_id: int,
        user_id: int,
        action_name: Optional[str] = None,
        custom_idempotency_key: Optional[str] = None,
        client_ip: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Đồng bộ dữ liệu của IngestionJob ra hệ thống bên ngoài qua Connector được chỉ định.
        
        Các bước kiểm soát nghiêm ngặt:
        1. Kiểm tra quyền truy cập Job và phân quyền phòng ban của user (Manager/Officer/Admin).
        2. Kiểm tra tính tương thích phòng ban giữa Job và Connector (chống dùng chéo).
        3. Kiểm tra Connector đang bật (IsEnabled=1).
        4. Kiểm tra điều kiện nghiệp vụ và trạng thái Job.
        5. KIỂM TRA ĐIỀU KIỆN PHÊ DUYỆT (MANDATORY APPROVAL CHECK):
           - Điểm số (Academic / SemesterGrade): Bắt buộc phải có ApprovalRequest ở trạng thái Approved.
           - Chưa duyệt: Chặn ngay lập tức, trả về thông báo lỗi nghiệp vụ rõ ràng.
        6. Tạo IdempotencyKey ổn định và xác định mã băm PayloadHash.
        7. Khóa nguyên tử (Atomic Lock/Claim) trong SQL Server bằng sp_getapplock trên ExternalSyncLogs:
           - Nếu đã thành công (Succeeded): Trả lại kết quả trước đó (Idempotent Replay), KHÔNG gọi lại hệ thống ngoài.
           - Nếu đang xử lý (InProgress): Báo xung đột đồng thời (ConcurrencyConflictError).
           - Nếu là lượt đầu: Được cấp quyền gửi (Claim).
        8. Lấy dữ liệu chuẩn hóa và chuyển đổi sang schema đích.
        9. Thực hiện gửi qua Connector.
        10. Cập nhật ExternalSyncLogs và ghi AuditLogs.
        """
        start_time = time.time()

        # ── BƯỚC 1: KIỂM TRA JOB VÀ PHÂN QUYỀN TRUY CẬP ────────────────────────
        job = db.get_ingestion_job(job_id)
        if not job:
            raise ValueError(f"Không tìm thấy phiên tiếp nhận dữ liệu với JobID #{job_id}.")

        is_admin = ApprovalService.is_system_admin(user_id)
        job_dept_id = job.get("DepartmentID")
        user_roles = db.get_user_department_role_level(user_id, job_dept_id) if job_dept_id else []

        # Người khởi tạo job, Admin, hoặc Manager/Officer phòng ban mới có quyền đồng bộ
        is_owner = (job.get("UserID") == user_id)
        has_write_role = (ROLE_MANAGER in user_roles or ROLE_OFFICER in user_roles)

        if not is_admin and not (is_owner and user_roles) and not has_write_role:
            db.log_audit_action(
                actor_id=user_id,
                department_id=job_dept_id,
                action_name="UnauthorizedSyncAttempt",
                target_entity="ExternalSyncLogs",
                details={"job_id": job_id, "connector_id": connector_id, "reason": "User lacks sync permission for this department job"},
                ip_address=client_ip,
                status="Denied"
            )
            raise PermissionError("Bạn không có quyền yêu cầu đồng bộ dữ liệu của phiên tiếp nhận này ra hệ thống ngoài.")

        # ── BƯỚC 2: KIỂM TRA CẤU HÌNH CONNECTOR ────────────────────────────────
        connector_cfg = db.get_connector_config_by_id(connector_id)
        if not connector_cfg:
            raise ValueError(f"Không tìm thấy Connector với ID #{connector_id}.")

        # Kiểm tra chống dùng chéo Connector của phòng ban khác
        conn_dept_id = connector_cfg.get("DepartmentID")
        if not is_admin and conn_dept_id is not None and job_dept_id is not None:
            if conn_dept_id != job_dept_id:
                raise PermissionError(
                    f"Không thể sử dụng Connector của phòng ban #{conn_dept_id} "
                    f"để đồng bộ dữ liệu thuộc phòng ban #{job_dept_id}."
                )

        if not connector_cfg.get("IsEnabled"):
            raise ValueError(
                f"Connector '{connector_cfg.get('ConnectorName')}' (#{connector_id}) hiện đang bị TẮT. "
                f"Vui lòng liên hệ Quản trị viên hệ thống để kích hoạt trước khi đồng bộ."
            )

        # ── BƯỚC 3: KIỂM TRA TRẠNG THÁI JOB ──────────────────────────────────
        job_status = job.get("Status")
        data_type = job.get("DetectedDataType")

        # ── BƯỚC 4: RÀNG BUỘC PHÊ DUYỆT ĐÀO TẠO & TÀI VỤ (MANDATORY) ───────────
        # Dữ liệu điểm số đào tạo: BẮT BUỘC phải được phê duyệt trước khi đồng bộ ra SIS
        if data_type == DATA_TYPE_SEMESTER_GRADE or job.get("DepartmentCode") == "DT":
            approvals = db.get_approval_requests_by_job(job_id)
            approved_req = next((a for a in approvals if a.get("Status") == STATUS_APPROVED), None)
            if not approved_req:
                raise SyncPrerequisiteError(
                    "Dữ liệu điểm số bắt buộc phải có quyết định phê duyệt chính thức (Approved) "
                    "từ Trưởng đơn vị trước khi được phép đồng bộ ra hệ thống SIS bên ngoài."
                )

        # ── BƯỚC 5: LẤY DỮ LIỆU ĐÃ CHUẨN HÓA ──────────────────────────────────
        raw_records = cls._fetch_job_normalized_records(job_id, data_type)
        if not raw_records:
            raise ValueError(f"Phiên tiếp nhận #{job_id} không có bản ghi nghiệp vụ hợp lệ nào để đồng bộ.")

        records = _make_json_safe(raw_records)
        action = action_name or f"Sync_{data_type or 'General'}_{connector_cfg.get('TargetSystem')}"

        # ── BƯỚC 6: TẠO IDEMPOTENCY KEY VÀ PAYLOAD HASH ────────────────────────
        # Mã băm PayloadHash từ dữ liệu chuẩn hóa
        raw_json_str = json.dumps(records, ensure_ascii=False, sort_keys=True)
        payload_hash = hashlib.sha256(raw_json_str.encode('utf-8')).hexdigest()

        # IdempotencyKey ổn định
        if custom_idempotency_key:
            idempotency_key = custom_idempotency_key.strip()
        else:
            c_code = connector_cfg.get("ConnectorCode", "CONN")
            idempotency_key = f"sync_{c_code}_job{job_id}_{payload_hash[:16]}"

        # ── BƯỚC 7: KHÓA NGUYÊN TỬ (ATOMIC CLAIM / LOCK) TRÊN SQL SERVER ────────
        claim_res = db.claim_or_get_external_sync_log(
            connector_id=connector_id,
            idempotency_key=idempotency_key,
            target_system=connector_cfg.get("TargetSystem"),
            action_name=action,
            job_id=job_id,
            payload_hash=payload_hash
        )

        claim_action = claim_res.get("action")
        sync_log_id = claim_res.get("sync_log_id")

        if claim_action == "LOCK_TIMEOUT":
            raise ConcurrencyConflictError("Hệ thống đang bận xử lý một yêu cầu đồng bộ tương tự. Vui lòng thử lại sau giây lát.")

        if claim_action == "EXISTS":
            existing_log = claim_res.get("sync_log") or {}
            existing_status = existing_log.get("Status")

            # 7.1 Nếu đã thành công trước đó: Trả kết quả Replay, KHÔNG gọi lại hệ thống ngoài
            if existing_status in (SYNC_STATUS_SUCCEEDED, SYNC_STATUS_EXPORTED):
                return {
                    "sync_log_id": sync_log_id,
                    "connector_id": connector_id,
                    "target_system": connector_cfg.get("TargetSystem"),
                    "job_id": job_id,
                    "idempotency_key": idempotency_key,
                    "status": existing_status,
                    "http_status": existing_log.get("HTTPStatus"),
                    "is_idempotent_replay": True,
                    "message": (
                        f"Yêu cầu đồng bộ với IdempotencyKey '{idempotency_key}' đã được hoàn tất thành công trước đó. "
                        f"Hệ thống trả về kết quả đã ghi nhận và không gửi lại request trùng lặp ra ngoài."
                    ),
                    "synced_at": str(existing_log.get("SyncedAt")),
                    "retry_count": existing_log.get("RetryCount", 0)
                }

            # 7.2 Nếu đang xử lý dở: Tránh race condition
            if existing_status == SYNC_STATUS_IN_PROGRESS:
                raise ConcurrencyConflictError(
                    f"Yêu cầu đồng bộ #{sync_log_id} (Key: {idempotency_key}) đang được xử lý bởi một tiến trình khác."
                )

            # 7.3 Nếu đã thất bại trước đó: Cập nhật lại sang InProgress để gửi lại
            db.update_external_sync_log(sync_log_id, status=SYNC_STATUS_IN_PROGRESS)

        # ── BƯỚC 8: THỰC THI GỬI DỮ LIỆU QUA CONNECTOR ─────────────────────────
        try:
            connector = cls.get_connector_instance(connector_id)

            sync_payload = {
                "job_id": job_id,
                "department_code": job.get("DepartmentCode"),
                "data_type": data_type,
                "action_name": action,
                "record_count": len(records),
                "records": records
            }

            # Đẩy dữ liệu ra ngoài
            conn_result = connector.push_records(sync_payload, idempotency_key=idempotency_key)

            # ── BƯỚC 9: CẬP NHẬT KẾT QUẢ VÀO EXTERNALSYNCLOGS ──────────────────────
            db.update_external_sync_log(
                sync_log_id=sync_log_id,
                status=conn_result.status,
                http_status=conn_result.http_status,
                error_message=conn_result.normalized_error,
                execution_time_ms=conn_result.execution_time_ms
            )
        except Exception as exc:
            db.update_external_sync_log(
                sync_log_id=sync_log_id,
                status=SYNC_STATUS_FAILED,
                error_message=sanitize_sensitive_data(f"Lỗi ngoại lệ khi thực thi đồng bộ: {str(exc)}"),
                execution_time_ms=int((time.time() - start_time) * 1000)
            )
            raise

        # ── BƯỚC 10: GHI NHẬT KÝ KIỂM TOÁN AUDITLOGS ────────────────────────────
        db.log_audit_action(
            actor_id=user_id,
            department_id=job_dept_id,
            action_name="ExternalDataSync",
            target_entity="ExternalSyncLogs",
            target_id=str(sync_log_id),
            details={
                "job_id": job_id,
                "connector_id": connector_id,
                "target_system": connector_cfg.get("TargetSystem"),
                "connector_type": connector_cfg.get("ConnectorType"),
                "status": conn_result.status,
                "http_status": conn_result.http_status,
                "record_count": len(records),
                "idempotency_key": idempotency_key,
                "execution_time_ms": conn_result.execution_time_ms
            },
            ip_address=client_ip,
            status="Success" if conn_result.success else "Failed"
        )

        return {
            "sync_log_id": sync_log_id,
            "connector_id": connector_id,
            "target_system": connector_cfg.get("TargetSystem"),
            "job_id": job_id,
            "idempotency_key": idempotency_key,
            "status": conn_result.status,
            "success": conn_result.success,
            "http_status": conn_result.http_status,
            "remote_id": conn_result.remote_id,
            "record_count": len(records),
            "execution_time_ms": conn_result.execution_time_ms,
            "error_message": conn_result.normalized_error,
            "business_note": conn_result.business_note,
            "data": conn_result.data,
            "is_idempotent_replay": False
        }

    # ══════════════════════════════════════════════════════════════════════════
    # PHẦN 3: RETRY VÀ TRUY VẤN NHẬT KÝ ĐỒNG BỘ
    # ══════════════════════════════════════════════════════════════════════════

    @classmethod
    def retry_sync(cls, sync_log_id: int, user_id: int, client_ip: Optional[str] = None) -> Dict[str, Any]:
        """
        Thực hiện retry đồng bộ an toàn cho bản ghi nhật ký bị lỗi (Failed hoặc UnknownOutcome).
        Bắt buộc sử dụng lại đúng IdempotencyKey ban đầu để chống ghi trùng ở đích.
        """
        sync_log = db.get_external_sync_log_by_id(sync_log_id)
        if not sync_log:
            raise ValueError(f"Không tìm thấy bản ghi nhật ký đồng bộ #{sync_log_id}.")

        current_status = sync_log.get("Status")
        if current_status not in (SYNC_STATUS_FAILED, SYNC_STATUS_UNKNOWN_OUTCOME, SYNC_STATUS_RETRY_SCHEDULED):
            raise ValueError(
                f"Bản ghi đồng bộ #{sync_log_id} đang ở trạng thái '{current_status}'. "
                f"Chỉ cho phép thử lại các bản ghi ở trạng thái lỗi (Failed, UnknownOutcome, RetryScheduled)."
            )

        connector_id = sync_log.get("ConnectorID")
        connector_cfg = db.get_connector_config_by_id(connector_id)
        if not connector_cfg:
            raise ValueError(f"Connector #{connector_id} của bản ghi đồng bộ không còn tồn tại.")

        # Kiểm tra giới hạn số lần retry
        current_retries = int(sync_log.get("RetryCount", 0))
        max_retries = int(connector_cfg.get("MaxRetries", 3))
        if current_retries >= max_retries:
            raise ValueError(
                f"Bản ghi đồng bộ #{sync_log_id} đã đạt giới hạn thử lại tối đa ({current_retries}/{max_retries}). "
                f"Vui lòng kiểm tra lại hệ thống đích trước khi tiếp tục."
            )

        job_id = sync_log.get("JobID")
        idempotency_key = sync_log.get("IdempotencyKey")
        action = sync_log.get("ActionName")

        # Kiểm tra quyền
        job = db.get_ingestion_job(job_id) if job_id else None
        job_dept_id = job.get("DepartmentID") if job else sync_log.get("DepartmentID")
        is_admin = ApprovalService.is_system_admin(user_id)
        user_roles = db.get_user_department_role_level(user_id, job_dept_id) if job_dept_id else []

        if not is_admin and ROLE_MANAGER not in user_roles and ROLE_OFFICER not in user_roles:
            raise PermissionError("Bạn không có quyền yêu cầu thử lại lượt đồng bộ này.")

        data_type = job.get("DetectedDataType") if job else None
        raw_records = cls._fetch_job_normalized_records(job_id, data_type) if job_id else []
        records = _make_json_safe(raw_records)

        sync_payload = {
            "job_id": job_id,
            "department_code": job.get("DepartmentCode") if job else None,
            "data_type": data_type,
            "action_name": action,
            "record_count": len(records),
            "records": records
        }

        # Cập nhật RetryCount
        new_retries = current_retries + 1
        db.update_external_sync_log(sync_log_id, status=SYNC_STATUS_IN_PROGRESS, retry_count=new_retries)

        try:
            connector = cls.get_connector_instance(connector_id)
            conn_result = connector.push_records(sync_payload, idempotency_key=idempotency_key)

            db.update_external_sync_log(
                sync_log_id=sync_log_id,
                status=conn_result.status,
                http_status=conn_result.http_status,
                error_message=conn_result.normalized_error,
                execution_time_ms=conn_result.execution_time_ms,
                retry_count=new_retries
            )
        except Exception as exc:
            db.update_external_sync_log(
                sync_log_id=sync_log_id,
                status=SYNC_STATUS_FAILED,
                error_message=sanitize_sensitive_data(f"Lỗi ngoại lệ khi retry đồng bộ: {str(exc)}"),
                retry_count=new_retries
            )
            raise

        db.log_audit_action(
            actor_id=user_id,
            department_id=job_dept_id,
            action_name="RetryExternalSync",
            target_entity="ExternalSyncLogs",
            target_id=str(sync_log_id),
            details={
                "retry_count": new_retries,
                "status": conn_result.status,
                "http_status": conn_result.http_status,
                "idempotency_key": idempotency_key
            },
            ip_address=client_ip,
            status="Success" if conn_result.success else "Failed"
        )

        return {
            "sync_log_id": sync_log_id,
            "connector_id": connector_id,
            "status": conn_result.status,
            "success": conn_result.success,
            "http_status": conn_result.http_status,
            "retry_count": new_retries,
            "execution_time_ms": conn_result.execution_time_ms,
            "error_message": conn_result.normalized_error,
            "business_note": conn_result.business_note
        }

    @classmethod
    def list_sync_logs(
        cls,
        user_id: int,
        department_id: Optional[int] = None,
        job_id: Optional[int] = None,
        connector_id: Optional[int] = None,
        status: Optional[str] = None,
        page: int = 1,
        limit: int = 20
    ) -> Dict[str, Any]:
        """Danh sách nhật ký đồng bộ ngoài có phân trang và phân quyền nghiêm ngặt"""
        is_admin = ApprovalService.is_system_admin(user_id)
        user_dept_roles = db.get_user_department_roles(user_id)
        user_dept_ids = {r["DepartmentID"] for r in user_dept_roles if r.get("IsActive")}

        if not is_admin:
            if department_id is not None and department_id not in user_dept_ids:
                raise PermissionError("Bạn không có quyền xem nhật ký đồng bộ của phòng ban này.")
            if department_id is None and len(user_dept_ids) == 1:
                department_id = list(user_dept_ids)[0]

        offset = max(0, (page - 1) * limit)
        data = db.get_external_sync_logs(
            department_id=department_id,
            job_id=job_id,
            connector_id=connector_id,
            status=status,
            limit=limit,
            offset=offset
        )

        total = data["total"]
        total_pages = (total + limit - 1) // limit if total > 0 else 1

        # Che các trường nhạy cảm trong log error
        safe_items = []
        for item in data["items"]:
            it = dict(item)
            if it.get("ErrorMessage"):
                it["ErrorMessage"] = sanitize_sensitive_data(it["ErrorMessage"])
            safe_items.append(it)

        return {
            "total": total,
            "page": page,
            "limit": limit,
            "total_pages": total_pages,
            "items": safe_items
        }

    @classmethod
    def get_sync_log_detail(cls, sync_log_id: int, user_id: int) -> Dict[str, Any]:
        """Chi tiết một bản ghi ExternalSyncLogs"""
        log = db.get_external_sync_log_by_id(sync_log_id)
        if not log:
            raise ValueError(f"Không tìm thấy bản ghi nhật ký đồng bộ #{sync_log_id}.")

        is_admin = ApprovalService.is_system_admin(user_id)
        log_dept_id = log.get("DepartmentID")
        user_roles = db.get_user_department_role_level(user_id, log_dept_id) if log_dept_id else []

        if not is_admin and log_dept_id and not user_roles:
            raise PermissionError("Bạn không có quyền truy cập bản ghi nhật ký đồng bộ này.")

        it = dict(log)
        if it.get("ErrorMessage"):
            it["ErrorMessage"] = sanitize_sensitive_data(it["ErrorMessage"])
        return it

    # ══════════════════════════════════════════════════════════════════════════
    # PHẦN 4: HỖ TRỢ NỘI BỘ (INTERNAL HELPERS)
    # ══════════════════════════════════════════════════════════════════════════

    @classmethod
    def _fetch_job_normalized_records(cls, job_id: int, data_type: Optional[str]) -> List[Dict[str, Any]]:
        """Truy vấn các bản ghi nghiệp vụ đã được chuẩn hóa và ghi thành công của Job"""
        if data_type == DATA_TYPE_ADMISSIONS_LEAD:
            return db.get_admissions_leads_by_job(job_id)
        elif data_type == DATA_TYPE_TUITION_PAYMENT:
            return db.get_finance_transactions_by_job(job_id)
        elif data_type == DATA_TYPE_SEMESTER_GRADE:
            return db.get_grade_proposals_by_job(job_id)
        elif data_type == DATA_TYPE_STUDENT_AFFAIRS:
            return db.get_student_affairs_records_by_job(job_id)
        else:
            # Thử tìm theo thứ tự các bảng
            for fetcher in (
                db.get_admissions_leads_by_job,
                db.get_finance_transactions_by_job,
                db.get_grade_proposals_by_job,
                db.get_student_affairs_records_by_job
            ):
                records = fetcher(job_id)
                if records:
                    return records
            return []

    @classmethod
    def _sanitize_connector_dict(cls, c: Dict[str, Any]) -> Dict[str, Any]:
        """Che giấu thông tin bí mật trong phản hồi thông tin connector"""
        res = dict(c)
        secret_key = res.get("SecretReferenceKey")
        # Không trả về giá trị secret, chỉ báo cho biết đã cấu hình secret tham chiếu hay chưa
        res["has_secret_configured"] = bool(secret_key and os.getenv(secret_key))
        
        # Cung cấp cả snake_case cho REST API response thống nhất
        if "ConnectorID" in res and "connector_id" not in res:
            res["connector_id"] = res["ConnectorID"]
        if "ConnectorCode" in res and "connector_code" not in res:
            res["connector_code"] = res["ConnectorCode"]
        if "ConnectorName" in res and "connector_name" not in res:
            res["connector_name"] = res["ConnectorName"]
        if "ConnectorType" in res and "connector_type" not in res:
            res["connector_type"] = res["ConnectorType"]
        if "TargetSystem" in res and "target_system" not in res:
            res["target_system"] = res["TargetSystem"]
        if "DepartmentID" in res and "department_id" not in res:
            res["department_id"] = res["DepartmentID"]
        if "BaseURL" in res and "base_url" not in res:
            res["base_url"] = res["BaseURL"]
        if "AuthType" in res and "auth_type" not in res:
            res["auth_type"] = res["AuthType"]
        if "IsEnabled" in res and "is_enabled" not in res:
            res["is_enabled"] = bool(res["IsEnabled"])
        if "TimeoutSeconds" in res and "timeout_seconds" not in res:
            res["timeout_seconds"] = res["TimeoutSeconds"]
        if "MaxRetries" in res and "max_retries" not in res:
            res["max_retries"] = res["MaxRetries"]

        # Lọc HeadersJSON nếu có chứa token
        if res.get("HeadersJSON") and isinstance(res["HeadersJSON"], dict):
            res["HeadersJSON"] = sanitize_sensitive_data(res["HeadersJSON"])
        return res
