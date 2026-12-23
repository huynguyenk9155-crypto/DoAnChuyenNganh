# -*- coding: utf-8 -*-
"""
Repository Quản lý Bảo trì & Dọn dẹp Hệ thống (Maintenance Repository)
Hỗ trợ dọn dẹp dữ liệu kiểm thử rác (IngestionJobs, ApprovalRequests, ExternalSyncLogs, duplicate SocialDatasets, AuditLogs, TokenLogs)
nhằm đưa Dashboard về trạng thái tinh gọn, trực quan, chính xác mà không ảnh hưởng cấu hình cốt lõi.
"""

import os
import json
from typing import Dict, Any, Optional, List, Set
from core.db_connection import get_connection


class MaintenanceRepository:
    """Repository thực thi các tác vụ dọn dẹp dữ liệu kiểm thử và bảo trì hệ thống."""

    @staticmethod
    def get_upload_root(project_root: Optional[str] = None) -> str:
        """Trả về đường dẫn tuyệt đối chuẩn hóa tới thư mục uploads/ của dự án."""
        root = project_root or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        return os.path.realpath(os.path.join(root, "uploads"))

    @classmethod
    def is_path_inside_uploads(cls, file_path: Optional[str], project_root: Optional[str] = None) -> bool:
        """Kiểm tra an toàn xem file_path có nằm nghiêm ngặt trong thư mục uploads/ hay không."""
        if not file_path or not isinstance(file_path, str):
            return False
        upload_root = cls.get_upload_root(project_root)
        try:
            real_target = os.path.realpath(file_path)
            return os.path.commonpath([upload_root, real_target]) == upload_root and real_target != upload_root
        except (ValueError, OSError):
            return False

    @classmethod
    def resolve_existing_upload_path(
        cls,
        file_path: Optional[str],
        project_root: Optional[str] = None
    ) -> Optional[str]:
        """
        Kiểm tra file vật lý tương ứng với file_path còn tồn tại trên ổ đĩa hay không.
        Hỗ trợ cả đường dẫn tuyệt đối, tương đối, hoặc file nằm trong uploads/ và uploads/live_sources/.
        """
        if not file_path or not isinstance(file_path, str):
            return None
        clean_path = file_path.strip()
        if not clean_path:
            return None

        upload_root = cls.get_upload_root(project_root)
        candidates = [clean_path]
        if not os.path.isabs(clean_path):
            root = project_root or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            candidates.append(os.path.join(root, clean_path))
        base = os.path.basename(clean_path)
        if base:
            candidates.append(os.path.join(upload_root, base))
            candidates.append(os.path.join(upload_root, "live_sources", base))

        for cand in candidates:
            try:
                if cand and os.path.isfile(cand):
                    return os.path.realpath(cand)
            except OSError:
                continue
        return None

    @classmethod
    def safe_remove_upload_file(
        cls,
        file_path: Optional[str],
        project_root: Optional[str] = None
    ) -> bool:
        """Xóa an toàn 1 file vật lý CHỈ KHI file đó nằm trong thư mục uploads/."""
        resolved = cls.resolve_existing_upload_path(file_path, project_root=project_root)
        if not resolved:
            return False
        if not cls.is_path_inside_uploads(resolved, project_root=project_root):
            return False
        try:
            os.remove(resolved)
            return True
        except OSError:
            return False

    @staticmethod
    def delete_jobs_by_ids(cursor, job_ids: List[int]) -> int:
        """Xóa an toàn danh sách IngestionJobs và toàn bộ bảng con tham chiếu FK."""
        clean_ids = [int(jid) for jid in (job_ids or []) if jid is not None]
        if not clean_ids:
            return 0
        placeholders = ",".join(["?"] * len(clean_ids))
        params = tuple(clean_ids)
        cursor.execute(f"DELETE FROM dbo.ApprovalRequests WHERE JobID IN ({placeholders})", params)
        cursor.execute(f"DELETE FROM dbo.ExternalSyncLogs WHERE JobID IN ({placeholders})", params)
        cursor.execute(f"DELETE FROM dbo.DepartmentTasks WHERE JobID IN ({placeholders})", params)
        cursor.execute(f"DELETE FROM dbo.ExceptionRecords WHERE JobID IN ({placeholders})", params)
        cursor.execute(f"DELETE FROM dbo.Academic_GradeProposals WHERE SourceJobID IN ({placeholders})", params)
        cursor.execute(f"DELETE FROM dbo.Admissions_Leads WHERE SourceJobID IN ({placeholders})", params)
        cursor.execute(f"DELETE FROM dbo.Finance_Transactions WHERE SourceJobID IN ({placeholders})", params)
        cursor.execute(f"DELETE FROM dbo.StudentAffairs_Records WHERE SourceJobID IN ({placeholders})", params)
        cursor.execute(f"DELETE FROM dbo.IngestionJobs WHERE JobID IN ({placeholders})", params)
        return cursor.rowcount or 0

    @classmethod
    def cleanup_records_by_file_path(
        cls,
        cursor,
        file_path: Optional[str],
        project_root: Optional[str] = None
    ) -> Dict[str, int]:
        """
        Xóa song song các bản ghi IngestionJobs & SocialDatasets có FilePath trùng với file bị xóa
        (so khớp theo đường dẫn đầy đủ hoặc tên file gốc lưu trong uploads/).
        """
        stats = {"deleted_jobs": 0, "deleted_datasets": 0}
        if not file_path or not isinstance(file_path, str):
            return stats

        raw_path = file_path.strip()
        norm_path = os.path.normpath(raw_path).lower()
        base_name = os.path.basename(raw_path).lower()

        def _matches_path(db_path: Optional[str]) -> bool:
            if not db_path:
                return False
            db_norm = os.path.normpath(str(db_path).strip()).lower()
            if db_norm == norm_path:
                return True
            if base_name and os.path.basename(db_norm) == base_name:
                return True
            return False

        # 1. Tìm các SocialDatasets trùng đường dẫn
        matched_ds_ids: List[int] = []
        try:
            cursor.execute("SELECT DatasetID, FilePath FROM dbo.SocialDatasets WHERE FilePath IS NOT NULL")
            for row in cursor.fetchall():
                if _matches_path(row[1]):
                    matched_ds_ids.append(int(row[0]))
        except Exception:
            pass

        # 2. Tìm các IngestionJobs trùng đường dẫn hoặc liên kết với các Dataset bị xóa
        matched_job_ids: Set[int] = set()
        try:
            cursor.execute("SELECT JobID, FilePath, SocialDatasetID FROM dbo.IngestionJobs")
            for row in cursor.fetchall():
                jid, jpath, ds_id = row[0], row[1], row[2]
                if _matches_path(jpath) or (ds_id is not None and int(ds_id) in matched_ds_ids):
                    matched_job_ids.add(int(jid))
        except Exception:
            pass

        if matched_job_ids:
            stats["deleted_jobs"] = cls.delete_jobs_by_ids(cursor, sorted(matched_job_ids))

        if matched_ds_ids:
            ds_placeholders = ",".join(["?"] * len(matched_ds_ids))
            ds_params = tuple(matched_ds_ids)
            cursor.execute(f"UPDATE dbo.IngestionJobs SET SocialDatasetID = NULL WHERE SocialDatasetID IN ({ds_placeholders})", ds_params)
            cursor.execute(f"DELETE FROM dbo.ChatSessions WHERE DatasetID IN ({ds_placeholders})", ds_params)
            cursor.execute(f"DELETE FROM dbo.Reports WHERE DatasetID IN ({ds_placeholders})", ds_params)
            cursor.execute(f"DELETE FROM dbo.SocialDatasets WHERE DatasetID IN ({ds_placeholders})", ds_params)
            stats["deleted_datasets"] = cursor.rowcount or 0

        return stats

    @classmethod
    def _cleanup_orphaned_upload_files(
        cls,
        referenced_paths: Set[str],
        extra_candidate_paths: Optional[Set[str]] = None,
        project_root: Optional[str] = None
    ) -> int:
        """
        Xóa song song mọi file vật lý trong uploads/ (kể cả uploads/live_sources/)
        không còn được tham chiếu bởi bất kỳ bản ghi nào trong CSDL.
        """
        upload_root = cls.get_upload_root(project_root)
        normalized_keep = {os.path.normcase(os.path.realpath(p)) for p in referenced_paths if p}
        deleted = 0

        if extra_candidate_paths:
            for cand in extra_candidate_paths:
                resolved = cls.resolve_existing_upload_path(cand, project_root=project_root)
                if resolved and cls.is_path_inside_uploads(resolved, project_root=project_root):
                    if os.path.normcase(resolved) not in normalized_keep:
                        try:
                            os.remove(resolved)
                            deleted += 1
                        except OSError:
                            pass

        if os.path.isdir(upload_root):
            for dirpath, _dirnames, filenames in os.walk(upload_root):
                for fn in filenames:
                    full_p = os.path.realpath(os.path.join(dirpath, fn))
                    if not cls.is_path_inside_uploads(full_p, project_root=project_root):
                        continue
                    if os.path.normcase(full_p) not in normalized_keep:
                        try:
                            os.remove(full_p)
                            deleted += 1
                        except OSError:
                            pass
        return deleted

    @staticmethod
    def get_cleanup_preview() -> Dict[str, Any]:
        """Lấy thông tin tổng quan trước khi dọn dẹp để hiển thị trên giao diện xác nhận."""
        conn = get_connection()
        cur = conn.cursor()
        try:
            cur.execute("SELECT COUNT(*) FROM dbo.IngestionJobs")
            total_jobs = cur.fetchone()[0] or 0

            cur.execute("SELECT COUNT(*) FROM dbo.ApprovalRequests WHERE Status = 'Pending'")
            pending_approvals = cur.fetchone()[0] or 0

            cur.execute("SELECT COUNT(*) FROM dbo.SocialDatasets")
            total_datasets = cur.fetchone()[0] or 0

            # Tìm số dataset trùng lặp (không phải là mới nhất cho mỗi file)
            cur.execute("""
                SELECT COUNT(*) FROM dbo.SocialDatasets 
                WHERE DatasetID NOT IN (
                    SELECT MAX(DatasetID) FROM dbo.SocialDatasets GROUP BY FilePath
                )
            """)
            duplicate_datasets = cur.fetchone()[0] or 0

            # Tìm số nhật ký kiểm toán cũ của các phiên test đã bị xóa
            cur.execute("""
                SELECT COUNT(*) FROM dbo.AuditLogs
                WHERE NOT (
                    (TargetEntity = 'IngestionJobs' AND TargetID IN (
                        SELECT CAST(JobID AS NVARCHAR) FROM dbo.IngestionJobs
                    ))
                    OR ActionName = 'PURGE_TEST_DATA'
                )
            """)
            obsolete_audit_logs = cur.fetchone()[0] or 0

            return {
                "total_jobs": total_jobs,
                "pending_approvals": pending_approvals,
                "total_datasets": total_datasets,
                "duplicate_datasets": duplicate_datasets,
                "obsolete_audit_logs": obsolete_audit_logs
            }
        finally:
            conn.close()

    @staticmethod
    def purge_test_data(mode: str = "keep_latest", user_id: Optional[int] = None, ip_address: Optional[str] = None) -> Dict[str, Any]:
        """
        Dọn dẹp dữ liệu kiểm thử rác trong CSDL (bao gồm Job, Phê duyệt, Dataset trùng và Nhật ký kiểm toán cũ).
        Đồng thời tái đánh số liên tục (re-sequence) cho LogID từ 1 để loại bỏ các số nhảy vọt (2000+).
        
        :param mode: 'keep_latest' (giữ lại 1 bản mới nhất cho mỗi file và các Job/AuditLogs tương ứng)
                     hoặc 'full_clean' (dọn sạch toàn bộ về 0).
        :param user_id: ID cán bộ thực hiện thao tác.
        :param ip_address: Địa chỉ IP người dùng để ghi AuditLog.
        :return: Dict chứa thống kê số lượng bản ghi đã dọn dẹp.
        """
        conn = get_connection()
        conn.autocommit = False
        cur = conn.cursor()

        deleted_stats = {
            "deleted_jobs": 0,
            "deleted_approvals": 0,
            "deleted_sync_logs": 0,
            "deleted_datasets": 0,
            "deleted_comments": 0,
            "deleted_audit_logs": 0,
            "deleted_token_logs": 0,
            "deleted_files": 0,
            "kept_datasets": [],
            "kept_jobs": [],
            "mode": mode
        }

        try:
            kept_dataset_ids = []
            kept_job_ids = []
            candidate_delete_paths: Set[str] = set()

            # Thu thập toàn bộ đường dẫn file hiện có trước khi xóa để đối chiếu xóa song song trên đĩa
            try:
                cur.execute("SELECT FilePath FROM dbo.SocialDatasets WHERE FilePath IS NOT NULL")
                for row in cur.fetchall():
                    if row[0]:
                        candidate_delete_paths.add(str(row[0]))
            except Exception:
                pass
            try:
                cur.execute("SELECT FilePath FROM dbo.IngestionJobs WHERE FilePath IS NOT NULL")
                for row in cur.fetchall():
                    if row[0]:
                        candidate_delete_paths.add(str(row[0]))
            except Exception:
                pass

            if mode == "keep_latest":
                # 1. Tìm Dataset mới nhất cho từng FilePath (chỉ giữ dataset còn tệp vật lý nếu có FilePath)
                cur.execute("""
                    SELECT d.DatasetID, d.FilePath
                    FROM dbo.SocialDatasets d
                    INNER JOIN (
                        SELECT MAX(DatasetID) as LatestID
                        FROM dbo.SocialDatasets
                        GROUP BY FilePath
                    ) latest ON d.DatasetID = latest.LatestID
                """)
                rows = cur.fetchall()
                for ds_id, ds_fpath in rows:
                    if ds_id is None:
                        continue
                    if ds_fpath and not MaintenanceRepository.resolve_existing_upload_path(ds_fpath):
                        continue
                    kept_dataset_ids.append(ds_id)

                # Nếu không có dataset nào có FilePath hợp lệ, lấy tối đa 2 dataset mới nhất còn file (hoặc không dùng file)
                if not kept_dataset_ids:
                    cur.execute("SELECT TOP 10 DatasetID, FilePath FROM dbo.SocialDatasets ORDER BY DatasetID DESC")
                    for ds_id, ds_fpath in cur.fetchall():
                        if ds_fpath and not MaintenanceRepository.resolve_existing_upload_path(ds_fpath):
                            continue
                        kept_dataset_ids.append(ds_id)
                        if len(kept_dataset_ids) >= 2:
                            break

                # 2. Tìm Job tương ứng với các Dataset được giữ (chỉ giữ job còn file vật lý nếu có FilePath)
                if kept_dataset_ids:
                    placeholders = ','.join(['?'] * len(kept_dataset_ids))
                    cur.execute(f"""
                        SELECT JobID, FilePath FROM dbo.IngestionJobs 
                        WHERE SocialDatasetID IN ({placeholders})
                    """, tuple(kept_dataset_ids))
                    for jid, jpath in cur.fetchall():
                        if jpath and not MaintenanceRepository.resolve_existing_upload_path(jpath):
                            continue
                        kept_job_ids.append(jid)

                # Nếu vẫn chưa có kept_jobs, lấy tối đa 2 Job mới nhất hoàn tất và còn file vật lý
                if not kept_job_ids:
                    cur.execute("""
                        SELECT TOP 10 JobID, FilePath
                        FROM dbo.IngestionJobs
                        WHERE Status = 'Completed' AND COALESCE(TotalRecords, ValidRecords, 0) > 0
                        ORDER BY JobID DESC
                    """)
                    for jid, jpath in cur.fetchall():
                        if jpath and not MaintenanceRepository.resolve_existing_upload_path(jpath):
                            continue
                        kept_job_ids.append(jid)
                        if len(kept_job_ids) >= 2:
                            break

            deleted_stats["kept_datasets"] = kept_dataset_ids
            deleted_stats["kept_jobs"] = kept_job_ids

            # --- BƯỚC 1: XỬ LÝ SOCIAL DATASETS ---
            if mode == "full_clean" or not kept_dataset_ids:
                # Gỡ liên kết IngestionJobs
                cur.execute("UPDATE dbo.IngestionJobs SET SocialDatasetID = NULL")
                # Xóa ChatSessions và Reports liên quan
                cur.execute("DELETE FROM dbo.ChatSessions WHERE DatasetID IS NOT NULL")
                cur.execute("DELETE FROM dbo.Reports WHERE DatasetID IS NOT NULL")
                # Xóa toàn bộ SocialDatasets (CASCADE sẽ xóa posts, comments, recommendations, trends)
                cur.execute("DELETE FROM dbo.SocialDatasets")
                deleted_stats["deleted_datasets"] = cur.rowcount
            else:
                placeholders = ','.join(['?'] * len(kept_dataset_ids))
                cur.execute(f"UPDATE dbo.IngestionJobs SET SocialDatasetID = NULL WHERE SocialDatasetID NOT IN ({placeholders})", tuple(kept_dataset_ids))
                cur.execute(f"DELETE FROM dbo.ChatSessions WHERE DatasetID NOT IN ({placeholders})", tuple(kept_dataset_ids))
                cur.execute(f"DELETE FROM dbo.Reports WHERE DatasetID NOT IN ({placeholders})", tuple(kept_dataset_ids))
                cur.execute(f"DELETE FROM dbo.SocialDatasets WHERE DatasetID NOT IN ({placeholders})", tuple(kept_dataset_ids))
                deleted_stats["deleted_datasets"] = cur.rowcount

            # --- BƯỚC 2: XỬ LÝ CÁC BẢNG LIÊN KẾT INGESTION JOBS ---
            if mode == "full_clean" or not kept_job_ids:
                cur.execute("DELETE FROM dbo.ApprovalRequests")
                deleted_stats["deleted_approvals"] = cur.rowcount
                cur.execute("DELETE FROM dbo.ExternalSyncLogs")
                deleted_stats["deleted_sync_logs"] = cur.rowcount
                cur.execute("DELETE FROM dbo.DepartmentTasks")
                cur.execute("DELETE FROM dbo.ExceptionRecords")
                cur.execute("DELETE FROM dbo.Academic_GradeProposals")
                cur.execute("DELETE FROM dbo.Admissions_Leads")
                cur.execute("DELETE FROM dbo.Finance_Transactions")
                cur.execute("DELETE FROM dbo.StudentAffairs_Records")
                cur.execute("DELETE FROM dbo.IngestionJobs")
                deleted_stats["deleted_jobs"] = cur.rowcount
            else:
                job_placeholders = ','.join(['?'] * len(kept_job_ids))
                cur.execute(f"DELETE FROM dbo.ApprovalRequests WHERE JobID NOT IN ({job_placeholders}) OR JobID IS NULL", tuple(kept_job_ids))
                deleted_stats["deleted_approvals"] = cur.rowcount

                cur.execute(f"DELETE FROM dbo.ExternalSyncLogs WHERE JobID NOT IN ({job_placeholders}) OR JobID IS NULL", tuple(kept_job_ids))
                deleted_stats["deleted_sync_logs"] = cur.rowcount

                cur.execute(f"DELETE FROM dbo.DepartmentTasks WHERE JobID NOT IN ({job_placeholders}) OR JobID IS NULL", tuple(kept_job_ids))
                cur.execute(f"DELETE FROM dbo.ExceptionRecords WHERE JobID NOT IN ({job_placeholders})", tuple(kept_job_ids))
                cur.execute(f"DELETE FROM dbo.Academic_GradeProposals WHERE SourceJobID NOT IN ({job_placeholders}) OR SourceJobID IS NULL", tuple(kept_job_ids))
                cur.execute(f"DELETE FROM dbo.Admissions_Leads WHERE SourceJobID NOT IN ({job_placeholders}) OR SourceJobID IS NULL", tuple(kept_job_ids))
                cur.execute(f"DELETE FROM dbo.Finance_Transactions WHERE SourceJobID NOT IN ({job_placeholders}) OR SourceJobID IS NULL", tuple(kept_job_ids))
                cur.execute(f"DELETE FROM dbo.StudentAffairs_Records WHERE SourceJobID NOT IN ({job_placeholders}) OR SourceJobID IS NULL", tuple(kept_job_ids))

                cur.execute(f"DELETE FROM dbo.IngestionJobs WHERE JobID NOT IN ({job_placeholders})", tuple(kept_job_ids))
                deleted_stats["deleted_jobs"] = cur.rowcount

            # --- BƯỚC 3: DỌN DẸP NHẬT KÝ KIỂM TOÁN VÀ THAO TÁC AI KIỂM THỬ CŨ ---
            if mode == "full_clean":
                cur.execute("DELETE FROM dbo.AuditLogs WHERE ActionName != 'PURGE_TEST_DATA'")
                deleted_stats["deleted_audit_logs"] = cur.rowcount
                cur.execute("DELETE FROM dbo.TokenLogs")
                deleted_stats["deleted_token_logs"] = cur.rowcount
            else:
                if kept_job_ids:
                    job_str_ids = [str(jid) for jid in kept_job_ids]
                    placeholders_str = ','.join(['?'] * len(job_str_ids))
                    cur.execute(f"""
                        DELETE FROM dbo.AuditLogs 
                        WHERE NOT (
                            (TargetEntity = 'IngestionJobs' AND TargetID IN ({placeholders_str}))
                            OR ActionName = 'PURGE_TEST_DATA'
                        )
                    """, tuple(job_str_ids))
                else:
                    cur.execute("DELETE FROM dbo.AuditLogs WHERE ActionName != 'PURGE_TEST_DATA'")
                deleted_stats["deleted_audit_logs"] = cur.rowcount

                # Dọn dẹp TokenLogs cũ từ các bài stress test
                cur.execute("DELETE FROM dbo.TokenLogs WHERE LogTime < '2026-10-31 00:00:00'")
                deleted_stats["deleted_token_logs"] = cur.rowcount

            # --- BƯỚC 4: TÁI ĐÁNH SỐ (RE-SEQUENCE) VÀ GHI AUDIT LOG BẢO TRÌ ---
            # Thu thập các audit logs hợp lệ còn lại để tái đánh số liên tục từ 1
            cur.execute("""
                SELECT ActorID, ActorType, DepartmentID, ActionName, TargetEntity, TargetID,
                       DetailsJSON, IPAddress, Status, ExecutionTimeMs, Timestamp
                FROM dbo.AuditLogs
                WHERE ActionName != 'PURGE_TEST_DATA'
                ORDER BY AuditID ASC
            """)
            retained_logs = cur.fetchall()

            # Truncate bảng AuditLogs để reset IDENTITY về 1
            cur.execute("TRUNCATE TABLE dbo.AuditLogs")

            # Chèn lại các bản ghi hợp lệ theo thứ tự thời gian
            for log_row in retained_logs:
                cur.execute("""
                    INSERT INTO dbo.AuditLogs (
                        ActorID, ActorType, DepartmentID, ActionName, TargetEntity, TargetID,
                        DetailsJSON, IPAddress, Status, ExecutionTimeMs, Timestamp
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, log_row)

            # Thu thập các FilePath còn lại đang được tham chiếu trong DB để giữ lại trên ổ đĩa
            referenced_paths: Set[str] = set()
            for table_sql in (
                "SELECT FilePath FROM dbo.SocialDatasets WHERE FilePath IS NOT NULL",
                "SELECT FilePath FROM dbo.IngestionJobs WHERE FilePath IS NOT NULL",
                "SELECT FilePath FROM dbo.ExcelFiles WHERE FilePath IS NOT NULL",
            ):
                try:
                    cur.execute(table_sql)
                    for row in cur.fetchall():
                        if row[0]:
                            resolved = MaintenanceRepository.resolve_existing_upload_path(str(row[0]))
                            if resolved:
                                referenced_paths.add(resolved)
                            else:
                                referenced_paths.add(str(row[0]))
                except Exception:
                    pass

            # Ghi audit log bảo trì mới nhất
            cur.execute("""
                INSERT INTO dbo.AuditLogs (
                    ActorID, ActorType, DepartmentID, ActionName, TargetEntity, TargetID,
                    DetailsJSON, IPAddress, Status, ExecutionTimeMs, Timestamp
                ) VALUES (?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, GETDATE())
            """, (
                user_id,
                'Admin' if user_id else 'System',
                'PURGE_TEST_DATA',
                'SystemMaintenance',
                mode,
                json.dumps(deleted_stats, ensure_ascii=False),
                ip_address or '127.0.0.1',
                'Success',
                120
            ))

            conn.commit()

            # Xóa song song toàn bộ file vật lý mồ côi trong uploads/ (chỉ sau khi DB commit thành công)
            deleted_stats["deleted_files"] = MaintenanceRepository._cleanup_orphaned_upload_files(
                referenced_paths=referenced_paths,
                extra_candidate_paths=candidate_delete_paths
            )
            return {"status": "success", "data": deleted_stats}
        except Exception as e:
            conn.rollback()
            return {"status": "error", "message": f"Lỗi khi dọn dẹp dữ liệu kiểm thử: {str(e)}"}
        finally:
            conn.close()
