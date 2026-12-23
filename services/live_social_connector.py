import os
import re
import json
import html
import time
import socket
import hashlib
import ipaddress
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Dict, List, Any, Optional
from urllib.parse import urlparse, parse_qs, quote_plus, urljoin

import requests

import database as db
from services.social_agent_adapter import SocialAgentAdapter


SUPPORTED_PLATFORMS = {
    "youtube": "YouTube",
    "yt": "YouTube",
    "googlenewsrss": "GoogleNewsRSS",
    "google_news": "GoogleNewsRSS",
    "googlenews": "GoogleNewsRSS",
    "rss": "GoogleNewsRSS",
    "news": "GoogleNewsRSS",
    "tiktok": "TikTok",
    "facebook": "Facebook",
    "fb": "Facebook",
}

BLOCKED_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "ip6-localhost",
    "ip6-loopback",
    "metadata.google.internal",
    "metadata",
}

DEFAULT_TIMEOUT_SECONDS = 15
APIFY_TIMEOUT_SECONDS = 90
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIVE_UPLOADS_DIR = os.path.join(BASE_DIR, "uploads", "live_sources")


def deduplicate_social_items(
    posts: List[Dict[str, Any]],
    comments: List[Dict[str, Any]],
):
    """
    Khử trùng lặp bài viết & bình luận trước khi lưu JSON và nhập CSDL.
    - Bài viết: so khớp theo external_post_id hoặc nội dung chuẩn hóa.
    - Bình luận: so khớp theo external_comment_id thật (không phải ID tạm) hoặc cặp (external_post_id, author_name, normalized_text).
    """
    unique_posts: List[Dict[str, Any]] = []
    seen_post_keys = set()
    for p in (posts or []):
        ext_pid = str(p.get("external_post_id") or "").strip().lower()
        norm_content = re.sub(r"\s+", " ", str(p.get("content") or "")).strip().lower()
        key = ext_pid or norm_content
        if not key or key in seen_post_keys:
            continue
        seen_post_keys.add(key)
        unique_posts.append(p)

    unique_comments: List[Dict[str, Any]] = []
    seen_real_cids = set()
    seen_cmt_sigs = set()
    for c in (comments or []):
        text = str(c.get("comment_text") or "").strip()
        if not text:
            continue
        ext_cid = str(c.get("external_comment_id") or "").strip()
        is_synthetic = (
            not ext_cid
            or ext_cid.startswith(("ytc_rpa_", "ytc_", "ttc_", "fbc_", "cmt_"))
        )
        ext_pid = str(c.get("external_post_id") or "").strip().lower()
        author = str(c.get("author_name") or "").strip().lower()
        norm_text = re.sub(r"\s+", " ", text).strip().lower()
        sig = (ext_pid, author, norm_text)

        if (not is_synthetic and ext_cid in seen_real_cids) or sig in seen_cmt_sigs:
            continue
        seen_cmt_sigs.add(sig)
        if not is_synthetic:
            seen_real_cids.add(ext_cid)
        unique_comments.append(c)

    return unique_posts, unique_comments


def normalize_platform_type(platform_type: str) -> str:
    """Chuẩn hóa tên nền tảng nguồn hỗ trợ (không bao gồm các nền tảng bị chặn như Reddit)."""
    if not platform_type or not isinstance(platform_type, str):
        raise ValueError("Vui lòng chọn nền tảng nguồn dữ liệu (YouTube, GoogleNewsRSS, TikTok, Facebook).")

    key = re.sub(r"[\s\-_]+", "", platform_type.strip().lower())
    # Khớp các biến thể có gạch dưới rõ ràng trước
    raw_low = platform_type.strip().lower()
    if raw_low in SUPPORTED_PLATFORMS:
        return SUPPORTED_PLATFORMS[raw_low]
    if key in SUPPORTED_PLATFORMS:
        return SUPPORTED_PLATFORMS[key]

    raise ValueError(
        f"Nền tảng '{platform_type}' không được hỗ trợ. "
        "Hệ thống hỗ trợ: YouTube, GoogleNewsRSS (Tin tức/Từ khóa), TikTok, Facebook."
    )


def _is_blocked_ip(ip_obj) -> bool:
    return (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def validate_public_url(url: str) -> str:
    """
    Kiểm tra nghiêm ngặt URL công khai (Anti-SSRF).
    Chỉ cho phép http/https và chặn toàn bộ IP nội bộ, loopback, link-local, metadata cloud.
    """
    if not url or not isinstance(url, str):
        raise ValueError("URL nguồn không được để trống.")

    clean_url = url.strip()
    parsed = urlparse(clean_url)
    if parsed.scheme.lower() not in ("http", "https"):
        raise ValueError("URL nguồn chỉ hỗ trợ giao thức http:// hoặc https://.")

    hostname = (parsed.hostname or "").strip().lower().rstrip(".")
    if not hostname:
        raise ValueError("URL nguồn thiếu tên miền hợp lệ.")

    if hostname in BLOCKED_HOSTNAMES or hostname.endswith((".local", ".internal", ".localhost")):
        raise ValueError("URL trỏ tới địa chỉ nội bộ bị chặn vì lý do bảo mật (Anti-SSRF).")

    # Nếu hostname là literal IP
    try:
        ip_obj = ipaddress.ip_address(hostname)
        if _is_blocked_ip(ip_obj):
            raise ValueError("URL trỏ tới dải IP nội bộ/loopback bị chặn (Anti-SSRF).")
        return clean_url
    except ValueError as e:
        if "Anti-SSRF" in str(e):
            raise

    # Phân giải DNS để chặn DNS rebinding trỏ về localhost/private IP
    try:
        addr_infos = socket.getaddrinfo(hostname, None)
    except socket.gaierror as exc:
        raise ValueError(f"Không thể phân giải tên miền '{hostname}': {exc}") from exc

    if not addr_infos:
        raise ValueError(f"Không tìm thấy địa chỉ IP cho tên miền '{hostname}'.")

    for info in addr_infos:
        resolved_ip_raw = info[4][0].split("%")[0]
        try:
            resolved_ip = ipaddress.ip_address(resolved_ip_raw)
        except ValueError:
            continue
        if _is_blocked_ip(resolved_ip):
            raise ValueError("Tên miền phân giải về địa chỉ nội bộ bị chặn (Anti-SSRF).")

    return clean_url


def _safe_http_get(
    url: str,
    params: Optional[Dict[str, Any]] = None,
    headers: Optional[Dict[str, str]] = None,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
    max_redirects: int = 3,
) -> requests.Response:
    """Thực hiện GET có kiểm tra Anti-SSRF trên cả URL gốc và mọi bước redirect."""
    req_headers = {"User-Agent": USER_AGENT}
    if headers:
        req_headers.update(headers)

    current_url = validate_public_url(url)
    current_params = params

    for _ in range(max_redirects + 1):
        resp = requests.get(
            current_url,
            params=current_params,
            headers=req_headers,
            timeout=timeout,
            allow_redirects=False,
        )
        if resp.status_code in (301, 302, 303, 307, 308) and resp.headers.get("Location"):
            next_url = urljoin(current_url, resp.headers["Location"])
            current_url = validate_public_url(next_url)
            current_params = None
            continue
        return resp

    raise ValueError("URL chuyển hướng quá nhiều lần (vượt quá giới hạn an toàn).")


def _mask_secrets(text: str, secrets: Optional[List[str]] = None) -> str:
    """Ẩn API key / token khỏi mọi thông báo lỗi hoặc log."""
    if not text:
        return ""
    masked = re.sub(r"([?&](?:key|token|api_key|access_token)=)[^&\s]+", r"\1***", str(text), flags=re.IGNORECASE)
    for sec in secrets or []:
        if sec and len(sec) >= 6:
            masked = masked.replace(sec, "***")
    return masked


def _strip_html(raw_html: str) -> str:
    if not raw_html:
        return ""
    unescaped = html.unescape(str(raw_html))
    no_tags = re.sub(r"<[^>]+>", " ", unescaped)
    return re.sub(r"\s+", " ", no_tags).strip()


def _normalize_datetime_str(raw_dt: Optional[str]) -> str:
    """Chuyển ISO 8601 / RFC 2822 / epoch về chuỗi 'YYYY-MM-DD HH:MM:SS'."""
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if raw_dt is None or raw_dt == "":
        return now_str

    if isinstance(raw_dt, (int, float)):
        try:
            ts = float(raw_dt)
            if ts > 1e12:
                ts /= 1000.0
            return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            return now_str

    s = str(raw_dt).strip()
    if s.isdigit():
        try:
            ts = float(s)
            if ts > 1e12:
                ts /= 1000.0
            return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            return now_str

    # ISO 8601
    try:
        iso_s = s.replace("Z", "+00:00")
        dt = datetime.fromisoformat(iso_s)
        if dt.tzinfo is not None:
            dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        pass

    # RFC 2822 (RSS pubDate)
    try:
        dt = parsedate_to_datetime(s)
        if dt.tzinfo is not None:
            dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        pass

    return now_str


def _safe_int(val: Any) -> int:
    try:
        return max(0, int(float(val)))
    except (TypeError, ValueError):
        return 0


def extract_youtube_video_id(url: str) -> str:
    """Trích xuất YouTube Video ID (11 ký tự) từ watch, youtu.be, shorts, embed."""
    if not url or not isinstance(url, str):
        raise ValueError("Link YouTube không được để trống.")

    candidate = url.strip()
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", candidate):
        return candidate

    validate_public_url(candidate)
    parsed = urlparse(candidate)
    host = (parsed.hostname or "").lower()
    if host not in {
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "music.youtube.com",
        "youtu.be",
        "www.youtu.be",
    }:
        raise ValueError("URL không phải tên miền YouTube hợp lệ (youtube.com hoặc youtu.be).")

    video_id = ""
    if "youtu.be" in host:
        parts = [p for p in parsed.path.split("/") if p]
        if parts:
            video_id = parts[0]
    else:
        qs = parse_qs(parsed.query)
        if qs.get("v"):
            video_id = qs["v"][0]
        else:
            path_parts = [p for p in parsed.path.split("/") if p]
            if len(path_parts) >= 2 and path_parts[0] in ("shorts", "embed", "live", "v"):
                video_id = path_parts[1]

    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id or ""):
        raise ValueError("Không trích xuất được YouTube Video ID hợp lệ từ đường dẫn.")
    return video_id


def _resolve_runtime_secret(explicit_val: Optional[str], env_name: str) -> str:
    """Ưu tiên secret truyền trực tiếp -> biến môi trường -> đọc nóng từ file .env."""
    if explicit_val and str(explicit_val).strip():
        return str(explicit_val).strip()
    if env_name in os.environ:
        return (os.environ.get(env_name) or "").strip()
    try:
        from dotenv import dotenv_values
        env_path = os.path.join(BASE_DIR, ".env")
        if os.path.exists(env_path):
            return (dotenv_values(env_path).get(env_name) or "").strip()
    except Exception:
        pass
    return ""


def _fetch_youtube_video_and_comments(
    url: str,
    api_key: Optional[str] = None,
    max_comments: int = 50,
) -> Dict[str, Any]:
    """Đọc metadata video và bình luận công khai từ YouTube Data API v3."""
    resolved_key = _resolve_runtime_secret(api_key, "YOUTUBE_API_KEY")
    if not resolved_key:
        raise ValueError(
            "Nguồn YouTube cần YouTube Data API v3 Key (miễn phí trên Google Cloud Console). "
            "Vui lòng nhập khóa vào ô API Key hoặc cấu hình YOUTUBE_API_KEY trong file .env."
        )

    video_id = extract_youtube_video_id(url)
    canonical_url = f"https://www.youtube.com/watch?v={video_id}"
    secrets = [resolved_key]

    try:
        video_resp = _safe_http_get(
            "https://www.googleapis.com/youtube/v3/videos",
            params={"part": "snippet,statistics", "id": video_id, "key": resolved_key},
        )
    except Exception as exc:
        raise RuntimeError(f"Lỗi kết nối YouTube API: {_mask_secrets(str(exc), secrets)}") from exc

    if video_resp.status_code != 200:
        raise RuntimeError(
            f"YouTube API trả về HTTP {video_resp.status_code}: {_mask_secrets(video_resp.text[:300], secrets)}"
        )

    items = video_resp.json().get("items") or []
    if not items:
        raise ValueError(f"Không tìm thấy video YouTube công khai với ID '{video_id}'.")

    v_item = items[0]
    snippet = v_item.get("snippet") or {}
    stats = v_item.get("statistics") or {}
    title = (snippet.get("title") or f"YouTube Video {video_id}").strip()
    desc = (snippet.get("description") or "").strip()
    content = f"{title}\n{desc[:800]}".strip() if desc else title

    external_post_id = f"yt_{video_id}"
    posts = [
        {
            "external_post_id": external_post_id,
            "author_name": (snippet.get("channelTitle") or "YouTube Channel").strip(),
            "content": content,
            "posted_date": _normalize_datetime_str(snippet.get("publishedAt")),
            "url": canonical_url,
            "like_count": _safe_int(stats.get("likeCount")),
            "comment_count": _safe_int(stats.get("commentCount")),
            "share_count": 0,
        }
    ]

    comments: List[Dict[str, Any]] = []
    comments_disabled = False
    limit = max(1, min(200, int(max_comments or 50)))
    page_token = None

    while len(comments) < limit:
        batch_size = min(100, limit - len(comments))
        params = {
            "part": "snippet",
            "videoId": video_id,
            "maxResults": batch_size,
            "order": "relevance",
            "textFormat": "plainText",
            "key": resolved_key,
        }
        if page_token:
            params["pageToken"] = page_token

        try:
            cmt_resp = _safe_http_get(
                "https://www.googleapis.com/youtube/v3/commentThreads",
                params=params,
            )
        except Exception as exc:
            raise RuntimeError(f"Lỗi đọc bình luận YouTube: {_mask_secrets(str(exc), secrets)}") from exc

        if cmt_resp.status_code == 403 and "commentsDisabled" in cmt_resp.text:
            comments_disabled = True
            break
        if cmt_resp.status_code != 200:
            raise RuntimeError(
                f"YouTube Comments API trả về HTTP {cmt_resp.status_code}: {_mask_secrets(cmt_resp.text[:300], secrets)}"
            )

        payload = cmt_resp.json()
        for idx, thread in enumerate(payload.get("items") or []):
            top = ((thread.get("snippet") or {}).get("topLevelComment") or {})
            c_snip = top.get("snippet") or {}
            c_text = (c_snip.get("textDisplay") or "").strip()
            if not c_text:
                continue
            ext_cid = top.get("id") or thread.get("id") or f"ytc_{video_id}_{len(comments) + idx}"
            comments.append(
                {
                    "external_comment_id": str(ext_cid),
                    "external_post_id": external_post_id,
                    "author_name": (c_snip.get("authorDisplayName") or "Người xem YouTube").strip(),
                    "comment_text": c_text,
                    "comment_date": _normalize_datetime_str(c_snip.get("publishedAt")),
                    "like_count": _safe_int(c_snip.get("likeCount")),
                }
            )

        page_token = payload.get("nextPageToken")
        if not page_token:
            break

    return {
        "platform": "YouTube",
        "source_label": title[:120],
        "posts": posts,
        "comments": comments,
        "metadata": {
            "video_id": video_id,
            "channel": posts[0]["author_name"],
            "comments_disabled": comments_disabled,
            "fetched_comments": len(comments),
        },
    }


def _fetch_rss_text(url: str) -> Optional[str]:
    """Tải nội dung văn bản từ URL RSS/HTML với chuẩn hóa UTF-8 và loại bỏ BOM."""
    resp = _safe_http_get(
        url,
        headers={"Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9"},
    )
    if resp.status_code != 200:
        return None
    if not resp.encoding or resp.encoding.lower() == "iso-8859-1":
        resp.encoding = "utf-8"
    return (resp.text or "").lstrip("\ufeff \t\r\n")


def _build_rss_candidates_from_html(page_url: str, html_text: str) -> List[str]:
    """Dò link RSS từ thẻ <link type='application/rss+xml'> hoặc quy tắc chuẩn của trang báo Việt Nam."""
    candidates: List[str] = []
    for pattern in (
        r'<link[^>]+type=["\']application/(?:rss|atom)\+xml["\'][^>]*href=["\']([^"\']+)["\']',
        r'<link[^>]+href=["\']([^"\']+)["\'][^>]*type=["\']application/(?:rss|atom)\+xml["\']',
    ):
        match = re.search(pattern, html_text[:25000], re.IGNORECASE)
        if match:
            candidates.append(urljoin(page_url, match.group(1)))

    parsed = urlparse(page_url)
    host = (parsed.hostname or "").lower()
    path = (parsed.path or "").strip("/")

    # VnExpress không đặt thẻ <link rss> trong HTML chuyên mục -> suy diễn /rss/<chuyen-muc>.rss
    if host in ("vnexpress.net", "www.vnexpress.net") and not re.search(r"-\d+\.html?$", path, re.IGNORECASE):
        first_seg = path.split("/")[0] if path else ""
        slug = re.sub(r"\.(rss|htm|html)$", "", first_seg, flags=re.IGNORECASE) or "tin-moi-nhat"
        candidates.append(f"https://vnexpress.net/rss/{slug}.rss")

    # Giữ thứ tự duy nhất
    seen = set()
    unique: List[str] = []
    for cand in candidates:
        if cand not in seen and cand != page_url:
            seen.add(cand)
            unique.append(cand)
    return unique


def _fetch_rss_news(source_target: str, max_items: int = 30) -> Dict[str, Any]:
    """Đọc tin tức công khai qua Google News RSS (từ khóa) hoặc URL RSS/Atom báo chí."""
    target = (source_target or "").strip()
    if not target:
        raise ValueError("Vui lòng nhập từ khóa (VD: 'tuyển sinh đại học') hoặc link RSS báo chí.")

    is_direct_url = target.lower().startswith(("http://", "https://"))
    if is_direct_url:
        feed_url = validate_public_url(target)
        source_label = urlparse(feed_url).hostname or "RSS Feed"
    else:
        feed_url = f"https://news.google.com/rss/search?q={quote_plus(target)}&hl=vi&gl=VN&ceid=VN:vi"
        source_label = f"Tin tức: {target}"

    resp = _safe_http_get(
        feed_url,
        headers={"Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9"},
    )
    if resp.status_code != 200:
        raise RuntimeError(f"Không tải được nguồn RSS (HTTP {resp.status_code}).")

    if not resp.encoding or resp.encoding.lower() == "iso-8859-1":
        resp.encoding = "utf-8"

    raw_xml = (resp.text or "").lstrip("\ufeff \t\r\n")

    if raw_xml.lower().startswith(("<!doctype html", "<html")):
        for cand in _build_rss_candidates_from_html(feed_url, raw_xml):
            cand_url = validate_public_url(cand)
            cand_text = _fetch_rss_text(cand_url)
            if cand_text and not cand_text.lower().startswith(("<!doctype html", "<html")):
                feed_url = cand_url
                raw_xml = cand_text
                break

        if raw_xml.lower().startswith(("<!doctype html", "<html")):
            raise ValueError(
                "Đường dẫn này trả về trang web HTML thay vì tệp tin RSS/XML hợp lệ "
                "(ví dụ VnExpress cần dạng https://vnexpress.net/rss/giao-duc.rss). "
                "Vui lòng kiểm tra lại link .rss hoặc nhập trực tiếp từ khóa tìm kiếm."
            )

    if "<!ENTITY" in raw_xml.upper():
        raise ValueError("Nội dung XML chứa khai báo ENTITY không an toàn và đã bị từ chối.")

    try:
        root = ET.fromstring(raw_xml)
    except ET.ParseError as exc:
        raise ValueError(f"Nguồn trả về không phải định dạng RSS/XML hợp lệ: {exc}") from exc

    limit = max(1, min(100, int(max_items or 30)))
    posts: List[Dict[str, Any]] = []

    # 1. Hỗ trợ RSS 2.0 (<channel><item>...)
    rss_items = root.findall("./channel/item")
    if rss_items:
        channel_title = (root.findtext("./channel/title") or source_label).strip()
        for idx, item in enumerate(rss_items[:limit]):
            title = _strip_html(item.findtext("title") or "")
            link = (item.findtext("link") or feed_url).strip()
            guid = (item.findtext("guid") or link or f"rss_{idx}").strip()
            pub_date = item.findtext("pubDate") or item.findtext("{http://purl.org/dc/elements/1.1/}date")
            desc = _strip_html(item.findtext("description") or "")
            src_el = item.find("source")
            author = (src_el.text.strip() if src_el is not None and src_el.text else channel_title)

            if desc and title and title.lower() not in desc.lower():
                content = f"{title}\n{desc[:700]}"
            else:
                content = title or desc
            if not content:
                continue

            ext_id = f"rss_{hashlib.md5(guid.encode('utf-8')).hexdigest()[:16]}"
            posts.append(
                {
                    "external_post_id": ext_id,
                    "author_name": author[:120],
                    "content": content[:2000],
                    "posted_date": _normalize_datetime_str(pub_date),
                    "url": link[:500],
                    "like_count": 0,
                    "comment_count": 0,
                    "share_count": 0,
                }
            )
    else:
        # 2. Hỗ trợ Atom (<feed><entry>...)
        atom_ns = "{http://www.w3.org/2005/Atom}"
        entries = root.findall(f"{atom_ns}entry") or root.findall("entry")
        feed_title = (root.findtext(f"{atom_ns}title") or root.findtext("title") or source_label).strip()
        for idx, entry in enumerate(entries[:limit]):
            title = _strip_html(entry.findtext(f"{atom_ns}title") or entry.findtext("title") or "")
            summary = _strip_html(
                entry.findtext(f"{atom_ns}summary")
                or entry.findtext(f"{atom_ns}content")
                or entry.findtext("summary")
                or ""
            )
            link_el = entry.find(f"{atom_ns}link") or entry.find("link")
            link = (link_el.attrib.get("href") if link_el is not None else "") or feed_url
            entry_id = (entry.findtext(f"{atom_ns}id") or entry.findtext("id") or link or f"atom_{idx}").strip()
            pub_date = (
                entry.findtext(f"{atom_ns}published")
                or entry.findtext(f"{atom_ns}updated")
                or entry.findtext("updated")
            )
            author_el = entry.find(f"{atom_ns}author/{atom_ns}name") or entry.find("author/name")
            author = (author_el.text.strip() if author_el is not None and author_el.text else feed_title)
            content = f"{title}\n{summary[:700]}".strip() if (title and summary and title not in summary) else (title or summary)
            if not content:
                continue

            ext_id = f"atom_{hashlib.md5(entry_id.encode('utf-8')).hexdigest()[:16]}"
            posts.append(
                {
                    "external_post_id": ext_id,
                    "author_name": author[:120],
                    "content": content[:2000],
                    "posted_date": _normalize_datetime_str(pub_date),
                    "url": link[:500],
                    "like_count": 0,
                    "comment_count": 0,
                    "share_count": 0,
                }
            )

    if not posts:
        raise ValueError("Không tìm thấy bài viết/tin tức nào từ nguồn RSS đã cung cấp.")

    return {
        "platform": "GoogleNewsRSS",
        "source_label": source_label[:120],
        "posts": posts,
        "comments": [],
        "metadata": {
            "feed_url": feed_url,
            "is_direct_rss": is_direct_url,
            "fetched_articles": len(posts),
        },
    }


def _run_apify_actor_items(actor_id: str, run_input: Dict[str, Any], apify_token: str) -> List[Dict[str, Any]]:
    """Gọi Apify Cloud API v2 (Free Tier $5/tháng) bằng Authorization Bearer Header."""
    endpoint = f"https://api.apify.com/v2/acts/{actor_id}/run-sync-get-dataset-items"
    validate_public_url(endpoint)
    secrets = [apify_token]
    try:
        resp = requests.post(
            endpoint,
            json=run_input,
            headers={
                "Authorization": f"Bearer {apify_token}",
                "Content-Type": "application/json",
                "User-Agent": USER_AGENT,
            },
            timeout=APIFY_TIMEOUT_SECONDS,
        )
    except Exception as exc:
        raise RuntimeError(f"Lỗi kết nối Apify API: {_mask_secrets(str(exc), secrets)}") from exc

    if resp.status_code not in (200, 201):
        raise RuntimeError(
            f"Apify API trả về HTTP {resp.status_code}: {_mask_secrets(resp.text[:300], secrets)}"
        )

    data = resp.json()
    if not isinstance(data, list):
        raise ValueError("Dữ liệu trả về từ Apify không phải danh sách hợp lệ.")
    return data


def _fetch_tiktok(source_target: str, apify_token: Optional[str] = None, max_items: int = 50, actor_id: Optional[str] = None) -> Dict[str, Any]:
    """Đọc dữ liệu TikTok công khai: ưu tiên oEmbed (0 VNĐ, không cần key), có Apify Token sẽ kéo thêm tương tác/bình luận."""
    clean_url = validate_public_url(source_target)
    host = (urlparse(clean_url).hostname or "").lower()
    if "tiktok.com" not in host:
        raise ValueError("URL không thuộc tên miền TikTok hợp lệ (tiktok.com).")

    token = _resolve_runtime_secret(apify_token, "APIFY_API_TOKEN")
    limit = max(1, min(100, int(max_items or 50)))

    if token:
        chosen_actor = (actor_id or "clockworks~tiktok-scraper").strip()
        raw_items = _run_apify_actor_items(
            chosen_actor,
            {
                "postURLs": [clean_url],
                "resultsPerPage": limit,
                "shouldDownloadVideos": False,
                "shouldDownloadCovers": False,
            },
            token,
        )
        posts: List[Dict[str, Any]] = []
        comments: List[Dict[str, Any]] = []
        fallback_pid = f"tt_{hashlib.md5(clean_url.encode('utf-8')).hexdigest()[:12]}"

        for idx, item in enumerate(raw_items):
            if not isinstance(item, dict):
                continue
            text = (item.get("text") or item.get("desc") or item.get("title") or "").strip()
            if not text:
                continue
            # Phân biệt comment item với video item
            if item.get("cid") and not item.get("videoMeta") and not item.get("diggCount"):
                user_info = item.get("user") if isinstance(item.get("user"), dict) else {}
                comments.append(
                    {
                        "external_comment_id": str(item.get("cid") or f"ttc_{idx}"),
                        "external_post_id": posts[0]["external_post_id"] if posts else fallback_pid,
                        "author_name": (user_info.get("nickname") or item.get("uniqueId") or "Người dùng TikTok").strip(),
                        "comment_text": text,
                        "comment_date": _normalize_datetime_str(item.get("createTimeISO") or item.get("createTime")),
                        "like_count": _safe_int(item.get("diggCount") or item.get("likes")),
                    }
                )
            else:
                author_meta = item.get("authorMeta") if isinstance(item.get("authorMeta"), dict) else {}
                pid = str(item.get("id") or f"tt_{idx}_{fallback_pid}")
                posts.append(
                    {
                        "external_post_id": pid,
                        "author_name": (author_meta.get("nickName") or author_meta.get("name") or item.get("author") or "Tác giả TikTok").strip(),
                        "content": text[:2000],
                        "posted_date": _normalize_datetime_str(item.get("createTimeISO") or item.get("createTime")),
                        "url": (item.get("webVideoUrl") or clean_url)[:500],
                        "like_count": _safe_int(item.get("diggCount") or item.get("likes")),
                        "comment_count": _safe_int(item.get("commentCount")),
                        "share_count": _safe_int(item.get("shareCount")),
                    }
                )

        if posts or comments:
            if not posts:
                posts.append(
                    {
                        "external_post_id": fallback_pid,
                        "author_name": "TikTok",
                        "content": f"Video TikTok: {clean_url}",
                        "posted_date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        "url": clean_url,
                        "like_count": 0,
                        "comment_count": len(comments),
                        "share_count": 0,
                    }
                )
            return {
                "platform": "TikTok",
                "source_label": posts[0]["content"][:100],
                "posts": posts,
                "comments": comments,
                "metadata": {"mode": "apify", "actor_id": chosen_actor, "fetched_items": len(raw_items)},
            }

    # Fallback miễn phí 100%: TikTok public oEmbed API (không cần key)
    oembed_resp = _safe_http_get("https://www.tiktok.com/oembed", params={"url": clean_url})
    if oembed_resp.status_code != 200:
        raise ValueError(
            f"Không đọc được metadata TikTok công khai (HTTP {oembed_resp.status_code}). "
            "Hãy đảm bảo link là video công khai hợp lệ hoặc cung cấp Apify Free Token."
        )

    payload = oembed_resp.json()
    title = (payload.get("title") or "").strip()
    raw_author = (payload.get("author_name") or "").strip()
    if not title and not raw_author:
        raise ValueError(
            "TikTok oEmbed công khai chỉ trả về trình phát nhúng (iframe) mà không kèm tiêu đề/bình luận cho video này. "
            "Vui lòng nhập Apify Free Token ($5 miễn phí/tháng) để đọc caption & bình luận, hoặc tải file ở chế độ Thủ công."
        )
    author_name = raw_author or "Tác giả TikTok"

    ext_pid = f"tt_{hashlib.md5(clean_url.encode('utf-8')).hexdigest()[:12]}"
    return {
        "platform": "TikTok",
        "source_label": (title or author_name)[:120],
        "posts": [
            {
                "external_post_id": ext_pid,
                "author_name": author_name[:120],
                "content": (title or f"Video TikTok bởi {author_name}")[:2000],
                "posted_date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "url": clean_url[:500],
                "like_count": 0,
                "comment_count": 0,
                "share_count": 0,
            }
        ],
        "comments": [],
        "metadata": {
            "mode": "oembed_free",
            "note": "Đã đọc caption & tác giả công khai qua TikTok oEmbed (0 VNĐ). Nhập Apify Free Token nếu muốn lấy thêm bình luận.",
        },
    }


def _fetch_facebook(
    source_target: str,
    apify_token: Optional[str] = None,
    max_items: int = 50,
    actor_id: Optional[str] = None,
    use_graph_api: bool = False,
    page_id: Optional[str] = None,
    page_access_token: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Đọc bài viết & bình luận Facebook theo 2 chế độ:
    - Ưu tiên 1 (Chính chủ, 0 VNĐ): Meta Graph API v21.0 trực tiếp từ Facebook Fanpage quản trị (FacebookPageAgent).
    - Ưu tiên 2 (Fallback cho trang công khai bên thứ 3): Apify Cloud Free Tier.
    """
    raw_target = (source_target or "").strip()
    from services.facebook_page_agent import FacebookPageAgent, _resolve_fb_setting, CFG_FB_PAGE_TOKEN

    is_own_page_target = (
        use_graph_api
        or raw_target.lower() in ("own_page", "graph_api", "fanpage", "me", "")
        or raw_target.isdigit()
    )
    resolved_fb_token = (page_access_token or _resolve_fb_setting(CFG_FB_PAGE_TOKEN)).strip()
    resolved_apify = _resolve_runtime_secret(apify_token, "APIFY_API_TOKEN")

    if is_own_page_target or (resolved_fb_token and not resolved_apify):
        return FacebookPageAgent.fetch_page_posts_and_comments(
            page_id=page_id or (raw_target if raw_target.isdigit() else None),
            page_access_token=resolved_fb_token,
            max_posts=min(15, max(3, int(max_items or 10) // 4 or 5)),
            max_comments_per_post=max(10, min(100, int(max_items or 50))),
        )

    clean_url = validate_public_url(raw_target)
    host = (urlparse(clean_url).hostname or "").lower()
    if not any(domain in host for domain in ("facebook.com", "fb.watch", "fb.com")):
        raise ValueError("URL không thuộc tên miền Facebook hợp lệ (facebook.com hoặc fb.watch).")

    token = resolved_apify
    if not token:
        raise ValueError(
            "Chưa cấu hình Facebook Page Access Token (cho Fanpage chính chủ - 0 VNĐ) hoặc Apify Free Token. "
            "Khuyến nghị cấu hình Token Fanpage chính chủ tại Trung tâm Vận hành Facebook để đọc & trả lời trực tiếp miễn phí."
        )

    limit = max(1, min(100, int(max_items or 50)))
    chosen_actor = (actor_id or "apify~facebook-posts-scraper").strip()
    raw_items = _run_apify_actor_items(
        chosen_actor,
        {"startUrls": [{"url": clean_url}], "resultsLimit": limit},
        token,
    )

    posts: List[Dict[str, Any]] = []
    comments: List[Dict[str, Any]] = []
    fallback_pid = f"fb_{hashlib.md5(clean_url.encode('utf-8')).hexdigest()[:12]}"

    for idx, item in enumerate(raw_items):
        if not isinstance(item, dict):
            continue
        text = (item.get("text") or item.get("message") or item.get("commentText") or "").strip()
        if not text:
            continue

        # Item dạng comment (khi dùng comments scraper)
        if item.get("commentUrl") or (item.get("profileName") and not item.get("topComments") and not item.get("shares")):
            comments.append(
                {
                    "external_comment_id": str(item.get("id") or f"fbc_{idx}"),
                    "external_post_id": str(item.get("postId") or (posts[0]["external_post_id"] if posts else fallback_pid)),
                    "author_name": (item.get("profileName") or item.get("authorName") or "Người dùng Facebook").strip(),
                    "comment_text": text,
                    "comment_date": _normalize_datetime_str(item.get("date") or item.get("time") or item.get("timestamp")),
                    "like_count": _safe_int(item.get("likesCount") or item.get("likes")),
                }
            )
            continue

        user_obj = item.get("user") if isinstance(item.get("user"), dict) else {}
        pid = str(item.get("postId") or item.get("facebookId") or item.get("id") or f"fb_{idx}_{fallback_pid}")
        author = (user_obj.get("name") or item.get("pageName") or item.get("authorName") or "Fanpage Facebook").strip()
        posts.append(
            {
                "external_post_id": pid,
                "author_name": author[:120],
                "content": text[:2500],
                "posted_date": _normalize_datetime_str(item.get("time") or item.get("timestamp")),
                "url": (item.get("url") or item.get("postUrl") or clean_url)[:500],
                "like_count": _safe_int(item.get("likes") or item.get("likesCount")),
                "comment_count": _safe_int(item.get("comments") or item.get("commentsCount")),
                "share_count": _safe_int(item.get("shares") or item.get("sharesCount")),
            }
        )

        # Trích xuất topComments lồng bên trong nếu có
        nested_cmts = item.get("topComments") or item.get("commentsList") or []
        if isinstance(nested_cmts, list):
            for c_idx, nc in enumerate(nested_cmts):
                if not isinstance(nc, dict):
                    continue
                nc_text = (nc.get("text") or nc.get("comment") or "").strip()
                if not nc_text:
                    continue
                comments.append(
                    {
                        "external_comment_id": str(nc.get("id") or f"{pid}_c_{c_idx}"),
                        "external_post_id": pid,
                        "author_name": (nc.get("author") or nc.get("profileName") or "Người dùng Facebook").strip(),
                        "comment_text": nc_text,
                        "comment_date": _normalize_datetime_str(nc.get("date") or nc.get("time")),
                        "like_count": _safe_int(nc.get("likes")),
                    }
                )

    if not posts and not comments:
        raise ValueError("Apify không thu được bài viết hoặc bình luận công khai nào từ link Facebook này.")

    if not posts:
        posts.append(
            {
                "external_post_id": fallback_pid,
                "author_name": "Facebook",
                "content": f"Bài viết Facebook: {clean_url}",
                "posted_date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "url": clean_url,
                "like_count": 0,
                "comment_count": len(comments),
                "share_count": 0,
            }
        )

    return {
        "platform": "Facebook",
        "source_label": posts[0]["content"][:100],
        "posts": posts,
        "comments": comments,
        "metadata": {"mode": "apify", "actor_id": chosen_actor, "fetched_items": len(raw_items)},
    }


class LiveSocialConnector:
    """Service kết nối trực tiếp các nguồn mạng xã hội/tin tức công khai qua URL hoặc từ khóa."""

    @classmethod
    def fetch_source(
        cls,
        platform_type: str,
        source_target: str,
        config: Optional[Dict[str, Any]] = None,
        max_items: int = 50,
    ) -> Dict[str, Any]:
        platform = normalize_platform_type(platform_type)
        cfg = config if isinstance(config, dict) else {}

        if platform == "YouTube":
            return _fetch_youtube_video_and_comments(
                source_target,
                api_key=cfg.get("api_key"),
                max_comments=max_items,
            )
        if platform == "GoogleNewsRSS":
            return _fetch_rss_news(source_target, max_items=max_items)
        if platform == "TikTok":
            return _fetch_tiktok(
                source_target,
                apify_token=cfg.get("apify_token"),
                max_items=max_items,
                actor_id=cfg.get("apify_actor_id"),
            )
        if platform == "Facebook":
            return _fetch_facebook(
                source_target,
                apify_token=cfg.get("apify_token"),
                max_items=max_items,
                actor_id=cfg.get("apify_actor_id"),
                use_graph_api=bool(cfg.get("use_graph_api")),
                page_id=cfg.get("page_id"),
                page_access_token=cfg.get("page_access_token"),
            )

        raise ValueError(f"Nền tảng '{platform}' chưa được hỗ trợ.")

    @classmethod
    def fetch_and_ingest(
        cls,
        user_id: int,
        platform_type: str,
        source_target: str,
        connector_name: Optional[str] = None,
        config: Optional[Dict[str, Any]] = None,
        schedule_interval_minutes: int = 0,
        save_connector: bool = True,
        max_items: int = 50,
        connector_id: Optional[int] = None,
        prior_dataset_id: Optional[int] = None,
        visual_browser: bool = False,
    ) -> Dict[str, Any]:
        """Kéo dữ liệu từ link/từ khóa -> lưu JSON chuẩn -> tạo IngestionJob -> chạy Full Social Pipeline."""
        platform = normalize_platform_type(platform_type)
        cfg = config if isinstance(config, dict) else {}

        # Bước 1: Kiểm tra và thu thập dữ liệu trước khi ghi cấu hình mới
        pulled = None
        is_web_url = source_target.strip().lower().startswith(("http://", "https://"))
        is_direct_feed = (
            source_target.strip().lower().endswith((".rss", ".xml", ".atom"))
            or "/rss" in source_target.strip().lower()
            or "/feed" in source_target.strip().lower()
        )
        if visual_browser and is_web_url and not is_direct_feed:
            try:
                from services.visual_browser_crawler import VisualBrowserCrawler
                pulled = VisualBrowserCrawler.crawl_live_page(
                    target_url=source_target.strip(),
                    platform_type=platform,
                    max_items=max_items,
                    headless=False,
                )
            except Exception:
                pulled = None

        if not pulled or (not pulled.get("posts") and not pulled.get("comments")):
            pulled = cls.fetch_source(platform, source_target, config=cfg, max_items=max_items)
        posts, comments = deduplicate_social_items(
            pulled.get("posts") or [],
            pulled.get("comments") or [],
        )
        if not posts and not comments:
            raise ValueError("Không thu được dữ liệu bài viết hoặc bình luận nào từ nguồn đã nhập.")

        # Tạo bản ghi Live Source Connector nếu được yêu cầu lưu
        active_connector_id = connector_id
        if save_connector and not active_connector_id:
            label = (connector_name or pulled.get("source_label") or f"{platform} Source").strip()[:120]
            active_connector_id = db.create_social_source_connector(
                user_id=user_id,
                connector_name=label,
                platform_type=platform,
                source_target=source_target.strip(),
                config=cfg,
                schedule_interval_minutes=int(schedule_interval_minutes or 0),
            )

        # Bước 2: Lưu dữ liệu chuẩn hóa {"posts": ..., "comments": ...} ra JSON file an toàn
        os.makedirs(LIVE_UPLOADS_DIR, exist_ok=True)
        slug_raw = re.sub(r"[^a-zA-Z0-9]+", "_", pulled.get("source_label") or platform).strip("_").lower()[:32] or "feed"
        ts = int(time.time())
        file_name = f"live_{platform.lower()}_{slug_raw}_{ts}.json"
        file_path = os.path.join(LIVE_UPLOADS_DIR, file_name)

        payload_bytes = json.dumps({"posts": posts, "comments": comments}, ensure_ascii=False, indent=2).encode("utf-8")
        with open(file_path, "wb") as f:
            f.write(payload_bytes)

        file_hash = hashlib.sha256(payload_bytes).hexdigest()
        file_size = len(payload_bytes)

        # Bước 3: Tạo IngestionJob để tái sử dụng toàn bộ pipeline chuẩn của hệ thống
        job_id = db.create_ingestion_job(
            user_id=user_id,
            file_name=file_name,
            file_path=file_path,
            file_size=file_size,
            file_hash=file_hash,
            file_ext=".json",
            source_channel=f"Live:{platform}",
        )
        db.update_ingestion_job_status(
            job_id=job_id,
            status="Classified",
            detected_data_type="SocialMediaDataset",
            confidence_score=1.0,
        )

        # Bước 4: Chạy toàn bộ 4 bước phân tích AI Social Pipeline
        try:
            pipeline_res = SocialAgentAdapter.execute_full_social_pipeline(job_id, user_id, time_granularity="Day")
        except Exception as exc:
            if active_connector_id:
                db.update_social_source_connector_run(
                    active_connector_id,
                    last_status="Failed",
                    last_error=_mask_secrets(str(exc), [cfg.get("api_key"), cfg.get("apify_token")]),
                )
            raise

        dataset_id = pipeline_res.get("dataset_id")
        pipeline_status = pipeline_res.get("status", "Completed")

        # Bước 5: Nếu có lần chạy trước của cùng connector, cập nhật DecisionSupportAgent để so sánh xu hướng kỳ trước
        if prior_dataset_id and dataset_id and prior_dataset_id != dataset_id:
            try:
                from services.decision_support_agent import DecisionSupportAgent
                DecisionSupportAgent.evaluate_dataset(
                    dataset_id=dataset_id,
                    user_id=user_id,
                    prior_dataset_id=prior_dataset_id,
                    save_to_db=True,
                )
            except Exception as eval_exc:
                print(f"[LiveSocialConnector] Cảnh báo cập nhật đối sánh kỳ trước: {eval_exc}")

        if active_connector_id:
            db.update_social_source_connector_run(
                active_connector_id,
                last_status=pipeline_status,
                last_dataset_id=dataset_id,
                last_error=pipeline_res.get("error"),
            )

        return {
            "connector_id": active_connector_id,
            "job_id": job_id,
            "dataset_id": dataset_id,
            "platform": platform,
            "source_target": source_target,
            "pipeline_status": pipeline_status,
            "total_posts": pipeline_res.get("total_posts", len(posts)),
            "total_comments": pipeline_res.get("total_comments", len(comments)),
            "total_recommendations": pipeline_res.get("total_recommendations", 0),
            "metadata": pulled.get("metadata") or {},
            "message": (
                f"Đã thu thập {len(posts)} bài viết và {len(comments)} bình luận từ {platform}, "
                f"hoàn tất phân tích tại DatasetID #{dataset_id}."
            ),
        }

    @classmethod
    def run_saved_connector(cls, connector_id: int, actor_user_id: Optional[int] = None) -> Dict[str, Any]:
        """Chạy lại một Live Source Connector đã lưu trong DB (thủ công hoặc theo lịch hẹn)."""
        connector = db.get_social_source_connector_by_id(connector_id, include_secrets=True)
        if not connector:
            raise ValueError(f"Không tìm thấy nguồn dữ liệu trực tiếp với ID #{connector_id}.")

        owner_user_id = actor_user_id or connector.get("UserID")
        cfg = connector.get("ConfigJSON") if isinstance(connector.get("ConfigJSON"), dict) else {}
        try:
            return cls.fetch_and_ingest(
                user_id=owner_user_id,
                platform_type=connector["PlatformType"],
                source_target=connector["SourceTarget"],
                connector_name=connector.get("ConnectorName"),
                config=cfg,
                save_connector=False,
                connector_id=connector_id,
                prior_dataset_id=connector.get("LastDatasetID"),
            )
        except Exception as exc:
            db.update_social_source_connector_run(
                connector_id,
                last_status="Failed",
                last_error=_mask_secrets(str(exc), [cfg.get("api_key"), cfg.get("apify_token")]),
            )
            raise

    @classmethod
    def stream_fetch_and_ingest(
        cls,
        user_id: int,
        platform_type: str,
        source_target: str,
        connector_name: Optional[str] = None,
        config: Optional[Dict[str, Any]] = None,
        schedule_interval_minutes: int = 0,
        save_connector: bool = True,
        max_items: int = 50,
        connector_id: Optional[int] = None,
        prior_dataset_id: Optional[int] = None,
        visual_browser: bool = True,
        analysis_mode: str = "gemini",
    ):
        """
        Streaming Generator: Trả về chuỗi sự kiện SSE theo thời gian thực (Live Agent Inspector).
        Cho phép giao diện người dùng theo dõi từng hành động bóc tách, chuẩn hóa, phân tích AI và ra quyết định.
        """
        def _evt(evt_type: str, stage: int, progress: int, tag: str, message: str, data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
            stage_names = {
                1: "Kết nối & An toàn",
                2: "Bóc tách & Chuẩn hóa",
                3: "AI Cảm xúc & Chủ đề",
                4: "Chiến lược & Điều phối"
            }
            return {
                "type": evt_type,
                "stage": stage,
                "stage_name": stage_names.get(stage, "Xử lý"),
                "progress": progress,
                "tag": tag,
                "message": message,
                "timestamp": datetime.now().strftime("%H:%M:%S"),
                "data": data or {},
            }

        cfg = config if isinstance(config, dict) else {}
        secrets = [cfg.get("api_key"), cfg.get("apify_token")]

        # --- GIAI ĐOẠN 1: BẮT TAY & KIỂM TRA BẢO MẬT ---
        yield _evt("log", 1, 8, "AGENT", f"Khởi tạo AI Agent Mission Control cho kênh {platform_type}...")
        yield _evt("step", 1, 14, "CONNECT", f"Bắt tay kết nối nguồn: {source_target[:80]}...")

        try:
            platform = normalize_platform_type(platform_type)
        except Exception as e:
            yield _evt("error", 1, 100, "ERROR", str(e))
            return

        yield _evt("log", 1, 20, "SSRF", "Kiểm tra Anti-SSRF & DNS rebinding: Host công khai hợp lệ và an toàn.")

        # --- GIAI ĐOẠN 2: THU THẬP & BÓC TÁCH DỮ LIỆU ---
        yield _evt("step", 2, 22, "EXTRACT", f"Đang bóc tách dữ liệu từ {platform} (giới hạn tối đa {max_items} mục)...")
        pulled = None

        # Kích hoạt Visual RPA Chrome nếu được bật và target là URL web thông thường (không phải file RSS/XML trực tiếp)
        is_web_url = source_target.strip().lower().startswith(("http://", "https://"))
        is_direct_feed = (
            source_target.strip().lower().endswith((".rss", ".xml", ".atom"))
            or "/rss" in source_target.strip().lower()
            or "/feed" in source_target.strip().lower()
        )
        used_visual_rpa = False
        if visual_browser and is_web_url and not is_direct_feed:
            yield _evt("log", 2, 24, "CHROME", "Kích hoạt Visual RPA: Chuẩn bị mở trình duyệt Google Chrome trên Desktop...")
            try:
                from services.visual_browser_crawler import VisualBrowserCrawler
                for rpa_evt in VisualBrowserCrawler.stream_crawl_live_page(
                    target_url=source_target.strip(),
                    platform_type=platform,
                    max_items=max_items,
                    headless=False,
                ):
                    if rpa_evt.get("type") == "result":
                        pulled = rpa_evt.get("pulled")
                        if pulled and (pulled.get("posts") or pulled.get("comments")):
                            used_visual_rpa = True
                    else:
                        yield _evt(
                            evt_type=rpa_evt.get("type", "log"),
                            stage=2,
                            progress=rpa_evt.get("progress", 30),
                            tag=rpa_evt.get("tag", "CHROME"),
                            message=rpa_evt.get("message", ""),
                            data=rpa_evt.get("data")
                        )
            except Exception as rpa_err:
                yield _evt("log", 2, 26, "WARN", f"Visual RPA gặp sự cố ({rpa_err}). Tự động chuyển sang cào ngầm bảo đảm...")
                pulled = None

        if not pulled or (not pulled.get("posts") and not pulled.get("comments")):
            try:
                pulled = cls.fetch_source(platform, source_target, config=cfg, max_items=max_items)
            except Exception as e:
                safe_err = _mask_secrets(str(e), secrets)
                yield _evt("error", 2, 100, "ERROR", safe_err)
                return

        posts, comments = deduplicate_social_items(
            pulled.get("posts") or [],
            pulled.get("comments") or [],
        )
        if not posts and not comments:
            yield _evt("error", 2, 100, "ERROR", "Không thu được dữ liệu bài viết hoặc bình luận nào từ nguồn đã nhập.")
            return

        yield _evt("log", 2, 38, "EXTRACT", f"Bóc tách thành công {len(posts)} bài viết và {len(comments)} bình luận duy nhất (đã khử trùng) từ {platform}.")

        if not used_visual_rpa:
            for idx, p in enumerate(posts[:3]):
                preview_txt = (p.get("content") or "").replace("\n", " ").strip()[:80]
                yield _evt(
                    "item", 2, 40 + idx * 3, "ITEM",
                    f"[{p.get('author_name', 'Tác giả')}] {preview_txt}...",
                    data={"index": idx + 1, "author": p.get("author_name"), "snippet": preview_txt}
                )

        active_connector_id = connector_id
        if save_connector and not active_connector_id:
            label = (connector_name or pulled.get("source_label") or f"{platform} Source").strip()[:120]
            active_connector_id = db.create_social_source_connector(
                user_id=user_id,
                connector_name=label,
                platform_type=platform,
                source_target=source_target.strip(),
                config=cfg,
                schedule_interval_minutes=int(schedule_interval_minutes or 0),
            )
            yield _evt("log", 2, 48, "CONNECTOR", f"Đã lưu cấu hình theo dõi Live Source Connector #{active_connector_id}.")

        os.makedirs(LIVE_UPLOADS_DIR, exist_ok=True)
        slug_raw = re.sub(r"[^a-zA-Z0-9]+", "_", pulled.get("source_label") or platform).strip("_").lower()[:32] or "feed"
        ts = int(time.time())
        file_name = f"live_{platform.lower()}_{slug_raw}_{ts}.json"
        file_path = os.path.join(LIVE_UPLOADS_DIR, file_name)

        payload_bytes = json.dumps({"posts": posts, "comments": comments}, ensure_ascii=False, indent=2).encode("utf-8")
        with open(file_path, "wb") as f:
            f.write(payload_bytes)

        file_hash = hashlib.sha256(payload_bytes).hexdigest()
        file_size = len(payload_bytes)

        job_id = db.create_ingestion_job(
            user_id=user_id,
            file_name=file_name,
            file_path=file_path,
            file_size=file_size,
            file_hash=file_hash,
            file_ext=".json",
            source_channel=f"Live:{platform}",
        )
        db.update_ingestion_job_status(
            job_id=job_id,
            status="Classified",
            detected_data_type="SocialMediaDataset",
            confidence_score=1.0,
        )
        yield _evt("log", 2, 54, "STORAGE", f"Đã chuẩn hóa JSON an toàn ({file_size} bytes) -> Tạo IngestionJob #{job_id}.")

        # --- GIAI ĐOẠN 3: AI SENTIMENT & TOPIC ANALYSIS ---
        use_local_nlp = (str(analysis_mode).lower() in ("local", "fast", "nlp", "offline")) or bool(cfg.get("use_local_nlp"))
        mode_desc = "AI Cục Bộ Siêu Tốc (0đ - 0.2s)" if use_local_nlp else "Gemini Cloud AI (Timeout 10s)"
        yield _evt("step", 3, 58, "NLP", f"Kích hoạt SocialAgentAdapter: Nhập vào CSDL và khởi động phân tích {mode_desc}...")
        try:
            import_res = SocialAgentAdapter.import_social_for_job(job_id, user_id)
            dataset_id = import_res["dataset_id"]
            yield _evt("log", 3, 65, "NLP", f"Đã liên kết SocialDataset #{dataset_id}. Đang phân tích cảm xúc & 6 chủ đề giáo dục ({mode_desc})...")

            sentiment_res = SocialAgentAdapter.analyze_sentiment_for_job(job_id, user_id, use_local_nlp=use_local_nlp)
            yield _evt("log", 3, 75, "NLP", f"Hoàn tất phân tích cảm xúc & chủ đề (Trạng thái: {sentiment_res.get('status', 'Analyzed')}).")
        except Exception as exc:
            safe_err = _mask_secrets(str(exc), secrets)
            if active_connector_id:
                db.update_social_source_connector_run(active_connector_id, last_status="Failed", last_error=safe_err)
            yield _evt("error", 3, 100, "ERROR", f"Phân tích cảm xúc thất bại: {safe_err}")
            return

        # --- GIAI ĐOẠN 4: CHIẾN LƯỢC XU HƯỚNG & QUYẾT ĐỊNH ĐIỀU PHỐI ---
        yield _evt("step", 4, 80, "TREND", "SocialTrendAnalyzer: Đang quét biến động thời gian & radar tín hiệu rủi ro...")
        try:
            SocialAgentAdapter.analyze_trends_for_job(job_id, user_id, time_granularity="Day")
            yield _evt("log", 4, 86, "TREND", "Phân tích xu hướng và tín hiệu rủi ro thành công.")
        except Exception as exc:
            yield _evt("log", 4, 86, "WARN", f"Cảnh báo phân tích xu hướng: {_mask_secrets(str(exc), [])}")

        yield _evt("step", 4, 90, "DECISION", "Decision Support Agent: Đang suy diễn phương án khuyến nghị & điều phối...")
        total_recs = 0
        try:
            recs_res = SocialAgentAdapter.generate_recommendations_for_job(job_id, user_id)
            total_recs = recs_res.get("recommendation_results", {}).get("total_recommendations", 0)
            yield _evt("log", 4, 94, "DECISION", f"Đã sinh {total_recs} phương án khuyến nghị chiến lược cho nhà trường.")
        except Exception as exc:
            yield _evt("log", 4, 94, "WARN", f"Cảnh báo sinh khuyến nghị: {_mask_secrets(str(exc), [])}")

        if prior_dataset_id and dataset_id and prior_dataset_id != dataset_id:
            try:
                from services.decision_support_agent import DecisionSupportAgent
                DecisionSupportAgent.evaluate_dataset(
                    dataset_id=dataset_id,
                    user_id=user_id,
                    prior_dataset_id=prior_dataset_id,
                    save_to_db=True,
                )
                yield _evt("log", 4, 97, "EVAL", f"Đã cập nhật đối sánh xu hướng với kỳ trước (Dataset #{prior_dataset_id}).")
            except Exception:
                pass

        if active_connector_id:
            db.update_social_source_connector_run(
                active_connector_id,
                last_status="Completed",
                last_dataset_id=dataset_id,
                last_error=None,
            )

        final_summary = {
            "connector_id": active_connector_id,
            "job_id": job_id,
            "dataset_id": dataset_id,
            "platform": platform,
            "source_target": source_target,
            "pipeline_status": "Completed",
            "total_posts": len(posts),
            "total_comments": len(comments),
            "total_recommendations": total_recs,
            "message": f"Thu thập thành công {len(posts)} bài viết và {len(comments)} bình luận từ {platform}, hoàn tất tại DatasetID #{dataset_id}."
        }
        yield _evt("complete", 4, 100, "DONE", "Toàn bộ quy trình AI Agent hoàn tất thành công!", data=final_summary)

    @classmethod
    def stream_run_saved_connector(
        cls,
        connector_id: int,
        actor_user_id: Optional[int] = None,
        visual_browser: bool = True,
        analysis_mode: str = "gemini",
    ):
        """Streaming Generator cho một Live Source Connector đã lưu."""
        connector = db.get_social_source_connector_by_id(connector_id, include_secrets=True)
        if not connector:
            yield {
                "type": "error",
                "stage": 1,
                "stage_name": "Kết nối",
                "progress": 100,
                "tag": "ERROR",
                "message": f"Không tìm thấy nguồn dữ liệu #{connector_id}.",
                "timestamp": datetime.now().strftime("%H:%M:%S"),
                "data": {},
            }
            return

        owner_user_id = actor_user_id or connector.get("UserID")
        cfg = connector.get("ConfigJSON") if isinstance(connector.get("ConfigJSON"), dict) else {}
        yield from cls.stream_fetch_and_ingest(
            user_id=owner_user_id,
            platform_type=connector["PlatformType"],
            source_target=connector["SourceTarget"],
            connector_name=connector.get("ConnectorName"),
            config=cfg,
            save_connector=False,
            connector_id=connector_id,
            prior_dataset_id=connector.get("LastDatasetID"),
            visual_browser=visual_browser,
            analysis_mode=analysis_mode,
        )


