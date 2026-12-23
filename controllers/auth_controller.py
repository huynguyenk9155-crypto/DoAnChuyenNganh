from flask import Blueprint, render_template, request, redirect, url_for, session, flash
from authlib.integrations.flask_client import OAuth
from urllib.parse import urlparse
import secrets
import time
import database as db
import os
from dotenv import load_dotenv

load_dotenv()

auth_bp = Blueprint('auth', __name__)

# --- CẤU HÌNH GOOGLE OAUTH ---
oauth = OAuth()
google = oauth.register(
    name='google',
    client_id=os.getenv("GOOGLE_CLIENT_ID"),
    client_secret=os.getenv("GOOGLE_CLIENT_SECRET"),
    server_metadata_url='https://accounts.google.com/.well-known/openid-configuration',
    client_kwargs={'scope': 'openid email profile'}
)


def _is_safe_redirect_url(target: str) -> bool:
    """Chỉ cho phép chuyển hướng nội bộ cùng origin để chống Open Redirect."""
    if not target or not isinstance(target, str):
        return False
    parsed = urlparse(target.strip())
    return not parsed.scheme and not parsed.netloc and target.strip().startswith('/') and not target.strip().startswith('//')

@auth_bp.route('/')
def index():
    return render_template('index.html')

# --- ĐĂNG KÝ / ĐĂNG NHẬP TRUYỀN THỐNG ---
@auth_bp.route('/register', methods=['POST'])
def register():
    fullname = request.form.get('username')
    email = request.form.get('email')
    password = request.form.get('password')
    username = email.split('@')[0]
    try:
        db.register_user(username, password, fullname, email)
        flash("Đăng ký thành công! Vui lòng đăng nhập.", "success")
        return redirect(url_for('auth.index'))
    except Exception as e:
        flash(f"Lỗi đăng ký: {str(e)}", "danger")
        return redirect(url_for('auth.index'))

@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')
        raw_next = request.form.get('next')
        next_url = raw_next if _is_safe_redirect_url(raw_next) else url_for('agent_ui.dashboard')
        
        user = db.check_login(email, password)
        if user:
            session['user_id'] = user[0] 
            session['username'] = user[2] # Cột FullName (index 2 trong tuple)
            session['role'] = user[3]     # Cột Role (index 3 trong tuple)
            return redirect(next_url)
        
        flash("Sai tài khoản hoặc mật khẩu!", "danger")
        return redirect(url_for('auth.index', next=next_url))
    
    # Nếu là GET (ví dụ từ link share redirect sang), chuyển về trang chủ và giữ tham số next
    raw_next = request.args.get('next')
    safe_next = raw_next if _is_safe_redirect_url(raw_next) else None
    return redirect(url_for('auth.index', next=safe_next))

# --- LOGIC ĐĂNG NHẬP GOOGLE & KẾT NỐI SQL ---

@auth_bp.route('/login/google')
def google_login():
    next_url = request.args.get('next')
    if next_url:
        session['next_url'] = next_url
    redirect_uri = 'http://127.0.0.1:5000/google/callback' 
    return google.authorize_redirect(redirect_uri)

@auth_bp.route('/google/callback')
def google_callback():
    token = google.authorize_access_token()
    user_info = google.get('https://openidconnect.googleapis.com/v1/userinfo').json()
    
    if user_info:
        google_id = user_info.get('sub')
        email = user_info.get('email')
        fullname = user_info.get('name')
        picture = user_info.get('picture')

        # 1. Tìm trong bảng Users trước (dựa trên email)
        user = db.get_user_by_email(email)
        
        if not user:
            # Nếu chưa có account trong bảng Users -> Đăng ký mới
            username = email.split('@')[0]
            db.register_user(username, 'GOOGLE', fullname, email)
            # Lấy lại thông tin sau khi đăng ký để có UserID
            user = db.get_user_by_email(email)
            
            # Sau đó mới liên kết bảng GoogleAccounts
            db.link_google_account(google_id, user[0], email, picture)
        else:
            # Nếu đã có account Users, kiểm tra xem đã link GoogleAccounts chưa
            g_account = db.get_user_by_google_id(google_id)
            if not g_account:
                # Nếu chưa link thì link ngay để lần sau login nhanh hơn
                db.link_google_account(google_id, user[0], email, picture)

        # 2. Quan trọng nhất: Lưu UserID của bảng Users vào session
        # Điều này giúp các bảng ExcelFiles, ChatSessions (hình 12, 13) không bị lỗi Foreign Key
        session['user_id'] = user[0]   # ID từ bảng Users
        session['username'] = user[3] # FullName từ bảng Users
        session['avatar'] = picture
        
        # 3. Đăng nhập thành công, chuyển hướng về trang yêu cầu (nếu có)
        raw_next = session.pop('next_url', None)
        next_url = raw_next if _is_safe_redirect_url(raw_next) else url_for('agent_ui.dashboard')
        return redirect(next_url)
    
@auth_bp.route('/forgot-password', methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'POST':
        email = (request.form.get('email') or '').strip()
        user = db.get_user_by_email(email)
        
        if user:
            otp_code = f"{secrets.randbelow(1000000):06d}"
            session['pwd_reset'] = {
                'email': email,
                'otp': otp_code,
                'expires_at': time.time() + 600,  # 10 phút
                'attempts': 0
            }
            # Ghi OTP vào log server (hoặc gửi SMTP nếu có cấu hình SMTP_HOST)
            print(f"[Auth Security] OTP khoi phuc mat khau cho {email}: {otp_code} (hieu luc 10 phut)")
            flash("Mã OTP 6 chữ số đã được khởi tạo (hiệu lực 10 phút). Kiểm tra email hoặc log máy chủ để lấy mã OTP.", "info")
            return redirect(url_for('auth.reset_password', email=email))
        else:
            flash("Email không tồn tại trong hệ thống!", "danger")
            
    return render_template('forgot_password.html')

@auth_bp.route('/reset-password/<email>', methods=['GET', 'POST'])
def reset_password(email):
    reset_data = session.get('pwd_reset')
    if not reset_data or reset_data.get('email') != email:
        flash("Phiên đặt lại mật khẩu không hợp lệ hoặc chưa yêu cầu OTP.", "danger")
        return redirect(url_for('auth.forgot_password'))

    if time.time() > reset_data.get('expires_at', 0):
        session.pop('pwd_reset', None)
        flash("Mã OTP đã hết hạn. Vui lòng yêu cầu lại.", "danger")
        return redirect(url_for('auth.forgot_password'))

    if request.method == 'POST':
        otp_input = (request.form.get('otp') or '').strip()
        new_password = request.form.get('password') or ''
        confirm_password = request.form.get('confirm_password') or ''

        if not secrets.compare_digest(otp_input, str(reset_data.get('otp', ''))):
            reset_data['attempts'] = reset_data.get('attempts', 0) + 1
            session['pwd_reset'] = reset_data
            if reset_data['attempts'] >= 5:
                session.pop('pwd_reset', None)
                flash("Bạn đã nhập sai OTP quá 5 lần. Vui lòng yêu cầu mã mới.", "danger")
                return redirect(url_for('auth.forgot_password'))
            flash("Mã OTP không chính xác!", "danger")
            return render_template('reset_password.html', email=email)

        if len(new_password) < 6:
            flash("Mật khẩu mới phải có ít nhất 6 ký tự!", "danger")
            return render_template('reset_password.html', email=email)

        if new_password != confirm_password:
            flash("Mật khẩu xác nhận không khớp!", "danger")
            return render_template('reset_password.html', email=email)
        
        # Cập nhật mật khẩu và hủy phiên OTP ngay lập tức
        db.update_user_password(email, new_password)
        session.pop('pwd_reset', None)
        flash("Đổi mật khẩu thành công! Vui lòng đăng nhập lại.", "success")
        return redirect(url_for('auth.index'))
        
    return render_template('reset_password.html', email=email)
   
@auth_bp.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('auth.index'))