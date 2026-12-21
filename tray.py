import os, sys
from PyQt6.QtGui import QIcon, QPixmap
from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from widgets.exe_icons import _load_largest_ico_from_disk, load_embedded_icon_qimage


def get_tray_icon(exe_path: str, fallback_ico: str | None = None) -> QIcon:
    qimg = load_embedded_icon_qimage(exe_path, "DEFAULT")
    if (qimg is None or qimg.isNull()) and fallback_ico:
        qimg = _load_largest_ico_from_disk(fallback_ico)
    if qimg is None or qimg.isNull():
        return QIcon()
    return QIcon(QPixmap.fromImage(qimg))

class TrayController:
    def __init__(self, app: QApplication, on_open, on_quit, exe_path: str | None = None, fallback_ico: str | None = None):
        self.app = app
        self.on_open = on_open
        self.on_quit = on_quit

        self.app.setQuitOnLastWindowClosed(False)

        exe = os.path.abspath(exe_path or sys.executable)
        icon = get_tray_icon(exe, fallback_ico=fallback_ico)
        if icon.isNull():
            icon = self.app.windowIcon()

        self.tray = QSystemTrayIcon(icon, self.app)
        self.tray.setToolTip("Prototypical Gallery Viewer")

        menu = QMenu()
        open_act = menu.addAction("Open")
        open_act.triggered.connect(self.on_open)
        menu.addSeparator()
        quit_act = menu.addAction("Quit")
        quit_act.triggered.connect(self.on_quit)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_activated)

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason):
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.on_open()

    def start(self):
        if QSystemTrayIcon.isSystemTrayAvailable() and not self.tray.isVisible():
            self.tray.show()

    def stop(self):
        self.tray.hide()
        self.tray.deleteLater()


def main():
    app = QApplication(sys.argv)
    controller = TrayController(
        app=app,
        on_open=lambda: controller.tray.showMessage("Tray App", "App opened"),
        on_quit=app.quit,
        exe_path="prototype.exe",
    )
    controller.start()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()