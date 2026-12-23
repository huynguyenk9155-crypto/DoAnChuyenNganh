import os
import json
import time
from typing import Dict, List, Any, Optional

import database as db
from services.social_data_importer import SocialDataImporter
from services.social_ai_analyzer import SocialAIAnalyzer
from services.social_trend_analyzer import SocialTrendAnalyzer
from services.social_recommendation_service import SocialRecommendationService


# ── ĐỊNH NGHĨA TRẠNG THÁI SOCIAL PIPELINE TRÊN INGESTIONJOBS ───────────────────
STATUS_SOCIAL_IMPORTED = "SocialImported"
STATUS_SOCIAL_ANALYZED = "SocialAnalyzed"
STATUS_SOCIAL_ANALYSIS_FAILED = "SocialAnalysisFailed"
STATUS_SOCIAL_TREND_ANALYZED = "SocialTrendsAnalyzed"
STATUS_SOCIAL_RECOMMENDED = "Completed"


class SocialAgentAdapter:
    """
    Adapter tích hợp năng lực Social Analytics vào AI Agent điều phối trung tâm (Giai đoạn 6).
    
    Nhiệm vụ:
    1. Tiếp nhận IngestionJob thuộc loại dữ liệu SocialMediaDataset và phòng ban MKT.
    2. Nạp dữ liệu qua SocialDataImporter, lưu liên kết SocialDatasetID vào IngestionJobs.
    3. Bảo đảm tính Idempotency: Không tạo trùng SocialDatasets khi gửi thực thi lại.
    4. Điều phối từng bước hoặc toàn bộ quy trình 4 bước Social:
       - Bước 1: Import dữ liệu bài viết & bình luận.
       - Bước 2: AI phân tích cảm xúc & phân loại chủ đề (SocialAIAnalyzer).
       - Bước 3: Phân tích xu hướng biến động & rủi ro theo thời gian (SocialTrendAnalyzer).
       - Bước 4: Sinh khuyến nghị chiến lược (SocialRecommendationService).
    5. Kiểm soát tiền điều kiện nghiêm ngặt: Xu hướng chỉ chạy sau cảm xúc, Khuyến nghị chỉ chạy sau xu hướng.
    6. Xử lý lỗi từng phần, lưu vết cụ thể, không báo hoàn tất giả và cho phép retry an toàn.
    """

    @classmethod
    def import_social_for_job(cls, job_id: int, user_id: int) -> Dict[str, Any]:
        """
        Bước 1: Nạp file nguồn của IngestionJob vào SocialDatasets.
        Chống trùng: Nếu job đã có SocialDatasetID hợp lệ, tái sử dụng DatasetID cũ.
        """
        job = cls._get_and_verify_job(job_id, user_id)
        file_path = job.get("FilePath")
        if not file_path or not os.path.exists(file_path):
            raise FileNotFoundError(f"File nguồn của Job #{job_id} không tồn tại trên hệ thống lưu trữ.")

        # Kiểm tra tính Idempotency: Job đã liên kết với SocialDataset trước đó chưa
        existing_dataset_id = job.get("SocialDatasetID")
        if existing_dataset_id:
            existing_ds = db.get_social_dataset_by_id(existing_dataset_id, user_id)
            if existing_ds:
                return {
                    "job_id": job_id,
                    "dataset_id": existing_dataset_id,
                    "dataset_name": existing_ds.get("DatasetName"),
                    "is_reused": True,
                    "status": "SocialImported",
                    "total_posts": existing_ds.get("TotalPosts", 0),
                    "total_comments": existing_ds.get("TotalComments", 0),
                    "message": "Bộ dữ liệu Social đã tồn tại cho phiên này; tái sử dụng DatasetID để chống trùng lặp."
                }

        # Gọi SocialDataImporter với file nguồn
        dataset_name = f"Job #{job_id} - {job.get('FileName')}"
        import_res = SocialDataImporter.import_social_data(
            user_id=user_id,
            dataset_name=dataset_name,
            file_input=file_path,
            filename=job.get("FileName"),
            file_size=job.get("FileSize", 0)
        )

        dataset_id = import_res["dataset_id"]

        exec_details = job.get("ExecutionDetails") or {}
        exec_details["step1_import"] = {
            "dataset_id": dataset_id,
            "dataset_name": dataset_name,
            "total_posts": import_res.get("total_posts", 0),
            "total_comments": import_res.get("total_comments", 0),
            "imported_at": time.strftime("%Y-%m-%d %H:%M:%S")
        }

        # Cập nhật IngestionJobs
        db.update_ingestion_job_status(
            job_id=job_id,
            status="SocialImported",
            social_dataset_id=dataset_id,
            total_records=import_res.get("total_posts", 0) + import_res.get("total_comments", 0),
            valid_records=import_res.get("total_posts", 0) + import_res.get("total_comments", 0),
            execution_details=exec_details
        )

        return {
            "job_id": job_id,
            "dataset_id": dataset_id,
            "dataset_name": dataset_name,
            "is_reused": False,
            "status": "SocialImported",
            "total_posts": import_res.get("total_posts", 0),
            "total_comments": import_res.get("total_comments", 0),
            "message": "Nhập dữ liệu mạng xã hội thành công."
        }

    @classmethod
    def analyze_sentiment_for_job(cls, job_id: int, user_id: int, use_local_nlp: bool = False) -> Dict[str, Any]:
        """
        Bước 2: Phân tích cảm xúc & phân loại chủ đề (SocialAIAnalyzer).
        Nếu chưa import, tự động chạy import trước.
        """
        job = cls._get_and_verify_job(job_id, user_id)
        dataset_id = job.get("SocialDatasetID")
        if not dataset_id:
            import_res = cls.import_social_for_job(job_id, user_id)
            dataset_id = import_res["dataset_id"]
            job = cls._get_and_verify_job(job_id, user_id)

        # Cập nhật trạng thái đang phân tích
        db.update_ingestion_job_status(job_id=job_id, status="Analyzing")

        exec_details = job.get("ExecutionDetails") or {}
        try:
            analysis_res = SocialAIAnalyzer.analyze_dataset(dataset_id, user_id, use_local_nlp=use_local_nlp)
            if not analysis_res.get("success", False):
                err_msg = analysis_res.get("message", "AI phân tích cảm xúc thất bại.")
                exec_details["step2_sentiment"] = {
                    "success": False,
                    "error": err_msg,
                    "failed_at": time.strftime("%Y-%m-%d %H:%M:%S")
                }
                db.update_ingestion_job_status(
                    job_id=job_id,
                    status="SocialAnalysisFailed",
                    error_message=err_msg,
                    execution_details=exec_details
                )
                raise RuntimeError(err_msg)

            exec_details["step2_sentiment"] = {
                "success": True,
                "total_posts": analysis_res.get("total_posts", 0),
                "analyzed_at": time.strftime("%Y-%m-%d %H:%M:%S")
            }

            db.update_ingestion_job_status(
                job_id=job_id,
                status="SocialAnalyzed",
                execution_details=exec_details
            )

            return {
                "job_id": job_id,
                "dataset_id": dataset_id,
                "status": "SocialAnalyzed",
                "analysis_result": analysis_res,
                "message": "Phân tích cảm xúc và chủ đề mạng xã hội thành công."
            }

        except Exception as e:
            exec_details["step2_sentiment"] = {
                "success": False,
                "error": str(e),
                "failed_at": time.strftime("%Y-%m-%d %H:%M:%S")
            }
            db.update_ingestion_job_status(
                job_id=job_id,
                status="SocialAnalysisFailed",
                error_message=str(e)[:500],
                execution_details=exec_details
            )
            raise e

    @classmethod
    def analyze_trends_for_job(cls, job_id: int, user_id: int, time_granularity: str = "Day") -> Dict[str, Any]:
        """
        Bước 3: Phân tích xu hướng biến động và rủi ro theo thời gian (SocialTrendAnalyzer).
        Tiền điều kiện bắt buộc: Bước 2 (Phân tích cảm xúc/chủ đề) phải hoàn tất hợp lệ.
        """
        job = cls._get_and_verify_job(job_id, user_id)
        dataset_id = job.get("SocialDatasetID")
        if not dataset_id:
            raise ValueError("Phiên chưa nạp bộ dữ liệu Social. Vui lòng nạp dữ liệu trước khi phân tích xu hướng.")

        dataset = db.get_social_dataset_by_id(dataset_id, user_id)
        if not dataset:
            raise ValueError(f"Không tìm thấy SocialDataset #{dataset_id} tương ứng với Job.")

        # KIỂM SOÁT BẮT BUỘC: Phải có kết quả phân tích cảm xúc hợp lệ trước
        status = dataset.get("AnalysisStatus")
        if status not in ["Analyzed", "Partial"]:
            raise ValueError(
                "Bộ dữ liệu chưa hoàn tất phân tích cảm xúc và chủ đề. "
                "Hệ thống yêu cầu hoàn tất phân tích cảm xúc trước khi phân tích xu hướng."
            )

        exec_details = job.get("ExecutionDetails") or {}
        try:
            trend_res = SocialTrendAnalyzer.analyze_trends(dataset_id, user_id, time_granularity=time_granularity)

            exec_details["step3_trends"] = {
                "success": True,
                "granularity": time_granularity,
                "analyzed_at": time.strftime("%Y-%m-%d %H:%M:%S")
            }

            db.update_ingestion_job_status(
                job_id=job_id,
                status="SocialTrendsAnalyzed",
                execution_details=exec_details
            )

            return {
                "job_id": job_id,
                "dataset_id": dataset_id,
                "status": "SocialTrendsAnalyzed",
                "trend_results": trend_res,
                "message": "Phân tích xu hướng và tín hiệu rủi ro thành công."
            }

        except Exception as e:
            exec_details["step3_trends"] = {
                "success": False,
                "error": str(e),
                "failed_at": time.strftime("%Y-%m-%d %H:%M:%S")
            }
            db.update_ingestion_job_status(
                job_id=job_id,
                status="PartiallyCompleted",
                error_message=str(e)[:500],
                execution_details=exec_details
            )
            raise e

    @classmethod
    def generate_recommendations_for_job(cls, job_id: int, user_id: int) -> Dict[str, Any]:
        """
        Bước 4: Sinh khuyến nghị chiến lược từ kết quả xu hướng mới nhất (SocialRecommendationService).
        Tiền điều kiện: Bước 2 và Bước 3 phải hoàn tất hợp lệ.
        """
        job = cls._get_and_verify_job(job_id, user_id)
        dataset_id = job.get("SocialDatasetID")
        if not dataset_id:
            raise ValueError("Phiên chưa nạp bộ dữ liệu Social.")

        dataset = db.get_social_dataset_by_id(dataset_id, user_id)
        if not dataset or dataset.get("AnalysisStatus") not in ["Analyzed", "Partial"]:
            raise ValueError("Bộ dữ liệu chưa hoàn tất phân tích cảm xúc AI. Vui lòng phân tích trước khi sinh khuyến nghị.")

        # Kiểm tra kết quả xu hướng đã có chưa
        trend_rec = db.get_social_trend_results(dataset_id)
        if not trend_rec:
            raise ValueError("Chưa có kết quả phân tích xu hướng cho bộ dữ liệu này. Vui lòng phân tích xu hướng trước.")

        exec_details = job.get("ExecutionDetails") or {}
        try:
            rec_res = SocialRecommendationService.generate_recommendations(dataset_id, user_id, use_gemini=False)

            # Kiểm tra tính toàn vẹn và tính hợp lệ của kết quả sinh khuyến nghị
            if not isinstance(rec_res, dict):
                raise ValueError("Kết quả sinh khuyến nghị không hợp lệ (không phải là đối tượng dict).")

            has_success_flag = (rec_res.get("success") is True) or (
                rec_res.get("status") == "success" and rec_res.get("success") is not False
            )
            if not has_success_flag:
                err_msg = rec_res.get("message", "Quá trình sinh khuyến nghị báo trạng thái thất bại.")
                raise RuntimeError(err_msg)

            recs = rec_res.get("recommendations")
            if not isinstance(recs, list):
                raise ValueError("Danh sách khuyến nghị trả về không hợp lệ (không phải là list).")

            total_recs = rec_res.get("total_recommendations")
            if total_recs is None:
                if rec_res.get("status") == "success" and "success" not in rec_res:
                    total_recs = len(recs)
                else:
                    raise ValueError("Thiếu trường bắt buộc 'total_recommendations' trong kết quả trả về.")
            elif not isinstance(total_recs, int) or total_recs != len(recs):
                raise ValueError(
                    f"Số lượng tổng khuyến nghị ({total_recs}) không khớp với số lượng phần tử thực tế ({len(recs)})."
                )

            exec_details["step4_recommendations"] = {
                "success": True,
                "total_recommendations": total_recs,
                "generated_at": time.strftime("%Y-%m-%d %H:%M:%S")
            }

            # Hoàn tất toàn bộ pipeline Social
            db.update_ingestion_job_status(
                job_id=job_id,
                status="Completed",
                execution_details=exec_details
            )

            return {
                "job_id": job_id,
                "dataset_id": dataset_id,
                "status": "Completed",
                "recommendation_results": rec_res,
                "message": "Đã sinh khuyến nghị chiến lược thành công từ Decision Support Agent."
            }

        except Exception as e:
            exec_details["step4_recommendations"] = {
                "success": False,
                "error": str(e),
                "failed_at": time.strftime("%Y-%m-%d %H:%M:%S")
            }
            db.update_ingestion_job_status(
                job_id=job_id,
                status="PartiallyCompleted",
                error_message=str(e)[:500],
                execution_details=exec_details
            )
            raise e

    @classmethod
    def execute_full_social_pipeline(
        cls,
        job_id: int,
        user_id: int,
        time_granularity: str = "Day",
        use_local_nlp: bool = False,
    ) -> Dict[str, Any]:
        """
        Thực thi toàn bộ luồng Social Analytics 4 bước cho IngestionJob.
        Xử lý từng bước tuần tự; nếu một bước thất bại, lưu vết trạng thái chính xác và dừng lại an toàn.
        """
        # Bước 1: Import
        import_res = cls.import_social_for_job(job_id, user_id)
        dataset_id = import_res["dataset_id"]

        # Bước 2: Sentiment
        try:
            sentiment_res = cls.analyze_sentiment_for_job(job_id, user_id, use_local_nlp=use_local_nlp)
        except Exception as e:
            return {
                "job_id": job_id,
                "dataset_id": dataset_id,
                "status": "SocialAnalysisFailed",
                "completed_steps": ["import"],
                "failed_step": "sentiment_analysis",
                "error": str(e),
                "message": f"Dữ liệu đã được nạp (DatasetID #{dataset_id}), nhưng bước phân tích cảm xúc gặp lỗi: {str(e)}"
            }

        # Bước 3: Trends
        try:
            trends_res = cls.analyze_trends_for_job(job_id, user_id, time_granularity=time_granularity)
        except Exception as e:
            return {
                "job_id": job_id,
                "dataset_id": dataset_id,
                "status": "PartiallyCompleted",
                "completed_steps": ["import", "sentiment_analysis"],
                "failed_step": "trend_analysis",
                "error": str(e),
                "message": f"Phân tích cảm xúc hoàn tất, nhưng bước phân tích xu hướng gặp lỗi: {str(e)}"
            }

        # Bước 4: Recommendations
        try:
            recs_res = cls.generate_recommendations_for_job(job_id, user_id)
        except Exception as e:
            return {
                "job_id": job_id,
                "dataset_id": dataset_id,
                "status": "PartiallyCompleted",
                "completed_steps": ["import", "sentiment_analysis", "trend_analysis"],
                "failed_step": "recommendations",
                "error": str(e),
                "message": f"Phân tích xu hướng hoàn tất, nhưng bước sinh khuyến nghị gặp lỗi: {str(e)}"
            }

        return {
            "job_id": job_id,
            "dataset_id": dataset_id,
            "status": "Completed",
            "completed_steps": ["import", "sentiment_analysis", "trend_analysis", "recommendations"],
            "total_posts": import_res.get("total_posts", 0),
            "total_comments": import_res.get("total_comments", 0),
            "total_recommendations": recs_res.get("recommendation_results", {}).get("total_recommendations", 0),
            "message": "Hoàn tất toàn bộ quy trình Social Analytics (4 bước) thành công."
        }

    @classmethod
    def get_social_results_for_job(cls, job_id: int, user_id: int) -> Dict[str, Any]:
        """
        Truy xuất toàn bộ kết quả phân tích Social tương ứng với một IngestionJob.
        Bảo đảm kiểm tra quyền truy cập nghiêm ngặt.
        """
        job = cls._get_and_verify_job(job_id, user_id)
        dataset_id = job.get("SocialDatasetID")
        if not dataset_id:
            return {
                "job_id": job_id,
                "status": job.get("Status"),
                "social_dataset_id": None,
                "message": "Job chưa liên kết với bộ dữ liệu mạng xã hội nào."
            }

        dataset = db.get_social_dataset_by_id(dataset_id, user_id)
        if not dataset:
            # Fallback nếu user là Admin hoặc truy cập qua Job hợp lệ
            dataset = db.get_social_dataset_by_id(dataset_id, None)

        sentiment_stats = db.get_sentiment_results_by_dataset(dataset_id)
        topic_stats = db.get_topic_results_by_dataset(dataset_id)
        trend_stats = db.get_social_trend_results(dataset_id)
        recs = db.get_social_recommendations(dataset_id)

        trend_formatted = None
        if trend_stats:
            trend_formatted = {
                "time_granularity": trend_stats.get("TimeGranularity"),
                "time_stats": json.loads(trend_stats["TimeStatsJSON"]) if trend_stats.get("TimeStatsJSON") else {},
                "top_topics": json.loads(trend_stats["TopTopicsJSON"]) if trend_stats.get("TopTopicsJSON") else [],
                "risk_signals": json.loads(trend_stats["RiskSignalsJSON"]) if trend_stats.get("RiskSignalsJSON") else [],
                "analyzed_at": str(trend_stats.get("AnalyzedAt"))
            }

        decision_support = None
        if dataset and dataset.get("AnalysisStatus") in ["Analyzed", "Partial"]:
            try:
                from services.decision_support_agent import DecisionSupportAgent
                owner_id = dataset.get("UserID") or user_id
                decision_support = DecisionSupportAgent.get_decision_support(dataset_id, owner_id)
            except Exception as e:
                print(f"[SocialAgentAdapter] Could not load decision support for dataset {dataset_id}: {e}")

        return {
            "job_id": job_id,
            "job_status": job.get("Status"),
            "social_dataset_id": dataset_id,
            "dataset_name": dataset.get("DatasetName") if dataset else None,
            "analysis_status": dataset.get("AnalysisStatus") if dataset else None,
            "total_posts": dataset.get("TotalPosts", 0) if dataset else 0,
            "total_comments": dataset.get("TotalComments", 0) if dataset else 0,
            "sentiment_results": sentiment_stats,
            "topic_results": topic_stats,
            "trend_results": trend_formatted,
            "total_recommendations": len(recs),
            "recommendations": recs,
            "decision_support": decision_support,
            "execution_details": job.get("ExecutionDetails")
        }

    @classmethod
    def _get_and_verify_job(cls, job_id: int, user_id: int) -> Dict[str, Any]:
        """Xác minh quyền truy cập và thông tin IngestionJob"""
        job = db.get_ingestion_job(job_id)
        if not job:
            raise ValueError(f"Không tìm thấy phiên tiếp nhận dữ liệu với JobID #{job_id}.")

        # Kiểm tra quyền
        if job.get("UserID") != user_id:
            # Kiểm tra xem có vai trò trong phòng ban không
            dept_id = job.get("DepartmentID")
            roles = db.get_user_department_roles(user_id) if dept_id else []
            has_dept_role = any(r.get("DepartmentID") == dept_id for r in roles)
            if not has_dept_role:
                conn = db.get_connection()
                cur = conn.cursor()
                cur.execute("SELECT Role FROM dbo.Users WHERE UserID = ?", (user_id,))
                r = cur.fetchone()
                conn.close()
                if not (r and str(r[0]).lower() == 'admin'):
                    raise PermissionError("Bạn không có quyền truy cập hoặc thực thi trên phiên tiếp nhận này.")

        return job
