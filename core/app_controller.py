import logging
import warnings

from PySide6.QtCore import QObject, QRect, QTimer
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from core.capture import ScreenCapture
from utils.constants import (
    CHANNEL_DISPLAY_NAMES,
    CHANNEL_FAIL_THRESHOLD,
    MAX_CAPTURE_INTERVAL_MS,
    MIN_CAPTURE_INTERVAL_MS,
    resource_path,
    SIMILARITY_THRESHOLD,
)
from utils.hotkey_manager import HotkeyManager
from ui.main_window import MainWindow
from core.ocr_engine import OcrEngine
from core.pipeline_worker import PipelineWorker
from ui.region_overlay import RegionOverlay
from ui.result_window import ResultWindow
from utils.settings_manager import SettingsManager
from utils.text_utils import is_empty_or_noise, levenshtein_similarity
from translators.translation_cache import TranslationCache
from translators.translation_worker import TranslationWorker
from translators.translator import channel_has_credentials, create_translator

logger = logging.getLogger(__name__)


class AppController(QObject):
    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)

        self._settings = SettingsManager(self)
        self._main_window = MainWindow(settings=self._settings)
        self._result_window = ResultWindow()
        self._main_window.set_result_window(self._result_window)
        self._result_window.stop_requested.connect(self._stop_pipeline)
        self._result_window.stop_requested.connect(self._main_window.reset_preview_button)
        self._region_overlay = RegionOverlay()
        self._capture = ScreenCapture()
        self._ocr_engine = OcrEngine(
            lang="+".join(self._settings.get("general.ocr_languages", ["eng", "chi_sim"])),
            enable_preprocessing=self._settings.get("general.ocr_preprocessing", True),
        )
        self._translator = create_translator(
            self._settings.get("translation.active_channel", "youdao"),
            self._settings.config.get("translation", {}),
        )
        self._cache = TranslationCache()
        self._pipeline_timer = QTimer(self)
        self._pipeline_timer.setSingleShot(True)
        self._pipeline_timer.timeout.connect(self._on_pipeline_tick)

        self._selected_region: QRect | None = None
        self._is_running = False
        self._last_ocr_text = ""
        self._consecutive_errors = 0
        self._current_worker: TranslationWorker | None = None
        self._pipeline_worker: PipelineWorker | None = None
        self._failed_channels: set[str] = set()   # 本轮翻译已尝试（_start_pipeline 重置）
        self._channel_failed: set[str] = set()    # 会话级 API 失败（仅测试成功时清除）
        self._channel_error_count = 0

        # 全局快捷键
        self._hotkey_manager = HotkeyManager(self)
        self._hotkey_manager.select_region_triggered.connect(self._on_hotkey_select_region)
        self._hotkey_manager.start_stop_triggered.connect(self._on_hotkey_start_stop)

        self._setup_tray()
        self._connect_signals()
        self._apply_result_window_settings()
        self._init_hotkeys()

    def _setup_tray(self) -> None:
        self._tray_icon = QSystemTrayIcon(self)
        self._tray_icon.setToolTip("RealTimeTranslate")
        icon = QIcon(resource_path("img/app.ico"))
        self._tray_icon.setIcon(icon)

        tray_menu = QMenu()
        show_action = QAction("显示主窗口", self)
        show_action.triggered.connect(self._main_window.show)
        tray_menu.addAction(show_action)

        self._tray_start_action = QAction("开始翻译", self)
        self._tray_start_action.triggered.connect(self._start_pipeline)
        tray_menu.addAction(self._tray_start_action)

        self._tray_stop_action = QAction("停止翻译", self)
        self._tray_stop_action.triggered.connect(self._stop_pipeline)
        self._tray_stop_action.setVisible(False)
        tray_menu.addAction(self._tray_stop_action)

        settings_action = QAction("设置", self)
        settings_action.triggered.connect(self._on_settings_clicked)
        tray_menu.addAction(settings_action)

        tray_menu.addSeparator()

        quit_action = QAction("退出", self)
        quit_action.triggered.connect(self._on_quit)
        tray_menu.addAction(quit_action)

        self._tray_icon.setContextMenu(tray_menu)
        self._tray_icon.activated.connect(self._on_tray_activated)
        self._tray_icon.show()

    def _connect_signals(self) -> None:
        self._main_window.start_clicked.connect(self._start_pipeline)
        self._main_window.stop_clicked.connect(self._stop_pipeline)
        self._main_window.region_selected.connect(self._on_region_set)
        self._main_window.settings_clicked.connect(self._on_settings_clicked)
        self._main_window.channel_switch_requested.connect(self.switch_channel)
        self._main_window.channel_verified.connect(self._on_channel_verified)
        self._main_window.hotkey_capture_started.connect(self._hotkey_manager.suspend)
        self._main_window.hotkey_capture_ended.connect(self._hotkey_manager.resume)

        self._settings.config_changed.connect(self._on_config_changed)

        self._region_overlay.region_changed.connect(self._on_region_overlay_changed)

    def show(self) -> None:
        self._main_window.show()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self._main_window.show()
            self._main_window.raise_()
            self._main_window.activateWindow()

    def _on_region_set(self, rect: QRect) -> None:
        self._selected_region = rect
        self._settings.set("general.region", {
            "x": rect.x(), "y": rect.y(),
            "width": rect.width(), "height": rect.height(),
        })
        self._settings.save()
        self._main_window.show()

    def _start_pipeline(self) -> None:
        if self._selected_region is None:
            QMessageBox.warning(self._main_window, "提示", "请先选择屏幕区域")
            self._main_window.set_running(False)
            return

        channel = self._settings.get("translation.active_channel", "youdao")
        channels = self._settings.config.get("translation", {}).get("channels", {})
        channel_config = channels.get(channel, {})
        if not channel_has_credentials(channel_config):
            QMessageBox.warning(
                self._main_window,
                "未配置翻译服务",
                f"当前翻译渠道「{channel}」未配置 API 密钥。\n\n请点击「设置」按钮进行配置。",
            )
            self._main_window.set_running(False)
            return

        self._is_running = True
        self._consecutive_errors = 0
        self._channel_error_count = 0
        self._failed_channels.clear()
        self._notify_channel_state()
        self._last_ocr_text = ""
        self._result_window.show()
        self._show_region_overlay()
        self._main_window.set_running(True)
        self._tray_start_action.setVisible(False)
        self._tray_stop_action.setVisible(True)
        interval = max(
            MIN_CAPTURE_INTERVAL_MS,
            min(MAX_CAPTURE_INTERVAL_MS, self._settings.get("general.ocr_interval_ms", 1000)),
        )
        self._pipeline_timer.start(interval)

    def _stop_pipeline(self) -> None:
        self._is_running = False
        self._pipeline_timer.stop()
        self._cleanup_block_worker()
        if self._current_worker and self._current_worker.isRunning():
            self._current_worker.quit()
            self._current_worker.wait(1000)
        self._pending_blocks = []
        self._result_window.hide()
        self._region_overlay.hide()
        self._main_window.set_running(False)
        self._tray_start_action.setVisible(True)
        self._tray_stop_action.setVisible(False)

    def _on_pipeline_tick(self) -> None:
        if not self._is_running:
            return

        if self._selected_region is None:
            self._stop_pipeline()
            return

        # 翻译或 OCR 正在进行中则跳过本轮
        if self._current_worker and self._current_worker.isRunning():
            return
        if self._pipeline_worker and self._pipeline_worker.isRunning():
            return

        # 截图在主线程（mss 很快，<10ms），OCR 在后台线程
        image = self._capture.capture_region(self._selected_region)
        if image is None:
            self._schedule_next_tick()
            return

        self._pipeline_worker = PipelineWorker(self._ocr_engine, image)
        self._pipeline_worker.ocr_done.connect(self._on_ocr_done)
        self._pipeline_worker.ocr_error.connect(self._on_ocr_error)
        self._pipeline_worker.start()

    def _on_ocr_done(self, text: str) -> None:
        if not self._is_running:
            return

        if is_empty_or_noise(text):
            self._schedule_next_tick()
            return

        if levenshtein_similarity(text, self._last_ocr_text) >= SIMILARITY_THRESHOLD:
            self._schedule_next_tick()
            return

        self._last_ocr_text = text

        # 读取分块数据（PipelineWorker 已存储）
        blocks = self._pipeline_worker._blocks if self._pipeline_worker else []

        source_lang = self._settings.get("general.source_lang", "auto")
        target_lang = self._settings.get("general.target_lang", "zh")

        if blocks and len(blocks) > 1:
            # ── 多文本块模式：按位置分行翻译 ──
            self._translate_block_chain(blocks, source_lang, target_lang)
        else:
            # ── 单文本模式（原有逻辑） ──
            self._result_window.update_ocr_text(text)

            cached = self._cache.get(text, source_lang, target_lang)
            if cached is not None:
                self._result_window.update_translation(cached)
                self._consecutive_errors = 0
                self._schedule_next_tick()
                return

            self._start_translation(text, source_lang, target_lang)

    def _on_ocr_error(self, error_msg: str) -> None:
        logger.warning("OCR 失败: %s", error_msg)
        self._schedule_next_tick()

    def _start_translation(self, text: str, source_lang: str, target_lang: str) -> None:
        self._current_worker = TranslationWorker(
            self._translator, text, source_lang, target_lang
        )
        self._current_worker.translation_done.connect(self._on_translation_done)
        self._current_worker.translation_error.connect(self._on_translation_error)
        self._current_worker.start()

    def _on_translation_done(self, original: str, translated: str) -> None:
        source_lang = self._settings.get("general.source_lang", "auto")
        target_lang = self._settings.get("general.target_lang", "zh")
        self._cache.put(original, source_lang, target_lang, translated)
        self._result_window.update_translation(translated)
        self._consecutive_errors = 0
        self._channel_error_count = 0
        self._schedule_next_tick()

    def _on_translation_error(self, error_msg: str) -> None:
        self._consecutive_errors += 1
        self._channel_error_count += 1
        channel = self._settings.get("translation.active_channel", "youdao")
        logger.warning("翻译失败 (渠道 %s 第%d次): %s", channel, self._channel_error_count, error_msg)

        # 首次失败时标记为会话级失败（红叉）
        if self._channel_error_count == 1:
            self._channel_failed.add(channel)
            self._notify_channel_state()

        if self._channel_error_count >= CHANNEL_FAIL_THRESHOLD:
            if self._settings.get("translation.auto_switch_channel", True):
                if self._try_switch_channel():
                    self._channel_error_count = 0
                    self._schedule_next_tick()
                    return
            # 自动切换已关闭 或 所有可用渠道均已失败
            self._stop_pipeline()
            self._tray_icon.showMessage(
                "RealTimeTranslate",
                "所有翻译渠道均已失败，已自动暂停。请检查网络或 API 配置。",
                QSystemTrayIcon.MessageIcon.Warning,
                5000,
            )
        else:
            self._schedule_next_tick()

    def _try_switch_channel(self) -> bool:
        """尝试切换到下一个已配置凭证的渠道，按配置顺序。返回 True 表示切换成功。"""
        current = self._settings.get("translation.active_channel", "youdao")
        channels = self._settings.config.get("translation", {}).get("channels", {})

        self._failed_channels.add(current)

        channel_names = list(channels.keys())
        try:
            start_idx = channel_names.index(current)
        except ValueError:
            start_idx = -1

        for i in range(len(channel_names)):
            idx = (start_idx + 1 + i) % len(channel_names)
            name = channel_names[idx]
            if name in self._failed_channels or name in self._channel_failed:
                continue
            cfg = channels.get(name, {})
            if channel_has_credentials(cfg):
                self._settings.set("translation.active_channel", name)
                self._translator = create_translator(
                    name, self._settings.config.get("translation", {})
                )
                self._cache.clear()
                display = CHANNEL_DISPLAY_NAMES.get(name, name)
                self._result_window.show_notification(f"⚠ 已自动切换至 {display}")
                self._notify_channel_state()
                logger.info("自动切换翻译渠道: %s → %s", current, name)
                return True

        return False

    def switch_channel(self, name: str) -> None:
        """手动切换翻译渠道（从主窗口下拉菜单触发）。"""
        current = self._settings.get("translation.active_channel", "youdao")
        if name == current:
            return
        self._settings.set("translation.active_channel", name)
        self._translator = create_translator(
            name, self._settings.config.get("translation", {})
        )
        self._cache.clear()
        # 切换后允许自动切换回头再尝试当前渠道
        self._failed_channels.discard(name)
        display = CHANNEL_DISPLAY_NAMES.get(name, name)
        self._result_window.show_notification(f"已切换至 {display}")
        self._notify_channel_state()
        logger.info("手动切换翻译渠道: %s → %s", current, name)

    def _on_channel_verified(self, channel: str) -> None:
        """设置中测试连接成功后，清除该渠道的失败标记。"""
        if channel in self._channel_failed:
            self._channel_failed.discard(channel)
            self._notify_channel_state()
            logger.info("渠道 %s 测试连接成功，已清除失败标记", channel)

    def _notify_channel_state(self) -> None:
        """通知主窗口更新渠道下拉菜单状态。"""
        self._main_window.set_channel_state(
            active=self._settings.get("translation.active_channel", "youdao"),
            failed=self._channel_failed.copy(),
        )

    def _schedule_next_tick(self) -> None:
        if self._is_running:
            interval = max(
                MIN_CAPTURE_INTERVAL_MS,
                min(MAX_CAPTURE_INTERVAL_MS,
                    self._settings.get("general.ocr_interval_ms", 1000)),
            )
            self._pipeline_timer.start(interval)

    # ─── 分块翻译 ─────────────────────────────────

    def _translate_block_chain(self, blocks: list[dict], source_lang: str,
                               target_lang: str) -> None:
        """启动分块翻译流水线：逐块翻译，缓存命中直接填充。"""
        self._pending_blocks = blocks
        self._block_index = 0
        self._block_source_lang = source_lang
        self._block_target_lang = target_lang
        self._result_window.show_ocr_blocks(blocks)
        self._translate_next_block()

    def _translate_next_block(self) -> None:
        """处理下一个待翻译块。缓存命中跳过，未命中启动 TranslationWorker。"""
        if not self._is_running:
            return

        # 跳过已缓存的块
        while self._block_index < len(self._pending_blocks):
            block = self._pending_blocks[self._block_index]
            cached = self._cache.get(
                block["text"], self._block_source_lang, self._block_target_lang
            )
            if cached is not None:
                block["translated"] = cached
                self._block_index += 1
                continue
            break

        # 全部完成
        if self._block_index >= len(self._pending_blocks):
            self._result_window.update_translation_blocks(self._pending_blocks)
            self._consecutive_errors = 0
            self._channel_error_count = 0
            self._schedule_next_tick()
            return

        block = self._pending_blocks[self._block_index]
        self._current_worker = TranslationWorker(
            self._translator, block["text"],
            self._block_source_lang, self._block_target_lang,
        )
        self._current_worker.translation_done.connect(self._on_block_done)
        self._current_worker.translation_error.connect(self._on_block_error)
        self._current_worker.start()

    def _cleanup_block_worker(self) -> None:
        """断开当前分块翻译 worker 的信号，防止误触发下一个块。"""
        if self._current_worker is None:
            return
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            try:
                self._current_worker.translation_done.disconnect(self._on_block_done)
            except (TypeError, RuntimeError):
                pass
            try:
                self._current_worker.translation_error.disconnect(self._on_block_error)
            except (TypeError, RuntimeError):
                pass

    def _on_block_done(self, original: str, translated: str) -> None:
        """当前块翻译成功，缓存结果并继续下一个。"""
        self._cleanup_block_worker()
        self._cache.put(
            original, self._block_source_lang, self._block_target_lang, translated
        )
        block = self._pending_blocks[self._block_index]
        block["translated"] = translated
        self._consecutive_errors = 0
        self._channel_error_count = 0
        self._block_index += 1
        self._result_window.update_translation_blocks(self._pending_blocks)
        self._translate_next_block()

    def _on_block_error(self, error_msg: str) -> None:
        """当前块翻译失败，标记失败后继续处理剩余块。"""
        self._cleanup_block_worker()
        self._consecutive_errors += 1
        self._channel_error_count += 1
        channel = self._settings.get("translation.active_channel", "youdao")
        logger.warning("分块翻译失败 (渠道 %s): %s", channel, error_msg)

        block = self._pending_blocks[self._block_index]
        block["translated"] = "[翻译失败]"

        if self._channel_error_count == 1:
            self._channel_failed.add(channel)
            self._notify_channel_state()

        if self._channel_error_count >= CHANNEL_FAIL_THRESHOLD:
            if self._settings.get("translation.auto_switch_channel", True):
                if self._try_switch_channel():
                    self._channel_error_count = 0
                    # 用新渠道重试当前块
                    self._translate_next_block()
                    return

        self._block_index += 1
        self._result_window.update_translation_blocks(self._pending_blocks)
        self._translate_next_block()

    def _on_config_changed(self, key: str, value) -> None:
        if key == "translation.active_channel":
            try:
                self._translator = create_translator(
                    value, self._settings.config.get("translation", {})
                )
                self._cache.clear()
                self._notify_channel_state()
            except ValueError as e:
                logger.error("切换翻译渠道失败: %s", e)
        elif key.startswith("translation.channels."):
            self._translator = create_translator(
                self._settings.get("translation.active_channel", "youdao"),
                self._settings.config.get("translation", {}),
            )
            self._cache.clear()
        elif key == "ocr_interval_ms":
            pass
        elif key.startswith("result_window."):
            self._apply_result_window_settings()
        elif key == "hotkeys.enabled":
            self._hotkey_manager.set_enabled(value)
        elif key.startswith("hotkeys."):
            select_key = self._settings.get("hotkeys.select_region", "Ctrl+Shift+R")
            start_stop_key = self._settings.get("hotkeys.start_stop", "Ctrl+Shift+T")
            self._hotkey_manager.update_hotkeys(select_key, start_stop_key)

    def _show_region_overlay(self) -> None:
        if self._selected_region is None:
            return
        bg = self._settings.get("result_window.bg_color", "#c8dcf0")
        opacity = self._settings.get("result_window.opacity", 0.85)
        self._region_overlay.set_style(bg, opacity)
        self._region_overlay.setGeometry(self._selected_region)
        self._region_overlay.show()

    def _on_region_overlay_changed(self, rect: QRect) -> None:
        """用户拖拽 RegionOverlay 调整选区后同步更新。"""
        self._selected_region = rect
        self._settings.set("general.region", {
            "x": rect.x(), "y": rect.y(),
            "width": rect.width(), "height": rect.height(),
        })
        self._settings.save()

    def _apply_result_window_settings(self) -> None:
        settings = self._settings.config.get("result_window", {})
        self._result_window.apply_settings(settings)
        if self._is_running:
            bg = self._settings.get("result_window.bg_color", "#c8dcf0")
            opacity = self._settings.get("result_window.opacity", 0.85)
            self._region_overlay.set_style(bg, opacity)

    def _init_hotkeys(self) -> None:
        """从配置读取快捷键并注册。"""
        enabled = self._settings.get("hotkeys.enabled", True)
        select_key = self._settings.get("hotkeys.select_region", "Ctrl+Shift+R")
        start_stop_key = self._settings.get("hotkeys.start_stop", "Ctrl+Shift+T")
        self._hotkey_manager.init(
            self._main_window, select_key, start_stop_key, enabled
        )

    def _on_hotkey_select_region(self) -> None:
        """热键：选择区域。"""
        if self._is_running:
            return  # 翻译运行中不触发热键选择区域
        # 需要主窗口可见才能触发区域选择
        self._main_window.show()
        self._main_window.raise_()
        self._main_window.activateWindow()
        self._main_window.trigger_select_region()

    def _on_hotkey_start_stop(self) -> None:
        """热键：开始/停止翻译。"""
        if self._is_running:
            self._stop_pipeline()
        else:
            self._start_pipeline()

    def _on_settings_clicked(self) -> None:
        self._settings.save()
        self._apply_result_window_settings()
        self._ocr_engine.lang = "+".join(
            self._settings.get("general.ocr_languages", ["eng", "chi_sim"])
        )
        self._ocr_engine.enable_preprocessing = self._settings.get(
            "general.ocr_preprocessing", True
        )
        self._cache.clear()
        self._capture.invalidate_scale_cache()

    def cleanup(self) -> None:
        self._stop_pipeline()
        self._settings.save()
        self._hotkey_manager.cleanup()
        self._tray_icon.hide()

    def _on_quit(self) -> None:
        self.cleanup()
        QApplication.quit()
