import re
import os
import json
import time
import base64
import email.utils
from typing import Dict, List, Any, Optional, Tuple, Union
import requests
from requests.exceptions import RequestException, Timeout, ConnectionError, ReadTimeout, ConnectTimeout

from services.external_gateway.base_connector import (
    BaseConnector,
    ConnectorResult,
    SSRFValidationError,
    ConnectorConfigurationError,
    sanitize_sensitive_data,
    SYNC_STATUS_SUCCEEDED,
    SYNC_STATUS_FAILED,
    SYNC_STATUS_UNKNOWN_OUTCOME,
    SYNC_STATUS_RETRY_SCHEDULED
)


class RestApiConnector(BaseConnector):
    """
    RestApiConnector — Connector gửi và nhận dữ liệu qua REST API theo HTTP/HTTPS.
    
    Tính năng cốt lõi:
    1. Kiểm soát an toàn SSRF: Xác thực URL và địa chỉ IP trước khi gửi request.
    2. Quản lý bí mật an toàn: SecretReferenceKey chỉ tham chiếu biến môi trường, không lưu plaintext.
    3. Phân biệt nhóm lỗi mạng và mã HTTP:
       - 2xx: Thành công, trích xuất mã định danh phản hồi từ hệ thống đích.
       - 4xx (trừ 429): Lỗi client không thể tự khôi phục, KHÔNG retry tự động.
       - 429 & 5xx: Lỗi quá tải / tạm thời phía server, thực hiện retry có giới hạn với exponential backoff.
       - Tôn trọng header Retry-After khi server đích yêu cầu.
    4. Xử lý timeout an toàn: Phân biệt ConnectTimeout (chưa gửi được) và ReadTimeout (đã gửi, chưa nhận phản hồi -> UnknownOutcome).
    5. Gửi header Idempotency-Key và không theo dõi redirect ngoài tầm kiểm soát an toàn.
    6. Che giấu hoàn toàn token và API key khỏi nhật ký lỗi.
    """

    def __init__(self, config: Dict[str, Any], allow_local: Optional[bool] = None):
        super().__init__(config, allow_local=allow_local)
        
        # Đọc headers bổ sung từ HeadersJSON
        self.custom_headers = {}
        headers_json = self.config.get("HeadersJSON")
        if headers_json:
            if isinstance(headers_json, dict):
                self.custom_headers = dict(headers_json)
            elif isinstance(headers_json, str):
                try:
                    self.custom_headers = json.loads(headers_json)
                except Exception:
                    self.custom_headers = {}

        # Giới hạn timeout và retries hợp lý
        self.timeout_seconds = max(2, min(self.timeout_seconds, 60))
        self.max_retries = max(0, min(self.max_retries, 5))

    def _build_auth_headers(self) -> Dict[str, str]:
        """Tạo header xác thực từ SecretReferenceKey mà không làm lộ nội dung bí mật"""
        headers = {}
        secret = self.resolve_secret()

        if self.auth_type == "BearerToken":
            if secret:
                headers["Authorization"] = f"Bearer {secret}"
        elif self.auth_type == "ApiKey":
            # Tiêu đề tùy chỉnh cho API key (mặc định X-API-Key hoặc từ custom_headers)
            api_key_header = self.custom_headers.get("ApiKeyHeader", "X-API-Key")
            if secret:
                headers[api_key_header] = secret
        elif self.auth_type == "BasicAuth":
            if secret:
                # secret có dạng username:password hoặc đã base64
                if ":" in secret:
                    encoded = base64.b64encode(secret.encode('utf-8')).decode('ascii')
                else:
                    encoded = secret
                headers["Authorization"] = f"Basic {encoded}"
        elif self.auth_type == "CustomHeader":
            header_name = self.custom_headers.get("AuthHeaderName", "X-Auth-Token")
            if secret:
                headers[header_name] = secret

        return headers

    def _prepare_request_headers(self, idempotency_key: str = "") -> Dict[str, str]:
        """Tổng hợp các header cho request gồm: Custom Headers, Auth, Content-Type, Idempotency-Key"""
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "AI-Agent-Gateway/1.0"
        }

        # Gắn custom headers (loại trừ cấu hình metadata nội bộ)
        for k, v in self.custom_headers.items():
            if k not in ("ApiKeyHeader", "AuthHeaderName"):
                headers[k] = str(v)

        # Gắn auth headers
        headers.update(self._build_auth_headers())

        # Gắn Idempotency-Key
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key

        return headers

    def _parse_retry_after(self, response: requests.Response) -> Optional[float]:
        """Đọc và giải mã giá trị header Retry-After theo tiêu chuẩn RFC 7231"""
        retry_after = response.headers.get("Retry-After")
        if not retry_after:
            return None

        # Trường hợp 1: Số giây dạng số nguyên
        try:
            seconds = float(retry_after)
            return max(0.5, min(seconds, 30.0))  # Giới hạn trần 30 giây để tránh nghẽn
        except ValueError:
            pass

        # Trường hợp 2: Định dạng ngày RFC 1123 (HTTP-date)
        try:
            parsed_time = email.utils.parsedate_to_datetime(retry_after)
            if parsed_time:
                wait_sec = parsed_time.timestamp() - time.time()
                return max(0.5, min(wait_sec, 30.0))
        except Exception:
            pass

        return None

    def _handle_redirect_safety(self, initial_url: str, response: requests.Response) -> str:
        """Kiểm tra an toàn SSRF khi hệ thống đích trả về HTTP Redirect (301, 302, 307, 308)"""
        redirect_url = response.headers.get("Location")
        if not redirect_url:
            raise SSRFValidationError("Hệ thống đích trả về Redirect nhưng thiếu header Location.")

        # Hợp nhất URL tương đối nếu cần
        full_redirect_url = urllib.parse.urljoin(initial_url, redirect_url)

        # Kiểm tra SSRF nghiêm ngặt cho URL đích mới
        self.validate_url(full_redirect_url)

        return full_redirect_url

    def test_connection(self) -> ConnectorResult:
        """
        Kiểm tra kết nối tới hệ thống đích (GET hoặc OPTIONS).
        Bảo đảm không gây tác dụng phụ tới dữ liệu của hệ thống ngoài.
        """
        start_time = time.time()
        endpoint = self.base_url

        try:
            # 1. Kiểm tra an toàn URL
            self.validate_url(endpoint)

            # 2. Xây dựng headers
            headers = self._prepare_request_headers()

            # 3. Gửi probe request với timeout ngắn
            timeout = min(self.timeout_seconds, 10)
            resp = requests.get(
                endpoint,
                headers=headers,
                timeout=timeout,
                allow_redirects=False
            )

            # Xử lý redirect nếu có
            if resp.status_code in (301, 302, 307, 308):
                new_url = self._handle_redirect_safety(endpoint, resp)
                resp = requests.get(new_url, headers=headers, timeout=timeout, allow_redirects=False)

            elapsed_ms = int((time.time() - start_time) * 1000)

            # Chấp nhận các mã 2xx hoặc 401/403/405/404 như bằng chứng máy chủ đang phản hồi
            # Nhưng chỉ đánh dấu thành công thực sự khi 200 <= status_code < 300
            is_success = (200 <= resp.status_code < 300)
            
            try:
                data_json = resp.json() if resp.text else {}
            except Exception:
                data_json = {"raw": resp.text[:200]}

            return ConnectorResult(
                connector_id=self.connector_id,
                target_system=self.target_system,
                success=is_success,
                status=SYNC_STATUS_SUCCEEDED if is_success else SYNC_STATUS_FAILED,
                http_status=resp.status_code,
                execution_time_ms=elapsed_ms,
                normalized_error=None if is_success else self.normalize_error(resp),
                data=data_json,
                business_note="Kiểm tra kết nối thăm dò tới hệ thống đích hoàn tất."
            )

        except SSRFValidationError as sve:
            elapsed_ms = int((time.time() - start_time) * 1000)
            return ConnectorResult(
                connector_id=self.connector_id,
                target_system=self.target_system,
                success=False,
                status=SYNC_STATUS_FAILED,
                execution_time_ms=elapsed_ms,
                normalized_error=self.normalize_error(sve),
                business_note="Kết nối bị từ chối do vi phạm quy tắc an toàn SSRF."
            )
        except ConnectorConfigurationError as cce:
            elapsed_ms = int((time.time() - start_time) * 1000)
            return ConnectorResult(
                connector_id=self.connector_id,
                target_system=self.target_system,
                success=False,
                status=SYNC_STATUS_FAILED,
                execution_time_ms=elapsed_ms,
                normalized_error=self.normalize_error(cce),
                business_note="Cấu hình connector chưa hoàn chỉnh (thiếu bí mật hoặc tham chiếu)."
            )
        except Exception as e:
            elapsed_ms = int((time.time() - start_time) * 1000)
            return ConnectorResult(
                connector_id=self.connector_id,
                target_system=self.target_system,
                success=False,
                status=SYNC_STATUS_FAILED,
                execution_time_ms=elapsed_ms,
                normalized_error=self.normalize_error(e),
                business_note="Không thể thiết lập kết nối thăm dò tới hệ thống đích."
            )

    def push_records(self, payload: Dict[str, Any], idempotency_key: str) -> ConnectorResult:
        """
        Đẩy dữ liệu sang hệ thống đích qua REST API với cơ chế chống gửi trùng và retry an toàn.
        
        Quy trình:
        1. Xác thực URL theo chính sách SSRF.
        2. Chuẩn bị headers kèm Idempotency-Key.
        3. Thực hiện HTTP POST với backoff retry cho lỗi tạm thời (429, 5xx, ConnectTimeout).
        4. Tôn trọng Retry-After.
        5. Phân loại chính xác ReadTimeout thành UnknownOutcome (không tự động retry nếu không an toàn).
        6. Lọc bí mật và trả về ConnectorResult chuẩn hóa.
        """
        start_time = time.time()
        endpoint = self.base_url

        # Kiểm tra SSRF
        try:
            self.validate_url(endpoint)
        except SSRFValidationError as sve:
            return ConnectorResult(
                connector_id=self.connector_id,
                target_system=self.target_system,
                success=False,
                status=SYNC_STATUS_FAILED,
                execution_time_ms=int((time.time() - start_time) * 1000),
                normalized_error=self.normalize_error(sve),
                idempotency_key=idempotency_key,
                business_note="Request bị chặn bởi hệ thống kiểm soát an toàn SSRF."
            )

        # Xây dựng headers
        try:
            headers = self._prepare_request_headers(idempotency_key=idempotency_key)
        except ConnectorConfigurationError as cce:
            return ConnectorResult(
                connector_id=self.connector_id,
                target_system=self.target_system,
                success=False,
                status=SYNC_STATUS_FAILED,
                execution_time_ms=int((time.time() - start_time) * 1000),
                normalized_error=self.normalize_error(cce),
                idempotency_key=idempotency_key,
                business_note="Thiếu thông tin bí mật để xác thực request."
            )

        # Vòng lặp gửi dữ liệu và retry có kiểm soát
        attempts = 0
        last_response = None
        last_exception = None
        backoff_delay = 1.0

        while attempts <= self.max_retries:
            attempts += 1
            try:
                resp = requests.post(
                    endpoint,
                    json=payload,
                    headers=headers,
                    timeout=self.timeout_seconds,
                    allow_redirects=False
                )
                last_response = resp

                # Xử lý redirect an toàn
                if resp.status_code in (301, 302, 307, 308):
                    new_url = self._handle_redirect_safety(endpoint, resp)
                    resp = requests.post(
                        new_url,
                        json=payload,
                        headers=headers,
                        timeout=self.timeout_seconds,
                        allow_redirects=False
                    )
                    last_response = resp

                # ── TRƯỜNG HỢP 1: THÀNH CÔNG (HTTP 2xx) ─────────────────────────
                if 200 <= resp.status_code < 300:
                    elapsed_ms = int((time.time() - start_time) * 1000)
                    resp_data = {}
                    remote_id = None
                    try:
                        resp_data = resp.json() if resp.text else {}
                        # Trích xuất remote_id nếu có
                        if isinstance(resp_data, dict):
                            remote_id = str(resp_data.get("remote_id") or resp_data.get("id") or resp_data.get("record_id") or "") or None
                    except Exception:
                        resp_data = {"raw_response": resp.text[:300]}

                    return ConnectorResult(
                        connector_id=self.connector_id,
                        target_system=self.target_system,
                        success=True,
                        status=SYNC_STATUS_SUCCEEDED,
                        http_status=resp.status_code,
                        remote_id=remote_id,
                        execution_time_ms=elapsed_ms,
                        idempotency_key=idempotency_key,
                        data=resp_data,
                        business_note="Hệ thống đích đã xác nhận tiếp nhận và xử lý thành công payload."
                    )

                # ── TRƯỜNG HỢP 2: LỖI 4xx (CLIENT ERROR, TRỪ 429) ──────────────
                # Không được retry các lỗi do client cấu hình sai hoặc dữ liệu không hợp lệ
                if 400 <= resp.status_code < 500 and resp.status_code != 429:
                    elapsed_ms = int((time.time() - start_time) * 1000)
                    return ConnectorResult(
                        connector_id=self.connector_id,
                        target_system=self.target_system,
                        success=False,
                        status=SYNC_STATUS_FAILED,
                        http_status=resp.status_code,
                        execution_time_ms=elapsed_ms,
                        normalized_error=self.normalize_error(resp),
                        idempotency_key=idempotency_key,
                        business_note="Hệ thống đích từ chối dữ liệu (4xx Client Error). Không tự động retry."
                    )

                # ── TRƯỜNG HỢP 3: QUÁ TẢI (429) HOẶC LỖI SERVER (5xx) ───────────
                # Cho phép retry nếu còn số lần thử
                if attempts <= self.max_retries:
                    retry_after_wait = self._parse_retry_after(resp)
                    sleep_time = retry_after_wait if retry_after_wait is not None else backoff_delay
                    time.sleep(sleep_time)
                    backoff_delay = min(backoff_delay * 2, 16.0)
                    continue
                else:
                    break

            except ReadTimeout as rt:
                # Đã gửi request nhưng không nhận được response trong thời gian quy định
                # KHÔNG THỂ BIẾT hệ thống đích đã xử lý hay chưa -> UnknownOutcome!
                last_exception = rt
                elapsed_ms = int((time.time() - start_time) * 1000)
                return ConnectorResult(
                    connector_id=self.connector_id,
                    target_system=self.target_system,
                    success=False,
                    status=SYNC_STATUS_UNKNOWN_OUTCOME,
                    http_status=None,
                    execution_time_ms=elapsed_ms,
                    normalized_error=self.normalize_error(rt),
                    idempotency_key=idempotency_key,
                    business_note=(
                        "Request đã gửi nhưng quá thời gian chờ phản hồi (ReadTimeout). "
                        "Chưa thể khẳng định hệ thống đích đã xử lý hay chưa. "
                        "Cần kiểm tra trạng thái bên đích hoặc xác nhận cơ chế Idempotency trước khi thử lại."
                    )
                )

            except (ConnectTimeout, ConnectionError) as ce:
                # Lỗi kết nối mạng ban đầu (chưa chạm tới đích), có thể thử lại
                last_exception = ce
                if attempts <= self.max_retries:
                    time.sleep(backoff_delay)
                    backoff_delay = min(backoff_delay * 2, 16.0)
                    continue
                else:
                    break

            except Exception as e:
                last_exception = e
                break

        # Nếu đã thử hết số lần retry mà vẫn thất bại
        elapsed_ms = int((time.time() - start_time) * 1000)
        error_msg = self.normalize_error(last_response or last_exception)

        return ConnectorResult(
            connector_id=self.connector_id,
            target_system=self.target_system,
            success=False,
            status=SYNC_STATUS_FAILED,
            http_status=last_response.status_code if last_response else None,
            execution_time_ms=elapsed_ms,
            normalized_error=error_msg,
            idempotency_key=idempotency_key,
            business_note=f"Đã thử {attempts} lần nhưng không thể hoàn tất đồng bộ tới hệ thống đích."
        )
