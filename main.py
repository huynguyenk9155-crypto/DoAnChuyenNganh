import sys
import io
import os

# ── BẮT BUỘC UTF-8 CHO TOÀN BỘ OUTPUT (fix lỗi charmap trên Windows) ────────
# Windows mặc định dùng cp1252 cho stdout/stderr → crash khi print tiếng Việt.
# Phải đặt TRƯỚC tất cả các import khác.
os.environ.setdefault('PYTHONIOENCODING', 'utf-8')
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
if hasattr(sys.stderr, 'reconfigure'):
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
# Fallback cho môi trường không hỗ trợ reconfigure
else:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

from flask import Flask
from controllers.auth_controller import auth_bp, oauth  
from controllers.ai_controller import ai_bp
from controllers.api_controller import api_bp
from controllers.admin_controller import admin_bp
from controllers.social_controller import social_bp
from controllers.agent_ingestion_controller import agent_ingestion_bp
from controllers.agent_security_controller import agent_security_bp
from controllers.agent_gateway_controller import agent_gateway_bp
from controllers.agent_ui_controller import agent_ui_bp
from database import init_db_schema

# Tự động cập nhật cấu trúc database (nếu cần)
init_db_schema()
print("App starting - main.py")


import os, hashlib
app = Flask(__name__, 
            static_folder='static',
            static_url_path='/static')

app.config['MAX_CONTENT_LENGTH'] = 2 * 1024 * 1024 * 1024  # 2GB

app.secret_key = os.getenv("FLASK_SECRET_KEY", "fallback_dev_key_change_in_production")

# Đảm bảo JSON trả về là tiếng Việt chuẩn (không bị mã hóa \uXXXX)
app.config['JSON_AS_ASCII'] = False

from datetime import timedelta
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(days=7)
app.config['SESSION_PERMANENT'] = True

# ── Cache-Busting tự động cho static files ────────────────────────────────────
# Mỗi khi sửa JS/CSS, file mtime thay đổi → hash mới → browser tải file mới
def _asset_hash(relative_path: str) -> str:
    """Tạo hash 8-ký-tự từ mtime của file để busting browser cache."""
    try:
        full_path = os.path.join(app.static_folder, relative_path)
        mtime = os.path.getmtime(full_path)
        return hashlib.md5(str(mtime).encode()).hexdigest()[:8]
    except Exception:
        return 'v1'

@app.context_processor
def inject_asset_version():
    """Inject hàm asset_version() vào tất cả Jinja templates."""
    return dict(asset_version=_asset_hash)

@app.after_request
def enforce_utf8_charset(response):
    """Bắt buộc mọi phản hồi (HTML/JSON) đều phải có charset=utf-8 ở HTTP Header"""
    content_type = response.headers.get('Content-Type', '')
    if content_type and 'charset' not in content_type.lower():
        response.headers['Content-Type'] = f"{content_type}; charset=utf-8"
    return response

# --- KHỞI TẠO OAUTH ---
# Dòng này cực kỳ quan trọng để kết nối thư viện Authlib với ứng dụng Flask của Hùng
oauth.init_app(app)

# Đăng ký các Blueprint (Controller)
# Lưu ý: Nếu trang chủ là trang đăng nhập, ta để url_prefix của auth là '/'
app.register_blueprint(auth_bp, url_prefix='/')
app.register_blueprint(ai_bp, url_prefix='/ai')
app.register_blueprint(api_bp, url_prefix='/api/v1')
app.register_blueprint(admin_bp, url_prefix='/admin')
app.register_blueprint(social_bp, url_prefix='/api/v1/social')
app.register_blueprint(agent_ingestion_bp, url_prefix='/api/v1/agent/ingestion')
app.register_blueprint(agent_security_bp, url_prefix='/api/v1/agent')
app.register_blueprint(agent_gateway_bp, url_prefix='/api/v1/agent')
app.register_blueprint(agent_ui_bp, url_prefix='/agent')

if __name__ == '__main__':
    import socket
    port = int(os.getenv("PORT", 5000))
    def is_port_in_use(p):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            return s.connect_ex(('127.0.0.1', p)) == 0
    if is_port_in_use(port):
        print(f"[CẢNH BÁO] Cổng {port} đang bị ứng dụng khác chiếm dụng (ví dụ: GiMATE AI).")
        port = 5001
        print(f"-> Tự động chuyển sang cổng dự phòng: http://127.0.0.1:{port}")
    else:
        print(f"Do an dang chay tai: http://127.0.0.1:{port}")

    # Khởi chạy bộ lập lịch quét nguồn trực tiếp (Live Source Connectors) trong worker chính
    from services.live_source_scheduler import LiveSourceScheduler
    LiveSourceScheduler.start_if_needed(debug_mode=True)

    # Sử dụng reloader_type='stat' để tránh loop restart khi lưu biểu đồ trên Windows
    debug_mode = os.getenv("FLASK_DEBUG", "true").lower() == "true"
    app.run(debug=debug_mode, port=port, use_reloader=debug_mode, reloader_type='stat')