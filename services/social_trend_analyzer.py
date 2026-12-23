import json
from datetime import datetime
import database as db

ALLOWED_TOPICS = [
    'Tuyển sinh',
    'Học phí và học bổng',
    'Chất lượng đào tạo',
    'Cơ sở vật chất',
    'Trải nghiệm sinh viên',
    'Khác'
]

ALLOWED_SENTIMENTS = {'Positive', 'Negative', 'Neutral'}


class SocialTrendAnalyzer:
    """
    Service phân tích xu hướng thảo luận, biến động thời gian
    và phát hiện tín hiệu rủi ro truyền thông cho doanh nghiệp giáo dục.
    """

    @staticmethod
    def analyze_trends(dataset_id, user_id, time_granularity='Day'):
        """
        Phân tích xu hướng toàn diện cho một Dataset:
        1. Kiểm tra quyền sở hữu Dataset
        2. Kiểm tra trạng thái Dataset (chỉ phân tích khi AnalysisStatus là 'Analyzed' hoặc 'Partial')
        3. Phân tích biến động theo thời gian (ngày/tuần)
        4. Phân tích các chủ đề nổi bật
        5. Phát hiện tín hiệu rủi ro theo quy tắc thống kê
        6. Lưu kết quả vào SocialTrendResults trong Database
        """
        # 1. Kiểm tra quyền sở hữu Dataset
        dataset = db.get_social_dataset_by_id(dataset_id, user_id)
        if not dataset:
            raise PermissionError("Bạn không có quyền truy cập hoặc bộ dữ liệu không tồn tại.")

        status = dataset.get("AnalysisStatus")
        if status not in ["Analyzed", "Partial"]:
            raise ValueError("Bộ dữ liệu chưa hoàn tất phân tích AI cảm xúc và chủ đề. Vui lòng phân tích AI trước.")

        # 2. Đọc bài viết và bình luận đã phân tích hợp lệ từ DB
        posts = db.get_social_posts_by_dataset(dataset_id, limit=5000, offset=0)

        valid_analyzed_items = []
        for p in posts:
            p_sent = p.get("OverallSentiment")
            if p_sent in ALLOWED_SENTIMENTS:
                valid_analyzed_items.append({
                    "type": "post",
                    "id": p["PostID"],
                    "content": p.get("Content", ""),
                    "sentiment": p_sent,
                    "topic": p.get("PrimaryTopic") or "Khác",
                    "date": p.get("PostedDate"),
                    "engagement": (p.get("LikeCount") or 0) + (p.get("CommentCount") or 0) + (p.get("ShareCount") or 0)
                })

            cmts = db.get_social_comments_by_post(p["PostID"])
            for c in cmts:
                c_sent = c.get("Sentiment")
                if c_sent in ALLOWED_SENTIMENTS:
                    valid_analyzed_items.append({
                        "type": "comment",
                        "id": c["CommentID"],
                        "content": c.get("CommentText", ""),
                        "sentiment": c_sent,
                        "topic": c.get("TopicCategory") or "Khác",
                        "date": c.get("CommentDate"),
                        "engagement": c.get("LikeCount") or 0
                    })

        total_valid_items = len(valid_analyzed_items)
        if total_valid_items == 0:
            res = {
                "has_data": False,
                "message": "Không có bài viết hoặc bình luận nào được phân tích cảm xúc thành công.",
                "time_stats": {"has_time_data": False, "series": []},
                "top_topics": [],
                "risk_signals": []
            }
            db.save_social_trend_results(dataset_id, time_granularity, json.dumps(res["time_stats"]), "[]", "[]")
            return res

        # 3. Phân tích xu hướng theo thời gian (Time Series)
        time_stats = SocialTrendAnalyzer._calc_time_series(valid_analyzed_items, time_granularity)

        # 4. Phân tích chủ đề nổi bật
        top_topics = SocialTrendAnalyzer._calc_hot_topics(valid_analyzed_items)

        # 5. Phát hiện dấu hiệu rủi ro
        risk_signals = SocialTrendAnalyzer._detect_risk_signals(valid_analyzed_items, top_topics)

        # 6. Lưu kết quả vào DB
        time_stats_json = json.dumps(time_stats, ensure_ascii=False)
        top_topics_json = json.dumps(top_topics, ensure_ascii=False)
        risk_signals_json = json.dumps(risk_signals, ensure_ascii=False)

        db.save_social_trend_results(dataset_id, time_granularity, time_stats_json, top_topics_json, risk_signals_json)

        return {
            "has_data": True,
            "dataset_id": dataset_id,
            "total_analyzed_items": total_valid_items,
            "time_granularity": time_granularity,
            "time_stats": time_stats,
            "top_topics": top_topics,
            "risk_signals": risk_signals
        }

    @staticmethod
    def _calc_time_series(items, granularity='Day'):
        """Tổ chức dữ liệu thống kê cảm xúc và chủ đề theo mốc thời gian"""
        timeline = {}
        items_with_date = 0

        for item in items:
            dt = item.get("date")
            if not dt or not isinstance(dt, datetime):
                continue

            items_with_date += 1
            if granularity == 'Week':
                # Format: YYYY-Www (Tuần)
                key = f"{dt.year}-W{dt.isocalendar()[1]:02d}"
            else:
                # Format: YYYY-MM-DD (Ngày)
                key = dt.strftime("%Y-%m-%d")

            if key not in timeline:
                timeline[key] = {
                    "period": key,
                    "post_count": 0,
                    "comment_count": 0,
                    "total_volume": 0,
                    "positive_count": 0,
                    "negative_count": 0,
                    "neutral_count": 0,
                    "topics": {t: 0 for t in ALLOWED_TOPICS}
                }

            t_obj = timeline[key]
            t_obj["total_volume"] += 1
            if item["type"] == "post":
                t_obj["post_count"] += 1
            else:
                t_obj["comment_count"] += 1

            s = item["sentiment"]
            if s == "Positive":
                t_obj["positive_count"] += 1
            elif s == "Negative":
                t_obj["negative_count"] += 1
            elif s == "Neutral":
                t_obj["neutral_count"] += 1

            topic = item["topic"]
            if topic in t_obj["topics"]:
                t_obj["topics"][topic] += 1
            else:
                t_obj["topics"]["Khác"] += 1

        if items_with_date == 0:
            return {
                "has_time_data": False,
                "message": "Bộ dữ liệu không chứa mốc thời gian (PostedDate/CommentDate) hợp lệ để vẽ biểu đồ xu hướng.",
                "series": []
            }

        sorted_series = []
        for key in sorted(timeline.keys()):
            entry = timeline[key]
            vol = entry["total_volume"]
            entry["negative_ratio"] = round(entry["negative_count"] / vol, 4) if vol > 0 else 0.0
            entry["positive_ratio"] = round(entry["positive_count"] / vol, 4) if vol > 0 else 0.0
            sorted_series.append(entry)

        # Tính toán hướng biến động giữa giai đoạn đầu và gần đây
        trend_direction = "Stable"
        if len(sorted_series) >= 2:
            first_neg_r = sorted_series[0]["negative_ratio"]
            last_neg_r = sorted_series[-1]["negative_ratio"]
            diff = last_neg_r - first_neg_r
            if diff > 0.05:
                trend_direction = "Increasing_Negative"
            elif diff < -0.05:
                trend_direction = "Decreasing_Negative"

        return {
            "has_time_data": True,
            "items_with_date_count": items_with_date,
            "trend_direction": trend_direction,
            "series": sorted_series
        }

    @staticmethod
    def _calc_hot_topics(items):
        """Xác định và xếp hạng các chủ đề nổi bật"""
        topic_map = {
            t: {
                "topic": t,
                "total_volume": 0,
                "post_count": 0,
                "comment_count": 0,
                "positive_count": 0,
                "negative_count": 0,
                "neutral_count": 0,
                "total_engagement": 0,
                "sample_contents": []
            }
            for t in ALLOWED_TOPICS
        }

        for item in items:
            t_name = item["topic"]
            if t_name not in topic_map:
                t_name = "Khác"

            target = topic_map[t_name]
            target["total_volume"] += 1
            if item["type"] == "post":
                target["post_count"] += 1
            else:
                target["comment_count"] += 1

            target["total_engagement"] += item.get("engagement", 0)

            s = item["sentiment"]
            if s == "Positive":
                target["positive_count"] += 1
            elif s == "Negative":
                target["negative_count"] += 1
            elif s == "Neutral":
                target["neutral_count"] += 1

            # Thu thập mẫu nội dung tiêu biểu (tối đa 3 mẫu mỗi chủ đề)
            if len(target["sample_contents"]) < 3 and item.get("content"):
                text_snippet = item["content"].strip()[:150]
                if text_snippet not in target["sample_contents"]:
                    target["sample_contents"].append(text_snippet)

        result_topics = []
        for t_name, data in topic_map.items():
            vol = data["total_volume"]
            if vol == 0:
                continue

            data["negative_ratio"] = round(data["negative_count"] / vol, 4) if vol > 0 else 0.0
            data["positive_ratio"] = round(data["positive_count"] / vol, 4) if vol > 0 else 0.0
            result_topics.append(data)

        # Sắp xếp theo lượng thảo luận giảm dần
        result_topics.sort(key=lambda x: x["total_volume"], reverse=True)
        return result_topics

    @staticmethod
    def _detect_risk_signals(items, top_topics):
        """
        Phát hiện tín hiệu rủi ro truyền thông dựa trên các quy tắc thống kê rõ ràng:
        - Tỷ lệ tiêu cực cao & quy mô mẫu (Sample Size)
        - Đánh giá mức độ tin cậy (Confidence: Low/Medium/High)
        - Mức độ tương tác cao trên phản hồi tiêu cực
        """
        total_items = len(items)
        risk_signals = []

        # 1. Đánh giá độ tin cậy chung dựa trên quy mô mẫu
        if total_items < 5:
            general_confidence = "Low"
            confidence_warning = "Dữ liệu mẫu quá nhỏ (dưới 5 nội dung), chỉ mang tính chất tham khảo."
        elif total_items < 20:
            general_confidence = "Medium"
            confidence_warning = "Dữ liệu mẫu ở mức vừa phải (5-19 nội dung)."
        else:
            general_confidence = "High"
            confidence_warning = "Dữ liệu mẫu đầy đủ (trên 20 nội dung)."

        # 2. Kiểm tra rủi ro theo từng chủ đề
        for t in top_topics:
            vol = t["total_volume"]
            neg_count = t["negative_count"]
            neg_ratio = t["negative_ratio"]
            eng = t["total_engagement"]

            if vol == 0 or neg_count == 0:
                continue

            # Quy tắc phân loại mức độ ưu tiên Priority (High / Medium / Low)
            # Mẫu dưới 5 nội dung (vol < 5 hoặc total_items < 5): Bắt buộc Confidence = Low, Priority tối đa Medium (không được High).
            if vol < 5 or total_items < 5:
                priority = "Low" if neg_count <= 1 else "Medium"
                item_confidence = "Low"
                item_note = "Dữ liệu mẫu quá nhỏ (dưới 5 nội dung), chỉ mang tính chất tham khảo."
            else:
                item_confidence = general_confidence
                item_note = confidence_warning if general_confidence == "Low" else ""
                if (neg_ratio >= 0.35 and neg_count >= 3) or (neg_count >= 10):
                    priority = "High"
                elif (neg_ratio >= 0.20 and neg_count >= 2) or (neg_count >= 4):
                    priority = "Medium"
                else:
                    priority = "Low"

            # Chỉ tạo tín hiệu rủi ro khi priority là Medium hoặc High
            if priority in ["Medium", "High"]:
                pct_str = f"{round(neg_ratio * 100, 1)}%"
                risk_signals.append({
                    "topic": t["topic"],
                    "priority": priority,
                    "confidence": item_confidence,
                    "evidence": f"Chủ đề '{t['topic']}' có {neg_count}/{vol} nội dung tiêu cực (Tỷ lệ: {pct_str}, Tương tác: {eng}).",
                    "total_volume": vol,
                    "negative_count": neg_count,
                    "negative_ratio": neg_ratio,
                    "sample_contents": t["sample_contents"][:2],
                    "note": item_note
                })

        # Sắp xếp tín hiệu rủi ro theo ưu tiên (High -> Medium -> Low)
        priority_order = {"High": 1, "Medium": 2, "Low": 3}
        risk_signals.sort(key=lambda x: priority_order.get(x["priority"], 99))

        return risk_signals
