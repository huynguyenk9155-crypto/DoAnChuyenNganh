import os
import threading
from typing import Optional, Set

import database as db
from services.live_social_connector import LiveSocialConnector, _mask_secrets


class LiveSourceScheduler:
    """
    Bộ lập lịch nhẹ chạy nền kiểm tra và kéo dữ liệu tự động cho các Live Source Connectors
    có cấu hình chu kỳ quét (ScheduleIntervalMinutes > 0).
    """

    POLL_INTERVAL_SECONDS = 60
    _lock = threading.Lock()
    _thread: Optional[threading.Thread] = None
    _stop_event = threading.Event()
    _in_flight_connectors: Set[int] = set()

    @classmethod
    def start_if_needed(cls, debug_mode: bool = False) -> bool:
        """
        Khởi động thread chạy nền an toàn với Werkzeug reloader.
        Trong chế độ Flask debug + reloader, chỉ khởi chạy ở worker process thực tế (WERKZEUG_RUN_MAIN == 'true').
        """
        if debug_mode and os.environ.get("WERKZEUG_RUN_MAIN") != "true":
            return False

        with cls._lock:
            if cls._thread is not None and cls._thread.is_alive():
                return False
            cls._stop_event.clear()
            cls._thread = threading.Thread(
                target=cls._run_loop,
                name="LiveSourceScheduler",
                daemon=True,
            )
            cls._thread.start()
            print("[LiveSourceScheduler] Đã khởi động bộ lập lịch thu thập nguồn dữ liệu tự động.")
            return True

    @classmethod
    def stop(cls, timeout: float = 2.0) -> None:
        cls._stop_event.set()
        with cls._lock:
            t = cls._thread
        if t and t.is_alive():
            t.join(timeout=timeout)

    @classmethod
    def _run_loop(cls) -> None:
        # Chờ ngắn sau khi server khởi động để DB và app sẵn sàng hoàn toàn
        if cls._stop_event.wait(5):
            return

        while not cls._stop_event.is_set():
            try:
                cls.run_due_connectors_once()
            except Exception as exc:
                print(f"[LiveSourceScheduler] Lỗi vòng lặp kiểm tra lịch: {exc}")

            if cls._stop_event.wait(cls.POLL_INTERVAL_SECONDS):
                break

    @classmethod
    def run_due_connectors_once(cls) -> int:
        """Quét 1 lượt các connector đã đến hạn và thực thi an toàn."""
        due_connectors = db.get_social_source_connectors(only_due=True, include_secrets=True) or []
        executed = 0

        for conn in due_connectors:
            cid = conn.get("ConnectorID")
            if not cid:
                continue

            with cls._lock:
                if cid in cls._in_flight_connectors:
                    continue
                cls._in_flight_connectors.add(cid)

            try:
                res = LiveSocialConnector.run_saved_connector(cid, actor_user_id=conn.get("UserID"))
                executed += 1
                print(
                    f"[LiveSourceScheduler] Đã quét tự động Connector #{cid} "
                    f"({conn.get('PlatformType')}): DatasetID #{res.get('dataset_id')}."
                )
            except Exception as exc:
                cfg = conn.get("ConfigJSON") if isinstance(conn.get("ConfigJSON"), dict) else {}
                safe_err = _mask_secrets(str(exc), [cfg.get("api_key"), cfg.get("apify_token")])
                print(f"[LiveSourceScheduler] Lỗi khi quét Connector #{cid}: {safe_err}")
            finally:
                with cls._lock:
                    cls._in_flight_connectors.discard(cid)

        return executed

