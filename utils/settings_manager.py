import copy
import json
import logging
import shutil
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from utils.constants import BACKUP_FILE_NAME, CONFIG_DIR_NAME, CONFIG_FILE_NAME, DEFAULT_CONFIG

logger = logging.getLogger(__name__)


class SettingsManager(QObject):
    config_changed = Signal(str, object)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.config_dir = Path.home() / "AppData" / "Roaming" / CONFIG_DIR_NAME
        self.config_path = self.config_dir / CONFIG_FILE_NAME
        self.backup_path = self.config_dir / BACKUP_FILE_NAME
        self.config = self.load()

    def _expand_defaults(self) -> dict:
        """递归合并默认配置，确保所有键都存在。"""
        merged = copy.deepcopy(DEFAULT_CONFIG)
        for key, value in self.config.items():
            if key in merged and isinstance(merged[key], dict) and isinstance(value, dict):
                merged[key].update(value)
            else:
                merged[key] = value
        return merged

    def load(self) -> dict:
        for path in (self.config_path, self.backup_path):
            if path.exists():
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    if isinstance(data, dict):
                        self.config = data
                        return self._expand_defaults()
                except (json.JSONDecodeError, OSError) as e:
                    logger.warning("配置文件损坏 %s: %s", path, e)
                    try:
                        path.rename(path.with_suffix(path.suffix + ".corrupted"))
                    except OSError:
                        pass
        self.config = {}
        logger.info("使用默认配置")
        return copy.deepcopy(DEFAULT_CONFIG)

    def save(self) -> bool:
        self.config_dir.mkdir(parents=True, exist_ok=True)
        temp_path = self.config_path.with_suffix(".tmp")
        try:
            with open(temp_path, "w", encoding="utf-8") as f:
                json.dump(self.config, f, indent=2, ensure_ascii=False)
            if self.config_path.exists():
                shutil.copy2(self.config_path, self.backup_path)
            temp_path.replace(self.config_path)
            return True
        except OSError as e:
            logger.error("保存配置失败: %s", e)
            return False

    def get(self, key: str, default=None):
        keys = key.split(".")
        node = self.config
        for k in keys:
            if isinstance(node, dict):
                node = node.get(k)
            else:
                return default
        return node if node is not None else default

    def set(self, key: str, value) -> None:
        keys = key.split(".")
        node = self.config
        for k in keys[:-1]:
            if k not in node or not isinstance(node[k], dict):
                node[k] = {}
            node = node[k]
        old_value = node.get(keys[-1])
        node[keys[-1]] = value
        if old_value != value:
            self.config_changed.emit(key, value)

    def restore_defaults(self) -> None:
        self.config = copy.deepcopy(DEFAULT_CONFIG)
