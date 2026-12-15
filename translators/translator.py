import importlib
import importlib.util as _importlib_util  # noqa: F401 — 确保 util 子模块被加载
import logging
import os as _os
import sys

from abc import ABC, abstractmethod

from utils.constants import PLUGINS_DIR

logger = logging.getLogger(__name__)

# 插件缓存：None = 未扫描，dict = 已扫描结果
_plugins_cache: dict | None = None


class TranslationError(Exception):
    pass


class TranslationService(ABC):
    name: str = ""

    def __init__(self, config: dict) -> None:
        self.config = config
        self.timeout = config.get("request_timeout_sec", 5)

    @abstractmethod
    def translate(self, text: str, source_lang: str, target_lang: str) -> str: ...

    @abstractmethod
    def validate_credentials(self) -> bool: ...

    @property
    def is_ready(self) -> bool:
        """翻译服务是否已就绪（在线渠道始终就绪，本地渠道需要模型加载完成）。"""
        return True

    def warmup(self) -> None:
        """预热：提前加载模型等资源（可选，默认空操作）。"""
        pass


def channel_has_credentials(cfg: dict) -> bool:
    """检查渠道是否已配置凭证（至少填写了一个非 enabled 字段）。"""
    return any(v for k, v in cfg.items() if k != "enabled" and v)


def _discover_plugins() -> dict:
    """扫描 plugins/ 目录，发现并导入翻译渠道插件。

    结果缓存在模块级 _plugins_cache 中，仅扫描一次。

    Returns:
        {channel_name: {"module": module, "info": PLUGIN_INFO, "factory": callable}}
    """
    global _plugins_cache
    if _plugins_cache is not None:
        return _plugins_cache

    _plugins_cache = {}

    if not _os.path.isdir(PLUGINS_DIR):
        return _plugins_cache

    for entry in _os.listdir(PLUGINS_DIR):
        entry_path = _os.path.join(PLUGINS_DIR, entry)
        if not _os.path.isdir(entry_path):
            continue
        if entry.startswith("_") or entry.startswith("."):
            continue

        plugin_file = _os.path.join(entry_path, "plugin.py")
        if not _os.path.isfile(plugin_file):
            continue

        try:
            spec = importlib.util.spec_from_file_location(
                f"translate_plugin_{entry}", plugin_file
            )
            module = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = module
            spec.loader.exec_module(module)

            info = getattr(module, "PLUGIN_INFO", None)
            if not isinstance(info, dict) or "name" not in info:
                logger.warning("插件 %s 缺少有效的 PLUGIN_INFO", entry)
                continue

            factory = getattr(module, "create_translator", None)
            if not callable(factory):
                logger.warning("插件 %s 缺少 create_translator 函数", entry)
                continue

            name = info["name"]
            _plugins_cache[name] = {
                "module": module,
                "info": info,
                "factory": factory,
            }
            logger.info("已发现翻译插件: %s (%s)", name, info.get("display_name", name))

        except Exception:
            logger.exception("加载插件 %s 失败", entry)

    return _plugins_cache


def get_plugin_channels() -> dict:
    """获取所有已发现的插件渠道。

    Returns:
        {channel_name: {"info": PLUGIN_INFO}}
    """
    plugins = _discover_plugins()
    return {name: {"info": p["info"]} for name, p in plugins.items()}


def is_plugin_channel(channel: str) -> bool:
    """判断给定渠道名是否为插件渠道。"""
    return channel in _discover_plugins()


def create_translator(channel: str, config: dict) -> TranslationService:
    """创建翻译渠道实例。

    优先查找插件渠道，未命中则走内置在线渠道。
    """
    # 优先查插件
    plugins = _discover_plugins()
    if channel in plugins:
        p = plugins[channel]
        channel_config = config.get("channels", {}).get(channel, {})
        return p["factory"](channel_config, config)

    # 内置在线渠道
    channels_config = config.get("channels", {})
    channel_config = channels_config.get(channel, {})

    if channel == "youdao":
        from translators.youdao_translator import YoudaoTranslator
        return YoudaoTranslator(channel_config, config)

    if channel == "baidu":
        from translators.baidu_translator import BaiduTranslator
        return BaiduTranslator(channel_config, config)

    if channel == "ali":
        from translators.ali_translator import AliTranslator
        return AliTranslator(channel_config, config)

    if channel == "tencent":
        from translators.tencent_translator import TencentTranslator
        return TencentTranslator(channel_config, config)

    if channel == "niutrans":
        from translators.niutrans_translator import NiutransTranslator
        return NiutransTranslator(channel_config, config)

    raise ValueError(f"不支持的翻译渠道: {channel}")
