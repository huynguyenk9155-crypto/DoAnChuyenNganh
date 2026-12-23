# -*- coding: utf-8 -*-
from flask import Blueprint, render_template, session, redirect, url_for, flash, request, jsonify
from datetime import datetime, timedelta
from database import get_connection

admin_bp = Blueprint('admin', __name__)

def get_db_connection():
    return get_connection()

@admin_bp.route('/dashboard') 
def dashboard():
    if session.get('role') != 'Admin':
        flash("Quyền truy cập bị từ chối!", "danger")
        return redirect(url_for('auth.index'))

    conn = get_db_connection()
    cursor = conn.cursor()

    # 1. Danh sách người dùng
    cursor.execute("SELECT UserID, Username, FullName, Email, Role FROM Users")
    users = cursor.fetchall()

    # 2. Danh sách xuất file
    cursor.execute("""
        SELECT f.FileID, f.FileName, u.FullName, f.UploadDate 
        FROM ExcelFiles f JOIN Users u ON f.UserID = u.UserID
    """)
    files = cursor.fetchall()

    # 3. Danh sách phiên chat
    cursor.execute("""
        SELECT s.SessionID, s.SessionTitle, u.FullName, f.FileName, s.StartTime
        FROM ChatSessions s
        JOIN Users u ON s.UserID = u.UserID
        LEFT JOIN ExcelFiles f ON s.FileID = f.FileID
        ORDER BY s.StartTime DESC
    """)
    sessions = cursor.fetchall()

    # 4. Thống kê tổng quan
    cursor.execute("SELECT SUM(TokensUsed) FROM TokenLogs")
    total_tokens = cursor.fetchone()[0] or 0
    
    cursor.execute("SELECT COUNT(*) FROM ChatSessions")
    total_requests = cursor.fetchone()[0] or 0

    # 5. Thống kê token của từng người dùng
    cursor.execute("""
        SELECT 
            u.UserID, 
            u.Username, 
            u.FullName, 
            u.Email, 
            COALESCE(SUM(tl.TokensUsed), 0) AS TotalTokens,
            COUNT(tl.LogID) AS TotalRequests
        FROM Users u
        LEFT JOIN TokenLogs tl ON u.UserID = tl.UserID
        GROUP BY u.UserID, u.Username, u.FullName, u.Email
        ORDER BY TotalTokens DESC
    """)
    user_token_stats = cursor.fetchall()

    conn.close()
    return render_template('admin_dashboard.html', 
                            users=users, files=files, sessions=sessions,
                            total_tokens=total_tokens, total_requests=total_requests,
                            total_users=len(users),
                            user_token_stats=user_token_stats)

@admin_bp.route('/update_role', methods=['POST'])
def update_role():
    if session.get('role') != 'Admin':
        return jsonify({"error": "Forbidden"}), 403
    
    try:
        data = request.json
        user_id = int(data.get('user_id'))
        new_role = data.get('new_role')

        if not user_id or not new_role or new_role not in ['Admin', 'User']:
            return jsonify({"status": "error", "message": "Dữ liệu không hợp lệ"}), 400

        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("UPDATE Users SET Role = ? WHERE UserID = ?", (new_role, user_id))
        conn.commit()
        conn.close()

        return jsonify({"status": "success"})
    except Exception as e:
        print(f"Lỗi update_role: {e}")
        return jsonify({"status": "error", "message": str(e)}), 500
@admin_bp.route('/settings', methods=['GET', 'POST'])
def settings():
    if session.get('role') != 'Admin': return redirect(url_for('auth.index'))
    
    from database import get_all_system_configs
    conn = get_db_connection()
    cursor = conn.cursor()

    if request.method == 'POST':
        config_type = request.form.get('config_type')
        
        def upsert(k, v):
            cursor.execute("SELECT 1 FROM SystemConfigs WHERE ConfigKey = ?", (k,))
            if cursor.fetchone():
                cursor.execute("UPDATE SystemConfigs SET ConfigValue = ? WHERE ConfigKey = ?", (v, k))
            else:
                cursor.execute("INSERT INTO SystemConfigs (ConfigKey, ConfigValue) VALUES (?, ?)", (k, v))
                
        if config_type == 'api_keys':
            api_keys = request.form.get('api_keys', '')
            upsert('APIKeys', api_keys)
            flash("Cập nhật API Keys thành công!", "success")
        else:
            new_prompt = request.form.get('system_prompt', '')
            temperature = request.form.get('temperature', '0.7')
            max_tokens = request.form.get('max_tokens', '2048')
            
            upsert('DefaultPrompt', new_prompt)
            upsert('Temperature', temperature)
            upsert('MaxTokens', max_tokens)
            flash("Cập nhật cấu hình AI thành công!", "success")
        
        conn.commit()

    conn.close()
    configs = get_all_system_configs()
    return render_template('admin_settings.html', configs=configs)

@admin_bp.route('/delete_session/<int:session_id>', methods=['DELETE'])
def delete_session(session_id):
    if session.get('role') != 'Admin': return jsonify({"error": "Forbidden"}), 403
    try:
        import os
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # 1. Lấy thông tin file trước khi xóa session
        cursor.execute("""
            SELECT f.FilePath, f.FileID 
            FROM ChatSessions s
            LEFT JOIN ExcelFiles f ON s.FileID = f.FileID
            WHERE s.SessionID = ?
        """, (session_id,))
        info = cursor.fetchone()
        
        # 2. Xóa Feedbacks trước (FK tham chiếu SessionID)
        cursor.execute("DELETE FROM Feedbacks WHERE SessionID = ?", (session_id,))
        # 3. Xóa Session (ChatMessages sẽ tự xóa nhờ ON DELETE CASCADE)
        cursor.execute("DELETE FROM ChatSessions WHERE SessionID = ?", (session_id,))
        
        if info:
            file_path = info[0]
            file_id = info[1]
            
            if file_id:
                # 3. Xóa bản ghi trong Reports và ExcelFiles
                cursor.execute("DELETE FROM Reports WHERE FileID = ?", (file_id,))
                cursor.execute("DELETE FROM ExcelFiles WHERE FileID = ?", (file_id,))
                
                # 4. Xóa file vật lý trên server
                if file_path and os.path.exists(file_path):
                    try: os.remove(file_path)
                    except: pass
                
                # 5. Xóa biểu đồ
                chart_file = os.path.join(os.getcwd(), 'static', 'charts', f"chart_{file_id}.png")
                if os.path.exists(chart_file):
                    try: os.remove(chart_file)
                    except: pass

        conn.commit()
        conn.close()
        return jsonify({"status": "success", "message": "Đã xóa sạch phiên chat và các tệp liên quan!"})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

# --- CHỨC NĂNG XEM CHI TIẾT PHIÊN CHAT ---
@admin_bp.route('/get_session_chat/<int:session_id>')
def get_session_chat(session_id):
    if session.get('role') != 'Admin': return jsonify({"error": "Forbidden"}), 403
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # 1. Lấy Báo cáo phân tích ban đầu từ bảng Reports
        cursor.execute("SELECT FileID FROM ChatSessions WHERE SessionID = ?", (session_id,))
        file_row = cursor.fetchone()
        
        report_content = None
        if file_row and file_row[0]:
            file_id = file_row[0]
            cursor.execute("SELECT [Content] FROM Reports WHERE FileID = ? ORDER BY CreatedDate DESC", (file_id,))
            report_row = cursor.fetchone()
            if report_row:
                report_content = report_row[0]
                
        # 2. Lấy lịch sử chat
        cursor.execute("SELECT Role, [Content], CreatedAt FROM ChatMessages WHERE SessionID = ? ORDER BY CreatedAt ASC", (session_id,))
        messages = cursor.fetchall()
        conn.close()
        
        chat_data = [{"role": row[0], "content": row[1], "time": str(row[2])} for row in messages]
        return jsonify({
            "report": report_content,
            "chat": chat_data
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# --- CHỨC NĂNG THỐNG KÊ (API) ---
@admin_bp.route('/stats_data')
def stats_data():
    if session.get('role') != 'Admin':
        return jsonify({"error": "Forbidden"}), 403
    
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        # 1. Thống kê người dùng mới trong 7 ngày qua
        user_stats = []
        for i in range(6, -1, -1):
            date_obj = datetime.now() - timedelta(days=i)
            date_str = date_obj.strftime('%Y-%m-%d')
            try:
                # Group by date of CreatedAt (giả định có cột CreatedAt)
                cursor.execute("""
                    SELECT COUNT(*) FROM Users 
                    WHERE CAST(CreatedAt AS DATE) = ?
                """, (date_str,))
                count = cursor.fetchone()[0]
            except:
                count = 0
            user_stats.append({"date": date_obj.strftime('%d/%m'), "count": count})

        # 2. Thống kê trạng thái xử lý file Excel (Success vs Failed)
        cursor.execute("SELECT Status, COUNT(*) FROM ExcelFiles GROUP BY Status")
        file_rows = cursor.fetchall()
        file_stats = [{"status": str(row[0]), "count": row[1]} for row in file_rows]

        conn.close()
        return jsonify({
            "users": user_stats,
            "files": file_stats
        })
    except Exception as e:
        print(f"Lỗi stats_data: {e}")
        return jsonify({"error": str(e)}), 500

def _internal_delete_file(cursor, file_id):
    """Hàm nội bộ để xóa file và dữ liệu liên quan song song (ExcelFiles, IngestionJobs, SocialDatasets và file vật lý)"""
    import os
    from repositories.maintenance_repository import MaintenanceRepository

    cursor.execute("SELECT FilePath FROM ExcelFiles WHERE FileID = ?", (file_id,))
    row = cursor.fetchone()
    if row:
        file_path = row[0]
        cursor.execute("DELETE FROM Reports WHERE FileID = ?", (file_id,))
        # Xóa Feedbacks trước ChatSessions (FK constraint)
        cursor.execute("DELETE FROM Feedbacks WHERE SessionID IN (SELECT SessionID FROM ChatSessions WHERE FileID = ?)", (file_id,))
        cursor.execute("DELETE FROM ChatMessages WHERE SessionID IN (SELECT SessionID FROM ChatSessions WHERE FileID = ?)", (file_id,))
        cursor.execute("DELETE FROM ChatSessions WHERE FileID = ?", (file_id,))
        cursor.execute("DELETE FROM ExcelFiles WHERE FileID = ?", (file_id,))
        # Xóa song song các IngestionJobs & SocialDatasets cùng trỏ tới FilePath này để đồng bộ Chatbot tư vấn
        if file_path:
            MaintenanceRepository.cleanup_records_by_file_path(cursor, file_path)
        if file_path and os.path.exists(file_path):
            try: os.remove(file_path)
            except: pass
        elif file_path:
            MaintenanceRepository.safe_remove_upload_file(file_path)
        chart_file = os.path.join(os.getcwd(), 'static', 'charts', f"chart_{file_id}.png")
        if os.path.exists(chart_file):
            try: os.remove(chart_file)
            except: pass
        return True
    return False

# --- CHỨC NĂNG XÓA FILE HỆ THỐNG ---
@admin_bp.route('/delete_file/<int:file_id>', methods=['DELETE'])
def delete_file(file_id):
    if session.get('role') != 'Admin': return jsonify({"error": "Forbidden"}), 403
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        if _internal_delete_file(cursor, file_id):
            conn.commit()
            conn.close()
            return jsonify({"status": "success", "message": "Đã xóa file thành công!"})
        conn.close()
        return jsonify({"status": "error", "message": "Không tìm thấy file!"}), 404
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

# --- CHỨC NĂNG XÓA NHIỀU FILE ---
@admin_bp.route('/bulk_delete_files', methods=['POST'])
def bulk_delete_files():
    if session.get('role') != 'Admin': return jsonify({"error": "Forbidden"}), 403
    try:
        data = request.json
        file_ids = data.get('file_ids', [])
        if not file_ids:
            return jsonify({"status": "error", "message": "Không có file nào được chọn!"}), 400
        
        conn = get_db_connection()
        cursor = conn.cursor()
        success_count = 0
        for fid in file_ids:
            if _internal_delete_file(cursor, int(fid)):
                success_count += 1
        
        conn.commit()
        conn.close()
        return jsonify({"status": "success", "message": f"Đã xóa thành công {success_count} tệp tin!"})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

# --- Trang quản lý phản hồi của người dùng ---
@admin_bp.route('/feedbacks')
def feedbacks():
    """Trang quản lý phản hồi của người dùng"""
    if session.get('role') != 'Admin':
        return redirect(url_for('auth.index'))
    from database import get_all_feedbacks, get_feedback_stats
    status_filter = request.args.get('status', '')
    all_feedbacks = get_all_feedbacks(status_filter if status_filter else None)
    stats = get_feedback_stats()
    return render_template('admin_feedbacks.html',
                           feedbacks=all_feedbacks,
                           stats=stats,
                           current_filter=status_filter)

@admin_bp.route('/feedback/update/<int:feedback_id>', methods=['POST'])
def update_feedback(feedback_id):
    """Admin cập nhật trạng thái phản hồi"""
    if session.get('role') != 'Admin':
        return jsonify({"error": "Forbidden"}), 403
    data = request.json
    status = data.get('status', 'DaXem')
    admin_note = data.get('admin_note', '')
    from database import update_feedback_status
    ok = update_feedback_status(feedback_id, status, admin_note)
    if ok:
        return jsonify({"status": "success"})
    return jsonify({"status": "error", "message": "Cập nhật thất bại"}), 500

@admin_bp.route('/feedback/delete/<int:feedback_id>', methods=['DELETE'])
def delete_feedback_route(feedback_id):
    """Admin xóa một phản hồi"""
    if session.get('role') != 'Admin':
        return jsonify({"error": "Forbidden"}), 403
    from database import delete_feedback
    ok = delete_feedback(feedback_id)
    if ok:
        return jsonify({"status": "success"})
    return jsonify({"status": "error", "message": "Xuất thất bại"}), 500

@admin_bp.route('/feedback/stats_api')
def feedback_stats_api():
    """API trả về thống kê phản hồi dạng JSON"""
    if session.get('role') != 'Admin':
        return jsonify({"error": "Forbidden"}), 403
    from database import get_feedback_stats
    return jsonify(get_feedback_stats())
