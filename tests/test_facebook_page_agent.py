# -*- coding: utf-8 -*-
"""
Bộ kiểm thử tự động cho FacebookPageAgent (Owned-Channel AI Operations Agent):
- TC-01: Đọc trực tiếp Meta Graph API v21.0 + Self-Reply Loop Guard (bỏ qua comment của chính Page & comment đã ẩn)
- TC-02: Phân tầng tự chủ 3 cấp rủi ro (Cấp 1 Xanh / Cấp 2 Vàng / Cấp 3 Đỏ + không báo nhầm 'sự kiện')
- TC-03: Orchestrate Dataset Autonomy — chỉ Safe Auto-Reply cho Cấp 1 khi bật công tắc; KHÓA tuyệt đối Cấp 2 & Cấp 3
- TC-04: Ẩn bình luận độc hại (Hide Comment) có kiểm tra quyền Admin/Manager và che token khi lỗi
- TC-05: Đổi Short-Lived Token sang Long-Lived / Permanent Page Access Token
- TC-06: Xác thực Facebook Page Webhook (GET verify_token + POST chữ ký HMAC-SHA256 X-Hub-Signature-256 + lọc self-reply)
- TC-07: Kiểm thử tích hợp HTTP Endpoints (/facebook/status, /facebook/auto-reply-policy, /webhooks/facebook)
"""

import hashlib
import hmac
import json
import unittest
from unittest.mock import patch, MagicMock

from services.facebook_page_agent import (
    FacebookPageAgent,
    CFG_FB_PAGE_ID,
    CFG_FB_PAGE_TOKEN,
    CFG_FB_APP_SECRET,
    CFG_FB_WEBHOOK_VERIFY_TOKEN,
)


class TestFacebookPageAgentCore(unittest.TestCase):
    """Kiểm thử tầng nghiệp vụ FacebookPageAgent (offline, mocked HTTP & DB)."""

    @patch("services.facebook_page_agent.FacebookPageAgent._get_known_agent_reply_ids", return_value={"111_999"})
    @patch("services.facebook_page_agent.requests.get")
    def test_01_direct_fetch_filters_self_replies_and_hidden_comments(self, mock_get, _mock_known):
        """TC-01: Đọc bài viết & bình luận qua Graph API và lọc sạch bình luận của chính Page / Agent / đã ẩn."""
        mock_resp = MagicMock(status_code=200)
        mock_resp.json.return_value = {
            "data": [
                {
                    "id": "111_555",
                    "message": "Thông báo khảo sát Cơ sở vật chất học kỳ 2",
                    "created_time": "2026-12-10T08:00:00+0000",
                    "permalink_url": "https://www.facebook.com/111/posts/555",
                    "reactions": {"summary": {"total_count": 25}},
                    "shares": {"count": 4},
                    "comments": {
                        "data": [
                            {
                                "id": "111_701",
                                "from": {"id": "999888", "name": "Sinh Viên A"},
                                "message": "Điều hòa phòng B302 hỏng nóng quá trường ơi!",
                                "created_time": "2026-12-10T08:15:00+0000",
                                "like_count": 3,
                                "is_hidden": False,
                            },
                            {
                                "id": "111_702",
                                "from": {"id": "111", "name": "Fanpage Chính Chủ"},
                                "message": "Chào bạn, cảm ơn đã phản ánh!",
                                "created_time": "2026-12-10T08:20:00+0000",
                                "like_count": 0,
                                "is_hidden": False,
                            },
                            {
                                "id": "111_999",
                                "from": {"id": "888777", "name": "Reply đã đăng bởi Agent"},
                                "message": "Nội dung đã đăng trước đó",
                                "created_time": "2026-12-10T08:21:00+0000",
                                "like_count": 0,
                                "is_hidden": False,
                            },
                            {
                                "id": "111_703",
                                "from": {"id": "777666", "name": "Spam Account"},
                                "message": "Link rác đã ẩn",
                                "created_time": "2026-12-10T08:22:00+0000",
                                "like_count": 0,
                                "is_hidden": True,
                            },
                        ]
                    },
                }
            ]
        }
        mock_get.return_value = mock_resp

        pulled = FacebookPageAgent.fetch_page_posts_and_comments(
            page_id="111",
            page_access_token="EAAG_TEST_TOKEN_12345",
        )
        self.assertEqual(pulled["platform"], "Facebook")
        self.assertEqual(len(pulled["posts"]), 1)
        self.assertEqual(len(pulled["comments"]), 1)
        self.assertEqual(pulled["comments"][0]["external_comment_id"], "111_701")
        self.assertEqual(pulled["metadata"]["skipped_self_replies"], 2)

    def test_02_risk_tier_classification_three_levels(self):
        """TC-02: Phân tầng chính xác Cấp 1 (Xanh), Cấp 2 (Vàng) và Cấp 3 (Đỏ)."""
        t1 = FacebookPageAgent.classify_comment_risk_tier(
            "Trường tổ chức sự kiện chào tân sinh viên vui quá ạ, cảm ơn trường!",
            sentiment="Positive",
            topic="Trải nghiệm sinh viên",
        )
        self.assertEqual(t1["level"], "LEVEL_1_GREEN")
        self.assertTrue(t1["allow_auto_reply"])
        self.assertFalse(t1["recommend_hide"])

        t2 = FacebookPageAgent.classify_comment_risk_tier(
            "Điều hòa phòng B302 hỏng cả tuần rồi nóng quá trường ơi!",
            sentiment="Negative",
            topic="Cơ sở vật chất",
        )
        self.assertEqual(t2["level"], "LEVEL_2_YELLOW")
        self.assertFalse(t2["allow_auto_reply"])
        self.assertTrue(t2["requires_four_eyes"])

        t3 = FacebookPageAgent.classify_comment_risk_tier(
            "Trường lừa đảo thu tiền trái phép, phụ huynh sẽ khởi kiện ra tòa!",
            sentiment="Negative",
            topic="Học phí và học bổng",
        )
        self.assertEqual(t3["level"], "LEVEL_3_RED")
        self.assertFalse(t3["allow_auto_reply"])
        self.assertTrue(t3["recommend_hide"])

    @patch("services.facebook_page_agent.db.log_audit_action")
    @patch("services.facebook_page_agent.db.update_social_reply_publish_status", return_value=True)
    @patch("services.facebook_page_agent.db.create_social_reply_publish", return_value=501)
    @patch("services.facebook_page_agent.db.get_social_reply_publish_by_idempotency_key", return_value=None)
    @patch("services.facebook_page_agent.FacebookPageAgent.generate_level1_safe_reply")
    @patch("services.facebook_page_agent.db.get_social_comments_by_post")
    @patch("services.facebook_page_agent.db.get_social_posts_by_dataset")
    def test_03_orchestrate_autonomy_only_auto_replies_level1(
        self, mock_posts, mock_cmts, mock_gen, _mock_idem, _mock_create, _mock_upd, mock_audit
    ):
        """TC-03: Khi bật Safe Auto-Reply, CHỈ Cấp 1 - Xanh được tự trả lời; Cấp 2 & Cấp 3 bị khóa tuyệt đối."""
        mock_posts.return_value = [{"PostID": 10, "ExternalPostID": "111_555", "Content": "Thông báo học kỳ mới", "Url": "https://fb.com/111_555"}]
        mock_cmts.return_value = [
            {"CommentID": 1, "ExternalCommentID": "111_c1", "AuthorName": "SV1", "CommentText": "Thư viện mở cửa mấy giờ ạ?", "Sentiment": "Neutral", "TopicCategory": "Cơ sở vật chất"},
            {"CommentID": 2, "ExternalCommentID": "111_c2", "AuthorName": "SV2", "CommentText": "Điều hòa phòng B302 hỏng nóng quá!", "Sentiment": "Negative", "TopicCategory": "Cơ sở vật chất"},
            {"CommentID": 3, "ExternalCommentID": "111_c3", "AuthorName": "SV3", "CommentText": "Trường gian lận lừa đảo, chuẩn bị khởi kiện!", "Sentiment": "Negative", "TopicCategory": "Học phí và học bổng"},
        ]
        mock_gen.return_value = ("Chào bạn, thư viện mở cửa từ 7h30 đến 20h00 hàng ngày nhé!", "template_auto_level1")

        summary = FacebookPageAgent.orchestrate_dataset_autonomy(
            dataset_id=99,
            actor_id=1,
            auto_reply_enabled=True,
            dry_run=True,
        )
        self.assertEqual(summary["counts"]["level1_green"], 1)
        self.assertEqual(summary["counts"]["level2_yellow"], 1)
        self.assertEqual(summary["counts"]["level3_red"], 1)
        self.assertEqual(summary["counts"]["auto_replied"], 1)
        self.assertEqual(summary["auto_replied"][0]["external_comment_id"], "111_c1")
        mock_audit.assert_called_once()
        self.assertEqual(mock_audit.call_args.kwargs["action_name"], "AutoReplyFacebookLevel1")

    @patch("services.facebook_page_agent.db.log_audit_action")
    @patch("services.facebook_page_agent._resolve_fb_setting", return_value="EAAG_SECRET_HIDE_TOKEN_999")
    @patch("services.facebook_page_agent.requests.post")
    @patch("services.facebook_page_agent.ApprovalService.is_system_admin", return_value=True)
    def test_04_hide_comment_live_and_masks_secret_on_error(self, _mock_admin, mock_post, _mock_tok, mock_audit):
        """TC-04: Ẩn bình luận độc hại trên Facebook thành công và che token nếu Graph API báo lỗi."""
        mock_post.return_value = MagicMock(status_code=200, text='{"success": true}')
        res = FacebookPageAgent.hide_comment(external_comment_id="111_888", actor_id=1, is_hidden=True, reason="Spam Cấp 3")
        self.assertTrue(res["success"])
        self.assertEqual(res["mode"], "live_facebook_page")
        self.assertEqual(mock_post.call_args.kwargs["data"]["is_hidden"], "true")

        # Kiểm tra che token khi lỗi
        mock_post.return_value = MagicMock(status_code=400, text="Bad token access_token=EAAG_SECRET_HIDE_TOKEN_999")
        with self.assertRaises(RuntimeError) as ctx:
            FacebookPageAgent.hide_comment(external_comment_id="111_888", actor_id=1, is_hidden=True)
        self.assertNotIn("EAAG_SECRET_HIDE_TOKEN_999", str(ctx.exception))
        self.assertIn("***MASKED***", str(ctx.exception))

    @patch("services.facebook_page_agent.db.log_audit_action")
    @patch("services.facebook_page_agent.db.set_system_config_value")
    @patch("services.facebook_page_agent.requests.get")
    @patch("services.facebook_page_agent.ApprovalService.is_system_admin", return_value=True)
    def test_05_exchange_long_lived_page_token(self, _mock_admin, mock_get, mock_set, _mock_audit):
        """TC-05: Nâng cấp Short-Lived Token thành Permanent Page Access Token qua /me/accounts."""
        r_exchange = MagicMock(status_code=200)
        r_exchange.json.return_value = {"access_token": "LONG_LIVED_USER_TOK", "expires_in": 5184000}
        r_accounts = MagicMock(status_code=200)
        r_accounts.json.return_value = {
            "data": [{"id": "111222", "name": "Fanpage ĐH Demo", "access_token": "PERM_PAGE_TOK_XYZ"}]
        }
        mock_get.side_effect = [r_exchange, r_accounts]

        res = FacebookPageAgent.exchange_long_lived_token(
            actor_id=1,
            short_lived_token="SHORT_TOK",
            app_id="APP123",
            app_secret="SECRET456",
            target_page_id="111222",
        )
        self.assertTrue(res["success"])
        self.assertEqual(res["token_scope"], "permanent_page_token")
        self.assertNotIn("PERM_PAGE_TOK_XYZ", json.dumps(res))
        mock_set.assert_any_call(CFG_FB_PAGE_TOKEN, "PERM_PAGE_TOK_XYZ")

    def test_06_webhook_hmac_signature_and_self_reply_filter(self):
        """TC-06: Xác thực HMAC-SHA256 X-Hub-Signature-256 và lọc bình luận của chính Fanpage."""
        secret = "my_fb_app_secret_2026"
        payload = {
            "object": "page",
            "entry": [
                {
                    "id": "111",
                    "changes": [
                        {
                            "field": "feed",
                            "value": {
                                "item": "comment",
                                "verb": "add",
                                "comment_id": "111_c10",
                                "post_id": "111_p1",
                                "message": "Cho em hỏi lịch nộp học bạ ạ?",
                                "from": {"id": "555", "name": "Thí sinh A"},
                            },
                        },
                        {
                            "field": "feed",
                            "value": {
                                "item": "comment",
                                "verb": "add",
                                "comment_id": "111_c11",
                                "post_id": "111_p1",
                                "message": "Trả lời của chính Fanpage",
                                "from": {"id": "111", "name": "Fanpage Chính Chủ"},
                            },
                        },
                    ],
                }
            ],
        }
        raw = json.dumps(payload).encode("utf-8")
        good_sig = "sha256=" + hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()

        self.assertTrue(FacebookPageAgent.verify_webhook_signature(raw, good_sig, app_secret=secret))
        self.assertFalse(FacebookPageAgent.verify_webhook_signature(raw, "sha256=deadbeef", app_secret=secret))

        with patch("services.facebook_page_agent._resolve_fb_setting", return_value="111"), \
             patch("services.facebook_page_agent.FacebookPageAgent._get_known_agent_reply_ids", return_value=set()):
            events = FacebookPageAgent.parse_webhook_comment_events(payload)
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0]["external_comment_id"], "111_c10")


class TestFacebookPageHttpEndpoints(unittest.TestCase):
    """Kiểm thử HTTP Endpoints của Trung tâm Vận hành Facebook & Meta Webhook."""

    @classmethod
    def setUpClass(cls):
        from main import app
        cls.client = app.test_client()

    def test_07_webhook_get_verify_and_post_signature_check(self):
        """TC-07: Endpoint /api/v1/social/webhooks/facebook miễn session auth nhưng bắt buộc verify_token & HMAC."""
        with self.client.session_transaction() as sess:
            sess.clear()

        with patch("services.facebook_page_agent.FacebookPageAgent.get_webhook_verify_token", return_value="verify_ok_123"):
            r_bad = self.client.get("/api/v1/social/webhooks/facebook?hub.mode=subscribe&hub.verify_token=wrong&hub.challenge=99999")
            self.assertEqual(r_bad.status_code, 403)

            r_ok = self.client.get("/api/v1/social/webhooks/facebook?hub.mode=subscribe&hub.verify_token=verify_ok_123&hub.challenge=99999")
            self.assertEqual(r_ok.status_code, 200)
            self.assertEqual(r_ok.get_data(as_text=True), "99999")

        # POST sai chữ ký -> 403
        with patch("services.facebook_page_agent._resolve_fb_setting", return_value="secret_key_xyz"):
            r_post_bad = self.client.post(
                "/api/v1/social/webhooks/facebook",
                data=b'{"object":"page","entry":[]}',
                content_type="application/json",
                headers={"X-Hub-Signature-256": "sha256=invalid"},
            )
            self.assertEqual(r_post_bad.status_code, 403)

    def test_08_facebook_status_requires_login_and_never_leaks_secret(self):
        """TC-08: /api/v1/social/facebook/status yêu cầu đăng nhập và không trả raw token."""
        with self.client.session_transaction() as sess:
            sess.clear()
        self.assertEqual(self.client.get("/api/v1/social/facebook/status").status_code, 401)

        with self.client.session_transaction() as sess:
            sess["user_id"] = 1
            sess["logged_in"] = True

        def fake_setting(key, env_key=None, default=""):
            mapping = {
                CFG_FB_PAGE_TOKEN: "SECRET_RAW_FB_TOKEN_DO_NOT_LEAK",
                CFG_FB_PAGE_ID: "123456",
                CFG_FB_APP_SECRET: "SECRET_RAW_APP_SECRET_DO_NOT_LEAK",
                CFG_FB_WEBHOOK_VERIFY_TOKEN: "ai_agent_fb_verify_2026",
            }
            return mapping.get(key, default)

        with patch("services.facebook_page_agent._resolve_fb_setting", side_effect=fake_setting):
            res = self.client.get("/api/v1/social/facebook/status")
            self.assertEqual(res.status_code, 200)
            raw_text = res.get_data(as_text=True)
            self.assertNotIn("SECRET_RAW_FB_TOKEN_DO_NOT_LEAK", raw_text)
            self.assertNotIn("SECRET_RAW_APP_SECRET_DO_NOT_LEAK", raw_text)
            data = res.get_json()["data"]
            self.assertTrue(data["connected"])
            self.assertTrue(data["has_page_token"])
            self.assertTrue(data["has_app_secret"])
            self.assertIn("••••••", data["page_token_masked"])

    def test_09_partial_save_preserves_token_and_purge_never_touches_system_configs(self):
        """TC-09: Lưu cấu hình khi để trống ô Token không ghi đè Token cũ, và purge_test_data không đụng tới SystemConfigs."""
        import inspect
        from repositories.maintenance_repository import MaintenanceRepository

        with patch("services.facebook_page_agent.ApprovalService.is_system_admin", return_value=True), \
             patch("services.facebook_page_agent.db.set_system_config_value") as mock_set, \
             patch("services.facebook_page_agent.db.log_audit_action"), \
             patch("services.facebook_page_agent.FacebookPageAgent.get_status", return_value={"connected": True}):
            FacebookPageAgent.save_configuration(
                actor_id=1,
                page_access_token="",
                page_id="1515274328333881",
                app_id="999888777",
                app_secret="",
            )
            written_keys = [call.args[0] for call in mock_set.call_args_list]
            self.assertIn(CFG_FB_PAGE_ID, written_keys)
            self.assertNotIn(CFG_FB_PAGE_TOKEN, written_keys)
            self.assertNotIn(CFG_FB_APP_SECRET, written_keys)

        purge_src = inspect.getsource(MaintenanceRepository.purge_test_data)
        self.assertNotIn("SystemConfigs", purge_src)

    @patch("services.facebook_page_agent.FacebookPageAgent._get_known_agent_reply_ids", return_value=set())
    @patch("services.facebook_page_agent.requests.get")
    def test_10_skips_facebook_system_stories_and_zero_comment_posts(self, mock_get, _mock_known):
        """TC-10: Bỏ qua bài hệ thống Facebook (đổi ảnh đại diện/bìa) và bài 0 bình luận khi trang đã có bình luận thật."""
        mock_resp = MagicMock(status_code=200)
        mock_resp.json.return_value = {
            "data": [
                {
                    "id": "111_1",
                    "message": "Khảo sát tình trạng sinh viên về học phí và đào tạo",
                    "created_time": "2026-12-11T15:05:00+0000",
                    "comments": {
                        "data": [
                            {
                                "id": "111_c1",
                                "from": {"id": "999", "name": "Huy Nguyễn"},
                                "message": "phòng E2.03 máy lạnh hơi nóng",
                                "created_time": "2026-12-11T15:06:20+0000",
                                "like_count": 0,
                                "is_hidden": False,
                            }
                        ]
                    },
                },
                {
                    "id": "111_2",
                    "story": "Agent Phân tích dữ liệu mạng xã hội - giáo dục đã cập nhật ảnh đại diện của mình.",
                    "created_time": "2026-12-11T02:54:24+0000",
                    "comments": {"data": []},
                },
                {
                    "id": "111_3",
                    "message": "Thông báo cũ chưa có ai bình luận",
                    "created_time": "2026-12-10T01:00:00+0000",
                    "comments": {"data": []},
                },
            ]
        }
        mock_get.return_value = mock_resp

        pulled = FacebookPageAgent.fetch_page_posts_and_comments(
            page_id="111",
            page_access_token="EAAG_TEST_TOKEN_99999",
        )
        self.assertEqual(len(pulled["posts"]), 1)
        self.assertEqual(pulled["posts"][0]["external_post_id"], "111_1")
        self.assertEqual(len(pulled["comments"]), 1)
        self.assertEqual(pulled["metadata"]["skipped_system_stories"], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
