import logging
import sys
from pathlib import Path


def setup_logging(log_dir: Path | None = None) -> None:
    if log_dir is None:
        log_dir = Path.home() / "AppData" / "Roaming" / "TranslateTool" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)

    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = logging.FileHandler(
        log_dir / "app.log", encoding="utf-8", mode="a"
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(fmt)

    root_logger = logging.getLogger()
    root_logger.setLevel(logging.DEBUG)
    root_logger.addHandler(file_handler)

    # 控制台输出仅在开发模式启用（打包为 windowed 时 sys.stderr 为 None）
    if not getattr(sys, "frozen", False):
        console_handler = logging.StreamHandler(sys.stderr)
        console_handler.setLevel(logging.WARNING)
        console_handler.setFormatter(fmt)
        root_logger.addHandler(console_handler)
