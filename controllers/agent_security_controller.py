import os
import json
from typing import Optional, Dict, Any, List
from flask import Blueprint, request, jsonify, session
import database as db
from services.approval_service import ApprovalService, ConcurrencyError
from services.department_task_service import DepartmentTaskService

agent_security_bp = Blueprint('agent_security', __name__)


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
# PHẦN 1: API QUẢN LÝ VÀ PHÊ DUYỆT YÊU CẦU (APPROVALS)
# ══════════════════════════════════════════════════════════════════════════════

@agent_security_bp.route('/approvals', methods=['GET'])
def get_approvals():
    """
    API A — Danh sách yêu cầu phê duyệt có phân quyền và phân trang.
    GET /api/v1/agent/approvals?page=1&limit=20&status=Pending&department_id=3
    """
    try:
        user_id = _get_current_user_id()
        if not user_id:
            return jsonify({"status": "error", "message": "Vui lòng đăng nhập để truy cập."}), 401

        page = max(1, request.args.get('page', 1, type=int))
        limit = max(1, min(100, request.args.get('limit', 20, type=int)))
        status = request.args.get('status')
        dept_id = request.args.get('department_id', type=int)
        job_id = request.args.get('job_id', type=int)
        dataset_id = request.args.get('dataset_id', type=int)

        result = ApprovalService.list_requests(
            user_id=user_id,
            department_id=dept_id,
            status=status,
            page=page,
            limit=limit,
            job_id=job_id,
            dataset_id=dataset_id
        )

        return jsonify({
            "status": "success",
            "data": result
        }), 200

    except PermissionError as pe:
        db.log_audit_action(
            actor_id=_get_current_user_id(),
            action_name="UnauthorizedListApprovals",
            target_entity="ApprovalRequests",
            details={"error": str(pe)},
            ip_address=_get_client_ip(),
            status="Denied"
        )
        return jsonify({"status": "error", "message": str(pe)}), 403
    except Exception as e:
        print(f"[Get Approvals Error] {e}")
        return jsonify({"status": "error", "message": "Lỗi hệ thống khi lấy danh sách yêu cầu phê duyệt."}), 500


@agent_security_bp.route('/approvals/<int:approval_id>', methods=['GET'])
def get_approval_detail(approval_id):
    """
    API B — Chi tiết yêu cầu phê duyệt.
    GET /api/v1/agent/approvals/<approval_id>
    """
    try:
        user_id = _get_current_user_id()
        if not user_id:
            return jsonify({"status": "error", "message": "Vui lòng đăng nhập để truy cập."}), 401

        detail = ApprovalService.get_request_details(approval_id=approval_id, user_id=user_id)
        return jsonify({
            "status": "success",
            "data": detail
        }), 200

    except PermissionError as pe:
        db.log_audit_action(
            actor_id=_get_current_user_id(),
            action_name="UnauthorizedViewApproval",
            target_entity="ApprovalRequests",
            target_id=str(approval_id),
            details={"error": str(pe)},
            ip_address=_get_client_ip(),
            status="Denied"
        )
        return jsonify({"status": "error", "message": str(pe)}), 403
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 404
    except Exception as e:
        print(f"[Get Approval Detail Error] {e}")
        return jsonify({"status": "error", "message": "Lỗi hệ thống khi lấy thông tin yêu cầu phê duyệt."}), 500


@agent_security_bp.route('/approvals/<int:approval_id>/approve', methods=['POST'])
@agent_security_bp.route('/approvals/approve/<int:approval_id>', methods=['POST'])
@agent_security_bp.route('/approvals/approve/<int:approval_id>/approve', methods=['POST'])
def approve_request(approval_id):
    """
    API C — Phê duyệt yêu cầu.
    POST /api/v1/agent/approvals/<approval_id>/approve
    Body: {"comments": "Đồng ý nhập điểm học kỳ"}
    """
    try:
        user_id = _get_current_user_id()
        if not user_id:
            return jsonify({"status": "error", "message": "Vui lòng đăng nhập."}), 401

        data = request.get_json(silent=True) or {}
        comments = data.get("comments")

        result = ApprovalService.approve_request(
            approval_id=approval_id,
            approver_id=user_id,
            comments=comments,
            client_ip=_get_client_ip()
        )
        return jsonify({
            "status": "success",
            "data": result
        }), 200

    except PermissionError as pe:
        return jsonify({"status": "error", "message": str(pe)}), 403
    except ConcurrencyError as ce:
        return jsonify({"status": "error", "code": "CONCURRENCY_CONFLICT", "message": str(ce)}), 409
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 400
    except Exception as e:
        print(f"[Approve Request Error] {e}")
        return jsonify({"status": "error", "message": "Lỗi hệ thống trong quá trình phê duyệt."}), 500


@agent_security_bp.route('/approvals/<int:approval_id>/reject', methods=['POST'])
@agent_security_bp.route('/approvals/reject/<int:approval_id>', methods=['POST'])
@agent_security_bp.route('/approvals/reject/<int:approval_id>/reject', methods=['POST'])
def reject_request(approval_id):
    """
    API D — Từ chối yêu cầu phê duyệt.
    POST /api/v1/agent/approvals/<approval_id>/reject
    Body: {"reason": "Dữ liệu điểm sai lệch so với đề cương"}
    """
    try:
        user_id = _get_current_user_id()
        if not user_id:
            return jsonify({"status": "error", "message": "Vui lòng đăng nhập."}), 401

        data = request.get_json(silent=True) or {}
        reason = data.get("reason")
        comments = data.get("comments")

        result = ApprovalService.reject_request(
            approval_id=approval_id,
            rejecter_id=user_id,
            reason=reason,
            comments=comments,
            client_ip=_get_client_ip()
        )
        return jsonify({
            "status": "success",
            "data": result
        }), 200

    except PermissionError as pe:
        return jsonify({"status": "error", "message": str(pe)}), 403
    except ConcurrencyError as ce:
        return jsonify({"status": "error", "code": "CONCURRENCY_CONFLICT", "message": str(ce)}), 409
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 400
    except Exception as e:
        print(f"[Reject Request Error] {e}")
        return jsonify({"status": "error", "message": "Lỗi hệ thống khi từ chối yêu cầu phê duyệt."}), 500


@agent_security_bp.route('/approvals/<int:approval_id>/cancel', methods=['POST'])
def cancel_request(approval_id):
    """
    API Hủy yêu cầu phê duyệt (Dành cho người đề nghị hoặc Admin).
    POST /api/v1/agent/approvals/<approval_id>/cancel
    Body: {"reason": "Người đề nghị hủy vì nhập nhầm file"}
    """
    try:
        user_id = _get_current_user_id()
        if not user_id:
            return jsonify({"status": "error", "message": "Vui lòng đăng nhập."}), 401

        data = request.get_json(silent=True) or {}
        reason = data.get("reason")

        result = ApprovalService.cancel_request(
            approval_id=approval_id,
            user_id=user_id,
            reason=reason,
            client_ip=_get_client_ip()
        )
        return jsonify({
            "status": "success",
            "data": result
        }), 200

    except PermissionError as pe:
        return jsonify({"status": "error", "message": str(pe)}), 403
    except ConcurrencyError as ce:
        return jsonify({"status": "error", "code": "CONCURRENCY_CONFLICT", "message": str(ce)}), 409
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 400
    except Exception as e:
        print(f"[Cancel Request Error] {e}")
        return jsonify({"status": "error", "message": "Lỗi hệ thống khi hủy yêu cầu phê duyệt."}), 500


# ══════════════════════════════════════════════════════════════════════════════
# PHẦN 2: API QUẢN LÝ TÁC VỤ PHÒNG BAN (DEPARTMENT TASKS)
# ══════════════════════════════════════════════════════════════════════════════

@agent_security_bp.route('/tasks', methods=['GET'])
def get_tasks():
    """
    Danh sách tác vụ phòng ban có phân quyền và phân trang.
    GET /api/v1/agent/tasks?page=1&limit=20&status=Pending&department_id=1
    """
    try:
        user_id = _get_current_user_id()
        if not user_id:
            return jsonify({"status": "error", "message": "Vui lòng đăng nhập."}), 401

        page = max(1, request.args.get('page', 1, type=int))
        limit = max(1, min(100, request.args.get('limit', 20, type=int)))
        status = request.args.get('status')
        dept_id = request.args.get('department_id', type=int)
        assigned_to = request.args.get('assigned_to', type=int)
        job_id = request.args.get('job_id', type=int)

        result = DepartmentTaskService.list_tasks(
            user_id=user_id,
            department_id=dept_id,
            status=status,
            assigned_to=assigned_to,
            job_id=job_id,
            page=page,
            limit=limit
        )
        return jsonify({"status": "success", "data": result}), 200

    except PermissionError as pe:
        db.log_audit_action(
            actor_id=_get_current_user_id(),
            action_name="UnauthorizedListTasks",
            target_entity="DepartmentTasks",
            details={"error": str(pe)},
            ip_address=_get_client_ip(),
            status="Denied"
        )
        return jsonify({"status": "error", "message": str(pe)}), 403
    except Exception as e:
        print(f"[Get Tasks Error] {e}")
        return jsonify({"status": "error", "message": "Lỗi khi lấy danh sách tác vụ phòng ban."}), 500


@agent_security_bp.route('/tasks/<int:task_id>', methods=['GET'])
def get_task_detail(task_id):
    """
    Chi tiết một tác vụ phòng ban.
    GET /api/v1/agent/tasks/<task_id>
    """
    try:
        user_id = _get_current_user_id()
        if not user_id:
            return jsonify({"status": "error", "message": "Vui lòng đăng nhập."}), 401

        detail = DepartmentTaskService.get_task_details(task_id=task_id, user_id=user_id)
        return jsonify({"status": "success", "data": detail}), 200

    except PermissionError as pe:
        db.log_audit_action(
            actor_id=_get_current_user_id(),
            action_name="UnauthorizedViewTask",
            target_entity="DepartmentTasks",
            target_id=str(task_id),
            details={"error": str(pe)},
            ip_address=_get_client_ip(),
            status="Denied"
        )
        return jsonify({"status": "error", "message": str(pe)}), 403
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 404
    except Exception as e:
        print(f"[Get Task Detail Error] {e}")
        return jsonify({"status": "error", "message": "Lỗi khi xem chi tiết tác vụ phòng ban."}), 500


@agent_security_bp.route('/tasks/<int:task_id>/assign', methods=['POST'])
def assign_task(task_id):
    """
    Phân công tác vụ cho nhân sự trong phòng ban.
    POST /api/v1/agent/tasks/<task_id>/assign
    Body: {"assigned_to": 5}
    """
    try:
        user_id = _get_current_user_id()
        if not user_id:
            return jsonify({"status": "error", "message": "Vui lòng đăng nhập."}), 401

        data = request.get_json(silent=True) or {}
        assignee_id = data.get("assigned_to")
        if not assignee_id:
            return jsonify({"status": "error", "message": "Vui lòng chỉ định người được phân công (assigned_to)."}), 400

        result = DepartmentTaskService.assign_task(
            task_id=task_id,
            caller_id=user_id,
            assignee_id=int(assignee_id),
            client_ip=_get_client_ip()
        )
        return jsonify({"status": "success", "data": result}), 200

    except PermissionError as pe:
        db.log_audit_action(
            actor_id=_get_current_user_id(),
            action_name="UnauthorizedAssignTask",
            target_entity="DepartmentTasks",
            target_id=str(task_id),
            details={"error": str(pe)},
            ip_address=_get_client_ip(),
            status="Denied"
        )
        return jsonify({"status": "error", "message": str(pe)}), 403
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 400
    except Exception as e:
        print(f"[Assign Task Error] {e}")
        return jsonify({"status": "error", "message": "Lỗi khi phân công tác vụ."}), 500


@agent_security_bp.route('/tasks/<int:task_id>/status', methods=['POST'])
def update_task_status(task_id):
    """
    Cập nhật trạng thái tác vụ phòng ban.
    POST /api/v1/agent/tasks/<task_id>/status
    Body: {"status": "InProgress" | "Completed" | "Cancelled"}
    """
    try:
        user_id = _get_current_user_id()
        if not user_id:
            return jsonify({"status": "error", "message": "Vui lòng đăng nhập."}), 401

        data = request.get_json(silent=True) or {}
        new_status = data.get("status")
        if not new_status:
            return jsonify({"status": "error", "message": "Vui lòng chỉ định trạng thái mới (status)."}), 400

        result = DepartmentTaskService.update_task_status(
            task_id=task_id,
            caller_id=user_id,
            new_status=new_status,
            client_ip=_get_client_ip()
        )
        return jsonify({"status": "success", "data": result}), 200

    except PermissionError as pe:
        db.log_audit_action(
            actor_id=_get_current_user_id(),
            action_name="UnauthorizedUpdateTaskStatus",
            target_entity="DepartmentTasks",
            target_id=str(task_id),
            details={"error": str(pe)},
            ip_address=_get_client_ip(),
            status="Denied"
        )
        return jsonify({"status": "error", "message": str(pe)}), 403
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 400
    except Exception as e:
        print(f"[Update Task Status Error] {e}")
        return jsonify({"status": "error", "message": "Lỗi khi cập nhật trạng thái tác vụ."}), 500


@agent_security_bp.route('/tasks/<int:task_id>/generate-reply', methods=['POST'])
def generate_task_public_reply(task_id):
    """
    Sinh bản thảo câu trả lời công khai (Closed-Loop Public Reply Draft)
    để bộ phận Truyền thông/Social Media phản hồi trực tiếp bình luận của người học.
    POST /api/v1/agent/tasks/<task_id>/generate-reply
    Body JSON: {"action_note": "Đã hoàn thành sửa chữa..."}
    """
    try:
        user_id = _get_current_user_id()
        if not user_id:
            return jsonify({"status": "error", "message": "Vui lòng đăng nhập."}), 401

        detail = DepartmentTaskService.get_task_details(task_id=task_id, user_id=user_id)
        if not detail:
            return jsonify({"status": "error", "message": "Không tìm thấy tác vụ."}), 404

        data = request.get_json(silent=True) or {}
        action_note = data.get("action_note", "").strip()

        dept_name = detail.get("DepartmentName") or "Phòng ban chuyên trách"
        task_title = detail.get("TaskTitle") or ""
        task_desc = detail.get("TaskDescription") or ""
        task_status = detail.get("Status") or "InProgress"
        task_priority = detail.get("Priority") or "Medium"

        # Phân cấp mức độ khủng hoảng cho phản hồi công khai (Crisis-Aware Response dùng chung bộ lọc ranh giới từ chuẩn)
        from services.decision_support_agent import (
            DecisionSupportAgent,
            CRISIS_KEYWORDS_RED,
            CRISIS_KEYWORDS_YELLOW,
        )
        is_positive_strength_task = ("phát huy thế mạnh" in task_title.lower() or "lan tỏa thương hiệu" in task_desc.lower())
        combined_text = f"{task_title} {task_desc} {action_note}".lower()
        is_crisis_red = (not is_positive_strength_task) and bool(
            DecisionSupportAgent._match_crisis_keywords(combined_text, CRISIS_KEYWORDS_RED)
        )
        is_crisis_yellow = (not is_positive_strength_task) and (not is_crisis_red) and (
            task_priority == "High" or bool(DecisionSupportAgent._match_crisis_keywords(combined_text, CRISIS_KEYWORDS_YELLOW))
        )

        if is_crisis_red:
            crisis_code = "Cấp 3 - Đỏ"
            crisis_tone_label = "Chính thống & Chuẩn mực Pháp lý (Spokesperson Tone)"
            tone_instructions = """VĂN PHONG CHÍNH THỨC, TRANG NGHIÊM, MINH BẠCH VÀ TUÂN THỦ PHÁP LUẬT:
1. Đại diện Nhà trường ghi nhận thông tin và khẳng định Ban Giám Hiệu đã thành lập Tổ chuyên trách làm rõ sự việc.
2. Cam kết xử lý công tâm, đúng quy chế đào tạo và pháp luật hiện hành.
3. Kêu gọi người học bình tĩnh, chỉ theo dõi các thông báo chính thức tại Cổng thông tin Nhà trường, tránh lan truyền thông tin sai lệch.
4. Cung cấp đường dây nóng của Văn phòng Ban Giám Hiệu để tiếp nhận chứng cứ."""
        elif is_crisis_yellow:
            crisis_code = "Cấp 2 - Vàng"
            crisis_tone_label = "Cầu thị, Thấu cảm & Cam kết Tiến độ (Accountable Tone)"
            tone_instructions = f"""VĂN PHONG CẦU THỊ, ĐỒNG CẢM, LẮNG NGHE VÀ TRÁCH NHIỆM:
1. Gửi lời xin lỗi chân thành về sự bất tiện hoặc trải nghiệm chưa tốt của người học.
2. Thông báo cụ thể rằng {dept_name} đã cử cán bộ trực tiếp kiểm tra và khắc phục sự việc.
3. Nêu rõ kết quả/tiến độ xử lý và cam kết thời gian hoàn thành cụ thể.
4. Cung cấp kênh phản ánh nhanh của {dept_name}."""
        else:
            crisis_code = "Cấp 1 - Xanh"
            crisis_tone_label = "Thân thiện, Nhiệt tình & Hướng dẫn (Guiding Tone)"
            tone_instructions = f"""VĂN PHONG THÂN THIỆN, TẬN TÂM VÀ TRUYỀN CẢM HỨNG:
1. Chào người học thân mật, cảm ơn bạn đã đặt câu hỏi / đóng góp ý kiến.
2. Hướng dẫn chi tiết, rõ ràng các bước thực hiện theo quy chế của Nhà trường.
3. Chúc bạn học tập tốt và luôn sẵn sàng hỗ trợ bất cứ khi nào bạn cần."""

        reply_text = None
        mode = "ai"
        try:
            rotator = db.get_key_rotator()
            prompt = f"""Bạn là chuyên viên quan hệ công chúng (PR/Social Media) của một trường Đại học tại Việt Nam.
Dưới đây là một vấn đề do người học/cộng đồng phản ánh trên mạng xã hội đã được phân công và xử lý bởi phòng ban chuyên môn:
- Phòng ban phụ trách: {dept_name}
- Tiêu đề nhiệm vụ: {task_title}
- Nội dung chỉ đạo & chi tiết: {task_desc}
- Mức độ ưu tiên / Khủng hoảng: {task_priority} ({crisis_code})
- Trạng thái xử lý: {task_status}
- Ghi chú khắc phục thực tế của phòng ban: {action_note or 'Đã tiếp nhận và rà soát xử lý theo quy định'}

YÊU CẦU ĐẶC BIỆT THEO CẤP ĐỘ KHỦNG HOẢNG:
{tone_instructions}

QUY CÁCH PHẢN HỒI:
- Độ dài vừa vặn (80 - 150 từ), phù hợp đăng tải dưới dạng bình luận (comment) công khai trên mạng xã hội.
- Tuyệt đối chỉ xuất ra nội dung câu trả lời bằng tiếng Việt, không kèm giải thích thừa."""

            res = rotator.generate(prompt)
            raw = res.text if hasattr(res, 'text') else str(res)
            if raw and len(raw.strip()) > 20:
                reply_text = raw.strip()
        except Exception as ai_err:
            print(f"[Generate Task Reply] Gemini không khả dụng: {ai_err}, dùng fallback template.")
            mode = "template"

        if not reply_text:
            if is_crisis_red:
                reply_text = (
                    f"Kính gửi các bạn sinh viên và Quý phụ huynh, Nhà trường đã tiếp nhận thông tin phản ánh liên quan đến '{task_title}'. "
                    f"Hiện tại, Ban Giám Hiệu đã chỉ đạo các đơn vị chức năng và {dept_name} khẩn trương rà soát, xác minh toàn diện sự việc theo đúng quy chế hiện hành. "
                    f"Nhà trường luôn đề cao tính minh bạch, kỷ cương và bảo vệ quyền lợi chính đáng của người học. "
                    f"Mọi diễn biến và kết luận chính thức sẽ được công bố trên Cổng thông tin Nhà trường. "
                    f"Mọi thông tin cần cung cấp xin vui lòng liên hệ trực tiếp Văn phòng trường để được hỗ trợ kịp thời."
                )
            elif is_crisis_yellow:
                status_desc = "đã hoàn tất kiểm tra và xử lý triệt để sự cố" if task_status == "Completed" else "đang khẩn trương phối hợp giải quyết dứt điểm"
                action_desc = f" ({action_note})" if action_note else ""
                reply_text = (
                    f"Chào bạn, Ban Biên tập và {dept_name} xin gửi lời cảm ơn chân thành đến bạn vì đã phản ánh kịp thời về vấn đề này. "
                    f"Hiện tại, đội ngũ chuyên môn của Nhà trường {status_desc}{action_desc} để đảm bảo môi trường học tập tốt nhất cho sinh viên. "
                    f"Nếu bạn còn gặp bất kỳ khó khăn nào, đừng ngần ngại nhắn tin cho Fanpage hoặc liên hệ bàn trực của {dept_name} để được hỗ trợ tức thì. "
                    f"Chúc bạn luôn có những trải nghiệm học tập thật tốt tại trường!"
                )
            else:
                reply_text = (
                    f"Chào bạn, cảm ơn bạn đã gửi câu hỏi và ý kiến đóng góp cho Nhà trường. "
                    f"Liên quan đến vấn đề này, {dept_name} đã cập nhật thông tin hướng dẫn chi tiết theo quy định. "
                    f"Nếu cần hỗ trợ thêm bất cứ thông tin nào, bạn có thể liên hệ trực tiếp {dept_name} hoặc gửi tin nhắn để được giải đáp tận tình nhé. "
                    f"Chúc bạn một ngày học tập thật hiệu quả và nhiều niềm vui! ✨"
                )

        return jsonify({
            "status": "success",
            "data": {
                "task_id": task_id,
                "department_name": dept_name,
                "reply_text": reply_text,
                "crisis_code": crisis_code,
                "crisis_tone": crisis_tone_label,
                "mode": mode
            }
        }), 200

    except Exception as e:
        print(f"[Generate Reply Error] {e}")
        return jsonify({"status": "error", "message": f"Lỗi khi sinh câu trả lời: {str(e)}"}), 500


# ══════════════════════════════════════════════════════════════════════════════
# PHẦN 2B: XUẤT BẢN TRẢ LỜI TRỰC TIẾP LÊN MẠNG XÃ HỘI (CLOSED-LOOP PUBLISHER)
# ══════════════════════════════════════════════════════════════════════════════

@agent_security_bp.route('/tasks/<int:task_id>/reply-targets', methods=['GET'])
def get_task_reply_targets(task_id):
    """
    Lấy danh sách bình luận MXH mục tiêu gắn với tác vụ phòng ban,
    lịch sử các bản ghi xuất bản của tác vụ và trạng thái kết nối các kênh (YouTube / Facebook / Sandbox).
    GET /api/v1/agent/tasks/<task_id>/reply-targets
    """
    try:
        user_id = _get_current_user_id()
        if not user_id:
            return jsonify({"status": "error", "message": "Vui lòng đăng nhập."}), 401

        DepartmentTaskService.get_task_details(task_id=task_id, user_id=user_id)
        from services.social_reply_publisher import SocialReplyPublisher

        comments = db.get_candidate_comments_for_task(task_id=task_id, limit=25)
        publishes = db.list_social_reply_publishes(task_id=task_id, limit=20)
        connections = SocialReplyPublisher.get_connection_status()

        return jsonify({
            "status": "success",
            "data": {
                "task_id": task_id,
                "comments": comments,
                "publishes": publishes,
                "connections": connections,
            }
        }), 200
    except PermissionError as e:
        return jsonify({"status": "error", "message": str(e)}), 403
    except ValueError as e:
        return jsonify({"status": "error", "message": str(e)}), 404
    except Exception as e:
        return jsonify({"status": "error", "message": f"Lỗi tải bình luận mục tiêu: {str(e)}"}), 500


@agent_security_bp.route('/tasks/<int:task_id>/reply/submit-approval', methods=['POST'])
def submit_task_social_reply_approval(task_id):
    """
    Gửi bản thảo câu trả lời bình luận MXH sang Trung tâm Kiểm duyệt 4 mắt (ApprovalService).
    POST /api/v1/agent/tasks/<task_id>/reply/submit-approval
    """
    try:
        user_id = _get_current_user_id()
        if not user_id:
            return jsonify({"status": "error", "message": "Vui lòng đăng nhập."}), 401

        payload = request.get_json(silent=True) or {}
        reply_text = (payload.get("reply_text") or "").strip()
        platform = payload.get("platform") or "Sandbox"
        comment_id = payload.get("comment_id")
        if comment_id is not None and str(comment_id).strip() != "":
            try:
                comment_id = int(comment_id)
            except (ValueError, TypeError):
                comment_id = None
        else:
            comment_id = None

        from services.social_reply_publisher import SocialReplyPublisher
        result = SocialReplyPublisher.submit_for_approval(
            task_id=task_id,
            user_id=user_id,
            reply_text=reply_text,
            platform=platform,
            comment_id=comment_id,
            external_comment_id=payload.get("external_comment_id"),
            external_post_id=payload.get("external_post_id"),
            target_author=payload.get("target_author"),
            target_comment_text=payload.get("target_comment_text"),
            target_url=payload.get("target_url"),
            crisis_level=payload.get("crisis_level"),
            client_ip=_get_client_ip(),
        )
        return jsonify({
            "status": "success",
            "message": result.get("message"),
            "data": result,
        }), 200
    except PermissionError as e:
        return jsonify({"status": "error", "message": str(e)}), 403
    except ValueError as e:
        return jsonify({"status": "error", "message": str(e)}), 400
    except Exception as e:
        return jsonify({"status": "error", "message": f"Lỗi gửi duyệt phản hồi MXH: {str(e)}"}), 500


@agent_security_bp.route('/reply-publishes', methods=['GET'])
def list_social_reply_publishes_endpoint():
    """Liệt kê lịch sử các phản hồi đã gửi duyệt / đã xuất bản trực tiếp lên MXH."""
    try:
        user_id = _get_current_user_id()
        if not user_id:
            return jsonify({"status": "error", "message": "Vui lòng đăng nhập."}), 401

        task_id = request.args.get("task_id", type=int)
        status = request.args.get("status", default=None, type=str)
        limit = request.args.get("limit", default=50, type=int)

        items = db.list_social_reply_publishes(task_id=task_id, status=status, limit=limit)
        return jsonify({
            "status": "success",
            "data": {
                "items": items,
                "total": len(items),
            }
        }), 200
    except Exception as e:
        return jsonify({"status": "error", "message": f"Lỗi tải lịch sử xuất bản MXH: {str(e)}"}), 500


@agent_security_bp.route('/reply-publishes/<int:publish_id>/execute', methods=['POST'])
def execute_social_reply_publish_endpoint(publish_id):
    """
    Thực thi đăng trực tiếp câu trả lời lên MXH (YouTube / Facebook Page / Sandbox)
    SAU KHI phiếu phê duyệt 4 mắt đã ở trạng thái Approved.
    POST /api/v1/agent/reply-publishes/<publish_id>/execute
    """
    try:
        user_id = _get_current_user_id()
        if not user_id:
            return jsonify({"status": "error", "message": "Vui lòng đăng nhập."}), 401

        from services.social_reply_publisher import SocialReplyPublisher
        result = SocialReplyPublisher.execute_publish(
            publish_id=publish_id,
            actor_id=user_id,
            client_ip=_get_client_ip(),
        )
        return jsonify({
            "status": "success",
            "message": result.get("message"),
            "data": result,
        }), 200
    except PermissionError as e:
        return jsonify({"status": "error", "message": str(e)}), 403
    except ValueError as e:
        return jsonify({"status": "error", "message": str(e)}), 400
    except RuntimeError as e:
        return jsonify({"status": "error", "message": str(e)}), 502
    except Exception as e:
        return jsonify({"status": "error", "message": f"Lỗi khi đăng bình luận lên MXH: {str(e)}"}), 500


@agent_security_bp.route('/social-publish/status', methods=['GET'])
def get_social_publish_status_endpoint():
    """Trả về trạng thái kết nối các kênh xuất bản MXH (không lộ token)."""
    try:
        user_id = _get_current_user_id()
        if not user_id:
            return jsonify({"status": "error", "message": "Vui lòng đăng nhập."}), 401

        from services.social_reply_publisher import SocialReplyPublisher
        return jsonify({
            "status": "success",
            "data": SocialReplyPublisher.get_connection_status(),
        }), 200
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


@agent_security_bp.route('/social-publish/facebook-config', methods=['POST'])
def save_facebook_publish_config_endpoint():
    """Lưu cấu hình Facebook Page Access Token & Page ID vào SystemConfigs (Chỉ Admin)."""
    try:
        user_id = _get_current_user_id()
        if not user_id:
            return jsonify({"status": "error", "message": "Vui lòng đăng nhập."}), 401
        if not ApprovalService.is_system_admin(user_id):
            return jsonify({"status": "error", "message": "Chỉ Quản trị viên hệ thống mới được cấu hình kênh MXH."}), 403

        payload = request.get_json(silent=True) or {}
        page_token = (payload.get("page_access_token") or "").strip()
        page_id = (payload.get("page_id") or "").strip()
        if not page_token:
            return jsonify({"status": "error", "message": "Vui lòng nhập Facebook Page Access Token hợp lệ."}), 400

        db.set_system_config_value("FB_PAGE_ACCESS_TOKEN", page_token)
        if page_id:
            db.set_system_config_value("FB_PAGE_ID", page_id)

        db.log_audit_action(
            actor_id=user_id,
            department_id=None,
            action_name="ConfigureFacebookPublisher",
            target_entity="SystemConfigs",
            target_id="FB_PAGE_ACCESS_TOKEN",
            details={"page_id": page_id or "unspecified", "token_saved": True},
            ip_address=_get_client_ip(),
            status="Success",
        )
        from services.social_reply_publisher import SocialReplyPublisher
        return jsonify({
            "status": "success",
            "message": "Đã lưu kết nối Facebook Fanpage thành công!",
            "data": SocialReplyPublisher.get_connection_status(),
        }), 200
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


# ══════════════════════════════════════════════════════════════════════════════
# PHẦN 3: API TRUY XUẤT NHẬT KÝ KIỂM TOÁN (AUDIT LOGS - ADMIN ONLY)
# ══════════════════════════════════════════════════════════════════════════════

@agent_security_bp.route('/audit-logs', methods=['GET'])
def get_audit_logs():
    """
    Truy xuất nhật ký kiểm toán hệ thống (Chỉ Quản trị viên hệ thống - Admin).
    GET /api/v1/agent/audit-logs?page=1&limit=50&action_name=ApproveRequest
    """
    try:
        user_id = _get_current_user_id()
        if not user_id:
            return jsonify({"status": "error", "message": "Vui lòng đăng nhập."}), 401

        if not ApprovalService.is_system_admin(user_id):
            db.log_audit_action(
                actor_id=user_id,
                action_name="UnauthorizedAuditLogsAccess",
                target_entity="AuditLogs",
                details={"reason": "Non-admin attempted to access system audit logs"},
                ip_address=_get_client_ip(),
                status="Denied"
            )
            return jsonify({
                "status": "error",
                "message": "Quyền truy cập bị từ chối: Chỉ Quản trị viên hệ thống (Admin) mới có quyền truy cập nhật ký kiểm toán."
            }), 403

        page = max(1, request.args.get('page', 1, type=int))
        limit = max(1, min(100, request.args.get('limit', 50, type=int)))
        dept_id = request.args.get('department_id', type=int)
        action_name = request.args.get('action_name')
        actor_id = request.args.get('actor_id', type=int)
        status = request.args.get('status')

        offset = max(0, (page - 1) * limit)
        data = db.get_audit_logs(
            department_id=dept_id,
            action_name=action_name,
            actor_id=actor_id,
            status=status,
            limit=limit,
            offset=offset
        )

        total = data["total"]
        total_pages = (total + limit - 1) // limit if total > 0 else 1

        # Chuẩn hóa các trường trả về cho giao diện (tránh undefined, --, hoặc thiếu trường)
        formatted_items = []
        for it in data["items"]:
            ts_str = str(it.get("Timestamp")) if it.get("Timestamp") else None
            if ts_str and len(ts_str) > 19 and '.' in ts_str:
                ts_str = ts_str.split('.')[0]

            actor_name = it.get("ActorFullName") or it.get("ActorUsername")
            if not actor_name:
                actor_id = it.get("ActorID")
                actor_name = f"Người dùng #{actor_id}" if actor_id else it.get("ActorType", "Hệ thống")

            item_copy = dict(it)
            item_copy["AuditLogID"] = it.get("AuditID")
            item_copy["AuditID"] = it.get("AuditID")
            item_copy["CreatedAt"] = ts_str or "—"
            item_copy["Timestamp"] = ts_str or "—"
            item_copy["ActorName"] = actor_name
            item_copy["IPAddress"] = it.get("IPAddress") or "—"
            item_copy["TargetEntity"] = it.get("TargetEntity") or "—"
            item_copy["TargetID"] = it.get("TargetID") if it.get("TargetID") is not None else ""
            formatted_items.append(item_copy)

        return jsonify({
            "status": "success",
            "data": {
                "total": total,
                "page": page,
                "limit": limit,
                "total_pages": total_pages,
                "items": formatted_items
            }
        }), 200

    except Exception as e:
        print(f"[Get Audit Logs Error] {e}")
        return jsonify({"status": "error", "message": "Lỗi khi truy xuất nhật ký kiểm toán."}), 500


@agent_security_bp.route('/roles', methods=['GET'])
def get_my_roles():
    """Tra cứu danh sách vai trò hệ thống và phòng ban của người dùng hiện tại"""
    user_id = _get_current_user_id()
    if not user_id:
        return jsonify({"status": "error", "message": "Vui lòng đăng nhập."}), 401

    u = db.get_user_by_id(user_id)
    dept_roles = db.get_user_department_roles(user_id)

    return jsonify({
        "status": "success",
        "data": {
            "user_id": user_id,
            "username": u.get("Username") if u else None,
            "system_role": u.get("Role") if u else None,
            "department_roles": dept_roles
        }
    }), 200


@agent_security_bp.route('/dashboard-stats', methods=['GET'])
def get_dashboard_stats():
    """
    API thống kê tổng quan AI Agent Dashboard theo RBAC thực tế của người dùng.
    GET /api/v1/agent/dashboard-stats
    """
    user_id = session.get('user_id')
    if not user_id:
        return jsonify({"status": "error", "message": "Vui lòng đăng nhập."}), 401

    try:
        stats = db.get_agent_dashboard_stats(user_id)
        return jsonify({
            "status": "success",
            "data": stats
        }), 200
    except Exception as e:
        print(f"[Dashboard Stats Error] {e}")
        return jsonify({"status": "error", "message": "Không thể lấy số liệu thống kê tổng quan."}), 500


@agent_security_bp.route('/departments', methods=['GET'])
def list_departments():
    """
    API danh sách phòng ban phục vụ bộ lọc giao diện.
    GET /api/v1/agent/departments
    """
    try:
        departments = db.get_all_departments(only_active=True)
        return jsonify({
            "status": "success",
            "data": departments
        }), 200
    except Exception as e:
        print(f"[List Departments Error] {e}")
        return jsonify({"status": "error", "message": "Không thể lấy danh sách phòng ban."}), 500
