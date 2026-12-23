# -*- coding: utf-8 -*-
"""
Kiểm thử Bảo mật Kiểm soát Truy cập & Khôi phục Mật khẩu (Security Hardening Tests).
Xác minh:
1. Toàn bộ API Controller nhạy cảm từ chối HTTP 401 khi không có session đăng nhập (chống Auth Bypass).
2. Hàm _is_admin() trong social_controller trả về False khi có lỗi (chống Fail-Open Privilege Escalation).
3. Chức năng đặt lại mật khẩu /reset-password/<email> từ chối truy cập nếu chưa xác thực OTP hợp lệ.
4. Ngăn chặn Open Redirect trên tham số ?next= khi đăng nhập.
"""

import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from main import app
from controllers.social_controller import _is_admin
from controllers.auth_controller import _is_safe_redirect_url


class TestSecurityHardening(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_unauthenticated_api_endpoints_return_401(self):
        """Không có session cookie -> tất cả API Agent/Social phải trả về 401, không fallback Admin ID 1."""
        endpoints = [
            ("GET", "/api/v1/agent/approvals"),
            ("GET", "/api/v1/agent/tasks"),
            ("GET", "/api/v1/agent/connectors"),
            ("GET", "/api/v1/agent/ingestion/jobs"),
            ("GET", "/api/v1/agent/ingestion/chat/files"),
            ("GET", "/api/v1/social/datasets"),
            ("POST", "/api/v1/social/playground/analyze"),
        ]
        for method, path in endpoints:
            with self.subTest(method=method, path=path):
                res = self.client.open(path, method=method)
                self.assertEqual(res.status_code, 401, f"{method} {path} must return 401 when unauthenticated")

    @patch("controllers.social_controller.db.get_user_by_id", side_effect=RuntimeError("DB timeout"))
    def test_social_is_admin_fails_closed_on_error(self, _mock_db):
        """_is_admin() phải trả về False (fail-closed) khi truy vấn DB gặp lỗi."""
        with app.test_request_context("/"):
            self.assertFalse(_is_admin(999))
            self.assertFalse(_is_admin(None))

    def test_reset_password_blocks_direct_access_without_otp(self):
        """Truy cập trực tiếp /reset-password/<email> khi chưa qua bước OTP phải bị từ chối/chuyển hướng."""
        res = self.client.post(
            "/reset-password/admin@example.com",
            data={"otp": "000000", "password": "hacked123", "confirm_password": "hacked123"},
            follow_redirects=False,
        )
        self.assertEqual(res.status_code, 302)
        self.assertIn("/forgot-password", res.headers.get("Location", ""))

    @patch("controllers.auth_controller.db.update_user_password")
    def test_reset_password_rejects_wrong_otp(self, mock_update):
        """Cung cấp sai mã OTP không được phép gọi update_user_password."""
        with self.client.session_transaction() as sess:
            sess["pwd_reset"] = {
                "email": "user@example.com",
                "otp": "654321",
                "expires_at": 9999999999.0,
                "attempts": 0,
            }
        res = self.client.post(
            "/reset-password/user@example.com",
            data={"otp": "111111", "password": "newpass123", "confirm_password": "newpass123"},
        )
        self.assertEqual(res.status_code, 200)
        mock_update.assert_not_called()

    @patch("controllers.auth_controller.db.update_user_password")
    def test_reset_password_succeeds_with_valid_otp(self, mock_update):
        """Cung cấp đúng mã OTP cho phép đổi mật khẩu và xóa phiên OTP."""
        with self.client.session_transaction() as sess:
            sess["pwd_reset"] = {
                "email": "user@example.com",
                "otp": "654321",
                "expires_at": 9999999999.0,
                "attempts": 0,
            }
        res = self.client.post(
            "/reset-password/user@example.com",
            data={"otp": "654321", "password": "newpass123", "confirm_password": "newpass123"},
            follow_redirects=False,
        )
        self.assertEqual(res.status_code, 302)
        mock_update.assert_called_once_with("user@example.com", "newpass123")

    def test_safe_redirect_url_blocks_open_redirect(self):
        """Chặn URL chuyển hướng ra tên miền ngoài."""
        self.assertTrue(_is_safe_redirect_url("/agent/dashboard"))
        self.assertTrue(_is_safe_redirect_url("/ai/dashboard?tab=1"))
        self.assertFalse(_is_safe_redirect_url("https://evil.example.com"))
        self.assertFalse(_is_safe_redirect_url("//evil.example.com"))
        self.assertFalse(_is_safe_redirect_url(""))


if __name__ == "__main__":
    unittest.main()
