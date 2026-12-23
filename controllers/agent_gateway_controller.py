import os
import json
from typing import Optional, Dict, Any, List
from flask import Blueprint, request, jsonify, session

import database as db
from services.approval_service import ApprovalService
from services.external_gateway.base_connector import (
    SSRFValidationError,
    ConnectorConfigurationError,
    sanitize_sensitive_data
)
from services.external_gateway.external_integration_gateway import (
    ExternalIntegrationGateway,
    ConcurrencyConflictError,
    SyncPrerequisiteError
)

agent_gateway_bp = Blueprint('agent_gateway', __name__)


def _get_current_user_id() -> Optional[int]:
    """Lấy UserID từ session đăng nhập hiện tại (chỉ fallback khi bật DEV_AUTH_BYPASS=true)."""
    uid = session.get('user_id')
    if uid:
        return uid
    if os.getenv("DEV_AUTH_BYPASS", "").lower() == "true":
        return 1
    return None


def _get_client_ip() -> str:
    """Lấy địa chỉ IP của client gọi API"""
    return request.headers.get('X-Forwarded-For', request.remote_addr or '127.0.0.1')


# ══════════════════════════════════════════════════════════════════════════════
# PHẦN 1: API QUẢN LÝ VÀ CẤU HÌNH CONNECTOR (ADMIN ONLY)
# ══════════════════════════════════════════════════════════════════════════════

@agent_gateway_bp.route('/connectors', methods=['GET'])
def list_connectors():
    """
    API 1 — Danh sách Connector configs có phân quyền phòng ban.
    GET /api/v1/agent/connectors?department_id=1
    """
    try:
        user_id = _get_current_user_id()
        if not user_id:
            return jsonify({"status": "error", "message": "Vui lòng đăng nhập để truy cập."}), 401

        dept_id = request.args.get('department_id', type=int)
        connectors = ExternalIntegrationGateway.list_connectors(user_id=user_id, department_id=dept_id)

        return jsonify({
            "status": "success",
            "data": {
                "connectors": connectors,
                "count": len(connectors)
            }
        }), 200

    except PermissionError as pe:
        return jsonify({"status": "error", "message": str(pe)}), 403
    except Exception as e:
        print(f"[List Connectors Error] {e}")
        return jsonify({"status": "error", "message": "Lỗi khi lấy danh sách cấu hình Connector."}), 500


@agent_gateway_bp.route('/connectors', methods=['POST'])
def create_connector():
    """
    API 2 — Tạo mới cấu hình Connector (Chỉ Quản trị viên hệ thống - Admin).
    POST /api/v1/agent/connectors
    Body:
    {
        "connector_code": "SIS_REST_CONNECTOR",
        "connector_name": "Cổng kết nối SIS Đào tạo",
        "connector_type": "REST_API",
        "target_system": "SIS_AcademicSystem",
        "department_id": 3,
        "base_url": "https://api.sis.edu.vn/v1/grades",
        "auth_type": "BearerToken",
        "secret_reference_key": "SIS_API_TOKEN_KEY",
        "timeout_seconds": 30,
        "max_retries": 3
    }
    """
    try:
        user_id = _get_current_user_id()
        if not user_id:
            return jsonify({"status": "error", "message": "Vui lòng đăng nhập."}), 401

        data = request.get_json(silent=True) or {}
        connector = ExternalIntegrationGateway.create_connector(
            data=data,
            user_id=user_id,
            client_ip=_get_client_ip()
        )

        return jsonify({
            "status": "success",
            "message": "Đã tạo cấu hình Connector mới thành công (mặc định ở trạng thái Tắt).",
            "data": connector
        }), 201

    except PermissionError as pe:
        return jsonify({"status": "error", "message": str(pe)}), 403
    except SSRFValidationError as sve:
        return jsonify({"status": "error", "code": "SSRF_VIOLATION", "message": str(sve)}), 400
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 400
    except Exception as e:
        print(f"[Create Connector Error] {e}")
        return jsonify({"status": "error", "message": f"Lỗi hệ thống khi tạo Connector: {str(e)}"}), 500


@agent_gateway_bp.route('/connectors/<int:connector_id>', methods=['GET'])
def get_connector_detail(connector_id):
    """
    API 3 — Chi tiết một cấu hình Connector.
    GET /api/v1/agent/connectors/<connector_id>
    """
    try:
        user_id = _get_current_user_id()
        if not user_id:
            return jsonify({"status": "error", "message": "Vui lòng đăng nhập."}), 401

        detail = ExternalIntegrationGateway.get_connector(connector_id=connector_id, user_id=user_id)
        return jsonify({"status": "success", "data": detail}), 200

    except PermissionError as pe:
        return jsonify({"status": "error", "message": str(pe)}), 403
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 404
    except Exception as e:
        print(f"[Get Connector Detail Error] {e}")
        return jsonify({"status": "error", "message": "Lỗi khi tra cứu cấu hình Connector."}), 500


@agent_gateway_bp.route('/connectors/<int:connector_id>', methods=['PUT', 'PATCH'])
def update_connector(connector_id):
    """
    API 4 — Cập nhật cấu hình Connector (Admin only).
    PUT /api/v1/agent/connectors/<connector_id>
    """
    try:
        user_id = _get_current_user_id()
        if not user_id:
            return jsonify({"status": "error", "message": "Vui lòng đăng nhập."}), 401

        data = request.get_json(silent=True) or {}
        updated = ExternalIntegrationGateway.update_connector(
            connector_id=connector_id,
            data=data,
            user_id=user_id,
            client_ip=_get_client_ip()
        )

        return jsonify({
            "status": "success",
            "message": f"Đã cập nhật cấu hình Connector #{connector_id} thành công.",
            "data": updated
        }), 200

    except PermissionError as pe:
        return jsonify({"status": "error", "message": str(pe)}), 403
    except SSRFValidationError as sve:
        return jsonify({"status": "error", "code": "SSRF_VIOLATION", "message": str(sve)}), 400
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 404
    except Exception as e:
        print(f"[Update Connector Error] {e}")
        return jsonify({"status": "error", "message": "Lỗi khi cập nhật cấu hình Connector."}), 500


@agent_gateway_bp.route('/connectors/<int:connector_id>/test', methods=['POST'])
@agent_gateway_bp.route('/connectors/test/<int:connector_id>', methods=['POST'])
@agent_gateway_bp.route('/connectors/test/<int:connector_id>/test', methods=['POST'])
def test_connector_connection(connector_id):
    """
    API 5 — Kiểm tra kết nối tới hệ thống đích (Admin hoặc Manager).
    POST /api/v1/agent/connectors/<connector_id>/test
    """
    try:
        user_id = _get_current_user_id()
        if not user_id:
            return jsonify({"status": "error", "message": "Vui lòng đăng nhập."}), 401

        result = ExternalIntegrationGateway.test_connector(
            connector_id=connector_id,
            user_id=user_id,
            client_ip=_get_client_ip()
        )

        return jsonify({
            "status": "success",
            "message": "Đã thực hiện kiểm tra kết nối tới hệ thống đích.",
            "data": result
        }), 200

    except PermissionError as pe:
        return jsonify({"status": "error", "message": str(pe)}), 403
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 404
    except Exception as e:
        print(f"[Test Connector Connection Error] {e}")
        return jsonify({"status": "error", "message": f"Lỗi trong quá trình kiểm tra kết nối: {str(e)}"}), 500


@agent_gateway_bp.route('/connectors/<int:connector_id>/toggle', methods=['POST'])
@agent_gateway_bp.route('/connectors/toggle/<int:connector_id>', methods=['POST'])
@agent_gateway_bp.route('/connectors/toggle/<int:connector_id>/toggle', methods=['POST'])
def toggle_connector_status(connector_id):
    """
    API 6 — Bật hoặc tắt trạng thái hoạt động của Connector (Admin only).
    POST /api/v1/agent/connectors/<connector_id>/toggle
    Body: {"is_enabled": true}
    """
    try:
        user_id = _get_current_user_id()
        if not user_id:
            return jsonify({"status": "error", "message": "Vui lòng đăng nhập."}), 401

        data = request.get_json(silent=True) or {}
        is_enabled = bool(data.get("is_enabled", False))

        result = ExternalIntegrationGateway.toggle_connector(
            connector_id=connector_id,
            is_enabled=is_enabled,
            user_id=user_id,
            client_ip=_get_client_ip()
        )

        return jsonify({
            "status": "success",
            "data": result
        }), 200

    except PermissionError as pe:
        return jsonify({"status": "error", "message": str(pe)}), 403
    except SSRFValidationError as sve:
        return jsonify({"status": "error", "code": "SSRF_VIOLATION", "message": str(sve)}), 400
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 400
    except Exception as e:
        print(f"[Toggle Connector Error] {e}")
        return jsonify({"status": "error", "message": "Lỗi khi thay đổi trạng thái kích hoạt của Connector."}), 500


# ══════════════════════════════════════════════════════════════════════════════
# PHẦN 2: API ĐỒNG BỘ DỮ LIỆU CỦA JOB RA HỆ THỐNG NGOÀI (JOB SYNC)
# ══════════════════════════════════════════════════════════════════════════════

@agent_gateway_bp.route('/jobs/<int:job_id>/sync', methods=['POST'])
def sync_job_to_external(job_id):
    """
    API 7 — Đồng bộ dữ liệu của IngestionJob ra hệ thống bên ngoài.
    POST /api/v1/agent/jobs/<job_id>/sync
    Body:
    {
        "connector_id": 1,
        "action_name": "SyncGradeProposals",
        "custom_idempotency_key": "optional_custom_key"
    }
    """
    try:
        user_id = _get_current_user_id()
        if not user_id:
            return jsonify({"status": "error", "message": "Vui lòng đăng nhập."}), 401

        data = request.get_json(silent=True) or {}
        connector_id = data.get("connector_id")
        if not connector_id:
            return jsonify({"status": "error", "message": "Vui lòng chỉ định 'connector_id' để đồng bộ."}), 400

        action_name = data.get("action_name")
        custom_key = data.get("custom_idempotency_key")

        result = ExternalIntegrationGateway.sync_job(
            job_id=job_id,
            connector_id=int(connector_id),
            user_id=user_id,
            action_name=action_name,
            custom_idempotency_key=custom_key,
            client_ip=_get_client_ip()
        )

        return jsonify({
            "status": "success",
            "message": "Đã thực hiện phiên đồng bộ ra hệ thống ngoài.",
            "data": result
        }), 200

    except PermissionError as pe:
        return jsonify({"status": "error", "message": str(pe)}), 403
    except SyncPrerequisiteError as spe:
        return jsonify({
            "status": "error",
            "code": "PREREQUISITE_NOT_MET",
            "message": str(spe)
        }), 422
    except ConcurrencyConflictError as cce:
        return jsonify({
            "status": "error",
            "code": "CONCURRENCY_CONFLICT",
            "message": str(cce)
        }), 409
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 400
    except Exception as e:
        print(f"[Sync Job Error] {e}")
        return jsonify({"status": "error", "message": f"Lỗi trong quá trình đồng bộ: {str(e)}"}), 500


# ══════════════════════════════════════════════════════════════════════════════
# PHẦN 3: API TRUY XUẤT NHẬT KÝ ĐỒNG BỘ VÀ RETRY (SYNC LOGS)
# ══════════════════════════════════════════════════════════════════════════════

@agent_gateway_bp.route('/sync-logs', methods=['GET'])
def list_sync_logs():
    """
    API 8 — Danh sách nhật ký đồng bộ có phân trang và phân quyền phòng ban.
    GET /api/v1/agent/sync-logs?page=1&limit=20&status=Succeeded&department_id=1
    """
    try:
        user_id = _get_current_user_id()
        if not user_id:
            return jsonify({"status": "error", "message": "Vui lòng đăng nhập."}), 401

        page = max(1, request.args.get('page', 1, type=int))
        limit = max(1, min(100, request.args.get('limit', 20, type=int)))
        dept_id = request.args.get('department_id', type=int)
        job_id = request.args.get('job_id', type=int)
        connector_id = request.args.get('connector_id', type=int)
        status = request.args.get('status')

        result = ExternalIntegrationGateway.list_sync_logs(
            user_id=user_id,
            department_id=dept_id,
            job_id=job_id,
            connector_id=connector_id,
            status=status,
            page=page,
            limit=limit
        )

        return jsonify({
            "status": "success",
            "data": result
        }), 200

    except PermissionError as pe:
        return jsonify({"status": "error", "message": str(pe)}), 403
    except Exception as e:
        print(f"[List Sync Logs Error] {e}")
        return jsonify({"status": "error", "message": "Lỗi khi lấy danh sách nhật ký đồng bộ ngoài."}), 500


@agent_gateway_bp.route('/sync-logs/<int:sync_id>', methods=['GET'])
def get_sync_log_detail(sync_id):
    """
    API 9 — Chi tiết một bản ghi nhật ký đồng bộ.
    GET /api/v1/agent/sync-logs/<sync_id>
    """
    try:
        user_id = _get_current_user_id()
        if not user_id:
            return jsonify({"status": "error", "message": "Vui lòng đăng nhập."}), 401

        detail = ExternalIntegrationGateway.get_sync_log_detail(sync_log_id=sync_id, user_id=user_id)
        return jsonify({"status": "success", "data": detail}), 200

    except PermissionError as pe:
        return jsonify({"status": "error", "message": str(pe)}), 403
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 404
    except Exception as e:
        print(f"[Get Sync Log Detail Error] {e}")
        return jsonify({"status": "error", "message": "Lỗi khi tra cứu nhật ký đồng bộ."}), 500


@agent_gateway_bp.route('/sync-logs/<int:sync_id>/retry', methods=['POST'])
@agent_gateway_bp.route('/sync-logs/retry/<int:sync_id>', methods=['POST'])
@agent_gateway_bp.route('/sync-logs/retry/<int:sync_id>/retry', methods=['POST'])
def retry_sync_log(sync_id):
    """
    API 10 — Thử lại lượt đồng bộ bị lỗi (Failed hoặc UnknownOutcome).
    POST /api/v1/agent/sync-logs/<sync_id>/retry
    """
    try:
        user_id = _get_current_user_id()
        if not user_id:
            return jsonify({"status": "error", "message": "Vui lòng đăng nhập."}), 401

        result = ExternalIntegrationGateway.retry_sync(
            sync_log_id=sync_id,
            user_id=user_id,
            client_ip=_get_client_ip()
        )

        return jsonify({
            "status": "success",
            "message": "Đã thực hiện thử lại (retry) lượt đồng bộ.",
            "data": result
        }), 200

    except PermissionError as pe:
        return jsonify({"status": "error", "message": str(pe)}), 403
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 400
    except Exception as e:
        print(f"[Retry Sync Log Error] {e}")
        return jsonify({"status": "error", "message": f"Lỗi khi thử lại đồng bộ: {str(e)}"}), 500
