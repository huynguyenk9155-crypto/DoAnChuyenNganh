import os
import json
import time
from typing import Dict, List, Any, Optional, Tuple

import database as db
from services.approval_service import ApprovalService, ROLE_ADMIN, ROLE_MANAGER, ROLE_OFFICER, ROLE_VIEWER

STATUS_TASK_PENDING = "Pending"
STATUS_TASK_IN_PROGRESS = "InProgress"
STATUS_TASK_COMPLETED = "Completed"
STATUS_TASK_CANCELLED = "Cancelled"

VALID_TASK_STATUSES = {
    STATUS_TASK_PENDING,
    STATUS_TASK_IN_PROGRESS,
    STATUS_TASK_COMPLETED,
    STATUS_TASK_CANCELLED
}


class DepartmentTaskService:
    """
    DepartmentTaskService — Dịch vụ quản lý tác vụ phân công cho các phòng ban (Giai đoạn 7).
    
    Nguyên tắc cốt lõi:
    1. Phân quyền chặt chẽ: Chỉ cán bộ thuộc phòng ban hoặc Admin mới được xem và thao tác trên task.
    2. Chống sửa chéo phòng ban: Ngăn chặn cán bộ phòng ban A can thiệp tác vụ của phòng ban B.
    3. Gán việc hợp lệ: Chỉ được gán tác vụ cho nhân sự thuộc cùng phòng ban đó.
    4. Kiểm soát hoàn thành tác vụ: Tuyệt đối không cho phép đánh dấu Completed khi yêu cầu phê duyệt
       nghiệp vụ liên quan còn đang ở trạng thái Chờ duyệt (Pending).
    5. Ghi nhật ký kiểm toán (AuditLogs) đầy đủ cho mọi thao tác gán hoặc đổi trạng thái.
    """

    @classmethod
    def list_tasks(
        cls,
        user_id: int,
        department_id: Optional[int] = None,
        status: Optional[str] = None,
        assigned_to: Optional[int] = None,
        job_id: Optional[int] = None,
        page: int = 1,
        limit: int = 20
    ) -> Dict[str, Any]:
        """
        Liệt kê danh sách tác vụ phòng ban có phân quyền và phân trang.
        - Admin: Xem được tất cả hoặc lọc theo department_id.
        - User thường: Chỉ xem được tác vụ thuộc phòng ban mà mình có vai trò hợp lệ.
        """
        is_admin = ApprovalService.is_system_admin(user_id)
        user_dept_roles = db.get_user_department_roles(user_id)
        user_dept_ids = [r["DepartmentID"] for r in user_dept_roles if r.get("IsActive")]

        if not is_admin:
            if department_id is not None:
                if department_id not in user_dept_ids:
                    raise PermissionError("Bạn không có quyền xem tác vụ của phòng ban này.")
                allowed_dept_ids = [department_id]
            else:
                allowed_dept_ids = user_dept_ids
        else:
            allowed_dept_ids = [department_id] if department_id is not None else None

        offset = max(0, (page - 1) * limit)
        data = db.get_department_tasks(
            department_ids=allowed_dept_ids,
            status=status,
            assigned_to=assigned_to,
            job_id=job_id,
            limit=limit,
            offset=offset,
            as_admin=is_admin
        )

        total = data["total"]
        total_pages = (total + limit - 1) // limit if total > 0 else 1

        return {
            "total": total,
            "page": page,
            "limit": limit,
            "total_pages": total_pages,
            "items": data["items"]
        }

    @classmethod
    def get_task_details(cls, task_id: int, user_id: int) -> Dict[str, Any]:
        """
        Xem chi tiết một tác vụ.
        Kiểm tra quyền: Người dùng phải là Admin HOẶC có vai trò trong phòng ban của tác vụ.
        """
        task = db.get_department_task(task_id)
        if not task:
            raise ValueError(f"Không tìm thấy tác vụ với TaskID #{task_id}.")

        is_admin = ApprovalService.is_system_admin(user_id)
        dept_id = task["DepartmentID"]
        roles = db.get_user_department_role_level(user_id, dept_id)

        if not is_admin and not roles:
            raise PermissionError("Bạn không có quyền truy cập tác vụ của phòng ban khác.")

        return task

    @classmethod
    def assign_task(
        cls,
        task_id: int,
        caller_id: int,
        assignee_id: int,
        client_ip: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Phân công tác vụ cho nhân sự trong phòng ban.
        Kiểm tra:
        1. Caller phải là Admin HOẶC có vai trò Manager/Officer trong phòng ban của task.
        2. Assignee phải có vai trò còn hiệu lực trong cùng phòng ban của task.
        """
        task = db.get_department_task(task_id)
        if not task:
            raise ValueError(f"Không tìm thấy tác vụ với TaskID #{task_id}.")

        dept_id = task["DepartmentID"]
        is_admin = ApprovalService.is_system_admin(caller_id)
        caller_roles = db.get_user_department_role_level(caller_id, dept_id)

        if not is_admin:
            if not caller_roles:
                raise PermissionError("Bạn không có quyền gán tác vụ cho phòng ban khác.")
            if ROLE_VIEWER in caller_roles and ROLE_MANAGER not in caller_roles and ROLE_OFFICER not in caller_roles:
                raise PermissionError("Cán bộ có vai trò Viewer không có quyền phân công tác vụ.")

        # Kiểm tra người được gán (assignee) có thuộc phòng ban này không
        assignee_roles = db.get_user_department_role_level(assignee_id, dept_id)
        if not assignee_roles and not ApprovalService.is_system_admin(assignee_id):
            raise ValueError(
                f"Người được phân công (UserID #{assignee_id}) không có vai trò hợp lệ trong phòng ban {task.get('DepartmentName', '')}."
            )

        success = db.assign_department_task(task_id=task_id, assigned_to=assignee_id)
        if not success:
            raise RuntimeError(f"Không thể cập nhật người thực hiện cho Task #{task_id}.")

        db.log_audit_action(
            actor_id=caller_id,
            department_id=dept_id,
            action_name="AssignDepartmentTask",
            target_entity="DepartmentTasks",
            target_id=str(task_id),
            details={"assigned_to": assignee_id, "task_title": task.get("TaskTitle")},
            ip_address=client_ip,
            status="Success"
        )

        return {
            "task_id": task_id,
            "assigned_to": assignee_id,
            "status": "success",
            "message": f"Đã phân công tác vụ #{task_id} cho User #{assignee_id} thành công."
        }

    @classmethod
    def update_task_status(
        cls,
        task_id: int,
        caller_id: int,
        new_status: str,
        client_ip: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Cập nhật trạng thái tác vụ phòng ban.
        Kiểm tra:
        1. Caller phải có quyền trong phòng ban (Manager / Officer / Admin).
        2. Trạng thái mới phải thuộc danh mục hợp lệ.
        3. QUY TẮC BẢO VỆ: Nếu đổi sang 'Completed', kiểm tra các yêu cầu phê duyệt liên quan
           của Job. Nếu còn yêu cầu 'Pending', KHÔNG cho phép đóng tác vụ!
        """
        if new_status not in VALID_TASK_STATUSES:
            raise ValueError(f"Trạng thái '{new_status}' không hợp lệ. Chọn: {', '.join(sorted(VALID_TASK_STATUSES))}.")

        task = db.get_department_task(task_id)
        if not task:
            raise ValueError(f"Không tìm thấy tác vụ với TaskID #{task_id}.")

        dept_id = task["DepartmentID"]
        is_admin = ApprovalService.is_system_admin(caller_id)
        caller_roles = db.get_user_department_role_level(caller_id, dept_id)

        if not is_admin:
            if not caller_roles:
                raise PermissionError("Bạn không có quyền thay đổi trạng thái tác vụ của phòng ban khác.")
            if ROLE_VIEWER in caller_roles and ROLE_MANAGER not in caller_roles and ROLE_OFFICER not in caller_roles:
                raise PermissionError("Cán bộ có vai trò Viewer chỉ có quyền xem, không được cập nhật trạng thái tác vụ.")

        # ── KIỂM SOÁT HOÀN THÀNH TÁC VỤ ───────────────────────────────────────
        if new_status == STATUS_TASK_COMPLETED:
            job_id = task.get("JobID")
            if job_id:
                # Kiểm tra xem Job này có ApprovalRequest nào đang Pending không
                conn = db.get_connection()
                cur = conn.cursor()
                try:
                    cur.execute("""
                        SELECT COUNT(*) FROM dbo.ApprovalRequests
                        WHERE JobID = ? AND Status = 'Pending'
                    """, (job_id,))
                    pending_appr_count = cur.fetchone()[0]
                    if pending_appr_count > 0:
                        raise ValueError(
                            f"Không thể đánh dấu hoàn thành tác vụ #{task_id} khi phiên làm việc Job #{job_id} "
                            f"vẫn còn {pending_appr_count} yêu cầu phê duyệt đang chờ xử lý (Pending)."
                        )
                finally:
                    conn.close()

        success = db.update_department_task_status(task_id=task_id, new_status=new_status)
        if not success:
            raise RuntimeError(f"Không thể cập nhật trạng thái cho Task #{task_id}.")

        db.log_audit_action(
            actor_id=caller_id,
            department_id=dept_id,
            action_name="UpdateTaskStatus",
            target_entity="DepartmentTasks",
            target_id=str(task_id),
            details={"old_status": task.get("Status"), "new_status": new_status},
            ip_address=client_ip,
            status="Success"
        )

        return {
            "task_id": task_id,
            "status": new_status,
            "message": f"Đã cập nhật trạng thái tác vụ #{task_id} sang '{new_status}' thành công."
        }
