import faulthandler
import sys

# faulthandler 仅开发模式启用，打包为 windowed 模式时 sys.stderr 为 None 会报错
if not getattr(sys, "frozen", False):
    faulthandler.enable()

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from core.app_controller import AppController
from utils.constants import APP_VERSION, resource_path
from utils.logger_config import setup_logging
from utils.single_instance import SingleInstance


def main() -> None:
    single_instance = SingleInstance()
    if not single_instance.acquire():
        return

    setup_logging()
    app = QApplication(sys.argv)
    # 托盘应用：选择区域期间主窗口会隐藏，关闭选择器时不能因“最后一个窗口关闭”而退出
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(QIcon(resource_path("img/app.ico")))
    app.setApplicationName("RealTimeTranslate")
    app.setApplicationVersion(APP_VERSION)

    controller = AppController(single_instance=single_instance)
    controller.show()

    exit_code = app.exec()
    single_instance.close()
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
