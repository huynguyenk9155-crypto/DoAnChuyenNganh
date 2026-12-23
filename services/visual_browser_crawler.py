import os
import re
import time
import hashlib
from datetime import datetime
from typing import Dict, List, Any, Optional, Callable, Iterator
from urllib.parse import urlparse, urljoin


HUD_INJECTION_SCRIPT = """
(() => {
    if (document.getElementById('ai-agent-visual-hud')) return;

    const style = document.createElement('style');
    style.id = 'ai-agent-hud-styles';
    style.innerHTML = `
        @keyframes aiScanLaser {
            0% { top: 0%; opacity: 0.9; }
            50% { opacity: 1; }
            100% { top: 100%; opacity: 0.9; }
        }
        @keyframes aiPulseDot {
            0% { transform: scale(0.95); box-shadow: 0 0 0 0 rgba(34, 197, 94, 0.7); }
            70% { transform: scale(1); box-shadow: 0 0 0 10px rgba(34, 197, 94, 0); }
            100% { transform: scale(0.95); box-shadow: 0 0 0 0 rgba(34, 197, 94, 0); }
        }
        .ai-scanned-highlight {
            outline: 3px solid #22c55e !important;
            box-shadow: 0 0 25px rgba(34, 197, 94, 0.75) !important;
            background-color: rgba(34, 197, 94, 0.08) !important;
            transition: all 0.35s ease-in-out !important;
            position: relative !important;
        }
        .ai-scanned-badge {
            position: absolute !important;
            top: -10px !important;
            right: 10px !important;
            background: #0f172a !important;
            color: #38bdf8 !important;
            border: 1px solid #0284c7 !important;
            font-size: 11px !important;
            font-weight: 700 !important;
            padding: 2px 8px !important;
            border-radius: 12px !important;
            z-index: 999999 !important;
            box-shadow: 0 2px 8px rgba(0,0,0,0.4) !important;
            font-family: ui-monospace, monospace !important;
        }
    `;
    document.head.appendChild(style);

    const hud = document.createElement('div');
    hud.id = 'ai-agent-visual-hud';
    hud.style.cssText = `
        position: fixed;
        top: 0;
        left: 0;
        right: 0;
        z-index: 99999999;
        background: rgba(15, 23, 42, 0.96);
        backdrop-filter: blur(10px);
        color: #f8fafc;
        padding: 10px 24px;
        display: flex;
        justify-content: space-between;
        align-items: center;
        font-family: system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
        box-shadow: 0 6px 25px rgba(0,0,0,0.6);
        border-bottom: 2px solid #38bdf8;
    `;

    hud.innerHTML = `
        <div style="display:flex;align-items:center;gap:14px;">
            <span style="display:inline-block;width:12px;height:12px;border-radius:50%;background:#22c55e;animation:aiPulseDot 1.6s infinite;"></span>
            <strong style="font-size:13px;letter-spacing:0.5px;color:#f8fafc;font-family:ui-monospace,monospace;">🤖 AI AGENT VISUAL RPA INSPECTOR</strong>
            <span style="background:#1e293b;color:#38bdf8;padding:3px 10px;border-radius:12px;font-size:11px;font-weight:700;border:1px solid #0284c7;">ĐANG QUÉT MÀN HÌNH THẬT</span>
        </div>
        <div style="display:flex;align-items:center;gap:16px;">
            <div id="ai-hud-status" style="font-size:12px;color:#cbd5e1;font-weight:500;">
                <i class="fas fa-radar"></i> Khởi tạo môi trường tự động hóa trình duyệt...
            </div>
            <div id="ai-hud-counter" style="background:#0284c7;color:#fff;padding:2px 10px;border-radius:10px;font-size:11px;font-weight:700;font-family:monospace;">
                0 BÀI
            </div>
        </div>
    `;
    document.body.appendChild(hud);

    document.body.style.marginTop = '45px';
})();
"""


class VisualBrowserCrawler:
    """
    Service tự động hóa trình duyệt Google Chrome có giao diện thật (Headed Playwright RPA).
    Người dùng nhìn thấy Chrome tự bật lên màn hình, cuộn chuột và viền sáng (highlight)
    từng bài viết trong khi cào dữ liệu sống.
    """

    @classmethod
    def stream_crawl_live_page(
        cls,
        target_url: str,
        platform_type: str = "GoogleNewsRSS",
        max_items: int = 20,
        headless: bool = False,
    ) -> Iterator[Dict[str, Any]]:
        """
        Streaming Generator: Khởi động Chrome thật, highlight từng phần tử trên trang,
        yield các sự kiện SSE theo thời gian thực và cuối cùng yield {"type": "result", "pulled": ...}.
        """
        from playwright.sync_api import sync_playwright

        yield {
            "type": "log",
            "stage": 2,
            "progress": 22,
            "tag": "CHROME",
            "message": "Khởi động trình duyệt Google Chrome có giao diện thật trên Desktop (Visual RPA)...",
            "timestamp": datetime.now().strftime("%H:%M:%S"),
        }

        posts: List[Dict[str, Any]] = []
        comments: List[Dict[str, Any]] = []

        with sync_playwright() as p:
            launch_args = [
                "--start-maximized",
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
            ]
            try:
                browser = p.chromium.launch(
                    channel="chrome",
                    headless=headless,
                    args=launch_args,
                )
            except Exception:
                browser = p.chromium.launch(
                    headless=headless,
                    args=launch_args,
                )

            context = browser.new_context(
                no_viewport=True,
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
                ),
            )
            page = context.new_page()

            yield {
                "type": "log",
                "stage": 2,
                "progress": 25,
                "tag": "NET",
                "message": f"Chrome đang điều hướng đến trang đích: {target_url}",
                "timestamp": datetime.now().strftime("%H:%M:%S"),
            }

            try:
                page.goto(target_url, wait_until="domcontentloaded", timeout=40000)
            except Exception as e:
                browser.close()
                raise RuntimeError(f"Không thể tải trang {target_url} trong Chrome: {e}")

            try:
                page.evaluate(HUD_INJECTION_SCRIPT)
            except Exception:
                pass

            page_title = page.title()
            yield {
                "type": "log",
                "stage": 2,
                "progress": 28,
                "tag": "DOM",
                "message": f"Trang web đã tải xong: '{page_title[:60]}...'",
                "timestamp": datetime.now().strftime("%H:%M:%S"),
            }

            host = (urlparse(target_url).hostname or "").lower()

            if "youtube.com" in host or "youtu.be" in host:
                yield from cls._stream_scrape_youtube_visual(page, target_url, max_items, posts, comments)
            else:
                yield from cls._stream_scrape_news_visual(page, target_url, max_items, posts)

            try:
                page.evaluate(f"""
                    (() => {{
                        const status = document.getElementById('ai-hud-status');
                        if (status) {{
                            status.innerHTML = '<span style="color:#22c55e;font-weight:700;">✔ ĐÃ QUÉT XONG {len(posts)} MỤC! Đang chuyển dữ liệu về AI Agent...</span>';
                        }}
                    }})()
                """)
            except Exception:
                pass

            time.sleep(1.0)
            browser.close()

        yield {
            "type": "log",
            "stage": 2,
            "progress": 40,
            "tag": "CHROME",
            "message": f"Đã đóng trình duyệt Chrome. Thu được {len(posts)} bài viết và {len(comments)} bình luận thực tế.",
            "timestamp": datetime.now().strftime("%H:%M:%S"),
        }

        pulled_data = {
            "platform": platform_type,
            "source_label": (posts[0]["content"][:80] if posts else page_title)[:120],
            "posts": posts,
            "comments": comments,
            "metadata": {
                "mode": "visual_chrome_rpa",
                "target_url": target_url,
                "total_posts": len(posts),
                "total_comments": len(comments),
            },
        }

        yield {
            "type": "result",
            "pulled": pulled_data,
        }

    @classmethod
    def crawl_live_page(
        cls,
        target_url: str,
        platform_type: str = "GoogleNewsRSS",
        max_items: int = 20,
        headless: bool = False,
        on_event: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> Dict[str, Any]:
        """Phương thức đồng bộ tương thích ngược."""
        pulled = None
        for evt in cls.stream_crawl_live_page(target_url, platform_type, max_items, headless):
            if evt.get("type") == "result":
                pulled = evt.get("pulled")
            elif on_event:
                on_event(evt)
        return pulled or {"platform": platform_type, "posts": [], "comments": []}

    @classmethod
    def _stream_scrape_news_visual(
        cls,
        page,
        target_url: str,
        max_items: int,
        posts: List[Dict[str, Any]],
    ) -> Iterator[Dict[str, Any]]:
        """Bóc tách bài viết tin tức và viền sáng từng bài trên trang."""
        article_selectors = [
            "article.item-news",
            ".item-news",
            ".article-item",
            "article",
            ".box-category-item",
            ".story",
            ".news-item",
            ".item-first",
            ".title-news",
        ]

        found_elements = []
        for sel in article_selectors:
            els = page.query_selector_all(sel)
            if len(els) >= 3:
                found_elements = els
                break

        if not found_elements:
            found_elements = page.query_selector_all("article, .article-item, h2, h3")

        seen_titles = set()
        count = 0

        for el in found_elements:
            if count >= max_items:
                break

            try:
                title = ""
                for t_sel in ["h1, h2, h3", ".article-title", ".title-news", "a"]:
                    for t_el in el.query_selector_all(t_sel):
                        txt = (t_el.inner_text() or "").strip()
                        if len(txt) >= 12 and txt not in seen_titles:
                            title = txt
                            break
                    if title:
                        break

                if not title or title in seen_titles:
                    continue

                seen_titles.add(title)

                desc_el = el.query_selector("p.description, .lead, .sapo, p")
                desc = (desc_el.inner_text().strip() if desc_el else "")

                link_el = el.query_selector("a[href]")
                raw_href = link_el.get_attribute("href") if link_el else ""
                full_link = urljoin(target_url, raw_href) if raw_href else target_url

                el.scroll_into_view_if_needed(timeout=2500)
                count += 1

                page.evaluate("""
                    ([el, count]) => {
                        el.classList.add('ai-scanned-highlight');
                        const badge = document.createElement('div');
                        badge.className = 'ai-scanned-badge';
                        badge.innerText = 'AI SCANNED #' + count;
                        el.style.position = 'relative';
                        el.appendChild(badge);

                        const counter = document.getElementById('ai-hud-counter');
                        if (counter) counter.innerText = count + ' BÀI';

                        const status = document.getElementById('ai-hud-status');
                        if (status) status.innerText = 'Đang quét bài #' + count + '...';
                    }
                """, [el, count])

                content = f"{title}\n{desc}".strip() if desc and desc not in title else title
                ext_id = f"rpa_{hashlib.md5(title.encode('utf-8')).hexdigest()[:14]}"

                post_item = {
                    "external_post_id": ext_id,
                    "author_name": (urlparse(target_url).hostname or "Báo chí").replace("www.", ""),
                    "content": content[:2500],
                    "posted_date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "url": full_link[:500],
                    "like_count": 0,
                    "comment_count": 0,
                    "share_count": 0,
                }
                posts.append(post_item)

                yield {
                    "type": "item",
                    "stage": 2,
                    "progress": min(38, 28 + count),
                    "tag": "ITEM",
                    "message": f"Robot đã bóc tách & highlight bài #{count}: {title[:70]}...",
                    "timestamp": datetime.now().strftime("%H:%M:%S"),
                    "data": {
                        "index": count,
                        "author": post_item["author_name"],
                        "snippet": title[:90],
                    },
                }

                time.sleep(0.4)

            except Exception:
                continue

    @classmethod
    def _stream_scrape_youtube_visual(
        cls,
        page,
        target_url: str,
        max_items: int,
        posts: List[Dict[str, Any]],
        comments: List[Dict[str, Any]],
    ) -> Iterator[Dict[str, Any]]:
        """Quét video và bình luận YouTube có giao diện."""
        try:
            page.wait_for_selector("h1.ytd-watch-metadata, #title h1, h1", timeout=12000)
        except Exception:
            pass

        title = page.title().replace("- YouTube", "").strip() or "YouTube Video"
        # Trích xuất đúng Video ID của YouTube (nếu có) để đồng bộ với API trả lời trực tiếp
        from urllib.parse import parse_qs
        parsed_yt = urlparse(target_url)
        yt_vid = (parse_qs(parsed_yt.query).get("v") or [None])[0]
        if not yt_vid:
            yt_parts = [p for p in parsed_yt.path.split("/") if p]
            if "youtu.be" in (parsed_yt.hostname or "").lower() and yt_parts:
                yt_vid = yt_parts[0]
            elif len(yt_parts) >= 2 and yt_parts[0] in ("shorts", "live", "embed"):
                yt_vid = yt_parts[1]
        ext_pid = f"yt_{yt_vid}" if yt_vid else f"yt_{hashlib.md5(target_url.encode('utf-8')).hexdigest()[:12]}"

        try:
            title_el = page.query_selector("h1.ytd-watch-metadata, #title h1, h1")
            if title_el:
                title_el.scroll_into_view_if_needed()
                page.evaluate("""
                    (el) => {
                        el.classList.add('ai-scanned-highlight');
                        const status = document.getElementById('ai-hud-status');
                        if (status) status.innerText = 'Đã quét tiêu đề Video YouTube!';
                    }
                """, title_el)
                title = title_el.inner_text().strip() or title
        except Exception:
            pass

        post_item = {
            "external_post_id": ext_pid,
            "author_name": "Kênh YouTube",
            "content": title[:2000],
            "posted_date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "url": target_url[:500],
            "like_count": 0,
            "comment_count": 0,
            "share_count": 0,
        }
        posts.append(post_item)

        yield {
            "type": "item",
            "stage": 2,
            "progress": 30,
            "tag": "ITEM",
            "message": f"Robot đã quét tiêu đề Video: {title[:75]}...",
            "timestamp": datetime.now().strftime("%H:%M:%S"),
            "data": {
                "index": 1,
                "author": post_item["author_name"],
                "snippet": title[:90],
            },
        }

        page.evaluate("window.scrollBy(0, 500)")
        time.sleep(0.8)
        page.evaluate("window.scrollBy(0, 400)")
        time.sleep(0.8)

        # CHỈ chọn thẻ cha ytd-comment-thread-renderer để tránh khớp trùng thẻ con #comment bên trong
        cmt_elements = page.query_selector_all("ytd-comment-thread-renderer")
        if not cmt_elements:
            cmt_elements = page.query_selector_all("ytd-comment-view-model, ytd-comment-renderer")

        seen_signatures = set()
        seen_real_cids = set()
        count = 0
        for cel in cmt_elements:
            if count >= max_items:
                break
            try:
                cel.scroll_into_view_if_needed(timeout=2000)
                content_el = cel.query_selector("#content-text, .comment-content")
                c_text = (content_el.inner_text() if content_el else "").strip()
                if not c_text:
                    continue

                author_el = cel.query_selector("#author-text, .author")
                author = (author_el.inner_text() if author_el else "Người xem").strip()

                # Thử lấy Comment ID thật từ link permalink (?lc=Ugw...) nếu có trên DOM YouTube
                real_cid = None
                try:
                    link_el = cel.query_selector('a[href*="lc="]')
                    href = link_el.get_attribute("href") if link_el else None
                    if href:
                        lc_vals = parse_qs(urlparse(href).query).get("lc")
                        if lc_vals and lc_vals[0]:
                            real_cid = lc_vals[0].strip()
                except Exception:
                    real_cid = None

                # Chống trùng lặp tuyệt đối theo (real_cid) và (author, normalized_text)
                norm_sig = (author.lower(), re.sub(r"\s+", " ", c_text).strip().lower())
                if (real_cid and real_cid in seen_real_cids) or norm_sig in seen_signatures:
                    continue
                seen_signatures.add(norm_sig)
                if real_cid:
                    seen_real_cids.add(real_cid)

                count += 1
                page.evaluate("""
                    ([el, count]) => {
                        el.classList.add('ai-scanned-highlight');
                        const counter = document.getElementById('ai-hud-counter');
                        if (counter) counter.innerText = count + ' CMTS';
                        const status = document.getElementById('ai-hud-status');
                        if (status) status.innerText = 'Đang quét bình luận #' + count + '...';
                    }
                """, [cel, count])

                c_item = {
                    "external_comment_id": real_cid or f"ytc_rpa_{count}",
                    "external_post_id": ext_pid,
                    "author_name": author[:100],
                    "comment_text": c_text[:2000],
                    "comment_date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "like_count": 0,
                }
                comments.append(c_item)

                yield {
                    "type": "item",
                    "stage": 2,
                    "progress": min(38, 30 + count),
                    "tag": "ITEM",
                    "message": f"Bình luận #{count} từ {author}: {c_text[:70]}...",
                    "timestamp": datetime.now().strftime("%H:%M:%S"),
                    "data": {
                        "index": count,
                        "author": author,
                        "snippet": c_text[:90],
                    },
                }
                time.sleep(0.35)
            except Exception:
                continue
