import os as _os
import sys as _sys


def resource_path(relative_path: str) -> str:
    """获取资源文件的绝对路径，兼容开发模式和 PyInstaller 打包模式。"""
    if getattr(_sys, "frozen", False):
        base = _sys._MEIPASS
    else:
        base = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
    return _os.path.join(base, relative_path)


APP_NAME = "RealTimeTranslate"
APP_VERSION = "1.0.0"
CONFIG_DIR_NAME = "TranslateTool"
CONFIG_FILE_NAME = "config.json"
BACKUP_FILE_NAME = "config.json.bak"

CHANNEL_DISPLAY_NAMES = {
    "youdao": "有道翻译", "baidu": "百度翻译", "ali": "阿里翻译",
    "tencent": "腾讯翻译", "niutrans": "小牛翻译",
}

DEFAULT_OCR_INTERVAL_MS = 1000
DEFAULT_FONT_SIZE = 16
DEFAULT_FG_COLOR = "#1a1a1a"
DEFAULT_BG_COLOR = "#c8dcf0"
DEFAULT_OPACITY = 0.85
MIN_REGION_SIZE = 20
MAX_CAPTURE_INTERVAL_MS = 5000
MIN_CAPTURE_INTERVAL_MS = 500
PIPELINE_RETRY_MAX = 3
CHANNEL_FAIL_THRESHOLD = 2  # 单个渠道连续失败多少次后自动切换
SIMILARITY_THRESHOLD = 0.85
CACHE_SIMILARITY_THRESHOLD = 0.95
TRANSLATION_CACHE_SIZE = 200
REQUEST_TIMEOUT_SEC = 5
TESSERACT_DEV_PATH = r"D:\WorkSpace\tools\tesseract\tesseract.exe"

DEFAULT_CONFIG = {
    "_version": 1,
    "general": {
        "source_lang": "auto",
        "target_lang": "zh",
        "ocr_interval_ms": 1000,
        "ocr_languages": ["eng", "chi_sim"],
        "ocr_preprocessing": True,
        "region": {"x": None, "y": None, "width": None, "height": None},
        "minimize_to_tray_on_close": True,
    },
    "translation": {
        "active_channel": "youdao",
        "auto_switch_channel": True,
        "channels": {
            "youdao": {"app_key": "", "app_secret": "", "enabled": True},
            "baidu": {"app_id": "", "app_secret": "", "enabled": False},
            "ali": {"access_key_id": "", "access_key_secret": "", "enabled": False},
            "tencent": {"secret_id": "", "secret_key": "", "enabled": False},
            "niutrans": {"api_key": "", "enabled": False},
        },
        "rate_limit_ms": 500,
        "request_timeout_sec": 5,
        "retry_count": 3,
    },
    "result_window": {
        "font_size": 16,
        "fg_color": "#1a1a1a",
        "bg_color": "#c8dcf0",
        "opacity": 0.85,
        "width": 400,
        "height": 300,
        "x": None,
        "y": None,
        "show_source_text": False,
        "always_on_top": True,
        "font_family": "Microsoft YaHei",
    },
    "hotkeys": {
        "enabled": True,
        "select_region": "Ctrl+Shift+R",
        "start_stop": "Ctrl+Shift+T",
    },
}
