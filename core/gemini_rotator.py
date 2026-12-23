"""
Module Quản lý & Xoay vòng Gemini API Keys Tự động (Round-Robin Rotator)
Hỗ trợ chuyển đổi key khi hết hạn ngạch (429/Quota) và tự động dùng model dự phòng.
"""

import os
from core.db_connection import get_connection

_raw_keys = os.getenv("GEMINI_API_KEYS", "")
GEMINI_API_KEYS = [k.strip() for k in _raw_keys.split(",") if k.strip()]
GEMINI_MODEL_NAME = os.getenv("GEMINI_MODEL_NAME", "gemini-2.5-flash")

_ROTATABLE_ERROR_KEYWORDS = [
    'quota', 'resource exhausted', '429',
    'rate limit', 'rateLimitExceeded', 'too many requests',
    'expired', 'invalid', 'unauthenticated', '400'
]

class GeminiKeyRotator:
    """
    Quản lý danh sách Gemini API keys và tự động xoay vòng (round-robin)
    khi key hiện tại gặp lỗi quota / rate-limit.
    """

    def __init__(self, keys: list = None, model_name: str = None):
        import google.generativeai as genai
        self._genai = genai

        db_keys = []
        try:
            conn = get_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT ConfigValue FROM SystemConfigs WHERE ConfigKey = 'APIKeys'")
            row = cursor.fetchone()
            if row and row[0]:
                db_keys = [k.strip() for k in row[0].replace('\r', '').split('\n') if k.strip()]
            conn.close()
        except Exception:
            pass

        self._keys = [k for k in (keys or db_keys or GEMINI_API_KEYS) if k and 'REPLACE_WITH' not in k]
        if not self._keys:
            raise ValueError(
                "Chưa cấu hình Gemini API Key! "
                "Hãy thêm ít nhất 1 key hợp lệ vào Cấu hình AI hoặc trong .env"
            )
        self._model_name = model_name or GEMINI_MODEL_NAME
        self._index = 0
        self._model = None
        self._apply_current_key()

    def _apply_current_key(self):
        """Cấu hình genai với key tại vị trí _index hiện tại."""
        key = self._keys[self._index]
        self._genai.configure(api_key=key)
        self._model = self._genai.GenerativeModel(self._model_name)
        try:
            print(f"[KeyRotator] Dang dung Key #{self._index + 1} ({'*' * 8}{key[-6:]})")
        except Exception:
            pass

    def _rotate(self):
        """Chuyển sang key kế tiếp theo vòng tròn."""
        self._index = (self._index + 1) % len(self._keys)
        self._apply_current_key()

    @staticmethod
    def _is_rotatable_error(err: Exception) -> bool:
        err_str = str(err).lower()
        return any(kw in err_str for kw in _ROTATABLE_ERROR_KEYWORDS)

    def get_model(self):
        """Trả về GenerativeModel đang dùng."""
        return self._model

    def get_current_api_key(self):
        """Trả về API key hiện tại đang dùng."""
        return self._keys[self._index]

    def generate(self, prompt: str, generation_config=None, target_model=None):
        """
        Gọi model.generate_content(). Tự xoay key khi gặp lỗi quota hoặc model không tồn tại.
        """
        models_to_try = []
        if target_model:
            models_to_try.append(target_model)
        if self._model_name not in models_to_try:
            models_to_try.append(self._model_name)

        fallback_models = ["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-flash-latest", "gemini-3.8-flash"]
        for m in fallback_models:
            if m not in models_to_try:
                models_to_try.append(m)

        last_err = None

        for current_model in models_to_try:
            start_index = self._index
            attempts = 0

            while attempts < len(self._keys):
                try:
                    model_to_use = self._genai.GenerativeModel(current_model)
                    if generation_config:
                        return model_to_use.generate_content(prompt, generation_config=generation_config)
                    return model_to_use.generate_content(prompt)
                except Exception as e:
                    err_str = str(e).lower()
                    if 'not_found' in err_str or '404' in err_str:
                        print(f"[KeyRotator] Model '{current_model}' không tồn tại. Đổi model...")
                        break

                    if self._is_rotatable_error(e):
                        print(f"[KeyRotator] Model '{current_model}' - Key #{self._index + 1} gặp lỗi/quota → Đổi key…")
                        last_err = e
                        self._rotate()
                        attempts += 1
                        if self._index == start_index:
                            break
                    else:
                        raise

            print(f"[KeyRotator] Hết quota tất cả các key với model '{current_model}'. Chuyển sang model dự phòng...")

        raise Exception(
            f"Tất cả {len(self._keys)} API key đều gặp lỗi trên tất cả các model dự phòng.\n"
            f"Lỗi cuối cùng: {last_err}"
        )

_key_rotator: GeminiKeyRotator | None = None

def get_key_rotator() -> GeminiKeyRotator:
    """Trả về singleton GeminiKeyRotator (lazy-init)."""
    global _key_rotator
    if _key_rotator is None:
        _key_rotator = GeminiKeyRotator()
    return _key_rotator

