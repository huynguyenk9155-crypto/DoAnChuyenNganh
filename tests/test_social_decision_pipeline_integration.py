# -*- coding: utf-8 -*-
"""
Unit Tests for Social Job Pipeline & Decision Support Agent Integration.

Bảo đảm 7 kịch bản kiểm thử bắt buộc:
1. Job sử dụng DecisionSupportAgent, không gọi Gemini ở Bước 4.
2. Lưu khuyến nghị thành công vào CSDL.
3. Lưu khuyến nghị thất bại -> Job KHÔNG được đánh dấu Completed (chuyển PartiallyCompleted).
4. Service trả về success=False -> Bắt lỗi và không báo Completed giả tạo.
5. Kết quả trả về không hợp lệ hoặc thiếu trường bắt buộc (không phải dict, không phải list, lệch count).
6. Dataset rỗng (0 items) xử lý an toàn.
7. Web API /decision-support và /generate-recommendations xử lý ngoại lệ chuẩn xác (HTTP 500 khi DB lưu lỗi).
"""

import unittest
from unittest.mock import patch, MagicMock
from main import app
from services.social_agent_adapter import SocialAgentAdapter
from services.social_recommendation_service import SocialRecommendationService
from services.decision_support_agent import DecisionSupportAgent


class TestSocialDecisionPipelineIntegration(unittest.TestCase):
    """Bộ kiểm thử độc lập dùng Mock 100% cho việc tích hợp Decision Support vào Job Pipeline."""

    def setUp(self):
        self.app = app
        self.client = app.test_client()
        self.job_id = 101
        self.dataset_id = 55
        self.user_id = 1

    # ──────────────────────────────────────────────────────────────────────────
    # KỊCH BẢN 1: JOB SỬ DỤNG DECISION SUPPORT AGENT, KHÔNG GỌI GEMINI Ở BƯỚC 4
    # ──────────────────────────────────────────────────────────────────────────
    @patch("services.social_agent_adapter.db.update_ingestion_job_status")
    @patch("services.social_agent_adapter.db.get_social_trend_results")
    @patch("services.social_agent_adapter.db.get_social_dataset_by_id")
    @patch("services.social_agent_adapter.db.get_ingestion_job")
    @patch("services.social_recommendation_service.SocialRecommendationService.generate_recommendations")
    def test_01_job_uses_decision_support_explicit_no_gemini(
        self, mock_gen_recs, mock_get_job, mock_get_dataset, mock_get_trends, mock_update_status
    ):
        """1. Xác minh Bước 4 gọi SocialRecommendationService với use_gemini=False."""
        mock_get_job.return_value = {
            "JobID": self.job_id,
            "UserID": self.user_id,
            "SocialDatasetID": self.dataset_id,
            "Status": "SocialTrendsAnalyzed",
            "ExecutionDetails": {}
        }
        mock_get_dataset.return_value = {
            "DatasetID": self.dataset_id,
            "DatasetName": "Dataset Kịch bản 1",
            "AnalysisStatus": "Analyzed"
        }
        mock_get_trends.return_value = {"TrendID": 1, "DatasetID": self.dataset_id}

        mock_gen_recs.return_value = {
            "success": True,
            "dataset_id": self.dataset_id,
            "total_recommendations": 1,
            "recommendations": [
                {
                    "title": "Khuyến nghị tuyển sinh",
                    "observation": "Nhu cầu cao",
                    "evidence": "100%",
                    "priority": "Medium",
                    "possible_impact": "Tăng trưởng",
                    "recommended_actions": ["Tư vấn trực tiếp"],
                    "target_department": "Tuyển sinh",
                    "timeframe": "Trong tháng",
                    "confidence": "High"
                }
            ],
            "decision_support": {"decisions": [{}]}
        }

        res = SocialAgentAdapter.generate_recommendations_for_job(self.job_id, self.user_id)

        # Khẳng định generate_recommendations được gọi với tham số use_gemini=False
        mock_gen_recs.assert_called_once_with(self.dataset_id, self.user_id, use_gemini=False)
        self.assertEqual(res["status"], "Completed")
        self.assertIn("Decision Support Agent", res["message"])
        mock_update_status.assert_called_once()
        self.assertEqual(mock_update_status.call_args[1]["status"], "Completed")

    # ──────────────────────────────────────────────────────────────────────────
    # KỊCH BẢN 2: LƯU KHUYẾN NGHỊ THÀNH CÔNG VÀO CSDL
    # ──────────────────────────────────────────────────────────────────────────
    @patch("database.save_social_recommendations", return_value=True)
    @patch("database.get_social_comments_by_post", return_value=[])
    @patch("database.get_social_posts_by_dataset")
    @patch("database.get_social_dataset_by_id")
    def test_02_decision_support_save_success(
        self, mock_get_dataset, mock_get_posts, mock_get_cmts, mock_save_recs
    ):
        """2. DecisionSupportAgent lưu CSDL thành công khi save_to_db=True."""
        mock_get_dataset.return_value = {
            "DatasetID": self.dataset_id,
            "DatasetName": "Dataset Kịch bản 2",
            "AnalysisStatus": "Analyzed"
        }
        mock_get_posts.return_value = [
            {
                "PostID": 10,
                "Content": "Giảng viên dạy rất tận tâm và chất lượng",
                "OverallSentiment": "Positive",
                "PrimaryTopic": "Chất lượng đào tạo",
                "PostedDate": None,
                "LikeCount": 50,
                "CommentCount": 0,
                "ShareCount": 0
            }
        ]

        res = DecisionSupportAgent.evaluate_dataset(self.dataset_id, self.user_id, save_to_db=True)

        self.assertTrue(res["success"])
        mock_save_recs.assert_called_once()
        saved_args = mock_save_recs.call_args[0]
        self.assertEqual(saved_args[0], self.dataset_id)
        self.assertIsInstance(saved_args[1], list)
        self.assertGreater(len(saved_args[1]), 0)

    # ──────────────────────────────────────────────────────────────────────────
    # KỊCH BẢN 3: LƯU KHUYẾN NGHỊ THẤT BẠI -> JOB KHÔNG ĐƯỢC BÁO COMPLETED
    # ──────────────────────────────────────────────────────────────────────────
    @patch("database.save_social_recommendations", return_value=False)
    @patch("database.get_social_comments_by_post", return_value=[])
    @patch("database.get_social_posts_by_dataset")
    @patch("database.get_social_dataset_by_id")
    def test_03a_decision_support_raises_error_on_save_failure(
        self, mock_get_dataset, mock_get_posts, mock_get_cmts, mock_save_recs
    ):
        """3a. evaluate_dataset phải ném RuntimeError khi db.save_social_recommendations trả về False."""
        mock_get_dataset.return_value = {
            "DatasetID": self.dataset_id,
            "DatasetName": "Dataset Kịch bản 3",
            "AnalysisStatus": "Analyzed"
        }
        mock_get_posts.return_value = [
            {
                "PostID": 11,
                "Content": "Học phí quá cao",
                "OverallSentiment": "Negative",
                "PrimaryTopic": "Học phí và học bổng",
                "PostedDate": None,
                "LikeCount": 20,
                "CommentCount": 0,
                "ShareCount": 0
            }
        ]

        with self.assertRaises(RuntimeError) as ctx:
            DecisionSupportAgent.evaluate_dataset(self.dataset_id, self.user_id, save_to_db=True)
        self.assertIn("Không thể lưu kết quả khuyến nghị", str(ctx.exception))

    @patch("services.social_agent_adapter.db.update_ingestion_job_status")
    @patch("services.social_agent_adapter.db.get_social_trend_results")
    @patch("services.social_agent_adapter.db.get_social_dataset_by_id")
    @patch("services.social_agent_adapter.db.get_ingestion_job")
    @patch("database.save_social_recommendations", return_value=False)
    @patch("database.get_social_comments_by_post", return_value=[])
    @patch("database.get_social_posts_by_dataset")
    def test_03b_job_marked_partially_completed_on_db_save_failure(
        self, mock_get_posts, mock_get_cmts, mock_save_recs,
        mock_get_job, mock_get_dataset, mock_get_trends, mock_update_status
    ):
        """3b. Khi lưu CSDL thất bại, Job không được chuyển sang Completed mà thành PartiallyCompleted."""
        mock_get_job.return_value = {
            "JobID": self.job_id,
            "UserID": self.user_id,
            "SocialDatasetID": self.dataset_id,
            "Status": "SocialTrendsAnalyzed",
            "ExecutionDetails": {}
        }
        mock_get_dataset.return_value = {
            "DatasetID": self.dataset_id,
            "DatasetName": "Dataset Job Save Fail",
            "AnalysisStatus": "Analyzed"
        }
        mock_get_trends.return_value = {"TrendID": 1, "DatasetID": self.dataset_id}
        mock_get_posts.return_value = [
            {
                "PostID": 12,
                "Content": "Cơ sở vật chất hỏng",
                "OverallSentiment": "Negative",
                "PrimaryTopic": "Cơ sở vật chất",
                "PostedDate": None,
                "LikeCount": 10,
                "CommentCount": 0,
                "ShareCount": 0
            }
        ]

        with self.assertRaises(RuntimeError):
            SocialAgentAdapter.generate_recommendations_for_job(self.job_id, self.user_id)

        # Khẳng định update_ingestion_job_status được gọi với PartiallyCompleted, TUYỆT ĐỐI không phải Completed
        mock_update_status.assert_called_once()
        called_status = mock_update_status.call_args[1]["status"]
        self.assertEqual(called_status, "PartiallyCompleted")
        self.assertNotEqual(called_status, "Completed")
        exec_details = mock_update_status.call_args[1]["execution_details"]
        self.assertFalse(exec_details["step4_recommendations"]["success"])
        self.assertIn("Không thể lưu kết quả khuyến nghị", exec_details["step4_recommendations"]["error"])

    # ──────────────────────────────────────────────────────────────────────────
    # KỊCH BẢN 4: SERVICE TRẢ VỀ SUCCESS=FALSE
    # ──────────────────────────────────────────────────────────────────────────
    @patch("services.social_agent_adapter.db.update_ingestion_job_status")
    @patch("services.social_agent_adapter.db.get_social_trend_results")
    @patch("services.social_agent_adapter.db.get_social_dataset_by_id")
    @patch("services.social_agent_adapter.db.get_ingestion_job")
    @patch("services.social_recommendation_service.SocialRecommendationService.generate_recommendations")
    def test_04_service_returns_success_false_handled_safely(
        self, mock_gen_recs, mock_get_job, mock_get_dataset, mock_get_trends, mock_update_status
    ):
        """4. Khi Service trả về success=False, Job dừng lại với PartiallyCompleted."""
        mock_get_job.return_value = {
            "JobID": self.job_id,
            "UserID": self.user_id,
            "SocialDatasetID": self.dataset_id,
            "Status": "SocialTrendsAnalyzed",
            "ExecutionDetails": {}
        }
        mock_get_dataset.return_value = {
            "DatasetID": self.dataset_id,
            "DatasetName": "Dataset Success False",
            "AnalysisStatus": "Analyzed"
        }
        mock_get_trends.return_value = {"TrendID": 1, "DatasetID": self.dataset_id}

        mock_gen_recs.return_value = {
            "success": False,
            "message": "Không đủ độ tin cậy để tạo khuyến nghị"
        }

        with self.assertRaises(RuntimeError) as ctx:
            SocialAgentAdapter.generate_recommendations_for_job(self.job_id, self.user_id)

        self.assertIn("Không đủ độ tin cậy", str(ctx.exception))
        self.assertEqual(mock_update_status.call_args[1]["status"], "PartiallyCompleted")

    # ──────────────────────────────────────────────────────────────────────────
    # KỊCH BẢN 5: KẾT QUẢ TRẢ VỀ KHÔNG HỢP LỆ HOẶC THIẾU TRƯỜNG BẮT BUỘC
    # ──────────────────────────────────────────────────────────────────────────
    @patch("services.social_agent_adapter.db.update_ingestion_job_status")
    @patch("services.social_agent_adapter.db.get_social_trend_results")
    @patch("services.social_agent_adapter.db.get_social_dataset_by_id")
    @patch("services.social_agent_adapter.db.get_ingestion_job")
    @patch("services.social_recommendation_service.SocialRecommendationService.generate_recommendations")
    def test_05a_invalid_result_type_not_dict(
        self, mock_gen_recs, mock_get_job, mock_get_dataset, mock_get_trends, mock_update_status
    ):
        """5a. Kết quả trả về không phải là dict (e.g. None hoặc String)."""
        mock_get_job.return_value = {
            "JobID": self.job_id,
            "UserID": self.user_id,
            "SocialDatasetID": self.dataset_id,
            "Status": "SocialTrendsAnalyzed"
        }
        mock_get_dataset.return_value = {"DatasetID": self.dataset_id, "AnalysisStatus": "Analyzed"}
        mock_get_trends.return_value = {"TrendID": 1}

        mock_gen_recs.return_value = "invalid string response"

        with self.assertRaises(ValueError) as ctx:
            SocialAgentAdapter.generate_recommendations_for_job(self.job_id, self.user_id)
        self.assertIn("không phải là đối tượng dict", str(ctx.exception))
        self.assertEqual(mock_update_status.call_args[1]["status"], "PartiallyCompleted")

    @patch("services.social_agent_adapter.db.update_ingestion_job_status")
    @patch("services.social_agent_adapter.db.get_social_trend_results")
    @patch("services.social_agent_adapter.db.get_social_dataset_by_id")
    @patch("services.social_agent_adapter.db.get_ingestion_job")
    @patch("services.social_recommendation_service.SocialRecommendationService.generate_recommendations")
    def test_05b_inconsistent_total_recommendations_count(
        self, mock_gen_recs, mock_get_job, mock_get_dataset, mock_get_trends, mock_update_status
    ):
        """5b. total_recommendations không khớp với len(recommendations)."""
        mock_get_job.return_value = {
            "JobID": self.job_id,
            "UserID": self.user_id,
            "SocialDatasetID": self.dataset_id,
            "Status": "SocialTrendsAnalyzed"
        }
        mock_get_dataset.return_value = {"DatasetID": self.dataset_id, "AnalysisStatus": "Analyzed"}
        mock_get_trends.return_value = {"TrendID": 1}

        # total_recommendations = 5 nhưng mảng chỉ có 1 phần tử
        mock_gen_recs.return_value = {
            "success": True,
            "total_recommendations": 5,
            "recommendations": [{"title": "Rec 1"}]
        }

        with self.assertRaises(ValueError) as ctx:
            SocialAgentAdapter.generate_recommendations_for_job(self.job_id, self.user_id)
        self.assertIn("không khớp với số lượng phần tử thực tế", str(ctx.exception))
        self.assertEqual(mock_update_status.call_args[1]["status"], "PartiallyCompleted")

    @patch("services.social_agent_adapter.db.update_ingestion_job_status")
    @patch("services.social_agent_adapter.db.get_social_trend_results")
    @patch("services.social_agent_adapter.db.get_social_dataset_by_id")
    @patch("services.social_agent_adapter.db.get_ingestion_job")
    @patch("services.social_recommendation_service.SocialRecommendationService.generate_recommendations")
    def test_05c_missing_recommendations_list(
        self, mock_gen_recs, mock_get_job, mock_get_dataset, mock_get_trends, mock_update_status
    ):
        """5c. Thiếu danh sách recommendations (recommendations không phải list)."""
        mock_get_job.return_value = {
            "JobID": self.job_id,
            "UserID": self.user_id,
            "SocialDatasetID": self.dataset_id,
            "Status": "SocialTrendsAnalyzed"
        }
        mock_get_dataset.return_value = {"DatasetID": self.dataset_id, "AnalysisStatus": "Analyzed"}
        mock_get_trends.return_value = {"TrendID": 1}

        mock_gen_recs.return_value = {
            "success": True,
            "total_recommendations": 0,
            "recommendations": None
        }

        with self.assertRaises(ValueError) as ctx:
            SocialAgentAdapter.generate_recommendations_for_job(self.job_id, self.user_id)
        self.assertIn("không phải là list", str(ctx.exception))
        self.assertEqual(mock_update_status.call_args[1]["status"], "PartiallyCompleted")

    # ──────────────────────────────────────────────────────────────────────────
    # KỊCH BẢN 6: DATASET RỖNG (0 ITEMS) XỬ LÝ AN TOÀN
    # ──────────────────────────────────────────────────────────────────────────
    @patch("services.social_agent_adapter.db.update_ingestion_job_status")
    @patch("services.social_agent_adapter.db.get_social_trend_results")
    @patch("services.social_agent_adapter.db.get_social_dataset_by_id")
    @patch("services.social_agent_adapter.db.get_ingestion_job")
    @patch("database.save_social_recommendations", return_value=True)
    @patch("database.get_social_comments_by_post", return_value=[])
    @patch("database.get_social_posts_by_dataset", return_value=[])
    def test_06_empty_dataset_completes_safely_with_zero_recommendations(
        self, mock_get_posts, mock_get_cmts, mock_save_recs,
        mock_get_job, mock_get_dataset, mock_get_trends, mock_update_status
    ):
        """6. Dataset rỗng hoàn tất an toàn với total_recommendations=0, không ném lỗi."""
        mock_get_job.return_value = {
            "JobID": self.job_id,
            "UserID": self.user_id,
            "SocialDatasetID": self.dataset_id,
            "Status": "SocialTrendsAnalyzed",
            "ExecutionDetails": {}
        }
        mock_get_dataset.return_value = {
            "DatasetID": self.dataset_id,
            "DatasetName": "Empty Dataset",
            "AnalysisStatus": "Analyzed"
        }
        mock_get_trends.return_value = {"TrendID": 1, "DatasetID": self.dataset_id}

        res = SocialAgentAdapter.generate_recommendations_for_job(self.job_id, self.user_id)

        self.assertEqual(res["status"], "Completed")
        rec_results = res["recommendation_results"]
        self.assertEqual(rec_results["total_recommendations"], 0)
        self.assertEqual(len(rec_results["recommendations"]), 0)
        # Bảng CSDL được gọi lưu mảng rỗng (xóa khuyến nghị cũ thành công)
        mock_save_recs.assert_called_once_with(self.dataset_id, [])
        self.assertEqual(mock_update_status.call_args[1]["status"], "Completed")

    # ──────────────────────────────────────────────────────────────────────────
    # KỊCH BẢN 7: WEB API HIỆN CÓ KHÔNG BỊ ẢNH HƯỞNG BỞI XỬ LÝ NGOẠI LỆ
    # ──────────────────────────────────────────────────────────────────────────
    @patch("database.get_social_dataset_by_id")
    @patch("database.get_social_posts_by_dataset")
    @patch("database.get_social_comments_by_post", return_value=[])
    @patch("database.save_social_recommendations")
    def test_07a_web_api_decision_support_post_returns_500_on_db_save_failure(
        self, mock_save_recs, mock_get_cmts, mock_get_posts, mock_get_dataset
    ):
        """7a. Web API POST /decision-support trả về HTTP 500 khi lưu CSDL thất bại (không báo 200 giả)."""
        mock_get_dataset.return_value = {
            "DatasetID": self.dataset_id,
            "DatasetName": "Test API DS",
            "AnalysisStatus": "Analyzed"
        }
        mock_get_posts.return_value = [
            {"PostID": 1, "Content": "Bài viết test", "OverallSentiment": "Neutral", "PrimaryTopic": "Khác", "PostedDate": None, "LikeCount": 0}
        ]
        # Giả lập CSDL bị lỗi khi lưu
        mock_save_recs.return_value = False

        with self.client.session_transaction() as sess:
            sess["user_id"] = self.user_id

        resp = self.client.post(f"/api/v1/social/datasets/{self.dataset_id}/decision-support")
        self.assertEqual(resp.status_code, 500)
        json_data = resp.get_json()
        self.assertEqual(json_data["status"], "error")
        self.assertIn("Có lỗi xảy ra", json_data["message"])

    @patch("database.get_social_dataset_by_id")
    @patch("database.get_social_posts_by_dataset")
    @patch("database.get_social_comments_by_post", return_value=[])
    @patch("database.save_social_recommendations", return_value=True)
    def test_07b_web_api_decision_support_post_returns_200_on_success(
        self, mock_save_recs, mock_get_cmts, mock_get_posts, mock_get_dataset
    ):
        """7b. Web API POST /decision-support trả về HTTP 200 khi lưu CSDL thành công."""
        mock_get_dataset.return_value = {
            "DatasetID": self.dataset_id,
            "DatasetName": "Test API DS Success",
            "AnalysisStatus": "Analyzed"
        }
        mock_get_posts.return_value = [
            {"PostID": 1, "Content": "Chất lượng rất tốt", "OverallSentiment": "Positive", "PrimaryTopic": "Chất lượng đào tạo", "PostedDate": None, "LikeCount": 5}
        ]

        with self.client.session_transaction() as sess:
            sess["user_id"] = self.user_id

        resp = self.client.post(f"/api/v1/social/datasets/{self.dataset_id}/decision-support")
        self.assertEqual(resp.status_code, 200)
        json_data = resp.get_json()
        self.assertEqual(json_data["status"], "success")
        self.assertIn("quyết định", json_data["message"])


if __name__ == "__main__":
    unittest.main()

