# -*- coding: utf-8 -*-
import json
import os
import unittest
from unittest.mock import MagicMock, patch, ANY

from main import app
import database as db
from services.live_social_connector import (
    LiveSocialConnector,
    extract_youtube_video_id,
    normalize_platform_type,
    validate_public_url,
    _mask_secrets,
)
from services.live_source_scheduler import LiveSourceScheduler


PUBLIC_DNS_MOCK = [(2, 1, 6, "", ("93.184.216.34", 0))]
PRIVATE_DNS_MOCK = [(2, 1, 6, "", ("127.0.0.1", 0))]


def _make_response(status_code=200, json_data=None, text="", headers=None):
    resp = MagicMock()
    resp.status_code = status_code
    resp.headers = headers or {}
    resp.text = text if text else (json.dumps(json_data) if json_data is not None else "")
    resp.json.return_value = json_data if json_data is not None else {}
    return resp


class TestLiveSocialConnector(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    # ── 1. Platform Normalization & Reddit Exclusion ─────────────────────────
    def test_normalize_platform_supports_four_platforms_and_rejects_reddit(self):
        self.assertEqual(normalize_platform_type("YouTube"), "YouTube")
        self.assertEqual(normalize_platform_type("yt"), "YouTube")
        self.assertEqual(normalize_platform_type("rss"), "GoogleNewsRSS")
        self.assertEqual(normalize_platform_type("GoogleNewsRSS"), "GoogleNewsRSS")
        self.assertEqual(normalize_platform_type("tiktok"), "TikTok")
        self.assertEqual(normalize_platform_type("fb"), "Facebook")

        with self.assertRaises(ValueError):
            normalize_platform_type("Reddit")

    # ── 2. Anti-SSRF Validation ──────────────────────────────────────────────
    def test_validate_public_url_blocks_internal_and_unsafe_urls(self):
        blocked_urls = [
            "http://127.0.0.1:5000/admin",
            "http://localhost/api/v1/social/live-sources",
            "http://169.254.169.254/latest/meta-data/",
            "http://10.0.0.5/internal",
            "http://192.168.1.100/",
            "ftp://example.com/file.json",
            "file:///etc/passwd",
            "",
        ]
        for bad_url in blocked_urls:
            with self.subTest(bad_url=bad_url):
                with self.assertRaises(ValueError):
                    validate_public_url(bad_url)

    @patch("services.live_social_connector.socket.getaddrinfo", return_value=PRIVATE_DNS_MOCK)
    def test_validate_public_url_blocks_dns_rebinding_to_loopback(self, _mock_dns):
        with self.assertRaises(ValueError):
            validate_public_url("https://spoofed-local.example.com/feed.xml")

    @patch("services.live_social_connector.socket.getaddrinfo", return_value=PUBLIC_DNS_MOCK)
    def test_validate_public_url_allows_public_https(self, _mock_dns):
        res = validate_public_url("https://vnexpress.net/rss/giao-duc.rss")
        self.assertEqual(res, "https://vnexpress.net/rss/giao-duc.rss")

    # ── 3. YouTube Extraction, Fetching & Secret Masking ─────────────────────
    @patch("services.live_social_connector.socket.getaddrinfo", return_value=PUBLIC_DNS_MOCK)
    def test_extract_youtube_video_id_variants(self, _mock_dns):
        cases = [
            ("https://www.youtube.com/watch?v=dQw4w9WgXcQ&feature=share", "dQw4w9WgXcQ"),
            ("https://youtu.be/dQw4w9WgXcQ?t=42", "dQw4w9WgXcQ"),
            ("https://www.youtube.com/shorts/AbCdEfGh123", "AbCdEfGh123"),
            ("https://www.youtube.com/embed/ZyXwVuTs987", "ZyXwVuTs987"),
        ]
        for url, expected_id in cases:
            with self.subTest(url=url):
                self.assertEqual(extract_youtube_video_id(url), expected_id)

        with self.assertRaises(ValueError):
            extract_youtube_video_id("https://vimeo.com/123456")

    @patch("services.live_social_connector.socket.getaddrinfo", return_value=PUBLIC_DNS_MOCK)
    @patch("services.live_social_connector.requests.get")
    def test_youtube_fetch_and_comments_parsing(self, mock_get, _mock_dns):
        video_json = {
            "items": [
                {
                    "id": "dQw4w9WgXcQ",
                    "snippet": {
                        "title": "Review ký túc xá và học phí 2026",
                        "description": "Chia sẻ trải nghiệm thực tế của sinh viên năm nhất",
                        "channelTitle": "Kênh Sinh Viên",
                        "publishedAt": "2026-11-10T08:30:00Z",
                    },
                    "statistics": {"likeCount": "120", "commentCount": "2"},
                }
            ]
        }
        comments_json = {
            "items": [
                {
                    "id": "thread1",
                    "snippet": {
                        "topLevelComment": {
                            "id": "cmt_001",
                            "snippet": {
                                "authorDisplayName": "Minh Anh",
                                "textDisplay": "Phòng học rất mát mẻ, giảng viên nhiệt tình!",
                                "publishedAt": "2026-11-11T09:00:00Z",
                                "likeCount": 5,
                            },
                        }
                    },
                }
            ]
        }
        mock_get.side_effect = [_make_response(200, video_json), _make_response(200, comments_json)]

        res = LiveSocialConnector.fetch_source(
            "YouTube",
            "https://youtu.be/dQw4w9WgXcQ",
            config={"api_key": "AIzaSyFakeKeySecretValue12345"},
        )
        self.assertEqual(res["platform"], "YouTube")
        self.assertEqual(len(res["posts"]), 1)
        self.assertEqual(len(res["comments"]), 1)
        self.assertEqual(res["posts"][0]["external_post_id"], "yt_dQw4w9WgXcQ")
        self.assertEqual(res["comments"][0]["external_comment_id"], "cmt_001")

    def test_secret_masking(self):
        secret = "AIzaSyVerySecretToken999"
        msg = f"GET https://googleapis.com/v3?key={secret} failed with {secret}"
        masked = _mask_secrets(msg, [secret])
        self.assertNotIn(secret, masked)
        self.assertIn("***", masked)

    # ── 4. Google News RSS & Atom Parsing ────────────────────────────────────
    @patch("services.live_social_connector.socket.getaddrinfo", return_value=PUBLIC_DNS_MOCK)
    @patch("services.live_social_connector.requests.get")
    def test_google_news_rss_keyword_and_xml_parsing(self, mock_get, _mock_dns):
        rss_xml = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0">
          <channel>
            <title>Google Tin tức - Tuyển sinh</title>
            <item>
              <title>Nhiều trường đại học công bố học bổng 2026</title>
              <link>https://vnexpress.net/hoc-bong-2026.html</link>
              <guid>guid-article-1</guid>
              <pubDate>Thu, 12 Nov 2026 04:00:00 GMT</pubDate>
              <description>&lt;p&gt;Học bổng hỗ trợ sinh viên xuất sắc.&lt;/p&gt;</description>
              <source url="https://vnexpress.net">VnExpress</source>
            </item>
          </channel>
        </rss>"""
        mock_get.return_value = _make_response(200, text=rss_xml)

        res = LiveSocialConnector.fetch_source("GoogleNewsRSS", "tuyển sinh đại học")
        self.assertEqual(res["platform"], "GoogleNewsRSS")
        self.assertEqual(len(res["posts"]), 1)
        self.assertEqual(len(res["comments"]), 0)
        self.assertEqual(res["posts"][0]["author_name"], "VnExpress")
        self.assertIn("Học bổng hỗ trợ sinh viên", res["posts"][0]["content"])
        self.assertNotIn("<p>", res["posts"][0]["content"])
        self.assertIn("hl=vi&gl=VN&ceid=VN:vi", mock_get.call_args[0][0])

    @patch("services.live_social_connector.socket.getaddrinfo", return_value=PUBLIC_DNS_MOCK)
    @patch("services.live_social_connector.requests.get")
    def test_rss_rejects_xxe_entity_declaration(self, mock_get, _mock_dns):
        bad_xml = "<!DOCTYPE foo [<!ENTITY xxe SYSTEM 'file:///etc/passwd'>]><rss></rss>"
        mock_get.return_value = _make_response(200, text=bad_xml)
        with self.assertRaises(ValueError):
            LiveSocialConnector.fetch_source("GoogleNewsRSS", "https://example.com/feed.rss")

    @patch("services.live_social_connector.socket.getaddrinfo", return_value=PUBLIC_DNS_MOCK)
    @patch("services.live_social_connector.requests.get")
    def test_rss_auto_discovers_feed_from_html_or_raises_clear_error(self, mock_get, _mock_dns):
        html_with_rss = (
            '<!doctype html><html><head>'
            '<link rel="alternate" type="application/rss+xml" href="/rss/giao-duc.rss">'
            '</head><body></body></html>'
        )
        rss_xml = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel><title>Giáo dục</title>
        <item><title>Tin giáo dục mới</title><link>https://example.com/1</link><description>Nội dung</description></item>
        </channel></rss>"""
        mock_get.side_effect = [
            _make_response(200, text=html_with_rss),
            _make_response(200, text=rss_xml),
        ]
        res = LiveSocialConnector.fetch_source("GoogleNewsRSS", "https://example.com/giao-duc")
        self.assertEqual(len(res["posts"]), 1)
        self.assertEqual(res["metadata"]["feed_url"], "https://example.com/rss/giao-duc.rss")

        # HTML không có RSS link -> báo lỗi tiếng Việt rõ ràng thay vì XML syntax error
        mock_get.side_effect = None
        mock_get.return_value = _make_response(200, text="<!doctype html><html><body>Trang web HTML</body></html>")
        with self.assertRaises(ValueError) as ctx:
            LiveSocialConnector.fetch_source("GoogleNewsRSS", "https://example.com/not-a-feed")
        self.assertIn("HTML", str(ctx.exception))

    @patch("services.live_social_connector.socket.getaddrinfo", return_value=PUBLIC_DNS_MOCK)
    @patch("services.live_social_connector.requests.get")
    def test_rss_converts_raw_vnexpress_category_url_automatically(self, mock_get, _mock_dns):
        rss_xml = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel><title>Giáo dục - VnExpress</title>
        <item><title>Tin VnExpress</title><link>https://vnexpress.net/tin-1.html</link><description>Mô tả</description></item>
        </channel></rss>"""
        mock_get.side_effect = [
            _make_response(200, text="<!doctype html><html><body>Category page</body></html>"),
            _make_response(200, text=rss_xml),
        ]
        res = LiveSocialConnector.fetch_source("GoogleNewsRSS", "https://vnexpress.net/giao-duc")
        self.assertEqual(len(res["posts"]), 1)
        self.assertEqual(res["metadata"]["feed_url"], "https://vnexpress.net/rss/giao-duc.rss")

    # ── 5. TikTok Free oEmbed & Facebook Apify Guard ─────────────────────────
    @patch("services.live_social_connector.socket.getaddrinfo", return_value=PUBLIC_DNS_MOCK)
    @patch("services.live_social_connector.requests.get")
    def test_tiktok_free_oembed_without_token(self, mock_get, _mock_dns):
        mock_get.return_value = _make_response(
            200,
            json_data={
                "title": "Review căn tin đại học ngày đầu tuần",
                "author_name": "sinhvienreview",
            },
        )
        res = LiveSocialConnector.fetch_source("TikTok", "https://www.tiktok.com/@sv/video/7123456789")
        self.assertEqual(res["platform"], "TikTok")
        self.assertEqual(len(res["posts"]), 1)
        self.assertEqual(res["posts"][0]["author_name"], "sinhvienreview")
        self.assertEqual(res["metadata"]["mode"], "oembed_free")

    @patch("services.live_social_connector.socket.getaddrinfo", return_value=PUBLIC_DNS_MOCK)
    @patch("services.live_social_connector.requests.get")
    def test_tiktok_oembed_iframe_only_raises_helpful_error(self, mock_get, _mock_dns):
        mock_get.return_value = _make_response(
            200,
            json_data={
                "version": "1.0",
                "type": "video",
                "html": "<iframe src='https://www.tiktok.com/player/v1/7106594312292453675'></iframe>",
                "embed_product_id": "7106594312292453675",
            },
        )
        with patch.dict(os.environ, {"APIFY_API_TOKEN": ""}, clear=False):
            with self.assertRaises(ValueError) as ctx:
                LiveSocialConnector.fetch_source("TikTok", "https://www.tiktok.com/@tiktok/video/7106594312292453675")
            self.assertIn("Apify", str(ctx.exception))

    @patch("services.facebook_page_agent._resolve_fb_setting", return_value="")
    @patch("services.live_social_connector.socket.getaddrinfo", return_value=PUBLIC_DNS_MOCK)
    def test_facebook_requires_apify_token_or_manual_upload(self, _mock_dns, _mock_fb_cfg):
        with patch.dict(os.environ, {"APIFY_API_TOKEN": ""}, clear=False):
            with self.assertRaises(ValueError) as ctx:
                LiveSocialConnector.fetch_source("Facebook", "https://www.facebook.com/fanpage/posts/123")
            self.assertIn("Apify", str(ctx.exception))

    @patch("services.live_social_connector.socket.getaddrinfo", return_value=PUBLIC_DNS_MOCK)
    @patch("services.live_social_connector.requests.post")
    def test_facebook_with_apify_token_normalizes_posts_and_comments(self, mock_post, _mock_dns):
        mock_post.return_value = _make_response(
            200,
            json_data=[
                {
                    "postId": "fb_999",
                    "pageName": "FPT Education",
                    "text": "Thông báo lịch khai giảng học kỳ Spring",
                    "time": "2026-11-12T03:00:00Z",
                    "likes": 45,
                    "comments": 1,
                    "shares": 3,
                    "topComments": [
                        {
                            "id": "fbc_1",
                            "author": "Hoàng Nam",
                            "text": "Rất mong chờ kỳ học mới!",
                            "date": "2026-11-12T03:30:00Z",
                            "likes": 2,
                        }
                    ],
                }
            ],
        )
        res = LiveSocialConnector.fetch_source(
            "Facebook",
            "https://www.facebook.com/fpt/posts/999",
            config={"apify_token": "apify_api_fake_token_123456"},
        )
        self.assertEqual(len(res["posts"]), 1)
        self.assertEqual(len(res["comments"]), 1)
        self.assertEqual(res["posts"][0]["external_post_id"], "fb_999")
        # Đảm bảo token được gửi qua Authorization Bearer Header chứ không gắn lên URL
        called_headers = mock_post.call_args.kwargs.get("headers", {})
        self.assertEqual(called_headers.get("Authorization"), "Bearer apify_api_fake_token_123456")

    # ── 6. Controller API Security, Masking & Ownership ──────────────────────
    def test_sanitize_connector_row_masks_api_secrets(self):
        row = {
            "ConnectorID": 10,
            "ConfigJSON": json.dumps({"api_key": "AIzaSecret123", "apify_token": "apifySecret456"}),
            "LastRunAt": None,
            "CreatedAt": "2026-11-12 00:00:00",
        }
        safe = db._sanitize_connector_row(row, include_secrets=False)
        self.assertEqual(safe["ConfigJSON"]["api_key"], "***")
        self.assertEqual(safe["ConfigJSON"]["apify_token"], "***")
        self.assertTrue(safe["ConfigJSON"]["has_api_key"])

    def test_controller_ssrf_rejected_with_400(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = 2
            sess["role"] = "user"
        resp = self.client.post(
            "/api/v1/social/live-sources/fetch",
            json={
                "platform_type": "GoogleNewsRSS",
                "source_target": "http://127.0.0.1:5000/secret",
            },
        )
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.get_json()["status"], "error")

    @patch("controllers.social_controller._is_admin", return_value=False)
    @patch("controllers.social_controller.db.get_social_source_connector_by_id")
    def test_controller_forbids_non_owner_on_run_and_delete(self, mock_get_conn, _mock_admin):
        mock_get_conn.return_value = {"ConnectorID": 55, "UserID": 99, "IsActive": 1}
        with self.client.session_transaction() as sess:
            sess["user_id"] = 2
            sess["role"] = "user"

        run_resp = self.client.post("/api/v1/social/live-sources/55/run")
        del_resp = self.client.delete("/api/v1/social/live-sources/55")
        self.assertEqual(run_resp.status_code, 403)
        self.assertEqual(del_resp.status_code, 403)

    @patch("controllers.social_controller.db.get_social_source_connector_by_id")
    @patch("services.live_social_connector.LiveSocialConnector.fetch_and_ingest")
    def test_controller_fetch_returns_masked_connector(self, mock_ingest, mock_get_conn):
        mock_ingest.return_value = {
            "connector_id": 12,
            "job_id": 34,
            "dataset_id": 56,
            "platform": "GoogleNewsRSS",
            "source_target": "tuyển sinh",
            "pipeline_status": "Completed",
            "total_posts": 10,
            "total_comments": 0,
            "total_recommendations": 2,
            "message": "OK",
        }
        mock_get_conn.return_value = {
            "ConnectorID": 12,
            "UserID": 1,
            "ConnectorName": "Tin tuyển sinh",
            "PlatformType": "GoogleNewsRSS",
            "SourceTarget": "tuyển sinh",
            "ConfigJSON": {"api_key": "***", "has_api_key": True},
        }
        with self.client.session_transaction() as sess:
            sess["user_id"] = 1
            sess["role"] = "admin"

        resp = self.client.post(
            "/api/v1/social/live-sources/fetch",
            json={
                "platform_type": "GoogleNewsRSS",
                "source_target": "tuyển sinh",
                "api_key": "TopSecretMustNotEcho",
            },
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.get_json()
        self.assertEqual(body["status"], "success")
        self.assertNotIn("TopSecretMustNotEcho", json.dumps(body))

    # ── 7. Scheduler Reloader Guard & Resilience ─────────────────────────────
    def test_scheduler_skips_start_in_reloader_parent(self):
        with patch.dict(os.environ, {"WERKZEUG_RUN_MAIN": ""}, clear=False):
            started = LiveSourceScheduler.start_if_needed(debug_mode=True)
            self.assertFalse(started)

    @patch("services.live_source_scheduler.LiveSocialConnector.run_saved_connector")
    @patch("services.live_source_scheduler.db.get_social_source_connectors")
    def test_scheduler_isolates_connector_failures(self, mock_due, mock_run):
        mock_due.return_value = [
            {"ConnectorID": 1, "UserID": 1, "PlatformType": "GoogleNewsRSS", "ConfigJSON": {}},
            {"ConnectorID": 2, "UserID": 1, "PlatformType": "TikTok", "ConfigJSON": {}},
        ]
        mock_run.side_effect = [RuntimeError("Transient error"), {"dataset_id": 88}]
        executed = LiveSourceScheduler.run_due_connectors_once()
        self.assertEqual(executed, 1)
        self.assertEqual(mock_run.call_count, 2)


    # ── 8. Real-time Streaming SSE Inspector ─────────────────────────────────
    @patch("services.live_social_connector.LiveSocialConnector.fetch_source")
    @patch("services.live_social_connector.SocialAgentAdapter.import_social_for_job")
    @patch("services.live_social_connector.SocialAgentAdapter.analyze_sentiment_for_job")
    @patch("services.live_social_connector.SocialAgentAdapter.analyze_trends_for_job")
    @patch("services.live_social_connector.SocialAgentAdapter.generate_recommendations_for_job")
    def test_stream_fetch_endpoint_returns_event_stream(
        self, mock_recs, mock_trends, mock_sent, mock_import, mock_fetch
    ):
        mock_fetch.return_value = {
            "platform": "GoogleNewsRSS",
            "source_label": "Tin tức",
            "posts": [{"content": "Tiêu đề 1", "author_name": "Báo", "url": "https://example.com/1"}],
            "comments": []
        }
        mock_import.return_value = {"dataset_id": 99}
        mock_sent.return_value = {"status": "Analyzed"}
        mock_trends.return_value = {}
        mock_recs.return_value = {"recommendation_results": {"total_recommendations": 2}}

        with self.client.session_transaction() as sess:
            sess["user_id"] = 1
            sess["role"] = "admin"

        resp = self.client.get(
            "/api/v1/social/live-sources/stream-fetch?platform_type=GoogleNewsRSS&source_target=https://vnexpress.net/rss/giao-duc.rss&save_connector=false"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.mimetype, "text/event-stream")

        raw_stream = b"".join(resp.response).decode("utf-8")
        self.assertIn("data: ", raw_stream)
        self.assertIn('"stage": 1', raw_stream)
        self.assertIn('"type": "complete"', raw_stream)
        self.assertIn('"dataset_id": 99', raw_stream)

    @patch("controllers.social_controller.db.get_social_source_connector_by_id")
    @patch("services.live_social_connector.LiveSocialConnector.stream_fetch_and_ingest")
    def test_stream_run_saved_connector_endpoint(self, mock_stream_ingest, mock_get_conn):
        mock_get_conn.return_value = {
            "ConnectorID": 77,
            "UserID": 1,
            "PlatformType": "GoogleNewsRSS",
            "SourceTarget": "tuyển sinh",
            "ConnectorName": "Nguồn 77",
            "ConfigJSON": {},
            "LastDatasetID": None
        }
        mock_stream_ingest.return_value = iter([
            {"type": "log", "stage": 1, "progress": 10, "tag": "AGENT", "message": "Bắt đầu quét..."},
            {"type": "complete", "stage": 4, "progress": 100, "tag": "DONE", "message": "Xong!", "data": {"dataset_id": 100}}
        ])

        with self.client.session_transaction() as sess:
            sess["user_id"] = 1
            sess["role"] = "admin"

        resp = self.client.get("/api/v1/social/live-sources/77/stream-run")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.mimetype, "text/event-stream")

        raw_stream = b"".join(resp.response).decode("utf-8")
        self.assertIn('"tag": "AGENT"', raw_stream)
        self.assertIn('"dataset_id": 100', raw_stream)

    @patch("services.visual_browser_crawler.VisualBrowserCrawler.stream_crawl_live_page")
    @patch("services.live_social_connector.LiveSocialConnector.fetch_source")
    @patch("services.live_social_connector.SocialAgentAdapter.import_social_for_job")
    @patch("services.live_social_connector.SocialAgentAdapter.analyze_sentiment_for_job")
    @patch("services.live_social_connector.SocialAgentAdapter.analyze_trends_for_job")
    @patch("services.live_social_connector.SocialAgentAdapter.generate_recommendations_for_job")
    def test_visual_rpa_stream_invokes_crawler_and_emits_events(
        self, mock_recs, mock_trends, mock_sent, mock_import, mock_fetch, mock_visual
    ):
        mock_visual.return_value = iter([
            {"type": "log", "stage": 2, "progress": 25, "tag": "CHROME", "message": "Chrome launched"},
            {"type": "item", "stage": 2, "progress": 32, "tag": "ITEM", "message": "Scanned item 1", "data": {"index": 1}},
            {"type": "result", "pulled": {
                "platform": "GoogleNewsRSS",
                "posts": [{"content": "Tin 1", "author_name": "VnE", "url": "https://vnexpress.net/tin-1"}],
                "comments": []
            }}
        ])
        mock_import.return_value = {"dataset_id": 105}
        mock_sent.return_value = {"status": "Analyzed"}
        mock_trends.return_value = {}
        mock_recs.return_value = {"recommendation_results": {"total_recommendations": 1}}

        events = list(LiveSocialConnector.stream_fetch_and_ingest(
            user_id=1,
            platform_type="GoogleNewsRSS",
            source_target="https://vnexpress.net/giao-duc",
            save_connector=False,
            visual_browser=True,
        ))
        mock_visual.assert_called_once()
        mock_fetch.assert_not_called()

        tags = [e.get("tag") for e in events]
        self.assertIn("CHROME", tags)
        self.assertIn("ITEM", tags)
        self.assertIn("DONE", tags)
        self.assertEqual(events[-1]["data"]["dataset_id"], 105)

    @patch("services.visual_browser_crawler.VisualBrowserCrawler.stream_crawl_live_page")
    @patch("services.live_social_connector.LiveSocialConnector.fetch_source")
    @patch("services.live_social_connector.SocialAgentAdapter.import_social_for_job")
    @patch("services.live_social_connector.SocialAgentAdapter.analyze_sentiment_for_job")
    @patch("services.live_social_connector.SocialAgentAdapter.analyze_trends_for_job")
    @patch("services.live_social_connector.SocialAgentAdapter.generate_recommendations_for_job")
    def test_visual_rpa_graceful_fallback_to_standard_fetch(
        self, mock_recs, mock_trends, mock_sent, mock_import, mock_fetch, mock_visual
    ):
        mock_visual.side_effect = RuntimeError("Chrome launch timeout")
        mock_fetch.return_value = {
            "platform": "GoogleNewsRSS",
            "posts": [{"content": "Tin dự phòng", "author_name": "VnE", "url": "https://vnexpress.net/fallback"}],
            "comments": []
        }
        mock_import.return_value = {"dataset_id": 106}
        mock_sent.return_value = {"status": "Analyzed"}
        mock_trends.return_value = {}
        mock_recs.return_value = {"recommendation_results": {"total_recommendations": 1}}

        events = list(LiveSocialConnector.stream_fetch_and_ingest(
            user_id=1,
            platform_type="GoogleNewsRSS",
            source_target="https://vnexpress.net/giao-duc",
            save_connector=False,
            visual_browser=True,
        ))
        mock_visual.assert_called_once()
        mock_fetch.assert_called_once()

        tags = [e.get("tag") for e in events]
        self.assertIn("WARN", tags)
        self.assertIn("DONE", tags)

    @patch("services.live_social_connector.LiveSocialConnector.fetch_source")
    @patch("services.live_social_connector.SocialAgentAdapter.import_social_for_job")
    @patch("services.live_social_connector.SocialAgentAdapter.analyze_sentiment_for_job")
    @patch("services.live_social_connector.SocialAgentAdapter.analyze_trends_for_job")
    @patch("services.live_social_connector.SocialAgentAdapter.generate_recommendations_for_job")
    def test_stream_fetch_with_local_analysis_mode(
        self, mock_recs, mock_trends, mock_sent, mock_import, mock_fetch
    ):
        mock_fetch.return_value = {
            "platform": "GoogleNewsRSS",
            "posts": [{"content": "Tin tức giáo dục mới", "author_name": "Báo", "url": "https://example.com/2"}],
            "comments": []
        }
        mock_import.return_value = {"dataset_id": 107}
        mock_sent.return_value = {"status": "Analyzed", "message": "Hoàn tất siêu tốc bằng AI Cục Bộ (0đ)!"}
        mock_trends.return_value = {}
        mock_recs.return_value = {"recommendation_results": {"total_recommendations": 1}}

        events = list(LiveSocialConnector.stream_fetch_and_ingest(
            user_id=1,
            platform_type="GoogleNewsRSS",
            source_target="tuyển sinh đại học",
            save_connector=False,
            visual_browser=False,
            analysis_mode="local",
        ))

        mock_sent.assert_called_once_with(ANY, 1, use_local_nlp=True)
        tags = [e.get("tag") for e in events]
        self.assertIn("NLP", tags)
        self.assertIn("DONE", tags)


if __name__ == "__main__":
    unittest.main()

