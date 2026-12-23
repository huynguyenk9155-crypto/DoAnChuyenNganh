# -*- coding: utf-8 -*-
import re
import random
from services.social_ai_analyzer import SocialAIAnalyzer, ALLOWED_TOPICS
from services.decision_support_agent import DEPARTMENT_KEYWORDS, TOPIC_TO_DEPARTMENT

TOPIC_KEYWORDS_MAP = {
    'Cơ sở vật chất': ['điều hòa', 'máy lạnh', 'máy chiếu', 'wifi', 'mạng', 'phòng học', 'bàn ghế', 'thang máy', 'nhà vệ sinh', 'wc', 'lab', 'csvc', 'thiết bị', 'giữ xe', 'nhà xe', 'hỏng', 'nóng', 'chật'],
    'Học phí và học bổng': ['học phí', 'tiền học', 'học bổng', 'miễn giảm', 'hóa đơn', 'biên lai', 'nộp tiền', 'đóng tiền', 'gia hạn', 'tài chính', 'tăng phí', 'đắt', 'chát', 'hút máu'],
    'Chất lượng đào tạo': ['đăng ký môn', 'dkmh', 'tín chỉ', 'lịch thi', 'điểm thi', 'điểm số', 'phúc khảo', 'giảng viên', 'thầy cô', 'môn học', 'học kỳ', 'giáo trình', 'chất lượng', 'tạch môn', 'rớt môn', 'nợ môn'],
    'Trải nghiệm sinh viên': ['câu lạc bộ', 'clb', 'hoạt động', 'phong trào', 'sinh viên', 'đời sống', 'ktx', 'ký túc xá', 'rèn luyện', 'drl', 'sự kiện', 'hội thảo', 'tâm lý', 'bạn bè'],
    'Tuyển sinh': ['tuyển sinh', 'xét tuyển', 'điểm chuẩn', 'nguyện vọng', 'học bạ', 'nhập học', 'tư vấn', 'ngành học', 'chỉ tiêu'],
    'Khác': []
}

DEPARTMENT_HEADS = {
    'Phòng Đào tạo - Khảo thí': 'PGS.TS Trưởng phòng Đào tạo & Khảo thí',
    'Phòng Công tác Sinh viên': 'ThS. Trưởng phòng Công tác Sinh viên',
    'Phòng Tài chính': 'ThS. Trưởng phòng Kế hoạch - Tài chính',
    'Phòng Quản lý dự án - Quản trị': 'Trưởng phòng Quản lý Dự án & CSVC',
    'Trung tâm Tư vấn Tuyển sinh': 'Giám đốc Trung tâm Tư vấn Tuyển sinh',
    'Văn phòng trường': 'Chánh Văn phòng trường'
}

DEPARTMENT_PREFIXES = {
    'Phòng Đào tạo - Khảo thí': 'DT',
    'Phòng Công tác Sinh viên': 'CTSV',
    'Phòng Tài chính': 'TC',
    'Phòng Quản lý dự án - Quản trị': 'CSVC',
    'Trung tâm Tư vấn Tuyển sinh': 'TS',
    'Văn phòng trường': 'VP'
}

class LivePlaygroundService:
    @staticmethod
    def analyze_live_comment(text: str) -> dict:
        """
        Phân tích tức thì 1 bình luận/phản ánh đơn lẻ từ người học:
        - Nhận diện Cảm xúc & Điểm tin cậy
        - Bóc tách Đa chủ đề & Trọng số %
        - Định tuyến Phòng ban chuyên trách (Chính & Liên đới)
        - Đề xuất Kế hoạch Hành động & Cam kết SLA
        """
        if not text or not text.strip():
            raise ValueError("Nội dung phản ánh không được để trống.")

        clean_text = text.strip()
        text_low = clean_text.lower()

        # 1. Phân tích cảm xúc qua bộ NLP rule-engine
        posts, comments = SocialAIAnalyzer._fallback_nlp_batch([{
            'text': clean_text,
            'type': 'comment',
            'db_id': 1
        }])
        c_res = comments[0] if comments else {}
        sentiment = c_res.get('sentiment', 'Neutral')
        score = c_res.get('score', 0.0)
        keywords_str = c_res.get('keywords', '')
        extracted_keywords = [k.strip() for k in keywords_str.split(',') if k.strip()]

        # Tính toán độ tin cậy % (Confidence)
        if sentiment in ['Positive', 'Negative']:
            conf_val = round(abs(score) * 100, 1)
            conf_val = max(82.0, min(conf_val, 97.5))
        else:
            conf_val = 78.0

        sentiment_labels_vi = {
            'Positive': 'Tích cực (Hài lòng)',
            'Negative': 'Tiêu cực (Bức xúc / Cần xử lý)',
            'Neutral': 'Trung tính (Thông tin chung)'
        }

        # 2. Bóc tách đa chủ đề (Multi-topic decomposition)
        topic_scores = {}
        for topic, kws in TOPIC_KEYWORDS_MAP.items():
            if topic == 'Khác':
                continue
            matched = sum(1 for kw in kws if kw in text_low)
            if matched > 0:
                topic_scores[topic] = matched

        if not topic_scores:
            primary_topic = c_res.get('topic') or 'Khác'
            topics_breakdown = [{'topic': primary_topic, 'percent': 100}]
        else:
            total_matches = sum(topic_scores.values())
            sorted_topics = sorted(topic_scores.items(), key=lambda x: x[1], reverse=True)
            primary_topic = sorted_topics[0][0]
            topics_breakdown = []
            for t, count in sorted_topics[:3]:
                pct = round((count / total_matches) * 100)
                topics_breakdown.append({'topic': t, 'percent': pct})

        # 3. Định tuyến phòng ban (Department Routing)
        dept_scores = {}
        for dept, kw_list in DEPARTMENT_KEYWORDS.items():
            cnt = sum(1 for kw in kw_list if kw in text_low)
            if cnt > 0:
                dept_scores[dept] = cnt

        sorted_depts = sorted(dept_scores.items(), key=lambda x: x[1], reverse=True)
        if sorted_depts:
            primary_dept = sorted_depts[0][0]
            secondary_dept = sorted_depts[1][0] if len(sorted_depts) > 1 else None
        else:
            primary_dept = TOPIC_TO_DEPARTMENT.get(primary_topic, 'Văn phòng trường')
            secondary_dept = None

        # 4. Xác định mức độ ưu tiên & SLA
        if sentiment == 'Negative':
            if any(w in text_low for w in ['hỏng', 'cháy', 'gấp', 'khẩn', 'nóng', 'hút máu', 'tăng học phí', 'tạch', 'lỗi', 'lag']):
                priority = 'High'
                sla = '24 giờ (Khẩn cấp)'
            else:
                priority = 'Medium'
                sla = '3 ngày làm việc (Tiêu chuẩn)'
        elif sentiment == 'Positive':
            priority = 'Low'
            sla = 'Ghi nhận thông lệ tốt & biểu dương'
        else:
            priority = 'Medium'
            sla = '5 ngày làm việc'

        # 5. Sinh đề xuất hành động do AI kiến nghị
        if primary_dept == 'Phòng Quản lý dự án - Quản trị':
            action = f"Cử cán bộ kỹ thuật trực tiếp rà soát, kiểm tra hiện trạng thiết bị/hạ tầng cơ sở vật chất theo phản ánh; lập biên bản bảo trì trong vòng {sla}."
        elif primary_dept == 'Phòng Tài chính':
            action = f"Rà soát đối chiếu thông tin nộp tiền/chính sách học phí liên quan; công khai văn bản giải thích quy định biểu phí trên cổng portal sinh viên."
        elif primary_dept == 'Phòng Đào tạo - Khảo thí':
            action = f"Kiểm tra lại hệ thống đăng ký môn học hoặc phúc khảo điểm thi theo mã phản ánh; thông báo kết quả giải quyết trực tiếp cho sinh viên."
        elif primary_dept == 'Phòng Công tác Sinh viên':
            action = f"Đầu mối tiếp nhận, tư vấn hỗ trợ chế độ chính sách hoặc kết nối sinh viên với các bộ phận liên quan để giải đáp khúc mắc."
        elif primary_dept == 'Trung tâm Tư vấn Tuyển sinh':
            action = f"Cập nhật phản hồi trên kênh truyền thông chính thức, hỗ trợ giải đáp thắc mắc tuyển sinh cho thí sinh và phụ huynh."
        else:
            action = f"Tiếp nhận ý kiến đóng góp, tổng hợp chuyển giao đơn vị chuyên trách liên quan để theo dõi xử lý."

        prefix = DEPARTMENT_PREFIXES.get(primary_dept, 'GEN')
        rand_code = random.randint(100, 999)
        ticket_code = f"TCK-{prefix}-2026-{rand_code}"

        # 6. Vũ khí 1: Đánh giá Rủi ro Khủng hoảng (Crisis Risk Radar)
        if sentiment == 'Negative':
            if priority == 'High':
                crisis_score = 88
                crisis_level = 'CRITICAL'
                crisis_level_vi = '🚨 Nguy Cơ Khủng Hoảng Cao (Cấp 1)'
                crisis_channel = 'Báo cáo khẩn Ban Giám hiệu & Kích hoạt tổ truyền thông phản ứng nhanh'
            else:
                crisis_score = 52
                crisis_level = 'WARNING'
                crisis_level_vi = '⚠️ Rủi Ro Cần Giám Sát (Cấp 2)'
                crisis_channel = 'Kênh điều phối nội bộ phòng ban & Fanpage sinh viên'
        else:
            crisis_score = 15
            crisis_level = 'STABLE'
            crisis_level_vi = '🛡️ Vùng An Toàn Thương Hiệu'
            crisis_channel = 'Bản tin truyền thông sinh viên & Website trường'

        # 7. Vũ khí 2: Gợi ý Phản hồi Mẫu mực AI (Human-in-the-Loop Auto Draft Reply)
        if sentiment == 'Negative':
            draft_tone = "Lắng nghe, thấu cảm, minh bạch & cầu thị"
            draft_content = (
                f"Chào bạn, Nhà trường và {primary_dept} đã ghi nhận phản ánh của bạn về vấn đề {primary_topic.lower()}. "
                f"Chúng tôi rất lấy làm tiếc vì những trải nghiệm chưa trọn vẹn này! Hiện tại, {primary_dept} đang khẩn trương tiến hành: "
                f"{action.split(';')[0].lower()} (Mã tiếp nhận xử lý: {ticket_code}). "
                f"Nhà trường luôn trân trọng mọi ý kiến đóng góp của người học nhằm nâng cao chất lượng phục vụ. "
                f"Bạn có thể nhắn tin trực tiếp cho fanpage hoặc liên hệ hotline của {primary_dept} để được hỗ trợ cụ thể nhé!"
            )
        else:
            draft_tone = "Cảm ơn chân thành, tự hào & lan tỏa năng lượng tích cực"
            draft_content = (
                f"Cảm ơn bạn rất nhiều vì đã gửi phản hồi tích cực và niềm tin yêu dành cho Nhà trường! "
                f"Những chia sẻ của bạn là nguồn động lực to lớn để tập thể thầy cô và {primary_dept} tiếp tục nâng cao chất lượng đào tạo "
                f"và dịch vụ sinh viên. Chúc bạn luôn có những trải nghiệm học tập thật tuyệt vời tại trường nhé! 🎓✨"
            )

        return {
            'text': clean_text,
            'sentiment': sentiment,
            'sentiment_label_vi': sentiment_labels_vi.get(sentiment, sentiment),
            'sentiment_score': round(score, 2),
            'confidence_percent': conf_val,
            'confidence_reason': f"Phân tích dựa trên trọng số từ vựng ngữ cảnh giáo dục và chỉ báo teencode sinh viên (Độ khớp: {conf_val}%)",
            'primary_topic': primary_topic,
            'topics_breakdown': topics_breakdown,
            'primary_department': primary_dept,
            'secondary_department': secondary_dept,
            'department_head': DEPARTMENT_HEADS.get(primary_dept, 'Trưởng đơn vị phụ trách'),
            'priority': priority,
            'recommended_sla': sla,
            'suggested_action': action,
            'extracted_keywords': extracted_keywords,
            'ticket_code': ticket_code,
            'crisis_risk': {
                'score': crisis_score,
                'level': crisis_level,
                'level_vi': crisis_level_vi,
                'channel': crisis_channel
            },
            'draft_response': {
                'channel': 'Fanpage chính thức & Cổng thông tin sinh viên',
                'tone': draft_tone,
                'content': draft_content
            }
        }

