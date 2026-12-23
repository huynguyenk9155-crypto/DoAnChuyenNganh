import os
import json
from flask import Blueprint, request, jsonify, session, Response, stream_with_context
import database as db
from services.social_data_importer import SocialDataImporter

social_bp = Blueprint('social', __name__)

ALLOWED_EXTENSIONS = {'.csv', '.xlsx', '.xls', '.json'}


def _get_current_user_id():
    """Lấy UserID từ session đăng nhập hiện tại (chỉ fallback khi bật DEV_AUTH_BYPASS=true)."""
    uid = session.get('user_id')
    if uid:
        return uid
    if os.getenv("DEV_AUTH_BYPASS", "").lower() == "true":
        return 1
    return None


@social_bp.before_request
def _require_social_auth():
    """Bắt buộc xác thực phiên đăng nhập cho toàn bộ API Social Analytics (trừ Meta Webhook có xác thực chữ ký riêng)."""
    if request.method == 'OPTIONS':
        return None
    if request.endpoint == 'social.facebook_page_webhook':
        return None
    if not _get_current_user_id():
        return jsonify({
            "status": "error",
            "message": "Vui lòng đăng nhập để truy cập hệ thống phân tích mạng xã hội."
        }), 401


def _is_admin(user_id: int) -> bool:
    """Kiểm tra user có phải Quản trị viên hệ thống (Admin) hay không"""
    if not user_id:
        return False
    if session.get("role", "").lower() == "admin":
        return True
    try:
        u = db.get_user_by_id(user_id)
        return bool(u and str(u.get("Role", "")).lower() == "admin")
    except Exception:
        return False


@social_bp.route('/import', methods=['POST'])
def import_social_dataset():
    """
    API Nhập dữ liệu mạng xã hội từ file CSV, XLSX, hoặc JSON.
    Form data:
      - file: File dữ liệu bài viết/bình luận
      - dataset_name: Tên bộ dữ liệu (tùy chọn)
    Hoặc JSON payload (đối với JSON trực tiếp trong request body).
    """
    try:
        user_id = _get_current_user_id()
        dataset_name = request.form.get('dataset_name', '').strip()

        file_obj = None
        filename = ''
        file_size = 0

        # 1. Kiểm tra nếu có upload file trong Multipart Form Data
        if 'file' in request.files and request.files['file'].filename:
            file_item = request.files['file']
            filename = file_item.filename
            file_obj = file_item.stream
            
            # Tính dung lượng file
            file_item.seek(0, os.SEEK_END)
            file_size = file_item.tell()
            file_item.seek(0)
        elif 'upload_file' in request.files and request.files['upload_file'].filename:
            file_item = request.files['upload_file']
            filename = file_item.filename
            file_obj = file_item.stream
            file_item.seek(0, os.SEEK_END)
            file_size = file_item.tell()
            file_item.seek(0)
        # 2. Kiểm tra nếu gửi dữ liệu JSON trực tiếp qua request body
        elif request.is_json:
            import io
            json_bytes = request.get_data()
            filename = "imported_data.json"
            file_obj = io.BytesIO(json_bytes)
            file_size = len(json_bytes)
            if not dataset_name:
                if isinstance(request.json, dict):
                    dataset_name = request.json.get("dataset_name", "Bộ dữ liệu JSON")
                else:
                    dataset_name = "Bộ dữ liệu JSON"

        if not file_obj or not filename:
            return jsonify({
                "status": "error",
                "message": "Vui lòng chọn file tải lên (định dạng CSV, XLSX hoặc JSON)."
            }), 400

        # Kiểm tra đuôi file
        ext = os.path.splitext(filename)[1].lower()
        if ext not in ALLOWED_EXTENSIONS:
            return jsonify({
                "status": "error",
                "message": f"Định dạng file '{ext}' không được hỗ trợ. Vui lòng tải lên file CSV, XLSX hoặc JSON."
            }), 400

        if file_size == 0:
            return jsonify({
                "status": "error",
                "message": "File tải lên bị rỗng (0 bytes)."
            }), 400

        # Đặt tên mặc định nếu không truyền
        if not dataset_name:
            base_name = os.path.splitext(filename)[0]
            dataset_name = f"Dữ liệu {base_name}"

        # 3. Gọi service nhập dữ liệu
        result = SocialDataImporter.import_social_data(
            user_id=user_id,
            dataset_name=dataset_name,
            file_input=file_obj,
            filename=filename,
            file_size=file_size
        )

        return jsonify({
            "status": "success",
            "message": result["message"],
            "data": {
                "dataset_id": result["dataset_id"],
                "dataset_name": result["dataset_name"],
                "source_type": result["source_type"],
                "total_posts": result["total_posts"],
                "total_comments": result["total_comments"]
            }
        }), 200

    except ValueError as ve:
        return jsonify({
            "status": "error",
            "message": str(ve)
        }), 400
    except RuntimeError as re:
        return jsonify({
            "status": "error",
            "message": str(re)
        }), 500
    except Exception as e:
        print(f"[Social Controller Error] {e}")
        # Trả về thông báo lỗi an toàn, không lộ thông tin nhạy cảm hệ thống hay database
        return jsonify({
            "status": "error",
            "message": "Có lỗi xảy ra trong quá trình xử lý file dữ liệu. Vui lòng kiểm tra lại định dạng file."
        }), 500


@social_bp.route('/datasets', methods=['GET'])
def list_datasets():
    """Lấy danh sách các bộ dữ liệu của người dùng hoặc toàn hệ thống nếu là Admin"""
    try:
        user_id = _get_current_user_id()
        is_admin_user = _is_admin(user_id)
        datasets = []
        if not is_admin_user:
            datasets = db.get_social_datasets_by_user(user_id)

        if not datasets or is_admin_user:
            conn = db.get_connection()
            cur = conn.cursor()
            cur.execute("""
                SELECT DatasetID, DatasetName, SourceType, FilePath, FileSize, 
                       TotalPosts, TotalComments, AnalysisStatus, LastAnalyzedAt, CreatedAt
                FROM SocialDatasets
                ORDER BY CreatedAt DESC
            """)
            cols = [col[0] for col in cur.description]
            admin_datasets = []
            for row in cur.fetchall():
                d = dict(zip(cols, row))
                if d.get("CreatedAt"):
                    d["CreatedAt"] = str(d["CreatedAt"])
                if d.get("LastAnalyzedAt"):
                    d["LastAnalyzedAt"] = str(d["LastAnalyzedAt"])
                admin_datasets.append(d)
            conn.close()
            if admin_datasets:
                datasets = admin_datasets

        for d in datasets:
            if d.get("CreatedAt") and not isinstance(d["CreatedAt"], str):
                d["CreatedAt"] = str(d["CreatedAt"])
            if d.get("LastAnalyzedAt") and not isinstance(d["LastAnalyzedAt"], str):
                d["LastAnalyzedAt"] = str(d["LastAnalyzedAt"])

        return jsonify({
            "status": "success",
            "datasets": datasets
        }), 200
    except Exception as e:
        print(f"[Social Controller List Datasets Error] {e}")
        return jsonify({
            "status": "error",
            "message": f"Không thể lấy danh sách bộ dữ liệu: {str(e)}"
        }), 500


@social_bp.route('/datasets/<int:dataset_id>', methods=['GET'])
def get_dataset_detail(dataset_id):
    """Lấy chi tiết bộ dữ liệu và danh sách bài viết/bình luận mẫu"""
    try:
        user_id = _get_current_user_id()
        dataset = db.get_social_dataset_by_id(dataset_id, user_id)
        if not dataset:
            return jsonify({
                "status": "error",
                "message": "Không tìm thấy bộ dữ liệu yêu cầu."
            }), 404

        limit = request.args.get('limit', 50, type=int)
        offset = request.args.get('offset', 0, type=int)
        posts = db.get_social_posts_by_dataset(dataset_id, limit=limit, offset=offset)

        # Lấy bình luận cho các bài viết trong trang này
        for p in posts:
            p['comments'] = db.get_social_comments_by_post(p['PostID'])

        return jsonify({
            "status": "success",
            "dataset": dataset,
            "posts": posts
        }), 200
    except Exception as e:
        print(f"[Social Controller Get Dataset Detail Error] {e}")
        return jsonify({
            "status": "error",
            "message": "Không thể lấy chi tiết bộ dữ liệu."
        }), 500


@social_bp.route('/datasets/<int:dataset_id>', methods=['DELETE'])
def delete_dataset(dataset_id):
    """Xóa một bộ dữ liệu"""
    try:
        user_id = _get_current_user_id()
        success = db.delete_social_dataset(dataset_id, user_id)
        if success:
            return jsonify({
                "status": "success",
                "message": "Đã xóa bộ dữ liệu thành công."
            }), 200
        else:
            return jsonify({
                "status": "error",
                "message": "Không thể xóa bộ dữ liệu hoặc bộ dữ liệu không tồn tại."
            }), 400
    except Exception as e:
        print(f"[Social Controller Delete Dataset Error] {e}")
        return jsonify({
            "status": "error",
            "message": "Có lỗi xảy ra khi xóa bộ dữ liệu."
        }), 500


@social_bp.route('/datasets/<int:dataset_id>/analyze', methods=['POST'])
def analyze_dataset_endpoint(dataset_id):
    """
    API Kích hoạt AI phân tích cảm xúc và phân loại chủ đề cho một dataset.
    Kiểm tra quyền sở hữu người dùng trước khi phân tích.
    """
    try:
        user_id = _get_current_user_id()
        
        # Kiểm tra tồn tại & quyền sở hữu
        dataset = db.get_social_dataset_by_id(dataset_id, user_id)
        if not dataset and _is_admin(user_id):
            dataset = db.get_social_dataset_by_id(dataset_id, None)

        if not dataset:
            return jsonify({
                "status": "error",
                "message": "Bạn không có quyền truy cập hoặc bộ dữ liệu không tồn tại."
            }), 403

        payload = request.get_json(silent=True) or {}
        force_reanalyze = bool(payload.get("force_reanalyze", False))
        use_local_nlp = bool(payload.get("use_local_nlp", False))
        owner_uid = dataset.get("UserID") or user_id

        # Nhập service SocialAIAnalyzer
        from services.social_ai_analyzer import SocialAIAnalyzer

        res = SocialAIAnalyzer.analyze_dataset(
            dataset_id,
            owner_uid,
            use_local_nlp=use_local_nlp,
            force_reanalyze=force_reanalyze,
        )

        if res.get("success") and force_reanalyze:
            try:
                from services.decision_support_agent import DecisionSupportAgent
                DecisionSupportAgent.invalidate_decision_support(dataset_id)
                ds_res = DecisionSupportAgent.evaluate_dataset(
                    dataset_id,
                    owner_uid,
                    save_to_db=True,
                )
                res["decision_support"] = ds_res
            except Exception as ds_err:
                print(f"[Social Controller Re-evaluate DS Warning] {ds_err}")

        return jsonify({
            "status": "success" if res["success"] else "error",
            "message": res["message"],
            "data": res
        }), 200 if res["success"] else 500

    except PermissionError as pe:
        return jsonify({
            "status": "error",
            "message": str(pe)
        }), 403
    except Exception as e:
        print(f"[Social Controller Analyze Error] {e}")
        return jsonify({
            "status": "error",
            "message": "Có lỗi xảy ra trong quá trình AI phân tích dữ liệu."
        }), 500


@social_bp.route('/datasets/<int:dataset_id>/analysis-result', methods=['GET'])
def get_analysis_result_endpoint(dataset_id):
    """
    API Lấy kết quả thống kê phân tích cảm xúc (SentimentResults)
    và phân loại chủ đề (TopicResults) của một dataset.
    Kiểm tra quyền sở hữu người dùng.
    """
    try:
        user_id = _get_current_user_id()

        # Kiểm tra tồn tại & quyền sở hữu
        dataset = db.get_social_dataset_by_id(dataset_id, user_id)
        if not dataset and _is_admin(user_id):
            dataset = db.get_social_dataset_by_id(dataset_id, None)

        if not dataset:
            return jsonify({
                "status": "error",
                "message": "Bạn không có quyền truy cập hoặc bộ dữ liệu không tồn tại."
            }), 403

        sentiment_stats = db.get_sentiment_results_by_dataset(dataset_id)
        topic_stats = db.get_topic_results_by_dataset(dataset_id)

        return jsonify({
            "status": "success",
            "dataset": dataset,
            "sentiment_results": sentiment_stats,
            "topic_results": topic_stats
        }), 200

    except Exception as e:
        print(f"[Social Controller Get Analysis Result Error] {e}")
        return jsonify({
            "status": "error",
            "message": "Không thể lấy kết quả phân tích dữ liệu."
        }), 500


# --- PHẦN 8: REST API PHÂN TÍCH XU HƯỚNG VÀ KHUYẾN NGHỊ (BƯỚC 4) ---

@social_bp.route('/datasets/<int:dataset_id>/analyze-trends', methods=['POST'])
def analyze_trends_endpoint(dataset_id):
    """
    API A: Phân tích xu hướng thảo luận, biến động thời gian và phát hiện rủi ro.
    Kiểm tra quyền sở hữu và trạng thái phân tích AI của Dataset.
    """
    try:
        user_id = _get_current_user_id()

        # Kiểm tra tồn tại & quyền sở hữu
        dataset = db.get_social_dataset_by_id(dataset_id, user_id)
        if not dataset and _is_admin(user_id):
            dataset = db.get_social_dataset_by_id(dataset_id, None)

        if not dataset:
            return jsonify({
                "status": "error",
                "message": "Bạn không có quyền truy cập hoặc bộ dữ liệu không tồn tại."
            }), 403

        status = dataset.get("AnalysisStatus")
        if status not in ["Analyzed", "Partial"]:
            return jsonify({
                "status": "error",
                "message": "Bộ dữ liệu chưa hoàn tất phân tích cảm xúc và chủ đề. Vui lòng chạy phân tích AI trước khi phân tích xu hướng."
            }), 400

        granularity = request.json.get("time_granularity", "Day") if request.is_json else request.args.get("granularity", "Day")

        from services.social_trend_analyzer import SocialTrendAnalyzer
        res = SocialTrendAnalyzer.analyze_trends(dataset_id, user_id, time_granularity=granularity)

        return jsonify({
            "status": "success",
            "message": "Đã hoàn thành phân tích xu hướng và tín hiệu rủi ro thành công.",
            "data": res
        }), 200

    except ValueError as ve:
        return jsonify({
            "status": "error",
            "message": str(ve)
        }), 400
    except PermissionError as pe:
        return jsonify({
            "status": "error",
            "message": str(pe)
        }), 403
    except Exception as e:
        print(f"[Social Controller Analyze Trends Error] {e}")
        return jsonify({
            "status": "error",
            "message": "Có lỗi xảy ra khi phân tích xu hướng dữ liệu."
        }), 500


@social_bp.route('/datasets/<int:dataset_id>/trends', methods=['GET'])
def get_trends_endpoint(dataset_id):
    """
    API B: Lấy kết quả phân tích xu hướng đã lưu.
    """
    try:
        user_id = _get_current_user_id()

        dataset = db.get_social_dataset_by_id(dataset_id, user_id)
        if not dataset and _is_admin(user_id):
            dataset = db.get_social_dataset_by_id(dataset_id, None)

        if not dataset:
            return jsonify({
                "status": "error",
                "message": "Bạn không có quyền truy cập hoặc bộ dữ liệu không tồn tại."
            }), 403

        sentiment_stats = db.get_sentiment_results_by_dataset(dataset_id)
        trend_record = db.get_social_trend_results(dataset_id)

        # Nếu dữ liệu phân tích cảm xúc AI mới hơn thời điểm phân tích xu hướng -> Cập nhật xu hướng mới nhất
        if trend_record and sentiment_stats and sentiment_stats.get("AnalyzedAt"):
            if trend_record.get("AnalyzedAt") and trend_record["AnalyzedAt"] < sentiment_stats["AnalyzedAt"]:
                from services.social_trend_analyzer import SocialTrendAnalyzer
                granularity = trend_record.get("TimeGranularity", "Day")
                SocialTrendAnalyzer.analyze_trends(dataset_id, user_id, time_granularity=granularity)
                trend_record = db.get_social_trend_results(dataset_id)

        if not trend_record:
            return jsonify({
                "status": "error",
                "message": "Chưa có dữ liệu phân tích xu hướng cho bộ dữ liệu này. Vui lòng gọi API phân tích xu hướng trước."
            }), 404

        import json
        return jsonify({
            "status": "success",
            "dataset": dataset,
            "trend_results": {
                "time_granularity": trend_record["TimeGranularity"],
                "time_stats": json.loads(trend_record["TimeStatsJSON"]) if trend_record["TimeStatsJSON"] else {},
                "top_topics": json.loads(trend_record["TopTopicsJSON"]) if trend_record["TopTopicsJSON"] else [],
                "risk_signals": json.loads(trend_record["RiskSignalsJSON"]) if trend_record["RiskSignalsJSON"] else [],
                "analyzed_at": trend_record["AnalyzedAt"].strftime("%Y-%m-%d %H:%M:%S") if trend_record["AnalyzedAt"] else None
            }
        }), 200

    except Exception as e:
        print(f"[Social Controller Get Trends Error] {e}")
        return jsonify({
            "status": "error",
            "message": "Không thể lấy kết quả phân tích xu hướng."
        }), 500


@social_bp.route('/datasets/<int:dataset_id>/generate-recommendations', methods=['POST'])
def generate_recommendations_endpoint(dataset_id):
    """
    API C: Gọi Gemini AI sinh các khuyến nghị hành động chiến lược cho doanh nghiệp giáo dục.
    """
    try:
        user_id = _get_current_user_id()

        dataset = db.get_social_dataset_by_id(dataset_id, user_id)
        if not dataset and _is_admin(user_id):
            dataset = db.get_social_dataset_by_id(dataset_id, None)

        if not dataset:
            return jsonify({
                "status": "error",
                "message": "Bạn không có quyền truy cập hoặc bộ dữ liệu không tồn tại."
            }), 403

        status = dataset.get("AnalysisStatus")
        if status not in ["Analyzed", "Partial"]:
            return jsonify({
                "status": "error",
                "message": "Bộ dữ liệu chưa hoàn tất phân tích AI. Vui lòng thực hiện phân tích cảm xúc và chủ đề trước."
            }), 400

        from services.social_recommendation_service import SocialRecommendationService

        # DS-HIGH-01: Ngăn việc gọi Gemini API ngoài ý muốn trong giai đoạn hiện tại.
        # Mặc định sử dụng chế độ Decision Support (use_gemini=False), trừ khi request yêu cầu rõ use_gemini=True.
        use_gemini = False
        if request.is_json and request.json:
            use_gemini = bool(request.json.get("use_gemini", False))
        elif request.args.get("use_gemini"):
            use_gemini = request.args.get("use_gemini", "").lower() in ["true", "1"]

        try:
            res = SocialRecommendationService.generate_recommendations(dataset_id, user_id, use_gemini=use_gemini)
        except Exception as ai_err:
            print(f"[Social Controller] Gemini API không khả dụng hoặc gặp lỗi ({ai_err}), chuyển sang DecisionSupportAgent...")
            from services.decision_support_agent import DecisionSupportAgent
            d_res = DecisionSupportAgent.evaluate_dataset(dataset_id, user_id, save_to_db=True)
            res = {
                "success": True,
                "dataset_id": dataset_id,
                "total_recommendations": d_res["recommendations_count"],
                "recommendations": DecisionSupportAgent.to_legacy_recommendations(d_res),
                "decision_support": d_res
            }

        return jsonify({
            "status": "success",
            "message": f"Đã sinh {res['total_recommendations']} khuyến nghị hành động thành công.",
            "data": res
        }), 200

    except ValueError as ve:
        return jsonify({
            "status": "error",
            "message": str(ve)
        }), 400
    except PermissionError as pe:
        return jsonify({
            "status": "error",
            "message": str(pe)
        }), 403
    except Exception as e:
        print(f"[Social Controller Generate Recommendations Error] {e}")
        return jsonify({
            "status": "error",
            "message": "Có lỗi xảy ra khi gọi sinh khuyến nghị chiến lược."
        }), 500


@social_bp.route('/datasets/<int:dataset_id>/recommendations', methods=['GET'])
def get_recommendations_endpoint(dataset_id):
    """
    API D: Lấy danh sách khuyến nghị chiến lược đã lưu của Dataset.
    """
    try:
        user_id = _get_current_user_id()

        dataset = db.get_social_dataset_by_id(dataset_id, user_id)
        if not dataset and _is_admin(user_id):
            dataset = db.get_social_dataset_by_id(dataset_id, None)

        if not dataset:
            return jsonify({
                "status": "error",
                "message": "Bạn không có quyền truy cập hoặc bộ dữ liệu không tồn tại."
            }), 403

        recs = db.get_social_recommendations(dataset_id)
        return jsonify({
            "status": "success",
            "dataset": dataset,
            "total_recommendations": len(recs),
            "recommendations": recs
        }), 200

    except Exception as e:
        print(f"[Social Controller Get Recommendations Error] {e}")
        return jsonify({
            "status": "error",
            "message": "Không thể lấy danh sách khuyến nghị."
        }), 500


@social_bp.route('/datasets/<int:dataset_id>/decision-support', methods=['GET', 'POST'])
def decision_support_endpoint(dataset_id):
    """
    API E: Decision Support Agent — Hỗ trợ ra quyết định phân tầng chuyên sâu
    (Facts, Inferences, Proposals, Rationale, Evidence Citations, Needs Human Confirmation)
    cho doanh nghiệp giáo dục, không phụ thuộc vào Gemini API trả phí.
    """
    try:
        user_id = _get_current_user_id()

        dataset = db.get_social_dataset_by_id(dataset_id, user_id)
        if not dataset and _is_admin(user_id):
            dataset = db.get_social_dataset_by_id(dataset_id, None)

        if not dataset:
            return jsonify({
                "status": "error",
                "message": "Bạn không có quyền truy cập hoặc bộ dữ liệu không tồn tại."
            }), 403

        status = dataset.get("AnalysisStatus")
        if status not in ["Analyzed", "Partial"]:
            return jsonify({
                "status": "error",
                "message": "Bộ dữ liệu chưa hoàn tất phân tích AI. Vui lòng phân tích cảm xúc và chủ đề trước."
            }), 400

        prior_dataset_id = None
        if request.is_json and request.json:
            prior_dataset_id = request.json.get("prior_dataset_id")
        elif request.args.get("prior_dataset_id"):
            try:
                prior_dataset_id = int(request.args.get("prior_dataset_id"))
            except ValueError:
                prior_dataset_id = None

        from services.decision_support_agent import DecisionSupportAgent

        # DS-MED-01: Tách biệt hoàn toàn hành vi GET và POST
        if request.method == 'GET':
            # GET: Chế độ ĐỌC (Read-Only) — Tuyệt đối không xóa hoặc ghi CSDL
            res = DecisionSupportAgent.get_decision_support(dataset_id, user_id=user_id, prior_dataset_id=prior_dataset_id)
            return jsonify({
                "status": "success",
                "message": f"Truy xuất thành công {res['recommendations_count']} quyết định ({res['requires_human_review_count']} cần người duyệt).",
                "data": res
            }), 200
        else:
            # POST: Chế độ TÍNH TOÁN & LƯU (save_to_db=True)
            res = DecisionSupportAgent.evaluate_dataset(dataset_id, user_id, prior_dataset_id=prior_dataset_id, save_to_db=True)
            return jsonify({
                "status": "success",
                "message": f"Đã sinh {res['recommendations_count']} quyết định ({res['requires_human_review_count']} cần người duyệt).",
                "data": res
            }), 200


    except ValueError as ve:
        return jsonify({
            "status": "error",
            "message": str(ve)
        }), 400
    except PermissionError as pe:
        return jsonify({
            "status": "error",
            "message": str(pe)
        }), 403
    except Exception as e:
        print(f"[Social Controller Decision Support Error] {e}")
        return jsonify({
            "status": "error",
            "message": "Có lỗi xảy ra khi thực hiện phân tích hỗ trợ ra quyết định."
        }), 500


@social_bp.route('/datasets/<int:dataset_id>/executive-brief', methods=['GET'])
def executive_brief_endpoint(dataset_id):
    """
    API: Xuất Báo Cáo Lãnh Đạo Ban Giám Hiệu (Executive Briefing Report)
    Tổng hợp chỉ số lắng nghe MXH, phân cấp khủng hoảng, phân bổ phòng ban và ma trận điều phối hành động.
    """
    try:
        user_id = _get_current_user_id()
        if not user_id:
            return jsonify({"status": "error", "message": "Vui lòng đăng nhập."}), 401

        from services.decision_support_agent import DecisionSupportAgent
        brief = DecisionSupportAgent.build_executive_brief(dataset_id, user_id=user_id)
        return jsonify({
            "status": "success",
            "message": "Tạo báo cáo lãnh đạo Ban Giám Hiệu thành công.",
            "data": brief
        }), 200
    except PermissionError as pe:
        return jsonify({"status": "error", "message": str(pe)}), 403
    except Exception as e:
        print(f"[Executive Brief Error] {e}")
        return jsonify({"status": "error", "message": f"Lỗi tạo báo cáo lãnh đạo: {str(e)}"}), 500


@social_bp.route('/recommendations/<int:rec_id>/status', methods=['POST'])
def update_recommendation_status_endpoint(rec_id):
    """
    Cập nhật trạng thái xử lý khuyến nghị của phòng ban (Closed-Loop Workflow).
    Body JSON: {"status": "InProgress" | "Resolved" | "Proposed", "department": "..."}
    """
    try:
        user_id = _get_current_user_id()
        data = request.get_json() or {}
        new_status = data.get("status")
        department = data.get("department")
        if not new_status:
            return jsonify({"status": "error", "message": "Thiếu trạng thái 'status'."}), 400

        ok = db.update_social_recommendation_status(rec_id, new_status, department)
        if not ok:
            return jsonify({"status": "error", "message": "Không thể cập nhật trạng thái khuyến nghị."}), 500

        status_text = {
            "Proposed": "Đề xuất mới",
            "InProgress": "Đang xử lý",
            "Resolved": "Đã hoàn thành"
        }.get(new_status, new_status)

        return jsonify({
            "status": "success",
            "message": f"Nhiệm vụ #{rec_id} đã chuyển sang trạng thái: '{status_text}'.",
            "data": {"recommendation_id": rec_id, "status": new_status, "department": department}
        }), 200
    except Exception as e:
        print(f"[Update Recommendation Status Error] {e}")
        return jsonify({"status": "error", "message": str(e)}), 500

@social_bp.route('/recommendations/<int:rec_id>/dispatch', methods=['POST'])
def dispatch_recommendation_endpoint(rec_id):
    """
    Phát lệnh điều phối nhiệm vụ tới phòng ban chuyên trách (Closed-Loop Action Dispatch).
    Body JSON: {
        "department": "Phòng Đào tạo - Khảo thí",
        "recipient": "Trưởng phòng Đào tạo",
        "ticket_code": "TCK-DT-001",
        "notes": "Chỉ đạo từ Ban Giám hiệu..."
    }
    """
    try:
        user_id = _get_current_user_id()
        data = request.get_json() or {}
        department = (data.get("department") or "").strip()
        if not department:
            return jsonify({
                "status": "error",
                "message": "Vui lòng chọn đơn vị/phòng ban tiếp nhận xử lý hợp lệ."
            }), 400

        recipient = data.get("recipient", "Trưởng đơn vị")
        ticket_code = data.get("ticket_code")
        notes = data.get("notes", "")
        evidence_snippet = data.get("evidence_snippet")
        draft_summary = data.get("draft_summary")
        sla = data.get("sla")

        if not ticket_code:
            import random
            ticket_code = f"TCK-{rec_id}-{random.randint(100, 999)}"

        res = db.dispatch_social_recommendation(
            recommendation_id=rec_id,
            target_department=department,
            recipient=recipient,
            ticket_code=ticket_code,
            notes=notes,
            user_id=user_id,
            evidence_snippet=evidence_snippet,
            draft_summary=draft_summary,
            sla=sla,
        )

        if not res.get("success"):
            return jsonify({
                "status": "error",
                "message": f"Không thể phát lệnh điều phối: {res.get('error', 'Lỗi không xác định')}"
            }), 500

        appr_suffix = f" (Phiếu kiểm duyệt #{res['approval_id']})" if res.get("approval_id") else ""
        return jsonify({
            "status": "success",
            "message": f"Đã phát lệnh điều phối {ticket_code} tới {department} và chuyển sang Kiểm duyệt Hành động AI{appr_suffix}!",
            "data": res
        }), 200

    except Exception as e:
        print(f"[Dispatch Endpoint Error] {e}")
        return jsonify({"status": "error", "message": str(e)}), 500

@social_bp.route('/playground/analyze', methods=['POST'])
def playground_analyze_endpoint():
    """
    API Live AI Playground: Thử nghiệm phân tích tức thì 1 bình luận / phản ánh từ người học.
    Body JSON: {"text": "Nội dung phản ánh..."}
    """
    try:
        data = request.get_json() or {}
        text = data.get("text", "").strip()
        if not text:
            return jsonify({
                "status": "error",
                "message": "Nội dung phản ánh không được để trống."
            }), 400

        from services.live_playground_service import LivePlaygroundService
        result = LivePlaygroundService.analyze_live_comment(text)

        return jsonify({
            "status": "success",
            "message": "AI Agent đã hoàn tất thẩm định phản ánh thời gian thực.",
            "data": result
        }), 200

    except Exception as e:
        print(f"[Playground Analyze Error] {e}")
        return jsonify({"status": "error", "message": str(e)}), 500


# ==============================================================================
# LIVE SOURCE CONNECTORS: TỰ ĐỘNG KÉO DỮ LIỆU QUA LINK / TỪ KHÓA (0 VNĐ)
# ==============================================================================

def _authorize_connector(connector_id: int, user_id: int):
    """Kiểm tra tồn tại và quyền sở hữu/Admin đối với Live Source Connector."""
    conn = db.get_social_source_connector_by_id(connector_id, include_secrets=False)
    if not conn:
        return None, (jsonify({"status": "error", "message": f"Không tìm thấy nguồn dữ liệu #{connector_id}."}), 404)
    if conn.get("UserID") != user_id and not _is_admin(user_id):
        return None, (jsonify({"status": "error", "message": "Bạn không có quyền thao tác trên nguồn dữ liệu này."}), 403)
    return conn, None


@social_bp.route('/live-sources/fetch', methods=['POST'])
def fetch_live_source_endpoint():
    """
    Kéo dữ liệu trực tiếp từ YouTube, Google News RSS, TikTok hoặc Facebook,
    chuẩn hóa JSON -> tạo IngestionJob -> chạy Full Social Pipeline.
    """
    api_key = ""
    apify_token = ""
    try:
        user_id = _get_current_user_id()
        data = request.get_json() or {}

        platform_type = (data.get("platform_type") or "").strip()
        source_target = (data.get("source_target") or "").strip()
        connector_name = (data.get("connector_name") or "").strip() or None
        api_key = (data.get("api_key") or "").strip()
        apify_token = (data.get("apify_token") or "").strip()
        apify_actor_id = (data.get("apify_actor_id") or "").strip()
        save_connector = bool(data.get("save_connector", True))

        try:
            schedule_interval = max(0, int(data.get("schedule_interval_minutes") or 0))
        except (TypeError, ValueError):
            schedule_interval = 0

        try:
            max_items = max(1, min(200, int(data.get("max_items") or 50)))
        except (TypeError, ValueError):
            max_items = 50

        config = {}
        if api_key:
            config["api_key"] = api_key
        if apify_token:
            config["apify_token"] = apify_token
        if apify_actor_id:
            config["apify_actor_id"] = apify_actor_id

        from services.live_social_connector import LiveSocialConnector
        result = LiveSocialConnector.fetch_and_ingest(
            user_id=user_id,
            platform_type=platform_type,
            source_target=source_target,
            connector_name=connector_name,
            config=config,
            schedule_interval_minutes=schedule_interval,
            save_connector=save_connector,
            max_items=max_items,
        )

        connector_info = None
        if result.get("connector_id"):
            connector_info = db.get_social_source_connector_by_id(result["connector_id"], include_secrets=False)

        return jsonify({
            "status": "success",
            "message": result.get("message", "Đã thu thập và phân tích dữ liệu nguồn trực tiếp thành công."),
            "data": {
                **result,
                "connector": connector_info,
            },
        }), 200

    except ValueError as ve:
        from services.live_social_connector import _mask_secrets
        return jsonify({
            "status": "error",
            "message": _mask_secrets(str(ve), [api_key, apify_token]),
        }), 400
    except Exception as e:
        from services.live_social_connector import _mask_secrets
        safe_msg = _mask_secrets(str(e), [api_key, apify_token])
        print(f"[LiveSource Fetch Error] {safe_msg}")
        return jsonify({"status": "error", "message": safe_msg}), 500


@social_bp.route('/live-sources/stream-fetch', methods=['GET', 'POST'])
def stream_fetch_live_source_endpoint():
    """
    Streaming SSE: Đọc link/từ khóa mới và trực quan hóa từng hành động của AI Agent theo thời gian thực.
    """
    user_id = _get_current_user_id()
    if request.method == 'POST':
        data = request.get_json(silent=True) or request.form or {}
    else:
        data = request.args

    platform_type = (data.get("platform_type") or "").strip()
    source_target = (data.get("source_target") or "").strip()
    connector_name = (data.get("connector_name") or "").strip() or None
    api_key = (data.get("api_key") or "").strip()
    apify_token = (data.get("apify_token") or "").strip()
    apify_actor_id = (data.get("apify_actor_id") or "").strip()
    save_connector = str(data.get("save_connector", "true")).lower() in ("true", "1", "yes")
    visual_browser = str(data.get("visual_browser", "true")).lower() in ("true", "1", "yes")
    analysis_mode = (data.get("analysis_mode") or "gemini").strip().lower()

    try:
        schedule_interval = max(0, int(data.get("schedule_interval_minutes") or 0))
    except (TypeError, ValueError):
        schedule_interval = 0

    try:
        max_items = max(1, min(200, int(data.get("max_items") or 50)))
    except (TypeError, ValueError):
        max_items = 50

    config = {}
    if api_key:
        config["api_key"] = api_key
    if apify_token:
        config["apify_token"] = apify_token
    if apify_actor_id:
        config["apify_actor_id"] = apify_actor_id

    from services.live_social_connector import LiveSocialConnector

    def event_stream():
        for event in LiveSocialConnector.stream_fetch_and_ingest(
            user_id=user_id,
            platform_type=platform_type,
            source_target=source_target,
            connector_name=connector_name,
            config=config,
            schedule_interval_minutes=schedule_interval,
            save_connector=save_connector,
            max_items=max_items,
            visual_browser=visual_browser,
            analysis_mode=analysis_mode,
        ):
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    return Response(
        stream_with_context(event_stream()),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        }
    )


@social_bp.route('/live-sources/<int:connector_id>/stream-run', methods=['GET', 'POST'])
def stream_run_live_source_endpoint(connector_id: int):
    """
    Streaming SSE: Kích hoạt quét lại Live Source Connector đã lưu và phát stream log hành động trực tiếp.
    """
    user_id = _get_current_user_id()
    _, err_resp = _authorize_connector(connector_id, user_id)
    if err_resp:
        return err_resp

    if request.method == 'POST':
        data = request.get_json(silent=True) or request.form or {}
    else:
        data = request.args
    visual_browser = str(data.get("visual_browser", "true")).lower() in ("true", "1", "yes")
    analysis_mode = (data.get("analysis_mode") or "gemini").strip().lower()

    from services.live_social_connector import LiveSocialConnector

    def event_stream():
        for event in LiveSocialConnector.stream_run_saved_connector(
            connector_id,
            actor_user_id=user_id,
            visual_browser=visual_browser,
            analysis_mode=analysis_mode,
        ):
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    return Response(
        stream_with_context(event_stream()),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        }
    )


@social_bp.route('/live-sources', methods=['GET'])
def list_live_sources_endpoint():
    """Liệt kê danh sách Live Source Connectors đã lưu (luôn ẩn API Key/Token)."""
    try:
        user_id = _get_current_user_id()
        filter_uid = None if _is_admin(user_id) else user_id
        connectors = db.get_social_source_connectors(user_id=filter_uid, include_secrets=False)
        return jsonify({
            "status": "success",
            "data": {
                "connectors": connectors,
                "total": len(connectors),
            },
        }), 200
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


@social_bp.route('/live-sources/<int:connector_id>/run', methods=['POST'])
def run_live_source_endpoint(connector_id: int):
    """Kích hoạt quét lại ngay một Live Source Connector đã lưu."""
    try:
        user_id = _get_current_user_id()
        _, err_resp = _authorize_connector(connector_id, user_id)
        if err_resp:
            return err_resp

        from services.live_social_connector import LiveSocialConnector
        result = LiveSocialConnector.run_saved_connector(connector_id, actor_user_id=user_id)
        updated_conn = db.get_social_source_connector_by_id(connector_id, include_secrets=False)

        return jsonify({
            "status": "success",
            "message": result.get("message", "Đã quét lại nguồn dữ liệu thành công."),
            "data": {
                **result,
                "connector": updated_conn,
            },
        }), 200
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 400
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


@social_bp.route('/live-sources/<int:connector_id>/toggle', methods=['POST'])
def toggle_live_source_endpoint(connector_id: int):
    """Bật/tắt trạng thái hoặc cập nhật chu kỳ quét tự động cho Live Source Connector."""
    try:
        user_id = _get_current_user_id()
        conn, err_resp = _authorize_connector(connector_id, user_id)
        if err_resp:
            return err_resp

        data = request.get_json(silent=True) or {}
        if "is_active" in data and data["is_active"] is not None:
            is_active = bool(data["is_active"])
        else:
            is_active = not bool(conn.get("IsActive"))

        schedule_interval = None
        if "schedule_interval_minutes" in data and data["schedule_interval_minutes"] is not None:
            schedule_interval = max(0, int(data["schedule_interval_minutes"]))

        db.update_social_source_connector_schedule(
            connector_id,
            schedule_interval_minutes=schedule_interval,
            is_active=is_active,
        )
        updated = db.get_social_source_connector_by_id(connector_id, include_secrets=False)
        return jsonify({
            "status": "success",
            "message": "Đã cập nhật trạng thái lịch quét nguồn dữ liệu.",
            "data": {"connector": updated},
        }), 200
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


@social_bp.route('/live-sources/<int:connector_id>', methods=['DELETE'])
def delete_live_source_endpoint(connector_id: int):
    """Xóa cấu hình Live Source Connector."""
    try:
        user_id = _get_current_user_id()
        _, err_resp = _authorize_connector(connector_id, user_id)
        if err_resp:
            return err_resp

        deleted = db.delete_social_source_connector(connector_id)
        if not deleted:
            return jsonify({"status": "error", "message": "Không thể xóa nguồn dữ liệu này."}), 500

        return jsonify({
            "status": "success",
            "message": f"Đã xóa cấu hình nguồn dữ liệu #{connector_id}.",
        }), 200
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


# =========================================================================
# KẾT NỐI YOUTUBE OAUTH 2.0 CHO CHỨC NĂNG TRẢ LỜI TRỰC TIẾP BÌNH LUẬN
# =========================================================================

@social_bp.route('/oauth/youtube/start', methods=['GET'])
def youtube_oauth_start():
    """Khởi tạo luồng OAuth 2.0 cấp quyền youtube.force-ssl để Agent trả lời trực tiếp bình luận YouTube (Chỉ Admin)."""
    import secrets
    from urllib.parse import urlencode
    from dotenv import load_dotenv
    from flask import redirect, url_for
    from services.approval_service import ApprovalService

    load_dotenv(override=True)
    user_id = _get_current_user_id()
    if not user_id or not ApprovalService.is_system_admin(user_id):
        return jsonify({"status": "error", "message": "Chỉ Quản trị viên hệ thống mới được kết nối kênh YouTube OAuth."}), 403

    client_id = (os.getenv("GOOGLE_CLIENT_ID") or "").strip()
    client_secret = (os.getenv("GOOGLE_CLIENT_SECRET") or "").strip()
    if not client_id or not client_secret:
        return jsonify({
            "status": "error",
            "message": "Thiếu GOOGLE_CLIENT_ID hoặc GOOGLE_CLIENT_SECRET trong file .env để kích hoạt YouTube OAuth 2.0.",
        }), 400

    state = secrets.token_urlsafe(24)
    session["youtube_oauth_state"] = state
    redirect_uri = url_for("social.youtube_oauth_callback", _external=True)

    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "https://www.googleapis.com/auth/youtube.force-ssl",
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
    }
    return redirect(f"https://accounts.google.com/o/oauth2/v2/auth?{urlencode(params)}")


@social_bp.route('/oauth/youtube/callback', methods=['GET'])
def youtube_oauth_callback():
    """Nhận authorization code từ Google OAuth, đổi lấy refresh_token và lưu an toàn vào SystemConfigs."""
    import requests as http_requests
    from dotenv import load_dotenv
    from flask import redirect, url_for
    from services.approval_service import ApprovalService

    load_dotenv(override=True)
    user_id = _get_current_user_id()
    if not user_id or not ApprovalService.is_system_admin(user_id):
        return jsonify({"status": "error", "message": "Không có quyền hoàn tất kết nối YouTube OAuth."}), 403

    expected_state = session.pop("youtube_oauth_state", None)
    incoming_state = request.args.get("state")
    if not expected_state or incoming_state != expected_state:
        return jsonify({"status": "error", "message": "Tham số state OAuth không hợp lệ (chống CSRF)."}), 400

    error_param = request.args.get("error")
    if error_param:
        return redirect(url_for("agent_ui.dashboard", youtube_oauth_error=error_param))

    code = (request.args.get("code") or "").strip()
    if not code:
        return jsonify({"status": "error", "message": "Thiếu mã ủy quyền (authorization code) từ Google."}), 400

    client_id = (os.getenv("GOOGLE_CLIENT_ID") or "").strip()
    client_secret = (os.getenv("GOOGLE_CLIENT_SECRET") or "").strip()
    redirect_uri = url_for("social.youtube_oauth_callback", _external=True)

    token_resp = http_requests.post(
        "https://oauth2.googleapis.com/token",
        data={
            "code": code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        },
        timeout=20,
    )
    if token_resp.status_code != 200:
        return jsonify({
            "status": "error",
            "message": f"Đổi mã OAuth YouTube thất bại (HTTP {token_resp.status_code}).",
        }), 502

    token_data = token_resp.json()
    access_token = (token_data.get("access_token") or "").strip()
    refresh_token = (token_data.get("refresh_token") or "").strip()

    if access_token:
        db.set_system_config_value("YOUTUBE_OAUTH_ACCESS_TOKEN", access_token)
    if refresh_token:
        db.set_system_config_value("YOUTUBE_OAUTH_REFRESH_TOKEN", refresh_token)

    channel_title = ""
    if access_token:
        try:
            ch_resp = http_requests.get(
                "https://www.googleapis.com/youtube/v3/channels",
                params={"part": "snippet", "mine": "true"},
                headers={"Authorization": f"Bearer {access_token}"},
                timeout=15,
            )
            if ch_resp.status_code == 200:
                ch_items = ch_resp.json().get("items") or []
                if ch_items:
                    channel_title = ch_items[0].get("snippet", {}).get("title") or ""
                    db.set_system_config_value("YOUTUBE_CHANNEL_TITLE", channel_title)
        except Exception:
            pass

    db.log_audit_action(
        actor_id=user_id,
        department_id=None,
        action_name="ConnectYouTubeOAuth",
        target_entity="SystemConfigs",
        target_id="YOUTUBE_OAUTH_REFRESH_TOKEN",
        details={"channel_title": channel_title, "has_refresh_token": bool(refresh_token)},
        ip_address=request.remote_addr,
        status="Success",
    )
    return redirect(url_for("agent_ui.dashboard", youtube_connected="1"))


# =========================================================================
# TRUNG TÂM VẬN HÀNH FACEBOOK FANPAGE CHÍNH CHỦ (OWNED-CHANNEL AI AGENT)
# =========================================================================

@social_bp.route('/facebook/status', methods=['GET'])
def facebook_page_status_endpoint():
    """Trả về trạng thái kết nối & chính sách tự chủ 3 cấp của Facebook Fanpage (không lộ token)."""
    try:
        from services.facebook_page_agent import FacebookPageAgent
        return jsonify({"status": "success", "data": FacebookPageAgent.get_status()}), 200
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


@social_bp.route('/facebook/config', methods=['POST'])
def facebook_page_save_config_endpoint():
    """Lưu cấu hình Facebook Fanpage (Page Access Token, Page ID, App ID/Secret, Verify Token - Chỉ Admin)."""
    try:
        user_id = _get_current_user_id()
        payload = request.get_json(silent=True) or {}
        from services.facebook_page_agent import FacebookPageAgent

        status_data = FacebookPageAgent.save_configuration(
            actor_id=user_id,
            page_access_token=payload.get("page_access_token"),
            page_id=payload.get("page_id"),
            app_id=payload.get("app_id"),
            app_secret=payload.get("app_secret"),
            webhook_verify_token=payload.get("webhook_verify_token"),
            client_ip=request.remote_addr,
        )
        return jsonify({
            "status": "success",
            "message": "Đã lưu cấu hình Facebook Fanpage Agent thành công!",
            "data": status_data,
        }), 200
    except PermissionError as pe:
        return jsonify({"status": "error", "message": str(pe)}), 403
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 400
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


@social_bp.route('/facebook/test-connection', methods=['POST'])
def facebook_page_test_connection_endpoint():
    """Kiểm tra kết nối trực tiếp tới Meta Graph API v21.0 và tự nhận diện tên Fanpage."""
    try:
        user_id = _get_current_user_id()
        if not _is_admin(user_id):
            return jsonify({"status": "error", "message": "Chỉ Quản trị viên hệ thống mới được kiểm tra kết nối Fanpage."}), 403

        payload = request.get_json(silent=True) or {}
        from services.facebook_page_agent import FacebookPageAgent
        info = FacebookPageAgent.test_connection(
            page_access_token=payload.get("page_access_token"),
            page_id=payload.get("page_id"),
        )
        return jsonify({
            "status": "success",
            "message": f"Kết nối thành công tới Fanpage: {info.get('page_name') or info.get('page_id')}!",
            "data": info,
        }), 200
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 400
    except RuntimeError as re_err:
        return jsonify({"status": "error", "message": str(re_err)}), 502
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


@social_bp.route('/facebook/exchange-token', methods=['POST'])
def facebook_page_exchange_token_endpoint():
    """Đổi Short-Lived Token sang Long-Lived / Permanent Page Access Token (Chỉ Admin)."""
    try:
        user_id = _get_current_user_id()
        payload = request.get_json(silent=True) or {}
        from services.facebook_page_agent import FacebookPageAgent
        res = FacebookPageAgent.exchange_long_lived_token(
            actor_id=user_id,
            short_lived_token=payload.get("short_lived_token"),
            app_id=payload.get("app_id"),
            app_secret=payload.get("app_secret"),
            target_page_id=payload.get("page_id"),
            client_ip=request.remote_addr,
        )
        return jsonify({"status": "success", "message": res.get("message"), "data": res}), 200
    except PermissionError as pe:
        return jsonify({"status": "error", "message": str(pe)}), 403
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 400
    except RuntimeError as re_err:
        return jsonify({"status": "error", "message": str(re_err)}), 502
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


@social_bp.route('/facebook/auto-reply-policy', methods=['POST'])
def facebook_page_auto_reply_policy_endpoint():
    """Bật/Tắt chế độ Tự động trả lời an toàn cho Cấp 1 - Xanh (Chỉ Admin)."""
    try:
        user_id = _get_current_user_id()
        payload = request.get_json(silent=True) or {}
        enabled = bool(payload.get("enabled", False))
        from services.facebook_page_agent import FacebookPageAgent
        new_state = FacebookPageAgent.set_auto_reply_level1(
            enabled=enabled,
            actor_id=user_id,
            client_ip=request.remote_addr,
        )
        msg = (
            "Đã BẬT chế độ Tự động trả lời Cấp 1 - Xanh (có PII Guardrail; Cấp 2 & Cấp 3 vẫn khóa duyệt 4 mắt)."
            if new_state
            else "Đã TẮT chế độ Tự động trả lời Cấp 1 — mọi bình luận sẽ đi qua bước duyệt 4 mắt."
        )
        return jsonify({
            "status": "success",
            "message": msg,
            "data": {"auto_reply_level1_enabled": new_state},
        }), 200
    except PermissionError as pe:
        return jsonify({"status": "error", "message": str(pe)}), 403
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


@social_bp.route('/facebook/sync', methods=['POST'])
def facebook_page_direct_sync_endpoint():
    """
    Đồng bộ trực tiếp bài viết & bình luận từ Facebook Fanpage chính chủ (0 VNĐ qua Meta Graph API),
    chạy trọn 4 bước phân tích AI + điều phối 3 cấp rủi ro (Safe Auto-Reply Cấp 1 nếu đang BẬT).
    """
    try:
        user_id = _get_current_user_id()
        payload = request.get_json(silent=True) or {}
        max_items = int(payload.get("max_items") or 50)
        dry_run = bool(payload.get("dry_run", False))
        save_connector = bool(payload.get("save_connector", False))
        schedule_minutes = int(payload.get("schedule_interval_minutes") or 0)

        from services.live_social_connector import LiveSocialConnector
        from services.facebook_page_agent import FacebookPageAgent

        ingest_res = LiveSocialConnector.fetch_and_ingest(
            user_id=user_id,
            platform_type="Facebook",
            source_target="own_page",
            connector_name=payload.get("connector_name") or "Facebook Fanpage Chính Chủ",
            config={"use_graph_api": True},
            schedule_interval_minutes=schedule_minutes,
            save_connector=save_connector,
            max_items=max_items,
            visual_browser=False,
        )

        dataset_id = ingest_res.get("dataset_id")
        autonomy_summary = None
        pruned_old_syncs = None
        if dataset_id:
            autonomy_summary = FacebookPageAgent.orchestrate_dataset_autonomy(
                dataset_id=int(dataset_id),
                actor_id=user_id,
                dry_run=dry_run,
                client_ip=request.remote_addr,
            )
            pruned_old_syncs = FacebookPageAgent.prune_redundant_previous_syncs(int(dataset_id))

        return jsonify({
            "status": "success",
            "message": "Đồng bộ trực tiếp Facebook Fanpage và phân tầng tự chủ 3 cấp hoàn tất!",
            "data": {
                **ingest_res,
                "autonomy_summary": autonomy_summary,
                "pruned_old_syncs": pruned_old_syncs,
            },
        }), 200
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 400
    except RuntimeError as re_err:
        return jsonify({"status": "error", "message": str(re_err)}), 502
    except Exception as e:
        return jsonify({"status": "error", "message": f"Lỗi đồng bộ Facebook Fanpage: {str(e)}"}), 500


@social_bp.route('/facebook/comments/<path:external_comment_id>/hide', methods=['POST'])
def facebook_page_hide_comment_endpoint(external_comment_id):
    """Ẩn hoặc hiện lại một bình luận độc hại/spam trực tiếp trên Facebook Fanpage (Crisis Shield Cấp 3)."""
    try:
        user_id = _get_current_user_id()
        payload = request.get_json(silent=True) or {}
        is_hidden = bool(payload.get("is_hidden", True))
        reason = (payload.get("reason") or "Lá chắn khủng hoảng Cấp 3 / Spam độc hại").strip()
        dry_run = bool(payload.get("dry_run", False))

        from services.facebook_page_agent import FacebookPageAgent
        res = FacebookPageAgent.hide_comment(
            external_comment_id=external_comment_id,
            actor_id=user_id,
            is_hidden=is_hidden,
            reason=reason,
            dry_run=dry_run,
            client_ip=request.remote_addr,
        )
        return jsonify({"status": "success", "message": res.get("message"), "data": res}), 200
    except PermissionError as pe:
        return jsonify({"status": "error", "message": str(pe)}), 403
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 400
    except RuntimeError as re_err:
        return jsonify({"status": "error", "message": str(re_err)}), 502
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


@social_bp.route('/webhooks/facebook', methods=['GET', 'POST'])
def facebook_page_webhook():
    """
    Endpoint Webhook chính thức cho Meta Facebook Page (Real-time Feed Comments).
    - GET: Xác minh hub.verify_token & trả hub.challenge.
    - POST: Xác thực chữ ký HMAC-SHA256 X-Hub-Signature-256 và chạy phân tầng tự chủ 3 cấp tức thì.
    """
    from services.facebook_page_agent import FacebookPageAgent

    if request.method == 'GET':
        mode = request.args.get("hub.mode")
        token = request.args.get("hub.verify_token")
        challenge = request.args.get("hub.challenge", "")
        if mode == "subscribe" and token and token == FacebookPageAgent.get_webhook_verify_token():
            return Response(challenge, status=200, mimetype="text/plain")
        return jsonify({"status": "error", "message": "Webhook verify token không hợp lệ."}), 403

    # POST: Xác thực chữ ký HMAC-SHA256 chống giả mạo request từ bên ngoài
    raw_body = request.get_data(cache=True) or b""
    sig_header = request.headers.get("X-Hub-Signature-256", "")
    if not FacebookPageAgent.verify_webhook_signature(raw_body, sig_header):
        return jsonify({"status": "error", "message": "Chữ ký X-Hub-Signature-256 không hợp lệ."}), 403

    payload = request.get_json(silent=True) or {}
    try:
        result = FacebookPageAgent.handle_webhook_payload(
            payload=payload,
            actor_id=1,
            client_ip=request.remote_addr,
        )
        return jsonify({"status": "success", "data": result}), 200
    except Exception as e:
        print(f"[Facebook Webhook Error] {e}")
        return jsonify({"status": "error", "message": "Lỗi xử lý sự kiện Facebook Webhook."}), 500



