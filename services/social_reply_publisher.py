# -*- coding: utf-8 -*-
"""
SocialReplyPublisher — Dịch vụ Xuất bản Trả lời Bình luận Trực tiếp lên Mạng Xã Hội (Closed-Loop Social Publisher).

Nguyên tắc cốt lõi:
1. Đa kênh theo Strategy Pattern:
   - YouTubeReplyAdapter: YouTube Data API v3 (OAuth 2.0 scope youtube.force-ssl, comments.insert / commentThreads.insert).
   - FacebookPageReplyAdapter: Meta Graph API v21.0 (POST /{comment_id}/comments bằng Page Access Token).
   - SandboxReplyAdapter: Chế độ giả lập an toàn offline cho dữ liệu CSV/JSON tĩnh hoặc demo không phụ thuộc mạng.
2. Bảo vệ Thương hiệu & Human-in-the-Loop:
   - Mọi yêu cầu xuất bản đều phải qua Phê duyệt 4 mắt (ApprovalService / ActionType='SocialReplyPublishApproval').
   - Tuyệt đối chặn thực thi đăng công khai nếu ApprovalRequest chưa ở trạng thái 'Approved'.
3. Bộ lọc An toàn Nội dung (Pre-Publish PII Guardrail):
   - Tự động phát hiện và chặn rò rỉ thông tin cá nhân nhạy cảm (SĐT di động cá nhân, CCCD 12 số, email cá nhân) trước khi phát ngôn công khai.
4. Chống Đăng Trùng (Idempotency) & Chống Xung đột Đồng thời:
   - IdempotencyKey duy nhất theo (TaskID, Platform, ExternalCommentID, ReplyText).
   - Conditional state transition ('Approved'/'Failed' -> 'Publishing' -> 'Published') tránh đăng 2 lần khi bấm đúp.
5. Bảo mật Bí mật & Kiểm toán:
   - Token OAuth/Page chỉ lưu phía server (.env hoặc SystemConfigs), không trả về frontend, che hoàn toàn trong log/lỗi.
   - Ghi AuditLogs đầy đủ mọi bước (Submit, Approve/Reject, Execute, BlockedUnapproved).
"""

import hashlib
import json
import os
import re
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlparse

import requests

import database as db
from services.approval_service import (
    ApprovalService,
    ROLE_MANAGER,
    ROLE_OFFICER,
    STATUS_APPROVED,
)
from services.department_task_service import DepartmentTaskService

PLATFORM_YOUTUBE = "YouTube"
PLATFORM_FACEBOOK = "Facebook"
PLATFORM_SANDBOX = "Sandbox"

ALLOWED_PUBLISH_PLATFORMS = {
    PLATFORM_YOUTUBE,
    PLATFORM_FACEBOOK,
    PLATFORM_SANDBOX,
}

ACTION_TYPE_SOCIAL_REPLY = "SocialReplyPublishApproval"

STATUS_PUBLISH_PENDING = "PendingApproval"
STATUS_PUBLISH_APPROVED = "Approved"
STATUS_PUBLISH_PUBLISHING = "Publishing"
STATUS_PUBLISH_PUBLISHED = "Published"
STATUS_PUBLISH_FAILED = "Failed"
STATUS_PUBLISH_REJECTED = "Rejected"
STATUS_PUBLISH_CANCELLED = "Cancelled"

# Giới hạn tần suất gửi live (tránh spam quota YouTube/Meta)
RATE_LIMIT_MAX_REQUESTS = 10
RATE_LIMIT_WINDOW_SECONDS = 60

_RATE_LOCK = threading.Lock()
_RATE_TIMESTAMPS: Dict[str, List[float]] = {}

# Các mẫu nhận diện rò rỉ PII cá nhân trước khi đăng công khai lên MXH
_RE_VN_MOBILE = re.compile(r"(?<!\d)(?:\+84|0)(?:3|5|7|8|9)\d{8}(?!\d)")
_RE_CCCD_12 = re.compile(r"(?<!\d)0\d{11}(?!\d)")
_RE_PERSONAL_EMAIL = re.compile(
    r"\b[A-Za-z0-9._%+-]+@(?:gmail\.com|yahoo\.com|yahoo\.com\.vn|hotmail\.com|outlook\.com|icloud\.com)\b",
    re.IGNORECASE,
)


def normalize_publish_platform(raw_platform: Optional[str]) -> str:
    """Chuẩn hóa tên nền tảng xuất bản về YouTube, Facebook hoặc Sandbox."""
    if not raw_platform or not isinstance(raw_platform, str):
        return PLATFORM_SANDBOX
    low = raw_platform.strip().lower()
    if "youtube" in low or low == "yt":
        return PLATFORM_YOUTUBE
    if "facebook" in low or low in ("fb", "fanpage", "fb_page", "facebook_page"):
        return PLATFORM_FACEBOOK
    if "sandbox" in low or "mock" in low or "demo" in low or "dry" in low:
        return PLATFORM_SANDBOX
    raise ValueError(
        f"Nền tảng '{raw_platform}' chưa hỗ trợ đăng trực tiếp. "
        "Hệ thống hỗ trợ chính thức: YouTube, Facebook (Fanpage), và Sandbox."
    )


def _mask_secret_values(text: str, secrets: Optional[List[str]] = None) -> str:
    """Che toàn bộ token/secret khỏi thông báo lỗi hoặc nhật ký."""
    safe = str(text or "")
    for sec in (secrets or []):
        if sec and len(sec) >= 6:
            safe = safe.replace(sec, "***MASKED***")
    safe = re.sub(r"(access_token|refresh_token|client_secret|key)=([^&\s\"']+)", r"\1=***MASKED***", safe, flags=re.IGNORECASE)
    safe = re.sub(r"Bearer\s+[A-Za-z0-9._\-]+", "Bearer ***MASKED***", safe, flags=re.IGNORECASE)
    return safe


def scan_reply_safety(reply_text: str) -> Tuple[bool, List[str]]:
    """
    Bộ lọc an toàn trước xuất bản (Pre-Publish PII & Quality Guardrail).
    Trả về (is_safe, list_of_violations).
    """
    violations: List[str] = []
    if not reply_text or not isinstance(reply_text, str):
        return False, ["Nội dung câu trả lời không được để trống."]

    clean = reply_text.strip()
    if len(clean) < 10:
        violations.append("Nội dung câu trả lời quá ngắn (tối thiểu 10 ký tự).")
    if len(clean) > 2000:
        violations.append("Nội dung câu trả lời vượt quá giới hạn 2.000 ký tự của bình luận MXH.")

    if _RE_CCCD_12.search(clean):
        violations.append("Phát hiện chuỗi 12 chữ số nghi là số CCCD/định danh cá nhân trong nội dung công khai.")
    if _RE_VN_MOBILE.search(clean):
        violations.append("Phát hiện số điện thoại di động cá nhân trong nội dung công khai (vui lòng dùng kênh chính thức/hotline tổng đài thay vì SĐT cá nhân).")
    if _RE_PERSONAL_EMAIL.search(clean):
        violations.append("Phát hiện địa chỉ email cá nhân (@gmail/@yahoo...) trong nội dung công khai (vui lòng dùng email tên miền chính thức của nhà trường).")

    return (len(violations) == 0), violations


def build_reply_idempotency_key(
    task_id: Optional[int],
    platform: str,
    external_comment_id: Optional[str],
    reply_text: str,
) -> str:
    """Sinh khóa IdempotencyKey duy nhất ngăn gửi trùng lặp câu trả lời."""
    norm_reply = re.sub(r"\s+", " ", (reply_text or "").strip().lower())
    raw = f"{task_id or 0}|{platform}|{(external_comment_id or '').strip()}|{norm_reply}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:40]
    return f"srep_{platform.lower()}_{digest}"


def _extract_youtube_video_id(target_url: Optional[str], external_post_id: Optional[str]) -> Optional[str]:
    """Trích xuất YouTube Video ID từ URL hoặc ExternalPostID."""
    if external_post_id:
        clean_pid = str(external_post_id).strip()
        if clean_pid.startswith("yt_"):
            clean_pid = clean_pid[3:]
        if re.fullmatch(r"[A-Za-z0-9_\-]{11}", clean_pid):
            return clean_pid
    if target_url:
        parsed = urlparse(target_url.strip())
        host = (parsed.hostname or "").lower()
        if "youtu.be" in host:
            vid = parsed.path.strip("/").split("/")[0]
            if vid:
                return vid
        if "youtube.com" in host:
            qs = parse_qs(parsed.query)
            if qs.get("v"):
                return qs["v"][0]
            parts = [p for p in parsed.path.split("/") if p]
            if len(parts) >= 2 and parts[0] in ("shorts", "embed", "live"):
                return parts[1]
    return None


def _enforce_rate_limit(platform: str) -> None:
    """Giới hạn tần suất xuất bản live để tránh vi phạm hạn mức nền tảng."""
    if platform == PLATFORM_SANDBOX:
        return
    now = time.time()
    with _RATE_LOCK:
        bucket = _RATE_TIMESTAMPS.setdefault(platform, [])
        bucket[:] = [ts for ts in bucket if now - ts < RATE_LIMIT_WINDOW_SECONDS]
        if len(bucket) >= RATE_LIMIT_MAX_REQUESTS:
            raise RuntimeError(
                f"Đã chạm giới hạn an toàn {RATE_LIMIT_MAX_REQUESTS} bình luận/{RATE_LIMIT_WINDOW_SECONDS}s "
                f"trên kênh {platform}. Vui lòng chờ vài giây rồi thử lại."
            )
        bucket.append(now)


# ══════════════════════════════════════════════════════════════════════════════
# STRATEGY ADAPTERS THEO NỀN TẢNG MẠNG XÃ HỘI
# ══════════════════════════════════════════════════════════════════════════════

class BaseSocialReplyAdapter:
    platform_name: str = PLATFORM_SANDBOX

    def publish_reply(
        self,
        reply_text: str,
        external_comment_id: Optional[str] = None,
        external_post_id: Optional[str] = None,
        target_url: Optional[str] = None,
    ) -> Dict[str, Any]:
        raise NotImplementedError


class SandboxReplyAdapter(BaseSocialReplyAdapter):
    """Adapter giả lập an toàn (0đ, offline) cho file tĩnh CSV/JSON hoặc demo khi mất mạng."""

    platform_name = PLATFORM_SANDBOX

    def publish_reply(
        self,
        reply_text: str,
        external_comment_id: Optional[str] = None,
        external_post_id: Optional[str] = None,
        target_url: Optional[str] = None,
    ) -> Dict[str, Any]:
        seed = f"{external_comment_id or external_post_id or 'post'}|{reply_text}|{time.time()}"
        reply_id = f"sbx_{hashlib.sha256(seed.encode('utf-8')).hexdigest()[:14]}"
        pub_url = target_url or f"#sandbox-reply/{reply_id}"
        return {
            "published_reply_id": reply_id,
            "published_url": pub_url,
            "mode": "sandbox",
            "note": "Đã xuất bản thành công ở chế độ Sandbox (mô phỏng khép kín có phê duyệt 4 mắt & AuditLog).",
        }


class YouTubeReplyAdapter(BaseSocialReplyAdapter):
    """
    Adapter chính thức cho YouTube Data API v3 (OAuth 2.0 - scope youtube.force-ssl).
    - Nếu có external_comment_id: gọi comments.insert (trả lời trực tiếp bình luận gốc qua parentId).
    - Nếu chỉ có video_id: gọi commentThreads.insert (đăng phản hồi chính thức dưới video).
    """

    platform_name = PLATFORM_YOUTUBE
    TOKEN_URL = "https://oauth2.googleapis.com/token"
    COMMENTS_INSERT_URL = "https://www.googleapis.com/youtube/v3/comments"
    COMMENT_THREADS_INSERT_URL = "https://www.googleapis.com/youtube/v3/commentThreads"

    @classmethod
    def _get_credentials(cls) -> Dict[str, str]:
        try:
            from dotenv import load_dotenv
            load_dotenv(override=True)
        except Exception:
            pass
        client_id = (os.getenv("GOOGLE_CLIENT_ID") or "").strip()
        client_secret = (os.getenv("GOOGLE_CLIENT_SECRET") or "").strip()
        refresh_token = (
            os.getenv("YOUTUBE_OAUTH_REFRESH_TOKEN")
            or db.get_system_config_value("YOUTUBE_OAUTH_REFRESH_TOKEN", "")
            or ""
        ).strip()
        access_token = (
            os.getenv("YOUTUBE_OAUTH_ACCESS_TOKEN")
            or db.get_system_config_value("YOUTUBE_OAUTH_ACCESS_TOKEN", "")
            or ""
        ).strip()
        return {
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
            "access_token": access_token,
        }

    @classmethod
    def _refresh_access_token(cls, creds: Dict[str, str]) -> str:
        if not creds["client_id"] or not creds["client_secret"] or not creds["refresh_token"]:
            raise RuntimeError(
                "Chưa kết nối tài khoản YouTube OAuth 2.0 (thiếu GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET hoặc YOUTUBE_OAUTH_REFRESH_TOKEN). "
                "Vui lòng nhấn 'Kết nối YouTube OAuth' trên Dashboard hoặc cấu hình trong .env."
            )
        resp = requests.post(
            cls.TOKEN_URL,
            data={
                "client_id": creds["client_id"],
                "client_secret": creds["client_secret"],
                "refresh_token": creds["refresh_token"],
                "grant_type": "refresh_token",
            },
            timeout=15,
        )
        if resp.status_code != 200:
            raise RuntimeError(
                f"Không thể làm mới YouTube OAuth Access Token (HTTP {resp.status_code}): "
                f"{_mask_secret_values(resp.text[:250], [creds['client_secret'], creds['refresh_token']])}"
            )
        payload = resp.json()
        new_token = (payload.get("access_token") or "").strip()
        if not new_token:
            raise RuntimeError("Google OAuth không trả về access_token hợp lệ.")
        db.set_system_config_value("YOUTUBE_OAUTH_ACCESS_TOKEN", new_token)
        return new_token

    def publish_reply(
        self,
        reply_text: str,
        external_comment_id: Optional[str] = None,
        external_post_id: Optional[str] = None,
        target_url: Optional[str] = None,
    ) -> Dict[str, Any]:
        creds = self._get_credentials()
        access_token = creds["access_token"]
        if not access_token:
            access_token = self._refresh_access_token(creds)

        clean_cid = (external_comment_id or "").strip()
        video_id = _extract_youtube_video_id(target_url, external_post_id)

        # Kiểm tra nếu ID là ID giả lập nội bộ (ytc_...) thay vì YouTube ID thật -> chỉ cho đăng ở mức video nếu có video_id
        is_synthetic_cid = clean_cid.startswith("ytc_") or clean_cid.startswith("cmt_")
        use_comment_reply = bool(clean_cid and not is_synthetic_cid)

        if not use_comment_reply and not video_id:
            raise ValueError(
                "Thiếu ExternalCommentID thật hoặc Video ID của YouTube để đăng bình luận. "
                "Vui lòng kéo dữ liệu sống từ YouTube hoặc nhập Comment ID / Link Video YouTube thật."
            )

        def _send(token_str: str) -> requests.Response:
            headers = {
                "Authorization": f"Bearer {token_str}",
                "Content-Type": "application/json",
            }
            if use_comment_reply:
                return requests.post(
                    self.COMMENTS_INSERT_URL,
                    params={"part": "snippet"},
                    headers=headers,
                    json={
                        "snippet": {
                            "parentId": clean_cid,
                            "textOriginal": reply_text,
                        }
                    },
                    timeout=20,
                )
            return requests.post(
                self.COMMENT_THREADS_INSERT_URL,
                params={"part": "snippet"},
                headers=headers,
                json={
                    "snippet": {
                        "videoId": video_id,
                        "topLevelComment": {
                            "snippet": {
                                "textOriginal": reply_text,
                            }
                        },
                    }
                },
                timeout=20,
            )

        resp = _send(access_token)
        # Tự động refresh token nếu token cũ hết hạn (401)
        if resp.status_code == 401 and creds["refresh_token"]:
            access_token = self._refresh_access_token(creds)
            resp = _send(access_token)

        if resp.status_code not in (200, 201):
            raise RuntimeError(
                f"YouTube Data API v3 từ chối đăng bình luận (HTTP {resp.status_code}): "
                f"{_mask_secret_values(resp.text[:300], [access_token, creds['client_secret'], creds['refresh_token']])}"
            )

        data = resp.json()
        reply_id = str(data.get("id") or "")
        if video_id and reply_id:
            published_url = f"https://www.youtube.com/watch?v={video_id}&lc={reply_id}"
        elif target_url:
            published_url = target_url
        else:
            published_url = f"https://www.youtube.com/watch?v={video_id}" if video_id else ""

        return {
            "published_reply_id": reply_id,
            "published_url": published_url,
            "mode": "live_youtube",
            "note": "Đã đăng câu trả lời trực tiếp lên YouTube qua YouTube Data API v3.",
        }


class FacebookPageReplyAdapter(BaseSocialReplyAdapter):
    """
    Adapter chính thức cho Facebook Fanpage (Meta Graph API v21.0).
    Sử dụng Page Access Token (FB_PAGE_ACCESS_TOKEN) với quyền pages_manage_engagement.
    """

    platform_name = PLATFORM_FACEBOOK
    GRAPH_BASE = "https://graph.facebook.com/v21.0"

    @classmethod
    def _get_page_token(cls) -> str:
        return (
            os.getenv("FB_PAGE_ACCESS_TOKEN")
            or db.get_system_config_value("FB_PAGE_ACCESS_TOKEN", "")
            or ""
        ).strip()

    def publish_reply(
        self,
        reply_text: str,
        external_comment_id: Optional[str] = None,
        external_post_id: Optional[str] = None,
        target_url: Optional[str] = None,
    ) -> Dict[str, Any]:
        token = self._get_page_token()
        if not token:
            raise RuntimeError(
                "Chưa cấu hình Facebook Page Access Token (FB_PAGE_ACCESS_TOKEN). "
                "Vui lòng thêm token của Fanpage quản trị vào .env hoặc Cấu hình Kênh MXH."
            )

        target_obj_id = (external_comment_id or external_post_id or "").strip()
        if not target_obj_id or target_obj_id.startswith("fb_") or target_obj_id.startswith("cmt_"):
            raise ValueError(
                "Thiếu Facebook Comment ID hoặc Post ID hợp lệ của Fanpage (ví dụ: 123456789_987654321). "
                "Vui lòng nhập Comment ID thật từ Fanpage quản trị hoặc dùng chế độ Sandbox."
            )

        endpoint = f"{self.GRAPH_BASE}/{target_obj_id}/comments"
        resp = requests.post(
            endpoint,
            data={
                "message": reply_text,
                "access_token": token,
            },
            timeout=20,
        )
        if resp.status_code not in (200, 201):
            raise RuntimeError(
                f"Meta Graph API từ chối đăng bình luận (HTTP {resp.status_code}): "
                f"{_mask_secret_values(resp.text[:300], [token])}"
            )

        payload = resp.json()
        reply_id = str(payload.get("id") or "")
        published_url = payload.get("permalink_url") or (
            f"https://www.facebook.com/{reply_id}" if reply_id else (target_url or "")
        )
        return {
            "published_reply_id": reply_id,
            "published_url": published_url,
            "mode": "live_facebook_page",
            "note": "Đã đăng câu trả lời trực tiếp lên Facebook Fanpage qua Meta Graph API v21.0.",
        }


# ══════════════════════════════════════════════════════════════════════════════
# DỊCH VỤ ĐIỀU PHỐI XUẤT BẢN CÓ KIỂM DUYỆT 4 MẮT
# ══════════════════════════════════════════════════════════════════════════════

class SocialReplyPublisher:
    """Dịch vụ điều phối toàn bộ vòng đời gửi duyệt 4 mắt -> thực thi đăng trả lời trực tiếp lên MXH."""

    ADAPTERS = {
        PLATFORM_YOUTUBE: YouTubeReplyAdapter,
        PLATFORM_FACEBOOK: FacebookPageReplyAdapter,
        PLATFORM_SANDBOX: SandboxReplyAdapter,
    }

    @classmethod
    def get_connection_status(cls) -> Dict[str, Any]:
        """Trả về trạng thái kết nối các kênh xuất bản MXH (tuyệt đối không lộ token)."""
        yt_creds = YouTubeReplyAdapter._get_credentials()
        yt_connected = bool(yt_creds["refresh_token"] or yt_creds["access_token"])
        yt_oauth_ready = bool(yt_creds["client_id"] and yt_creds["client_secret"])
        yt_channel = db.get_system_config_value("YOUTUBE_CHANNEL_TITLE", "") or ""

        fb_token = FacebookPageReplyAdapter._get_page_token()
        fb_page_id = (
            os.getenv("FB_PAGE_ID")
            or db.get_system_config_value("FB_PAGE_ID", "")
            or ""
        ).strip()

        return {
            "youtube": {
                "connected": yt_connected,
                "oauth_configured": yt_oauth_ready,
                "channel_title": yt_channel,
            },
            "facebook": {
                "connected": bool(fb_token),
                "page_id": fb_page_id,
            },
            "sandbox": {
                "connected": True,
                "note": "Luôn sẵn sàng cho dữ liệu tệp tĩnh & demo offline",
            },
        }

    @classmethod
    def get_adapter(cls, platform: str) -> BaseSocialReplyAdapter:
        norm = normalize_publish_platform(platform)
        adapter_cls = cls.ADAPTERS[norm]
        return adapter_cls()

    @classmethod
    def submit_for_approval(
        cls,
        task_id: int,
        user_id: int,
        reply_text: str,
        platform: str = PLATFORM_SANDBOX,
        comment_id: Optional[int] = None,
        external_comment_id: Optional[str] = None,
        external_post_id: Optional[str] = None,
        target_author: Optional[str] = None,
        target_comment_text: Optional[str] = None,
        target_url: Optional[str] = None,
        crisis_level: Optional[str] = None,
        client_ip: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Bước 1 của Closed-Loop Publishing:
        Kiểm tra quyền tác vụ -> Quét an toàn PII -> Chống trùng Idempotency -> Tạo ApprovalRequest (4 mắt) + SocialReplyPublishes.
        """
        # 1. Xác thực quyền truy cập tác vụ phòng ban
        task = DepartmentTaskService.get_task_details(task_id=task_id, user_id=user_id)
        dept_id = int(task["DepartmentID"])
        job_id = task.get("JobID")

        norm_platform = normalize_publish_platform(platform)
        clean_reply = (reply_text or "").strip()

        # 2. Bộ lọc an toàn PII & chất lượng trước khi đưa vào hàng duyệt
        is_safe, violations = scan_reply_safety(clean_reply)
        if not is_safe:
            raise ValueError("Nội dung câu trả lời không vượt qua bộ lọc an toàn công khai: " + " | ".join(violations))

        # 3. Tự động điền siêu dữ liệu bình luận mục tiêu nếu chọn từ SocialComments
        if comment_id is not None:
            cmt_ctx = db.get_social_comment_with_context(int(comment_id))
            if cmt_ctx:
                external_comment_id = external_comment_id or cmt_ctx.get("ExternalCommentID")
                external_post_id = external_post_id or cmt_ctx.get("ExternalPostID")
                target_author = target_author or cmt_ctx.get("AuthorName")
                target_comment_text = target_comment_text or cmt_ctx.get("CommentText")
                target_url = target_url or cmt_ctx.get("PostUrl")

        # 4. Kiểm tra Idempotency chống tạo trùng phiếu duyệt cho cùng 1 bình luận & nội dung
        idem_key = build_reply_idempotency_key(task_id, norm_platform, external_comment_id, clean_reply)
        existing = db.get_social_reply_publish_by_idempotency_key(idem_key)
        if existing and existing.get("Status") not in (STATUS_PUBLISH_REJECTED, STATUS_PUBLISH_CANCELLED):
            return {
                "publish_id": existing["PublishID"],
                "approval_id": existing.get("ApprovalID"),
                "status": existing["Status"],
                "platform": existing["Platform"],
                "idempotency_key": idem_key,
                "already_exists": True,
                "published_url": existing.get("PublishedUrl"),
                "message": f"Yêu cầu xuất bản tương ứng (#{existing['PublishID']}) đã tồn tại ở trạng thái '{existing['Status']}'.",
            }

        # Nếu phiếu trước đã bị từ chối/hủy và cán bộ gửi lại với cùng nội dung -> tạo khóa mới kèm timestamp
        if existing:
            idem_key = f"{idem_key}_{int(time.time())}"

        # 5. Tạo phiếu yêu cầu Phê duyệt 4 mắt (ApprovalRequests)
        snippet = (target_comment_text or task.get("TaskTitle") or "Bình luận mạng xã hội").strip()
        action_details = {
            "task_id": task_id,
            "comment_id": comment_id,
            "source_platform": norm_platform,
            "external_post_id": external_post_id,
            "external_comment_id": external_comment_id,
            "target_author": target_author,
            "target_url": target_url,
            "social_snippet": snippet[:300],
            "proposed_response": clean_reply,
            "crisis_level": crisis_level or "Cấp 1 - Xanh",
            "priority": task.get("Priority") or "Medium",
            "target_department": task.get("DepartmentName") or "",
            "ticket_code": f"REPLY-T{task_id}",
        }
        approval_reason = (
            f"Phê duyệt đăng trả lời trực tiếp lên {norm_platform} cho tác vụ #{task_id} "
            f"({crisis_level or 'Cấp 1 - Xanh'})."
        )
        approval_id = db.create_approval_request(
            job_id=job_id,
            department_id=dept_id,
            action_type=ACTION_TYPE_SOCIAL_REPLY,
            action_details=action_details,
            reason=approval_reason,
            requested_by=user_id,
        )
        if not approval_id:
            raise RuntimeError("Không thể khởi tạo phiếu Phê duyệt 4 mắt cho yêu cầu trả lời MXH.")

        # 6. Tạo bản ghi SocialReplyPublishes gắn chặt với ApprovalID
        publish_id = db.create_social_reply_publish(
            task_id=task_id,
            comment_id=comment_id,
            approval_id=approval_id,
            platform=norm_platform,
            external_post_id=external_post_id,
            external_comment_id=external_comment_id,
            target_author=target_author,
            target_comment_text=target_comment_text,
            target_url=target_url,
            reply_text=clean_reply,
            crisis_level=crisis_level or "Cấp 1 - Xanh",
            idempotency_key=idem_key,
            created_by=user_id,
            status=STATUS_PUBLISH_PENDING,
        )

        # Cập nhật publish_id ngược vào ActionDetailsJSON của ApprovalRequest để UI hiển thị trực tiếp nút đăng sau khi duyệt
        try:
            action_details["publish_id"] = publish_id
            conn = db.get_connection()
            cur = conn.cursor()
            cur.execute(
                "UPDATE dbo.ApprovalRequests SET ActionDetailsJSON = ? WHERE ApprovalID = ?",
                (json.dumps(action_details, ensure_ascii=False), approval_id),
            )
            conn.commit()
            conn.close()
        except Exception:
            pass

        db.log_audit_action(
            actor_id=user_id,
            department_id=dept_id,
            action_name="SubmitSocialReplyPublish",
            target_entity="SocialReplyPublishes",
            target_id=str(publish_id),
            details={
                "task_id": task_id,
                "approval_id": approval_id,
                "platform": norm_platform,
                "external_comment_id": external_comment_id,
                "crisis_level": crisis_level or "Cấp 1 - Xanh",
            },
            ip_address=client_ip,
            status="Success",
        )

        return {
            "publish_id": publish_id,
            "approval_id": approval_id,
            "status": STATUS_PUBLISH_PENDING,
            "platform": norm_platform,
            "idempotency_key": idem_key,
            "already_exists": False,
            "message": (
                f"Đã gửi bản thảo trả lời (#{publish_id}) sang Trung tâm Kiểm duyệt 4 mắt "
                f"(Phiếu duyệt #{approval_id}) trước khi xuất bản lên {norm_platform}."
            ),
        }

    @classmethod
    def sync_approval_decision(
        cls,
        approval_id: int,
        is_approved: bool,
        decider_id: int,
        reason: Optional[str] = None,
    ) -> Optional[int]:
        """Đồng bộ trạng thái từ ApprovalService sang SocialReplyPublishes khi duyệt hoặc từ chối."""
        pub = db.get_social_reply_publish_by_approval(approval_id)
        if not pub:
            return None
        publish_id = int(pub["PublishID"])
        if is_approved:
            db.update_social_reply_publish_status(
                publish_id=publish_id,
                status=STATUS_PUBLISH_APPROVED,
                approved_by=decider_id,
                expected_statuses=[STATUS_PUBLISH_PENDING],
            )
        else:
            db.update_social_reply_publish_status(
                publish_id=publish_id,
                status=STATUS_PUBLISH_REJECTED,
                error_message=reason or "Yêu cầu xuất bản bị từ chối khi kiểm duyệt 4 mắt.",
                expected_statuses=[STATUS_PUBLISH_PENDING, STATUS_PUBLISH_APPROVED],
            )
        return publish_id

    @classmethod
    def execute_publish(
        cls,
        publish_id: int,
        actor_id: int,
        client_ip: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Bước 2 của Closed-Loop Publishing:
        Xác minh ApprovalRequest đã 'Approved' -> Kiểm tra quyền & PII & Rate Limit ->
        Chuyển trạng thái nguyên tử 'Publishing' -> Gọi Adapter đăng thật -> Ghi AuditLog.
        """
        pub = db.get_social_reply_publish(publish_id)
        if not pub:
            raise ValueError(f"Không tìm thấy yêu cầu xuất bản trả lời #{publish_id}.")

        dept_id = pub.get("DepartmentID")
        platform = normalize_publish_platform(pub.get("Platform"))

        # 1. Idempotent Replay: nếu đã đăng thành công thì tuyệt đối không gọi lại API ngoài
        if pub.get("Status") == STATUS_PUBLISH_PUBLISHED:
            return {
                "publish_id": publish_id,
                "status": STATUS_PUBLISH_PUBLISHED,
                "platform": platform,
                "published_reply_id": pub.get("PublishedReplyID"),
                "published_url": pub.get("PublishedUrl"),
                "already_published": True,
                "message": f"Câu trả lời #{publish_id} đã được đăng thành công trước đó (chống gửi trùng lặp).",
            }

        # 2. Kiểm tra quyền thực thi (System Admin hoặc Manager/Officer thuộc phòng ban của tác vụ)
        is_admin = ApprovalService.is_system_admin(actor_id)
        if not is_admin:
            if not dept_id:
                raise PermissionError("Bạn không có quyền thực thi xuất bản câu trả lời này.")
            roles = db.get_user_department_role_level(actor_id, int(dept_id))
            if not (ROLE_MANAGER in roles or ROLE_OFFICER in roles):
                raise PermissionError(
                    "Chỉ Quản trị viên hoặc Cán bộ/Quản lý phòng ban phụ trách mới được thực thi đăng phản hồi lên MXH."
                )

        # 3. Xác minh BẮT BUỘC đã qua Phê duyệt 4 mắt (ApprovalRequest.Status == 'Approved')
        approval_id = pub.get("ApprovalID")
        approval_req = db.get_approval_request(int(approval_id)) if approval_id else None
        if not approval_req or approval_req.get("Status") != STATUS_APPROVED:
            db.log_audit_action(
                actor_id=actor_id,
                department_id=dept_id,
                action_name="BlockedUnapprovedSocialPublish",
                target_entity="SocialReplyPublishes",
                target_id=str(publish_id),
                details={
                    "approval_id": approval_id,
                    "approval_status": approval_req.get("Status") if approval_req else "Missing",
                    "platform": platform,
                },
                ip_address=client_ip,
                status="Denied",
            )
            raise PermissionError(
                "Chặn xuất bản an toàn (Human-in-the-Loop): Phản hồi chưa được Phê duyệt 4 mắt "
                f"(trạng thái phiếu duyệt #{approval_id}: {approval_req.get('Status') if approval_req else 'Không tồn tại'})."
            )

        # 4. Quét lại PII trước khi bắn ra ngoài + kiểm tra Rate Limit
        reply_text = (pub.get("ReplyText") or "").strip()
        is_safe, violations = scan_reply_safety(reply_text)
        if not is_safe:
            raise ValueError("Chặn xuất bản do phát hiện rủi ro nội dung/PII: " + " | ".join(violations))

        _enforce_rate_limit(platform)

        # 5. Chiếm khóa trạng thái nguyên tử (Conditional Update) chống bấm đúp đồng thời
        claimed = db.update_social_reply_publish_status(
            publish_id=publish_id,
            status=STATUS_PUBLISH_PUBLISHING,
            expected_statuses=[STATUS_PUBLISH_APPROVED, STATUS_PUBLISH_FAILED],
        )
        if not claimed:
            raise RuntimeError(
                f"Yêu cầu xuất bản #{publish_id} đang được thực thi bởi tiến trình khác hoặc chưa ở trạng thái sẵn sàng."
            )

        # 6. Thực thi qua Adapter tương ứng
        adapter = cls.get_adapter(platform)
        try:
            result = adapter.publish_reply(
                reply_text=reply_text,
                external_comment_id=pub.get("ExternalCommentID"),
                external_post_id=pub.get("ExternalPostID"),
                target_url=pub.get("TargetUrl"),
            )
            published_reply_id = result.get("published_reply_id")
            published_url = result.get("published_url")

            db.update_social_reply_publish_status(
                publish_id=publish_id,
                status=STATUS_PUBLISH_PUBLISHED,
                published_reply_id=published_reply_id,
                published_url=published_url,
            )

            db.log_audit_action(
                actor_id=actor_id,
                department_id=dept_id,
                action_name="ExecuteSocialReplyPublish",
                target_entity="SocialReplyPublishes",
                target_id=str(publish_id),
                details={
                    "task_id": pub.get("TaskID"),
                    "approval_id": approval_id,
                    "platform": platform,
                    "external_comment_id": pub.get("ExternalCommentID"),
                    "published_reply_id": published_reply_id,
                    "published_url": published_url,
                    "mode": result.get("mode"),
                },
                ip_address=client_ip,
                status="Success",
            )

            return {
                "publish_id": publish_id,
                "status": STATUS_PUBLISH_PUBLISHED,
                "platform": platform,
                "published_reply_id": published_reply_id,
                "published_url": published_url,
                "mode": result.get("mode"),
                "already_published": False,
                "message": result.get("note") or f"Đã đăng phản hồi thành công lên {platform}!",
            }
        except Exception as err:
            safe_err = _mask_secret_values(str(err))
            db.update_social_reply_publish_status(
                publish_id=publish_id,
                status=STATUS_PUBLISH_FAILED,
                error_message=safe_err,
            )
            db.log_audit_action(
                actor_id=actor_id,
                department_id=dept_id,
                action_name="ExecuteSocialReplyPublish",
                target_entity="SocialReplyPublishes",
                target_id=str(publish_id),
                details={
                    "task_id": pub.get("TaskID"),
                    "approval_id": approval_id,
                    "platform": platform,
                    "error": safe_err,
                },
                ip_address=client_ip,
                status="Failed",
            )
            raise RuntimeError(safe_err) from err
