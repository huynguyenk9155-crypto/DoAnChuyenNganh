import re
import os
import json
import time
import socket
import ipaddress
import urllib.parse
from abc import ABC, abstractmethod
from dataclasses import dataclass, asdict, field
from typing import Dict, List, Any, Optional, Tuple, Union


# ── ĐỊNH NGHĨA TRẠNG THÁI ĐỒNG BỘ NGOÀI (EXTERNAL SYNC STATUSES) ─────────────
SYNC_STATUS_PENDING = "Pending"
SYNC_STATUS_IN_PROGRESS = "InProgress"
SYNC_STATUS_SUCCEEDED = "Succeeded"
SYNC_STATUS_FAILED = "Failed"
SYNC_STATUS_RETRY_SCHEDULED = "RetryScheduled"
SYNC_STATUS_UNKNOWN_OUTCOME = "UnknownOutcome"
SYNC_STATUS_EXPORTED = "Exported"

VALID_SYNC_STATUSES = {
    SYNC_STATUS_PENDING,
    SYNC_STATUS_IN_PROGRESS,
    SYNC_STATUS_SUCCEEDED,
    SYNC_STATUS_FAILED,
    SYNC_STATUS_RETRY_SCHEDULED,
    SYNC_STATUS_UNKNOWN_OUTCOME,
    SYNC_STATUS_EXPORTED
}

# ── CÁC TỪ KHÓA BÍ MẬT CẦN CHE DẤU TRONG NHẬT KÝ ──────────────────────────────
SENSITIVE_KEY_PATTERNS = [
    r"api[_-]?key",
    r"secret",
    r"token",
    r"password",
    r"authorization",
    r"bearer",
    r"credential",
    r"private[_-]?key",
    r"access[_-]?token",
    r"refresh[_-]?token",
    r"client[_-]?secret"
]

# ── DANH SÁCH CLOUD METADATA VÀ ĐỊA CHỈ NGUY HIỂM SSRF ───────────────────────
FORBIDDEN_METADATA_HOSTS = {
    "169.254.169.254",
    "metadata.google.internal",
    "metadata.internal",
    "instance-data",
    "169.254.169.254.nip.io",
    "2852039166",  # decimal representation of 169.254.169.254
    "0xa9fea9fe",  # hex representation of 169.254.169.254
    "0251.0376.0251.0376" # octal representation
}


class SSRFValidationError(Exception):
    """Lỗi phát sinh khi URL cấu hình vi phạm chính sách an toàn bảo mật SSRF"""
    pass


class ConnectorConfigurationError(Exception):
    """Lỗi phát sinh khi cấu hình connector bị thiếu hoặc không hợp lệ"""
    pass


@dataclass
class ConnectorResult:
    """
    Cấu trúc kết quả chuẩn hóa cho mọi thao tác kết nối hệ thống ngoài.
    Bảo đảm Workflow Executor và các phân hệ không phụ thuộc chi tiết từng hệ thống.
    """
    connector_id: int
    target_system: str
    success: bool
    status: str
    http_status: Optional[int] = None
    remote_id: Optional[str] = None
    execution_time_ms: int = 0
    normalized_error: Optional[str] = None
    idempotency_key: str = ""
    data: Optional[Dict[str, Any]] = None
    business_note: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        """Chuyển đổi kết quả sang định dạng dictionary an toàn (đã lọc bí mật)"""
        res = asdict(self)
        if res.get("normalized_error"):
            res["normalized_error"] = sanitize_sensitive_data(res["normalized_error"])
        if res.get("data") and isinstance(res["data"], dict):
            res["data"] = sanitize_sensitive_data(res["data"])
        return res


def sanitize_sensitive_data(data: Any) -> Any:
    """
    Hàm lọc và che giấu toàn diện các thông tin nhạy cảm:
    - API keys, access tokens, client secrets, passwords
    - Authorization headers
    - Thông tin cá nhân nhạy cảm
    Không bao giờ để lộ bí mật ra log, console hoặc API response.
    """
    if isinstance(data, dict):
        cleaned = {}
        for k, v in data.items():
            k_lower = str(k).lower()
            if any(re.search(pat, k_lower) for pat in SENSITIVE_KEY_PATTERNS):
                cleaned[k] = "***REDACTED***"
            else:
                cleaned[k] = sanitize_sensitive_data(v)
        return cleaned
    elif isinstance(data, list):
        return [sanitize_sensitive_data(item) for item in data]
    elif isinstance(data, str):
        # Che các chuỗi token/bearer phổ biến trong text log
        sanitized = re.sub(r'(?i)(bearer\s+)[A-Za-z0-9_\-\.]{8,}', r'\1***REDACTED***', data)
        sanitized = re.sub(r'(?i)(api[_-]?key[\s:=]+)[A-Za-z0-9_\-\.]{8,}', r'\1***REDACTED***', sanitized)
        sanitized = re.sub(r'(?i)(password[\s:=]+)[^\s,;]+', r'\1***REDACTED***', sanitized)
        sanitized = re.sub(r'(?i)(secret[\s:=]+)[^\s,;]+', r'\1***REDACTED***', sanitized)
        return sanitized
    return data


def validate_target_url(
    url: str,
    allow_local: Optional[bool] = None,
    approved_domains: Optional[List[str]] = None
) -> Tuple[bool, str]:
    """
    Kiểm tra an toàn URL và bảo vệ chống tấn công SSRF (Server-Side Request Forgery).
    
    Quy tắc kiểm soát:
    1. Chỉ chấp nhận giao thức http (chỉ môi trường dev/test) hoặc https (bắt buộc production).
    2. Chặn tuyệt đối URL có nhúng username/password (vd: http://user:pass@host).
    3. Chặn tuyệt đối các cloud metadata endpoints (169.254.169.254, metadata.google.internal,...).
    4. Phân giải DNS và kiểm tra dải IP:
       - Production: Chặn private IP (10/8, 172.16/12, 192.168/16), loopback (127/8), link-local.
       - Dev/Test (allow_local=True): Chỉ cho phép localhost / 127.0.0.1 / ::1 khi được bật rõ ràng.
       - Vẫn chặn metadata endpoint kể cả trong môi trường test.
    5. Kiểm tra danh sách domain được phê duyệt nếu được cấu hình.
    """
    if not url or not isinstance(url, str):
        return False, "URL không được để trống."

    url = url.strip()

    # Môi trường chạy
    if allow_local is None:
        env = os.getenv("ENVIRONMENT", "development").lower()
        allow_local_env = os.getenv("ALLOW_LOCAL_CONNECTORS", "false").lower() in ("true", "1", "yes")
        allow_local = (env in ("development", "test")) or allow_local_env

    try:
        parsed = urllib.parse.urlsplit(url)
    except Exception as e:
        return False, f"URL không đúng định dạng cú pháp: {str(e)}"

    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https"):
        return False, f"Giao thức '{scheme}' không được phép. Hệ thống chỉ hỗ trợ HTTP/HTTPS."

    # Production bắt buộc HTTPS
    if not allow_local and scheme != "https":
        return False, "Chính sách bảo mật Production yêu cầu bắt buộc phải sử dụng giao thức an toàn HTTPS."

    # Chặn URL có nhúng username / password
    if parsed.username or parsed.password:
        return False, "Chặn URL có nhúng username/password trong chuỗi liên kết (nguy cơ lộ thông tin xác thực)."

    hostname = (parsed.hostname or "").lower()
    if not hostname:
        return False, "URL thiếu thông tin hostname hoặc địa chỉ đích hợp lệ."

    # Chặn host metadata trực tiếp
    if hostname in FORBIDDEN_METADATA_HOSTS:
        return False, "Truy cập tới Cloud Metadata Endpoint bị chặn tuyệt đối theo chính sách SSRF."

    # Kiểm tra các ký tự hoặc định dạng mạo danh IP (octal, hex, decimal)
    if re.match(r'^(0x[0-9a-fA-F]+|[0-9]{8,10}|0[0-7]+)$', hostname):
        return False, "Định dạng hostname dạng số nguyên/hex bị chặn để phòng ngừa kỹ thuật né tránh SSRF."

    # Phân giải DNS và kiểm tra IP tương ứng
    try:
        addr_info = socket.getaddrinfo(hostname, parsed.port or (443 if scheme == "https" else 80), socket.AF_UNSPEC, socket.SOCK_STREAM)
    except socket.gaierror as e:
        return False, f"Không thể phân giải tên miền hoặc địa chỉ IP cho '{hostname}': {str(e)}"
    except Exception as e:
        return False, f"Lỗi kiểm tra DNS cho host '{hostname}': {str(e)}"

    resolved_ips = set()
    for item in addr_info:
        sockaddr = item[4]
        ip_str = sockaddr[0]
        resolved_ips.add(ip_str)

    if not resolved_ips:
        return False, f"Không tìm thấy địa chỉ IP nào ứng với tên miền '{hostname}'."

    for ip_str in resolved_ips:
        try:
            ip_obj = ipaddress.ip_address(ip_str)
        except ValueError:
            return False, f"Địa chỉ IP phân giải không hợp lệ: {ip_str}"

        # Chặn metadata IP
        if str(ip_obj) == "169.254.169.254":
            return False, "Phân giải tên miền dẫn tới Cloud Metadata IP (169.254.169.254), bị chặn SSRF."

        # Kiểm tra loopback: chỉ cho phép 127.0.0.1 / ::1 / localhost khi allow_local=True
        if ip_obj.is_loopback or str(ip_obj) in ("127.0.0.1", "::1", "localhost"):
            if not allow_local:
                return False, f"Truy cập tới địa chỉ loopback nội bộ ({ip_str}) bị từ chối theo chính sách SSRF."
            else:
                continue

        # Các dải mạng nội bộ (private 10/8, 172.16/12, 192.168/16), link-local (169.254/16), multicast, reserved
        # luôn luôn bị chặn tuyệt đối, bất kể allow_local có được bật hay không
        if ip_obj.is_private or ip_obj.is_link_local or ip_obj.is_reserved or ip_obj.is_multicast:
            return False, f"Truy cập tới dải mạng nội bộ hoặc không công khai ({ip_str}) bị từ chối theo chính sách SSRF."

    # Kiểm tra danh sách domain được phê duyệt nếu có cấu hình
    if approved_domains:
        domain_matched = False
        for dom in approved_domains:
            dom = dom.lower().strip()
            if hostname == dom or hostname.endswith(f".{dom}"):
                domain_matched = True
                break
        if not domain_matched:
            return False, f"Tên miền '{hostname}' không nằm trong danh sách domain hệ thống được phê duyệt."

    return True, "URL hợp lệ và vượt qua kiểm tra an toàn SSRF."


class BaseConnector(ABC):
    """
    BaseConnector — Lớp cơ sở trừu tượng định nghĩa hợp đồng giao tiếp cho tất cả các connector ngoài.
    
    Mọi connector kế thừa đều phải:
    1. Triển khai phương thức kiểm tra kết nối (test_connection).
    2. Triển khai phương thức đẩy dữ liệu (push_records) với idempotency_key.
    3. Chuẩn hóa lỗi và che giấu bí mật (normalize_error, sanitize_sensitive_data).
    4. Trả về ConnectorResult với cấu trúc nhất quán.
    """

    def __init__(self, config: Dict[str, Any], allow_local: Optional[bool] = None):
        self.config = config or {}
        self.connector_id = self.config.get("ConnectorID", 0)
        self.connector_code = self.config.get("ConnectorCode", "")
        self.connector_name = self.config.get("ConnectorName", "")
        self.connector_type = self.config.get("ConnectorType", "REST_API")
        self.target_system = self.config.get("TargetSystem", "UnknownTarget")
        self.base_url = self.config.get("BaseURL", "")
        self.auth_type = self.config.get("AuthType", "BearerToken")
        self.secret_reference_key = self.config.get("SecretReferenceKey")
        self.is_enabled = bool(self.config.get("IsEnabled", False))
        self.timeout_seconds = int(self.config.get("TimeoutSeconds", 30))
        self.max_retries = int(self.config.get("MaxRetries", 3))
        self.department_id = self.config.get("DepartmentID")
        
        # Môi trường kiểm thử cục bộ
        if allow_local is None:
            env = os.getenv("ENVIRONMENT", "development").lower()
            allow_local_env = os.getenv("ALLOW_LOCAL_CONNECTORS", "false").lower() in ("true", "1", "yes")
            self.allow_local = (env in ("development", "test")) or allow_local_env
        else:
            self.allow_local = allow_local

    def resolve_secret(self) -> Optional[str]:
        """
        Lấy giá trị bí mật (API key, token, private secret) từ nơi lưu trữ an toàn (biến môi trường).
        SecretReferenceKey trong DB chỉ là tên tham chiếu (ví dụ: 'SIS_API_TOKEN_KEY').
        Tuyệt đối không lưu token dạng plaintext trong DB.
        """
        if not self.secret_reference_key:
            return None
        secret_val = os.getenv(self.secret_reference_key)
        if not secret_val:
            raise ConnectorConfigurationError(
                f"Cấu hình xác thực chưa hoàn chỉnh: Tham chiếu bí mật '{self.secret_reference_key}' "
                f"chưa được thiết lập trong biến môi trường của hệ thống."
            )
        return secret_val

    def validate_url(self, url: str) -> None:
        """Kiểm tra SSRF cho URL trước khi thực hiện kết nối"""
        is_safe, reason = validate_target_url(url, allow_local=self.allow_local)
        if not is_safe:
            raise SSRFValidationError(f"Vi phạm chính sách an toàn URL / SSRF: {reason}")

    @abstractmethod
    def test_connection(self) -> ConnectorResult:
        """
        Kiểm tra kết nối tới hệ thống đích.
        Không thay đổi dữ liệu nghiệp vụ trên hệ thống đích.
        """
        pass

    @abstractmethod
    def push_records(self, payload: Dict[str, Any], idempotency_key: str) -> ConnectorResult:
        """
        Đẩy dữ liệu đã được chuẩn hóa và cho phép ra hệ thống đích.
        Bắt buộc sử dụng IdempotencyKey để chống gửi trùng lặp.
        """
        pass

    def fetch_records(self, query: Dict[str, Any]) -> ConnectorResult:
        """Đọc dữ liệu từ hệ thống đích nếu giao thức hỗ trợ (tùy chọn)"""
        start_time = time.time()
        return ConnectorResult(
            connector_id=self.connector_id,
            target_system=self.target_system,
            success=False,
            status=SYNC_STATUS_FAILED,
            normalized_error="Hệ thống đích chưa hỗ trợ truy vấn đọc dữ liệu ngược chiều.",
            execution_time_ms=int((time.time() - start_time) * 1000),
            idempotency_key=""
        )

    def normalize_error(self, response_or_exception: Any) -> str:
        """Chuẩn hóa thông điệp lỗi và lọc mọi token/bí mật trước khi lưu log hoặc trả về client"""
        if isinstance(response_or_exception, Exception):
            raw_msg = f"{type(response_or_exception).__name__}: {str(response_or_exception)}"
        elif hasattr(response_or_exception, "status_code"):
            status_code = getattr(response_or_exception, "status_code", 500)
            text = getattr(response_or_exception, "text", "")[:300]
            raw_msg = f"HTTP {status_code}: {text}"
        else:
            raw_msg = str(response_or_exception)

        # Lọc thông tin nhạy cảm
        return sanitize_sensitive_data(raw_msg)
