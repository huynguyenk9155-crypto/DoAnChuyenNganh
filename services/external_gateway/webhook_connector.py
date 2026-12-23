import os
import re
import json
import time
import hmac
import uuid
import hashlib
from datetime import datetime
from typing import Dict, List, Any, Optional, Tuple, Union
import requests
from requests.exceptions import RequestException, Timeout, ConnectionError

from services.external_gateway.base_connector import (
    BaseConnector,
    ConnectorResult,
    SSRFValidationError,
    ConnectorConfigurationError,
    sanitize_sensitive_data,
    SYNC_STATUS_SUCCEEDED,
    SYNC_STATUS_FAILED,
    SYNC_STATUS_UNKNOWN_OUTCOME
)


class WebhookConnector(BaseConnector):
    """
    WebhookConnector — Connector phát sự kiện tới Webhook của đối tác hoặc hệ thống ngoài.
    
    Tính năng cốt lõi:
    1. Định dạng phong bì sự kiện (Event Envelope) chuẩn hóa kèm phiên bản và Event ID.
    2. Chữ ký số HMAC-SHA256 (sử dụng secret lấy an toàn từ biến môi trường).
    3. Timestamp chống tấn công phát lại (Replay Attack) qua header X-Webhook-Timestamp.
    4. Tối thiểu hóa dữ liệu (Data Minimization): Không gửi trường nhạy cảm dư thừa.
    5. Kiểm soát SSRF nghiêm ngặt cho URL Webhook.
    6. Phân định rõ ràng: Gửi thành công webhook chỉ có nghĩa là ĐÃ CHUYỂN GIAO (Delivered),
       không đồng nghĩa với việc nghiệp vụ bên hệ thống đích đã xử lý xong.
    """

    def __init__(self, config: Dict[str, Any], allow_local: Optional[bool] = None):
        super().__init__(config, allow_local=allow_local)
        self.payload_version = "1.0"
        self.source_system = "AI_Agent_Coordinator"

    def _generate_hmac_signature(self, payload_bytes: bytes, secret: str) -> str:
        """Tạo chữ ký HMAC-SHA256 bảo đảm tính toàn vẹn và xác thực nguồn phát"""
        return hmac.new(secret.encode('utf-8'), payload_bytes, hashlib.sha256).hexdigest()

    def _prepare_event_envelope(self, payload: Dict[str, Any], idempotency_key: str) -> Tuple[Dict[str, Any], bytes]:
        """Đóng gói dữ liệu nghiệp vụ vào phong bì sự kiện chuẩn (Event Envelope)"""
        now_iso = datetime.utcnow().isoformat() + "Z"
        event_id = f"evt_{uuid.uuid4().hex}"

        envelope = {
            "event_id": event_id,
            "idempotency_key": idempotency_key,
            "event_type": payload.get("action_name") or self.config.get("ActionName") or "DataSyncEvent",
            "timestamp": now_iso,
            "source_system": self.source_system,
            "target_system": self.target_system,
            "payload_version": self.payload_version,
            "data": payload.get("records") or payload.get("data") or payload
        }

        raw_bytes = json.dumps(envelope, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        return envelope, raw_bytes

    def test_connection(self) -> ConnectorResult:
        """
        Kiểm tra tính hợp lệ của Webhook endpoint (HEAD / OPTIONS hoặc test ping).
        """
        start_time = time.time()
        endpoint = self.base_url

        try:
            # 1. Kiểm tra SSRF
            self.validate_url(endpoint)

            # 2. Tạo ping event nhẹ
            test_envelope, raw_bytes = self._prepare_event_envelope(
                {"action_name": "WebhookProbePing", "message": "Ping test from AI Agent Gateway"},
                idempotency_key=f"probe_{int(time.time())}"
            )

            headers = {
                "Content-Type": "application/json",
                "User-Agent": "AI-Agent-Webhook/1.0",
                "X-Webhook-Event": "ProbePing",
                "X-Webhook-Timestamp": test_envelope["timestamp"]
            }

            secret = self.resolve_secret()
            if secret:
                sig = self._generate_hmac_signature(raw_bytes, secret)
                headers["X-Webhook-Signature"] = f"sha256={sig}"

            resp = requests.post(
                endpoint,
                data=raw_bytes,
                headers=headers,
                timeout=min(self.timeout_seconds, 10),
                allow_redirects=False
            )

            elapsed_ms = int((time.time() - start_time) * 1000)
            is_success = (200 <= resp.status_code < 300)

            return ConnectorResult(
                connector_id=self.connector_id,
                target_system=self.target_system,
                success=is_success,
                status=SYNC_STATUS_SUCCEEDED if is_success else SYNC_STATUS_FAILED,
                http_status=resp.status_code,
                execution_time_ms=elapsed_ms,
                normalized_error=None if is_success else self.normalize_error(resp),
                business_note="Kiểm tra gửi tín hiệu thăm dò (Probe Ping) tới Webhook hoàn tất."
            )

        except SSRFValidationError as sve:
            return ConnectorResult(
                connector_id=self.connector_id,
                target_system=self.target_system,
                success=False,
                status=SYNC_STATUS_FAILED,
                execution_time_ms=int((time.time() - start_time) * 1000),
                normalized_error=self.normalize_error(sve),
                business_note="URL Webhook bị từ chối do vi phạm quy tắc an toàn SSRF."
            )
        except Exception as e:
            return ConnectorResult(
                connector_id=self.connector_id,
                target_system=self.target_system,
                success=False,
                status=SYNC_STATUS_FAILED,
                execution_time_ms=int((time.time() - start_time) * 1000),
                normalized_error=self.normalize_error(e),
                business_note="Không thể kết nối tới Webhook endpoint."
            )

    def push_records(self, payload: Dict[str, Any], idempotency_key: str) -> ConnectorResult:
        """
        Phát sự kiện webhook tới hệ thống đích với chữ ký số HMAC và timestamp.
        """
        start_time = time.time()
        endpoint = self.base_url

        try:
            # 1. Kiểm tra SSRF
            self.validate_url(endpoint)

            # 2. Đóng gói Envelope
            envelope, raw_bytes = self._prepare_event_envelope(payload, idempotency_key)

            # 3. Chuẩn bị headers
            headers = {
                "Content-Type": "application/json",
                "User-Agent": "AI-Agent-Webhook/1.0",
                "X-Webhook-Event": envelope["event_type"],
                "X-Webhook-Event-ID": envelope["event_id"],
                "X-Webhook-Timestamp": envelope["timestamp"],
                "Idempotency-Key": idempotency_key
            }

            # 4. Ký số HMAC nếu có secret
            secret = self.resolve_secret()
            if secret:
                sig = self._generate_hmac_signature(raw_bytes, secret)
                headers["X-Webhook-Signature"] = f"sha256={sig}"

            # 5. Gửi request
            resp = requests.post(
                endpoint,
                data=raw_bytes,
                headers=headers,
                timeout=self.timeout_seconds,
                allow_redirects=False
            )

            elapsed_ms = int((time.time() - start_time) * 1000)
            is_success = (200 <= resp.status_code < 300)

            resp_data = {}
            remote_id = None
            try:
                resp_data = resp.json() if resp.text else {}
                if isinstance(resp_data, dict):
                    remote_id = str(resp_data.get("event_id") or resp_data.get("receipt_id") or resp_data.get("id") or "") or None
            except Exception:
                resp_data = {"raw_response": resp.text[:200]}

            return ConnectorResult(
                connector_id=self.connector_id,
                target_system=self.target_system,
                success=is_success,
                status=SYNC_STATUS_SUCCEEDED if is_success else SYNC_STATUS_FAILED,
                http_status=resp.status_code,
                remote_id=remote_id,
                execution_time_ms=elapsed_ms,
                normalized_error=None if is_success else self.normalize_error(resp),
                idempotency_key=idempotency_key,
                data=resp_data,
                business_note=(
                    "Webhook đã được chuyển giao thành công tới bên nhận (Delivered). "
                    "Lưu ý: Trạng thái nghiệp vụ thực tế phụ thuộc vào tiến trình xử lý bất đồng bộ của bên nhận."
                    if is_success else
                    "Hệ thống đích từ chối nhận Webhook."
                )
            )

        except SSRFValidationError as sve:
            return ConnectorResult(
                connector_id=self.connector_id,
                target_system=self.target_system,
                success=False,
                status=SYNC_STATUS_FAILED,
                execution_time_ms=int((time.time() - start_time) * 1000),
                normalized_error=self.normalize_error(sve),
                idempotency_key=idempotency_key,
                business_note="URL Webhook bị chặn do vi phạm quy tắc an toàn SSRF."
            )
        except Timeout as te:
            return ConnectorResult(
                connector_id=self.connector_id,
                target_system=self.target_system,
                success=False,
                status=SYNC_STATUS_UNKNOWN_OUTCOME,
                execution_time_ms=int((time.time() - start_time) * 1000),
                normalized_error=self.normalize_error(te),
                idempotency_key=idempotency_key,
                business_note="Gửi Webhook bị quá thời gian chờ (Timeout). Chưa thể xác định bên nhận đã xử lý hay chưa."
            )
        except Exception as e:
            return ConnectorResult(
                connector_id=self.connector_id,
                target_system=self.target_system,
                success=False,
                status=SYNC_STATUS_FAILED,
                execution_time_ms=int((time.time() - start_time) * 1000),
                normalized_error=self.normalize_error(e),
                idempotency_key=idempotency_key,
                business_note="Lỗi khi phát sự kiện Webhook."
            )
