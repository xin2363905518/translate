import hashlib
from collections import OrderedDict

from utils.constants import CACHE_SIMILARITY_THRESHOLD, TRANSLATION_CACHE_SIZE
from utils.text_utils import levenshtein_similarity


class TranslationCache:
    def __init__(self, max_size: int = TRANSLATION_CACHE_SIZE) -> None:
        self._cache: OrderedDict[str, tuple[str, str]] = OrderedDict()
        self._max_size = max_size

    def _make_key(self, text: str, source_lang: str, target_lang: str) -> str:
        raw = f"{text}|{source_lang}|{target_lang}"
        return hashlib.md5(raw.encode("utf-8")).hexdigest()

    def get(self, text: str, source_lang: str, target_lang: str) -> str | None:
        exact_key = self._make_key(text, source_lang, target_lang)
        if exact_key in self._cache:
            self._cache.move_to_end(exact_key)
            return self._cache[exact_key][1]

        # 模糊匹配：原文和原文比较
        for cached_key, (cached_original, cached_translation) in reversed(self._cache.items()):
            # 统一用较短的文本作为比较基准
            if len(cached_original) > len(text):
                longer, shorter = cached_original, text
            else:
                longer, shorter = text, cached_original
            if levenshtein_similarity(shorter, longer) >= CACHE_SIMILARITY_THRESHOLD:
                self._cache.move_to_end(cached_key)
                return cached_translation

        return None

    def put(self, text: str, source_lang: str, target_lang: str, translation: str) -> None:
        key = self._make_key(text, source_lang, target_lang)
        self._cache[key] = (text, translation)
        self._cache.move_to_end(key)
        if len(self._cache) > self._max_size:
            self._cache.popitem(last=False)

    def clear(self) -> None:
        self._cache.clear()
