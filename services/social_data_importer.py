import os
import json
import re
from datetime import datetime
import pandas as pd
import database as db

# ── BẢNG ÁNH XẠ CỘT TƯƠNG ĐƯƠNG (COLUMN ALIASES) ───────────────────────────
POST_CONTENT_ALIASES = {
    "content", "post_content", "body", "message", "post", "nội dung", "noi dung",
    "nội dung bài viết", "noi dung bai viet", "baiviet", "text", "status_message",
    "post_text", "details", "noi_dung_bai_viet", "noidungbaiviet", "post_body"
}

POST_ID_ALIASES = {
    "external_post_id", "post_id", "id", "id_post", "mã bài viết", "ma_bai_viet",
    "post id", "postid", "mã_bài_viết", "mabaiviet"
}

POST_AUTHOR_ALIASES = {
    "author", "author_name", "user", "user_name", "người đăng", "nguoi dang",
    "tác giả", "tac gia", "creator", "post_author", "sender", "nguoidang", "tacgia"
}

POST_DATE_ALIASES = {
    "posted_date", "created_at", "created_time", "date", "time", "ngay_dang",
    "ngày đăng", "timestamp", "post_date", "published_at", "ngaydang"
}

POST_URL_ALIASES = {
    "url", "link", "post_url", "permalink", "đường dẫn", "duong dan", "web_url", "duongdan"
}

POST_LIKE_ALIASES = {
    "like_count", "likes", "like", "lượt thích", "luot thich", "likes_count", "num_likes", "luotthich"
}

POST_COMMENT_COUNT_ALIASES = {
    "comment_count", "comments", "num_comments", "lượt bình luận", "luot binh luan",
    "comments_count", "luotbinhluan"
}

POST_SHARE_ALIASES = {
    "share_count", "shares", "num_shares", "lượt chia sẻ", "luot chia se", "shares_count", "luotchiase"
}

COMMENT_TEXT_ALIASES = {
    "comment", "comment_text", "comment_body", "nội dung bình luận", "noi dung binh luan",
    "binhluan", "comment_content", "reply", "comment_message", "c_content",
    "noidungbinhluan", "noi_dung_binh_luan", "noi dung cmt", "cmt",
    "text", "content", "message", "commentText", "commentTextContent",
    "review", "feedback", "opinion", "ykien", "y_kien", "nhanxet", "nhan_xet",
    "danhgia", "danh_gia", "cauhoi", "cau_hoi", "phanhoi", "phan_hoi",
    "sentence", "clean_text", "cleaned_text", "tweet", "title", "caption", "statement"
}

COMMENT_ID_ALIASES = {
    "external_comment_id", "comment_id", "id_comment", "mã bình luận", "ma_binh_luan",
    "comment id", "commentid", "mã_bình_luận", "mabinhluan", "cmt_id",
    "commentId", "id", "feedbackId"
}

COMMENT_AUTHOR_ALIASES = {
    "comment_author", "comment_user", "người bình luận", "nguoi binh luan", "commenter",
    "c_author", "nguoibinhluan", "cmt_author", "author", "authorName", "profileName", "user"
}

COMMENT_DATE_ALIASES = {
    "comment_date", "comment_created_at", "comment_time", "ngay_binh_luan", "ngày bình luận",
    "c_date", "ngaybinhluan", "cmt_date", "date", "time", "timestamp"
}

COMMENT_LIKE_ALIASES = {
    "comment_likes", "comment_like_count", "lượt thích bình luận", "luot thich binh luan",
    "c_likes", "luotthichbinhluan", "likesCount", "likes", "likeCount", "like_count"
}


def _clean_str(val):
    """Chuẩn hóa chuỗi, loại bỏ khoảng trắng thừa"""
    if val is None or isinstance(val, (list, dict, tuple, set)):
        return None
    if hasattr(val, 'size') and hasattr(val, 'shape'):
        return None
    try:
        if pd.isna(val):
            return None
    except Exception:
        pass
    s = str(val).strip()
    return s if s else None


def _clean_int(val, default=0):
    """Ép kiểu số nguyên an toàn"""
    if val is None:
        return default
    if isinstance(val, (list, tuple, dict, set)):
        return len(val)
    if hasattr(val, 'size') and hasattr(val, 'shape'):
        return default
    if isinstance(val, (int, float)):
        try:
            if pd.isna(val):
                return default
        except Exception:
            pass
        return int(val)
    try:
        s = str(val).replace(',', '').replace('.', '').strip()
        return int(float(s))
    except (ValueError, TypeError):
        return default


def _parse_datetime(val):
    """Chuẩn hóa thời gian an toàn"""
    if val is None or isinstance(val, (list, tuple, dict, set)):
        return None
    if hasattr(val, 'size') and hasattr(val, 'shape'):
        return None
    try:
        if pd.isna(val):
            return None
    except Exception:
        pass
    if isinstance(val, (datetime, pd.Timestamp)):
        return val.to_pydatetime() if hasattr(val, 'to_pydatetime') else val
    try:
        parsed = pd.to_datetime(val, errors='coerce')
        if pd.isna(parsed):
            return None
        return parsed.to_pydatetime()
    except Exception:
        return None


def _remove_accents(text):
    """Bỏ dấu tiếng Việt phục vụ so sánh tên cột linh hoạt"""
    if not isinstance(text, str):
        text = str(text)
    import unicodedata
    nfkd = unicodedata.normalize('NFD', text)
    return ''.join(c for c in nfkd if unicodedata.category(c) != 'Mn')


def _normalize_col_name(col):
    """Chuẩn hóa tên cột: bỏ dấu, chữ thường, chỉ giữ chữ cái và chữ số"""
    if not isinstance(col, str):
        col = str(col)
    no_acc = _remove_accents(col.strip().lower())
    return re.sub(r'[^a-z0-9]', '', no_acc)


def _match_column(col_names, alias_set):
    """Tìm tên cột thực tế khớp với tập alias"""
    alias_norms = {_normalize_col_name(a) for a in alias_set}
    for col in col_names:
        norm = _normalize_col_name(col)
        if norm in alias_norms:
            return col
    return None



def _parse_sentiment_label_and_score(val):
    """Chuẩn hóa giá trị sentiment từ file (hỗ trợ cả dạng số 0, 1, 2 và dạng text)"""
    if val is None or pd.isna(val):
        return None, 0.0
    s = str(val).strip().lower()
    # 1: Positive
    if s in ['1', 'pos', 'positive', 'tích cực', 'tich cuc']:
        return 'Positive', 0.8
    # 2: Negative
    elif s in ['2', '-1', 'neg', 'negative', 'tiêu cực', 'tieu cuc']:
        return 'Negative', -0.8
    # 0: Neutral
    elif s in ['0', 'neu', 'neutral', 'trung tính', 'trung tinh']:
        return 'Neutral', 0.0
    return None, 0.0

FAST_TOPIC_KEYWORDS = {
    'Tuyển sinh': ['tuyển sinh', 'tuyensinh', 'xét tuyển', 'xettuyen', 'điểm chuẩn', 'diemchuan', 'học bạ', 'hocba', 'nguyện vọng', 'thí sinh', 'thisinh', '2k6', '2k7', '2k8', 'hồ sơ', 'nhập học', 'tư vấn tuyển sinh', 'hotline tuyển sinh', 'chọn ngành'],
    'Học phí và học bổng': ['học phí', 'hocphi', 'tiền học', 'tienhoc', 'học bổng', 'hocbong', 'biên lai', 'nộp tiền', 'đóng tiền', 'gia hạn', 'hoàn phí', 'lệ phí', 'tiền bạc', 'phòng tài vụ', 'miễn giảm', 'đóng học', 'củ tiền'],
    'Chất lượng đào tạo': ['thầy', 'cô', 'giảng viên', 'môn học', 'học phần', 'tín chỉ', 'đăng ký môn', 'dkmh', 'lịch thi', 'thi cử', 'điểm', 'lab', 'tiếng anh', 'toeic', 'ielts', 'chương trình', 'bảo lưu', 'học lại', 'pass môn', 'rớt môn', 'nợ môn', 'giáo trình', 'ngành', 'bộ môn', 'slide', 'chấm điểm', 'học kỳ', 'lý thuyết', 'thực tập', 'đầu ra'],
    'Cơ sở vật chất': ['máy lạnh', 'điều hòa', 'wifi', 'mạng', 'phòng học', 'thang máy', 'bãi xe', 'gửi xe', 'mất xe', 'mất ô', 'vệ sinh', 'wc', 'bàn ghế', 'quạt', 'cơ sở vật chất', 'csvc', 'thư viện', 'phòng lab', 'khuôn viên', 'nhà vệ sinh'],
    'Trải nghiệm sinh viên': ['câu lạc bộ', 'clb', 'sự kiện', 'hoạt động', 'đêm hội', 'phong trào', 'văn nghệ', 'rèn luyện', 'drl', 'bạn bè', 'lớp', 'zalo', 'sinh viên', 'sv', 'k18', 'k19', 'k20', 'ở trọ', 'ký túc xá', 'ktx', 'đoàn hội', 'tân sinh viên', 'dvsv']
}

def _fast_detect_topic(text):
    if not text:
        return 'Khác'
    t_low = str(text).lower()
    scores = {}
    for top, kws in FAST_TOPIC_KEYWORDS.items():
        s = sum(1 for kw in kws if kw in t_low)
        if s > 0:
            scores[top] = s
    if scores:
        return max(scores, key=scores.get)
    return 'Khác'

class SocialDataImporter:
    """
    Service nhập dữ liệu bài viết & bình luận mạng xã hội
    từ file CSV, Excel (.xlsx), và JSON cho doanh nghiệp giáo dục.
    """

    @staticmethod
    def parse_file(file_path_or_stream, filename):
        """
        Đọc và chuyển đổi file (CSV, XLSX, JSON) thành cấu trúc trung gian dạng list posts/comments
        """
        ext = os.path.splitext(filename)[1].lower()
        if ext == '.json':
            return SocialDataImporter._parse_json(file_path_or_stream)
        elif ext in ['.xlsx', '.xls']:
            return SocialDataImporter._parse_excel(file_path_or_stream)
        elif ext == '.csv':
            return SocialDataImporter._parse_csv(file_path_or_stream)
        else:
            raise ValueError(f"Định dạng file '{ext}' không được hỗ trợ. Vui lòng chọn file CSV, XLSX hoặc JSON.")

    @staticmethod
    def _parse_json(file_input):
        """Xử lý đọc file JSON"""
        try:
            if isinstance(file_input, (str, bytes, os.PathLike)):
                with open(file_input, 'r', encoding='utf-8') as f:
                    data = json.load(f)
            else:
                content = file_input.read()
                if isinstance(content, bytes):
                    content = content.decode('utf-8')
                data = json.loads(content)
        except json.JSONDecodeError as e:
            raise ValueError(f"Cấu trúc file JSON không hợp lệ: {str(e)}")
        except Exception as e:
            raise ValueError(f"Không thể đọc file JSON: {str(e)}")

        if not data:
            raise ValueError("File JSON trống, không có dữ liệu.")

        posts = []
        comments = []

        # JSON dạng dict chứa "posts" hoặc "comments"
        if isinstance(data, dict):
            raw_posts = data.get("posts", data.get("bai_viet", []))
            raw_comments = data.get("comments", data.get("binh_luan", []))

            if isinstance(raw_posts, list):
                for p in raw_posts:
                    parsed_p, parsed_cmts = SocialDataImporter._extract_json_post(p)
                    if parsed_p:
                        posts.append(parsed_p)
                    comments.extend(parsed_cmts)

            if isinstance(raw_comments, list):
                for c in raw_comments:
                    parsed_c = SocialDataImporter._extract_json_comment(c)
                    if parsed_c:
                        comments.append(parsed_c)

            # Nếu dict không có root posts/comments nhưng là 1 object đơn lẻ bài viết
            if not posts and not comments:
                parsed_p, parsed_cmts = SocialDataImporter._extract_json_post(data)
                if parsed_p:
                    posts.append(parsed_p)
                comments.extend(parsed_cmts)

        # JSON dạng list các bài viết hoặc bình luận
        elif isinstance(data, list):
            for item in data:
                if not isinstance(item, dict):
                    continue
                parsed_p, parsed_cmts = SocialDataImporter._extract_json_post(item)
                if parsed_p:
                    posts.append(parsed_p)
                    comments.extend(parsed_cmts)
                else:
                    # Thử extract comment nếu không có post content
                    parsed_c = SocialDataImporter._extract_json_comment(item)
                    if parsed_c:
                        comments.append(parsed_c)

        return posts, comments

    @staticmethod
    def _extract_json_post(item):
        """Extract bài viết từ một JSON dict object"""
        if not isinstance(item, dict):
            return None, []

        keys = list(item.keys())
        content_key = _match_column(keys, POST_CONTENT_ALIASES)
        comment_text_key = _match_column(keys, COMMENT_TEXT_ALIASES)

        # Trích xuất bình luận lồng nhau trong bài viết (nếu có key comments / topComments / binh_luan / replies)
        raw_cmts = item.get("comments") if isinstance(item.get("comments"), list) else None
        if not raw_cmts:
            raw_cmts = item.get("topComments") if isinstance(item.get("topComments"), list) else None
        if not raw_cmts:
            raw_cmts = item.get("binh_luan") if isinstance(item.get("binh_luan"), list) else None
        if not raw_cmts:
            raw_cmts = item.get("replies") if isinstance(item.get("replies"), list) else []

        nested_comments = []
        if isinstance(raw_cmts, list):
            for c in raw_cmts:
                parsed_c = SocialDataImporter._extract_json_comment(c)
                if parsed_c:
                    nested_comments.append(parsed_c)

        post_id_key = _match_column(keys, POST_ID_ALIASES)
        author_key = _match_column(keys, POST_AUTHOR_ALIASES)
        date_key = _match_column(keys, POST_DATE_ALIASES)
        url_key = _match_column(keys, POST_URL_ALIASES)
        like_key = _match_column(keys, POST_LIKE_ALIASES)
        cmt_count_key = _match_column(keys, POST_COMMENT_COUNT_ALIASES)
        share_key = _match_column(keys, POST_SHARE_ALIASES)

        content = _clean_str(item.get(content_key)) if content_key else None

        if not content and not nested_comments and not comment_text_key:
            return None, []

        ext_post_id = _clean_str(item.get(post_id_key)) if post_id_key else None
        
        post_obj = None
        if content:
            post_obj = {
                "external_post_id": ext_post_id,
                "author_name": _clean_str(item.get(author_key)) if author_key else None,
                "content": content,
                "posted_date": _parse_datetime(item.get(date_key)) if date_key else None,
                "url": _clean_str(item.get(url_key)) if url_key else None,
                "like_count": _clean_int(item.get(like_key)) if like_key else 0,
                "comment_count": _clean_int(item.get(cmt_count_key)) if cmt_count_key else len(nested_comments),
                "share_count": _clean_int(item.get(share_key)) if share_key else 0
            }

        # Gán external_post_id và nội dung bài viết liên kết cho các bình luận lồng nhau
        for c in nested_comments:
            if ext_post_id and not c.get("external_post_id"):
                c["external_post_id"] = ext_post_id
            if content and not c.get("_associated_post_content"):
                c["_associated_post_content"] = content

        return post_obj, nested_comments

    @staticmethod
    def _extract_json_comment(item):
        """Extract bình luận từ một JSON dict object"""
        if not isinstance(item, dict):
            return None

        keys = list(item.keys())
        cmt_text_key = _match_column(keys, COMMENT_TEXT_ALIASES)
        cmt_text = _clean_str(item.get(cmt_text_key)) if cmt_text_key else None

        if not cmt_text:
            return None

        cmt_id_key = _match_column(keys, COMMENT_ID_ALIASES)
        author_key = _match_column(keys, COMMENT_AUTHOR_ALIASES) or _match_column(keys, POST_AUTHOR_ALIASES)
        date_key = _match_column(keys, COMMENT_DATE_ALIASES) or _match_column(keys, POST_DATE_ALIASES)
        like_key = _match_column(keys, COMMENT_LIKE_ALIASES) or _match_column(keys, POST_LIKE_ALIASES)
        post_id_key = _match_column(keys, POST_ID_ALIASES)

        # Xử lý author_name an toàn (hỗ trợ cả string lẫn dict từ Apify scraper)
        author_val = item.get(author_key) if author_key else None
        author_name = None
        if isinstance(author_val, dict):
            author_name = author_val.get("name") or author_val.get("short_name") or author_val.get("username")
        elif isinstance(author_val, str):
            author_name = _clean_str(author_val)
        if not author_name:
            author_name = _clean_str(item.get("profileName") or item.get("author_name"))

        # Xử lý like_count an toàn (hỗ trợ likesCount)
        like_val = item.get(like_key) if like_key else item.get("likesCount")

        return {
            "external_comment_id": _clean_str(item.get(cmt_id_key)) if cmt_id_key else None,
            "external_post_id": _clean_str(item.get(post_id_key)) if post_id_key else None,
            "author_name": author_name,
            "comment_text": cmt_text,
            "comment_date": _parse_datetime(item.get(date_key)) if date_key else None,
            "like_count": _clean_int(like_val) if like_val is not None else 0
        }

    @staticmethod
    def _parse_csv(file_input):
        """Đọc và trích xuất dữ liệu từ file CSV (hỗ trợ tự động nhận diện mã hóa)"""
        encodings = ['utf-8', 'utf-8-sig', 'latin1', 'cp1252', 'utf-16']
        df = None
        last_err = None

        for enc in encodings:
            try:
                if hasattr(file_input, 'seek'):
                    file_input.seek(0)
                df = pd.read_csv(file_input, encoding=enc, dtype=str)
                break
            except Exception as e:
                last_err = e

        if df is None:
            raise ValueError(f"Không thể đọc file CSV. Vui lòng kiểm tra lại mã hóa file (UTF-8). Chi tiết lỗi: {last_err}")

        return SocialDataImporter._process_dataframe(df)

    @staticmethod
    def _parse_excel(file_input):
        """Đọc và trích xuất dữ liệu từ file Excel (.xlsx, .xls)"""
        try:
            if hasattr(file_input, 'seek'):
                file_input.seek(0)
            excel_file = pd.ExcelFile(file_input)
        except Exception as e:
            raise ValueError(f"Không thể mở file Excel: {str(e)}")

        sheet_names = excel_file.sheet_names
        if not sheet_names:
            raise ValueError("File Excel không chứa bất kỳ sheet dữ liệu nào.")

        all_posts = []
        all_comments = []

        # Nếu có nhiều sheet, ưu tiên các sheet có tên chứa 'post', 'bài viết', 'comment', 'bình luận'
        for sheet in sheet_names:
            df = pd.read_excel(excel_file, sheet_name=sheet, dtype=str)
            posts, comments = SocialDataImporter._process_dataframe(df)
            all_posts.extend(posts)
            all_comments.extend(comments)

        return all_posts, all_comments

    @staticmethod
    def _process_dataframe(df):
        """Chuyển đổi DataFrame pandas thành danh sách bài viết & bình luận"""
        if df.empty:
            return [], []

        cols = list(df.columns)
        
        post_content_col = _match_column(cols, POST_CONTENT_ALIASES)
        post_id_col = _match_column(cols, POST_ID_ALIASES)
        post_author_col = _match_column(cols, POST_AUTHOR_ALIASES)
        post_date_col = _match_column(cols, POST_DATE_ALIASES)
        post_url_col = _match_column(cols, POST_URL_ALIASES)
        post_like_col = _match_column(cols, POST_LIKE_ALIASES)
        post_cmt_count_col = _match_column(cols, POST_COMMENT_COUNT_ALIASES)
        post_share_col = _match_column(cols, POST_SHARE_ALIASES)

        cmt_text_col = _match_column(cols, COMMENT_TEXT_ALIASES)
        cmt_id_col = _match_column(cols, COMMENT_ID_ALIASES)
        cmt_author_col = _match_column(cols, COMMENT_AUTHOR_ALIASES)
        cmt_date_col = _match_column(cols, COMMENT_DATE_ALIASES)
        cmt_like_col = _match_column(cols, COMMENT_LIKE_ALIASES)

        posts = []
        comments = []

        sentiment_col = _match_column(cols, {
            "sentiment", "camxuc", "cam_xuc", "polarity", "label", "nhan", "danh_gia", "danhgia",
            "rating", "score", "target", "class", "phan_loai", "phanloai", "sentiment_label", "sentiment_score"
        })
        topic_col = _match_column(cols, {
            "classification", "category", "topic", "chude", "chu_de", "phanloai", "phan_loai",
            "nhom", "linhvuc", "linh_vuc", "theme", "subject", "tag"
        })

        # Nhận diện tập dữ liệu thuần bình luận/khảo sát (khi cột Text trùng cột cmt hoặc không có PostID)
        is_comment_only = (post_content_col == cmt_text_col) or (cmt_text_col and not post_id_col and not post_url_col)

        for idx, row in df.iterrows():
            raw_text = _clean_str(row.get(cmt_text_col or post_content_col))
            if not raw_text:
                continue

            # Parse pre-labeled sentiment nếu có
            p_sent, p_score = None, 0.0
            if sentiment_col:
                p_sent, p_score = _parse_sentiment_label_and_score(row.get(sentiment_col))

            # Parse topic
            p_topic = _fast_detect_topic(raw_text)

            ext_post_id = _clean_str(row.get(post_id_col)) if post_id_col else None
            ext_cmt_id = _clean_str(row.get(cmt_id_col)) if cmt_id_col else f"ROW_{idx+1}"

            if is_comment_only:
                # File chỉ chứa danh sách bình luận/khảo sát: chuyển thành các Comment
                cmt_obj = {
                    "external_comment_id": ext_cmt_id,
                    "external_post_id": None,
                    "author_name": _clean_str(row.get(cmt_author_col)) if cmt_author_col else None,
                    "comment_text": raw_text,
                    "comment_date": _parse_datetime(row.get(cmt_date_col)) if cmt_date_col else None,
                    "like_count": _clean_int(row.get(cmt_like_col)) if cmt_like_col else 0,
                    "sentiment": p_sent,
                    "sentiment_score": p_score,
                    "topic": p_topic
                }
                comments.append(cmt_obj)
            else:
                content = _clean_str(row.get(post_content_col)) if post_content_col else None
                cmt_text = _clean_str(row.get(cmt_text_col)) if cmt_text_col else None

                if content:
                    post_obj = {
                        "external_post_id": ext_post_id,
                        "author_name": _clean_str(row.get(post_author_col)) if post_author_col else None,
                        "content": content,
                        "posted_date": _parse_datetime(row.get(post_date_col)) if post_date_col else None,
                        "url": _clean_str(row.get(post_url_col)) if post_url_col else None,
                        "like_count": _clean_int(row.get(post_like_col)) if post_like_col else 0,
                        "comment_count": _clean_int(row.get(post_cmt_count_col)) if post_cmt_count_col else 0,
                        "share_count": _clean_int(row.get(post_share_col)) if post_share_col else 0
                    }
                    posts.append(post_obj)

                if cmt_text:
                    cmt_obj = {
                        "external_comment_id": ext_cmt_id,
                        "external_post_id": ext_post_id,
                        "author_name": _clean_str(row.get(cmt_author_col)) if cmt_author_col else None,
                        "comment_text": cmt_text,
                        "comment_date": _parse_datetime(row.get(cmt_date_col)) if cmt_date_col else None,
                        "like_count": _clean_int(row.get(cmt_like_col)) if cmt_like_col else 0,
                        "sentiment": p_sent,
                        "sentiment_score": p_score,
                        "topic": p_topic,
                        "_associated_post_content": content if content else None
                    }
                    comments.append(cmt_obj)

        return posts, comments

    @staticmethod
    def import_social_data(user_id, dataset_name, file_input, filename, file_size=0):
        """
        Quy trình nhập dữ liệu mạng xã hội toàn diện & đảm bảo tính toàn vẹn Transaction:
        1. Đọc file (CSV, XLSX, JSON) & chuẩn hóa dữ liệu.
        2. Kiểm tra tính hợp lệ & dữ liệu rỗng.
        3. Khởi tạo transaction trong Database.
        4. Khử trùng lặp bài viết & bình luận.
        5. Lưu vào SocialDatasets, SocialPosts, SocialComments.
        6. Cập nhật thống kê TotalPosts, TotalComments và trạng thái 'Imported'.
        """
        if not dataset_name or not str(dataset_name).strip():
            dataset_name = f"Bộ dữ liệu {datetime.now().strftime('%Y-%m-%d %H:%M')}"
        else:
            dataset_name = str(dataset_name).strip()

        ext = os.path.splitext(filename)[1].lower()
        source_type = ext.replace('.', '').upper()
        if source_type not in ['CSV', 'XLSX', 'XLS', 'JSON']:
            source_type = 'OTHER'

        # 1. Parse dữ liệu đầu vào
        try:
            raw_posts, raw_comments = SocialDataImporter.parse_file(file_input, filename)
        except ValueError as ve:
            raise ve
        except Exception as e:
            raise ValueError(f"Không thể đọc file hoặc file bị lỗi cấu trúc: {str(e)}")

        # 2. Kiểm tra dữ liệu rỗng
        if not raw_posts and not raw_comments:
            raise ValueError("File tải lên không chứa nội dung bài viết hoặc bình luận hợp lệ.")

        # 3. Mở kết nối Database & Bắt đầu Transaction
        conn = None
        try:
            conn = db.get_connection()
            conn.autocommit = False  # Bật giao tác Transaction thủ công
            cursor = conn.cursor()

            # 3.1 Tạo bản ghi Dataset (AnalysisStatus = 'Importing')
            insert_dataset_sql = """
                INSERT INTO SocialDatasets (UserID, DatasetName, SourceType, FilePath, FileSize, AnalysisStatus, CreatedAt)
                OUTPUT INSERTED.DatasetID
                VALUES (?, ?, ?, ?, ?, N'Importing', GETDATE())
            """
            cursor.execute(insert_dataset_sql, (user_id, dataset_name, source_type, filename, file_size))
            row = cursor.fetchone()
            if not row:
                raise Exception("Không thể tạo bộ dữ liệu trong cơ sở dữ liệu.")
            dataset_id = row[0]

            # 3.2 Khử trùng lặp Bài viết (Deduplication) & Thêm vào SocialPosts
            unique_posts = {}  # key -> post_data
            post_id_mapping = {}  # external_post_id or key -> db_post_id
            inserted_posts_count = 0

            # Trường hợp nếu chỉ có comments mà không có posts: tạo 1 Post mặc định để gán comments
            if not raw_posts and raw_comments:
                cmts_with_sent = [c.get("sentiment") for c in raw_comments if c.get("sentiment") and c.get("sentiment") != "Pending"]
                overall_sent = "Neutral"
                if cmts_with_sent:
                    pos_c = cmts_with_sent.count("Positive")
                    neg_c = cmts_with_sent.count("Negative")
                    neu_c = cmts_with_sent.count("Neutral")
                    if pos_c > neg_c and pos_c >= neu_c:
                        overall_sent = "Positive"
                    elif neg_c > pos_c and neg_c >= neu_c:
                        overall_sent = "Negative"
                    else:
                        overall_sent = "Neutral"

                fallback_post_sql = """
                    INSERT INTO SocialPosts (DatasetID, Content, AuthorName, OverallSentiment, PrimaryTopic)
                    OUTPUT INSERTED.PostID
                    VALUES (?, N'Danh sách bình luận được nhập trực tiếp', N'Hệ thống', ?, N'Chung')
                """
                cursor.execute(fallback_post_sql, (dataset_id, overall_sent))
                fallback_post_id = cursor.fetchone()[0]
                post_id_mapping['__default__'] = fallback_post_id
                inserted_posts_count = 1

            insert_post_sql = """
                INSERT INTO SocialPosts (
                    DatasetID, ExternalPostID, AuthorName, Content, PostedDate, Url, 
                    LikeCount, CommentCount, ShareCount, OverallSentiment, PrimaryTopic
                )
                OUTPUT INSERTED.PostID
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, N'Pending', N'Chung')
            """

            for p in raw_posts:
                ext_id = p.get("external_post_id")
                content = p.get("content")
                if not content:
                    continue

                # Key khử trùng lặp: dùng ExternalPostID nếu có, hoặc chuỗi content chuẩn hóa
                dedup_key = ext_id if ext_id else f"content:{content.strip().lower()[:200]}"
                
                if dedup_key in unique_posts:
                    continue  # Bỏ qua bài viết trùng lặp trong cùng file
                
                unique_posts[dedup_key] = p

                safe_ext_post_id = str(p.get("external_post_id") or "")[:100] if p.get("external_post_id") else None
                safe_author = str(p.get("author_name") or "")[:150] if p.get("author_name") else None
                safe_url = str(p.get("url") or "")[:500] if p.get("url") else None

                cursor.execute(insert_post_sql, (
                    dataset_id,
                    safe_ext_post_id,
                    safe_author,
                    content,
                    p.get("posted_date"),
                    safe_url,
                    p.get("like_count", 0),
                    p.get("comment_count", 0),
                    p.get("share_count", 0)
                ))
                db_post_id = cursor.fetchone()[0]
                inserted_posts_count += 1

                if ext_id:
                    post_id_mapping[ext_id] = db_post_id
                post_id_mapping[f"content:{content.strip().lower()[:200]}"] = db_post_id

            # 3.3 Khử trùng lặp Bình luận (Deduplication) & Thêm vào SocialComments
            unique_comments = set()
            inserted_comments_count = 0

            insert_comment_sql = """
                INSERT INTO SocialComments (
                    PostID, ExternalCommentID, AuthorName, CommentText, CommentDate, LikeCount, 
                    Sentiment, SentimentScore, TopicCategory
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """

            for c in raw_comments:
                cmt_text = c.get("comment_text")
                if not cmt_text:
                    continue

                ext_post_id = c.get("external_post_id")
                assoc_content = c.get("_associated_post_content")
                target_post_id = None

                # Tìm PostID tương ứng
                if ext_post_id and ext_post_id in post_id_mapping:
                    target_post_id = post_id_mapping[ext_post_id]
                elif assoc_content and f"content:{assoc_content.strip().lower()[:200]}" in post_id_mapping:
                    target_post_id = post_id_mapping[f"content:{assoc_content.strip().lower()[:200]}"]
                elif '__default__' in post_id_mapping:
                    target_post_id = post_id_mapping['__default__']
                elif post_id_mapping:
                    # Gán cho bài viết đầu tiên nếu không khớp external_id
                    target_post_id = list(post_id_mapping.values())[0]

                if not target_post_id:
                    # Nếu chưa có post nào để gán, tạo post mặc định
                    cursor.execute("""
                        INSERT INTO SocialPosts (DatasetID, Content, AuthorName, OverallSentiment, PrimaryTopic)
                        OUTPUT INSERTED.PostID
                        VALUES (?, N'Danh sách bình luận được nhập trực tiếp', N'Hệ thống', N'Neutral', N'Chung')
                    """, (dataset_id,))
                    target_post_id = cursor.fetchone()[0]
                    post_id_mapping['__default__'] = target_post_id
                    inserted_posts_count += 1

                ext_cmt_id = c.get("external_comment_id")
                dedup_cmt_key = (
                    target_post_id,
                    ext_cmt_id if ext_cmt_id else cmt_text.strip().lower(),
                    c.get("author_name") or ""
                )

                if dedup_cmt_key in unique_comments:
                    continue  # Bỏ qua bình luận trùng lặp

                unique_comments.add(dedup_cmt_key)

                safe_ext_cmt_id = str(ext_cmt_id or "")[:100] if ext_cmt_id else None
                safe_cmt_author = str(c.get("author_name") or "")[:150] if c.get("author_name") else None

                c_sent = c.get("sentiment") or "Pending"
                c_score = float(c.get("sentiment_score") or 0.0)
                c_topic = c.get("topic") or "Chung"

                cursor.execute(insert_comment_sql, (
                    target_post_id,
                    safe_ext_cmt_id,
                    safe_cmt_author,
                    cmt_text,
                    c.get("comment_date"),
                    c.get("like_count", 0),
                    c_sent,
                    c_score,
                    c_topic
                ))
                inserted_comments_count += 1

            # 3.4 Cập nhật lại số lượng bài viết / bình luận thực tế và trạng thái của Dataset
            update_dataset_sql = """
                UPDATE SocialDatasets
                SET TotalPosts = ?,
                    TotalComments = ?,
                    AnalysisStatus = N'Imported'
                WHERE DatasetID = ?
            """
            cursor.execute(update_dataset_sql, (inserted_posts_count, inserted_comments_count, dataset_id))

            # Commit Transaction toàn bộ thành công
            conn.commit()

            return {
                "success": True,
                "dataset_id": dataset_id,
                "dataset_name": dataset_name,
                "source_type": source_type,
                "total_posts": inserted_posts_count,
                "total_comments": inserted_comments_count,
                "message": f"Nhập dữ liệu thành công! Đã lưu {inserted_posts_count} bài viết và {inserted_comments_count} bình luận."
            }

        except Exception as e:
            if conn:
                try:
                    conn.rollback()  # Rollback nếu xảy ra bất kỳ lỗi nào
                except Exception:
                    pass
            print(f"[SocialDataImporter Error] {e}")
            raise RuntimeError(f"Lỗi trong quá trình lưu dữ liệu: {str(e)}")
        finally:
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass
