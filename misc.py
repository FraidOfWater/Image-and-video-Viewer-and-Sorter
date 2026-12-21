import os, sys
from PyQt6.QtCore import Qt, pyqtSignal, QObject, QTimer, QRect, QTextStream
from PyQt6.QtWidgets import QMainWindow, QLabel, QPushButton, QHBoxLayout, QVBoxLayout, QDialog, QLineEdit

#lazy from PyQt6.QtGui import QPixmap
#lazy from PyQt6.QtNetwork import QLocalServer
#lazy import ctypes

class WindowDragResizeMixin:
    """A mixin to handle frameless window dragging and resizing."""
    def mixin_mousePressEvent(self, event):
        if event.modifiers() == Qt.KeyboardModifier.ShiftModifier and event.button() == Qt.MouseButton.LeftButton:
            self._is_ctrl_resizing = True
            self._resize_start_pos = event.globalPosition().toPoint()
            self._resize_start_geometry = self.window().geometry()
            win_pos = self.window().mapFromGlobal(event.globalPosition().toPoint())
            self._resize_left, self._resize_top = win_pos.x() < self.window().width() / 2, win_pos.y() < self.window().height() / 2
        elif event.modifiers() == Qt.KeyboardModifier.ControlModifier and event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint()
        event.accept()

    def mixin_mouseMoveEvent(self, event):
        if getattr(self, '_is_ctrl_resizing', False):
            delta = event.globalPosition().toPoint() - self._resize_start_pos
            new_geo = QRect(self._resize_start_geometry)
            if self._resize_left: new_geo.setLeft(new_geo.left() + delta.x())
            else: new_geo.setRight(new_geo.right() + delta.x())
            if self._resize_top: new_geo.setTop(new_geo.top() + delta.y())
            else: new_geo.setBottom(new_geo.bottom() + delta.y())
            if new_geo.width() >= self.window().minimumWidth() and new_geo.height() >= self.window().minimumHeight():
                self.window().setGeometry(new_geo)
        elif getattr(self, '_drag_pos', None):
            global_pos = event.globalPosition().toPoint()
            self.window().move(self.window().pos() + global_pos - self._drag_pos)
            self._drag_pos = global_pos
        event.accept()

    def mixin_mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._is_ctrl_resizing, self._drag_pos = False, None
            event.accept()

class FramelessWindow(QMainWindow, WindowDragResizeMixin):
    """Custom window without borders, with transparency."""
    def showEvent(self, event):
        super().showEvent(event)
        if sys.platform == "win32": self.setup_native_window()

    def setup_native_window(self):
        hwnd = int(self.winId())
        import ctypes
        preference = ctypes.c_int(2)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(preference), ctypes.sizeof(preference))
        ctypes.windll.user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0020 | 0x0001 | 0x0002 | 0x0004)

    def _toggle_acrylic_transparency(self, state: bool):
        self.is_acrylic_enabled = state
        self.settings.setValue("acrylic_enabled", state)
        self._apply_native_acrylic(state)

    def _apply_native_acrylic(self, enable: bool, hex_color_rgba=0x55202020):
        alpha, blue, green, red = (hex_color_rgba >> 24) & 0xFF, (hex_color_rgba >> 16) & 0xFF, (hex_color_rgba >> 8) & 0xFF, hex_color_rgba & 0xFF
        rgba_css = f"rgba({red}, {green}, {blue}, {alpha / 255.0:.2f})"
        base_style = "QMainWindow::separator { background-color: transparent; width: 5px; height: 5px; } QMainWindow::separator:hover { background-color: #4A90E2; } QDockWidget { color: #ccc; font-weight: bold; }"
        ##2D2D2D
        if os.name == 'nt':
            try:
                import ctypes
                hwnd = int(self.winId())
                class ACCENT_POLICY(ctypes.Structure):
                    _fields_ = [('AccentState', ctypes.c_int), ('AccentFlags', ctypes.c_int), ('GradientColor', ctypes.c_int), ('AnimationId', ctypes.c_int)]
                class WINDOWCOMPOSITIONATTRIBDATA(ctypes.Structure):
                    _fields_ = [('Attribute', ctypes.c_int), ('Data', ctypes.c_void_p), ('SizeOfData', ctypes.c_size_t)]

                accent = ACCENT_POLICY(AccentState=4 if enable else 0, GradientColor=hex_color_rgba if enable else 0, AccentFlags=0)
                data = WINDOWCOMPOSITIONATTRIBDATA(Attribute=19, Data=ctypes.cast(ctypes.byref(accent), ctypes.c_void_p), SizeOfData=ctypes.sizeof(accent))
                ctypes.windll.user32.SetWindowCompositionAttribute(hwnd, ctypes.byref(data))

                bg = "background-color: transparent;" if enable else ""
                self.setStyleSheet(f"QMainWindow {{ {bg} }} {base_style}")
            except Exception as e:
                print(f"Failed to apply Windows Acrylic effect: {e}")
                self.setStyleSheet(f"QMainWindow {{ background-color: {rgba_css}; }} {base_style}" if enable else base_style)

        elif os.name == 'posix' and sys.platform.startswith('linux'):
            if enable:
                import ctypes
                self.setStyleSheet(f"QMainWindow {{ background-color: {rgba_css}; }} {base_style}")
                try:
                    x11 = ctypes.cdll.LoadLibrary("libX11.so.6")
                    if display := x11.XOpenDisplay(None):
                        win_id, blur_atom = int(self.winId()), x11.XInternAtom(display, b"_KDE_NET_WM_BLUR_BEHIND_REGION", False)
                        x11.XChangeProperty(display, win_id, blur_atom, 6, 32, 0, ctypes.byref(ctypes.c_ulong(0)), 1)
                        x11.XFlush(display); x11.XCloseDisplay(display)
                except Exception: pass
            else:
                self.setStyleSheet(base_style)

    def mouseMoveEvent(self, event): self.mixin_mouseMoveEvent(event); super().mouseMoveEvent(event)
    def mousePressEvent(self, event): self.mixin_mousePressEvent(event); super().mousePressEvent(event)
    def mouseReleaseEvent(self, event): self.mixin_mouseReleaseEvent(event); super().mouseReleaseEvent(event)
    def exit_application(self): self.close()

class SingleInstanceServer(QObject):
    path_given = pyqtSignal(list)

    def __init__(self, server_name: str, lock_file):
        super().__init__()
        self.server_name, self.lock_file, self.server = server_name, lock_file, None

    def start(self):
        from PyQt6.QtNetwork import QLocalServer
        self.server = QLocalServer(self)
        QLocalServer.removeServer(self.server_name)
        self.server.listen(self.server_name)
        self.server.newConnection.connect(self._handle_new_connection)
        open(os.path.join(os.path.dirname(__file__), "server_online"), "w").close()

    def _handle_new_connection(self):
        socket = self.server.nextPendingConnection()
        socket.readyRead.connect(lambda: self._read_data(socket))

    def _read_data(self, socket):
        try:
            if path := QTextStream(socket).readAll(): self.path_given.emit([path])
        except Exception as e: print(e)
        socket.disconnectFromServer()

    def shutdown(self):
        if self.server and self.server.isListening():
            name = self.server.serverName()
            self.server.close()
            from PyQt6.QtNetwork import QLocalServer
            QLocalServer.removeServer(name)
        if os.path.exists(self.lock_file):
            try: os.remove(self.lock_file)
            except Exception as e: print("Lock file removal failed.", e)

class OSDNotification(QLabel):
    """A floating on-screen display notification that fades out automatically."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint)
        self.setStyleSheet("QLabel { background-color: rgba(40, 40, 40, 220); color: rgba(255, 255, 255, 240); border-radius: 8px; padding: 12px 24px; font-size: 16px; font-weight: bold; border: 1px solid rgba(150, 100, 100, 0.5); }")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hide()
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.hide)

    def show_message(self, text, duration_ms=2000):
        self.setText(text); self.adjustSize()
        if self.parent():
            r = self.parent().rect()
            self.move((r.width() - self.width()) // 2, r.height() - self.height() - 60)
        self.show(); self.raise_()
        self.timer.start(duration_ms)

class FileConflictDialog(QDialog):
    def __init__(self, source_path, dest_path, parent=None):
        super().__init__(parent)
        self.setWindowTitle("File Conflict Detected")
        self.setModal(True)
        self.new_path = None
        self.dest_dir = os.path.dirname(dest_path)

        layout = QVBoxLayout(self)
        thumb_layout = QHBoxLayout()
        thumb_layout.addLayout(self._create_preview_panel("Moving File (Source)", source_path))
        thumb_layout.addLayout(self._create_preview_panel("Existing File (Destination)", dest_path))
        layout.addLayout(thumb_layout)

        layout.addWidget(QLabel(f"The file '{os.path.basename(dest_path)}' already exists.\nProvide a new name to rename and move it:"))
        self.name_input = QLineEdit(os.path.basename(dest_path))
        layout.addWidget(self.name_input)

        btn_layout = QHBoxLayout()
        btn_rename, btn_cancel = QPushButton("Rename and Move"), QPushButton("Skip / Cancel")
        btn_rename.clicked.connect(self._on_rename_clicked)
        btn_cancel.clicked.connect(self.reject)
        btn_layout.addWidget(btn_rename); btn_layout.addWidget(btn_cancel)
        layout.addLayout(btn_layout)

    def _create_preview_panel(self, title, file_path):
        panel = QVBoxLayout()
        panel.addWidget(QLabel(title))
        img_label = QLabel()
        img_label.setFixedSize(150, 150)
        img_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        img_label.setStyleSheet("border: 1px solid #ccc; background: transparent;")

        from PyQt6.QtGui import QPixmap
        pixmap = QPixmap(file_path)
        if not pixmap.isNull():
            img_label.setPixmap(pixmap.scaled(150, 150, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        else:
            img_label.setText("No Preview\n(Not an image)")
        panel.addWidget(img_label)
        return panel

    def _on_rename_clicked(self):
        if new_name := self.name_input.text().strip():
            self.new_path = os.path.join(self.dest_dir, new_name)
            self.accept()
