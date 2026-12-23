"""
Repository Quản lý Dữ liệu Mạng xã hội & Hỗ trợ Ra quyết định (Social Repository)
Phục vụ phân quyền, truy vấn bài viết, bình luận, kết quả phân tích AI và khuyến nghị.
"""

import json
from typing import List, Dict, Any, Optional
from core.db_connection import get_connection

class SocialRepository:
    """Repository quản lý toàn bộ giao dịch CSDL liên quan đến Social Analytics & Recommendations."""

    @staticmethod
    def get_social_dataset_by_id(dataset_id: int, user_id: Optional[int] = None) -> Optional[Dict[str, Any]]:
        conn = get_connection()
        cursor = conn.cursor()
        query = "SELECT * FROM SocialDatasets WHERE DatasetID = ?"
        params = [dataset_id]
        if user_id is not None:
            query += " AND (UserID = ? OR UserID IS NULL)"
            params.append(user_id)
        cursor.execute(query, tuple(params))
        row = cursor.fetchone()
        if not row:
            conn.close()
            return None
        columns = [col[0] for col in cursor.description]
        conn.close()
        return dict(zip(columns, row))

    @staticmethod
    def get_social_datasets_by_user(user_id: Optional[int] = None) -> List[Dict[str, Any]]:
        conn = get_connection()
        cursor = conn.cursor()
        query = "SELECT * FROM SocialDatasets"
        params = []
        if user_id is not None:
            query += " WHERE (UserID = ? OR UserID IS NULL)"
            params.append(user_id)
        query += " ORDER BY DatasetID DESC"
        cursor.execute(query, tuple(params))
        columns = [col[0] for col in cursor.description]
        rows = cursor.fetchall()
        conn.close()
        return [dict(zip(columns, row)) for row in rows]

    @staticmethod
    def update_dataset_analysis_status(dataset_id: int, status: str) -> bool:
        conn = get_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("UPDATE SocialDatasets SET AnalysisStatus = ? WHERE DatasetID = ?", (status, dataset_id))
            conn.commit()
            return True
        except Exception:
            return False
        finally:
            conn.close()

    @staticmethod
    def get_social_posts_by_dataset(dataset_id: int, limit: int = 5000, offset: int = 0) -> List[Dict[str, Any]]:
        conn = get_connection()
        cursor = conn.cursor()
        query = """
            SELECT PostID, DatasetID, ExternalPostID, AuthorName, Content, PostedDate, Url,
                   LikeCount, CommentCount, ShareCount, OverallSentiment, PrimaryTopic
            FROM SocialPosts
            WHERE DatasetID = ?
            ORDER BY PostID ASC
            OFFSET ? ROWS FETCH NEXT ? ROWS ONLY
        """
        cursor.execute(query, (dataset_id, offset, limit))
        columns = [col[0] for col in cursor.description]
        rows = cursor.fetchall()
        conn.close()
        return [dict(zip(columns, row)) for row in rows]

    @staticmethod
    def get_social_comments_by_post(post_id: int) -> List[Dict[str, Any]]:
        conn = get_connection()
        cursor = conn.cursor()
        query = """
            SELECT CommentID, PostID, ExternalCommentID, AuthorName, CommentText,
                   CommentDate, LikeCount, Sentiment, SentimentScore, TopicCategory, Keywords
            FROM SocialComments
            WHERE PostID = ?
            ORDER BY CommentID ASC
        """
        cursor.execute(query, (post_id,))
        columns = [col[0] for col in cursor.description]
        rows = cursor.fetchall()
        conn.close()
        return [dict(zip(columns, row)) for row in rows]

    @staticmethod
    def get_social_recommendations(dataset_id: int) -> List[Dict[str, Any]]:
        conn = get_connection()
        cursor = conn.cursor()
        query = """
            SELECT RecommendationID, DatasetID, Title, Observation, Evidence, Priority, PossibleImpact,
                   RecommendedActions, TargetDepartment, Timeframe, Confidence, GeneratedAt, Status, ResolvedAt
            FROM SocialRecommendations
            WHERE DatasetID = ?
            ORDER BY RecommendationID ASC
        """
        cursor.execute(query, (dataset_id,))
        columns = [col[0] for col in cursor.description]
        rows = cursor.fetchall()
        conn.close()
        result = []
        for row in rows:
            item = dict(zip(columns, row))
            try:
                item["RecommendedActions"] = json.loads(item["RecommendedActions"])
            except Exception:
                pass
            result.append(item)
        return result

    @staticmethod
    def update_social_recommendation_status(recommendation_id: int, new_status: str, department: str = None) -> bool:
        conn = get_connection()
        cursor = conn.cursor()
        try:
            if department:
                query = """
                    UPDATE SocialRecommendations
                    SET Status = ?,
                        TargetDepartment = ?,
                        ResolvedAt = CASE WHEN ? = 'Resolved' THEN GETDATE() ELSE NULL END
                    WHERE RecommendationID = ?
                """
                cursor.execute(query, (new_status, department, new_status, recommendation_id))
            else:
                query = """
                    UPDATE SocialRecommendations
                    SET Status = ?,
                        ResolvedAt = CASE WHEN ? = 'Resolved' THEN GETDATE() ELSE NULL END
                    WHERE RecommendationID = ?
                """
                cursor.execute(query, (new_status, new_status, recommendation_id))
            conn.commit()
            return True
        except Exception:
            return False
        finally:
            conn.close()

