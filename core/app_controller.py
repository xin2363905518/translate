from __future__ import annotations

import logging
import threading
import warnings
from dataclasses import dataclass

from PySide6.QtCore import QObject, QRect, QTimer
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from core.capture import ScreenCapture
from core.ocr_engine import OcrEngine
from core.pipeline_worker import PipelineWorker
from translators.translation_cache import TranslationCache
from translators.translation_worker import TranslationWorker
from translators.translator import channel_has_credentials, create_translator, is_plugin_channel
from ui.main_window import MainWindow
from ui.region_overlay import RegionOverlay
from ui.result_window import ResultWindow
from utils.constants import (
    CHANNEL_DISPLAY_NAMES,
    CHANNEL_FAIL_THRESHOLD,
    MAX_CAPTURE_INTERVAL_MS,
    MAX_PENDING_SLOT,
    MIN_CAPTURE_INTERVAL_MS,
    REQUEST_TIMEOUT_SEC,
    SIMILARITY_THRESHOLD,
    resource_path,
)
from utils.hotkey_manager import HotkeyManager
from utils.settings_manager import SettingsManager
from utils.single_instance import SingleInstance
from utils.text_utils import is_empty_or_noise, levenshtein_similarity

logger = logging.getLogger(__name__)


@dataclass
class SlotEntry:
    """OCR 采集槽中的一条记录。

    展示条目可以引用同一个 seq_id（重复 OCR 结果只翻译一次，展示多次）。
    """
    seq_id: int
    text: str
    translated: str | None = None
    status: str = "pending"  # pending → translating → done


class AppController(QObject):
    def __init__(
        self,
        parent: QObject | None = None,
        single_instance: SingleInstance | None = None,
    ) -> None:
        super().__init__(parent)
        self._single_instance = single_instance
        self._single_instance_timer: QTimer | None = None

        self._settings = SettingsManager(self)
        self._main_window = MainWindow(settings=self._settings)
        self._result_window = ResultWindow()
        self._main_window.set_result_window(self._result_window)
        self._result_window.stop_requested.connect(self._stop_pipeline)
        self._result_window.stop_requested.connect(self._main_window.reset_preview_button)
        self._result_window.resized_by_user.connect(self._on_result_window_resized)
        self._region_overlay = RegionOverlay()
        self._capture = ScreenCapture()
        self._ocr_engine = OcrEngine(
            lang="+".join(self._settings.get("general.ocr_languages", ["chi_sim", "eng"])),
            enable_preprocessing=self._settings.get("general.ocr_preprocessing", True),
        )
        active_channel = self._settings.get("translation.active_channel", "youdao")
        try:
            translator = create_translator(
                active_channel,
                self._settings.config.get("translation", {}),
            )
            # 插件渠道还需要本地资源就绪（如模型文件），否则回退到在线渠道
            if is_plugin_channel(active_channel) and not translator.validate_credentials():
                raise ValueError("插件渠道资源未就绪")
        except ValueError as e:
            logger.warning("渠道 '%s' 不可用（%s），回退到 youdao", active_channel, e)
            self._settings.set("translation.active_channel", "youdao")
            translator = create_translator(
                "youdao",
                self._settings.config.get("translation", {}),
            )
        self._translator = translator
        self._cache = TranslationCache()
        self._pipeline_timer = QTimer(self)
        self._pipeline_timer.setSingleShot(True)
        self._pipeline_timer.timeout.connect(self._on_pipeline_tick)

        if self._single_instance is not None:
            self._single_instance_timer = QTimer(self)
            self._single_instance_timer.timeout.connect(self._on_single_instance_request)
            self._single_instance_timer.start(200)

        self._selected_region: QRect | None = None
        self._is_running = False
        self._consecutive_errors = 0
        self._ocr_error_count = 0
        self._current_worker: TranslationWorker | None = None
        self._pipeline_worker: PipelineWorker | None = None
        self._failed_channels: set[str] = set()
        self._channel_failed: set[str] = set()
        self._channel_error_count = 0

        # ── 生产者-消费者槽 ──
        self._pending_slot: list[SlotEntry] = []
        self._slot_seq = 0
        self._consuming = False  # True 表示正在翻译中，防止并发
        self._last_blocks: list[str] = []  # 上次多块 OCR 的文本列表

        # ── 全局快捷键 ──
        self._hotkey_manager = HotkeyManager(self)
        self._hotkey_manager.select_region_triggered.connect(self._on_hotkey_select_region)
        self._hotkey_manager.start_stop_triggered.connect(self._on_hotkey_start_stop)

        self._setup_tray()
        self._connect_signals()
        self._notify_channel_state()
        self._apply_result_window_settings()
        self._init_hotkeys()
        self._restore_region()
        # 将预热推迟到事件循环启动后执行，避免重型库导入阻塞主窗口渲染
        QTimer.singleShot(0, self._warmup_translator)
        QTimer.singleShot(0, self._warmup_ocr)

    # ─── 托盘 ─────────────────────────────────

    def _setup_tray(self) -> None:
        self._tray_icon = QSystemTrayIcon(self)
        self._tray_icon.setToolTip("RealTimeTranslate")
        icon = QIcon(resource_path("img/app.ico"))
        self._tray_icon.setIcon(icon)

        tray_menu = QMenu()
        show_action = QAction("显示主窗口", self)
        show_action.triggered.connect(self._main_window.show_and_activate)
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

    def _on_single_instance_request(self) -> None:
        """处理重复启动请求，恢复并激活已有主窗口。"""
        if self._single_instance is None:
            return
        if self._single_instance.take_show_request():
            logger.info("检测到重复启动，恢复主窗口")
            self._main_window.show_and_activate()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self._main_window.show_and_activate()

    def _restore_region(self) -> None:
        """从配置恢复上次选择的区域。"""
        region_dict = self._settings.get("general.region", {})
        if isinstance(region_dict, dict) and region_dict.get("x") is not None:
            rect = QRect(
                region_dict["x"], region_dict["y"],
                region_dict["width"], region_dict["height"],
            )
            self._selected_region = rect
            self._main_window.set_region(rect)

    def _on_region_set(self, rect: QRect) -> None:
        self._selected_region = rect
        self._settings.set("general.region", {
            "x": rect.x(), "y": rect.y(),
            "width": rect.width(), "height": rect.height(),
        })
        self._settings.save()

    # ─── 流水线启停 ────────────────────────────

    def _start_pipeline(self) -> None:
        if self._selected_region is None:
            QMessageBox.warning(self._main_window, "提示", "请先选择屏幕区域")
            self._main_window.set_running(False)
            return

        channel = self._settings.get("translation.active_channel", "youdao")

        if is_plugin_channel(channel):
            # 插件渠道：检查模型是否可用
            if not self._translator.validate_credentials():
                QMessageBox.warning(
                    self._main_window,
                    "模型未就绪",
                    f"本地翻译模型未下载。\n\n"
                    f"请运行下载脚本:\n"
                    f"  python plugins/local_translator/download_model.py\n\n"
                    f"或点击「设置」→ 翻译 → 选择本地渠道 → 下载模型。",
                )
                self._main_window.set_running(False)
                return
            # 检查模型是否已加载就绪
            if not self._translator.is_ready:
                QMessageBox.warning(
                    self._main_window,
                    "模型加载中",
                    "本地翻译模型正在加载中，请稍候再试。",
                )
                self._main_window.set_running(False)
                return
        else:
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
        self._ocr_error_count = 0
        self._channel_error_count = 0
        self._failed_channels.clear()
        self._notify_channel_state()
        self._pending_slot.clear()
        self._slot_seq = 0
        self._consuming = False
        self._last_blocks.clear()
        self._result_window.clear_entries()
        self._result_window.show()
        self._show_region_overlay()
        self._main_window.set_running(True)
        self._tray_start_action.setVisible(False)
        self._tray_stop_action.setVisible(True)
        interval = max(
            MIN_CAPTURE_INTERVAL_MS,
            min(MAX_CAPTURE_INTERVAL_MS, self._settings.get("general.ocr_interval_ms", 1000)),
        )
        # 首次 tick 立即触发（interval=0），后续由 _schedule_next_tick 按正常间隔调度
        self._pipeline_timer.start(0)

    def _stop_pipeline(self) -> None:
        self._is_running = False
        self._pipeline_timer.stop()
        self._consuming = False
        self._ocr_error_count = 0

        # 清理翻译 worker
        if self._current_worker is not None:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                try:
                    self._current_worker.translation_done.disconnect(self._on_translation_done)
                except (TypeError, RuntimeError):
                    pass
                try:
                    self._current_worker.translation_error.disconnect(self._on_translation_error)
                except (TypeError, RuntimeError):
                    pass
            if self._current_worker.isRunning():
                self._current_worker.quit()
                timeout = self._settings.get("translation.request_timeout_sec", REQUEST_TIMEOUT_SEC)
                if not self._current_worker.wait(timeout * 1000):
                    logger.warning("翻译工作线程未能在 %d 秒内结束，强制终止", timeout)
                    self._current_worker.terminate()
                    self._current_worker.wait()
        self._current_worker = None

        # 清理 OCR worker
        if self._pipeline_worker is not None:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                try:
                    self._pipeline_worker.ocr_done.disconnect(self._on_ocr_done)
                except (TypeError, RuntimeError):
                    pass
                try:
                    self._pipeline_worker.ocr_error.disconnect(self._on_ocr_error)
                except (TypeError, RuntimeError):
                    pass
            if self._pipeline_worker.isRunning():
                if not self._pipeline_worker.wait(5000):
                    logger.warning("OCR 工作线程未能在 5 秒内结束，强制终止")
                    self._pipeline_worker.terminate()
                    self._pipeline_worker.wait(1000)
        self._pipeline_worker = None

        self._pending_slot.clear()
        self._result_window.clear_entries()
        self._result_window.hide()
        self._region_overlay.hide()
        self._main_window.set_running(False)
        self._tray_start_action.setVisible(True)
        self._tray_stop_action.setVisible(False)

    # ─── OCR 采集循环（生产者）───────────────────

    def _on_pipeline_tick(self) -> None:
        """定时器触发：截图 → OCR，不再等待翻译。"""
        if not self._is_running:
            return

        if self._selected_region is None:
            self._stop_pipeline()
            return

        # 仅当 OCR Worker 在跑时跳过（不等翻译）
        if self._pipeline_worker and self._pipeline_worker.isRunning():
            self._schedule_next_tick()
            return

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

        self._ocr_error_count = 0

        if is_empty_or_noise(text):
            self._schedule_next_tick()
            return

        # 读取分块数据
        blocks = self._pipeline_worker._blocks if self._pipeline_worker else []

        if blocks and len(blocks) > 1:
            block_texts = []
            for b in blocks:
                bt = b.get("text", "").strip()
                if not is_empty_or_noise(bt):
                    block_texts.append(bt)

            if block_texts:
                # 和上次的多块结果整体比对
                if len(block_texts) == len(self._last_blocks):
                    all_same = True
                    for new, old in zip(block_texts, self._last_blocks):
                        if levenshtein_similarity(new, old) < SIMILARITY_THRESHOLD:
                            all_same = False
                            break
                    if all_same:
                        self._schedule_next_tick()
                        return

                self._last_blocks = block_texts.copy()
                # 按位置逐块比对：对应位置的旧条目一致则跳过
                saved_slot_len = len(self._pending_slot)
                n = len(block_texts)
                for i, bt in enumerate(block_texts):
                    pos = saved_slot_len - n + i
                    if 0 <= pos < saved_slot_len:
                        old = self._pending_slot[pos]
                        if levenshtein_similarity(bt, old.text) >= SIMILARITY_THRESHOLD:
                            continue  # 该位置的文字没变
                    # 该块有变化，走正常流程
                    self._process_ocr_text(bt)
        else:
            self._last_blocks = []
            self._process_ocr_text(text)

        self._schedule_next_tick()

    def _process_ocr_text(self, text: str) -> None:
        """处理单条 OCR 文本：相似度过滤 → 入槽 → 展示 → 消费。"""
        logger.debug("[DEBUG-ocr] 处理OCR文本: text=%.120s, slot_len=%d", text[:120], len(self._pending_slot))

        source_lang = self._settings.get("general.source_lang", "auto")
        target_lang = self._settings.get("general.target_lang", "zh")

        # 相似度过滤：从最新到最旧比对槽内条目
        for i in range(len(self._pending_slot) - 1, -1, -1):
            existing = self._pending_slot[i]
            if levenshtein_similarity(text, existing.text) >= SIMILARITY_THRESHOLD:
                if i == len(self._pending_slot) - 1:
                    # 和最新一条重复 → 文字没变，不展示
                    pass
                else:
                    # 和更早的历史条目重复 → 文字重新出现，展示并复用翻译
                    # 检查是否已有同名展示条目，避免重复添加
                    if not self._result_window.has_entry_for_seq(existing.seq_id):
                        cached = self._cache.get(existing.text, source_lang, target_lang)
                        self._result_window.add_entry(
                            existing.seq_id, existing.text, cached
                        )
                    else:
                        logger.debug("[DEBUG-ocr] 跳过重复条目: seq_id=%d, text=%.80s",
                                     existing.seq_id, existing.text[:80])
                return

        # 未命中：新建槽条目
        self._slot_seq += 1
        seq_id = self._slot_seq
        entry = SlotEntry(seq_id=seq_id, text=text)
        self._pending_slot.append(entry)

        # 槽容量控制：移除最老的非翻译中条目
        while len(self._pending_slot) > MAX_PENDING_SLOT:
            removed = False
            for e in self._pending_slot:
                if e.status != "translating":
                    self._pending_slot.remove(e)
                    removed = True
                    break
            if not removed:
                # 槽中所有条目都在翻译中，移除最老的
                self._pending_slot.pop(0)
            else:
                break

        # 添加展示条目（加载动画）
        self._result_window.add_entry(seq_id, source_text=text)

        # 启动消费（如果空闲）
        self._try_consume_slot()

    def _on_ocr_error(self, error_msg: str) -> None:
        self._ocr_error_count += 1
        if self._ocr_error_count == 1:
            logger.warning("OCR 失败: %s", error_msg)
            self._result_window.show_notification("⚠ OCR 失败，详情见日志")
            message = f"OCR 失败：{error_msg}"
            if len(message) > 200:
                message = message[:197] + "..."
            self._tray_icon.showMessage(
                "RealTimeTranslate",
                message,
                QSystemTrayIcon.MessageIcon.Warning,
                5000,
            )
        else:
            logger.debug("OCR 连续失败 (第%d次): %s", self._ocr_error_count, error_msg)
        self._schedule_next_tick()

    # ─── 翻译消费循环（消费者）───────────────────

    def _try_consume_slot(self) -> None:
        """从槽中取下一个 pending 条目，启动翻译。"""
        if self._consuming:
            return

        # 找到下一个 pending 条目
        for entry in self._pending_slot:
            if entry.status == "pending":
                entry.status = "translating"
                self._consuming = True

                source_lang = self._settings.get("general.source_lang", "auto")
                target_lang = self._settings.get("general.target_lang", "zh")

                cached = self._cache.get(entry.text, source_lang, target_lang)
                if cached is not None:
                    entry.translated = cached
                    entry.status = "done"
                    self._result_window.update_entry_translation(entry.seq_id, cached)
                    self._consuming = False
                    self._try_consume_slot()
                    return

                self._start_translation(entry, source_lang, target_lang)
                return

    def _start_translation(
        self, entry: SlotEntry, source_lang: str, target_lang: str
    ) -> None:
        # 安全防护：不替换仍在运行的 Worker（已被 _consuming 保护，但防御性保留）
        if self._current_worker is not None and self._current_worker.isRunning():
            logger.warning("上一个翻译工作线程尚未结束，放弃本次翻译 (%s)", entry.text[:60])
            entry.status = "pending"
            self._consuming = False
            return

        self._current_worker = TranslationWorker(
            self._translator, entry.text, source_lang, target_lang
        )
        self._current_worker.translation_done.connect(self._on_translation_done)
        self._current_worker.translation_error.connect(self._on_translation_error)
        self._current_worker.start()

    def _on_translation_done(self, original: str, translated: str) -> None:
        if not self._is_running:
            return
        logger.debug("[DEBUG-trans] 翻译完成: original=%.120s -> translated=%.120s", original[:120], translated[:120])

        source_lang = self._settings.get("general.source_lang", "auto")
        target_lang = self._settings.get("general.target_lang", "zh")
        self._cache.put(original, source_lang, target_lang, translated)

        # 更新槽中匹配的条目
        for entry in self._pending_slot:
            if entry.text == original and entry.status == "translating":
                entry.translated = translated
                entry.status = "done"
                break

        # 更新所有展示条目中匹配 seq_id 的
        for entry in self._pending_slot:
            if entry.text == original:
                self._result_window.update_entry_translation(entry.seq_id, translated)

        self._consecutive_errors = 0
        self._channel_error_count = 0
        self._consuming = False

        self._try_consume_slot()

    def _on_translation_error(self, error_msg: str) -> None:
        if not self._is_running:
            return
        self._consecutive_errors += 1
        self._channel_error_count += 1
        channel = self._settings.get("translation.active_channel", "youdao")
        logger.warning("翻译失败 (渠道 %s 第%d次): %s", channel, self._channel_error_count, error_msg)

        # 标记失败条目
        for entry in self._pending_slot:
            if entry.status == "translating":
                entry.status = "pending"  # 恢复为 pending，允许重试
                break

        if self._channel_error_count == 1:
            self._channel_failed.add(channel)
            self._notify_channel_state()

        if self._channel_error_count >= CHANNEL_FAIL_THRESHOLD:
            if self._settings.get("translation.auto_switch_channel", True):
                if self._try_switch_channel():
                    self._channel_error_count = 0
                    self._consuming = False
                    self._try_consume_slot()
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
            self._consuming = False
            self._try_consume_slot()

    # ─── 渠道管理 ─────────────────────────────

    def _try_switch_channel(self) -> bool:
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
            if is_plugin_channel(name):
                continue  # 插件渠道不参与自动切换
            cfg = channels.get(name, {})
            if channel_has_credentials(cfg):
                self._settings.set("translation.active_channel", name)
                self._translator = create_translator(
                    name, self._settings.config.get("translation", {})
                )
                self._manage_warmup_state()
                self._cache.clear()
                display = CHANNEL_DISPLAY_NAMES.get(name, name)
                self._result_window.show_notification(f"⚠ 已自动切换至 {display}")
                self._notify_channel_state()
                logger.info("自动切换翻译渠道: %s → %s", current, name)
                return True

        return False

    def switch_channel(self, name: str) -> None:
        current = self._settings.get("translation.active_channel", "youdao")
        if name == current:
            return
        self._settings.set("translation.active_channel", name)
        self._translator = create_translator(
            name, self._settings.config.get("translation", {})
        )
        self._manage_warmup_state()
        self._cache.clear()
        self._failed_channels.discard(name)
        display = CHANNEL_DISPLAY_NAMES.get(name, name)
        self._result_window.show_notification(f"已切换至 {display}")
        self._notify_channel_state()
        logger.info("手动切换翻译渠道: %s → %s", current, name)

    def _on_channel_verified(self, channel: str) -> None:
        if channel in self._channel_failed:
            self._channel_failed.discard(channel)
            self._notify_channel_state()
            logger.info("渠道 %s 测试连接成功，已清除失败标记", channel)

    def _notify_channel_state(self) -> None:
        self._main_window.set_channel_state(
            active=self._settings.get("translation.active_channel", "youdao"),
            failed=self._channel_failed.copy(),
        )

    # ─── Timer ────────────────────────────────

    def _schedule_next_tick(self) -> None:
        if self._is_running:
            interval = max(
                MIN_CAPTURE_INTERVAL_MS,
                min(MAX_CAPTURE_INTERVAL_MS,
                    self._settings.get("general.ocr_interval_ms", 1000)),
            )
            if self._ocr_error_count > 0:
                # OCR 连续失败时指数退避，避免高频重试刷日志
                interval = min(
                    MAX_CAPTURE_INTERVAL_MS,
                    interval * (2 ** min(self._ocr_error_count, 3)),
                )
            self._pipeline_timer.start(interval)

    # ─── 配置变更 ─────────────────────────────

    def _on_config_changed(self, key: str, value) -> None:
        if key == "translation.active_channel":
            try:
                self._translator = create_translator(
                    value, self._settings.config.get("translation", {})
                )
                self._manage_warmup_state()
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

    # ─── 区域遮罩 ─────────────────────────────

    def _show_region_overlay(self) -> None:
        if self._selected_region is None:
            return
        bg = self._settings.get("result_window.bg_color", "#c8dcf0")
        opacity = self._settings.get("result_window.opacity", 0.85)
        self._region_overlay.set_style(bg, opacity)
        self._region_overlay.setGeometry(self._selected_region)
        self._region_overlay.show()

    def _on_region_overlay_changed(self, rect: QRect) -> None:
        self._selected_region = rect
        self._settings.set("general.region", {
            "x": rect.x(), "y": rect.y(),
            "width": rect.width(), "height": rect.height(),
        })
        self._settings.save()

    # ─── 结果窗口设置 ──────────────────────────

    def _on_result_window_resized(self, width: int, height: int) -> None:
        """用户拖动结果窗口边框缩放后，持久化尺寸和位置。

        直接写 config 绕开 set()，避免触发 config_changed →
        _apply_result_window_settings → move(旧坐标) 导致位置重置。
        """
        rw = self._settings.config.setdefault("result_window", {})
        rw["width"] = width
        rw["x"] = self._result_window.x()
        rw["y"] = self._result_window.y()
        self._settings.save()

    def _apply_result_window_settings(self) -> None:
        settings = self._settings.config.get("result_window", {})
        self._result_window.apply_settings(settings)
        if self._is_running:
            bg = self._settings.get("result_window.bg_color", "#c8dcf0")
            opacity = self._settings.get("result_window.opacity", 0.85)
            self._region_overlay.set_style(bg, opacity)

    # ─── 全局快捷键 ────────────────────────────

    def _init_hotkeys(self) -> None:
        enabled = self._settings.get("hotkeys.enabled", True)
        select_key = self._settings.get("hotkeys.select_region", "Ctrl+Shift+R")
        start_stop_key = self._settings.get("hotkeys.start_stop", "Ctrl+Shift+T")
        self._hotkey_manager.init(
            self._main_window, select_key, start_stop_key, enabled
        )

    def _warmup_translator(self) -> None:
        """如果当前渠道支持预热（如本地翻译），在后台加载模型。"""
        self._manage_warmup_state()

    def _manage_warmup_state(self) -> None:
        """统一管理模型预热 UI 状态：停止旧定时器 → 预热 → 按需启动 spinner + 轮询。"""
        # 停止旧的轮询定时器
        if hasattr(self, '_warmup_check_timer'):
            self._warmup_check_timer.stop()

        self._translator.warmup()

        if not self._translator.is_ready:
            self._main_window.set_running_enabled(False)
            self._warmup_check_timer = QTimer(self)
            self._warmup_check_timer.timeout.connect(self._check_warmup_ready)
            self._warmup_check_timer.start(500)
        else:
            self._main_window.set_running_enabled(True)

    def _check_warmup_ready(self) -> None:
        """轮询检查翻译服务是否就绪（模型加载完成），就绪后启用开始按钮。"""
        if self._translator.is_ready:
            self._warmup_check_timer.stop()
            self._main_window.set_running_enabled(True)

    def _warmup_ocr(self) -> None:
        """在后台线程中预热 pytesseract + PIL 的延迟导入，消除首次 OCR 的延迟。"""
        def _warm() -> None:
            try:
                from core.ocr_engine import _get_pytesseract
                _get_pytesseract()
                logger.debug("OCR 模块后台预热完成")
            except Exception:
                logger.warning("OCR 后台预热失败，首次 OCR 时将会正常加载", exc_info=True)

        t = threading.Thread(target=_warm, daemon=True, name="warmup-ocr")
        t.start()

    def _on_hotkey_select_region(self) -> None:
        if self._is_running:
            return
        self._main_window.trigger_select_region()

    def _on_hotkey_start_stop(self) -> None:
        if self._is_running:
            self._stop_pipeline()
        else:
            self._start_pipeline()

    def _on_settings_clicked(self) -> None:
        self._settings.save()
        self._apply_result_window_settings()
        self._ocr_engine.lang = "+".join(
            self._settings.get("general.ocr_languages", ["chi_sim", "eng"])
        )
        self._ocr_engine.enable_preprocessing = self._settings.get(
            "general.ocr_preprocessing", True
        )
        self._cache.clear()

    def cleanup(self) -> None:
        self._stop_pipeline()
        self._settings.save()
        self._hotkey_manager.cleanup()
        self._tray_icon.hide()

    def _on_quit(self) -> None:
        self.cleanup()
        QApplication.quit()
