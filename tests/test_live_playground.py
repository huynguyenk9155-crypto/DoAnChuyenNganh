# -*- coding: utf-8 -*-
import unittest
from main import app
from services.live_playground_service import LivePlaygroundService

class TestLivePlayground(unittest.TestCase):
    def setUp(self):
        self.app = app
        self.client = self.app.test_client()

    def test_service_negative_complaint(self):
        text = "Trường tăng học phí 15% mà điều hòa phòng B302 hỏng 2 tuần không sửa, wifi cùi bắp lag không học nổi!"
        res = LivePlaygroundService.analyze_live_comment(text)
        self.assertEqual(res["sentiment"], "Negative")
        self.assertIn("Cơ sở vật chất", [t["topic"] for t in res["topics_breakdown"]])
        self.assertEqual(res["primary_department"], "Phòng Quản lý dự án - Quản trị")
        self.assertEqual(res["secondary_department"], "Phòng Tài chính")
        self.assertIn("24 giờ", res["recommended_sla"])
        self.assertTrue(res["ticket_code"].startswith("TCK-CSVC-"))

    def test_service_positive_praise(self):
        text = "Thầy Hùng dạy môn Công nghệ phần mềm rất nhiệt huyết và tận tâm, câu lạc bộ IT trường tổ chức sự kiện workshop xịn xò quá!"
        res = LivePlaygroundService.analyze_live_comment(text)
        self.assertEqual(res["sentiment"], "Positive")
        self.assertGreaterEqual(res["confidence_percent"], 80.0)

    def test_endpoint_playground_analyze_success(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = 1
            sess["logged_in"] = True

        res = self.client.post("/api/v1/social/playground/analyze", json={
            "text": "Cổng đăng ký tín chỉ dkmh hôm nay sập liên tục, đến hạn nộp học phí mà ngân hàng báo lỗi!"
        })
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["status"], "success")
        self.assertIn("data", data)
        self.assertIn("ticket_code", data["data"])

    def test_endpoint_playground_analyze_empty_error(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = 1
            sess["logged_in"] = True

        res = self.client.post("/api/v1/social/playground/analyze", json={"text": "   "})
        self.assertEqual(res.status_code, 400)
        data = res.get_json()
        self.assertEqual(data["status"], "error")

if __name__ == '__main__':
    unittest.main()

