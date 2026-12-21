import os
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import QWidget, QLabel, QMenu, QHBoxLayout, QSizePolicy
from PyQt6.QtGui import QGuiApplication, QPainter, QFont, QFontMetrics

class ElidedLabel(QLabel):
    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self._full_text = text

    def setText(self, text):
        self._full_text = text
        self.update()

    def text(self): return self._full_text

    def paintEvent(self, event):
        painter, metrics = QPainter(self), QFontMetrics(self.font())
        rect = self.contentsRect()
        rect.setLeft(rect.left() + 12)
        available_width = rect.width() - 4

        if (full_width := metrics.horizontalAdvance(self._full_text)) <= available_width:
            final_text = self._full_text
        else:
            base_name, ext = os.path.splitext(self._full_text)
            ext_w, ell_w = metrics.horizontalAdvance(ext), metrics.horizontalAdvance("...")
            if available_width > (ext_w + ell_w):
                final_text = metrics.elidedText(base_name, Qt.TextElideMode.ElideRight, available_width - ext_w) + ext
            else:
                final_text = metrics.elidedText(self._full_text, Qt.TextElideMode.ElideRight, available_width)

        painter.setPen(self.palette().text().color())
        painter.drawText(rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, final_text)
        painter.end()

class StatsPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.mono_font, self.current_full_path = None, ""
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(22)
        self.setMinimumWidth(1)
        self.setStyleSheet("StatsPanel { background-color: #2D2D2D; border-top: 1px solid #444; } QLabel { color: #B0B0B0; padding: 0 5px; }")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 0, 10, 0)
        layout.setSpacing(0)

        self.labels = {
            "name": ElidedLabel("-"),
            "size": self._create_label("size", 80),
            "res": self._create_label("res", 85),
            "frames": self._create_label("frames", 70)
        }
        self.labels["frames"].setStyleSheet("border-right: none;")
        self.labels["name"].setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.labels["name"].setToolTip("Double-click to copy path | Right-click for options")
        self.labels["name"].setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

        for label in self.labels.values(): layout.addWidget(label)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.RightButton: self._show_name_context_menu(event.pos())
        return super().mousePressEvent(event)

    def _create_label(self, name="", width=None):
        lbl = QLabel("-")
        if width: lbl.setFixedWidth(width)
        if not self.mono_font: self.mono_font = QFont("Consolas", 10)
        lbl.setFont(self.mono_font)
        lbl.setAlignment(Qt.AlignmentFlag.AlignVCenter | (Qt.AlignmentFlag.AlignRight if name == "size" else Qt.AlignmentFlag.AlignLeft))
        return lbl

    def update_stats(self, meta):
        self.current_full_path = meta.full_path
        self.labels["name"].setText(meta.name)
        self.labels["size"].setText(meta.size)
        self.labels["res"].setText(meta.res)
        self.labels["frames"].setText(meta.length)

    def update_res(self, metadata):
        self.labels["res"].setText(metadata.res)

    def update_time(self, duration, pos=None):
        self.labels["frames"].setText(f"{pos//1000}/{duration/1000:.1f}s" if pos else str(duration//1000+1))

    def update_frames(self, state):
        self.labels["frames"].setText(state)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.current_full_path:
            QGuiApplication.clipboard().setText(self.current_full_path)
            self.labels["name"].setStyleSheet("color: #00FF7F; font-weight: bold;")
            QTimer.singleShot(700, lambda: self.labels["name"].setStyleSheet(""))
        super().mouseDoubleClickEvent(event)
            
    def _show_name_context_menu(self, pos):
        if not self.current_full_path: return
        menu = QMenu(self)
        open_act, copy_act = menu.addAction("Show in File Explorer"), menu.addAction("Copy Full Path")
        chosen_action = menu.exec(self.labels["name"].mapToGlobal(pos))
        if chosen_action == open_act: self.window().file_manager.open_in_explorer(path=self.current_full_path)
        elif chosen_action == copy_act: self.window().file_manager.copy_paths_to_clipboard(path=self.current_full_path)
