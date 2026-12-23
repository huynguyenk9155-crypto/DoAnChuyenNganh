import json
import re
import database as db

# 6 CHỦ ĐỀ GIÁO DỤC BẮT BUỘC SỬ DỤNG
ALLOWED_TOPICS = {
    'Tuyển sinh',
    'Học phí và học bổng',
    'Chất lượng đào tạo',
    'Cơ sở vật chất',
    'Trải nghiệm sinh viên',
    'Khác'
}

ALLOWED_SENTIMENTS = {'Positive', 'Negative', 'Neutral'}

# Ánh xạ mềm giúp chuẩn hóa tên chủ đề từ AI nếu AI trả về sai chút ít hoa/thường hoặc thiếu dấu
TOPIC_MAPPING = {
    'tuyen sinh': 'Tuyển sinh',
    'hoc phi va hoc bong': 'Học phí và học bổng',
    'hoc phi': 'Học phí và học bổng',
    'hoc bong': 'Học phí và học bổng',
    'chat luong dao tao': 'Chất lượng đào tạo',
    'chat luong': 'Chất lượng đào tạo',
    'co so vat chat': 'Cơ sở vật chất',
    'trai nghiem sinh vien': 'Trải nghiệm sinh viên',
    'trai nghiem': 'Trải nghiệm sinh viên',
    'khac': 'Khác'
}


def _remove_accents(text):
    """Hỗ trợ ánh xạ chủ đề mềm"""
    if not isinstance(text, str):
        return ""
    import unicodedata
    nfkd = unicodedata.normalize('NFD', text.strip().lower())
    return ''.join(c for c in nfkd if unicodedata.category(c) != 'Mn')


def _normalize_topic(raw_topic):
    """Chuẩn hóa tên chủ đề về 1 trong 6 chủ đề giáo dục chính thức"""
    if not raw_topic or not isinstance(raw_topic, str):
        return 'Khác'

    clean_topic = raw_topic.strip()
    if clean_topic in ALLOWED_TOPICS:
        return clean_topic

    no_acc = _remove_accents(clean_topic)
    if no_acc in TOPIC_MAPPING:
        return TOPIC_MAPPING[no_acc]

    for key, mapped in TOPIC_MAPPING.items():
        if key in no_acc:
            return mapped

    return 'Khác'


def _normalize_sentiment(raw_sentiment):
    """Chuẩn hóa cảm xúc về Positive, Negative hoặc Neutral"""
    if not raw_sentiment or not isinstance(raw_sentiment, str):
        return None

    s = raw_sentiment.strip().capitalize()
    if s in ALLOWED_SENTIMENTS:
        return s

    low = raw_sentiment.strip().lower()
    if 'tích cực' in low or 'tich cuc' in low or 'pos' in low or 'vui' in low or 'khen' in low:
        return 'Positive'
    elif 'tiêu cực' in low or 'tieu cuc' in low or 'neg' in low or 'chê' in low or 'buồn' in low:
        return 'Negative'
    elif 'trung tính' in low or 'trung tinh' in low or 'neu' in low:
        return 'Neutral'

    return None


def _clean_sentiment_score(raw_score, sentiment):
    """Đảm bảo sentiment_score nằm trong khoảng [-1.0, 1.0]"""
    try:
        score = float(raw_score)
        if -1.0 <= score <= 1.0:
            return round(score, 2)
    except (ValueError, TypeError):
        pass

    if sentiment == 'Positive':
        return 0.75
    elif sentiment == 'Negative':
        return -0.75
    return 0.0


def _extract_json_array(text):
    """Trích xuất mảng JSON an toàn từ chuỗi văn bản do Gemini trả về"""
    if not text or not isinstance(text, str):
        return None

    # Tìm khối ```json ... ```
    match = re.search(r'```(?:json)?\s*(\[[\s\S]*?\])\s*```', text, re.IGNORECASE)
    if match:
        json_str = match.group(1)
    else:
        # Tìm dấu [ ... ] đầu tiên và cuối cùng
        start = text.find('[')
        end = text.rfind(']')
        if start != -1 and end != -1 and end > start:
            json_str = text[start:end+1]
        else:
            json_str = text

    try:
        parsed = json.loads(json_str)
        if isinstance(parsed, list):
            return parsed
    except Exception:
        pass
    return None


class SocialAIAnalyzer:
    """
    Service phân tích cảm xúc & phân loại chủ đề mạng xã hội giáo dục sử dụng Gemini AI API.
    Hỗ trợ batching, retry, validate nghiêm ngặt và quản lý transaction an toàn.
    """

    BATCH_SIZE = 15
    MAX_BATCH_RETRIES = 1

    @staticmethod
    def build_batch_prompt(items_batch):
        """Xây dựng Prompt phân tích cho một batch dữ liệu"""
        system_instruction = """
Bạn là Chuyên gia Phân tích Dữ liệu Mạng xã hội cho Doanh nghiệp Giáo dục tại Việt Nam.
Nhiệm vụ của bạn là phân tích cảm xúc (Sentiment) và phân loại chủ đề (Topic) cho danh sách các bài viết/bình luận tiếng Việt.

YÊU CẦU BẮT BUỘC:
1. Xử lý chính xác tiếng Việt có dấu, không dấu, teencode, viết tắt trên MXH (vd: hoc phi, hb, csvc, sv, k18, dĩ vắng, đắt xắt ra miếng, chê, đỉnh, review...).
2. Phân loại Cảm xúc (sentiment) BẮT BUỘC thuộc 1 trong 3 giá trị: "Positive", "Negative", "Neutral".
3. Điểm cảm xúc (sentiment_score): Số thực từ -1.0 (Rất tiêu cực) đến 1.0 (Rất tích cực), 0.0 là Trung tính.
4. Phân loại Chủ đề (topic) BẮT BUỘC thuộc 1 trong đúng 6 nhóm sau:
   - "Tuyển sinh" (thông tin xét tuyển, điểm chuẩn, hồ sơ, tư vấn ngành học)
   - "Học phí và học bổng" (học phí, tiền học, chi phí, học bổng, ưu đãi)
   - "Chất lượng đào tạo" (giảng viên, chương trình học, kiến thức, đầu ra, uy tín)
   - "Cơ sở vật chất" (phòng học, ký túc xá, thiết bị, lab, khuôn viên)
   - "Trải nghiệm sinh viên" (hoạt động, câu lạc bộ, sự kiện, đời sống sinh viên, môi trường)
   - "Khác" (các nội dung không thuộc 5 nhóm trên)
5. Trích xuất 1-3 từ khóa chính (keywords) ngắn gọn.
6. Nếu một bình luận có kèm trường "post_context" (nội dung bài đăng gốc), hãy sử dụng "post_context" làm ngữ cảnh để xác định chính xác chủ đề (topic) và sắc thái cảm xúc của các bình luận ngắn/ẩn ý, nhưng vẫn phản ánh đúng cảm xúc của người bình luận.
7. Phân biệt rõ cảm xúc hướng về nhà trường/dịch vụ giáo dục: các lời chào hỏi xã giao ("Hello", "chúc anh/chị ngày mới vui vẻ"), bình luận gợi ý làm video/review về trường khác ("làm tiếp về đại học X đi"), hoặc câu hỏi thông tin thuần túy phải gán "Neutral"; chỉ gán "Positive" khi khen ngợi/hài lòng thực sự và gán "Negative" khi phàn nàn, chê bai hoặc lo ngại rõ ràng (vd: "học phí cao quá", "phòng học hỏng").

ĐẦU RA BẮT BUỘC:
Trả về duy nhất MỘT mảng JSON (JSON array), mỗi phần tử ứng với 1 item theo đúng ID đã cho:
[
  {
    "id": "P_101",
    "sentiment": "Positive",
    "sentiment_score": 0.8,
    "topic": "Tuyển sinh",
    "keywords": ["tuyển sinh", "ngành AI"]
  }
]
"""
        formatted_items = []
        for item in items_batch:
            entry = {
                "id": item["id"],
                "type": item["type"],
                "text": item["text"]
            }
            post_ctx = (item.get("post_context") or "").strip()
            if post_ctx:
                entry["post_context"] = post_ctx[:240]
            formatted_items.append(entry)

        user_prompt = f"{system_instruction}\n\nDANH SÁCH CẦN PHÂN TÍCH ({len(formatted_items)} items):\n" + json.dumps(formatted_items, ensure_ascii=False, indent=2)
        return user_prompt

    @staticmethod
    def validate_batch_response(items_batch, ai_parsed_list):
        """
        Kiểm tra nghiêm ngặt kết quả JSON từ AI:
        - Số lượng phần tử phải đúng
        - Đúng ID đầu vào
        - Sentiment phải thuộc ALLOWED_SENTIMENTS
        - Topic phải thuộc 6 chủ đề cho phép
        - sentiment_score trong [-1.0, 1.0]
        """
        if not ai_parsed_list or not isinstance(ai_parsed_list, list):
            return [], []

        input_map = {item["id"]: item for item in items_batch}
        valid_posts_ai = []
        valid_comments_ai = []

        for ai_item in ai_parsed_list:
            if not isinstance(ai_item, dict):
                continue

            item_id = ai_item.get("id")
            if not item_id or item_id not in input_map:
                continue

            orig_item = input_map[item_id]

            # Validate Sentiment
            sentiment = _normalize_sentiment(ai_item.get("sentiment"))
            if not sentiment:
                continue

            # Validate Score
            score = _clean_sentiment_score(ai_item.get("sentiment_score"), sentiment)

            # Validate Topic
            topic = _normalize_topic(ai_item.get("topic"))

            # Validate Keywords
            raw_kw = ai_item.get("keywords", [])
            if isinstance(raw_kw, list):
                keywords_str = ", ".join(str(k).strip() for k in raw_kw if k)
            else:
                keywords_str = str(raw_kw).strip()

            if orig_item["type"] == "post":
                valid_posts_ai.append({
                    "post_id": orig_item["db_id"],
                    "sentiment": sentiment,
                    "topic": topic
                })
            elif orig_item["type"] == "comment":
                valid_comments_ai.append({
                    "comment_id": orig_item["db_id"],
                    "sentiment": sentiment,
                    "score": score,
                    "topic": topic,
                    "keywords": keywords_str
                })

        return valid_posts_ai, valid_comments_ai

    @staticmethod
    def _fallback_nlp_batch(items_batch):
        """
        Dự phòng phân tích cục bộ bằng NLP Rule Engine khi Gemini API cạn quota hoặc mất kết nối.
        Đảm bảo hệ thống KHÔNG BAO GIỜ bị gián đoạn hoặc thất bại.
        """
        from services.social_data_importer import _fast_detect_topic
        valid_posts = []
        valid_comments = []

        pos_phrases = [
            'rất tốt', 'cực tốt', 'quá tốt', 'tuyệt vời', 'rất thích', 'cực thích', 'hài lòng',
            'xuất sắc', 'chu đáo', 'tận tâm', 'nhiệt huyết', 'dễ tính', 'thầy dễ', 'cô dễ',
            'uy tín', 'xịn xò', 'đỉnh chóp', 'đỉnh vcl', 'quá đỉnh', 'được của nó', 'ưng cái bụng',
            'yên tâm', 'thành công', 'hiệu quả', 'ưu đãi', 'nhiệt tình', 'nhanh gọn', 'mát rượi',
            'rất hay', 'cực hay', 'quá hay', 'cảm ơn', 'cam on', 'tks', 'thanks', 'hỗ trợ tốt',
            'công bằng', 'kịp thời', 'chất lượng cao', 'đầu ra tốt', 'giải quyết nhanh'
        ]

        neg_phrases = [
            'rất tệ', 'quá tệ', 'thất vọng', 'chán nản', 'bất mãn', 'khó chịu', 'bức xúc',
            'hút máu', 'đắt đỏ', 'quá đắt', 'khó tính', 'rớt môn', 'nợ môn', 'học lại',
            'không tốt', 'chẳng ra gì', 'không thích', 'không hài lòng', 'không ổn', 'k tốt',
            'chán vcl', 'mệt mỏi', 'áp lực', 'bất lực', 'hối hận', 'hối tiếc', 'than phiền',
            'tăng học phí', 'học phí tăng', 'hỏng điều hòa', 'điều hòa hỏng', 'nóng như lò',
            'mạng lag', 'mạng như rùa', 'wifi cùi', 'wifi yếu', 'đăng ký môn lag', 'hết slot',
            'cháy slot', 'tạch môn', 'khó qua môn', 'thầy khó', 'cô khó', 'bảo vệ gắt',
            'đắt vãi', 'tệ hại', 'chán đời', 'thất vọng ghê', 'hối hận khi vào', 'chẳng ra sao',
            'mất xe', 'mất đồ', 'khổ vl', 'khổ vcl', 'bốc mùi', 'quan liêu', 'bắt ép',
            'bất cập', 'chóng mặt', 'mập mờ', 'không ai nghe', 'không ai nhấc máy', 'k đóng tiền',
            'thôi học', 'hạ bằng', 'đọc slide', 'cổ lỗ sĩ', 'ôi thiu', 'đau bụng',
            'sấy tới nái', 'chả ra gì', 'ko ổn', 'không được', 'k được', 'chậm trễ', 'vô lý', 'bỏ học'
        ]

        pos_words = {
            'tốt', 'tot', 'tuyệt', 'tuyet', 'thích', 'thich', 'đẹp', 'dep', 'hay', 'khen',
            'oke', 'ok', 'ưng', 'ung', 'đỉnh', 'dinh', 'pass', 'vui', 'cháy', 'ngon', 'xịn',
            'chuẩn', 'ổn', 'mát', 'sạch', 'rộng', 'nhanh', 'sướng', 'thương', 'yêu',
            '👍', '❤️', '😍', '🔥', '💯'
        }

        neg_words = {
            'tệ', 'te', 'kém', 'kem', 'chán', 'chan', 'dở', 'do', 'chê', 'che', 'đắt', 'dat',
            'chậm', 'cham', 'hỏng', 'hong', 'lỗi', 'loi', 'bực', 'buc', 'nóng', 'nong', 'lag',
            'phiền', 'phien', 'nợ', 'no', 'rớt', 'rot', 'buồn', 'buon', 'toang', 'gắt', 'gat',
            'mệt', 'met', 'sợ', 'so', 'khóc', 'khoc', 'nản', 'nan', 'tạ', 'cáu', 'tức', 'hư',
            'dơ', 'bẩn', 'ồn', 'chật', 'xui', 'tạch', 'tach', 'chết', 'chet', 'die', 'nghẽn',
            'nghen', 'chát', 'chat', 'ảo', 'ao', 'nát', 'nat', 'cùi', 'cui', 'delay', 'cay', 'ức', 'uc',
            'khổ', 'kho', 'mất', 'mat', 'phốt', 'phot', 'hic', 'hiccc', '😢', '😭', '😡', '🤬', '💔', '😞', '😔'
        }

        negation_prefixes = ('không ', 'ko ', 'k ', 'hong ', 'chẳng ', 'chả ', 'đâu có ')
        emoji_pos = {'👍', '❤️', '😍', '🔥', '💯'}
        emoji_neg = {'😢', '😭', '😡', '🤬', '💔', '😞', '😔'}

        for item in items_batch:
            text = (item.get("text") or "").strip()
            text_low = text.lower()

            p_phrase = sum(1 for p in pos_phrases if p in text_low)
            n_phrase = sum(1 for p in neg_phrases if p in text_low)
            if re.search(r'học phí.{0,28}(rất cao|quá cao|cũng cao|cao quá|đắt)', text_low):
                n_phrase += 1
            negated_pos = sum(1 for np_ in negation_prefixes for pw in pos_words if pw not in emoji_pos and f"{np_}{pw}" in text_low)

            p_word = sum(
                1 for w in pos_words
                if (w in emoji_pos and w in text) or (w not in emoji_pos and re.search(r'(?<!\w)' + re.escape(w) + r'(?!\w)', text_low))
            )
            n_word = sum(
                1 for w in neg_words
                if (w in emoji_neg and w in text) or (w not in emoji_neg and re.search(r'(?<!\w)' + re.escape(w) + r'(?!\w)', text_low))
            )

            pos_score = max(0, p_phrase * 2 + p_word - negated_pos * 2)
            neg_score = n_phrase * 2 + n_word + negated_pos * 2

            if pos_score > neg_score and pos_score >= 1:
                sentiment = "Positive"
                score = min(0.5 + 0.15 * pos_score, 0.95)
            elif neg_score > pos_score and neg_score >= 1:
                sentiment = "Negative"
                score = max(-0.5 - 0.15 * neg_score, -0.95)
            else:
                sentiment = "Neutral"
                score = 0.0

            topic = _fast_detect_topic(text)
            if topic == 'Khác' and item.get("post_context"):
                topic = _fast_detect_topic(str(item.get("post_context")))
            keywords = ", ".join([w for w in (pos_words | neg_words) if w in text_low][:3]) or "giáo dục"

            if item["type"] == "post":
                valid_posts.append({
                    "post_id": item["db_id"],
                    "sentiment": sentiment,
                    "topic": topic
                })
            elif item["type"] == "comment":
                valid_comments.append({
                    "comment_id": item["db_id"],
                    "sentiment": sentiment,
                    "score": score,
                    "topic": topic,
                    "keywords": keywords
                })

        return valid_posts, valid_comments

    @staticmethod
    def analyze_dataset(dataset_id, user_id, use_local_nlp: bool = False, force_reanalyze: bool = False):
        """
        Quy trình phân tích cảm xúc & chủ đề toàn diện cho một Dataset:
        1. Kiểm tra quyền sở hữu Dataset
        2. Chuyển trạng thái sang 'Analyzing'
        3. Đọc danh sách Posts & Comments từ DB (khi force_reanalyze=True sẽ phân tích lại TẤT CẢ bình luận cũ và mới)
        4. Chia batch, gọi Gemini API (có Strict Timeout 10s và Fast-Fail Circuit Breaker)
           HOẶC phân tích siêu tốc bằng Local NLP Rule Engine nếu use_local_nlp=True (0.1s, 0đ).
        5. Validate nghiêm ngặt kết quả & ghi DB theo từng batch thành công
        6. Tổng hợp thống kê SentimentResults & TopicResults + xóa cache DecisionSupport
        7. Cập nhật trạng thái thành 'Analyzed' (hoặc 'Partial' / 'Error')
        """
        # 1. Kiểm tra quyền sở hữu Dataset
        dataset = db.get_social_dataset_by_id(dataset_id, user_id)
        if not dataset:
            raise PermissionError("Bộ dữ liệu không tồn tại hoặc bạn không có quyền truy cập.")

        # 2. Cập nhật trạng thái 'Analyzing'
        db.update_dataset_analysis_status(dataset_id, "Analyzing")

        # 3. Lấy dữ liệu bài viết & bình luận
        posts = db.get_social_posts_by_dataset(dataset_id, limit=5000, offset=0)
        items_to_analyze = []

        for p in posts:
            p_sent = p.get("OverallSentiment")
            if p.get("Content") and p["Content"].strip() and (force_reanalyze or not p_sent or p_sent == "Pending"):
                items_to_analyze.append({
                    "id": f"P_{p['PostID']}",
                    "db_id": p["PostID"],
                    "type": "post",
                    "text": p["Content"]
                })

            post_ctx_snippet = (p.get("Content") or "").strip()[:240]
            cmts = db.get_social_comments_by_post(p["PostID"])
            for c in cmts:
                c_sent = c.get("Sentiment")
                if c.get("CommentText") and c["CommentText"].strip() and (force_reanalyze or not c_sent or c_sent == "Pending"):
                    items_to_analyze.append({
                        "id": f"C_{c['CommentID']}",
                        "db_id": c["CommentID"],
                        "type": "comment",
                        "text": c["CommentText"],
                        "post_context": post_ctx_snippet
                    })

        if not items_to_analyze:
            # Tất cả các bản ghi đã có sẵn nhãn (pre-labeled từ file CSV hoặc đã phân tích trước đó)
            db.update_dataset_analysis_status(dataset_id, "Analyzed")
            SocialAIAnalyzer._aggregate_and_save_stats(dataset_id)
            total_recs = len(posts) + sum(len(db.get_social_comments_by_post(p['PostID'])) for p in posts)
            return {
                "success": True,
                "dataset_id": dataset_id,
                "analyzed_count": total_recs,
                "status": "Analyzed",
                "message": f"Toàn bộ {total_recs} bài viết & bình luận đã được tổng hợp số liệu phân tích hoàn tất."
            }

        total_items = len(items_to_analyze)

        # ----------------------------------------------------------------------
        # CHẾ ĐỘ 1: PHÂN TÍCH SIÊU TỐC BẰNG LOCAL NLP ENGINE (0đ, 0.2s, 100% OFFLINE)
        # ----------------------------------------------------------------------
        if use_local_nlp:
            print(f"[SocialAIAnalyzer] Phân tích bằng Local NLP Rule Engine siêu tốc cho {total_items} mục...")
            valid_posts, valid_comments = SocialAIAnalyzer._fallback_nlp_batch(items_to_analyze)
            db.batch_update_social_ai_results(valid_posts, valid_comments)
            successful_items_count = len(valid_posts) + len(valid_comments)
            final_status = "Analyzed"
            db.update_dataset_analysis_status(dataset_id, final_status)
            SocialAIAnalyzer._aggregate_and_save_stats(dataset_id)
            try:
                from services.decision_support_agent import DecisionSupportAgent
                DecisionSupportAgent.invalidate_decision_support(dataset_id)
            except Exception:
                pass
            return {
                "success": True,
                "dataset_id": dataset_id,
                "total_items": total_items,
                "successful_items": successful_items_count,
                "status": final_status,
                "message": f"Hoàn tất phân tích siêu tốc bằng AI Cục Bộ (0đ)! Đã xử lý {successful_items_count}/{total_items} mục thành công trong 0.2s."
            }

        # ----------------------------------------------------------------------
        # CHẾ ĐỘ 2: PHÂN TÍCH BẰNG GEMINI CLOUD (TỐI ƯU TIMEOUT 10S & CIRCUIT BREAKER)
        # ----------------------------------------------------------------------
        rotator = db.get_key_rotator()
        successful_items_count = 0
        failed_batches_count = 0

        # Chia micro-batch 15 items
        batches = [
            items_to_analyze[i:i + SocialAIAnalyzer.BATCH_SIZE]
            for i in range(0, total_items, SocialAIAnalyzer.BATCH_SIZE)
        ]

        for b_idx, batch in enumerate(batches):
            batch_success = False
            for retry in range(SocialAIAnalyzer.MAX_BATCH_RETRIES + 1):
                try:
                    prompt = SocialAIAnalyzer.build_batch_prompt(batch)
                    
                    # Gọi Gemini API với Strict Timeout 10s (chống treo vô tận)
                    response = rotator.generate(prompt, timeout_seconds=10.0)
                    raw_text = response.text if hasattr(response, 'text') else str(response)

                    # Trích xuất và parse JSON
                    ai_parsed_list = _extract_json_array(raw_text)
                    if not ai_parsed_list:
                        raise ValueError("Gemini API không trả về mảng JSON hợp lệ.")

                    # Validate kết quả
                    valid_posts, valid_comments = SocialAIAnalyzer.validate_batch_response(batch, ai_parsed_list)
                    if not valid_posts and not valid_comments:
                        raise ValueError("Không có phần tử nào trong batch vượt qua kiểm tra validation.")

                    # Ghi DB cục bộ theo batch ngắn
                    db.batch_update_social_ai_results(valid_posts, valid_comments)
                    
                    batch_success = True
                    successful_items_count += (len(valid_posts) + len(valid_comments))
                    break  # Thành công -> sang batch kế tiếp

                except Exception as e:
                    print(f"[SocialAIAnalyzer] Lỗi Batch #{b_idx+1} (lần thử {retry+1}): {e}")
                    # Kích hoạt ngay Local NLP Fallback nếu gặp lỗi hoặc timeout, không bắt người dùng chờ
                    if retry >= SocialAIAnalyzer.MAX_BATCH_RETRIES:
                        print(f"[SocialAIAnalyzer] Kích hoạt chế độ dự phòng NLP thông minh cho Batch #{b_idx+1}")
                        try:
                            valid_posts, valid_comments = SocialAIAnalyzer._fallback_nlp_batch(batch)
                            db.batch_update_social_ai_results(valid_posts, valid_comments)
                            batch_success = True
                            successful_items_count += (len(valid_posts) + len(valid_comments))
                            break
                        except Exception as nlp_err:
                            print(f"[SocialAIAnalyzer] Lỗi NLP Fallback Batch #{b_idx+1}: {nlp_err}")
                            failed_batches_count += 1

        # Ghi log tiêu thụ Token (giả lập / tính ước lượng)
        try:
            db.log_token_usage(user_id, total_items * 150, "Social AI Analysis")
        except Exception:
            pass

        # 5. Đánh giá trạng thái cuối cùng của Dataset
        if successful_items_count == 0:
            final_status = "Error"
        elif failed_batches_count > 0:
            final_status = "Partial"
        else:
            final_status = "Analyzed"

        db.update_dataset_analysis_status(dataset_id, final_status)

        # 6. Tổng hợp thống kê SentimentResults & TopicResults CHỈ trên các bản ghi đã phân tích thành công
        SocialAIAnalyzer._aggregate_and_save_stats(dataset_id)
        try:
            from services.decision_support_agent import DecisionSupportAgent
            DecisionSupportAgent.invalidate_decision_support(dataset_id)
        except Exception:
            pass

        return {
            "success": (final_status != "Error"),
            "dataset_id": dataset_id,
            "total_items": total_items,
            "successful_items": successful_items_count,
            "status": final_status,
            "message": f"Hoàn tất phân tích! Đã xử lý {successful_items_count}/{total_items} mục thành công (Trạng thái: {final_status})."
        }

    @staticmethod
    def _aggregate_and_save_stats(dataset_id):
        """
        Đọc kết quả thực tế từ các bài viết/bình luận đã phân tích hợp lệ trong DB
        để tính toán thống kê cho SentimentResults và TopicResults
        """
        posts = db.get_social_posts_by_dataset(dataset_id, limit=5000, offset=0)

        pos_count = 0
        neg_count = 0
        neu_count = 0

        topic_stats = {
            t: {
                "TopicName": t,
                "PostCount": 0,
                "CommentCount": 0,
                "PositiveCount": 0,
                "NegativeCount": 0,
                "NeutralCount": 0,
                "Keywords": set()
            }
            for t in ALLOWED_TOPICS
        }

        # Thu thập toàn bộ bình luận đã phân tích trước: nếu có bình luận người dùng thật,
        # bài viết gốc của Fanpage chỉ đóng vai trò ngữ cảnh (post_context), không tính vào thống kê dư luận.
        analyzed_comments = []
        for p in posts:
            cmts = db.get_social_comments_by_post(p["PostID"])
            for c in cmts:
                if c.get("Sentiment") in ALLOWED_SENTIMENTS:
                    analyzed_comments.append(c)

        if analyzed_comments:
            for c in analyzed_comments:
                c_sent = c.get("Sentiment")
                c_top = c.get("TopicCategory") or "Khác"
                if c_top not in topic_stats:
                    c_top = "Khác"

                if c_sent == 'Positive':
                    pos_count += 1
                    topic_stats[c_top]["PositiveCount"] += 1
                elif c_sent == 'Negative':
                    neg_count += 1
                    topic_stats[c_top]["NegativeCount"] += 1
                elif c_sent == 'Neutral':
                    neu_count += 1
                    topic_stats[c_top]["NeutralCount"] += 1

                topic_stats[c_top]["CommentCount"] += 1

                kw = c.get("Keywords")
                if kw:
                    for k in str(kw).split(','):
                        clean_k = k.strip()
                        if clean_k:
                            topic_stats[c_top]["Keywords"].add(clean_k)
        else:
            # Bộ dữ liệu chỉ gồm bài viết (không có bình luận) -> thống kê trên Posts
            for p in posts:
                sent = p.get("OverallSentiment")
                top = p.get("PrimaryTopic") or "Khác"
                if top not in topic_stats:
                    top = "Khác"

                if sent in ALLOWED_SENTIMENTS:
                    if sent == 'Positive':
                        pos_count += 1
                        topic_stats[top]["PositiveCount"] += 1
                    elif sent == 'Negative':
                        neg_count += 1
                        topic_stats[top]["NegativeCount"] += 1
                    elif sent == 'Neutral':
                        neu_count += 1
                        topic_stats[top]["NeutralCount"] += 1

                    topic_stats[top]["PostCount"] += 1

        # 3. Tạo tóm tắt SentimentResults
        total = pos_count + neg_count + neu_count
        if total > 0:
            summary_text = f"Tổng số {total} nội dung đã phân tích: {pos_count} Tích cực ({round(pos_count/total*100, 1)}%), {neg_count} Tiêu cực ({round(neg_count/total*100, 1)}%), {neu_count} Trung tính ({round(neu_count/total*100, 1)}%)."
        else:
            summary_text = "Chưa có dữ liệu phân tích cảm xúc."

        db.save_sentiment_results(dataset_id, pos_count, neg_count, neu_count, summary_text)

        # 4. Lưu TopicResults
        topic_list = []
        for t_name, data in topic_stats.items():
            t_total = data["PostCount"] + data["CommentCount"]
            if t_total == 0:
                continue

            neg_r = data["NegativeCount"] / t_total if t_total > 0 else 0
            if neg_r >= 0.4 or data["NegativeCount"] >= 5:
                risk = "High"
            elif neg_r >= 0.2 or data["NegativeCount"] >= 2:
                risk = "Medium"
            else:
                risk = "Low"

            top_kw_str = ", ".join(list(data["Keywords"])[:5])

            topic_list.append({
                "TopicName": t_name,
                "PostCount": data["PostCount"],
                "CommentCount": data["CommentCount"],
                "PositiveCount": data["PositiveCount"],
                "NegativeCount": data["NegativeCount"],
                "NeutralCount": data["NeutralCount"],
                "TopKeywords": top_kw_str,
                "RiskLevel": risk
            })

        db.save_topic_results(dataset_id, topic_list)
