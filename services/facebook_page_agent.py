# -*- coding: utf-8 -*-
"""
FacebookPageAgent — Dịch vụ Vận hành Trực tiếp 2 Chiều trên Facebook Fanpage Chính Chủ (Meta Graph API v21.0).

Thiết kế theo mô hình Owned-Channel AI Operations Agent với Tự chủ Phân tầng 3 Cấp Rủi ro (Risk-Tiered Autonomy):
1. Đọc trực tiếp (0 VNĐ, không cần Apify):
   - GET /{page_id}/posts kèm comments{id,from,message,created_time,like_count,is_hidden}.
   - Bảo toàn 100% ExternalPostID & ExternalCommentID chuẩn Meta Object ID.
2. Chống vòng lặp tự trả lời chính mình (Self-Reply Loop Guard):
   - Loại bỏ tuyệt đối bình luận từ chính FB_PAGE_ID và các PublishedReplyID đã xuất bản.
3. Quản lý Token bền lâu & An toàn:
   - Tự phát hiện Page ID / Page Name qua GET /me.
   - Đổi Short-Lived Token -> Long-Lived Page Access Token qua fb_exchange_token.
   - Không bao giờ trả raw token về frontend; che toàn bộ token khỏi lỗi/AuditLogs.
4. Bộ Điều phối Tự chủ Phân tầng 3 Cấp Rủi ro:
   - Cấp 1 (Xanh - Thường nhật / Khen ngợi / Hỏi thủ tục): Nếu Admin bật công tắc Safe Auto-Reply,
     Agent tự sinh câu trả lời dẫn chứng ngữ cảnh -> Quét PII -> Đăng trực tiếp lên Facebook (chống trùng Idempotency).
   - Cấp 2 (Vàng - Sự cố vận hành / CSVC / Học phí / Đào tạo): KHÓA Auto-Reply, đẩy qua vòng lặp
     Điều phối Phòng ban -> Phê duyệt 4 mắt -> Khắc phục -> Đăng trả lời sau duyệt.
   - Cấp 3 (Đỏ - Khủng hoảng pháp lý / Vu khống / Spam độc hại): KHÓA Auto-Reply, bật Báo động Đỏ BGH,
     hỗ trợ hành động Ẩn bình luận (Hide Comment: POST /{comment_id} is_hidden=true) có kiểm soát quyền.
5. Bảo mật Webhook Meta:
   - Xác thực hub.verify_token (GET) và chữ ký HMAC-SHA256 X-Hub-Signature-256 (POST).
"""

import hashlib
import hmac
import json
import os
import re
import time
from datetime import datetime
from typing import Any, Dict, List, Optional, Set, Tuple

import requests

import database as db
from services.approval_service import ApprovalService, ROLE_MANAGER
from services.decision_support_agent import (
    CRISIS_KEYWORDS_RED,
    CRISIS_KEYWORDS_YELLOW,
    DecisionSupportAgent,
)
from services.social_reply_publisher import (
    FacebookPageReplyAdapter,
    PLATFORM_FACEBOOK,
    PLATFORM_SANDBOX,
    STATUS_PUBLISH_PUBLISHED,
    SandboxReplyAdapter,
    _enforce_rate_limit,
    _mask_secret_values,
    build_reply_idempotency_key,
    scan_reply_safety,
)

GRAPH_API_VERSION = "v21.0"
GRAPH_API_BASE = f"https://graph.facebook.com/{GRAPH_API_VERSION}"

CFG_FB_PAGE_ID = "FB_PAGE_ID"
CFG_FB_PAGE_NAME = "FB_PAGE_NAME"
CFG_FB_PAGE_TOKEN = "FB_PAGE_ACCESS_TOKEN"
CFG_FB_APP_ID = "FB_APP_ID"
CFG_FB_APP_SECRET = "FB_APP_SECRET"
CFG_FB_WEBHOOK_VERIFY_TOKEN = "FB_WEBHOOK_VERIFY_TOKEN"
CFG_FB_AUTO_REPLY_L1 = "FB_AUTO_REPLY_LEVEL1_ENABLED"
CFG_FB_TOKEN_SCOPE = "FB_TOKEN_SCOPE"
CFG_FB_TOKEN_UPDATED_AT = "FB_TOKEN_UPDATED_AT"


def _mask_token_preview(secret_val: Optional[str]) -> str:
    """Tạo chuỗi xem trước đã che an toàn (không bao giờ lộ giá trị bí mật đầy đủ)."""
    s = (secret_val or "").strip()
    if not s:
        return ""
    if len(s) >= 14:
        return f"{s[:6]}••••••{s[-4:]}"
    return "••••••••"


def _load_env_safe() -> None:
    try:
        from dotenv import load_dotenv
        load_dotenv(override=False)
    except Exception:
        pass


def _resolve_fb_setting(config_key: str, env_key: Optional[str] = None, default: str = "") -> str:
    """Đọc cấu hình Facebook ưu tiên DB SystemConfigs (cập nhật qua Dashboard), fallback sang .env."""
    _load_env_safe()
    db_val = db.get_system_config_value(config_key, "")
    if db_val and str(db_val).strip():
        return str(db_val).strip()
    env_val = os.getenv(env_key or config_key, "")
    if env_val and str(env_val).strip():
        return str(env_val).strip()
    return default


def _normalize_meta_datetime(raw_dt: Optional[str]) -> str:
    if not raw_dt:
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    txt = str(raw_dt).strip()
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d %H:%M:%S"):
        try:
            dt = datetime.strptime(txt, fmt)
            return dt.strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
    return txt[:19].replace("T", " ")


class FacebookPageAgent:
    """Dịch vụ trung tâm vận hành Facebook Fanpage chính chủ (Đọc, Phân tầng 3 Cấp, Auto-Reply Cấp 1, Ẩn bình luận, Webhook)."""

    @classmethod
    def is_auto_reply_level1_enabled(cls) -> bool:
        val = _resolve_fb_setting(CFG_FB_AUTO_REPLY_L1, CFG_FB_AUTO_REPLY_L1, "false")
        return val.lower() in ("1", "true", "yes", "on")

    @classmethod
    def set_auto_reply_level1(cls, enabled: bool, actor_id: int, client_ip: Optional[str] = None) -> bool:
        if not ApprovalService.is_system_admin(actor_id):
            raise PermissionError("Chỉ Quản trị viên hệ thống mới được bật/tắt chế độ Tự động trả lời Cấp 1.")
        db.set_system_config_value(CFG_FB_AUTO_REPLY_L1, "true" if enabled else "false")
        db.log_audit_action(
            actor_id=actor_id,
            department_id=None,
            action_name="ToggleFacebookAutoReplyLevel1",
            target_entity="SystemConfigs",
            target_id=CFG_FB_AUTO_REPLY_L1,
            details={"enabled": bool(enabled)},
            ip_address=client_ip,
            status="Success",
        )
        return bool(enabled)

    @classmethod
    def get_webhook_verify_token(cls) -> str:
        tok = _resolve_fb_setting(CFG_FB_WEBHOOK_VERIFY_TOKEN, CFG_FB_WEBHOOK_VERIFY_TOKEN, "")
        return tok or "ai_agent_fb_verify_2026"

    @classmethod
    def get_status(cls) -> Dict[str, Any]:
        """Trả về trạng thái kết nối & chính sách tự chủ Fanpage Facebook (tuyệt đối không lộ token/secret)."""
        page_token = _resolve_fb_setting(CFG_FB_PAGE_TOKEN)
        page_id = _resolve_fb_setting(CFG_FB_PAGE_ID)
        page_name = _resolve_fb_setting(CFG_FB_PAGE_NAME)
        app_id = _resolve_fb_setting(CFG_FB_APP_ID)
        app_secret = _resolve_fb_setting(CFG_FB_APP_SECRET)
        verify_tok = cls.get_webhook_verify_token()
        token_scope = _resolve_fb_setting(CFG_FB_TOKEN_SCOPE, default=("manual_saved" if page_token else ""))
        token_updated_at = _resolve_fb_setting(CFG_FB_TOKEN_UPDATED_AT, default="")
        persisted_in_db = bool(db.get_system_config_value(CFG_FB_PAGE_TOKEN, ""))

        publishes = []
        try:
            publishes = db.list_social_reply_publishes(limit=100)
        except Exception:
            publishes = []

        fb_publishes = [p for p in publishes if str(p.get("Platform") or "").lower() == "facebook"]
        auto_replied = [
            p for p in publishes
            if p.get("Status") == STATUS_PUBLISH_PUBLISHED and "auto" in str(p.get("CrisisLevel") or "").lower()
        ]

        return {
            "connected": bool(page_token),
            "has_page_token": bool(page_token),
            "page_token_masked": _mask_token_preview(page_token),
            "persisted_in_db": persisted_in_db,
            "token_scope": token_scope,
            "token_updated_at": token_updated_at,
            "page_id": page_id,
            "page_name": page_name or (f"Fanpage #{page_id}" if page_id else ""),
            "app_id": app_id,
            "has_app_secret": bool(app_secret),
            "has_app_credentials": bool(app_id and app_secret),
            "webhook_verify_token": verify_tok,
            "webhook_path": "/api/v1/social/webhooks/facebook",
            "auto_reply_level1_enabled": cls.is_auto_reply_level1_enabled(),
            "stats": {
                "facebook_publishes_total": len(fb_publishes),
                "facebook_published": sum(1 for p in fb_publishes if p.get("Status") == STATUS_PUBLISH_PUBLISHED),
                "auto_level1_published": len(auto_replied),
                "pending_approvals": sum(1 for p in fb_publishes if p.get("Status") == "PendingApproval"),
            },
        }

    @classmethod
    def save_configuration(
        cls,
        actor_id: int,
        page_access_token: Optional[str] = None,
        page_id: Optional[str] = None,
        app_id: Optional[str] = None,
        app_secret: Optional[str] = None,
        webhook_verify_token: Optional[str] = None,
        client_ip: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Lưu cấu hình Facebook Fanpage an toàn vào SystemConfigs (Chỉ Admin)."""
        if not ApprovalService.is_system_admin(actor_id):
            raise PermissionError("Chỉ Quản trị viên hệ thống mới được cấu hình Facebook Fanpage Agent.")

        if page_access_token and page_access_token.strip():
            db.set_system_config_value(CFG_FB_PAGE_TOKEN, page_access_token.strip())
            db.set_system_config_value(CFG_FB_TOKEN_SCOPE, "manual_saved")
            db.set_system_config_value(CFG_FB_TOKEN_UPDATED_AT, datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        if page_id and page_id.strip():
            db.set_system_config_value(CFG_FB_PAGE_ID, page_id.strip())
        if app_id and app_id.strip():
            db.set_system_config_value(CFG_FB_APP_ID, app_id.strip())
        if app_secret and app_secret.strip():
            db.set_system_config_value(CFG_FB_APP_SECRET, app_secret.strip())
        if webhook_verify_token and webhook_verify_token.strip():
            db.set_system_config_value(CFG_FB_WEBHOOK_VERIFY_TOKEN, webhook_verify_token.strip())

        db.log_audit_action(
            actor_id=actor_id,
            department_id=None,
            action_name="ConfigureFacebookPublisher",
            target_entity="SystemConfigs",
            target_id=CFG_FB_PAGE_ID,
            details={
                "has_page_token": bool(page_access_token and page_access_token.strip()),
                "page_id": (page_id or "").strip() or None,
                "has_app_id": bool(app_id and app_id.strip()),
                "has_app_secret": bool(app_secret and app_secret.strip()),
            },
            ip_address=client_ip,
            status="Success",
        )
        return cls.get_status()

    @classmethod
    def test_connection(
        cls,
        page_access_token: Optional[str] = None,
        page_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Kiểm tra kết nối trực tiếp tới Meta Graph API v21.0 (GET /me hoặc /{page_id}).
        Tự động phát hiện và lưu FB_PAGE_ID & FB_PAGE_NAME nếu kết nối thành công.
        """
        token = (page_access_token or _resolve_fb_setting(CFG_FB_PAGE_TOKEN)).strip()
        if not token:
            raise ValueError("Chưa cấu hình Facebook Page Access Token (FB_PAGE_ACCESS_TOKEN).")

        target_node = (page_id or _resolve_fb_setting(CFG_FB_PAGE_ID) or "me").strip()
        try:
            resp = requests.get(
                f"{GRAPH_API_BASE}/{target_node}",
                params={
                    "fields": "id,name,category,fan_count,link",
                    "access_token": token,
                },
                timeout=15,
            )
        except requests.RequestException as exc:
            raise RuntimeError(
                f"Không thể kết nối tới Meta Graph API: {_mask_secret_values(str(exc), [token])}"
            ) from None
        if resp.status_code != 200:
            raise RuntimeError(
                f"Meta Graph API từ chối kết nối Fanpage (HTTP {resp.status_code}): "
                f"{_mask_secret_values(resp.text[:300], [token])}"
            )

        data = resp.json()
        resolved_id = str(data.get("id") or "").strip()
        resolved_name = str(data.get("name") or "").strip()
        if resolved_id:
            db.set_system_config_value(CFG_FB_PAGE_ID, resolved_id)
        if resolved_name:
            db.set_system_config_value(CFG_FB_PAGE_NAME, resolved_name)

        return {
            "connected": True,
            "page_id": resolved_id,
            "page_name": resolved_name,
            "category": data.get("category") or "",
            "fan_count": data.get("fan_count") or 0,
            "link": data.get("link") or (f"https://www.facebook.com/{resolved_id}" if resolved_id else ""),
        }

    @classmethod
    def exchange_long_lived_token(
        cls,
        actor_id: int,
        short_lived_token: Optional[str] = None,
        app_id: Optional[str] = None,
        app_secret: Optional[str] = None,
        target_page_id: Optional[str] = None,
        client_ip: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Đổi Short-Lived Token sang Long-Lived Page Access Token để tránh hết hạn sau 1 giờ.
        """
        if not ApprovalService.is_system_admin(actor_id):
            raise PermissionError("Chỉ Quản trị viên hệ thống mới được nâng cấp Long-Lived Token.")

        raw_tok = (short_lived_token or _resolve_fb_setting(CFG_FB_PAGE_TOKEN)).strip()
        cid = (app_id or _resolve_fb_setting(CFG_FB_APP_ID)).strip()
        csec = (app_secret or _resolve_fb_setting(CFG_FB_APP_SECRET)).strip()
        if not raw_tok or not cid or not csec:
            raise ValueError("Cần cung cấp đủ Token hiện tại, FB_APP_ID và FB_APP_SECRET để đổi Long-Lived Token.")

        try:
            resp = requests.get(
                f"{GRAPH_API_BASE}/oauth/access_token",
                params={
                    "grant_type": "fb_exchange_token",
                    "client_id": cid,
                    "client_secret": csec,
                    "fb_exchange_token": raw_tok,
                },
                timeout=15,
            )
        except requests.RequestException as exc:
            raise RuntimeError(
                f"Lỗi kết nối khi đổi Long-Lived Token: {_mask_secret_values(str(exc), [raw_tok, csec])}"
            ) from None
        if resp.status_code != 200:
            raise RuntimeError(
                f"Không thể đổi Long-Lived Token (HTTP {resp.status_code}): "
                f"{_mask_secret_values(resp.text[:300], [raw_tok, csec])}"
            )

        payload = resp.json()
        exchanged_token = str(payload.get("access_token") or "").strip()
        if not exchanged_token:
            raise RuntimeError("Meta Graph API không trả về access_token sau khi đổi.")

        # Nếu exchanged_token là User Long-Lived Token, thử lấy Page Access Token không hết hạn từ /me/accounts
        final_page_token = exchanged_token
        resolved_page_id = (target_page_id or _resolve_fb_setting(CFG_FB_PAGE_ID)).strip()
        resolved_page_name = _resolve_fb_setting(CFG_FB_PAGE_NAME)
        token_scope = "long_lived_token"

        try:
            acct_resp = requests.get(
                f"{GRAPH_API_BASE}/me/accounts",
                params={"fields": "id,name,access_token", "access_token": exchanged_token},
                timeout=15,
            )
            if acct_resp.status_code == 200:
                pages = acct_resp.json().get("data") or []
                matched = None
                if resolved_page_id:
                    matched = next((p for p in pages if str(p.get("id")) == resolved_page_id), None)
                if not matched and pages:
                    matched = pages[0]
                if matched and matched.get("access_token"):
                    final_page_token = str(matched["access_token"]).strip()
                    resolved_page_id = str(matched.get("id") or resolved_page_id)
                    resolved_page_name = str(matched.get("name") or resolved_page_name)
                    token_scope = "permanent_page_token"
        except Exception:
            pass

        db.set_system_config_value(CFG_FB_PAGE_TOKEN, final_page_token)
        db.set_system_config_value(CFG_FB_TOKEN_SCOPE, token_scope)
        db.set_system_config_value(CFG_FB_TOKEN_UPDATED_AT, datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        db.set_system_config_value(CFG_FB_APP_ID, cid)
        db.set_system_config_value(CFG_FB_APP_SECRET, csec)
        if resolved_page_id:
            db.set_system_config_value(CFG_FB_PAGE_ID, resolved_page_id)
        if resolved_page_name:
            db.set_system_config_value(CFG_FB_PAGE_NAME, resolved_page_name)

        db.log_audit_action(
            actor_id=actor_id,
            department_id=None,
            action_name="ExchangeFacebookLongLivedToken",
            target_entity="SystemConfigs",
            target_id=CFG_FB_PAGE_TOKEN,
            details={"page_id": resolved_page_id, "token_scope": token_scope},
            ip_address=client_ip,
            status="Success",
        )
        return {
            "success": True,
            "page_id": resolved_page_id,
            "page_name": resolved_page_name,
            "token_scope": token_scope,
            "expires_in": payload.get("expires_in"),
            "message": f"Đã nâng cấp và lưu token bền lâu ({token_scope}) cho Fanpage {resolved_page_name or resolved_page_id}!",
        }

    # ══════════════════════════════════════════════════════════════════════════
    # CHIỀU ĐỌC TRỰC TIẾP TỪ FANPAGE (0 VNĐ, CHUẨN META OBJECT ID + CHỐNG LẶP)
    # ══════════════════════════════════════════════════════════════════════════

    @staticmethod
    def _get_known_agent_reply_ids() -> Set[str]:
        """Tập tất cả PublishedReplyID do chính Agent đã đăng lên Facebook để không đọc lại làm bình luận mới."""
        known: Set[str] = set()
        try:
            for item in db.list_social_reply_publishes(limit=200):
                rid = (item.get("PublishedReplyID") or "").strip()
                if rid:
                    known.add(rid)
        except Exception:
            pass
        return known

    @staticmethod
    def _is_facebook_system_story(post_obj: Dict[str, Any]) -> bool:
        """Nhận diện bài viết hệ thống tự động của Facebook (đổi ảnh đại diện, ảnh bìa, tạo trang...)."""
        raw_msg = str(post_obj.get("message") or "").strip()
        raw_story = str(post_obj.get("story") or "").strip().lower()
        if raw_msg:
            return False
        if not raw_story:
            return True
        system_story_markers = (
            "ảnh đại diện",
            "ảnh bìa",
            "profile picture",
            "cover photo",
            "created a page",
            "đã tạo trang",
            "updated their",
            "updated its",
            "đã cập nhật",
            "đã thay đổi",
            "added a new photo",
        )
        return any(m in raw_story for m in system_story_markers)

    @classmethod
    def prune_redundant_previous_syncs(cls, keep_dataset_id: int) -> Dict[str, int]:
        """
        Dọn gọn các bản chụp Facebook Fanpage cũ trùng nguồn (live_facebook_*)
        chưa gắn Tác vụ phòng ban / Phiếu duyệt 4 mắt / Lịch sử xuất bản trả lời,
        giúp danh sách Phân tích & Chatbot luôn sạch sẽ chỉ tập trung vào phiên hiện tại.
        """
        stats = {"pruned_datasets": 0, "pruned_jobs": 0, "pruned_files": 0}
        if not keep_dataset_id:
            return stats

        from repositories.maintenance_repository import MaintenanceRepository

        conn = db.get_connection()
        cur = conn.cursor()
        files_to_remove: List[str] = []
        try:
            cur.execute(
                """
                SELECT DatasetID, FilePath
                FROM dbo.SocialDatasets
                WHERE DatasetID <> ?
                  AND (
                      LOWER(COALESCE(FilePath, '')) LIKE '%live_facebook_%'
                      OR LOWER(COALESCE(DatasetName, '')) LIKE '%live_facebook_%'
                  )
                """,
                (int(keep_dataset_id),),
            )
            candidates = cur.fetchall()
            if not candidates:
                return stats

            for old_ds_id, old_fpath in candidates:
                old_ds_id = int(old_ds_id)
                cur.execute(
                    "SELECT JobID, FilePath FROM dbo.IngestionJobs WHERE SocialDatasetID = ?",
                    (old_ds_id,),
                )
                job_rows = cur.fetchall()
                job_ids = [int(r[0]) for r in job_rows if r[0] is not None]

                # Bảo vệ tuyệt đối mọi phiên đã có Tác vụ phòng ban, Phiếu duyệt hoặc Lịch sử xuất bản trả lời
                is_protected = False
                if job_ids:
                    ph = ",".join(["?"] * len(job_ids))
                    cur.execute(f"SELECT TOP 1 1 FROM dbo.DepartmentTasks WHERE JobID IN ({ph})", tuple(job_ids))
                    if cur.fetchone():
                        is_protected = True
                    if not is_protected:
                        cur.execute(f"SELECT TOP 1 1 FROM dbo.ApprovalRequests WHERE JobID IN ({ph})", tuple(job_ids))
                        if cur.fetchone():
                            is_protected = True

                if not is_protected:
                    cur.execute(
                        """
                        SELECT TOP 1 1
                        FROM dbo.SocialReplyPublishes rp
                        INNER JOIN dbo.SocialComments c ON rp.CommentID = c.CommentID
                        INNER JOIN dbo.SocialPosts p ON c.PostID = p.PostID
                        WHERE p.DatasetID = ?
                        """,
                        (old_ds_id,),
                    )
                    if cur.fetchone():
                        is_protected = True

                if is_protected:
                    continue

                if job_ids:
                    stats["pruned_jobs"] += MaintenanceRepository.delete_jobs_by_ids(cur, job_ids)
                cur.execute("UPDATE dbo.IngestionJobs SET SocialDatasetID = NULL WHERE SocialDatasetID = ?", (old_ds_id,))
                cur.execute("DELETE FROM dbo.ChatSessions WHERE DatasetID = ?", (old_ds_id,))
                cur.execute("DELETE FROM dbo.Reports WHERE DatasetID = ?", (old_ds_id,))
                cur.execute("DELETE FROM dbo.SocialDatasets WHERE DatasetID = ?", (old_ds_id,))
                stats["pruned_datasets"] += cur.rowcount or 0

                if old_fpath:
                    files_to_remove.append(str(old_fpath))
                for _, jfpath in job_rows:
                    if jfpath:
                        files_to_remove.append(str(jfpath))

            conn.commit()
        except Exception as exc:
            try:
                conn.rollback()
            except Exception:
                pass
            print(f"[FacebookPageAgent] Cảnh báo khi dọn bản chụp Facebook cũ: {exc}")
            return stats
        finally:
            conn.close()

        for fp in set(files_to_remove):
            if MaintenanceRepository.safe_remove_upload_file(fp):
                stats["pruned_files"] += 1
        return stats

    @classmethod
    def fetch_page_posts_and_comments(
        cls,
        page_id: Optional[str] = None,
        page_access_token: Optional[str] = None,
        max_posts: int = 10,
        max_comments_per_post: int = 50,
    ) -> Dict[str, Any]:
        """
        Đọc trực tiếp bài viết và bình luận trên Fanpage chính chủ qua Meta Graph API v21.0 (0 VNĐ).
        - Tự động loại trừ bình luận do chính Fanpage đăng (Self-Reply Loop Guard).
        - Bảo toàn chính xác Meta Post ID & Comment ID để Agent trả lời/ẩn ngược lại trực tiếp.
        """
        token = (page_access_token or _resolve_fb_setting(CFG_FB_PAGE_TOKEN)).strip()
        if not token:
            raise ValueError(
                "Chưa cấu hình Facebook Page Access Token. Vui lòng dán Token Fanpage tại Trung tâm Vận hành Facebook."
            )

        resolved_page_id = (page_id or _resolve_fb_setting(CFG_FB_PAGE_ID)).strip()
        resolved_page_name = _resolve_fb_setting(CFG_FB_PAGE_NAME)
        if not resolved_page_id:
            info = cls.test_connection(page_access_token=token)
            resolved_page_id = info["page_id"]
            resolved_page_name = info["page_name"]

        post_limit = max(1, min(30, int(max_posts or 10)))
        cmt_limit = max(1, min(100, int(max_comments_per_post or 50)))

        fields = (
            "id,message,story,created_time,permalink_url,shares,"
            "reactions.summary(true).limit(0),"
            f"comments.limit({cmt_limit}){{id,from,message,created_time,like_count,is_hidden}}"
        )
        try:
            resp = requests.get(
                f"{GRAPH_API_BASE}/{resolved_page_id}/posts",
                params={
                    "fields": fields,
                    "limit": post_limit,
                    "access_token": token,
                },
                timeout=20,
            )
        except requests.RequestException as exc:
            raise RuntimeError(
                f"Lỗi kết nối khi đọc bài viết Facebook Fanpage: {_mask_secret_values(str(exc), [token])}"
            ) from None
        if resp.status_code != 200:
            raise RuntimeError(
                f"Không thể đọc bài viết từ Facebook Fanpage (HTTP {resp.status_code}): "
                f"{_mask_secret_values(resp.text[:300], [token])}"
            )

        raw_posts = resp.json().get("data") or []
        known_agent_reply_ids = cls._get_known_agent_reply_ids()

        posts: List[Dict[str, Any]] = []
        comments: List[Dict[str, Any]] = []
        skipped_self_replies = 0
        skipped_system_stories = 0
        normalized_page_name = (resolved_page_name or "").strip().lower()

        for p in raw_posts:
            if not isinstance(p, dict):
                continue
            pid = str(p.get("id") or "").strip()
            raw_message = (p.get("message") or "").strip()
            raw_story = (p.get("story") or "").strip()
            p_text = raw_message or raw_story
            if not pid or not p_text:
                continue

            is_system_story = cls._is_facebook_system_story(p)

            reactions_cnt = ((p.get("reactions") or {}).get("summary") or {}).get("total_count", 0)
            shares_cnt = (p.get("shares") or {}).get("count", 0)
            raw_cmts = ((p.get("comments") or {}).get("data") or [])
            valid_post_cmts = 0

            for c in raw_cmts:
                if not isinstance(c, dict):
                    continue
                cid = str(c.get("id") or "").strip()
                c_text = (c.get("message") or "").strip()
                if not cid or not c_text:
                    continue

                # Self-Reply Loop Guard: bỏ qua bình luận do chính Fanpage hoặc chính Agent vừa đăng
                from_obj = c.get("from") if isinstance(c.get("from"), dict) else {}
                from_id = str(from_obj.get("id") or "").strip()
                author_name = (from_obj.get("name") or "Người dùng Facebook").strip()
                is_page_self = (
                    (resolved_page_id and from_id == resolved_page_id)
                    or (normalized_page_name and author_name.lower() == normalized_page_name)
                    or (cid in known_agent_reply_ids)
                )
                if is_page_self:
                    skipped_self_replies += 1
                    continue
                if c.get("is_hidden") is True:
                    continue

                comments.append({
                    "external_comment_id": cid,
                    "external_post_id": pid,
                    "author_name": author_name[:120],
                    "comment_text": c_text[:2000],
                    "comment_date": _normalize_meta_datetime(c.get("created_time")),
                    "like_count": int(c.get("like_count") or 0),
                })
                valid_post_cmts += 1

            # Loại bỏ bài hệ thống Facebook (đổi ảnh đại diện, ảnh bìa...) không có bình luận thực
            if is_system_story and valid_post_cmts == 0:
                skipped_system_stories += 1
                continue

            posts.append({
                "external_post_id": pid,
                "author_name": (resolved_page_name or f"Fanpage {resolved_page_id}")[:120],
                "content": p_text[:2500],
                "posted_date": _normalize_meta_datetime(p.get("created_time")),
                "url": (p.get("permalink_url") or f"https://www.facebook.com/{pid}")[:500],
                "like_count": int(reactions_cnt or 0),
                "comment_count": valid_post_cmts,
                "share_count": int(shares_cnt or 0),
            })

        # Nếu Fanpage có bình luận thực, chỉ giữ các bài viết có bình luận làm ngữ cảnh để tránh nhiễu
        if comments:
            posts = [p for p in posts if int(p.get("comment_count") or 0) > 0]

        return {
            "platform": "Facebook",
            "source_label": (resolved_page_name or f"Fanpage_{resolved_page_id}")[:120],
            "posts": posts,
            "comments": comments,
            "metadata": {
                "mode": "meta_graph_api_direct",
                "page_id": resolved_page_id,
                "page_name": resolved_page_name,
                "fetched_posts": len(posts),
                "fetched_comments": len(comments),
                "skipped_self_replies": skipped_self_replies,
                "skipped_system_stories": skipped_system_stories,
            },
        }

    # ══════════════════════════════════════════════════════════════════════════
    # ẨN BÌNH LUẬN ĐỘC HẠI / SPAM (CRISIS SHIELD - CẤP 3 ĐỎ)
    # ══════════════════════════════════════════════════════════════════════════

    @classmethod
    def hide_comment(
        cls,
        external_comment_id: str,
        actor_id: int,
        is_hidden: bool = True,
        reason: str = "",
        dry_run: bool = False,
        client_ip: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Ẩn (hoặc hiện lại) một bình luận độc hại/spam trực tiếp trên Facebook Fanpage (Chỉ Admin/Manager)."""
        is_admin = ApprovalService.is_system_admin(actor_id)
        if not is_admin:
            user_roles = db.get_user_department_roles(actor_id)
            has_mgr = any(r.get("IsActive") and r.get("RoleLevel") == ROLE_MANAGER for r in user_roles)
            if not has_mgr:
                raise PermissionError("Chỉ Quản trị viên hoặc Trưởng phòng (Manager) mới được ẩn bình luận công khai trên Fanpage.")

        cid = (external_comment_id or "").strip()
        if not cid or cid.startswith(("fb_", "fbc_", "cmt_", "ytc_")):
            raise ValueError("External Comment ID của Facebook không hợp lệ để thực hiện ẩn bình luận.")

        if dry_run:
            action_label = "Ẩn bình luận (Sandbox)" if is_hidden else "Hiện lại bình luận (Sandbox)"
            db.log_audit_action(
                actor_id=actor_id,
                department_id=None,
                action_name="HideFacebookComment",
                target_entity="SocialComments",
                target_id=cid,
                details={"is_hidden": is_hidden, "reason": reason, "mode": "sandbox"},
                ip_address=client_ip,
                status="Success",
            )
            return {
                "success": True,
                "comment_id": cid,
                "is_hidden": is_hidden,
                "mode": "sandbox",
                "message": f"Đã thực thi {action_label} cho bình luận {cid}.",
            }

        token = _resolve_fb_setting(CFG_FB_PAGE_TOKEN)
        if not token:
            raise RuntimeError("Chưa cấu hình FB_PAGE_ACCESS_TOKEN để ẩn bình luận trên Facebook Fanpage.")

        try:
            resp = requests.post(
                f"{GRAPH_API_BASE}/{cid}",
                data={
                    "is_hidden": "true" if is_hidden else "false",
                    "access_token": token,
                },
                timeout=15,
            )
        except requests.RequestException as exc:
            raise RuntimeError(
                f"Lỗi kết nối khi ẩn/hiện bình luận Facebook: {_mask_secret_values(str(exc), [token])}"
            ) from None
        if resp.status_code not in (200, 201):
            err_msg = _mask_secret_values(resp.text[:300], [token])
            db.log_audit_action(
                actor_id=actor_id,
                department_id=None,
                action_name="HideFacebookComment",
                target_entity="SocialComments",
                target_id=cid,
                details={"is_hidden": is_hidden, "reason": reason, "error": err_msg},
                ip_address=client_ip,
                status="Failed",
            )
            raise RuntimeError(f"Meta Graph API từ chối ẩn bình luận (HTTP {resp.status_code}): {err_msg}")

        db.log_audit_action(
            actor_id=actor_id,
            department_id=None,
            action_name="HideFacebookComment",
            target_entity="SocialComments",
            target_id=cid,
            details={"is_hidden": is_hidden, "reason": reason, "mode": "live_facebook_page"},
            ip_address=client_ip,
            status="Success",
        )
        return {
            "success": True,
            "comment_id": cid,
            "is_hidden": is_hidden,
            "mode": "live_facebook_page",
            "message": f"Đã {'ẩn' if is_hidden else 'hiện lại'} bình luận {cid} trực tiếp trên Facebook Fanpage!",
        }

    # ══════════════════════════════════════════════════════════════════════════
    # BỘ ĐIỀU PHỐI TỰ CHỦ PHÂN TẦNG 3 CẤP RỦI RO (RISK-TIERED AUTONOMY ENGINE)
    # ══════════════════════════════════════════════════════════════════════════

    @staticmethod
    def classify_comment_risk_tier(comment_text: str, sentiment: str, topic: str = "Khác") -> Dict[str, Any]:
        """
        Phân loại 1 bình luận đơn lẻ vào đúng 1 trong 3 tầng tự chủ:
        - LEVEL_3_RED (Cấp 3 - Đỏ): Tiêu cực + chứa từ khóa khủng hoảng pháp lý/an ninh -> KHÓA Auto-Reply, báo động BGH, đề xuất Ẩn.
        - LEVEL_2_YELLOW (Cấp 2 - Vàng): Tiêu cực vận hành (CSVC, học phí, đào tạo...) -> KHÓA Auto-Reply, đưa vào vòng lặp 4 mắt.
        - LEVEL_1_GREEN (Cấp 1 - Xanh): Tích cực/Trung tính không có tín hiệu khủng hoảng -> Đủ điều kiện Safe Auto-Reply.
        """
        norm_sent = (sentiment or "Neutral").strip().capitalize()
        text = (comment_text or "").strip()

        if norm_sent == "Negative":
            red_kws = DecisionSupportAgent._match_crisis_keywords(text, CRISIS_KEYWORDS_RED)
            if red_kws:
                return {
                    "level": "LEVEL_3_RED",
                    "code": "Cấp 3 - Đỏ",
                    "allow_auto_reply": False,
                    "recommend_hide": True,
                    "requires_four_eyes": True,
                    "matched_keywords": red_kws,
                    "policy_action": "CrisisShield: Khóa tự động trả lời, báo động BGH và đề xuất ẩn bình luận độc hại.",
                }
            yellow_kws = DecisionSupportAgent._match_crisis_keywords(text, CRISIS_KEYWORDS_YELLOW)
            return {
                "level": "LEVEL_2_YELLOW",
                "code": "Cấp 2 - Vàng",
                "allow_auto_reply": False,
                "recommend_hide": False,
                "requires_four_eyes": True,
                "matched_keywords": yellow_kws,
                "policy_action": "Human-in-the-Loop: Chuyển vòng lặp Điều phối Phòng ban -> Duyệt 4 mắt trước khi phản hồi.",
            }

        return {
            "level": "LEVEL_1_GREEN",
            "code": "Cấp 1 - Xanh",
            "allow_auto_reply": True,
            "recommend_hide": False,
            "requires_four_eyes": False,
            "matched_keywords": [],
            "policy_action": "Safe Auto-Reply: Đủ điều kiện phản hồi tự động thân thiện có quét an toàn PII.",
        }

    @staticmethod
    def generate_level1_safe_reply(
        comment_text: str,
        post_context: str = "",
        topic: str = "Khác",
        sentiment: str = "Neutral",
        author_name: str = "bạn",
    ) -> Tuple[str, str]:
        """Sinh câu trả lời thân thiện, an toàn (chỉ cho Cấp 1 - Xanh) bằng Gemini hoặc template dự phòng."""
        page_name = _resolve_fb_setting(CFG_FB_PAGE_NAME) or "Nhà trường"
        try:
            rotator = db.get_key_rotator()
            prompt = f"""Bạn là Trợ lý Truyền thông chính thức của {page_name} trên Facebook Fanpage.
Hãy viết MỘT bình luận phản hồi ngắn gọn (40 - 90 từ), thân thiện, lịch sự bằng tiếng Việt cho bình luận thường nhật (Cấp 1 - Xanh) dưới đây:
- Nội dung bài viết gốc: {(post_context or 'Thông tin chung của Nhà trường')[:300]}
- Người bình luận: {author_name}
- Bình luận: "{comment_text[:400]}"
- Chủ đề: {topic} | Cảm xúc: {sentiment}

QUY TẮC AN TOÀN BẮT BUỘC:
1. KHÔNG bịa đặt con số, học phí, ngày giờ cụ thể nếu không có trong nội dung bài viết gốc.
2. TUYỆT ĐỐI KHÔNG chèn số điện thoại di động cá nhân, email cá nhân (@gmail/@yahoo) hay số CCCD.
3. Nếu là lời khen/cảm ơn: cảm ơn chân thành và chúc học tốt. Nếu là câu hỏi thủ tục: hướng dẫn ngắn gọn theo nội dung bài đăng hoặc mời nhắn tin trực tiếp Fanpage / liên hệ phòng ban chuyên trách.
4. Chỉ xuất nội dung câu trả lời, không thêm tiêu đề hay giải thích."""
            res = rotator.generate(prompt, timeout_seconds=10.0)
            raw = (res.text if hasattr(res, "text") else str(res)).strip()
            if raw and len(raw) >= 15:
                return raw, "gemini_auto_level1"
        except Exception:
            pass

        if sentiment == "Positive":
            return (
                f"Cảm ơn {author_name} rất nhiều vì đã quan tâm và dành tình cảm tích cực cho {page_name}! "
                f"Sự đồng hành của bạn là động lực lớn để đội ngũ thầy cô và cán bộ không ngừng hoàn thiện mỗi ngày. "
                f"Chúc bạn luôn học tập hiệu quả và nhiều niềm vui nhé!"
            ), "template_auto_level1"

        return (
            f"Chào {author_name}, cảm ơn bạn đã bình luận và quan tâm tới thông tin về {topic.lower()} của {page_name}! "
            f"Để nhận hướng dẫn chi tiết và chính xác nhất theo đúng hồ sơ của mình, bạn có thể nhắn tin trực tiếp cho Fanpage "
            f"hoặc theo dõi thông báo mới nhất tại Cổng thông tin chính thức nhé!"
        ), "template_auto_level1"

    @classmethod
    def orchestrate_dataset_autonomy(
        cls,
        dataset_id: int,
        actor_id: int,
        auto_reply_enabled: Optional[bool] = None,
        dry_run: bool = False,
        max_auto_replies: int = 5,
        client_ip: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Chạy Bộ Điều phối Tự chủ 3 Cấp trên toàn bộ bình luận của một Dataset Facebook:
        - Phân tầng từng bình luận thành Cấp 1 (Xanh) / Cấp 2 (Vàng) / Cấp 3 (Đỏ).
        - Tự động trả lời Cấp 1 (nếu công tắc Safe Auto-Reply đang BẬT, vượt qua PII Guardrail và chưa từng trả lời).
        - Bảo vệ tuyệt đối: KHÔNG BAO GIỜ tự trả lời Cấp 2 & Cấp 3.
        """
        use_auto = cls.is_auto_reply_level1_enabled() if auto_reply_enabled is None else bool(auto_reply_enabled)
        posts = db.get_social_posts_by_dataset(dataset_id, limit=100, offset=0) or []
        post_map = {p["PostID"]: p for p in posts}

        summary = {
            "dataset_id": dataset_id,
            "auto_reply_enabled": use_auto,
            "level1_green": [],
            "level2_yellow": [],
            "level3_red": [],
            "auto_replied": [],
            "skipped_pii_or_duplicate": [],
            "errors": [],
        }

        auto_sent_count = 0
        for p in posts:
            cmts = db.get_social_comments_by_post(p["PostID"]) or []
            for c in cmts:
                ext_cid = (c.get("ExternalCommentID") or "").strip()
                c_text = (c.get("CommentText") or "").strip()
                sent = c.get("Sentiment") or "Neutral"
                topic = c.get("TopicCategory") or "Khác"
                author = c.get("AuthorName") or "bạn"

                tier = cls.classify_comment_risk_tier(c_text, sent, topic)
                entry = {
                    "comment_id": c.get("CommentID"),
                    "external_comment_id": ext_cid,
                    "external_post_id": p.get("ExternalPostID"),
                    "author_name": author,
                    "comment_text": c_text[:180],
                    "sentiment": sent,
                    "topic": topic,
                    "risk_level": tier["level"],
                    "risk_code": tier["code"],
                    "policy_action": tier["policy_action"],
                    "recommend_hide": tier["recommend_hide"],
                    "matched_keywords": tier["matched_keywords"],
                }

                if tier["level"] == "LEVEL_3_RED":
                    summary["level3_red"].append(entry)
                    continue
                if tier["level"] == "LEVEL_2_YELLOW":
                    summary["level2_yellow"].append(entry)
                    continue

                summary["level1_green"].append(entry)

                # Chỉ thực thi Safe Auto-Reply khi Cấp 1 - Xanh + công tắc BẬT + còn hạn mức batch
                if not use_auto or auto_sent_count >= max_auto_replies:
                    continue

                idem_key = build_reply_idempotency_key(None, PLATFORM_FACEBOOK if not dry_run else PLATFORM_SANDBOX, ext_cid or str(c.get("CommentID")), "auto_l1")
                if db.get_social_reply_publish_by_idempotency_key(idem_key):
                    summary["skipped_pii_or_duplicate"].append({"comment_id": c.get("CommentID"), "reason": "Đã tự động trả lời trước đó (Idempotency)."})
                    continue

                reply_text, gen_mode = cls.generate_level1_safe_reply(
                    comment_text=c_text,
                    post_context=p.get("Content") or "",
                    topic=topic,
                    sentiment=sent,
                    author_name=author,
                )
                is_safe, violations = scan_reply_safety(reply_text)
                if not is_safe:
                    summary["skipped_pii_or_duplicate"].append({"comment_id": c.get("CommentID"), "reason": "Bị chặn bởi PII Guardrail: " + "; ".join(violations)})
                    continue

                try:
                    target_platform = PLATFORM_SANDBOX if dry_run else PLATFORM_FACEBOOK
                    if not dry_run:
                        _enforce_rate_limit(PLATFORM_FACEBOOK)
                        adapter = FacebookPageReplyAdapter()
                    else:
                        adapter = SandboxReplyAdapter()

                    pub_res = adapter.publish_reply(
                        reply_text=reply_text,
                        external_comment_id=ext_cid or str(c.get("CommentID")),
                        external_post_id=p.get("ExternalPostID"),
                        target_url=p.get("Url"),
                    )

                    publish_id = db.create_social_reply_publish(
                        task_id=None,
                        comment_id=c.get("CommentID"),
                        approval_id=None,
                        platform=target_platform,
                        external_post_id=p.get("ExternalPostID"),
                        external_comment_id=ext_cid,
                        target_author=author,
                        target_comment_text=c_text,
                        target_url=p.get("Url"),
                        reply_text=reply_text,
                        crisis_level="Cấp 1 - Xanh (Auto)",
                        idempotency_key=idem_key,
                        created_by=actor_id,
                        status=STATUS_PUBLISH_PUBLISHED,
                    )
                    if publish_id:
                        db.update_social_reply_publish_status(
                            publish_id=publish_id,
                            status=STATUS_PUBLISH_PUBLISHED,
                            published_reply_id=pub_res.get("published_reply_id"),
                            published_url=pub_res.get("published_url"),
                        )

                    db.log_audit_action(
                        actor_id=actor_id,
                        department_id=None,
                        action_name="AutoReplyFacebookLevel1",
                        target_entity="SocialReplyPublishes",
                        target_id=str(publish_id or ext_cid),
                        details={
                            "dataset_id": dataset_id,
                            "comment_id": c.get("CommentID"),
                            "external_comment_id": ext_cid,
                            "published_reply_id": pub_res.get("published_reply_id"),
                            "mode": gen_mode,
                            "platform": target_platform,
                        },
                        ip_address=client_ip,
                        status="Success",
                    )

                    auto_sent_count += 1
                    summary["auto_replied"].append({
                        "publish_id": publish_id,
                        "comment_id": c.get("CommentID"),
                        "external_comment_id": ext_cid,
                        "reply_text": reply_text,
                        "published_reply_id": pub_res.get("published_reply_id"),
                        "published_url": pub_res.get("published_url"),
                    })
                except Exception as pub_err:
                    summary["errors"].append({
                        "comment_id": c.get("CommentID"),
                        "error": _mask_secret_values(str(pub_err)),
                    })

        summary["counts"] = {
            "level1_green": len(summary["level1_green"]),
            "level2_yellow": len(summary["level2_yellow"]),
            "level3_red": len(summary["level3_red"]),
            "auto_replied": len(summary["auto_replied"]),
        }
        return summary

    # ══════════════════════════════════════════════════════════════════════════
    # BẢO MẬT & XỬ LÝ FACEBOOK PAGE WEBHOOK THỜI GIAN THỰC (HMAC-SHA256)
    # ══════════════════════════════════════════════════════════════════════════

    @classmethod
    def verify_webhook_signature(
        cls,
        raw_body: bytes,
        signature_header: Optional[str],
        app_secret: Optional[str] = None,
    ) -> bool:
        """Xác thực chữ ký X-Hub-Signature-256 (HMAC-SHA256) từ Meta Webhooks chống giả mạo."""
        secret = (app_secret if app_secret is not None else _resolve_fb_setting(CFG_FB_APP_SECRET)).strip()
        if not secret:
            # Nếu chưa cấu hình app_secret (dev/test cục bộ), yêu cầu rõ chữ ký khi có secret
            return False
        if not signature_header or not signature_header.startswith("sha256="):
            return False
        expected = "sha256=" + hmac.new(secret.encode("utf-8"), raw_body or b"", hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, signature_header.strip())

    @classmethod
    def parse_webhook_comment_events(cls, payload: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Trích xuất các sự kiện bình luận mới hợp lệ từ payload Meta Page Webhook (đã lọc Self-Reply)."""
        events: List[Dict[str, Any]] = []
        if not isinstance(payload, dict) or payload.get("object") != "page":
            return events

        own_page_id = _resolve_fb_setting(CFG_FB_PAGE_ID)
        known_agent_ids = cls._get_known_agent_reply_ids()

        for entry in (payload.get("entry") or []):
            entry_page_id = str(entry.get("id") or own_page_id or "").strip()
            for change in (entry.get("changes") or []):
                if change.get("field") != "feed":
                    continue
                val = change.get("value") if isinstance(change.get("value"), dict) else {}
                if val.get("item") != "comment" or val.get("verb") != "add":
                    continue

                cid = str(val.get("comment_id") or "").strip()
                pid = str(val.get("post_id") or "").strip()
                msg = str(val.get("message") or "").strip()
                from_obj = val.get("from") if isinstance(val.get("from"), dict) else {}
                from_id = str(from_obj.get("id") or "").strip()
                from_name = str(from_obj.get("name") or "Người dùng Facebook").strip()

                if not cid or not msg:
                    continue
                # Self-Reply Loop Guard
                if (entry_page_id and from_id == entry_page_id) or (own_page_id and from_id == own_page_id) or (cid in known_agent_ids):
                    continue

                events.append({
                    "page_id": entry_page_id,
                    "external_post_id": pid,
                    "external_comment_id": cid,
                    "author_id": from_id,
                    "author_name": from_name,
                    "comment_text": msg,
                })
        return events

    @classmethod
    def handle_webhook_payload(
        cls,
        payload: Dict[str, Any],
        actor_id: int = 1,
        dry_run: bool = False,
        client_ip: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Xử lý tức thì các bình luận mới nhận qua Facebook Page Webhook theo ma trận tự chủ 3 cấp."""
        from services.social_ai_analyzer import SocialAIAnalyzer

        events = cls.parse_webhook_comment_events(payload)
        if not events:
            return {"processed": 0, "events": []}

        batch = [
            {"id": f"WH_{idx}", "db_id": idx, "type": "comment", "text": ev["comment_text"]}
            for idx, ev in enumerate(events)
        ]
        _, nlp_results = SocialAIAnalyzer._fallback_nlp_batch(batch)
        res_map = {r["comment_id"]: r for r in nlp_results}

        auto_enabled = cls.is_auto_reply_level1_enabled()
        processed_items = []

        for idx, ev in enumerate(events):
            nlp = res_map.get(idx, {})
            sent = nlp.get("sentiment") or "Neutral"
            topic = nlp.get("topic") or "Khác"
            tier = cls.classify_comment_risk_tier(ev["comment_text"], sent, topic)

            outcome = {
                "external_comment_id": ev["external_comment_id"],
                "external_post_id": ev["external_post_id"],
                "author_name": ev["author_name"],
                "sentiment": sent,
                "topic": topic,
                "risk_level": tier["level"],
                "action_taken": "queued_for_review",
            }

            if tier["level"] == "LEVEL_1_GREEN" and auto_enabled:
                idem_key = build_reply_idempotency_key(None, PLATFORM_FACEBOOK if not dry_run else PLATFORM_SANDBOX, ev["external_comment_id"], "auto_l1")
                if not db.get_social_reply_publish_by_idempotency_key(idem_key):
                    reply_text, _ = cls.generate_level1_safe_reply(
                        comment_text=ev["comment_text"],
                        topic=topic,
                        sentiment=sent,
                        author_name=ev["author_name"],
                    )
                    is_safe, _ = scan_reply_safety(reply_text)
                    if is_safe:
                        adapter = SandboxReplyAdapter() if dry_run else FacebookPageReplyAdapter()
                        pub_res = adapter.publish_reply(
                            reply_text=reply_text,
                            external_comment_id=ev["external_comment_id"],
                            external_post_id=ev["external_post_id"],
                        )
                        publish_id = db.create_social_reply_publish(
                            task_id=None,
                            comment_id=None,
                            approval_id=None,
                            platform=PLATFORM_SANDBOX if dry_run else PLATFORM_FACEBOOK,
                            external_post_id=ev["external_post_id"],
                            external_comment_id=ev["external_comment_id"],
                            target_author=ev["author_name"],
                            target_comment_text=ev["comment_text"],
                            target_url=pub_res.get("published_url"),
                            reply_text=reply_text,
                            crisis_level="Cấp 1 - Xanh (Auto)",
                            idempotency_key=idem_key,
                            created_by=actor_id,
                            status=STATUS_PUBLISH_PUBLISHED,
                        )
                        if publish_id:
                            db.update_social_reply_publish_status(
                                publish_id=publish_id,
                                status=STATUS_PUBLISH_PUBLISHED,
                                published_reply_id=pub_res.get("published_reply_id"),
                                published_url=pub_res.get("published_url"),
                            )
                        outcome["action_taken"] = "auto_replied_level1"
                        outcome["published_reply_id"] = pub_res.get("published_reply_id")
            elif tier["level"] == "LEVEL_3_RED":
                outcome["action_taken"] = "crisis_shield_alert"

            db.log_audit_action(
                actor_id=actor_id,
                department_id=None,
                action_name="ReceiveFacebookWebhookComment",
                target_entity="SocialComments",
                target_id=ev["external_comment_id"],
                details=outcome,
                ip_address=client_ip,
                status="Success",
            )
            processed_items.append(outcome)

        return {"processed": len(processed_items), "events": processed_items}
