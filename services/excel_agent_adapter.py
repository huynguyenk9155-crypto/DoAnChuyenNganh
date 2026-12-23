import os
import io
import json
import time
from typing import Dict, List, Any, Optional
import pandas as pd

import database as db
from services.data_processor import (
    deep_clean_data,
    get_cleaning_suggestions,
    _analyze_dataframe,
    generate_auto_chart,
    generate_plotly_json,
    generate_chart_insight,
    build_smart_summary_v2
)
from services.pandas_agent import ask_pandas_agent
from services.report_service import (
    get_report_prompt,
    get_template_report_prompt,
    get_available_templates,
    get_available_styles
)
from database import get_key_rotator


# ── ĐỊNH NGHĨA TRẠNG THÁI EXCEL PIPELINE TRÊN INGESTIONJOBS ───────────────────
STATUS_EXCEL_ANALYZED = "ExcelAnalyzed"
STATUS_EXCEL_FAILED = "ExcelAnalysisFailed"


def _read_df_safe(file_path: str, max_rows: int = 100000) -> pd.DataFrame:
    """Đọc dữ liệu bảng từ file CSV, Excel an toàn với giới hạn hàng phòng tránh quá tải bộ nhớ"""
    ext = os.path.splitext(file_path)[1].lower()
    if ext == '.csv':
        try:
            return pd.read_csv(file_path, nrows=max_rows, encoding='utf-8')
        except UnicodeDecodeError:
            return pd.read_csv(file_path, nrows=max_rows, encoding='latin1')
    elif ext in ['.xlsx', '.xls']:
        return pd.read_excel(file_path, nrows=max_rows)
    elif ext == '.json':
        return pd.read_json(file_path)
    else:
        raise ValueError(f"Định dạng file '{ext}' không được hỗ trợ đọc bảng dữ liệu.")


class ExcelAgentAdapter:
    """
    Adapter tích hợp năng lực Excel Agent vào AI Agent điều phối trung tâm (Giai đoạn 6).
    
    Nhiệm vụ:
    1. Tiếp nhận IngestionJob thuộc loại GeneralDataset hoặc job yêu cầu phân tích dữ liệu bảng.
    2. Nạp dữ liệu vào bảng ExcelFiles và tạo ChatSession, liên kết ExcelFileID vào IngestionJobs.
    3. Bảo đảm tính Idempotency: Không tạo trùng file và session khi chạy lại.
    4. Tự động hồ sơ hóa dữ liệu (Profiling): làm sạch dữ liệu, đề xuất sửa lỗi, phát hiện loại biểu đồ tối ưu.
    5. Hỏi đáp thông minh với Pandas Agent (Code Interpreter) trên dữ liệu của Job.
    6. Tạo báo cáo phân tích AI tự động (Reports) theo template hoặc phong cách yêu cầu.
    7. Giữ nguyên 100% các API và chức năng Excel Agent cũ.
    """

    @classmethod
    def import_and_profile_excel_for_job(cls, job_id: int, user_id: int) -> Dict[str, Any]:
        """
        Bước 1: Nạp file vào ExcelFiles, khởi tạo ChatSession và sinh hồ sơ phân tích dữ liệu bảng.
        """
        job = cls._get_and_verify_job(job_id, user_id)
        file_path = job.get("FilePath")
        if not file_path or not os.path.exists(file_path):
            raise FileNotFoundError(f"File nguồn của Job #{job_id} không tồn tại trên hệ thống.")

        filename = job.get("FileName")
        file_size = job.get("FileSize", 0)

        # 1. Chống trùng lặp (Idempotency)
        existing_file_id = job.get("ExcelFileID")
        file_id = None
        session_id = None

        conn = db.get_connection()
        cursor = conn.cursor()
        try:
            if existing_file_id:
                cursor.execute("SELECT FileID FROM dbo.ExcelFiles WHERE FileID = ?", (existing_file_id,))
                row = cursor.fetchone()
                if row:
                    file_id = row[0]
                    cursor.execute("SELECT TOP 1 SessionID FROM dbo.ChatSessions WHERE FileID = ?", (file_id,))
                    s_row = cursor.fetchone()
                    if s_row:
                        session_id = s_row[0]

            if not file_id:
                # Thêm vào ExcelFiles
                cursor.execute("""
                    INSERT INTO dbo.ExcelFiles (UserID, FileName, FilePath, UploadDate, Status, FileSize)
                    OUTPUT INSERTED.FileID
                    VALUES (?, ?, ?, GETDATE(), 'Success', ?)
                """, (user_id, filename, file_path, file_size))
                file_id = cursor.fetchone()[0]

                # Tạo ChatSession
                short_title = filename.rsplit('.', 1)[0][:40]
                cursor.execute("""
                    INSERT INTO dbo.ChatSessions (UserID, FileID, StartTime, SessionTitle)
                    OUTPUT INSERTED.SessionID
                    VALUES (?, ?, GETDATE(), ?)
                """, (user_id, file_id, f"Session Job #{job_id} - {short_title}"))
                session_id = cursor.fetchone()[0]
                conn.commit()

        finally:
            conn.close()

        # 2. Đọc DataFrame và hồ sơ hóa dữ liệu (Profiling)
        df_raw = _read_df_safe(file_path, max_rows=100000)
        df_clean, cleaning_report = deep_clean_data(df_raw)
        cleaning_hints = get_cleaning_suggestions(df_clean)

        chart_info = _analyze_dataframe(df_clean)
        chart_type = chart_info.get("chart_type", "none")
        chart_reason = chart_info.get("reason", "")
        chart_path = generate_auto_chart(df_clean, file_id)
        plotly_json = generate_plotly_json(df_clean)
        chart_insights = generate_chart_insight(df_clean, chart_info)

        # Lưu thông tin PlotlyJSON vào Reports nếu chưa có
        conn = db.get_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("SELECT ReportID FROM dbo.Reports WHERE FileID = ?", (file_id,))
            if not cursor.fetchone():
                cursor.execute("""
                    INSERT INTO dbo.Reports (FileID, [Content], CreatedDate, Summary, PlotlyJSON)
                    VALUES (?, '', GETDATE(), N'Báo cáo tự động từ IngestionJob', ?)
                """, (file_id, plotly_json))
                conn.commit()
        except Exception as e:
            print(f"[ExcelAgentAdapter] Lưu Report error: {e}")
        finally:
            conn.close()

        # Cập nhật IngestionJobs
        exec_details = job.get("ExecutionDetails") or {}
        exec_details["excel_profiling"] = {
            "excel_file_id": file_id,
            "session_id": session_id,
            "rows_count": len(df_raw),
            "columns": list(df_raw.columns),
            "chart_type": chart_type,
            "chart_reason": chart_reason,
            "chart_path": chart_path,
            "insights_count": len(chart_insights),
            "profiled_at": time.strftime("%Y-%m-%d %H:%M:%S")
        }

        db.update_ingestion_job_status(
            job_id=job_id,
            status="ExcelAnalyzed",
            excel_file_id=file_id,
            total_records=len(df_raw),
            valid_records=len(df_clean),
            execution_details=exec_details
        )

        return {
            "job_id": job_id,
            "excel_file_id": file_id,
            "session_id": session_id,
            "status": "ExcelAnalyzed",
            "total_rows": len(df_raw),
            "columns": list(df_raw.columns),
            "chart_type": chart_type,
            "chart_reason": chart_reason,
            "chart_path": chart_path,
            "chart_insights": chart_insights,
            "cleaning_report": cleaning_report,
            "cleaning_hints": cleaning_hints,
            "message": "Hồ sơ hóa và phân tích dữ liệu bảng Excel thành công."
        }

    @classmethod
    def ask_job_data(cls, job_id: int, user_id: int, question: str) -> Dict[str, Any]:
        """
        Hỏi đáp dữ liệu thông minh bằng Pandas Agent trên file nguồn của Job.
        Lưu lịch sử hội thoại vào ChatMessages.
        """
        if not question or not question.strip():
            raise ValueError("Câu hỏi không được để trống.")

        job = cls._get_and_verify_job(job_id, user_id)
        file_id = job.get("ExcelFileID")
        if not file_id:
            init_res = cls.import_and_profile_excel_for_job(job_id, user_id)
            file_id = init_res["excel_file_id"]
            job = cls._get_and_verify_job(job_id, user_id)

        file_path = job.get("FilePath")
        df = _read_df_safe(file_path, max_rows=100000)

        # Gọi Pandas Agent
        answer = ask_pandas_agent(df=df, question=question)

        # Lưu tin nhắn vào ChatMessages
        session_id = None
        conn = db.get_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("SELECT TOP 1 SessionID FROM dbo.ChatSessions WHERE FileID = ?", (file_id,))
            s_row = cursor.fetchone()
            if s_row:
                session_id = s_row[0]
                cursor.execute("""
                    INSERT INTO dbo.ChatMessages (SessionID, Role, [Content], CreatedAt)
                    VALUES (?, 'user', ?, GETDATE()), (?, 'assistant', ?, GETDATE())
                """, (session_id, question, session_id, answer))
                conn.commit()
        except Exception as e:
            print(f"[ExcelAgentAdapter] Lưu ChatMessages error: {e}")
        finally:
            conn.close()

        return {
            "job_id": job_id,
            "excel_file_id": file_id,
            "session_id": session_id,
            "question": question,
            "answer": answer,
            "status": "success"
        }

    @classmethod
    def generate_report_for_job(
        cls,
        job_id: int,
        user_id: int,
        template_id: Optional[str] = None,
        style_preference: str = "Kỹ thuật"
    ) -> Dict[str, Any]:
        """
        Sinh báo cáo phân tích AI toàn diện cho Job bằng ReportService và Gemini AI.
        Lưu kết quả vào dbo.Reports và đánh dấu IngestionJobs hoàn tất.
        """
        job = cls._get_and_verify_job(job_id, user_id)
        file_id = job.get("ExcelFileID")
        if not file_id:
            init_res = cls.import_and_profile_excel_for_job(job_id, user_id)
            file_id = init_res["excel_file_id"]
            job = cls._get_and_verify_job(job_id, user_id)

        file_path = job.get("FilePath")
        df_raw = _read_df_safe(file_path, max_rows=100000)
        df_clean, _ = deep_clean_data(df_raw)

        # Tạo prompt báo cáo
        smart_summary = build_smart_summary_v2(df_clean)
        if template_id:
            prompt = get_template_report_prompt(
                data_summary=smart_summary,
                template_key=template_id,
                style_preference=style_preference
            )
        else:
            prompt = get_report_prompt(
                data_summary=smart_summary,
                style_preference=style_preference
            )

        # Gọi Gemini AI
        rotator = get_key_rotator()
        ai_resp = rotator.generate(prompt)
        report_content = ai_resp.text if hasattr(ai_resp, 'text') else str(ai_resp)

        plotly_json = generate_plotly_json(df_clean)

        # Cập nhật Reports
        report_id = None
        conn = db.get_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("SELECT TOP 1 ReportID FROM dbo.Reports WHERE FileID = ?", (file_id,))
            rep_row = cursor.fetchone()
            if rep_row:
                report_id = rep_row[0]
                cursor.execute("""
                    UPDATE dbo.Reports
                    SET [Content] = ?, Summary = ?, PlotlyJSON = ?, CreatedDate = GETDATE()
                    WHERE ReportID = ?
                """, (report_content, f"Báo cáo AI (Phong cách: {style_preference})", plotly_json, report_id))
            else:
                cursor.execute("""
                    INSERT INTO dbo.Reports (FileID, [Content], CreatedDate, Summary, PlotlyJSON)
                    OUTPUT INSERTED.ReportID
                    VALUES (?, ?, GETDATE(), ?, ?)
                """, (file_id, report_content, f"Báo cáo AI (Phong cách: {style_preference})", plotly_json))
                report_id = cursor.fetchone()[0]
            conn.commit()
        finally:
            conn.close()

        # Cập nhật IngestionJobs
        exec_details = job.get("ExecutionDetails") or {}
        exec_details["report_generation"] = {
            "report_id": report_id,
            "template_id": template_id,
            "style_preference": style_preference,
            "generated_at": time.strftime("%Y-%m-%d %H:%M:%S")
        }

        db.update_ingestion_job_status(
            job_id=job_id,
            status="Completed",
            execution_details=exec_details
        )

        return {
            "job_id": job_id,
            "excel_file_id": file_id,
            "report_id": report_id,
            "status": "Completed",
            "report_content": report_content,
            "style_preference": style_preference,
            "template_id": template_id,
            "plotly_json": plotly_json,
            "message": "Sinh báo cáo phân tích AI thành công."
        }

    @classmethod
    def get_excel_results_for_job(cls, job_id: int, user_id: int) -> Dict[str, Any]:
        """
        Truy xuất toàn bộ thông tin phân tích Excel, biểu đồ và báo cáo liên kết với IngestionJob.
        """
        job = cls._get_and_verify_job(job_id, user_id)
        file_id = job.get("ExcelFileID")
        if not file_id:
            return {
                "job_id": job_id,
                "status": job.get("Status"),
                "excel_file_id": None,
                "message": "Job chưa được nạp hoặc phân tích qua Excel Agent."
            }

        conn = db.get_connection()
        cursor = conn.cursor()
        report_data = None
        session_data = None
        try:
            cursor.execute("SELECT FileName, FilePath, UploadDate, Status, FileSize FROM dbo.ExcelFiles WHERE FileID = ?", (file_id,))
            f_row = cursor.fetchone()
            file_info = dict(zip([col[0] for col in cursor.description], f_row)) if f_row else None

            cursor.execute("SELECT TOP 1 ReportID, Content, CreatedDate, Summary, PlotlyJSON FROM dbo.Reports WHERE FileID = ? ORDER BY ReportID DESC", (file_id,))
            r_row = cursor.fetchone()
            report_data = dict(zip([col[0] for col in cursor.description], r_row)) if r_row else None

            cursor.execute("SELECT TOP 1 SessionID, SessionTitle, StartTime FROM dbo.ChatSessions WHERE FileID = ?", (file_id,))
            s_row = cursor.fetchone()
            session_data = dict(zip([col[0] for col in cursor.description], s_row)) if s_row else None

            msg_count = 0
            if session_data:
                cursor.execute("SELECT COUNT(*) FROM dbo.ChatMessages WHERE SessionID = ?", (session_data["SessionID"],))
                msg_count = cursor.fetchone()[0]
        finally:
            conn.close()

        return {
            "job_id": job_id,
            "job_status": job.get("Status"),
            "excel_file_id": file_id,
            "total_rows": job.get("TotalRecords", 0),
            "file_info": file_info,
            "chat_session": session_data,
            "chat_messages_count": msg_count,
            "reports_count": 1 if report_data else 0,
            "latest_report": report_data,
            "execution_details": job.get("ExecutionDetails")
        }

    @classmethod
    def _get_and_verify_job(cls, job_id: int, user_id: int) -> Dict[str, Any]:
        """Xác minh quyền truy cập và thông tin IngestionJob"""
        job = db.get_ingestion_job(job_id)
        if not job:
            raise ValueError(f"Không tìm thấy phiên tiếp nhận dữ liệu với JobID #{job_id}.")

        if job.get("UserID") != user_id:
            conn = db.get_connection()
            cur = conn.cursor()
            cur.execute("SELECT Role FROM dbo.Users WHERE UserID = ?", (user_id,))
            r = cur.fetchone()
            conn.close()
            if not (r and str(r[0]).lower() == 'admin'):
                raise PermissionError("Bạn không có quyền truy cập phiên tiếp nhận dữ liệu này.")

        return job
