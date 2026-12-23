import os
import json
import time
from typing import Dict, List, Any, Optional, Tuple

import database as db
from services.data_understanding_agent import mask_sensitive_value


# ── ĐỊNH NGHĨA TRẠNG THÁI PHÊ DUYỆT (APPROVAL LIFECYCLE STATUSES) ─────────────
STATUS_PENDING = "Pending"
STATUS_APPROVED = "Approved"
STATUS_REJECTED = "Rejected"
STATUS_CANCELLED = "Cancelled"

TERMINAL_STATUSES = {STATUS_APPROVED, STATUS_REJECTED, STATUS_CANCELLED}

# ── VAI TRÒ HỆ THỐNG VÀ PHÒNG BAN ───────────────────────────────────────────
ROLE_ADMIN = "Admin"
ROLE_MANAGER = "Manager"
ROLE_OFFICER = "Officer"
ROLE_VIEWER = "Viewer"


class ConcurrencyError(Exception):
    """Lỗi tranh chấp khi hai tiến trình cố gắng quyết định cùng một yêu cầu đồng thời"""
    pass


class ApprovalService:
    """
    ApprovalService — Dịch vụ quản lý vòng đời yêu cầu phê duyệt cho AI Agent (Giai đoạn 7).
    
    Nguyên tắc cốt lõi:
    1. Vòng đời chuẩn: Pending -> Approved | Rejected | Cancelled.
    2. Chuyển trạng thái một chiều: Không cho phép duyệt/từ chối yêu cầu đã được quyết định.
    3. Nguyên tắc người duyệt: Chỉ Manager của phòng ban liên quan hoặc System Admin mới có quyền phê duyệt.
    4. Tách biệt trách nhiệm (Separation of Duty - SoD): Người đề nghị KHÔNG được tự duyệt yêu cầu của mình.
    5. Kiểm tra quyền thời gian thực (Real-time RBAC): Kiểm tra quyền tại thời điểm quyết định từ DB.
    6. Concurrency Locking & Atomicity: Cập nhật có điều kiện chống xung đột đồng thời.
    7. Phê duyệt KHÔNG đồng nghĩa với hoàn tất nghiệp vụ:
       - Điểm số: Chỉ chuyển ApprovalStatus='Approved', không tự ghi vào bảng điểm chính thức.
       - Tài vụ: Không tự đối soát/xác nhận đã thu tiền.
    8. Bảo mật dữ liệu & Kiểm toán: Che PII trong ActionDetailsJSON và ghi AuditLogs đầy đủ.
    """

    @classmethod
    def check_user_department_roles(cls, user_id: int, department_id: int) -> List[str]:
        """Lấy danh sách vai trò đang hoạt động của người dùng trong phòng ban cụ thể"""
        return db.get_user_department_role_level(user_id, department_id)

    @classmethod
    def is_system_admin(cls, user_id: int) -> bool:
        """Kiểm tra người dùng có phải là Quản trị viên hệ thống (System Admin) hay không"""
        u = db.get_user_by_id(user_id)
        return bool(u and str(u.get("Role", "")).lower() == "admin")

    @classmethod
    def check_approver_eligibility(
        cls,
        user_id: int,
        department_id: int,
        requested_by: Optional[int] = None,
        action_type: Optional[str] = None
    ) -> Tuple[bool, str]:
        """
        Kiểm tra tính hợp lệ của người phê duyệt tại thời điểm ra quyết định:
        1. Người duyệt phải là Admin HOẶC có vai trò 'Manager' còn hiệu lực trong phòng ban.
        2. Tách biệt trách nhiệm (SoD): Người đề nghị không được tự duyệt yêu cầu của chính mình
           (ngoại trừ System Admin phê duyệt lệnh điều phối xã hội có ghi dấu kiểm toán override).
        """
        is_admin = cls.is_system_admin(user_id)

        # 1. Kiểm tra nguyên tắc tách biệt người đề nghị và người duyệt (Separation of Duty)
        if requested_by is not None and user_id == requested_by:
            if is_admin and action_type in ("DispatchExecutionApproval", "SocialReplyPublishApproval"):
                return True, "Hợp lệ (System Admin Self-Approval Override)"
            return (
                False,
                "Vi phạm nguyên tắc phân tách trách nhiệm (Separation of Duty): "
                "Người đề nghị không được phép tự phê duyệt yêu cầu của chính mình."
            )

        # 2. Kiểm tra quyền Admin hệ thống
        if is_admin:
            return True, "Hợp lệ (System Admin)"

        # 3. Kiểm tra vai trò phòng ban tại thời điểm thực tế
        roles = cls.check_user_department_roles(user_id, department_id)
        if ROLE_MANAGER in roles:
            return True, f"Hợp lệ (Manager phòng ban)"

        if roles:
            return (
                False,
                f"Người dùng chỉ có vai trò '{', '.join(roles)}' trong phòng ban này. "
                f"Chỉ cán bộ có vai trò '{ROLE_MANAGER}' hoặc Quản trị viên hệ thống mới có thẩm quyền phê duyệt."
            )

        return (
            False,
            "Người dùng không có bất kỳ vai trò hoạt động nào trong phòng ban được yêu cầu phê duyệt."
        )

    @classmethod
    def list_requests(
        cls,
        user_id: int,
        department_id: Optional[int] = None,
        status: Optional[str] = None,
        page: int = 1,
        limit: int = 20,
        job_id: Optional[int] = None,
        dataset_id: Optional[int] = None
    ) -> Dict[str, Any]:
        """
        Danh sách yêu cầu phê duyệt có phân trang và kiểm soát phân quyền nghiêm ngặt.
        - Admin: Xem được tất cả yêu cầu hoặc theo bộ lọc department_id / job_id / dataset_id.
        - User thường: Chỉ xem được yêu cầu thuộc các phòng ban mà user có vai trò HOẶC do chính user đề nghị.
        """
        is_admin = cls.is_system_admin(user_id)
        user_dept_roles = db.get_user_department_roles(user_id)
        user_dept_ids = [r["DepartmentID"] for r in user_dept_roles if r.get("IsActive")]

        if not is_admin:
            if department_id is not None:
                if department_id not in user_dept_ids:
                    # User cố tình lọc phòng ban mà mình không thuộc về
                    raise PermissionError("Bạn không có quyền xem yêu cầu phê duyệt của phòng ban này.")
                allowed_dept_ids = [department_id]
            else:
                allowed_dept_ids = user_dept_ids
        else:
            allowed_dept_ids = [department_id] if department_id is not None else None

        offset = max(0, (page - 1) * limit)
        data = db.get_approval_requests(
            department_ids=allowed_dept_ids,
            status=status,
            limit=limit,
            offset=offset,
            user_id=user_id,
            as_admin=is_admin,
            job_id=job_id,
            dataset_id=dataset_id
        )

        # Che PII trong ActionDetailsJSON
        safe_items = []
        for req in data["items"]:
            safe_items.append(cls._sanitize_approval_item(req))

        total = data["total"]
        total_pages = (total + limit - 1) // limit if total > 0 else 1

        return {
            "total": total,
            "page": page,
            "limit": limit,
            "total_pages": total_pages,
            "items": safe_items
        }

    @classmethod
    def get_request_details(cls, approval_id: int, user_id: int) -> Dict[str, Any]:
        """
        Lấy thông tin chi tiết của một yêu cầu phê duyệt.
        Kiểm tra quyền: Phải là Admin HOẶC có vai trò trong phòng ban HOẶC là người đề nghị.
        """
        req = db.get_approval_request(approval_id)
        if not req:
            raise ValueError(f"Không tìm thấy yêu cầu phê duyệt với ID #{approval_id}.")

        is_admin = cls.is_system_admin(user_id)
        dept_id = req["DepartmentID"]
        is_requester = (req["RequestedBy"] == user_id)
        user_dept_roles = cls.check_user_department_roles(user_id, dept_id)

        if not is_admin and not is_requester and not user_dept_roles:
            raise PermissionError("Bạn không có quyền truy cập yêu cầu phê duyệt của phòng ban này.")

        return cls._sanitize_approval_item(req)

    @staticmethod
    def _parse_action_details(req: Dict[str, Any]) -> Dict[str, Any]:
        """Giải mã ActionDetailsJSON từ dict hoặc chuỗi JSON."""
        raw = req.get("ActionDetailsJSON")
        if isinstance(raw, dict):
            return raw
        if isinstance(raw, str):
            try:
                parsed = json.loads(raw)
                return parsed if isinstance(parsed, dict) else {}
            except Exception:
                return {}
        return {}

    @staticmethod
    def _sync_social_dispatch_on_decision(
        approval_id: int,
        details: Dict[str, Any],
        dept_id: int,
        job_id: Optional[int],
        is_approved: bool,
        decision_notes: Optional[str] = None,
    ) -> Optional[int]:
        """
        Đồng bộ ngược kết quả Kiểm duyệt về SocialRecommendations và tạo tác vụ DepartmentTasks khi Duyệt.
        """
        rec_id = details.get("recommendation_id")
        ticket_code = details.get("ticket_code") or f"APPR-{approval_id}"
        target_dept = details.get("target_department") or ""
        recipient = details.get("recipient") or "Đầu mối phòng ban"
        title = details.get("title") or f"Lệnh điều phối #{ticket_code}"
        priority = details.get("priority") if details.get("priority") in ("High", "Medium", "Low") else "Medium"
        dispatch_notes = details.get("dispatch_notes") or ""

        conn = db.get_connection()
        cursor = conn.cursor()
        task_id = None
        try:
            if is_approved:
                if rec_id:
                    cursor.execute(
                        """
                        UPDATE dbo.SocialRecommendations
                        SET Status = N'InProgress',
                            TargetDepartment = COALESCE(NULLIF(?, N''), TargetDepartment)
                        WHERE RecommendationID = ?
                        """,
                        (target_dept, rec_id),
                    )
                # Tạo tác vụ phòng ban thật trong dbo.DepartmentTasks nếu chưa tồn tại
                task_prefix = f"[{ticket_code}]"
                cursor.execute(
                    "SELECT TOP 1 TaskID FROM dbo.DepartmentTasks WHERE TaskTitle LIKE ?",
                    (f"{task_prefix}%",),
                )
                existing = cursor.fetchone()
                if existing:
                    task_id = existing[0]
                else:
                    task_title = f"[{ticket_code}] {title}"[:250]
                    task_desc = (
                        f"Đơn vị: {target_dept} | Đầu mối: {recipient}. "
                        f"Chỉ đạo điều phối: {dispatch_notes or 'Theo khuyến nghị AI'}. "
                        f"Phê duyệt: {decision_notes or 'Đã duyệt thực thi'}."
                    )
                    cursor.execute(
                        """
                        INSERT INTO dbo.DepartmentTasks (
                            DepartmentID, JobID, TaskTitle, TaskDescription,
                            TaskType, Priority, Status, CreatedAt
                        )
                        OUTPUT INSERTED.TaskID
                        VALUES (?, ?, ?, ?, N'DispatchedSocialAction', ?, N'InProgress', GETDATE())
                        """,
                        (dept_id, job_id, task_title, task_desc, priority),
                    )
                    ins = cursor.fetchone()
                    if ins:
                        task_id = ins[0]
            else:
                if rec_id:
                    rej_note = f"[Từ chối duyệt #{approval_id}]: {(decision_notes or '').strip()}"
                    cursor.execute(
                        """
                        UPDATE dbo.SocialRecommendations
                        SET Status = N'Rejected',
                            DispatchNotes = ?
                        WHERE RecommendationID = ?
                        """,
                        (rej_note[:500], rec_id),
                    )
            conn.commit()
            return task_id
        finally:
            conn.close()

    @classmethod
    def approve_request(
        cls,
        approval_id: int,
        approver_id: int,
        comments: Optional[str] = None,
        client_ip: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Thực hiện phê duyệt yêu cầu.
        Kiểm tra:
        1. Tồn tại và trạng thái Pending.
        2. Thẩm quyền người duyệt tại thời điểm thực tế (Manager / Admin).
        3. Nguyên tắc tách biệt người đề nghị và người duyệt (SoD).
        4. Cập nhật có điều kiện chống xung đột đồng thời.
        5. Kích hoạt lệnh điều phối xã hội -> DepartmentTasks (với DispatchExecutionApproval).
        """
        req = db.get_approval_request(approval_id)
        if not req:
            raise ValueError(f"Không tìm thấy yêu cầu phê duyệt với ID #{approval_id}.")

        current_status = req["Status"]
        if current_status in TERMINAL_STATUSES:
            raise ValueError(
                f"Yêu cầu phê duyệt #{approval_id} đã ở trạng thái '{current_status}'. "
                f"Không thể thay đổi hoặc phê duyệt lại yêu cầu đã được quyết định."
            )

        dept_id = req["DepartmentID"]
        requested_by = req["RequestedBy"]
        action_type = req.get("ActionType")

        # Kiểm tra thẩm quyền và SoD
        is_eligible, reason = cls.check_approver_eligibility(
            user_id=approver_id,
            department_id=dept_id,
            requested_by=requested_by,
            action_type=action_type
        )
        if not is_eligible:
            # Ghi nhật ký kiểm toán hành vi truy cập trái phép
            db.log_audit_action(
                actor_id=approver_id,
                department_id=dept_id,
                action_name="UnauthorizedApproveAttempt",
                target_entity="ApprovalRequests",
                target_id=str(approval_id),
                details={"reason": reason, "requested_by": requested_by},
                ip_address=client_ip,
                status="Denied"
            )
            raise PermissionError(reason)

        # Cập nhật có điều kiện (Conditional Update) bảo đảm tính nguyên tử và chống tranh chấp đồng thời
        success = db.decide_approval_request(
            approval_id=approval_id,
            approved_by=approver_id,
            is_approved=True,
            comments=comments
        )
        if not success:
            raise ConcurrencyError(
                f"Yêu cầu phê duyệt #{approval_id} đã được thay đổi trạng thái bởi một tiến trình khác."
            )

        job_id = req.get("JobID")
        details = cls._parse_action_details(req)
        task_id = None
        is_business_executed = False
        business_note = (
            "Yêu cầu phê duyệt đề xuất đã được chấp thuận. "
            "Lưu ý: Dữ liệu nghiệp vụ chính thức vẫn cần bước xác minh và thực thi độc lập theo quy định đào tạo / tài vụ."
        )

        # ── NGUYÊN TẮC QUAN TRỌNG THEO PHÂN HỆ ──
        if action_type in ["GradeImportApproval", "GradeProposalBatch", "GradeApproval"]:
            conn = db.get_connection()
            cursor = conn.cursor()
            try:
                cursor.execute("""
                    UPDATE dbo.Academic_GradeProposals
                    SET ApprovalStatus = 'Approved'
                    WHERE ApprovalID = ?
                """, (approval_id,))
                conn.commit()
            finally:
                conn.close()
        elif action_type == "DispatchExecutionApproval":
            task_id = cls._sync_social_dispatch_on_decision(
                approval_id=approval_id,
                details=details,
                dept_id=dept_id,
                job_id=job_id,
                is_approved=True,
                decision_notes=comments,
            )
            is_business_executed = True
            ticket_code = details.get("ticket_code") or f"#{approval_id}"
            target_dept = details.get("target_department") or "Phòng ban chuyên trách"
            business_note = (
                f"Đã phê duyệt lệnh điều phối {ticket_code} và chính thức giao tác vụ #{task_id} "
                f"cho {target_dept} thực thi."
            )
        elif action_type == "SocialReplyPublishApproval":
            from services.social_reply_publisher import SocialReplyPublisher
            pub_id = SocialReplyPublisher.sync_approval_decision(
                approval_id=approval_id,
                is_approved=True,
                decider_id=approver_id,
                reason=comments,
            )
            details["publish_id"] = pub_id or details.get("publish_id")
            src_plat = details.get("source_platform") or "Mạng xã hội"
            business_note = (
                f"Đã phê duyệt 4 mắt cho câu trả lời công khai (#{details.get('publish_id')}). "
                f"Sẵn sàng bấm 'Đăng trực tiếp lên {src_plat}' để Agent xuất bản."
            )

        # Ghi nhật ký kiểm toán hành động phê duyệt
        db.log_audit_action(
            actor_id=approver_id,
            department_id=dept_id,
            action_name="ApproveRequest",
            target_entity="ApprovalRequests",
            target_id=str(approval_id),
            details={
                "job_id": job_id,
                "action_type": action_type,
                "recommendation_id": details.get("recommendation_id"),
                "ticket_code": details.get("ticket_code"),
                "department_task_id": task_id,
                "comments": comments,
                "is_business_executed": is_business_executed,
                "admin_self_approval_override": (requested_by is not None and approver_id == requested_by),
            },
            ip_address=client_ip,
            status="Success"
        )

        return {
            "approval_id": approval_id,
            "status": STATUS_APPROVED,
            "approved_by": approver_id,
            "comments": comments,
            "task_id": task_id,
            "publish_id": details.get("publish_id"),
            "recommendation_id": details.get("recommendation_id"),
            "is_business_executed": is_business_executed,
            "business_note": business_note,
            "message": business_note if (is_business_executed or action_type == "SocialReplyPublishApproval") else f"Đã phê duyệt thành công yêu cầu #{approval_id}."
        }

    @classmethod
    def reject_request(
        cls,
        approval_id: int,
        rejecter_id: int,
        reason: str,
        comments: Optional[str] = None,
        client_ip: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Từ chối yêu cầu phê duyệt.
        Bắt buộc phải có lý do từ chối cụ thể.
        """
        full_reason = (reason or comments or "").strip()
        if not full_reason:
            raise ValueError("Vui lòng cung cấp lý do từ chối yêu cầu phê duyệt hợp lệ.")

        req = db.get_approval_request(approval_id)
        if not req:
            raise ValueError(f"Không tìm thấy yêu cầu phê duyệt với ID #{approval_id}.")

        current_status = req["Status"]
        if current_status in TERMINAL_STATUSES:
            raise ValueError(
                f"Yêu cầu phê duyệt #{approval_id} đã ở trạng thái '{current_status}'. "
                f"Không thể từ chối yêu cầu đã được quyết định."
            )

        dept_id = req["DepartmentID"]
        action_type = req.get("ActionType")

        # Kiểm tra thẩm quyền người từ chối (Manager / Admin)
        is_eligible, perm_reason = cls.check_approver_eligibility(
            user_id=rejecter_id,
            department_id=dept_id,
            requested_by=None,  # Từ chối không yêu cầu SoD nghiêm ngặt như duyệt
            action_type=action_type
        )
        if not is_eligible:
            db.log_audit_action(
                actor_id=rejecter_id,
                department_id=dept_id,
                action_name="UnauthorizedRejectAttempt",
                target_entity="ApprovalRequests",
                target_id=str(approval_id),
                details={"reason": perm_reason},
                ip_address=client_ip,
                status="Denied"
            )
            raise PermissionError(perm_reason)

        success = db.decide_approval_request(
            approval_id=approval_id,
            approved_by=rejecter_id,
            is_approved=False,
            comments=full_reason
        )
        if not success:
            raise ConcurrencyError(
                f"Yêu cầu phê duyệt #{approval_id} đã được thay đổi trạng thái bởi một tiến trình khác."
            )

        job_id = req.get("JobID")
        details = cls._parse_action_details(req)

        # Cập nhật phân hệ tương ứng khi bị từ chối
        if action_type in ["GradeImportApproval", "GradeProposalBatch", "GradeApproval"]:
            conn = db.get_connection()
            cursor = conn.cursor()
            try:
                cursor.execute("""
                    UPDATE dbo.Academic_GradeProposals
                    SET ApprovalStatus = 'Rejected'
                    WHERE ApprovalID = ?
                """, (approval_id,))
                conn.commit()
            finally:
                conn.close()
        elif action_type == "DispatchExecutionApproval":
            cls._sync_social_dispatch_on_decision(
                approval_id=approval_id,
                details=details,
                dept_id=dept_id,
                job_id=job_id,
                is_approved=False,
                decision_notes=full_reason,
            )
        elif action_type == "SocialReplyPublishApproval":
            from services.social_reply_publisher import SocialReplyPublisher
            SocialReplyPublisher.sync_approval_decision(
                approval_id=approval_id,
                is_approved=False,
                decider_id=rejecter_id,
                reason=full_reason,
            )

        # Ghi nhật ký kiểm toán hành động từ chối
        db.log_audit_action(
            actor_id=rejecter_id,
            department_id=dept_id,
            action_name="RejectRequest",
            target_entity="ApprovalRequests",
            target_id=str(approval_id),
            details={
                "job_id": job_id,
                "action_type": action_type,
                "recommendation_id": details.get("recommendation_id"),
                "ticket_code": details.get("ticket_code"),
                "rejection_reason": full_reason
            },
            ip_address=client_ip,
            status="Success"
        )

        return {
            "approval_id": approval_id,
            "status": STATUS_REJECTED,
            "rejected_by": rejecter_id,
            "recommendation_id": details.get("recommendation_id"),
            "reason": full_reason,
            "message": f"Đã từ chối yêu cầu phê duyệt #{approval_id} và trả lại điều chỉnh."
        }

    @classmethod
    def cancel_request(
        cls,
        approval_id: int,
        user_id: int,
        reason: Optional[str] = None,
        client_ip: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Hủy yêu cầu phê duyệt.
        Chỉ cho phép người đề nghị (RequestedBy) hoặc Quản trị viên hệ thống (Admin) thực hiện khi còn Pending.
        """
        req = db.get_approval_request(approval_id)
        if not req:
            raise ValueError(f"Không tìm thấy yêu cầu phê duyệt với ID #{approval_id}.")

        current_status = req["Status"]
        if current_status in TERMINAL_STATUSES:
            raise ValueError(
                f"Yêu cầu phê duyệt #{approval_id} đã ở trạng thái '{current_status}'. "
                f"Không thể hủy yêu cầu đã được quyết định."
            )

        is_admin = cls.is_system_admin(user_id)
        is_requester = (req["RequestedBy"] == user_id)
        if not is_admin and not is_requester:
            raise PermissionError("Chỉ người đề nghị hoặc Quản trị viên hệ thống mới có quyền hủy yêu cầu phê duyệt.")

        cancel_msg = reason or "Người đề nghị đã hủy yêu cầu phê duyệt."
        success = db.cancel_approval_request(
            approval_id=approval_id,
            cancelled_by=user_id,
            comments=cancel_msg
        )
        if not success:
            raise ConcurrencyError(
                f"Yêu cầu phê duyệt #{approval_id} đã được thay đổi trạng thái bởi một tiến trình khác."
            )

        if req.get("ActionType") == "SocialReplyPublishApproval":
            pub = db.get_social_reply_publish_by_approval(approval_id)
            if pub:
                db.update_social_reply_publish_status(
                    publish_id=int(pub["PublishID"]),
                    status="Cancelled",
                    error_message=cancel_msg,
                    expected_statuses=["PendingApproval", "Approved"],
                )

        db.log_audit_action(
            actor_id=user_id,
            department_id=req["DepartmentID"],
            action_name="CancelApproval",
            target_entity="ApprovalRequests",
            target_id=str(approval_id),
            details={"job_id": req.get("JobID"), "reason": cancel_msg},
            ip_address=client_ip,
            status="Success"
        )

        return {
            "approval_id": approval_id,
            "status": STATUS_CANCELLED,
            "cancelled_by": user_id,
            "reason": cancel_msg,
            "message": f"Đã hủy yêu cầu phê duyệt #{approval_id}."
        }

    @classmethod
    def _sanitize_approval_item(cls, req: Dict[str, Any]) -> Dict[str, Any]:
        """Che giấu thông tin nhạy cảm trong payload chi tiết của yêu cầu phê duyệt"""
        item = dict(req)
        details = item.get("ActionDetailsJSON")
        if isinstance(details, dict):
            safe_details = {}
            for k, v in details.items():
                if any(kw in k.lower() for kw in ["password", "secret", "token", "phone", "email"]):
                    safe_details[k] = mask_sensitive_value(v)
                else:
                    safe_details[k] = v
            item["ActionDetailsJSON"] = safe_details
        return item
