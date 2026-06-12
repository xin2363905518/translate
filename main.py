import faulthandler
import sys

# faulthandler 仅开发模式启用，打包为 windowed 模式时 sys.stderr 为 None 会报错
if not getattr(sys, "frozen", False):
    faulthandler.enable()

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from core.app_controller import AppController
from utils.constants import resource_path
from utils.logger_config import setup_logging


def main() -> None:
    setup_logging()
    app = QApplication(sys.argv)
    app.setWindowIcon(QIcon(resource_path("img/app.ico")))
    app.setApplicationName("RealTimeTranslate")
    app.setApplicationVersion("1.0.0")

    controller = AppController()
    controller.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
