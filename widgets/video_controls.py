from PyQt6.QtCore import Qt, QSize
from PyQt6.QtWidgets import QWidget, QPushButton, QSlider, QHBoxLayout

class ClickableSlider(QSlider):
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            target_value = self.style().sliderValueFromPosition(self.minimum(), self.maximum(), int(event.position().x()), self.width(), self.invertedAppearance())
            self.setValue(target_value)
            self.sliderMoved.emit(target_value)
        super().mousePressEvent(event)

class VideoControlPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)

        self.layout = QHBoxLayout(self)
        self.layout.setContentsMargins(5, 2, 5, 2)

        self._play_icon, self._pause_icon = None, None

        self.play_btn = QPushButton()
        self.play_btn.setStyleSheet("border: none; color: white; font-size: 16px;")

        self.timeline = ClickableSlider(Qt.Orientation.Horizontal)
        self.timeline.setFixedHeight(12)
        self.timeline.setStyleSheet("""
            QSlider::groove:horizontal { border: none; background: #3A3A3A; height: 6px; border-radius: 0px; }
            QSlider::sub-page:horizontal { background: #FF5733; border-radius: 0px; }
            QSlider::handle:horizontal { background: #FFFFFF; border: 1px solid #555555; width: 16px; margin-top: -2px; margin-bottom: -2px; border-radius: 0px; }
        """)

        self.layout.addWidget(self.play_btn)
        self.layout.addWidget(self.timeline)

    def deferred_slider(self, volume, func, save):
        self.volume_slider = ClickableSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(int(volume*100))
        self.volume_slider.setFixedWidth(80); self.volume_slider.setFixedHeight(12)
        self.volume_slider.setStyleSheet(self.timeline.styleSheet())
        self.layout.addWidget(self.volume_slider)
        self.volume_slider.valueChanged.connect(lambda a: func(a/100))
        self.volume_slider.sliderReleased.connect(lambda: save.setValue("volume", self.volume_slider.value()/100))

    def showEvent(self, event):
        super().showEvent(event)
        if hasattr(self, "_icons_loaded") and not self._icons_loaded:
            self.play_btn.setIcon(self.pause_icon)
            self.play_btn.setIconSize(QSize(18, 18))
            self._icons_loaded = True

    @property
    def play_icon(self):
        if self._play_icon is None:
            from CONFIGURATION import Icons
            from PyQt6.QtGui import QIcon
            self._play_icon = QIcon(Icons.PLAY)
        return self._play_icon

    @property
    def pause_icon(self):
        if self._pause_icon is None:
            from CONFIGURATION import Icons
            from PyQt6.QtGui import QIcon
            self._pause_icon = QIcon(Icons.PAUSE)
        return self._pause_icon
