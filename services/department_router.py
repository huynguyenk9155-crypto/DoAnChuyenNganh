from typing import Dict, Any, Optional
import database as db

# ── CẤU HÌNH MAPPING VÀ NGƯỠNG ĐỊNH TUYẾN PHÒNG BAN ─────────────────────────
DEFAULT_DATA_TYPE_ROUTING: Dict[str, Optional[str]] = {
    "AdmissionsLead": "TS",          # Tuyển sinh
    "TuitionPayment": "TV",          # Tài vụ
    "SemesterGrade": "DT",           # Đào tạo
    "StudentAffairsRecord": "CTSV",  # Công tác sinh viên
    "SocialMediaDataset": "CTSV",    # Phòng Công tác Sinh viên
    "GeneralDataset": None           # Chưa định tuyến tự động
}

CONFIDENCE_HIGH_THRESHOLD = 0.80
CONFIDENCE_MEDIUM_THRESHOLD = 0.60


class DepartmentRouter:
    """
    Router định tuyến dữ liệu nghiệp vụ đến phòng ban phù hợp.
    Tra cứu động từ cơ sở dữ liệu (dbo.Departments), không hardcode DepartmentID.
    """

    _custom_routing_rules: Dict[str, Optional[str]] = {}

    @classmethod
    def register_route_rule(cls, data_type: str, dept_code: Optional[str]) -> None:
        """Cho phép mở rộng quy tắc định tuyến động mà không cần sửa code cốt lõi"""
        cls._custom_routing_rules[data_type] = dept_code

    @classmethod
    def get_target_dept_code(cls, data_type: str) -> Optional[str]:
        """Lấy mã phòng ban đích tương ứng với loại dữ liệu"""
        if data_type in cls._custom_routing_rules:
            return cls._custom_routing_rules[data_type]
        return DEFAULT_DATA_TYPE_ROUTING.get(data_type, None)

    @classmethod
    def route(cls, understanding_result: Dict[str, Any]) -> Dict[str, Any]:
        """
        Nhận kết quả nhận diện từ DataUnderstandingAgent và xác định phòng ban đích.
        
        Quy tắc độ tin cậy:
        - confidence >= 0.80: Mức tin cậy cao, đề xuất phòng ban đích.
        - 0.60 <= confidence < 0.80: Cần người dùng xác nhận.
        - confidence < 0.60: Đánh dấu chưa đủ cơ sở nhận diện.
        """
        data_type = understanding_result.get("detected_data_type", "GeneralDataset")
        confidence = float(understanding_result.get("confidence_score", 0.0))
        is_mixed = bool(understanding_result.get("is_mixed", False))
        warnings = list(understanding_result.get("warnings", []))

        dept_code = cls.get_target_dept_code(data_type)

        # 1. Trường hợp không có cấu hình phòng ban hoặc là GeneralDataset
        if not dept_code or data_type == "GeneralDataset":
            return {
                "status": "Unrecognized" if confidence < CONFIDENCE_MEDIUM_THRESHOLD else "NeedsConfirmation",
                "department_id": None,
                "department_code": None,
                "department_name": None,
                "suggested_department": None,
                "routing_action": "NoAutoRouting",
                "needs_confirmation": True,
                "confidence_score": confidence,
                "confidence_level": "Low" if confidence < CONFIDENCE_MEDIUM_THRESHOLD else "Medium",
                "reasoning": f"Loại dữ liệu '{data_type}' chưa được cấu hình phòng ban đích tự động.",
                "warnings": warnings
            }

        # 2. Tra cứu thông tin phòng ban từ database theo DepartmentCode
        dept_info = db.get_department_by_code(dept_code)
        if not dept_info:
            warnings.append(f"Mã phòng ban '{dept_code}' chưa tồn tại trong cơ sở dữ liệu hệ thống.")
            return {
                "status": "NeedsConfirmation",
                "department_id": None,
                "department_code": dept_code,
                "department_name": None,
                "suggested_department": None,
                "routing_action": "DepartmentNotFound",
                "needs_confirmation": True,
                "confidence_score": confidence,
                "confidence_level": "Medium" if confidence >= CONFIDENCE_MEDIUM_THRESHOLD else "Low",
                "reasoning": f"Phòng ban '{dept_code}' chưa được khởi tạo trong hệ thống.",
                "warnings": warnings
            }

        if not dept_info.get("IsActive", True):
            warnings.append(f"Phòng ban '{dept_code}' ({dept_info.get('DepartmentName')}) hiện đang bị vô hiệu hóa.")
            return {
                "status": "NeedsConfirmation",
                "department_id": None,
                "department_code": dept_code,
                "department_name": dept_info.get("DepartmentName"),
                "suggested_department": None,
                "routing_action": "DepartmentDisabled",
                "needs_confirmation": True,
                "confidence_score": confidence,
                "confidence_level": "Medium" if confidence >= CONFIDENCE_MEDIUM_THRESHOLD else "Low",
                "reasoning": f"Phòng ban '{dept_code}' đang bị vô hiệu hóa.",
                "warnings": warnings
            }

        dept_id = dept_info["DepartmentID"]
        dept_name = dept_info["DepartmentName"]

        suggested_dept = {
            "department_id": dept_id,
            "department_code": dept_code,
            "department_name": dept_name
        }

        # 3. Đánh giá theo các ngưỡng độ tin cậy và cờ file hỗn hợp
        if is_mixed:
            # File hỗn hợp -> Bắt buộc yêu cầu xác nhận
            status = "MixedDataDetected"
            routing_action = "RequireUserConfirmation"
            needs_confirmation = True
            reasoning = (
                f"Phát hiện dữ liệu hỗn hợp nhiều nghiệp vụ hoặc đa sheet. "
                f"Đề xuất tạm thời phòng ban {dept_code} ({dept_name}) theo nội dung chiếm ưu thế, "
                f"nhưng yêu cầu người dùng xác nhận trước khi điều phối."
            )
        elif confidence >= CONFIDENCE_HIGH_THRESHOLD:
            # Độ tin cậy cao -> Đề xuất phòng ban đích
            status = "Classified"
            routing_action = "SuggestRouting"
            needs_confirmation = False
            reasoning = f"Dữ liệu có độ tin cậy cao ({confidence:.2f} >= 0.80). Đề xuất chuyển giao phòng ban {dept_code} ({dept_name})."
        elif confidence >= CONFIDENCE_MEDIUM_THRESHOLD:
            # Độ tin cậy trung bình -> Cần người dùng xác nhận
            status = "NeedsConfirmation"
            routing_action = "RequireUserConfirmation"
            needs_confirmation = True
            reasoning = f"Dữ liệu có độ tin cậy trung bình ({confidence:.2f}). Cần người dùng xác nhận phòng ban đề xuất {dept_code} ({dept_name})."
        else:
            # Độ tin cậy thấp -> Đánh dấu chưa đủ cơ sở nhận diện
            status = "Unrecognized"
            routing_action = "InsufficientConfidence"
            needs_confirmation = True
            suggested_dept = None
            dept_id = None
            reasoning = f"Độ tin cậy nhận diện thấp ({confidence:.2f} < 0.60). Chưa đủ căn cứ đề xuất phòng ban đích."

        confidence_level = "High" if confidence >= CONFIDENCE_HIGH_THRESHOLD else (
            "Medium" if confidence >= CONFIDENCE_MEDIUM_THRESHOLD else "Low"
        )

        return {
            "status": status,
            "department_id": dept_id,
            "department_code": dept_code if dept_id else None,
            "department_name": dept_name if dept_id else None,
            "suggested_department": suggested_dept,
            "routing_action": routing_action,
            "needs_confirmation": needs_confirmation,
            "confidence_score": confidence,
            "confidence_level": confidence_level,
            "reasoning": reasoning,
            "warnings": warnings
        }
