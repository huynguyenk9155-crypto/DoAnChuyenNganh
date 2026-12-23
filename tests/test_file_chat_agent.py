# -*- coding: utf-8 -*-
"""
Bộ kiểm thử tự động cho FileChatAgent và các endpoint Hỏi Đáp Thông Minh Theo Tệp Tin.
Bao gồm:
- TC-01: Nạp DataFrame an toàn từ file (CSV)
- TC-02: Trích xuất Context, Schema, Sample Rows và Domain Type
- TC-03: Bộ tạo câu hỏi gợi ý thông minh (Smart Suggestions)
- TC-04: Bộ nhận diện câu hỏi định lượng (Quantitative Detector)
- TC-05: Suy luận Grounded Q&A với Gemini Key Rotator & Fallback
- TC-06: Tích hợp API Endpoint: /api/v1/agent/ingestion/chat/context & /api/v1/agent/ingestion/chat/ask-file
"""

import os
import unittest
from unittest.mock import patch, MagicMock
import pandas as pd

from main import app
from services.file_chat_agent import FileChatAgent


class TestFileChatService(unittest.TestCase):
    """Kiểm thử tầng nghiệp vụ FileChatAgent."""

    def setUp(self):
        # Đường dẫn tệp CSV mẫu có sẵn trong dự án
        self.sample_csv_path = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..", "test_data", "fpt-comments-sentiment", "test.csv")
        )
        self.assertTrue(os.path.exists(self.sample_csv_path), f"Không tìm thấy file mẫu: {self.sample_csv_path}")

    def test_load_dataframe_csv(self):
        """TC-01: Đọc tệp CSV thành công và đảm bảo trả về pandas DataFrame."""
        df = FileChatAgent.load_dataframe(self.sample_csv_path, max_rows=100)
        self.assertIsInstance(df, pd.DataFrame)
        self.assertGreater(len(df), 0)
        self.assertTrue(any(c.lower() == 'text' for c in df.columns))

    def test_load_dataframe_file_not_found(self):
        """TC-01b: Ném FileNotFoundError khi đường dẫn không tồn tại."""
        with self.assertRaises(FileNotFoundError):
            FileChatAgent.load_dataframe("non_existent_file.csv")

    def test_get_file_context(self):
        """TC-02: Trích xuất siêu dữ liệu và mẫu dữ liệu từ file thực tế."""
        ctx = FileChatAgent.get_file_context(file_path=self.sample_csv_path)
        self.assertIn("file_name", ctx)
        self.assertIn("total_rows", ctx)
        self.assertGreater(ctx["total_rows"], 0)
        self.assertIn("total_columns", ctx)
        self.assertIn("columns", ctx)
        self.assertIn("sample_rows", ctx)
        self.assertIsInstance(ctx["sample_rows"], list)
        self.assertEqual(ctx["domain_type"], "SocialMediaDataset")

    def test_quick_suggestions_domains(self):
        """TC-03: Kiểm tra tính phong phú và phù hợp của câu hỏi gợi ý theo từng nghiệp vụ."""
        # Social
        s_social = FileChatAgent.generate_quick_suggestions({"domain_type": "SocialMediaDataset", "file_name": "social.csv"})
        self.assertTrue(any("cảm xúc" in q.lower() or "bức xúc" in q.lower() for q in s_social))

        # Tuition
        s_tuition = FileChatAgent.generate_quick_suggestions({"domain_type": "TuitionPayment", "file_name": "fee.xlsx"})
        self.assertTrue(any("học phí" in q.lower() or "nợ" in q.lower() for q in s_tuition))

        # Admissions
        s_adm = FileChatAgent.generate_quick_suggestions({"domain_type": "AdmissionsLead", "file_name": "tuyensinh.csv"})
        self.assertTrue(any("xét tuyển" in q.lower() or "ngành" in q.lower() for q in s_adm))

        # Grades
        s_grade = FileChatAgent.generate_quick_suggestions({"domain_type": "SemesterGrade", "file_name": "diem.xlsx"})
        self.assertTrue(any("gpa" in q.lower() or "điểm" in q.lower() for q in s_grade))

    def test_is_quantitative_question(self):
        """TC-04: Phân loại câu hỏi định lượng vs định tính."""
        self.assertTrue(FileChatAgent._is_quantitative_question("Có bao nhiêu bình luận tiêu cực trong file?"))
        self.assertTrue(FileChatAgent._is_quantitative_question("Tỷ lệ % sinh viên nợ học phí là bao nhiêu?"))
        self.assertTrue(FileChatAgent._is_quantitative_question("Top 5 ngành có điểm xét tuyển cao nhất?"))
        self.assertFalse(FileChatAgent._is_quantitative_question("Nguyên nhân chính khiến sinh viên bức xúc là gì?"))
        self.assertFalse(FileChatAgent._is_quantitative_question("Nhà trường nên làm gì để cải thiện tình hình?"))

    def test_ask_file_empty_question(self):
        """TC-05a: Kiểm tra ném ValueError khi câu hỏi rỗng."""
        with self.assertRaises(ValueError):
            FileChatAgent.ask_file(question="", file_path=self.sample_csv_path)

    @patch("services.file_chat_agent.get_key_rotator")
    def test_ask_file_with_mock_ai(self, mock_get_rotator):
        """TC-05b: Kiểm tra hỏi đáp thông minh với mock Gemini Rotator."""
        mock_rotator = MagicMock()
        mock_response = MagicMock()
        mock_response.text = "## Phân tích cảm xúc\n\nFile test.csv chứa tổng cộng 1092 bình luận thực tế."
        mock_rotator.generate.return_value = mock_response
        mock_get_rotator.return_value = mock_rotator

        res = FileChatAgent.ask_file(
            question="Có bao nhiêu bình luận trong file?",
            file_path=self.sample_csv_path,
            history=[{"role": "user", "content": "Chào AI"}]
        )

        self.assertEqual(res["status"], "success")
        self.assertIn("Phân tích cảm xúc", res["answer"])
        self.assertIn("file_info", res)
        self.assertGreater(res["file_info"]["total_rows"], 0)
        self.assertIsInstance(res["suggested_questions"], list)


class TestFileChatEndpoints(unittest.TestCase):
    """Kiểm thử tích hợp các Endpoint HTTP Flask."""

    def setUp(self):
        self.app = app
        self.client = self.app.test_client()
        self.sample_csv_path = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..", "test_data", "fpt-comments-sentiment", "test.csv")
        )

    def test_context_endpoint_unauthorized(self):
        """TC-06a: GET /api/v1/agent/ingestion/chat/context từ chối khi chưa đăng nhập."""
        res = self.client.get("/api/v1/agent/ingestion/chat/context")
        self.assertEqual(res.status_code, 401)

    def test_context_endpoint_success(self):
        """TC-06b: GET /api/v1/agent/ingestion/chat/context trả về file_info và suggested_questions khi hợp lệ."""
        with self.client.session_transaction() as sess:
            sess["user_id"] = 1
            sess["logged_in"] = True

        res = self.client.get(f"/api/v1/agent/ingestion/chat/context?file_path={self.sample_csv_path}")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data.get("status"), "success")
        payload = data.get("data", {})
        self.assertIn("file_info", payload)
        self.assertEqual(payload["file_info"].get("file_name"), "test.csv")
        self.assertGreater(payload["file_info"].get("total_rows", 0), 0)
        self.assertIn("suggested_questions", payload)

    def test_ask_endpoint_unauthorized(self):
        """TC-06c: POST /api/v1/agent/ingestion/chat/ask-file từ chối khi chưa đăng nhập."""
        with self.client.session_transaction() as sess:
            sess["user_id"] = None
        res = self.client.post("/api/v1/agent/ingestion/chat/ask-file", json={"question": "Xin chào"})
        self.assertEqual(res.status_code, 401)

    def test_ask_endpoint_empty_question(self):
        """TC-06d: POST /api/v1/agent/ingestion/chat/ask-file báo lỗi 400 khi câu hỏi rỗng."""
        with self.client.session_transaction() as sess:
            sess["user_id"] = 1
            sess["logged_in"] = True
        res = self.client.post("/api/v1/agent/ingestion/chat/ask-file", json={"question": ""})
        self.assertEqual(res.status_code, 400)

    @patch("services.file_chat_agent.get_key_rotator")
    def test_ask_endpoint_success(self, mock_get_rotator):
        """TC-06e: POST /api/v1/agent/ingestion/chat/ask-file trả lời câu hỏi thành công."""
        mock_rotator = MagicMock()
        mock_response = MagicMock()
        mock_response.text = "## Trả lời thành công: Dữ liệu cho thấy có 221 phản hồi tích cực."
        mock_rotator.generate.return_value = mock_response
        mock_get_rotator.return_value = mock_rotator

        with self.client.session_transaction() as sess:
            sess["user_id"] = 1
            sess["logged_in"] = True

        payload = {
            "question": "Tổng hợp cảm xúc sinh viên?",
            "file_path": self.sample_csv_path,
            "history": []
        }
        res = self.client.post("/api/v1/agent/ingestion/chat/ask-file", json=payload)
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data.get("status"), "success")
        self.assertIn("answer", data.get("data", {}))
        self.assertIn("Trả lời thành công", data["data"]["answer"])

    def test_chat_files_filters_deleted_and_zero_row_junk(self):
        """TC-07: GET /api/v1/agent/ingestion/chat/files ẩn file đã xóa ở ngoài và job rác 0 dòng."""
        import tempfile

        with tempfile.TemporaryDirectory() as tmp_dir:
            uploads_dir = os.path.join(tmp_dir, "uploads")
            os.makedirs(uploads_dir, exist_ok=True)
            existing_file = os.path.join(uploads_dir, "valid_data.csv")
            with open(existing_file, "w", encoding="utf-8") as f:
                f.write("text\nXin chao\n")
            live_zero_file = os.path.join(uploads_dir, "live_googlenewsrss_empty.json")
            with open(live_zero_file, "w", encoding="utf-8") as f:
                f.write("[]")
            deleted_file = os.path.join(uploads_dir, "already_deleted.csv")

            fake_jobs = [
                {
                    "JobID": 101,
                    "FileName": "valid_data.csv",
                    "FilePath": existing_file,
                    "TotalRecords": 5,
                    "ValidRecords": 5,
                    "Status": "Completed",
                    "SocialDatasetID": None,
                },
                {
                    "JobID": 102,
                    "FileName": "already_deleted.csv",
                    "FilePath": deleted_file,
                    "TotalRecords": 10,
                    "ValidRecords": 10,
                    "Status": "Completed",
                    "SocialDatasetID": None,
                },
                {
                    "JobID": 103,
                    "FileName": "live_googlenewsrss_empty.json",
                    "FilePath": live_zero_file,
                    "TotalRecords": 0,
                    "ValidRecords": 0,
                    "Status": "CompletedNoNewRecords",
                    "SocialDatasetID": None,
                },
            ]
            fake_datasets = [
                {
                    "DatasetID": 201,
                    "DatasetName": "deleted_ds.json",
                    "FilePath": deleted_file,
                    "TotalPosts": 2,
                    "TotalComments": 10,
                },
                {
                    "DatasetID": 202,
                    "DatasetName": "db_only_ds",
                    "FilePath": None,
                    "TotalPosts": 1,
                    "TotalComments": 4,
                },
            ]

            with self.client.session_transaction() as sess:
                sess["user_id"] = 1
                sess["logged_in"] = True

            with patch("controllers.agent_ingestion_controller._is_admin", return_value=True), \
                 patch("controllers.agent_ingestion_controller.db.get_ingestion_jobs_by_user", return_value=fake_jobs), \
                 patch("controllers.agent_ingestion_controller.db.get_social_datasets_by_user", return_value=fake_datasets), \
                 patch("controllers.agent_ingestion_controller.db.get_connection") as mock_conn:
                mock_cur = MagicMock()
                mock_cur.description = [("DatasetID",), ("DatasetName",), ("SourceType",), ("FilePath",), ("FileSize",), ("TotalPosts",), ("TotalComments",), ("AnalysisStatus",), ("LastAnalyzedAt",), ("CreatedAt",)]
                mock_cur.fetchall.return_value = [
                    (201, "deleted_ds.json", "Facebook", deleted_file, 100, 2, 10, "Done", None, None),
                    (202, "db_only_ds", "Facebook", None, 0, 1, 4, "Done", None, None),
                ]
                mock_conn.return_value.cursor.return_value = mock_cur

                res = self.client.get("/api/v1/agent/ingestion/chat/files")
                self.assertEqual(res.status_code, 200)
                items = res.get_json()["data"]["files"]
                ids = {item["id"] for item in items}

                self.assertIn("job_101", ids)
                self.assertIn("dataset_202", ids)
                self.assertNotIn("job_102", ids)
                self.assertNotIn("job_103", ids)
                self.assertNotIn("dataset_201", ids)


class TestParallelUploadCleanup(unittest.TestCase):
    """Kiểm thử cơ chế xóa song song file vật lý an toàn trong MaintenanceRepository."""

    def test_safe_cleanup_only_deletes_unreferenced_files_inside_uploads(self):
        import tempfile
        from repositories.maintenance_repository import MaintenanceRepository

        with tempfile.TemporaryDirectory() as tmp_project:
            uploads_dir = os.path.join(tmp_project, "uploads")
            live_dir = os.path.join(uploads_dir, "live_sources")
            outside_dir = os.path.join(tmp_project, "test_data")
            os.makedirs(live_dir, exist_ok=True)
            os.makedirs(outside_dir, exist_ok=True)

            keep_file = os.path.join(uploads_dir, "keep.csv")
            orphan_file = os.path.join(uploads_dir, "orphan.csv")
            orphan_live = os.path.join(live_dir, "live_junk.json")
            outside_file = os.path.join(outside_dir, "protected.csv")

            for p in (keep_file, orphan_file, orphan_live, outside_file):
                with open(p, "w", encoding="utf-8") as f:
                    f.write("data\n1\n")

            # Không bao giờ xóa file ngoài uploads/
            self.assertFalse(MaintenanceRepository.is_path_inside_uploads(outside_file, project_root=tmp_project))
            self.assertFalse(MaintenanceRepository.safe_remove_upload_file(outside_file, project_root=tmp_project))
            self.assertTrue(os.path.exists(outside_file))

            deleted = MaintenanceRepository._cleanup_orphaned_upload_files(
                referenced_paths={keep_file},
                extra_candidate_paths={orphan_file, outside_file},
                project_root=tmp_project,
            )
            self.assertEqual(deleted, 2)
            self.assertTrue(os.path.exists(keep_file))
            self.assertFalse(os.path.exists(orphan_file))
            self.assertFalse(os.path.exists(orphan_live))
            self.assertTrue(os.path.exists(outside_file))


class TestFacebookAgentChatbotIntegration(unittest.TestCase):
    """Kiểm thử kết nối trực tiếp Chatbot Tư vấn (FileChatAgent) <-> Kết quả phân tích Facebook Agent."""

    @patch("services.file_chat_agent.get_key_rotator")
    @patch("services.file_chat_agent.db.list_social_reply_publishes")
    @patch("services.file_chat_agent.db.get_social_recommendations")
    @patch("services.file_chat_agent.db.get_social_comments_by_dataset")
    @patch("services.file_chat_agent.db.get_social_posts_by_dataset")
    @patch("services.file_chat_agent.db.get_social_dataset_by_id")
    def test_chatbot_reads_facebook_agent_analysis_and_answers_grounded(
        self, mock_ds, mock_posts, mock_cmts, mock_recs, mock_pubs, mock_rotator_fn
    ):
        """TC-08: Chatbot đọc được trọn vẹn kết quả phân tích cảm xúc, 3 cấp rủi ro, bình luận và đề xuất từ Facebook Agent."""
        mock_ds.return_value = {
            "DatasetID": 9999,
            "DatasetName": "Job #999 - live_facebook_fanpage_edu.json",
            "FilePath": None,
            "FileSize": 2048,
        }
        mock_posts.return_value = [
            {
                "PostID": 8745,
                "Content": "Khảo sát học phí và cơ sở vật chất",
                "Url": "https://www.facebook.com/123/posts/456",
                "OverallSentiment": "Neutral",
                "PrimaryTopic": "Học phí và học bổng",
            }
        ]
        mock_cmts.return_value = {
            8745: [
                {
                    "CommentID": 101,
                    "ExternalCommentID": "456_101",
                    "AuthorName": "Huy Nguyễn",
                    "CommentText": "phòng E2.03 máy lạnh hơi nóng",
                    "Sentiment": "Negative",
                    "TopicCategory": "Cơ sở vật chất",
                },
                {
                    "CommentID": 102,
                    "ExternalCommentID": "456_102",
                    "AuthorName": "Huy Nguyễn",
                    "CommentText": "thầy cô khá thân thiện và dạy dễ hiểu",
                    "Sentiment": "Positive",
                    "TopicCategory": "Chất lượng đào tạo",
                },
            ]
        }
        mock_recs.return_value = [
            {
                "Title": "Xử lý phản ánh dư luận về Cơ sở vật chất",
                "Priority": "Medium",
                "TargetDepartment": "Phòng Quản lý dự án - Quản trị",
                "Status": "Proposed",
            }
        ]
        mock_pubs.return_value = [
            {
                "CommentID": 102,
                "ExternalCommentID": "456_102",
                "Platform": "Facebook",
                "Status": "Published",
                "TargetAuthor": "Huy Nguyễn",
                "ReplyText": "Cảm ơn bạn đã gửi lời khen đến quý thầy cô!",
                "CrisisLevel": "LEVEL_1_GREEN_AUTO",
            }
        ]

        mock_rotator = MagicMock()
        captured_prompts = []

        def fake_gen(prompt):
            captured_prompts.append(prompt)
            r = MagicMock()
            r.text = "## Tóm tắt Fanpage Facebook\n\nCó 1 phản ánh tiêu cực về máy lạnh phòng E2.03 và 1 lời khen thầy cô."
            return r

        mock_rotator.generate.side_effect = fake_gen
        mock_rotator_fn.return_value = mock_rotator

        ctx = FileChatAgent.get_file_context(dataset_id=9999)
        self.assertTrue(ctx["is_facebook_agent_dataset"])
        self.assertEqual(ctx["total_rows"], 2)
        self.assertEqual(ctx["social_metrics"]["sentiment_counts"]["negative"], 1)
        self.assertEqual(ctx["social_metrics"]["sentiment_counts"]["positive"], 1)
        self.assertEqual(ctx["social_metrics"]["risk_tiers"]["level2_yellow"], 1)
        self.assertEqual(ctx["social_metrics"]["risk_tiers"]["level3_red"], 0)

        ans = FileChatAgent.ask_file(
            question="Facebook Agent phân tích được vấn đề gì nổi bật?",
            dataset_id=9999,
        )
        self.assertEqual(ans["status"], "success")
        self.assertTrue(len(ans["citations"]) >= 2)
        self.assertTrue(any("Facebook" in s for s in ans["suggested_questions"]))
        # Đảm bảo prompt gửi cho AI chứa đủ bình luận thật, phân tầng 3 cấp và lịch sử trả lời Facebook Agent
        self.assertEqual(len(captured_prompts), 1)
        sent_prompt = captured_prompts[0]
        self.assertIn("phòng E2.03 máy lạnh hơi nóng", sent_prompt)
        self.assertIn("Cấp 2 - Vàng", sent_prompt)
        self.assertIn("Cảm ơn bạn đã gửi lời khen đến quý thầy cô!", sent_prompt)


if __name__ == '__main__':
    unittest.main()
