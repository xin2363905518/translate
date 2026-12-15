"""本地翻译插件：ctranslate2 + NLLB-200-distilled-600M

提供离线翻译能力，支持自动检测源语言并翻译为目标语言。
首次翻译时延迟加载模型，后续调用复用已加载的模型实例。

依赖: ctranslate2, transformers, sentencepiece, langdetect
模型: facebook/nllb-200-distilled-600M (INT8 量化)
"""

from __future__ import annotations

import logging
import os as _os
import threading

from translators.translator import TranslationError, TranslationService

logger = logging.getLogger(__name__)

PLUGIN_INFO = {
    "name": "local",
    "display_name": "本地翻译 (NLLB)",
    "exclude_from_auto_switch": True,
}

# 插件自身目录
_PLUGIN_DIR = _os.path.dirname(_os.path.abspath(__file__))

# 模型查找优先级（返回第一个存在的目录，都不存在返回默认）
def _resolve_model_dir(explicit: str | None = None) -> str:
    """解析模型目录，按优先级查找。

    1. 用户显式指定的路径
    2. 插件自身目录下的 model/
    3. 旧全局路径（开发机兼容）
    """
    candidates = []
    if explicit:
        candidates.append(explicit)
    candidates.append(_os.path.join(_PLUGIN_DIR, "model"))
    # 旧全局路径
    candidates.append(_os.path.normpath(
        _os.path.join(_PLUGIN_DIR, "..", "..", "..", "..", "tools",
                      "ctranslate2-models", "nllb-200-distilled-600M-int8")
    ))
    for path in candidates:
        if _os.path.isdir(path):
            return _os.path.normpath(path)
    # 都不存在时返回插件内 model/ 目录（便于提示用户）
    return _os.path.normpath(candidates[1])

# HuggingFace 模型标识（用于加载 tokenizer）
_MODEL_NAME = "facebook/nllb-200-distilled-600M"

# langdetect 输出 → FLORES-200 语言代码
_LANGDETECT_TO_FLORES: dict[str, str] = {
    "af": "afr_Latn", "am": "amh_Ethi", "ar": "arb_Arab",
    "bg": "bul_Cyrl", "bn": "ben_Beng", "ca": "cat_Latn",
    "cs": "ces_Latn", "cy": "cym_Latn", "da": "dan_Latn",
    "de": "deu_Latn", "el": "ell_Grek", "en": "eng_Latn",
    "es": "spa_Latn", "et": "est_Latn", "fa": "pes_Arab",
    "fi": "fin_Latn", "fr": "fra_Latn", "gu": "guj_Gujr",
    "he": "heb_Hebr", "hi": "hin_Deva", "hr": "hrv_Latn",
    "hu": "hun_Latn", "hy": "hye_Armn", "id": "ind_Latn",
    "it": "ita_Latn", "ja": "jpn_Jpan", "jv": "jav_Latn",
    "ka": "kat_Geor", "km": "khm_Khmr", "kn": "kan_Knda",
    "ko": "kor_Hang", "lo": "lao_Laoo", "lt": "lit_Latn",
    "lv": "lvs_Latn", "mk": "mkd_Cyrl", "ml": "mal_Mlym",
    "mn": "mon_Cyrl", "mr": "mar_Deva", "ms": "zsm_Latn",
    "my": "mya_Mymr", "ne": "npi_Deva", "nl": "nld_Latn",
    "no": "nob_Latn", "pl": "pol_Latn", "ps": "pbt_Arab",
    "pt": "por_Latn", "ro": "ron_Latn", "ru": "rus_Cyrl",
    "si": "sin_Sinh", "sk": "slk_Latn", "sl": "slv_Latn",
    "sq": "als_Latn", "sr": "srp_Cyrl", "sv": "swe_Latn",
    "sw": "swh_Latn", "ta": "tam_Taml", "te": "tel_Telu",
    "th": "tha_Thai", "tk": "tuk_Latn", "tl": "tgl_Latn",
    "tr": "tur_Latn", "uk": "ukr_Cyrl", "ur": "urd_Arab",
    "uz": "uzn_Latn", "vi": "vie_Latn",
    "zh-cn": "zho_Hans", "zh-tw": "zho_Hant",
}

# 目标语言码 → FLORES-200
_TARGET_TO_FLORES: dict[str, str] = {
    "zh": "zho_Hans", "en": "eng_Latn", "ja": "jpn_Jpan",
    "ko": "kor_Hang", "fr": "fra_Latn", "de": "deu_Latn",
    "es": "spa_Latn", "pt": "por_Latn", "it": "ita_Latn",
    "ru": "rus_Cyrl", "ar": "arb_Arab", "th": "tha_Thai",
    "vi": "vie_Latn", "id": "ind_Latn", "tr": "tur_Latn",
}


class LocalTranslator(TranslationService):
    """基于 ctranslate2 + NLLB-200 的本地翻译引擎。

    模型、tokenizer、语言检测器均在首次 translate() 调用时延迟加载。
    """

    name = "local"

    def __init__(self, channel_config: dict, global_config: dict) -> None:
        super().__init__(global_config)
        self._model_dir = _resolve_model_dir(channel_config.get("model_dir"))
        self._device = global_config.get("local_device", "cpu")
        self._translator = None   # ctranslate2.Translator
        self._tokenizer = None    # transformers NLLB tokenizer
        self._detector = None     # langdetect.detect
        self._loaded = False
        self._load_lock = threading.Lock()

    @property
    def is_ready(self) -> bool:
        """模型是否已加载就绪。"""
        return self._loaded

    # ─── 公开接口 ─────────────────────────────

    def translate(self, text: str, source_lang: str, target_lang: str) -> str:
        """翻译文本。

        source_lang="auto" 时自动检测源语言，检测到与目标语言相同时跳过翻译。
        """
        if not text.strip():
            return text

        try:
            return self._do_translate(text, source_lang, target_lang)
        except TranslationError:
            raise
        except Exception as e:
            raise TranslationError(f"本地翻译异常: {e}") from e

    def _do_translate(self, text: str, source_lang: str, target_lang: str) -> str:
        """翻译内部实现。"""
        self._lazy_load()

        # 确定目标 FLORES 编码
        tgt_flores = _TARGET_TO_FLORES.get(target_lang, target_lang)

        # 确定源 FLORES 编码
        if source_lang == "auto":
            src_flores = self._detect_language(text)
        else:
            src_flores = _TARGET_TO_FLORES.get(source_lang, source_lang)

        # 源 == 目标 → 无需翻译
        if src_flores == tgt_flores:
            return text

        return self._translate(text, src_flores, tgt_flores)

    def validate_credentials(self) -> bool:
        """检查模型文件是否存在。"""
        if not _os.path.isdir(self._model_dir):
            return False
        for fn in _os.listdir(self._model_dir):
            if fn.endswith(".bin") or fn == "config.json":
                return True
        return False

    # ─── 预热 ─────────────────────────────────

    def warmup(self) -> None:
        """在后台线程中预热模型，不阻塞 UI。

        程序启动时由 AppController 调用（当当前渠道为本地翻译时）。
        预热失败不抛异常，首次翻译时会再次尝试加载。
        """
        def _warm() -> None:
            try:
                self._lazy_load()
            except Exception:
                logger.warning("本地翻译模型预热失败，将在首次翻译时重试", exc_info=True)

        t = threading.Thread(target=_warm, daemon=True, name="warmup-local")
        t.start()

    # ─── 延迟加载 ─────────────────────────────

    def _lazy_load(self) -> None:
        """延迟加载：首次翻译时加载模型、tokenizer、语言检测器。

        线程安全：多线程同时调用时只加载一次。
        """
        if self._loaded:
            return

        with self._load_lock:
            if self._loaded:
                return

            errors: list[str] = []

            # 1. ctranslate2 模型
            try:
                import ctranslate2
                device = _os.environ.get("CT2_DEVICE", self._device)
                self._translator = ctranslate2.Translator(
                    self._model_dir, device=device,
                    inter_threads=2, intra_threads=2,
                )
                logger.info("ctranslate2 模型已加载 (%s, device=%s)", self._model_dir, device)
            except Exception as e:
                errors.append(f"ctranslate2 模型: {e}")

            # 2. tokenizer（优先从本地模型目录加载，避免国内网络 HuggingFace 超时）
            try:
                from transformers import AutoTokenizer
                _tk_kwargs = {"src_lang": "eng_Latn", "fix_mistral_regex": True}
                try:
                    self._tokenizer = AutoTokenizer.from_pretrained(
                        self._model_dir, **_tk_kwargs
                    )
                except TypeError:
                    # 旧版 transformers 不支持 fix_mistral_regex 参数
                    del _tk_kwargs["fix_mistral_regex"]
                    self._tokenizer = AutoTokenizer.from_pretrained(
                        self._model_dir, **_tk_kwargs
                    )
                except Exception:
                    self._tokenizer = AutoTokenizer.from_pretrained(
                        _MODEL_NAME, **_tk_kwargs
                    )
                logger.info("NLLB tokenizer 已加载")
            except Exception as e:
                errors.append(f"tokenizer: {e}")

            # 3. 语言检测器
            try:
                from langdetect import detect as langdetect_detect
                from langdetect.lang_detect_exception import LangDetectException
                self._detector = langdetect_detect
                self._detector_exc = LangDetectException
            except Exception as e:
                logger.warning("langdetect 加载失败，自动语言检测将使用启发式方法: %s", e)
                self._detector = None
                self._detector_exc = Exception

            if errors:
                raise TranslationError("本地翻译初始化失败:\n" + "\n".join(errors))

            self._loaded = True

    # ─── 翻译核心 ─────────────────────────────

    def _translate(self, text: str, src_flores: str, tgt_flores: str) -> str:
        """执行 ctranslate2 推理。"""
        # Tokenize（设置源语言标签）
        self._tokenizer.src_lang = src_flores
        encoded = self._tokenizer(
            text, return_tensors="pt", truncation=True, max_length=512,
        )
        input_ids = encoded.input_ids[0].tolist()
        source_tokens = self._tokenizer.convert_ids_to_tokens(input_ids)

        # 目标语言前缀
        tgt_lang_id = self._tokenizer.convert_tokens_to_ids([tgt_flores])[0]
        tgt_prefix = self._tokenizer.convert_ids_to_tokens([tgt_lang_id])

        # 推理
        results = self._translator.translate_batch(
            [source_tokens],
            target_prefix=[tgt_prefix],
            beam_size=4,
            max_decoding_length=512,
            repetition_penalty=1.1,
        )

        # 解码
        output_tokens = results[0].hypotheses[0]
        output_ids = self._tokenizer.convert_tokens_to_ids(output_tokens)
        translation = self._tokenizer.decode(output_ids, skip_special_tokens=True)

        return translation.strip()

    # ─── 语言检测 ─────────────────────────────

    def _detect_language(self, text: str) -> str:
        """检测文本语言，返回 FLORES-200 编码。

        优先使用 langdetect，失败或不可用时回退到启发式方法。
        """
        stripped = text.strip()
        if len(stripped) < 3:
            return "eng_Latn"

        if self._detector:
            try:
                detected = self._detector(stripped)
                return _LANGDETECT_TO_FLORES.get(detected, "eng_Latn")
            except self._detector_exc:
                pass

        return self._heuristic_detect(stripped)

    @staticmethod
    def _heuristic_detect(text: str) -> str:
        """启发式语言检测（langdetect 不可用时的回退方案）。

        基于 Unicode 区间判断：
        - CJK 统一汉字 → 中文 (zho_Hans)
        - 日文假名 → 日语 (jpn_Jpan)
        - 韩文音节 → 韩语 (kor_Hang)
        - 拉丁字母 + 无 CJK → 英语 (eng_Latn)
        """
        has_cjk = False
        has_kana = False
        has_hangul = False
        has_latin = False

        for ch in text[:100]:
            cp = ord(ch)
            if cp <= 0x7F:
                if ch.isalpha():
                    has_latin = True
            elif 0x4E00 <= cp <= 0x9FFF or 0x3400 <= cp <= 0x4DBF:
                has_cjk = True
            elif 0x3040 <= cp <= 0x309F or 0x30A0 <= cp <= 0x30FF:
                has_kana = True
            elif 0xAC00 <= cp <= 0xD7AF:
                has_hangul = True

        if has_kana:
            return "jpn_Jpan"
        if has_hangul:
            return "kor_Hang"
        if has_cjk:
            return "zho_Hans"
        if has_latin:
            return "eng_Latn"

        return "eng_Latn"


def create_translator(channel_config: dict, global_config: dict) -> LocalTranslator:
    """插件工厂函数（translator.py 的 _discover_plugins 会调用此函数）。"""
    return LocalTranslator(channel_config, global_config)
