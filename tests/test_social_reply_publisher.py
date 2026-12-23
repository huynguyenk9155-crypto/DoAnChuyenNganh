# -*- coding: utf-8 -*-
"""
Bộ kiểm thử tự động cho chức năng AI Agent trả lời trực tiếp bình luận lên Mạng xã hội
(SocialReplyPublisher: YouTube Data API v3, Facebook Fanpage Graph API, Sandbox, PII Guardrail,
Phê duyệt 4 mắt, Chống đăng trùng Idempotency, và YouTube OAuth 2.0).
"""

import os
import unittest
from unittest.mock import patch, MagicMock

from services.social_reply_publisher import (
    SocialReplyPublisher,
    YouTubeReplyAdapter,
    FacebookPageReplyAdapter,
    SandboxReplyAdapter,
    scan_reply_safety,
    build_reply_idempotency_key,
    STATUS_PUBLISH_PENDING,
    STATUS_PUBLISH_APPROVED,
    STATUS_PUBLISH_PUBLISHED,
)


class TestSocialReplySafetyAndAdapters(unittest.TestCase):
    """Kiểm thử bộ lọc an toàn PII và các Adapter nền tảng MXH (offline, mocked HTTP)."""

    def test_pii_guardrail_blocks_sensitive_personal_info(self):
        """TC-01: Chặn rò rỉ SĐT cá nhân, CCCD 12 số và email cá nhân trước khi đăng công khai."""
        ok_phone, v_phone = scan_reply_safety("Chào bạn, hãy gọi trực tiếp cho cán bộ qua số 0912345678 để xử lý nhé.")
        self.assertFalse(ok_phone)
        self.assertTrue(any("điện thoại" in v.lower() for v in v_phone))

        ok_cccd, v_cccd = scan_reply_safety("Nhà trường xác nhận hồ sơ CCCD số 001099012345 của bạn đã duyệt.")
        self.assertFalse(ok_cccd)
        self.assertTrue(any("cccd" in v.lower() for v in v_cccd))

        ok_email, v_email = scan_reply_safety("Bạn gửi biên lai qua email cá nhân nguyenvana@gmail.com giúp mình.")
        self.assertFalse(ok_email)
        self.assertTrue(any("email cá nhân" in v.lower() for v in v_email))

        # Nội dung chính thống của nhà trường (.edu.vn) phải được cho phép
        ok_clean, v_clean = scan_reply_safety(
            "Chào bạn, Phòng Đào tạo đã kiểm tra và khắc phục sự cố. "
            "Mọi thắc mắc vui lòng gửi về ctsv@university.edu.vn hoặc Cổng thông tin sinh viên."
        )
        self.assertTrue(ok_clean, f"Không ngờ bị chặn: {v_clean}")

    def test_idempotency_key_is_deterministic(self):
        """TC-02: Khóa IdempotencyKey nhất quán bất kể khoảng trắng/chữ hoa thường."""
        k1 = build_reply_idempotency_key(12, "YouTube", "UgwABC123", "Chào   bạn, đã xử lý xong!")
        k2 = build_reply_idempotency_key(12, "YouTube", "UgwABC123", "  chào bạn, đã xử lý xong! ")
        k3 = build_reply_idempotency_key(12, "YouTube", "UgwOTHER9", "Chào bạn, đã xử lý xong!")
        self.assertEqual(k1, k2)
        self.assertNotEqual(k1, k3)

    @patch("services.social_reply_publisher.db.set_system_config_value")
    @patch("services.social_reply_publisher.YouTubeReplyAdapter._get_credentials")
    @patch("services.social_reply_publisher.requests.post")
    def test_youtube_adapter_publishes_reply_and_refreshes_on_401(self, mock_post, mock_creds, mock_set_cfg):
        """TC-03: YouTubeReplyAdapter tự động refresh token khi gặp 401 và đăng trả lời vào đúng parentId."""
        mock_creds.return_value = {
            "client_id": "cid-123",
            "client_secret": "csec-secret-999",
            "refresh_token": "rtok-secret-888",
            "access_token": "expired-token-111",
        }
        resp_401 = MagicMock(status_code=401, text="Unauthorized")
        resp_refresh = MagicMock(status_code=200)
        resp_refresh.json.return_value = {"access_token": "fresh-token-222"}
        resp_200 = MagicMock(status_code=200)
        resp_200.json.return_value = {"id": "UgwReplyID999"}
        mock_post.side_effect = [resp_401, resp_refresh, resp_200]

        adapter = YouTubeReplyAdapter()
        res = adapter.publish_reply(
            reply_text="Chào bạn, Nhà trường đã kiểm tra và sửa xong máy lạnh phòng B302.",
            external_comment_id="UgwParentComment123",
            external_post_id="yt_dQw4w9WgXcQ",
            target_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        )

        self.assertEqual(res["published_reply_id"], "UgwReplyID999")
        self.assertEqual(res["published_url"], "https://www.youtube.com/watch?v=dQw4w9WgXcQ&lc=UgwReplyID999")
        self.assertEqual(res["mode"], "live_youtube")
        mock_set_cfg.assert_called_with("YOUTUBE_OAUTH_ACCESS_TOKEN", "fresh-token-222")

        # Xác minh payload gọi lần cuối đúng parentId & textOriginal
        last_call = mock_post.call_args_list[-1]
        self.assertIn("youtube/v3/comments", last_call.args[0])
        self.assertEqual(last_call.kwargs["json"]["snippet"]["parentId"], "UgwParentComment123")

    @patch("services.social_reply_publisher.FacebookPageReplyAdapter._get_page_token")
    @patch("services.social_reply_publisher.requests.post")
    def test_facebook_page_adapter_publishes_and_masks_secret_on_error(self, mock_post, mock_token):
        """TC-04: FacebookPageReplyAdapter đăng qua Meta Graph API và che token nếu lỗi."""
        secret_tok = "EAAGm0PX4ZCpsSecretToken123456"
        mock_token.return_value = secret_tok

        ok_resp = MagicMock(status_code=200)
        ok_resp.json.return_value = {
            "id": "111222333_444555666",
            "permalink_url": "https://www.facebook.com/111222333/posts/444555666",
        }
        mock_post.return_value = ok_resp

        adapter = FacebookPageReplyAdapter()
        res = adapter.publish_reply(
            reply_text="Cảm ơn bạn đã phản ánh, phòng CSVC đã xử lý hoàn tất.",
            external_comment_id="111222333_999888777",
        )
        self.assertEqual(res["published_reply_id"], "111222333_444555666")
        self.assertIn("facebook.com", res["published_url"])

        # Kiểm tra che token khi lỗi HTTP 400
        err_resp = MagicMock(status_code=400, text=f"Invalid OAuth access_token={secret_tok}")
        mock_post.return_value = err_resp
        with self.assertRaises(RuntimeError) as ctx:
            adapter.publish_reply(
                reply_text="Cảm ơn bạn đã phản ánh, phòng CSVC đã xử lý hoàn tất.",
                external_comment_id="111222333_999888777",
            )
        self.assertNotIn(secret_tok, str(ctx.exception))
        self.assertIn("***MASKED***", str(ctx.exception))

    def test_sandbox_adapter_works_offline(self):
        """TC-05: SandboxReplyAdapter hoạt động hoàn toàn offline cho file CSV/Demo."""
        adapter = SandboxReplyAdapter()
        res = adapter.publish_reply(
            reply_text="Chào bạn, Phòng Đào tạo đã cập nhật thông tin trên cổng sinh viên.",
            external_comment_id="csv_row_12",
        )
        self.assertTrue(res["published_reply_id"].startswith("sbx_"))
        self.assertEqual(res["mode"], "sandbox")


class TestSocialReplyFourEyesWorkflow(unittest.TestCase):
    """Kiểm thử vòng đời bắt buộc Phê duyệt 4 mắt & Chống đăng trùng Idempotency."""

    @patch("services.social_reply_publisher.db.log_audit_action")
    @patch("services.social_reply_publisher.db.get_approval_request")
    @patch("services.social_reply_publisher.ApprovalService.is_system_admin", return_value=True)
    @patch("services.social_reply_publisher.db.get_social_reply_publish")
    def test_execute_blocks_unapproved_publish(self, mock_get_pub, _mock_admin, mock_get_appr, mock_audit):
        """TC-06: Chặn tuyệt đối xuất bản nếu ApprovalRequest vẫn đang Pending (chưa duyệt 4 mắt)."""
        mock_get_pub.return_value = {
            "PublishID": 55,
            "TaskID": 10,
            "DepartmentID": 2,
            "ApprovalID": 77,
            "Platform": "YouTube",
            "Status": STATUS_PUBLISH_PENDING,
            "ReplyText": "Chào bạn, Nhà trường đã tiếp nhận và đang kiểm tra phản ánh.",
        }
        mock_get_appr.return_value = {"ApprovalID": 77, "Status": "Pending"}

        with self.assertRaises(PermissionError) as ctx:
            SocialReplyPublisher.execute_publish(publish_id=55, actor_id=1, client_ip="127.0.0.1")

        self.assertIn("Phê duyệt 4 mắt", str(ctx.exception))
        mock_audit.assert_called_once()
        self.assertEqual(mock_audit.call_args.kwargs["action_name"], "BlockedUnapprovedSocialPublish")

    @patch("services.social_reply_publisher.db.log_audit_action")
    @patch("services.social_reply_publisher.db.update_social_reply_publish_status", return_value=True)
    @patch("services.social_reply_publisher.db.get_approval_request")
    @patch("services.social_reply_publisher.ApprovalService.is_system_admin", return_value=True)
    @patch("services.social_reply_publisher.db.get_social_reply_publish")
    def test_execute_approved_sandbox_and_idempotent_replay(
        self, mock_get_pub, _mock_admin, mock_get_appr, mock_upd, mock_audit
    ):
        """TC-07: Đăng thành công sau khi duyệt 4 mắt và không đăng lại khi gọi lặp (Idempotency)."""
        mock_get_pub.return_value = {
            "PublishID": 88,
            "TaskID": 11,
            "DepartmentID": 3,
            "ApprovalID": 99,
            "Platform": "Sandbox",
            "ExternalCommentID": "cmt_demo_1",
            "Status": STATUS_PUBLISH_APPROVED,
            "ReplyText": "Chào bạn, Phòng Công tác Sinh viên đã hỗ trợ giải quyết xong yêu cầu của bạn.",
        }
        mock_get_appr.return_value = {"ApprovalID": 99, "Status": "Approved"}

        res1 = SocialReplyPublisher.execute_publish(publish_id=88, actor_id=1, client_ip="127.0.0.1")
        self.assertEqual(res1["status"], STATUS_PUBLISH_PUBLISHED)
        self.assertFalse(res1["already_published"])
        self.assertTrue(res1["published_reply_id"].startswith("sbx_"))

        # Giả lập lần gọi thứ 2 khi bản ghi đã ở trạng thái Published -> Idempotent Replay
        mock_get_pub.return_value = {
            **mock_get_pub.return_value,
            "Status": STATUS_PUBLISH_PUBLISHED,
            "PublishedReplyID": res1["published_reply_id"],
            "PublishedUrl": res1["published_url"],
        }
        mock_upd.reset_mock()
        res2 = SocialReplyPublisher.execute_publish(publish_id=88, actor_id=1, client_ip="127.0.0.1")
        self.assertTrue(res2["already_published"])
        self.assertEqual(res2["published_reply_id"], res1["published_reply_id"])
        mock_upd.assert_not_called()


class TestSocialReplyHttpEndpoints(unittest.TestCase):
    """Kiểm thử tích hợp HTTP Flask cho các API xuất bản phản hồi MXH & YouTube OAuth."""

    @classmethod
    def setUpClass(cls):
        from main import app
        cls.app = app
        cls.client = app.test_client()

    def test_publish_status_requires_auth_and_never_leaks_tokens(self):
        """TC-08: GET /api/v1/agent/social-publish/status chặn chưa đăng nhập và không bao giờ trả token."""
        with self.client.session_transaction() as sess:
            sess.clear()
        r_unauth = self.client.get("/api/v1/agent/social-publish/status")
        self.assertEqual(r_unauth.status_code, 401)

        with self.client.session_transaction() as sess:
            sess["user_id"] = 1
            sess["logged_in"] = True

        with patch.dict(os.environ, {"FB_PAGE_ACCESS_TOKEN": "SUPER_SECRET_FB_TOKEN_XYZ"}):
            r_ok = self.client.get("/api/v1/agent/social-publish/status")
            self.assertEqual(r_ok.status_code, 200)
            body_text = r_ok.get_data(as_text=True)
            self.assertNotIn("SUPER_SECRET_FB_TOKEN_XYZ", body_text)
            payload = r_ok.get_json()["data"]
            self.assertTrue(payload["facebook"]["connected"])
            self.assertTrue(payload["sandbox"]["connected"])

    def test_submit_approval_endpoint_rejects_pii(self):
        """TC-09: POST /api/v1/agent/tasks/<id>/reply/submit-approval trả về 400 nếu câu trả lời chứa PII."""
        with self.client.session_transaction() as sess:
            sess["user_id"] = 1
            sess["logged_in"] = True

        with patch(
            "services.department_task_service.DepartmentTaskService.get_task_details",
            return_value={"TaskID": 10, "DepartmentID": 1, "DepartmentName": "Phòng Đào tạo", "JobID": None, "Priority": "High", "TaskTitle": "Sự cố phòng học"},
        ):
            res = self.client.post(
                "/api/v1/agent/tasks/10/reply/submit-approval",
                json={
                    "reply_text": "Bạn gọi vào số di động cá nhân 0987654321 gặp thầy Nam nhé!",
                    "platform": "YouTube",
                },
            )
            self.assertEqual(res.status_code, 400)
            self.assertIn("an toàn", res.get_json()["message"].lower())

    def test_youtube_oauth_start_admin_only_and_sets_state(self):
        """TC-10: GET /api/v1/social/oauth/youtube/start chỉ cho Admin và sinh state OAuth chống CSRF."""
        with self.client.session_transaction() as sess:
            sess["user_id"] = 2
            sess["logged_in"] = True

        with patch("services.approval_service.ApprovalService.is_system_admin", return_value=False):
            r_deny = self.client.get("/api/v1/social/oauth/youtube/start")
            self.assertEqual(r_deny.status_code, 403)

        with patch("services.approval_service.ApprovalService.is_system_admin", return_value=True), \
             patch.dict(os.environ, {"GOOGLE_CLIENT_ID": "test-client-id", "GOOGLE_CLIENT_SECRET": "test-secret"}):
            r_redir = self.client.get("/api/v1/social/oauth/youtube/start")
            self.assertEqual(r_redir.status_code, 302)
            location = r_redir.headers.get("Location", "")
            self.assertIn("accounts.google.com/o/oauth2/v2/auth", location)
            self.assertIn("youtube.force-ssl", location)
            self.assertIn("state=", location)


if __name__ == "__main__":
    unittest.main(verbosity=2)
