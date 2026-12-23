# -*- coding: utf-8 -*-
"""
FileChatAgent — Chatbot Tư Vấn Hỏi Đáp Thông Minh Theo Tệp Tin (File-Aware Data Assistant).
Nhiệm vụ:
1. Gắn kết ngữ cảnh tệp tin (File Context Grounding) từ file upload (CSV, XLSX, JSON).
2. Tự động nhận diện cấu trúc, số dòng/cột, domain nghiệp vụ và dữ liệu phân tích liên quan.
3. Cơ chế suy luận kép (Dual Reasoning Engine):
   - Câu hỏi định lượng/thống kê: Sử dụng Pandas Agent hoặc số liệu CSDL đã đối soát (Zero-Hallucination).
   - Câu hỏi định tính/nguyên nhân/giải pháp: Sử dụng Gemini Key Rotator nạp prompt ngữ cảnh tệp tin kèm trích dẫn chứng cứ.
4. Quản lý lịch sử hội thoại nhiều lượt (Multi-turn conversational memory).
5. Tự động gợi ý 3 câu hỏi tiếp theo dựa trên nội dung tệp tin.
"""

import os
import json
import re
from typing import Dict, List, Any, Optional
import pandas as pd

from core.gemini_rotator import get_key_rotator
import database as db


class FileChatAgent:
    """Agent điều phối hỏi đáp thông minh đa phương thức gắn kết theo ngữ cảnh tệp tin."""

    @classmethod
    def load_dataframe(cls, file_path: str, max_rows: int = 50000) -> pd.DataFrame:
        """Đọc tệp tin thành DataFrame an toàn dựa trên định dạng."""
        if not file_path or not os.path.exists(file_path):
            raise FileNotFoundError(f"Không tìm thấy tệp tin: {file_path}")

        ext = os.path.splitext(file_path)[1].lower()
        if ext == '.csv':
            try:
                return pd.read_csv(file_path, nrows=max_rows, encoding='utf-8')
            except UnicodeDecodeError:
                return pd.read_csv(file_path, nrows=max_rows, encoding='utf-8-sig', errors='replace')
        elif ext in ('.xlsx', '.xls'):
            return pd.read_excel(file_path, nrows=max_rows)
        elif ext == '.json':
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                if isinstance(data, list):
                    return pd.DataFrame(data[:max_rows])
                elif isinstance(data, dict):
                    # Ưu tiên danh sách bình luận thực ("comments") khi đọc JSON đồng bộ từ Facebook/MXH
                    if isinstance(data.get("comments"), list) and len(data["comments"]) > 0:
                        return pd.DataFrame(data["comments"][:max_rows])
                    # Tìm mảng lớn nhất trong dict
                    list_keys = [k for k, v in data.items() if isinstance(v, list) and len(v) > 0]
                    if list_keys:
                        longest_key = max(list_keys, key=lambda k: len(data[k]))
                        return pd.DataFrame(data[longest_key][:max_rows])
                    return pd.DataFrame([data])
            except Exception as e:
                raise ValueError(f"Không thể đọc tệp JSON: {e}")
        else:
            raise ValueError(f"Định dạng tệp {ext} chưa được hỗ trợ.")

    @classmethod
    def get_file_context(
        cls,
        file_path: Optional[str] = None,
        job_id: Optional[int] = None,
        dataset_id: Optional[int] = None
    ) -> Dict[str, Any]:
        """
        Trích xuất thông tin tệp tin toàn diện: metadata, schema, mẫu dòng,
        và toàn bộ kết quả phân tích của AI Agent / Facebook Fanpage từ CSDL.
        """
        from repositories.maintenance_repository import MaintenanceRepository

        real_file_path = file_path
        job_info = None
        social_ds_info = None

        if job_id:
            try:
                job_info = db.get_ingestion_job(job_id)
                if job_info and not real_file_path:
                    real_file_path = job_info.get("FilePath")
                if job_info and job_info.get("SocialDatasetID") and not dataset_id:
                    dataset_id = job_info.get("SocialDatasetID")
            except Exception:
                pass

        if dataset_id:
            try:
                social_ds_info = db.get_social_dataset_by_id(dataset_id)
                if social_ds_info and not real_file_path:
                    real_file_path = social_ds_info.get("FilePath")
            except Exception:
                pass

        # Giải quyết đường dẫn an toàn trong cả uploads/ và uploads/live_sources/
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        upload_folder = os.path.join(project_root, 'uploads')

        if real_file_path and not os.path.exists(real_file_path):
            resolved = MaintenanceRepository.resolve_existing_upload_path(real_file_path, project_root=project_root)
            if resolved:
                real_file_path = resolved
            elif os.path.exists(upload_folder):
                base_target = os.path.basename(real_file_path)
                for f in os.listdir(upload_folder):
                    if f.endswith(base_target) or f == base_target:
                        real_file_path = os.path.join(upload_folder, f)
                        break

        # Nếu vẫn chưa tìm thấy và có dataset_id, tra cứu ngược qua IngestionJobs
        if (not real_file_path or not os.path.exists(real_file_path)) and dataset_id:
            try:
                conn = db.get_connection()
                cur = conn.cursor()
                cur.execute("SELECT FilePath FROM IngestionJobs WHERE SocialDatasetID = ? OR JobID = ?", (dataset_id, dataset_id))
                r = cur.fetchone()
                if r and r[0]:
                    resolved = MaintenanceRepository.resolve_existing_upload_path(str(r[0]), project_root=project_root)
                    if resolved:
                        real_file_path = resolved
                    elif os.path.exists(str(r[0])):
                        real_file_path = str(r[0])
                conn.close()
            except Exception:
                pass

        has_physical_file = bool(real_file_path and os.path.exists(real_file_path))
        if not has_physical_file and not dataset_id:
            raise FileNotFoundError("Không tìm thấy đường dẫn tệp tin hợp lệ trên máy chủ.")

        if has_physical_file:
            file_size_bytes = os.path.getsize(real_file_path)
            file_name = os.path.basename(real_file_path)
            clean_file_name = re.sub(r'^[a-f0-9]{32}_', '', file_name)
            df = cls.load_dataframe(real_file_path, max_rows=10000)
        else:
            file_size_bytes = int((social_ds_info or {}).get("FileSize") or 0)
            file_name = (social_ds_info or {}).get("DatasetName") or f"Dataset #{dataset_id}"
            clean_file_name = file_name
            df = cls._build_dataframe_from_social_db(int(dataset_id))

        total_rows = len(df)
        columns = list(df.columns)

        # Mẫu 3 dòng đầu dạng dict
        sample_rows = df.head(3).to_dict(orient='records') if total_rows > 0 else []
        safe_sample = []
        for r in sample_rows:
            safe_r = {}
            for k, v in r.items():
                if pd.isna(v):
                    safe_r[k] = None
                elif isinstance(v, (pd.Timestamp, pd.Timedelta)):
                    safe_r[k] = str(v)
                else:
                    safe_r[k] = v
            safe_sample.append(safe_r)

        # Nhận diện kiểu nghiệp vụ
        domain_type = "GeneralDataset"
        col_str = " ".join([str(c).lower() for c in columns])
        ds_name_low = f"{clean_file_name} {(social_ds_info or {}).get('DatasetName', '')}".lower()
        is_facebook_agent = ("live_facebook" in ds_name_low) or ("facebook" in ds_name_low)

        if dataset_id or any(w in col_str for w in ['sentiment', 'comment', 'comment_text', 'text', 'bình luận', 'nội dung', 'feedback']):
            domain_type = "SocialMediaDataset"
        elif any(w in col_str for w in ['học phí', 'tuition', 'số tiền', 'biên lai', 'nợ phí']):
            domain_type = "TuitionPayment"
        elif any(w in col_str for w in ['xét tuyển', 'nguyện vọng', 'điểm chuẩn', 'admission', 'hồ sơ']):
            domain_type = "AdmissionsLead"
        elif any(w in col_str for w in ['điểm thi', 'grade', 'gpa', 'học kỳ', 'môn học', 'tín chỉ']):
            domain_type = "SemesterGrade"

        context: Dict[str, Any] = {
            "file_name": clean_file_name,
            "raw_file_name": file_name,
            "file_path": real_file_path if has_physical_file else None,
            "file_size": file_size_bytes,
            "total_rows": total_rows,
            "total_columns": len(columns),
            "columns": columns,
            "domain_type": domain_type,
            "is_facebook_agent_dataset": is_facebook_agent,
            "sample_rows": safe_sample,
            "job_id": job_id,
            "dataset_id": dataset_id,
        }

        # Nạp toàn bộ kết quả phân tích của Social / Facebook Agent từ CSDL (hoặc DataFrame)
        if dataset_id or (domain_type == "SocialMediaDataset" and 'Sentiment' in df.columns):
            social_metrics = cls._extract_social_metrics(df, dataset_id)
            context["social_metrics"] = social_metrics
            if social_metrics.get("is_facebook_agent"):
                context["is_facebook_agent_dataset"] = True
            sc = social_metrics.get("sentiment_counts") or {}
            if dataset_id and sc.get("total", 0) > 0:
                context["total_rows"] = int(sc["total"])

        return context

    @classmethod
    def _build_dataframe_from_social_db(cls, dataset_id: int) -> pd.DataFrame:
        """Tạo DataFrame từ dữ liệu bình luận/bài viết đã lưu trong SQL Server cho các Dataset không cần file vật lý."""
        rows = []
        try:
            posts = db.get_social_posts_by_dataset(dataset_id, limit=500, offset=0) or []
            cmts_map = db.get_social_comments_by_dataset(dataset_id) or {}
            for p in posts:
                cmts = cmts_map.get(p["PostID"], [])
                for c in cmts:
                    rows.append({
                        "author_name": c.get("AuthorName") or "Người dùng",
                        "comment_text": c.get("CommentText") or "",
                        "Sentiment": c.get("Sentiment") or "Pending",
                        "TopicCategory": c.get("TopicCategory") or "Khác",
                        "CommentDate": str(c.get("CommentDate") or ""),
                    })
            if not rows:
                for p in posts:
                    rows.append({
                        "author_name": p.get("AuthorName") or "Fanpage",
                        "content": p.get("Content") or "",
                        "Sentiment": p.get("OverallSentiment") or "Pending",
                        "TopicCategory": p.get("PrimaryTopic") or "Khác",
                        "PostedDate": str(p.get("PostedDate") or ""),
                    })
        except Exception:
            pass
        return pd.DataFrame(rows)

    @classmethod
    def _extract_social_metrics(cls, df: pd.DataFrame, dataset_id: Optional[int]) -> Dict[str, Any]:
        """Trích xuất đầy đủ kết quả phân tích cảm xúc, 6 chủ đề, 3 cấp rủi ro, khuyến nghị XAI và hành động Facebook Agent."""
        metrics: Dict[str, Any] = {}
        allowed_sentiments = {"Positive", "Negative", "Neutral"}

        # 1. Ưu tiên đọc dữ liệu đã được AI Agent phân tích thực tế trong SQL Server khi có dataset_id
        if dataset_id:
            try:
                from services.facebook_page_agent import FacebookPageAgent

                posts = db.get_social_posts_by_dataset(int(dataset_id), limit=500, offset=0) or []
                cmts_map = db.get_social_comments_by_dataset(int(dataset_id)) or {}
                post_context_map = {p["PostID"]: (p.get("Content") or "")[:180] for p in posts}
                is_fb = any("facebook.com" in str(p.get("Url") or "").lower() for p in posts)
                if is_fb:
                    metrics["is_facebook_agent"] = True

                analyzed_comments = []
                comment_ids_set = set()
                ext_comment_ids_set = set()
                for p in posts:
                    pid = p["PostID"]
                    for c in cmts_map.get(pid, []):
                        cid = c.get("CommentID")
                        if cid is not None:
                            comment_ids_set.add(int(cid))
                        ext_cid = str(c.get("ExternalCommentID") or "").strip()
                        if ext_cid:
                            ext_comment_ids_set.add(ext_cid)
                        sent = c.get("Sentiment")
                        if sent in allowed_sentiments:
                            topic = c.get("TopicCategory") or "Khác"
                            text = (c.get("CommentText") or "").strip()
                            tier = FacebookPageAgent.classify_comment_risk_tier(text, sentiment=sent, topic=topic)
                            analyzed_comments.append({
                                "comment_id": cid,
                                "external_comment_id": ext_cid,
                                "author": c.get("AuthorName") or "Người dùng",
                                "text": text[:240],
                                "sentiment": sent,
                                "topic": topic,
                                "risk_level": tier["level"],
                                "risk_label": tier.get("code") or tier.get("level") or "Cấp 1 - Xanh",
                                "post_context": post_context_map.get(pid, ""),
                            })

                # Nếu có bình luận thật -> thống kê 100% trên bình luận (đồng bộ với DecisionSupportAgent)
                if analyzed_comments:
                    pos = sum(1 for x in analyzed_comments if x["sentiment"] == "Positive")
                    neg = sum(1 for x in analyzed_comments if x["sentiment"] == "Negative")
                    neu = sum(1 for x in analyzed_comments if x["sentiment"] == "Neutral")
                    total = len(analyzed_comments)
                    metrics["sentiment_counts"] = {
                        "positive": pos,
                        "negative": neg,
                        "neutral": neu,
                        "total": total,
                        "positive_percent": round(pos / total * 100, 1) if total else 0.0,
                        "negative_percent": round(neg / total * 100, 1) if total else 0.0,
                        "neutral_percent": round(neu / total * 100, 1) if total else 0.0,
                    }

                    topic_map: Dict[str, Dict[str, int]] = {}
                    for item in analyzed_comments:
                        t = item["topic"]
                        if t not in topic_map:
                            topic_map[t] = {"total": 0, "positive": 0, "negative": 0, "neutral": 0}
                        topic_map[t]["total"] += 1
                        topic_map[t][item["sentiment"].lower()] += 1
                    metrics["topic_counts"] = topic_map

                    l1_cnt = sum(1 for x in analyzed_comments if x["risk_level"] == "LEVEL_1_GREEN")
                    l2_cnt = sum(1 for x in analyzed_comments if x["risk_level"] == "LEVEL_2_YELLOW")
                    l3_cnt = sum(1 for x in analyzed_comments if x["risk_level"] == "LEVEL_3_RED")
                    neg_ratio = (neg / total) if total else 0.0
                    if l3_cnt > 0 or (neg_ratio >= 0.38 and neg >= 10):
                        overall_crisis = "Cấp 3 - Đỏ (Báo động Khủng hoảng)"
                    elif l2_cnt > 0 or (neg_ratio >= 0.18 and neg >= 1):
                        overall_crisis = "Cấp 2 - Vàng (Cảnh báo rủi ro vận hành)"
                    else:
                        overall_crisis = "Cấp 1 - Xanh (An toàn)"

                    metrics["risk_tiers"] = {
                        "level1_green": l1_cnt,
                        "level2_yellow": l2_cnt,
                        "level3_red": l3_cnt,
                        "overall_crisis": overall_crisis,
                    }
                    metrics["analyzed_comments"] = analyzed_comments[:30]
                    metrics["total_posts_context"] = len(posts)
                elif posts:
                    # Bộ dữ liệu chỉ gồm bài viết (không có bình luận)
                    analyzed_posts = [p for p in posts if p.get("OverallSentiment") in allowed_sentiments]
                    if analyzed_posts:
                        pos = sum(1 for p in analyzed_posts if p.get("OverallSentiment") == "Positive")
                        neg = sum(1 for p in analyzed_posts if p.get("OverallSentiment") == "Negative")
                        neu = sum(1 for p in analyzed_posts if p.get("OverallSentiment") == "Neutral")
                        total = len(analyzed_posts)
                        metrics["sentiment_counts"] = {
                            "positive": pos,
                            "negative": neg,
                            "neutral": neu,
                            "total": total,
                            "positive_percent": round(pos / total * 100, 1) if total else 0.0,
                            "negative_percent": round(neg / total * 100, 1) if total else 0.0,
                            "neutral_percent": round(neu / total * 100, 1) if total else 0.0,
                        }

                # Khuyến nghị XAI & Phòng ban phụ trách
                recs = db.get_social_recommendations(int(dataset_id)) or []
                if recs:
                    metrics["total_decisions"] = len(recs)
                    metrics["decision_titles"] = [r.get("Title") for r in recs if r.get("Title")]
                    metrics["target_departments"] = list(dict.fromkeys(
                        r.get("TargetDepartment") for r in recs if r.get("TargetDepartment")
                    ))
                    metrics["decisions_detail"] = [
                        {
                            "title": r.get("Title") or "",
                            "priority": r.get("Priority") or "Medium",
                            "department": r.get("TargetDepartment") or "",
                            "status": r.get("Status") or "Proposed",
                        }
                        for r in recs[:10]
                    ]

                # Lịch sử hành động trả lời / kiểm duyệt của Facebook Agent gắn với dataset này
                if comment_ids_set or ext_comment_ids_set:
                    try:
                        publishes = db.list_social_reply_publishes(limit=50) or []
                        matched_actions = []
                        for pub in publishes:
                            p_cid = pub.get("CommentID")
                            p_ext = str(pub.get("ExternalCommentID") or "").strip()
                            if (p_cid is not None and int(p_cid) in comment_ids_set) or (p_ext and p_ext in ext_comment_ids_set):
                                matched_actions.append({
                                    "platform": pub.get("Platform") or "Facebook",
                                    "status": pub.get("Status") or "",
                                    "target_author": pub.get("TargetAuthor") or "",
                                    "reply_text": (pub.get("ReplyText") or "")[:180],
                                    "crisis_level": pub.get("CrisisLevel") or "",
                                })
                        if matched_actions:
                            metrics["agent_actions"] = matched_actions[:15]
                    except Exception:
                        pass
            except Exception as exc:
                print(f"[FileChatAgent] Cảnh báo khi nạp social metrics từ DB (Dataset #{dataset_id}): {exc}")

        # 2. Fallback: Thống kê từ DataFrame nếu chưa có sentiment_counts từ DB (file CSV upload chưa qua DB)
        if "sentiment_counts" not in metrics and df is not None and not df.empty and 'Sentiment' in df.columns:
            s_counts = df['Sentiment'].value_counts().to_dict()
            pos = s_counts.get('Positive', 0) + s_counts.get(1, 0) + s_counts.get('1', 0)
            neg = s_counts.get('Negative', 0) + s_counts.get(2, 0) + s_counts.get('2', 0)
            neu = s_counts.get('Neutral', 0) + s_counts.get(0, 0) + s_counts.get('0', 0)
            total = len(df)
            metrics["sentiment_counts"] = {
                "positive": int(pos),
                "negative": int(neg),
                "neutral": int(neu),
                "total": int(total),
                "negative_percent": round((neg / total * 100) if total else 0, 1),
                "positive_percent": round((pos / total * 100) if total else 0, 1),
                "neutral_percent": round((neu / total * 100) if total else 0, 1),
            }

        return metrics

    @classmethod
    def _is_quantitative_question(cls, question: str) -> bool:
        """Nhận diện câu hỏi đòi hỏi tính toán số lượng/thống kê chuẩn xác."""
        q = question.lower()
        quant_keywords = [
            'bao nhiêu', 'số lượng', 'tổng số', 'mấy dòng', 'chiếm bao nhiêu', 'tỷ lệ',
            'cao nhất', 'thấp nhất', 'trung bình', 'lớn nhất', 'nhỏ nhất', 'đếm',
            'top 5', 'top 10', 'top 3', 'liệt kê 5', 'tổng cộng', 'trung bình cộng',
            'bao nhiêu phần trăm', '%', 'max', 'min', 'count', 'sum', 'average'
        ]
        return any(k in q for k in quant_keywords)

    @classmethod
    def generate_quick_suggestions(cls, context: Dict[str, Any]) -> List[str]:
        """Tự động gợi ý 3-4 câu hỏi thông minh phù hợp với tệp tin hoặc phiên Facebook Fanpage."""
        dtype = context.get("domain_type", "GeneralDataset")
        fname = context.get("file_name", "tệp tin")

        if context.get("is_facebook_agent_dataset"):
            return [
                "📘 Tóm tắt kết quả phân tích Facebook Fanpage mới nhất (cảm xúc, chủ đề & 3 cấp rủi ro)?",
                "⚠️ Những bình luận tiêu cực nào trên Fanpage cần phòng ban xử lý ưu tiên ngay?",
                "🤖 Facebook Agent đã phân tầng 3 cấp và thực hiện phản hồi/kiểm duyệt ra sao?",
                "🎯 Doanh nghiệp nên triển khai giải pháp nào dựa trên phân tích của Agent?"
            ]
        if dtype == "SocialMediaDataset":
            return [
                "📊 Tóm tắt cơ cấu cảm xúc (Tích cực / Tiêu cực / Trung tính) trong file?",
                "⚠️ Vấn đề nào đang khiến người học bức xúc nhiều nhất?",
                "🏛️ Phòng ban nào nhận nhiều phản ánh tiêu cực nhất và lý do?",
                "🎯 Nhà trường nên thực hiện ngay 3 giải pháp ưu tiên nào?"
            ]
        elif dtype == "TuitionPayment":
            return [
                "💰 Tổng số tiền học phí đã thu và số tiền còn nợ trong file?",
                "📋 Liệt kê 5 sinh viên có số tiền nợ học phí cao nhất?",
                "🏦 Kênh thanh toán nào (Chuyển khoản, Thẻ, Tiền mặt) được dùng nhiều nhất?",
                "⚠️ Có bao nhiêu trường hợp thanh toán trễ hạn quy định?"
            ]
        elif dtype == "AdmissionsLead":
            return [
                "🎓 Ngành học nào có số lượng thí sinh đăng ký xét tuyển cao nhất?",
                "📈 Điểm xét tuyển trung bình và điểm cao nhất theo từng ngành?",
                "📍 Thí sinh đăng ký nhiều nhất đến từ những tỉnh thành hoặc trường THPT nào?",
                "💡 Tỷ lệ thí sinh chọn phương thức xét học bạ so với thi tốt nghiệp?"
            ]
        elif dtype == "SemesterGrade":
            return [
                "📚 Môn học nào có tỷ lệ sinh viên trượt môn hoặc điểm thấp nhiều nhất?",
                "🏆 Điểm GPA trung bình của sinh viên trong học kỳ là bao nhiêu?",
                "🎖️ Liệt kê top 5 sinh viên có thành tích học tập xuất sắc nhất?",
                "📊 Phổ điểm phân bố như thế nào (A, B, C, D, F)?"
            ]
        else:
            return [
                f"📋 Tóm tắt cấu trúc và các trường thông tin chính của {fname}?",
                "🔍 Cho tôi biết 3 phát hiện nổi bật nhất từ dữ liệu này?",
                "📊 Có bao nhiêu dòng hợp lệ và cột nào có giá trị trống?",
                "💡 Dữ liệu này phù hợp cho việc phân tích nghiệp vụ gì?"
            ]

    @staticmethod
    def _build_deterministic_fallback_answer(context: Dict[str, Any], error_msg: str = "") -> str:
        """Tạo câu trả lời có cấu trúc từ số liệu thực đã phân tích của Agent khi tạm thời không gọi được Cloud LLM."""
        sm_root = context.get("social_metrics") or {}
        sc = sm_root.get("sentiment_counts")
        rt = sm_root.get("risk_tiers")
        comments = sm_root.get("analyzed_comments") or []
        decisions = sm_root.get("decisions_detail") or []

        if sc:
            lines = [
                f"## 📊 Báo cáo nhanh từ AI Agent ({context.get('file_name', 'Dữ liệu MXH')})",
                f"- **Tổng số bình luận phân tích:** **{sc['total']}**",
                f"- **Tích cực:** **{sc['positive']}** ({sc['positive_percent']}%) • **Tiêu cực:** **{sc['negative']}** ({sc['negative_percent']}%) • **Trung tính:** **{sc['neutral']}** ({sc.get('neutral_percent', 0)}%)",
            ]
            if rt:
                lines.append(
                    f"- **Phân tầng 3 cấp rủi ro:** 🟢 Cấp 1 Xanh: **{rt['level1_green']}** | 🟡 Cấp 2 Vàng: **{rt['level2_yellow']}** | 🔴 Cấp 3 Đỏ: **{rt['level3_red']}** → Mức chung: **{rt['overall_crisis']}**"
                )
            if comments:
                lines.append("\n### 💬 Các bình luận nổi bật đã được Agent phân loại:")
                for c in comments[:8]:
                    lines.append(f"- **{c['author']}** (*{c['sentiment']} • {c['topic']} • {c['risk_label']}*): \"{c['text']}\"")
            if decisions:
                lines.append("\n### 🎯 Đề xuất điều phối phòng ban:")
                for d in decisions[:5]:
                    lines.append(f"- **{d['title']}** — Phụ trách: **{d['department']}** (Ưu tiên: {d['priority']}, Trạng thái: {d['status']})")
            return "\n".join(lines)

        return (
            f"## ⚠️ Tạm thời không thể kết nối tới mô hình AI\n\n"
            f"Chi tiết: {error_msg}\n\n"
            f"Tuy nhiên, tệp `{context['file_name']}` chứa **{context['total_rows']} dòng** "
            f"với các cột: {', '.join(context['columns'])}."
        )

    @classmethod
    def ask_file(
        cls,
        question: str,
        file_path: Optional[str] = None,
        job_id: Optional[int] = None,
        dataset_id: Optional[int] = None,
        history: Optional[List[Dict[str, str]]] = None,
        user_id: Optional[int] = None
    ) -> Dict[str, Any]:
        """
        Xử lý câu hỏi của người dùng đối với tệp tin hoặc phiên phân tích Facebook Agent:
        - Nạp ngữ cảnh toàn diện (file + dữ liệu phân tích từ SQL Server)
        - Suy luận và trích dẫn bằng chứng thật (Zero-Hallucination)
        """
        if not question or not str(question).strip():
            raise ValueError("Vui lòng nhập câu hỏi.")

        clean_question = str(question).strip()
        context = cls.get_file_context(file_path=file_path, job_id=job_id, dataset_id=dataset_id)

        if context.get("file_path"):
            df = cls.load_dataframe(context["file_path"], max_rows=10000)
        elif context.get("dataset_id"):
            df = cls._build_dataframe_from_social_db(int(context["dataset_id"]))
        else:
            df = pd.DataFrame()

        execution_type = "facebook_agent_grounded" if context.get("is_facebook_agent_dataset") else "qualitative_reasoning"
        citations: List[Dict[str, str]] = []

        # 1. Trích xuất sẵn các bằng chứng tiêu biểu từ kết quả Agent (ưu tiên DB) hoặc DataFrame
        sm_root = context.get("social_metrics") or {}
        analyzed_comments = sm_root.get("analyzed_comments") or []

        text_col = None
        for col in df.columns:
            if str(col).lower() in ('text', 'comment', 'comment_text', 'content', 'nội dung', 'bình luận', 'ý kiến'):
                text_col = col
                break

        sample_evidence = []
        if analyzed_comments:
            sample_evidence = [c["text"] for c in analyzed_comments[:10] if c.get("text")]
        elif text_col and len(df) > 0:
            sample_series = df[text_col].dropna().head(10)
            sample_evidence = [str(t).strip()[:180] for t in sample_series if str(t).strip()]

        # 2. Xây dựng System Prompt với Grounding tuyệt đối vào tệp tin & kết quả Facebook Agent
        rotator = get_key_rotator()
        source_title = (
            f"Phiên phân tích Facebook Fanpage Chính Chủ (Dataset #{context['dataset_id']})"
            if context.get("is_facebook_agent_dataset") and context.get("dataset_id")
            else f"`{context['file_name']}`"
        )

        system_instruction = f"""Bạn là Chatbot tư vấn — Trợ lý Phân tích Dữ liệu & Điều hành AI Agent cho Doanh nghiệp Giáo dục.
Người dùng đang hỏi về: {source_title}.

[THÔNG TIN NGỮ CẢNH DỮ LIỆU]:
- Nguồn dữ liệu: {context['file_name']}
- Tổng số bản ghi/bình luận: {context['total_rows']}
- Phân loại nghiệp vụ: {context['domain_type']}
"""

        # Bổ sung đầy đủ kết quả phân tích của AI Agent / Facebook Agent từ SQL Server
        if "sentiment_counts" in sm_root:
            sm = sm_root["sentiment_counts"]
            system_instruction += f"""
[KẾT QUẢ PHÂN TÍCH CẢM XÚC CỦA AI AGENT (CHUẨN XÁC TỪ CSDL)]:
- Tích cực (Positive): {sm['positive']} ({sm['positive_percent']}%)
- Tiêu cực (Negative): {sm['negative']} ({sm['negative_percent']}%)
- Trung tính (Neutral): {sm['neutral']} ({sm.get('neutral_percent', 0)}%)
- Tổng số bình luận đã phân tích: {sm['total']}
"""

        if "topic_counts" in sm_root:
            topic_lines = [
                f"- {t_name}: {vals['total']} bình luận (Tích cực: {vals['positive']}, Tiêu cực: {vals['negative']}, Trung tính: {vals['neutral']})"
                for t_name, vals in sm_root["topic_counts"].items()
            ]
            system_instruction += "\n[PHÂN BỐ THEO 6 CHỦ ĐỀ GIÁO DỤC]:\n" + "\n".join(topic_lines) + "\n"

        if "risk_tiers" in sm_root:
            rt = sm_root["risk_tiers"]
            system_instruction += f"""
[PHÂN TẦNG TỰ CHỦ 3 CẤP RỦI RO CỦA FACEBOOK AGENT]:
- Cấp 1 - Xanh (Thường nhật / Khen ngợi): {rt['level1_green']} bình luận
- Cấp 2 - Vàng (Sự cố vận hành - cần Duyệt 4 mắt & Phòng ban xử lý): {rt['level2_yellow']} bình luận
- Cấp 3 - Đỏ (Khủng hoảng / Pháp lý / Độc hại - Khóa Auto-Reply & Lá chắn ẩn bình luận): {rt['level3_red']} bình luận
- Mức cảnh báo tổng thể hiện tại: {rt['overall_crisis']}
"""

        if analyzed_comments:
            cmt_lines = [
                f"- [{c['risk_label']} | {c['sentiment']} | {c['topic']}] {c['author']}: \"{c['text']}\""
                for c in analyzed_comments[:25]
            ]
            system_instruction += "\n[DANH SÁCH BÌNH LUẬN THỰC TẾ ĐÃ ĐƯỢC AGENT PHÂN LOẠI]:\n" + "\n".join(cmt_lines) + "\n"
        elif sample_evidence:
            ev_list = "\n".join([f"- \"{e}\"" for e in sample_evidence[:6]])
            system_instruction += f"\n[TRÍCH DẪN MỘT SỐ DÒNG BÌNH LUẬN THỰC TẾ TRONG FILE]:\n{ev_list}\n"

        if "decisions_detail" in sm_root:
            dec_lines = [
                f"- {d['title']} | Phòng ban: {d['department']} | Ưu tiên: {d['priority']} | Trạng thái: {d['status']}"
                for d in sm_root["decisions_detail"]
            ]
            system_instruction += "\n[KHUYẾN NGHỊ & ĐIỀU PHỐI PHÒNG BAN TỪ DECISION SUPPORT AGENT]:\n" + "\n".join(dec_lines) + "\n"
        elif "target_departments" in sm_root:
            depts = ", ".join(sm_root["target_departments"])
            system_instruction += f"- Các phòng ban liên quan trong đề xuất: {depts}\n"

        if "agent_actions" in sm_root:
            act_lines = [
                f"- [{a['platform']} | {a['status']}] Phản hồi tới {a['target_author']}: \"{a['reply_text']}\""
                for a in sm_root["agent_actions"]
            ]
            system_instruction += "\n[HÀNH ĐỘNG TRẢ LỜI / KIỂM DUYỆT FACEBOOK AGENT ĐÃ GHI NHẬN]:\n" + "\n".join(act_lines) + "\n"

        system_instruction += """
[QUY TẮC PHẢN HỒI BẮT BUỘC]:
1. CHỈ sử dụng dữ liệu thực tế có trong ngữ cảnh & kết quả phân tích của AI Agent ở trên.
2. TUYỆT ĐỐI KHÔNG BỊA ĐẶT (Zero Hallucination). Nếu câu hỏi hỏi thông tin không có trong dữ liệu, hãy nói rõ.
3. Trả lời bằng tiếng Việt chuyên nghiệp, sử dụng định dạng Markdown (tiêu đề ##, gạch đầu dòng, **in đậm** số liệu).
4. Khi giải thích nguyên nhân hoặc báo cáo cho doanh nghiệp, trích dẫn trực tiếp đúng nội dung bình luận thật của người học.
5. Luôn đưa ra khuyến nghị hành động thiết thực cho từng phòng ban phụ trách ở cuối câu trả lời nếu có bình luận tiêu cực/rủi ro.
"""

        # Xây dựng Prompt đầy đủ kèm Lịch sử hội thoại
        history_text = ""
        if history and isinstance(history, list):
            history_text = "\n[LỊCH SỬ HỘI THOẠI TRƯỚC ĐÓ]:\n"
            for h in history[-4:]:
                role = "Người dùng" if h.get("role") == "user" else "Trợ lý AI"
                history_text += f"{role}: {h.get('content', '')}\n"

        full_prompt = f"{system_instruction}\n{history_text}\nCâu hỏi của người dùng: {clean_question}\n\nTrả lời chi tiết:"

        # Gọi mô hình qua Key Rotator (có Fallback thông minh dựa trên kết quả phân tích thực của Agent)
        try:
            resp = rotator.generate(full_prompt)
            answer_text = resp.text if hasattr(resp, 'text') else str(resp)
        except Exception as e:
            answer_text = cls._build_deterministic_fallback_answer(context, str(e))

        # Trích xuất citations hiển thị ở UI
        for s in sample_evidence[:3]:
            citations.append({"snippet": s, "source": context["file_name"]})

        suggestions = cls.generate_quick_suggestions(context)

        return {
            "status": "success",
            "answer": answer_text,
            "citations": citations,
            "execution_type": execution_type,
            "file_info": {
                "file_name": context["file_name"],
                "total_rows": context["total_rows"],
                "total_columns": context["total_columns"],
                "domain_type": context["domain_type"],
                "is_facebook_agent_dataset": context.get("is_facebook_agent_dataset", False),
                "columns": context["columns"]
            },
            "suggested_questions": suggestions
        }
