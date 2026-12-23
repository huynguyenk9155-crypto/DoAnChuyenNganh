import os
import re
import io
import csv
import json
import time
import uuid
from datetime import datetime
from typing import Dict, List, Any, Optional, Tuple, Union
import pandas as pd

from services.external_gateway.base_connector import (
    BaseConnector,
    ConnectorResult,
    sanitize_sensitive_data,
    SYNC_STATUS_SUCCEEDED,
    SYNC_STATUS_FAILED,
    SYNC_STATUS_EXPORTED
)

EXPORTS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "uploads", "exports")
os.makedirs(EXPORTS_DIR, exist_ok=True)


class FileExportConnector(BaseConnector):
    """
    FileExportConnector — Connector xuất file dữ liệu theo mẫu chuẩn khi hệ thống đích không có API.
    
    Tính năng cốt lõi:
    1. Hỗ trợ định dạng CSV (UTF-8 with BOM) và XLSX tương thích với phần mềm quản lý nhà trường.
    2. Tuân thủ nghiêm ngặt thứ tự và tên cột theo mẫu đã cấu hình.
    3. Nguyên tắc trung thực dữ liệu: Tuyệt đối không tự suy diễn hoặc tạo dữ liệu giả cho các trường thiếu.
    4. Ghi nhận đầy đủ nguồn gốc: Job ID, hệ thống đích, phiên bản mapping và thời gian xuất.
    5. Trạng thái minh bạch: Trả về trạng thái 'Exported' / 'FileGenerated', TUYỆT ĐỐI KHÔNG
       tuyên bố dữ liệu đã được đồng bộ vào hệ thống đích khi mới chỉ xuất file.
    """

    def __init__(self, config: Dict[str, Any], allow_local: Optional[bool] = None):
        super().__init__(config, allow_local=allow_local)
        
        # Đọc cấu hình template từ HeadersJSON hoặc Config
        self.export_format = "csv"  # csv hoặc xlsx
        self.column_template = []
        self.mapping_version = 1

        headers_json = self.config.get("HeadersJSON")
        if headers_json:
            cfg = headers_json if isinstance(headers_json, dict) else {}
            if isinstance(headers_json, str):
                try:
                    cfg = json.loads(headers_json)
                except Exception:
                    cfg = {}
            self.export_format = str(cfg.get("Format", "csv")).lower()
            self.column_template = cfg.get("Columns", [])
            self.mapping_version = int(cfg.get("MappingVersion", 1))

    def test_connection(self) -> ConnectorResult:
        """Kiểm tra thư mục lưu trữ file xuất và quyền ghi trên hệ thống"""
        start_time = time.time()
        try:
            os.makedirs(EXPORTS_DIR, exist_ok=True)
            test_file = os.path.join(EXPORTS_DIR, f"probe_test_{uuid.uuid4().hex[:6]}.tmp")
            with open(test_file, "w", encoding="utf-8") as f:
                f.write("probe_write_ok")
            os.remove(test_file)

            elapsed_ms = int((time.time() - start_time) * 1000)
            return ConnectorResult(
                connector_id=self.connector_id,
                target_system=self.target_system,
                success=True,
                status=SYNC_STATUS_SUCCEEDED,
                execution_time_ms=elapsed_ms,
                business_note="Hệ thống lưu trữ và xuất file hoạt động tốt, sẵn sàng tạo file mẫu."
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
                business_note="Không thể ghi file vào thư mục lưu trữ của hệ thống."
            )

    def push_records(self, payload: Dict[str, Any], idempotency_key: str) -> ConnectorResult:
        """
        Tạo file xuất theo mẫu đã cấu hình từ danh sách bản ghi đã chuẩn hóa.
        """
        start_time = time.time()
        records = payload.get("records") or payload.get("data") or []
        if isinstance(records, dict):
            records = [records]

        if not isinstance(records, list) or len(records) == 0:
            return ConnectorResult(
                connector_id=self.connector_id,
                target_system=self.target_system,
                success=False,
                status=SYNC_STATUS_FAILED,
                execution_time_ms=int((time.time() - start_time) * 1000),
                normalized_error="Không có bản ghi dữ liệu hợp lệ nào để xuất file.",
                idempotency_key=idempotency_key
            )

        try:
            os.makedirs(EXPORTS_DIR, exist_ok=True)
            job_id = payload.get("job_id", "manual")
            timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S")
            safe_target = re.sub(r'[^a-zA-Z0-9_-]', '_', self.target_system)

            # Xác định các cột xuất
            if self.column_template:
                target_columns = self.column_template
            else:
                # Lấy tất cả các keys xuất hiện trong các bản ghi theo thứ tự ban đầu
                seen = set()
                target_columns = []
                for r in records:
                    for k in r.keys():
                        if k not in seen and not k.startswith("_"):
                            seen.add(k)
                            target_columns.append(k)

            # Chuẩn hóa dữ liệu theo đúng danh sách cột và thứ tự
            # Không tự tạo dữ liệu cho các trường thiếu (để trống)
            rows = []
            for item in records:
                row = {}
                for col in target_columns:
                    val = item.get(col, "")
                    row[col] = val if val is not None else ""
                rows.append(row)

            df = pd.DataFrame(rows, columns=target_columns)

            ext = self.export_format if self.export_format in ("xlsx", "xls") else "csv"
            filename = f"export_{safe_target}_job{job_id}_{timestamp_str}.{ext}"
            file_path = os.path.join(EXPORTS_DIR, filename)

            if ext == "xlsx":
                with pd.ExcelWriter(file_path, engine='openpyxl') as writer:
                    df.to_excel(writer, index=False, sheet_name=self.target_system[:30])
            else:
                # UTF-8 with BOM để tương thích tốt nhất với Microsoft Excel trên Windows
                df.to_csv(file_path, index=False, encoding='utf-8-sig')

            file_size = os.path.getsize(file_path)
            elapsed_ms = int((time.time() - start_time) * 1000)

            export_data = {
                "file_name": filename,
                "file_path": file_path,
                "file_size": file_size,
                "format": ext,
                "record_count": len(rows),
                "columns": target_columns,
                "mapping_version": self.mapping_version,
                "exported_at": datetime.utcnow().isoformat() + "Z"
            }

            return ConnectorResult(
                connector_id=self.connector_id,
                target_system=self.target_system,
                success=True,
                status=SYNC_STATUS_EXPORTED,
                execution_time_ms=elapsed_ms,
                remote_id=filename,
                idempotency_key=idempotency_key,
                data=export_data,
                business_note=(
                    f"File mẫu '{filename}' ({len(rows)} bản ghi) đã được tạo thành công. "
                    f"Dữ liệu CHƯA được nạp vào phần mềm đích. "
                    f"Cán bộ phòng ban cần tải file và thực hiện import vào phần mềm '{self.target_system}'."
                )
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
                idempotency_key=idempotency_key,
                business_note="Lỗi khi tạo file xuất dữ liệu."
            )
