# -*- coding: utf-8 -*-
"""
Unit Tests for DecisionSupportAgent — Giai đoạn bổ sung Decision Support Agent.

Yêu cầu kỹ thuật:
- Hoàn toàn độc lập: KHÔNG kết nối SQL Server và KHÔNG khởi động Flask.
- 10 kịch bản kiểm thử bắt buộc:
  1. Dữ liệu đầu vào đầy đủ.
  2. Dữ liệu không có bình luận.
  3. Chủ đề không có bình luận tiêu cực.
  4. Số lượng mẫu nhỏ.
  5. Không có dữ liệu kỳ trước.
  6. Tỷ lệ tăng trưởng âm.
  7. Dữ liệu thiếu trường.
  8. Khuyến nghị có bằng chứng liên quan.
  9. Không tự tạo số liệu.
  10. Các trường hợp lỗi.
"""

import unittest
from unittest.mock import patch, MagicMock
from datetime import datetime
from services.decision_support_agent import (
    DecisionSupportAgent,
    ALLOWED_TOPICS,
    ALLOWED_SENTIMENTS,
    ALLOWED_DEPARTMENTS,
    ALLOWED_PRIORITIES,
    ALLOWED_CONFIDENCES
)


class TestDecisionSupportAgent(unittest.TestCase):
    """Bộ kiểm thử unit test độc lập cho DecisionSupportAgent."""

    # ──────────────────────────────────────────────────────────────────────────
    # TEST 1: DỮ LIỆU ĐẦU VÀO ĐẦY ĐỦ
    # ──────────────────────────────────────────────────────────────────────────
    def test_01_full_input_data(self):
        """1. Kiểm thử dữ liệu đầu vào đầy đủ (bài viết, bình luận, đa chủ đề, thời gian, tương tác)."""
        items = [
            # Tuyển sinh (4 items: 3 Pos, 1 Neg)
            {"id": "P1", "type": "post", "content": "Thông báo tuyển sinh Đại học chính quy năm 2026", "sentiment": "Positive", "topic": "Tuyển sinh", "date": datetime(2026, 10, 1, 8, 0), "engagement": 120},
            {"id": "C1_1", "type": "comment", "content": "Em muốn hỏi ngành Khoa học máy tính xét tuyển thế nào ạ?", "sentiment": "Positive", "topic": "Tuyển sinh", "date": datetime(2026, 10, 1, 9, 0), "engagement": 15},
            {"id": "C1_2", "type": "comment", "content": "Trường có chính sách học bổng đầu vào rất tốt!", "sentiment": "Positive", "topic": "Tuyển sinh", "date": datetime(2026, 10, 1, 10, 0), "engagement": 25},
            {"id": "C1_3", "type": "comment", "content": "Gọi hotline tư vấn tuyển sinh mãi không có ai nhấc máy", "sentiment": "Negative", "topic": "Tuyển sinh", "date": datetime(2026, 10, 1, 11, 0), "engagement": 30},

            # Học phí và học bổng (5 items: 1 Pos, 3 Neg, 1 Neu)
            {"id": "P2", "type": "post", "content": "Công bố quỹ học bổng doanh nghiệp 10 tỷ đồng", "sentiment": "Positive", "topic": "Học phí và học bổng", "date": datetime(2026, 10, 2, 8, 0), "engagement": 200},
            {"id": "C2_1", "type": "comment", "content": "Học phí năm nay tăng cao quá so với thông báo ban đầu", "sentiment": "Negative", "topic": "Học phí và học bổng", "date": datetime(2026, 10, 2, 9, 30), "engagement": 85},
            {"id": "C2_2", "type": "comment", "content": "Xét học bổng tiêu chí mập mờ, không minh bạch", "sentiment": "Negative", "topic": "Học phí và học bổng", "date": datetime(2026, 10, 2, 10, 0), "engagement": 60},
            {"id": "C2_3", "type": "comment", "content": "Mong nhà trường có chính sách gia hạn nộp học phí", "sentiment": "Negative", "topic": "Học phí và học bổng", "date": datetime(2026, 10, 2, 11, 0), "engagement": 40},
            {"id": "C2_4", "type": "comment", "content": "Bao giờ có thông báo nộp học phí kỳ 2 vậy ạ?", "sentiment": "Neutral", "topic": "Học phí và học bổng", "date": datetime(2026, 10, 2, 12, 0), "engagement": 10},

            # Cơ sở vật chất (6 items: 4 Neg, 2 Neu)
            {"id": "P3", "type": "post", "content": "Hình ảnh khuôn viên giảng đường khu B mới sửa sang", "sentiment": "Neutral", "topic": "Cơ sở vật chất", "date": datetime(2026, 10, 3, 8, 0), "engagement": 50},
            {"id": "C3_1", "type": "comment", "content": "Phòng máy B302 hỏng điều hòa cả tuần nay nóng không thở được", "sentiment": "Negative", "topic": "Cơ sở vật chất", "date": datetime(2026, 10, 3, 9, 0), "engagement": 75},
            {"id": "C3_2", "type": "comment", "content": "Máy tính phòng lab 4 đời cũ giật lag đơ liên tục", "sentiment": "Negative", "topic": "Cơ sở vật chất", "date": datetime(2026, 10, 3, 10, 0), "engagement": 90},
            {"id": "C3_3", "type": "comment", "content": "Wifi trường chập chờn không vào được cổng nộp bài thi", "sentiment": "Negative", "topic": "Cơ sở vật chất", "date": datetime(2026, 10, 3, 11, 0), "engagement": 110},
            {"id": "C3_4", "type": "comment", "content": "Nhà vệ sinh tầng 2 bốc mùi đề nghị dọn dẹp thường xuyên", "sentiment": "Negative", "topic": "Cơ sở vật chất", "date": datetime(2026, 10, 3, 12, 0), "engagement": 45},
            {"id": "C3_5", "type": "comment", "content": "Chỗ gửi xe khu A đã mở rộng thêm chưa mọi người?", "sentiment": "Neutral", "topic": "Cơ sở vật chất", "date": datetime(2026, 10, 3, 13, 0), "engagement": 12},

            # Chất lượng đào tạo (4 items: 3 Pos, 1 Neu)
            {"id": "P4", "type": "post", "content": "Lễ tốt nghiệp và trao bằng cử nhân khóa K16", "sentiment": "Positive", "topic": "Chất lượng đào tạo", "date": datetime(2026, 10, 4, 8, 0), "engagement": 300},
            {"id": "C4_1", "type": "comment", "content": "Thầy cô khoa CNTT rất nhiệt tình và chuyên môn cao!", "sentiment": "Positive", "topic": "Chất lượng đào tạo", "date": datetime(2026, 10, 4, 9, 0), "engagement": 55},
            {"id": "C4_2", "type": "comment", "content": "Chương trình thực tập doanh nghiệp rất thực tế và bổ ích", "sentiment": "Positive", "topic": "Chất lượng đào tạo", "date": datetime(2026, 10, 4, 10, 0), "engagement": 70},
            {"id": "C4_3", "type": "comment", "content": "Cho em hỏi lịch thi chuẩn đầu ra tiếng Anh đợt này", "sentiment": "Neutral", "topic": "Chất lượng đào tạo", "date": datetime(2026, 10, 4, 11, 0), "engagement": 8},

            # Trải nghiệm sinh viên (3 items: 2 Pos, 1 Neu)
            {"id": "P5", "type": "post", "content": "Ngày hội Chào đón Tân sinh viên 2026", "sentiment": "Positive", "topic": "Trải nghiệm sinh viên", "date": datetime(2026, 10, 5, 8, 0), "engagement": 250},
            {"id": "C5_1", "type": "comment", "content": "CLB Văn nghệ biểu diễn đỉnh chóp quá!", "sentiment": "Positive", "topic": "Trải nghiệm sinh viên", "date": datetime(2026, 10, 5, 9, 0), "engagement": 95},
            {"id": "C5_2", "type": "comment", "content": "Thủ tục đăng ký vé xe bus tháng làm ở phòng nào ạ?", "sentiment": "Neutral", "topic": "Trải nghiệm sinh viên", "date": datetime(2026, 10, 5, 10, 0), "engagement": 5}
        ]

        prior_data = {"total_items": 18, "negative_count": 5}
        res = DecisionSupportAgent.analyze_decision_support(items, prior_period_data=prior_data)

        self.assertTrue(res["success"])
        self.assertTrue(res["has_data"])
        self.assertEqual(res["metadata"]["total_items"], 22)
        self.assertEqual(res["metadata"]["total_posts"], 5)
        self.assertEqual(res["metadata"]["total_comments"], 17)
        self.assertEqual(res["metadata"]["reliability"], "High")
        self.assertFalse(res["metadata"]["is_small_sample"])

        # Kiểm tra cấu trúc 3 tầng và các trường bắt buộc trên từng quyết định
        decisions = res["decisions"]
        self.assertGreater(len(decisions), 0)
        for d in decisions:
            self.assertIn("decision_id", d)
            self.assertIn("title", d)
            self.assertIn("category", d)
            self.assertIn(d["category"], ALLOWED_TOPICS)
            self.assertIn(d["priority"], ALLOWED_PRIORITIES)
            self.assertIn(d["confidence"], ALLOWED_CONFIDENCES)
            self.assertIn(d["target_department"], ALLOWED_DEPARTMENTS)
            self.assertIn(d["timeframe"], ["Ngay lập tức", "1-2 tuần", "Trong tháng"])

            # 3 Tầng nhận thức: Facts, Inferences, Proposals
            self.assertIsInstance(d["facts"], list)
            self.assertGreater(len(d["facts"]), 0)
            self.assertIsInstance(d["inferences"], list)
            self.assertGreater(len(d["inferences"]), 0)
            self.assertIsInstance(d["proposals"], list)
            self.assertGreater(len(d["proposals"]), 0)

            # Rationale và Evidence Citations
            self.assertIsInstance(d["rationale"], str)
            self.assertTrue(len(d["rationale"].strip()) > 0)
            self.assertIsInstance(d["evidence_citations"], list)
            self.assertGreater(len(d["evidence_citations"]), 0)

            # Kiểm tra cờ Needs Human Confirmation
            self.assertIn("needs_human_confirmation", d)
            self.assertIsInstance(d["needs_human_confirmation"], bool)

    # ──────────────────────────────────────────────────────────────────────────
    # TEST 2: DỮ LIỆU KHÔNG CÓ BÌNH LUẬN
    # ──────────────────────────────────────────────────────────────────────────
    def test_02_no_comments_data(self):
        """2. Kiểm thử dữ liệu chỉ có bài viết (không có bất kỳ bình luận nào)."""
        items = [
            {"id": "P1", "type": "post", "content": "Thông báo kế hoạch đào tạo kỳ 1", "sentiment": "Positive", "topic": "Chất lượng đào tạo", "engagement": 10},
            {"id": "P2", "type": "post", "content": "Bảo trì hệ thống máy chủ thư viện", "sentiment": "Neutral", "topic": "Cơ sở vật chất", "engagement": 5},
            {"id": "P3", "type": "post", "content": "Tạm hoãn lịch thi do sự cố điện", "sentiment": "Negative", "topic": "Cơ sở vật chất", "engagement": 40},
            {"id": "P4", "type": "post", "content": "Khai giảng khóa học trực tuyến", "sentiment": "Positive", "topic": "Tuyển sinh", "engagement": 25},
            {"id": "P5", "type": "post", "content": "Hội thảo việc làm sinh viên", "sentiment": "Positive", "topic": "Trải nghiệm sinh viên", "engagement": 30},
            {"id": "P6", "type": "post", "content": "Thông báo học bổng tài năng", "sentiment": "Positive", "topic": "Học phí và học bổng", "engagement": 50}
        ]

        res = DecisionSupportAgent.analyze_decision_support(items)
        self.assertTrue(res["success"])
        self.assertEqual(res["metadata"]["total_comments"], 0)
        self.assertEqual(res["metadata"]["total_posts"], 6)

        # Đảm bảo bằng chứng trích dẫn không có loại nào là comment
        for d in res["decisions"]:
            for cit in d["evidence_citations"]:
                self.assertEqual(cit["item_type"], "post")
                self.assertNotEqual(cit["item_type"], "comment")

            # Facts phải phản ánh trung thực việc không có bình luận
            facts_text = " ".join(d["facts"])
            self.assertTrue(
                ("không có bình luận" in facts_text.lower()) or ("chỉ bao gồm bài viết" in facts_text.lower()),
                f"Facts không nêu rõ dữ liệu thiếu bình luận: {facts_text}"
            )

    # ──────────────────────────────────────────────────────────────────────────
    # TEST 3: CHỦ ĐỀ KHÔNG CÓ BÌNH LUẬN TIÊU CỰC
    # ──────────────────────────────────────────────────────────────────────────
    def test_03_topic_without_negative_feedback(self):
        """3. Kiểm thử chủ đề hoàn toàn không có phản hồi tiêu cực (Điểm sáng & Cơ hội)."""
        items = [
            {"id": "P1", "type": "post", "content": "Giảng viên xuất sắc nhận giải thưởng quốc tế", "sentiment": "Positive", "topic": "Chất lượng đào tạo", "engagement": 150},
            {"id": "C1", "type": "comment", "content": "Thầy dạy cực kỳ có tâm, em học hỏi được rất nhiều", "sentiment": "Positive", "topic": "Chất lượng đào tạo", "engagement": 40},
            {"id": "C2", "type": "comment", "content": "Khoa mình chất lượng đào tạo số 1", "sentiment": "Positive", "topic": "Chất lượng đào tạo", "engagement": 60},
            {"id": "C3", "type": "comment", "content": "Giáo trình cập nhật công nghệ mới rất hay", "sentiment": "Positive", "topic": "Chất lượng đào tạo", "engagement": 35},
            {"id": "C4", "type": "comment", "content": "Khóa học rất hữu ích", "sentiment": "Positive", "topic": "Chất lượng đào tạo", "engagement": 20},
            {"id": "C5", "type": "comment", "content": "Lịch học học kỳ sau có chưa ạ?", "sentiment": "Neutral", "topic": "Chất lượng đào tạo", "engagement": 10}
        ]

        res = DecisionSupportAgent.analyze_decision_support(items)
        self.assertTrue(res["success"])

        # Kiểm tra Topic Overview
        topic_ov = next((t for t in res["summary"]["topic_overview"] if t["topic"] == "Chất lượng đào tạo"), None)
        self.assertIsNotNone(topic_ov)
        self.assertEqual(topic_ov["negative_count"], 0)
        self.assertEqual(topic_ov["negative_ratio"], 0.0)
        self.assertEqual(topic_ov["positive_count"], 5)

        # Quyết định sinh ra phải được nhận diện là cơ hội/thế mạnh (PositiveStrength)
        dec_list = [d for d in res["decisions"] if d["category"] == "Chất lượng đào tạo"]
        self.assertGreater(len(dec_list), 0)
        for dec in dec_list:
            self.assertEqual(dec.get("issue_type"), "PositiveStrength")
            self.assertIn("thế mạnh", dec["title"].lower())
            # Không được gán mức độ High crisis
            self.assertNotEqual(dec["priority"], "High")
            # Đề xuất phải tập trung vào truyền thông và duy trì chất lượng
            proposals_text = " ".join(dec["proposals"]).lower()
            self.assertTrue("truyền thông" in proposals_text or "khen thưởng" in proposals_text or "chất lượng" in proposals_text)

    # ──────────────────────────────────────────────────────────────────────────
    # TEST 4: SỐ LƯỢNG MẪU NHỎ (< 5 NỘI DUNG)
    # ──────────────────────────────────────────────────────────────────────────
    def test_04_small_sample_size(self):
        """4. Kiểm thử tập dữ liệu quy mô mẫu nhỏ (dưới 5 nội dung) — bắt buộc hạ Priority và gán Low confidence."""
        items = [
            {"id": "P1", "type": "post", "content": "Phòng học B2 hỏng điều hòa", "sentiment": "Negative", "topic": "Cơ sở vật chất", "engagement": 5},
            {"id": "C1", "type": "comment", "content": "Nóng quá không học được", "sentiment": "Negative", "topic": "Cơ sở vật chất", "engagement": 3},
            {"id": "C2", "type": "comment", "content": "Hôm nay mát mẻ hơn rồi", "sentiment": "Positive", "topic": "Cơ sở vật chất", "engagement": 1}
        ]

        res = DecisionSupportAgent.analyze_decision_support(items)
        self.assertTrue(res["success"])
        self.assertEqual(res["metadata"]["total_items"], 3)
        self.assertTrue(res["metadata"]["is_small_sample"])
        self.assertEqual(res["metadata"]["reliability"], "Low")
        self.assertIsNotNone(res["metadata"]["sample_warning"])

        # Mọi quyết định trong mẫu nhỏ BẮT BUỘC Priority <= Medium, Confidence = Low, Needs Confirmation = True
        for d in res["decisions"]:
            self.assertNotEqual(d["priority"], "High", f"Quyết định trên mẫu nhỏ bị gán High trái quy định: {d['title']}")
            self.assertEqual(d["confidence"], "Low")
            self.assertTrue(d["needs_human_confirmation"])
            self.assertIn("mẫu", d["human_confirmation_reason"].lower())

    # ──────────────────────────────────────────────────────────────────────────
    # TEST 5: KHÔNG CÓ DỮ LIỆU KỲ TRƯỚC
    # ──────────────────────────────────────────────────────────────────────────
    def test_05_no_prior_period_data(self):
        """5. Kiểm thử khi không có dữ liệu kỳ trước — tuyệt đối không tự tạo tỷ lệ tăng trưởng ảo."""
        items = [
            {"id": "P1", "type": "post", "content": "Thông tin học phí năm học 2026", "sentiment": "Neutral", "topic": "Học phí và học bổng"},
            {"id": "C1", "type": "comment", "content": "Mức phí khá cao", "sentiment": "Negative", "topic": "Học phí và học bổng"},
            {"id": "C2", "type": "comment", "content": "Có chính sách học bổng tốt", "sentiment": "Positive", "topic": "Học phí và học bổng"},
            {"id": "C3", "type": "comment", "content": "Học phí vừa phải", "sentiment": "Positive", "topic": "Học phí và học bổng"},
            {"id": "C4", "type": "comment", "content": "Rất mong được hỗ trợ", "sentiment": "Positive", "topic": "Học phí và học bổng"},
            {"id": "C5", "type": "comment", "content": "Tôi đồng ý", "sentiment": "Neutral", "topic": "Học phí và học bổng"}
        ]

        res = DecisionSupportAgent.analyze_decision_support(items, prior_period_data=None)
        self.assertTrue(res["success"])
        self.assertFalse(res["metadata"]["has_prior_period"])

        temp_ov = res["summary"]["temporal_overview"]
        self.assertFalse(temp_ov["has_prior_data"])
        self.assertIsNone(temp_ov["volume_growth_rate"])
        self.assertIsNone(temp_ov["growth_description"])

        # Kiểm tra Facts không chứa tỷ lệ phần trăm tăng trưởng giả mạo
        for d in res["decisions"]:
            for f in d["facts"]:
                self.assertNotIn("tăng trưởng %", f)
            facts_text = " ".join(d["facts"])
            self.assertTrue("chưa có số liệu kỳ trước" in facts_text.lower() or "không có dữ liệu kỳ trước" in facts_text.lower())

    # ──────────────────────────────────────────────────────────────────────────
    # TEST 6: TỶ LỆ TĂNG TRƯỞNG ÂM
    # ──────────────────────────────────────────────────────────────────────────
    def test_06_negative_growth_rate(self):
        """6. Kiểm thử tỷ lệ tăng trưởng âm (khối lượng thảo luận kỳ này giảm so với kỳ trước)."""
        current_items = [
            {"id": f"P_{i}", "type": "post", "content": f"Bài viết {i}", "sentiment": "Positive", "topic": "Tuyển sinh"}
            for i in range(15)
        ]
        # Kỳ trước có 50 nội dung -> Kỳ này có 15 nội dung -> Giảm 70%
        prior_data = {"total_items": 50, "negative_count": 10}

        res = DecisionSupportAgent.analyze_decision_support(current_items, prior_period_data=prior_data)
        self.assertTrue(res["success"])
        self.assertTrue(res["metadata"]["has_prior_period"])

        temp_ov = res["summary"]["temporal_overview"]
        self.assertTrue(temp_ov["has_prior_data"])
        self.assertEqual(temp_ov["volume_growth_rate"], -0.7)
        self.assertEqual(temp_ov["growth_rate_pct"], -70.0)
        self.assertIn("suy giảm 70.0%", temp_ov["growth_description"].lower())

    # ──────────────────────────────────────────────────────────────────────────
    # TEST 7: DỮ LIỆU THIẾU TRƯỜNG
    # ──────────────────────────────────────────────────────────────────────────
    def test_07_missing_fields_graceful_handling(self):
        """7. Kiểm thử dữ liệu thiếu trường (thiếu id, engagement=None, date=sai định dạng, text rỗng)."""
        malformed_items = [
            {"content": "Chỉ có nội dung văn bản tuyển sinh", "sentiment": "Positive"},  # Thiếu id, type, topic, date, engagement
            {"id": 102, "sentiment": "Negative", "topic": "Cơ sở vật chất", "engagement": None, "date": "invalid_date_format"},  # Thiếu content, date sai, engagement None
            {"id": 103, "content": "   ", "sentiment": "Neutral", "engagement": "abc"},  # Content toàn khoảng trắng, engagement chuỗi
            {"id": 104, "content": "Thầy cô rất nhiệt tình", "sentiment": "Positive", "topic": "Chất lượng đào tạo", "engagement": 15},
            {"id": 105, "content": "Khuôn viên đẹp", "sentiment": "Positive", "topic": "Trải nghiệm sinh viên", "engagement": 20},
            {"id": 106, "content": "Học phí hợp lý", "sentiment": "Positive", "topic": "Học phí và học bổng", "engagement": 30}
        ]

        res = DecisionSupportAgent.analyze_decision_support(malformed_items)
        self.assertTrue(res["success"])
        self.assertEqual(res["metadata"]["total_items"], 6)

        # Đảm bảo hệ thống không bị crash và gán mặc định an toàn
        for t in res["summary"]["topic_overview"]:
            self.assertGreaterEqual(t["total_engagement"], 0)

        for d in res["decisions"]:
            self.assertIsInstance(d["facts"], list)
            self.assertIsInstance(d["proposals"], list)

    # ──────────────────────────────────────────────────────────────────────────
    # TEST 8: KHUYẾN NGHỊ CÓ BẰNG CHỨNG LIÊN QUAN
    # ──────────────────────────────────────────────────────────────────────────
    def test_08_evidence_linkage(self):
        """8. Kiểm thử mọi khuyến nghị đều liên kết trực tiếp với dữ liệu bài viết/bình luận làm bằng chứng."""
        items = [
            {"id": "POST_FACILITY_99", "type": "post", "content": "Thông báo bảo dưỡng phòng lab A", "sentiment": "Neutral", "topic": "Cơ sở vật chất", "engagement": 10},
            {"id": "CMT_FACILITY_101", "type": "comment", "content": "Máy tính phòng A10 hỏng chuột và bàn phím đề nghị thay mới", "sentiment": "Negative", "topic": "Cơ sở vật chất", "engagement": 45},
            {"id": "CMT_FACILITY_102", "type": "comment", "content": "Điều hòa chảy nước xuống bàn học rất nguy hiểm", "sentiment": "Negative", "topic": "Cơ sở vật chất", "engagement": 60},
            {"id": "CMT_FACILITY_103", "type": "comment", "content": "Ghế ngồi gãy chưa được sửa", "sentiment": "Negative", "topic": "Cơ sở vật chất", "engagement": 30},
            {"id": "CMT_FACILITY_104", "type": "comment", "content": "Mạng wifi phòng lab mất kết nối", "sentiment": "Negative", "topic": "Cơ sở vật chất", "engagement": 25},
            {"id": "CMT_FACILITY_105", "type": "comment", "content": "Phòng thực hành rộng rãi", "sentiment": "Positive", "topic": "Cơ sở vật chất", "engagement": 5}
        ]

        res = DecisionSupportAgent.analyze_decision_support(items)
        self.assertTrue(res["success"])

        facility_decisions = [d for d in res["decisions"] if d["category"] == "Cơ sở vật chất"]
        self.assertGreater(len(facility_decisions), 0)

        for d in facility_decisions:
            citations = d["evidence_citations"]
            self.assertGreater(len(citations), 0)

            # Phải trích dẫn trúng ID có trong dữ liệu thật
            cited_ids = [c["item_id"] for c in citations]
            for c_id in cited_ids:
                self.assertIn(c_id, ["POST_FACILITY_99", "CMT_FACILITY_101", "CMT_FACILITY_102", "CMT_FACILITY_103", "CMT_FACILITY_104", "CMT_FACILITY_105"])

            # Đoạn trích dẫn không được rỗng
            for c in citations:
                self.assertTrue(len(c["snippet"].strip()) > 0)
                self.assertIn(c["sentiment"], ALLOWED_SENTIMENTS)
                self.assertEqual(c["topic"], "Cơ sở vật chất")

    # ──────────────────────────────────────────────────────────────────────────
    # TEST 9: KHÔNG TỰ TẠO SỐ LIỆU
    # ──────────────────────────────────────────────────────────────────────────
    def test_09_no_data_hallucination(self):
        """9. Kiểm thử tính toàn vẹn số liệu: Toàn bộ thống kê khớp chính xác từng đơn vị với đầu vào."""
        items = [
            {"id": 1, "sentiment": "Positive", "topic": "Tuyển sinh", "engagement": 12},
            {"id": 2, "sentiment": "Positive", "topic": "Tuyển sinh", "engagement": 18},
            {"id": 3, "sentiment": "Negative", "topic": "Học phí và học bổng", "engagement": 25},
            {"id": 4, "sentiment": "Negative", "topic": "Học phí và học bổng", "engagement": 30},
            {"id": 5, "sentiment": "Negative", "topic": "Học phí và học bổng", "engagement": 15},
            {"id": 6, "sentiment": "Neutral", "topic": "Chất lượng đào tạo", "engagement": 7},
            {"id": 7, "sentiment": "Neutral", "topic": "Khác", "engagement": 3}
        ]

        res = DecisionSupportAgent.analyze_decision_support(items)
        self.assertTrue(res["success"])

        # 1. Tổng số bản ghi
        self.assertEqual(res["metadata"]["total_items"], 7)

        # 2. Tổng số cảm xúc
        sent_ov = res["summary"]["sentiment_overview"]
        self.assertEqual(sent_ov["positive_count"], 2)
        self.assertEqual(sent_ov["negative_count"], 3)
        self.assertEqual(sent_ov["neutral_count"], 2)

        self.assertEqual(sent_ov["positive_ratio"], round(2 / 7, 4))
        self.assertEqual(sent_ov["negative_ratio"], round(3 / 7, 4))
        self.assertEqual(sent_ov["neutral_ratio"], round(2 / 7, 4))

        # 3. Thống kê từng chủ đề
        topic_map = {t["topic"]: t for t in res["summary"]["topic_overview"]}

        # Học phí và học bổng: 3 Neg, 0 Pos, 0 Neu, Eng = 70
        hp_stat = topic_map["Học phí và học bổng"]
        self.assertEqual(hp_stat["volume"], 3)
        self.assertEqual(hp_stat["negative_count"], 3)
        self.assertEqual(hp_stat["positive_count"], 0)
        self.assertEqual(hp_stat["total_engagement"], 70)

        # Tuyển sinh: 2 Pos, 0 Neg, 0 Neu, Eng = 30
        ts_stat = topic_map["Tuyển sinh"]
        self.assertEqual(ts_stat["volume"], 2)
        self.assertEqual(ts_stat["positive_count"], 2)
        self.assertEqual(ts_stat["negative_count"], 0)
        self.assertEqual(ts_stat["total_engagement"], 30)

        # Cơ sở vật chất: Không có trong đầu vào -> Không xuất hiện trong topic overview
        self.assertNotIn("Cơ sở vật chất", topic_map)

    # ──────────────────────────────────────────────────────────────────────────
    # TEST 10: CÁC TRƯỜNG HỢP LỖI VÀ BIÊN (EDGE CASES)
    # ──────────────────────────────────────────────────────────────────────────
    def test_10_error_handling_and_edge_cases(self):
        """10. Kiểm thử các trường hợp lỗi: danh sách rỗng, đầu vào sai kiểu, sentiment lạ, kỳ trước = 0."""
        # 10.1 Danh sách rỗng
        empty_res = DecisionSupportAgent.analyze_decision_support([])
        self.assertTrue(empty_res["success"])
        self.assertFalse(empty_res["has_data"])
        self.assertEqual(empty_res["metadata"]["total_items"], 0)
        self.assertEqual(len(empty_res["decisions"]), 0)

        # 10.2 Đầu vào không phải list -> Bắt buộc ném TypeError rõ ràng
        with self.assertRaises(TypeError):
            DecisionSupportAgent.analyze_decision_support(None)

        with self.assertRaises(TypeError):
            DecisionSupportAgent.analyze_decision_support("invalid_string_input")

        with self.assertRaises(TypeError):
            DecisionSupportAgent.analyze_decision_support({"items": []})

        # 10.3 Đầu vào chứa phần tử không phải dict
        mixed_items = [
            None,
            "chỉ là chuỗi",
            12345,
            {"id": "OK1", "content": "Học phí minh bạch", "sentiment": "Positive", "topic": "Học phí và học bổng"}
        ]
        res_mixed = DecisionSupportAgent.analyze_decision_support(mixed_items)
        self.assertTrue(res_mixed["success"])
        self.assertEqual(res_mixed["metadata"]["total_items"], 1)

        # 10.4 Sentiment và Topic hoàn toàn lạ
        weird_items = [
            {"id": 1, "content": "Nội dung", "sentiment": "SuperAngry", "topic": "Công nghệ Blockchain"}
        ]
        res_weird = DecisionSupportAgent.analyze_decision_support(weird_items)
        self.assertTrue(res_weird["success"])
        # Sentiment lạ được chuẩn hóa an toàn về Neutral, Topic lạ về Khác
        self.assertEqual(res_weird["summary"]["sentiment_overview"]["neutral_count"], 1)
        self.assertEqual(res_weird["summary"]["topic_overview"][0]["topic"], "Khác")

        # 10.5 Kỳ trước có 0 nội dung -> Xử lý an toàn phép chia cho 0
        zero_prior = {"total_items": 0, "negative_count": 0}
        curr_items = [{"id": 1, "sentiment": "Positive", "topic": "Tuyển sinh"}]
        res_zero_prior = DecisionSupportAgent.analyze_decision_support(curr_items, prior_period_data=zero_prior)
        self.assertTrue(res_zero_prior["success"])
        self.assertIsNone(res_zero_prior["summary"]["temporal_overview"]["volume_growth_rate"])
        self.assertIn("0 nội dung", res_zero_prior["summary"]["temporal_overview"]["growth_description"])

        # 10.6 Hàm chuyển đổi legacy recommendations hoạt động trơn tru
        legacy = DecisionSupportAgent.to_legacy_recommendations(res_weird)
        self.assertIsInstance(legacy, list)

    # ──────────────────────────────────────────────────────────────────────────
    # TEST 11: GENERATE RECOMMENDATIONS KHÔNG GỌI GEMINI (DS-HIGH-01)
    # ──────────────────────────────────────────────────────────────────────────
    @patch("services.social_recommendation_service.db")
    @patch("services.decision_support_agent.DecisionSupportAgent.evaluate_dataset")
    def test_11_generate_recommendations_no_gemini_in_decision_support_mode(self, mock_evaluate, mock_db):
        """11. DS-HIGH-01: Generate Recommendations không gọi Gemini khi sử dụng chế độ Decision Support."""
        from services.social_recommendation_service import SocialRecommendationService

        mock_evaluate.return_value = {
            "success": True,
            "dataset_id": 99,
            "has_data": True,
            "metadata": {"total_items": 10},
            "summary": {"sentiment_overview": {}, "topic_overview": [], "temporal_overview": {}},
            "prominent_issues": [],
            "decisions": [
                {
                    "decision_id": "DEC_1",
                    "title": "Nâng cao chất lượng",
                    "category": "Chất lượng đào tạo",
                    "facts": ["Fact 1"],
                    "inferences": ["Infer 1"],
                    "proposals": ["Prop 1"],
                    "priority": "Medium",
                    "confidence": "High",
                    "target_department": "Công tác sinh viên",
                    "timeframe": "1-2 tuần",
                    "rationale": "Lý do",
                    "evidence_citations": [],
                    "needs_human_confirmation": False
                }
            ],
            "recommendations_count": 1,
            "requires_human_review_count": 0,
            "message": "Hoàn tất"
        }

        # Gọi với use_gemini=False (chế độ mặc định của hệ thống hiện tại)
        res = SocialRecommendationService.generate_recommendations(dataset_id=99, user_id=1, use_gemini=False)

        # Khẳng định: Hoàn toàn không gọi database.get_key_rotator()
        mock_db.get_key_rotator.assert_not_called()
        mock_evaluate.assert_called_once_with(99, 1)
        self.assertTrue(res["success"])
        self.assertEqual(res["total_recommendations"], 1)
        self.assertIn("decision_support", res)

    # ──────────────────────────────────────────────────────────────────────────
    # TEST 12: GET DECISION-SUPPORT LÀ READ-ONLY, KHÔNG DELETE/INSERT (DS-MED-01)
    # ──────────────────────────────────────────────────────────────────────────
    @patch("database.save_social_recommendations")
    @patch("database.get_social_comments_by_post")
    @patch("database.get_social_posts_by_dataset")
    @patch("database.get_social_dataset_by_id")
    def test_12_get_decision_support_read_only_no_delete_insert(self, mock_get_dataset, mock_get_posts, mock_get_cmts, mock_save_recs):
        """12. DS-MED-01: GET decision-support là Read-Only, tuyệt đối không thực hiện DELETE hoặc INSERT."""
        mock_get_dataset.return_value = {
            "DatasetID": 10,
            "DatasetName": "Test Dataset",
            "AnalysisStatus": "Analyzed"
        }
        mock_get_posts.return_value = [
            {"PostID": 1, "Content": "Bài viết test", "OverallSentiment": "Positive", "PrimaryTopic": "Tuyển sinh", "PostedDate": None, "LikeCount": 5, "CommentCount": 0, "ShareCount": 0}
        ]
        mock_get_cmts.return_value = []

        # Xóa cache store trước khi test
        DecisionSupportAgent._decision_store.pop(10, None)

        res = DecisionSupportAgent.get_decision_support(dataset_id=10, user_id=1)

        self.assertTrue(res["success"])
        # db.save_social_recommendations (nơi thực hiện DELETE và INSERT) tuyệt đối không được gọi
        mock_save_recs.assert_not_called()

    # ──────────────────────────────────────────────────────────────────────────
    # TEST 13: POST DECISION-SUPPORT THỰC HIỆN TÍNH TOÁN VÀ GỌI LƯU (DS-MED-01)
    # ──────────────────────────────────────────────────────────────────────────
    @patch("database.save_social_recommendations")
    @patch("database.get_social_comments_by_post")
    @patch("database.get_social_posts_by_dataset")
    @patch("database.get_social_dataset_by_id")
    def test_13_post_decision_support_workflow_and_save(self, mock_get_dataset, mock_get_posts, mock_get_cmts, mock_save_recs):
        """13. DS-MED-01: POST decision-support thực hiện đúng luồng tính toán và gọi lưu dữ liệu (save_to_db=True)."""
        mock_get_dataset.return_value = {
            "DatasetID": 20,
            "DatasetName": "Test Dataset POST",
            "AnalysisStatus": "Analyzed"
        }
        mock_get_posts.return_value = [
            {"PostID": 2, "Content": "Phòng học quá nóng", "OverallSentiment": "Negative", "PrimaryTopic": "Cơ sở vật chất", "PostedDate": None, "LikeCount": 10, "CommentCount": 0, "ShareCount": 0}
        ]
        mock_get_cmts.return_value = []

        res = DecisionSupportAgent.evaluate_dataset(dataset_id=20, user_id=1, save_to_db=True)

        self.assertTrue(res["success"])
        # db.save_social_recommendations BẮT BUỘC được gọi 1 lần khi save_to_db=True
        mock_save_recs.assert_called_once()
        saved_args = mock_save_recs.call_args[0]
        self.assertEqual(saved_args[0], 20)  # dataset_id
        self.assertIsInstance(saved_args[1], list)  # recs_list

        # Kết quả cũng phải được lưu trữ trong in-memory store
        cached = DecisionSupportAgent.get_saved_decision_support(20)
        self.assertIsNotNone(cached)
        self.assertEqual(cached["dataset_id"], 20)

    # ──────────────────────────────────────────────────────────────────────────
    # TEST 14: RATIONALE POSITIVE STRENGTH PHẢN ÁNH CHÍNH XÁC TỶ LỆ TÍCH CỰC (DS-MED-02)
    # ──────────────────────────────────────────────────────────────────────────
    def test_14_rationale_positive_strength_reflects_actual_positive_ratio(self):
        """14. DS-MED-02: Rationale của PositiveStrength phản ánh chính xác tỷ lệ tích cực, không đồng nhất 0% tiêu cực với 100% tích cực."""
        # 4 Positive, 2 Neutral, 0 Negative (Tổng 6 items)
        # positive_ratio = 4/6 = 66.7%, negative_ratio = 0%
        items = [
            {"id": "P1", "sentiment": "Positive", "topic": "Chất lượng đào tạo"},
            {"id": "C1", "sentiment": "Positive", "topic": "Chất lượng đào tạo"},
            {"id": "C2", "sentiment": "Positive", "topic": "Chất lượng đào tạo"},
            {"id": "C3", "sentiment": "Positive", "topic": "Chất lượng đào tạo"},
            {"id": "C4", "sentiment": "Neutral", "topic": "Chất lượng đào tạo"},
            {"id": "C5", "sentiment": "Neutral", "topic": "Chất lượng đào tạo"},
        ]

        res = DecisionSupportAgent.analyze_decision_support(items)
        self.assertTrue(res["success"])

        dec = next((d for d in res["decisions"] if d["category"] == "Chất lượng đào tạo"), None)
        self.assertIsNotNone(dec)
        self.assertEqual(dec.get("issue_type"), "PositiveStrength")

        rationale = dec["rationale"]
        # Khẳng định câu rationale phản ánh chính xác 66.7% và (4/6)
        self.assertIn("66.7%", rationale, f"Rationale không hiển thị đúng tỷ lệ tích cực: {rationale}")
        self.assertIn("4/6", rationale, f"Rationale không hiển thị đúng số lượng tích cực: {rationale}")
        self.assertIn("0/6", rationale, f"Rationale không hiển thị đúng số lượng tiêu cực: {rationale}")
        # Khẳng định KHÔNG chứa nhận định sai lệch '100% phản hồi tích cực' hoặc 'tuyệt đối (100%'
        self.assertNotIn("100% phản hồi tích cực", rationale)
        self.assertNotIn("tuyệt đối (100%", rationale)

    # ──────────────────────────────────────────────────────────────────────────
    # TEST 15: LƯU VÀ TRUY XUẤT BẢO TOÀN ĐẦY ĐỦ CÁC TRƯỜNG QUYẾT ĐỊNH (DS-HIGH-02)
    # ──────────────────────────────────────────────────────────────────────────
    def test_15_save_and_retrieve_preserves_all_decision_fields(self):
        """15. DS-HIGH-02: Lưu và truy xuất bảo toàn đầy đủ rationale, evidence_citations, needs_human_confirmation và human_confirmation_reason."""
        sample_decision_result = {
            "success": True,
            "dataset_id": 101,
            "has_data": True,
            "decisions": [
                {
                    "decision_id": "DEC_AUDIT_101",
                    "title": "Bảo dưỡng phòng thực hành máy tính",
                    "category": "Cơ sở vật chất",
                    "facts": ["3 sinh viên phản ánh chuột và máy tính đơ"],
                    "inferences": ["Ảnh hưởng trực tiếp đến giờ thực hành"],
                    "proposals": ["Thay thế phụ kiện trong 48h"],
                    "priority": "Medium",
                    "confidence": "High",
                    "target_department": "Ban quản lý",
                    "timeframe": "1-2 tuần",
                    "rationale": "Căn cứ vào dữ liệu 3 bình luận phàn nàn trực tiếp về phòng máy.",
                    "evidence_citations": [
                        {"item_id": "CMT_1", "item_type": "comment", "snippet": "Máy tính phòng A10 hỏng chuột", "sentiment": "Negative", "topic": "Cơ sở vật chất"}
                    ],
                    "needs_human_confirmation": True,
                    "human_confirmation_reason": "Cần Ban quản lý đối soát với lịch bảo dưỡng định kỳ."
                }
            ],
            "recommendations_count": 1,
            "requires_human_review_count": 1
        }

        # Lưu trữ
        DecisionSupportAgent.save_decision_support(101, sample_decision_result)

        # Truy xuất
        retrieved = DecisionSupportAgent.get_saved_decision_support(101)
        self.assertIsNotNone(retrieved)

        dec = retrieved["decisions"][0]
        # Kiểm tra bảo toàn đầy đủ 4 trường
        self.assertEqual(dec["rationale"], "Căn cứ vào dữ liệu 3 bình luận phàn nàn trực tiếp về phòng máy.")
        self.assertEqual(len(dec["evidence_citations"]), 1)
        self.assertEqual(dec["evidence_citations"][0]["item_id"], "CMT_1")
        self.assertEqual(dec["evidence_citations"][0]["snippet"], "Máy tính phòng A10 hỏng chuột")
        self.assertTrue(dec["needs_human_confirmation"])
        self.assertEqual(dec["human_confirmation_reason"], "Cần Ban quản lý đối soát với lịch bảo dưỡng định kỳ.")

    # ──────────────────────────────────────────────────────────────────────────
    # TEST 16: TO_LEGACY_RECOMMENDATIONS BẢO TOÀN TRƯỜNG MỚI VÀ TƯƠNG THÍCH CŨ (DS-HIGH-02)
    # ──────────────────────────────────────────────────────────────────────────
    def test_16_to_legacy_recommendations_preserves_new_fields_and_backward_compatibility(self):
        """16. DS-HIGH-02: to_legacy_recommendations bảo toàn các trường mới và không phá vỡ cấu trúc legacy."""
        sample_decision_result = {
            "decisions": [
                {
                    "decision_id": "DEC_1",
                    "title": "Nâng cao chất lượng tuyển sinh",
                    "facts": ["15 câu hỏi quan tâm xét tuyển"],
                    "inferences": ["Nhu cầu tư vấn ngành CNTT tăng mạnh"],
                    "proposals": ["Mở thêm webinar tư vấn"],
                    "priority": "Medium",
                    "confidence": "High",
                    "target_department": "Tuyển sinh",
                    "timeframe": "1-2 tuần",
                    "rationale": "Lượng quan tâm ngành CNTT áp đảo trong tuần tuyển sinh.",
                    "evidence_citations": [{"item_id": "P1", "item_type": "post", "snippet": "Tư vấn CNTT", "sentiment": "Positive", "topic": "Tuyển sinh"}],
                    "needs_human_confirmation": False,
                    "human_confirmation_reason": None
                }
            ]
        }

        legacy_recs = DecisionSupportAgent.to_legacy_recommendations(sample_decision_result)
        self.assertEqual(len(legacy_recs), 1)
        rec = legacy_recs[0]

        # 1. Các trường cũ bắt buộc của bảng SocialRecommendations
        self.assertIn("title", rec)
        self.assertIn("observation", rec)
        self.assertIn("evidence", rec)
        self.assertIn("priority", rec)
        self.assertIn("possible_impact", rec)
        self.assertIn("recommended_actions", rec)
        self.assertIn("target_department", rec)
        self.assertIn("timeframe", rec)
        self.assertIn("confidence", rec)

        # 2. observation và possible_impact là chuỗi văn bản sạch, KHÔNG nhồi nhét JSON thô
        self.assertIsInstance(rec["observation"], str)
        self.assertFalse(rec["observation"].startswith("{") or rec["observation"].startswith("["))
        self.assertIsInstance(rec["possible_impact"], str)
        self.assertFalse(rec["possible_impact"].startswith("{") or rec["possible_impact"].startswith("["))

        # 3. Các trường mới của Decision Support Agent được bảo toàn nguyên vẹn
        self.assertEqual(rec["rationale"], "Lượng quan tâm ngành CNTT áp đảo trong tuần tuyển sinh.")
        self.assertEqual(len(rec["evidence_citations"]), 1)
        self.assertFalse(rec["needs_human_confirmation"])
        self.assertIsNone(rec["human_confirmation_reason"])

    # ──────────────────────────────────────────────────────────────────────────
    # TEST 17: CÁC CHỨC NĂNG RECOMMENDATION CŨ VẪN HOẠT ĐỘNG BÌNH THƯỜNG
    # ──────────────────────────────────────────────────────────────────────────
    def test_17_legacy_recommendation_functions_still_operational(self):
        """17. Kiểm tra các chức năng Recommendation cũ (parsing JSON, validation) vẫn hoạt động nguyên vẹn."""
        from services.social_recommendation_service import (
            _extract_json_array,
            _validate_recommendations
        )

        sample_gemini_raw = """
        Dưới đây là khuyến nghị theo yêu cầu:
        ```json
        [
          {
            "title": "Cải thiện cơ sở vật chất phòng máy tính",
            "observation": "Nhiều sinh viên phản ánh máy tính chậm và chuột hỏng",
            "evidence": "Tỷ lệ tiêu cực 45% trên 30 phản hồi",
            "priority": "High",
            "possible_impact": "Gây gián đoạn học tập và ảnh hưởng chất lượng đào tạo",
            "recommended_actions": ["Kiểm tra toàn bộ máy tính", "Thay mới phụ kiện hỏng"],
            "target_department": "Ban quản lý",
            "timeframe": "1-2 tuần",
            "confidence": "High"
          }
        ]
        ```
        """
        extracted = _extract_json_array(sample_gemini_raw)
        self.assertIsInstance(extracted, list)
        self.assertEqual(len(extracted), 1)

        validated = _validate_recommendations(
            extracted,
            total_analyzed_items=30,
            risk_signals=[{"topic": "Cơ sở vật chất", "priority": "High", "confidence": "High", "evidence": "45% tiêu cực"}]
        )
        self.assertEqual(len(validated), 1)
        self.assertEqual(validated[0]["title"], "Cải thiện cơ sở vật chất phòng máy tính")
        self.assertEqual(validated[0]["priority"], "High")
        self.assertEqual(validated[0]["target_department"], "Ban quản lý")

    def test_17_no_false_positive_red_crisis_on_su_kien_or_positive_strength(self):
        """17. Regression: 'sự kiện'/'điều kiện' và nhóm PositiveStrength 0% tiêu cực KHÔNG bao giờ báo động Cấp 3 - Đỏ."""
        items = [
            {
                "id": 8735,
                "type": "post",
                "content": "TRƯỜNG ĐẠI HỌC VĂN LANG CÓ GÌ HOT? khám phá sự kiện, điều kiện học tập và khuôn viên",
                "sentiment": "Positive",
                "topic": "Cơ sở vật chất",
                "engagement": 0,
            },
            {
                "id": 18823,
                "type": "comment",
                "content": "rất được vinh dự được thăm quan khuôn viên trường đẹp và rộng rãi",
                "sentiment": "Positive",
                "topic": "Cơ sở vật chất",
                "engagement": 0,
            },
            {
                "id": 18824,
                "type": "comment",
                "content": "Bổ túc",
                "sentiment": "Neutral",
                "topic": "Cơ sở vật chất",
                "engagement": 0,
            },
        ]
        res = DecisionSupportAgent.analyze_decision_support(items)
        csvc_dec = next((d for d in res["decisions"] if d["category"] == "Cơ sở vật chất"), None)
        self.assertIsNotNone(csvc_dec)
        self.assertEqual(csvc_dec["crisis_severity"]["level"], "LEVEL_1_GREEN")
        self.assertFalse(csvc_dec["crisis_severity"]["is_crisis"])
        # Bằng chứng đầu tiên của PositiveStrength phải là bình luận Positive, không phải Neutral
        self.assertEqual(csvc_dec["evidence_citations"][0]["sentiment"], "Positive")

    def test_18_real_legal_crisis_negative_comment_still_triggers_red(self):
        """18. Regression: Bình luận Negative có cụm pháp lý thật ('khởi kiện', 'lừa đảo') vẫn báo động Cấp 3 - Đỏ."""
        items = [
            {
                "id": 1,
                "type": "comment",
                "content": "Phụ huynh bức xúc chuẩn bị khởi kiện nhà trường vì thu tiền trái phép!",
                "sentiment": "Negative",
                "topic": "Học phí và học bổng",
                "engagement": 12,
            }
        ]
        res = DecisionSupportAgent.analyze_decision_support(items)
        tuition_dec = next((d for d in res["decisions"] if d["category"] == "Học phí và học bổng"), None)
        self.assertIsNotNone(tuition_dec)
        self.assertEqual(tuition_dec["crisis_severity"]["level"], "LEVEL_3_RED")
        self.assertTrue(tuition_dec["crisis_severity"]["is_crisis"])

    def test_19_youtube_comment_deduplication_and_tuition_sentiment(self):
        """19. Regression: Khử trùng lặp cặp bình luận RPA YouTube & nhận diện phàn nàn học phí cao."""
        from services.live_social_connector import deduplicate_social_items
        from services.social_ai_analyzer import SocialAIAnalyzer

        raw_posts = [{"external_post_id": "yt_abc12345678", "content": "Video trường ĐH"}]
        raw_comments = [
            {"external_comment_id": "ytc_rpa_1", "external_post_id": "yt_abc12345678", "author_name": "@UserA", "comment_text": "Bổ túc"},
            {"external_comment_id": "ytc_rpa_2", "external_post_id": "yt_abc12345678", "author_name": "@UserA", "comment_text": "Bổ túc"},
            {"external_comment_id": "ytc_rpa_3", "external_post_id": "yt_abc12345678", "author_name": "@Hanhi", "comment_text": "Học phí ở Văn Lang cũng cao ah bà ơi"},
            {"external_comment_id": "ytc_rpa_4", "external_post_id": "yt_abc12345678", "author_name": "@Hanhi", "comment_text": "Học phí ở Văn Lang cũng cao ah bà ơi"},
        ]
        u_posts, u_comments = deduplicate_social_items(raw_posts, raw_comments)
        self.assertEqual(len(u_posts), 1)
        self.assertEqual(len(u_comments), 2)

        _, cmt_res = SocialAIAnalyzer._fallback_nlp_batch([
            {"id": "C_1", "db_id": 1, "type": "comment", "text": "Học phí ở Văn Lang cũng cao ah bà ơi cũng tùy ngành nữa"}
        ])
        self.assertEqual(cmt_res[0]["sentiment"], "Negative")

    @patch("services.decision_support_agent.DecisionSupportAgent.save_decision_support")
    @patch("database.get_social_recommendations", return_value=[])
    @patch("database.get_social_comments_by_dataset")
    @patch("database.get_social_posts_by_dataset")
    @patch("database.get_social_dataset_by_id")
    def test_20_comment_only_stats_and_no_false_red_crisis_on_small_level2_dataset(
        self, mock_ds, mock_posts, mock_cmts, _mock_recs, _mock_save
    ):
        """20. Regression: Không gộp bài đăng của chính Fanpage vào thống kê bình luận và không báo động Đỏ Cấp 3 khi chỉ có 2 bình luận Cấp 2."""
        mock_ds.return_value = {
            "DatasetID": 50,
            "DatasetName": "live_facebook_fanpage_test.json",
            "AnalysisStatus": "Analyzed",
        }
        mock_posts.return_value = [
            {
                "PostID": 8745,
                "Content": "Khảo sát tình trạng của sinh viên về vấn đề học phí và chất lượng đào tạo tại trường",
                "OverallSentiment": "Neutral",
                "PrimaryTopic": "Học phí và học bổng",
                "LikeCount": 1,
                "CommentCount": 3,
                "ShareCount": 0,
            },
            {
                "PostID": 8746,
                "Content": "Fanpage đã cập nhật ảnh đại diện của mình.",
                "OverallSentiment": "Neutral",
                "PrimaryTopic": "Khác",
                "LikeCount": 1,
                "CommentCount": 0,
                "ShareCount": 0,
            },
        ]
        mock_cmts.return_value = {
            8745: [
                {
                    "CommentID": 1,
                    "CommentText": "Học phí quá cao, sinh viên đi học không nghiêm túc trong giờ, quá bực bội",
                    "Sentiment": "Negative",
                    "TopicCategory": "Học phí và học bổng",
                    "LikeCount": 0,
                },
                {
                    "CommentID": 2,
                    "CommentText": "phòng E2.03 máy lạnh hơi nóng",
                    "Sentiment": "Negative",
                    "TopicCategory": "Cơ sở vật chất",
                    "LikeCount": 0,
                },
                {
                    "CommentID": 3,
                    "CommentText": "thầy cô khá thân thiện và dạy dễ hiểu",
                    "Sentiment": "Positive",
                    "TopicCategory": "Chất lượng đào tạo",
                    "LikeCount": 0,
                },
            ]
        }

        res = DecisionSupportAgent.evaluate_dataset(50, user_id=1, save_to_db=False)
        # Chỉ đếm đúng 3 bình luận thực tế, KHÔNG cộng 2 bài viết Neutral của Fanpage
        self.assertEqual(res["metadata"]["total_items"], 3)
        sent = res["summary"]["sentiment_overview"]
        self.assertEqual(sent["positive_count"], 1)
        self.assertEqual(sent["negative_count"], 2)
        self.assertEqual(sent["neutral_count"], 0)
        # Không có bình luận Cấp 3 Đỏ -> Crisis Radar PHẢI là Cấp 2 - Vàng (WARNING), KHÔNG phải Cấp 3 Đỏ
        self.assertEqual(res["crisis_radar"]["level"], "WARNING")
        self.assertEqual(res["crisis_radar"]["crisis_code"], "Cấp 2")
        self.assertEqual(res["crisis_radar"]["red_issues_count"], 0)

    @patch("services.social_ai_analyzer.SocialAIAnalyzer._aggregate_and_save_stats")
    @patch("services.social_ai_analyzer.db.batch_update_social_ai_results")
    @patch("services.social_ai_analyzer.db.get_social_comments_by_post")
    @patch("services.social_ai_analyzer.db.get_social_posts_by_dataset")
    @patch("services.social_ai_analyzer.db.update_dataset_analysis_status")
    @patch("services.social_ai_analyzer.db.get_social_dataset_by_id")
    def test_21_force_reanalyze_processes_both_old_and_new_comments_and_invalidates_cache(
        self, mock_ds, _mock_upd_status, mock_posts, mock_cmts, mock_batch_upd, _mock_agg
    ):
        """21. Regression: force_reanalyze=True phân tích lại cả bình luận cũ đã có nhãn lẫn bình luận mới và xóa cache DecisionSupport."""
        from services.social_ai_analyzer import SocialAIAnalyzer

        mock_ds.return_value = {"DatasetID": 51, "UserID": 5, "AnalysisStatus": "Analyzed"}
        mock_posts.return_value = [
            {"PostID": 100, "Content": "Khảo sát học phí và cơ sở vật chất", "OverallSentiment": "Neutral"}
        ]
        mock_cmts.return_value = [
            {"CommentID": 1, "CommentText": "thầy cô rất tận tâm và dễ hiểu", "Sentiment": "Positive"},
            {"CommentID": 2, "CommentText": "phòng E2.03 máy lạnh hơi nóng", "Sentiment": "Pending"},
        ]

        # Seed cache cũ để kiểm tra phải bị xóa sau khi phân tích lại
        DecisionSupportAgent.save_decision_support(51, {"stale": True})
        self.assertIsNotNone(DecisionSupportAgent.get_saved_decision_support(51))

        res = SocialAIAnalyzer.analyze_dataset(51, user_id=5, use_local_nlp=True, force_reanalyze=True)
        self.assertTrue(res["success"])
        self.assertEqual(res["total_items"], 3)  # 1 post cũ + 1 comment cũ + 1 comment mới
        mock_batch_upd.assert_called_once()
        _, updated_comments = mock_batch_upd.call_args[0]
        self.assertEqual(len(updated_comments), 2)
        self.assertIsNone(DecisionSupportAgent.get_saved_decision_support(51))


if __name__ == "__main__":
    unittest.main()

