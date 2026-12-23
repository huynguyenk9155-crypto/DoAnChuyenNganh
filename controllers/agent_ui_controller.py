# -*- coding: utf-8 -*-
"""
Controller giao diện Điều hành và Vận hành AI Agent (Giai đoạn 9).
Phục vụ các trang web cho cán bộ nhà trường:
- Dashboard tổng quan số liệu thực tế
- Tiếp nhận và phân loại dữ liệu
- Danh sách và trang chi tiết Job
- Quản lý Connector và giám sát đồng bộ
- Quản lý phê duyệt nghiệp vụ và nhật ký kiểm toán
- Bảo trì và dọn dẹp dữ liệu kiểm thử rác
"""
from flask import Blueprint, render_template, request, session, redirect, url_for, flash, jsonify
import database as db

agent_ui_bp = Blueprint('agent_ui', __name__)

@agent_ui_bp.route('/dashboard')
def dashboard():
    """Trang chủ Trung tâm Điều hành AI Agent"""
    user_id = session.get('user_id')
    if not user_id:
        flash("Vui lòng đăng nhập để truy cập Trung tâm Điều hành AI Agent.", "warning")
        return redirect(url_for('auth.index', next=request.url))

    user = db.get_user_by_id(user_id)
    departments = db.get_all_departments(only_active=True)
    dept_roles = db.get_user_department_roles(user_id)
    is_admin = bool(user and str(user.get("Role", "")).lower() == "admin")

    return render_template(
        'agent_dashboard.html',
        user=user,
        departments=departments,
        dept_roles=dept_roles,
        is_admin=is_admin,
        target_job_id=None
    )

@agent_ui_bp.route('/jobs/<int:job_id>')
def job_detail_view(job_id):
    """Trang xem chi tiết một Job trên Dashboard"""
    user_id = session.get('user_id')
    if not user_id:
        flash("Vui lòng đăng nhập để truy cập chi tiết phiên xử lý.", "warning")
        return redirect(url_for('auth.index', next=request.url))

    user = db.get_user_by_id(user_id)
    departments = db.get_all_departments(only_active=True)
    dept_roles = db.get_user_department_roles(user_id)
    is_admin = bool(user and str(user.get("Role", "")).lower() == "admin")

    return render_template(
        'agent_dashboard.html',
        user=user,
        departments=departments,
        dept_roles=dept_roles,
        is_admin=is_admin,
        target_job_id=job_id
    )

@agent_ui_bp.route('/api/stats', methods=['GET'])
def api_stats():
    """Alias cho API thống kê tổng quan"""
    user_id = session.get('user_id')
    if not user_id:
        return jsonify({"status": "error", "message": "Vui lòng đăng nhập."}), 401
    try:
        stats = db.get_agent_dashboard_stats(user_id)
        return jsonify({"status": "success", "data": stats}), 200
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@agent_ui_bp.route('/api/departments', methods=['GET'])
def api_departments():
    """Alias cho API phòng ban"""
    try:
        departments = db.get_all_departments(only_active=True)
        return jsonify({"status": "success", "data": departments}), 200
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@agent_ui_bp.route('/api/maintenance/cleanup-preview', methods=['GET'])
@agent_ui_bp.route('/maintenance/cleanup-preview', methods=['GET'])
def api_cleanup_preview():
    """Lấy số lượng dữ liệu kiểm thử rác dự kiến dọn dẹp"""
    user_id = session.get('user_id')
    if not user_id:
        return jsonify({"status": "error", "message": "Vui lòng đăng nhập."}), 401
    user = db.get_user_by_id(user_id)
    is_admin = bool(user and str(user.get("Role", "")).lower() == "admin")
    if not is_admin:
        return jsonify({"status": "error", "message": "Chỉ Quản trị viên hệ thống mới có quyền dọn dẹp dữ liệu."}), 403

    try:
        preview = db.get_database_cleanup_preview()
        return jsonify({"status": "success", "data": preview}), 200
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@agent_ui_bp.route('/api/maintenance/purge-test-data', methods=['POST'])
@agent_ui_bp.route('/maintenance/purge-test-data', methods=['POST'])
def api_purge_test_data():
    """Thực thi dọn dẹp dữ liệu kiểm thử rác"""
    user_id = session.get('user_id')
    if not user_id:
        return jsonify({"status": "error", "message": "Vui lòng đăng nhập."}), 401
    user = db.get_user_by_id(user_id)
    is_admin = bool(user and str(user.get("Role", "")).lower() == "admin")
    if not is_admin:
        return jsonify({"status": "error", "message": "Chỉ Quản trị viên hệ thống mới có quyền dọn dẹp dữ liệu."}), 403

    req_data = request.get_json(silent=True) or {}
    mode = req_data.get('mode', 'keep_latest')
    if mode not in ['keep_latest', 'full_clean']:
        mode = 'keep_latest'

    try:
        result = db.purge_test_data(mode=mode, user_id=user_id, ip_address=request.remote_addr)
        if result.get("status") == "success":
            return jsonify({
                "status": "success",
                "message": "Dọn dẹp dữ liệu kiểm thử thành công! Dashboard đã được tinh gọn.",
                "data": result.get("data")
            }), 200
        else:
            return jsonify({
                "status": "error",
                "message": result.get("message", "Lỗi trong quá trình dọn dẹp.")
            }), 500
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500
