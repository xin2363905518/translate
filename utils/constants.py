import os as _os
import sys as _sys

_PROJECT_ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))


def resource_path(relative_path: str) -> str:
    """获取资源文件的绝对路径，兼容开发模式和 PyInstaller 打包模式。"""
    if getattr(_sys, "frozen", False):
        base = _sys._MEIPASS
    else:
        base = _PROJECT_ROOT
    return _os.path.join(base, relative_path)


APP_NAME = "RealTimeTranslate"
APP_VERSION = "1.0.0"
CONFIG_DIR_NAME = "TranslateTool"
CONFIG_FILE_NAME = "config.json"
BACKUP_FILE_NAME = "config.json.bak"

CHANNEL_DISPLAY_NAMES = {
    "youdao": "有道翻译", "baidu": "百度翻译", "ali": "阿里翻译",
    "tencent": "腾讯翻译", "niutrans": "小牛翻译",
    "local": "本地翻译 (NLLB)",
}

# 插件目录（frozen 模式下 exe 旁边，开发模式下项目根内）
if getattr(_sys, "frozen", False):
    _EXE_DIR = _os.path.dirname(_sys.executable)
    PLUGINS_DIR = _os.path.join(_EXE_DIR, "plugins")
else:
    PLUGINS_DIR = _os.path.join(_PROJECT_ROOT, "plugins")

# 本地翻译模型默认路径
_LOCAL_MODEL_REL = _os.path.normpath(
    _os.path.join(_PROJECT_ROOT, "..", "..", "tools", "ctranslate2-models", "nllb-200-distilled-600M-int8")
)
DEFAULT_LOCAL_MODEL_DIR = _LOCAL_MODEL_REL if _os.path.isabs(_LOCAL_MODEL_REL) else _os.path.abspath(_LOCAL_MODEL_REL)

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
# 结果窗口通知队列
MAX_VISIBLE_ENTRIES = 5       # 结果窗口最多展示的条目数
SLOT_BUFFER = 5               # 槽额外缓冲容量
MAX_PENDING_SLOT = MAX_VISIBLE_ENTRIES + SLOT_BUFFER  # 槽最大容量
MIN_ENTRY_HEIGHT = 48         # 每个结果条目最小高度(px)
FIXED_ENTRY_HEIGHT = 60       # 动画模式条目固定高度(px)，确保动画幅度确定
MAX_WINDOW_HEIGHT = 600       # 结果窗口最大高度(px)，超出显示滚动条
ENTRY_SPACING = 6             # Toast 气泡间距
EDGE_MARGIN = 8               # 窗口边缘拖拽缩放检测距离（高 DPI 下需要稍大）
CORNER_RADIUS = 8             # 窗口圆角半径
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
