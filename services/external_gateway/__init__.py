"""
External Integration Gateway Package — Giai đoạn 8
Cung cấp lớp kết nối độc lập, an toàn và có kiểm soát để đồng bộ dữ liệu ra hệ thống ngoài.
"""

from services.external_gateway.base_connector import (
    BaseConnector,
    ConnectorResult,
    SSRFValidationError,
    validate_target_url,
    sanitize_sensitive_data
)
from services.external_gateway.rest_api_connector import RestApiConnector
from services.external_gateway.webhook_connector import WebhookConnector
from services.external_gateway.file_export_connector import FileExportConnector
from services.external_gateway.external_integration_gateway import ExternalIntegrationGateway

__all__ = [
    "BaseConnector",
    "ConnectorResult",
    "SSRFValidationError",
    "validate_target_url",
    "sanitize_sensitive_data",
    "RestApiConnector",
    "WebhookConnector",
    "FileExportConnector",
    "ExternalIntegrationGateway"
]
