from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QDockWidget, QWidget, QFrame, QFormLayout, QComboBox, QCheckBox, QScrollArea, QPushButton

import os

do_headers = False

class FastComboBox(QComboBox):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.view().pressed.connect(lambda index: (self.setCurrentIndex(index.row()), self.hidePopup()))

class Settingspanel(QDockWidget):
    models_dir = os.path.join(os.path.dirname(__file__), "runs")
    settings_closed = pyqtSignal(bool)
    allow_video_toggled = pyqtSignal(bool)
    antialiasing_toggled = pyqtSignal(bool)
    mipmapping_toggled = pyqtSignal(bool)
    animate_gifs_toggled = pyqtSignal(bool)
    antialiase_gifs_toggled = pyqtSignal(bool)
    gal_header_toggled = pyqtSignal(bool)
    sort_changed = pyqtSignal()
    single_instance_toggled = pyqtSignal(bool)
    thumbnail_size_changed = pyqtSignal(int)
    always_on_top_toggle = pyqtSignal(bool)
    tray_enabled = pyqtSignal(bool)
    gallery_style_changed = pyqtSignal(str)
    gallery_interaction_changed = pyqtSignal(str)
    acrylic_toggled = pyqtSignal(bool)
    font_changed = pyqtSignal(str)

    sort_options = ["Name", "Date Modified", "Date Created","Type", "Size", "Aspect Ratio", "Name Groups", "Histogram", "Similarity", "Prediction"]
    thumbnail_size_options = [str(i) for i in range(32, 528, 16)]
    fonts = ["Arial", "Calibri", "Courier New", "Times New Roman", "Comic Sans MS", 
             "Trebuchet MS", "Lato", "Segoe UI",
             "Consolas"]

    def __init__(self, save, parent=None):
        global do_headers
        super().__init__("Settings", parent)
        self.save = save
        self.container = QWidget()
        self.form_layout = QFormLayout(self.container)

        if do_headers:
            self.setTitleBarWidget(QWidget(styleSheet="background: transparent;"))
        self.setStyleSheet("QDockWidget { background: transparent; } QDockWidget::title { background: rgba(0,0,0,0.15); }")

        self._add_divider()
        self.sort_combo = self._add_combo("Sort By", list(self.sort_options), "sort_method", "Name", callback=self._emit_sort_state)
        self.asc_desc_combo = self._add_combo("Order", ["Ascending", "Descending"], "sort_order", "Ascending", callback=self._emit_sort_state)
        self.eol_behaviour_combo = self._add_combo("On last item", ["Stop", "Loop", "Next Folder"], "eol_behaviour", "Stop")
        self.allow_videos_check = self._add_check("Videos:", "allow_videos", True, signal=self.allow_video_toggled)
        self.predict_menu = QPushButton("Prediction menu")
        self.predict_menu.clicked.connect(self.open_predict_menu)

        self.form_layout.addRow("Prediction", self.predict_menu)
        self.selected_model = self._add_combo("Model", ["None"], "selected_model", "None")
        self.refresh_model_options()
        
        self._add_divider()
        self.gallery_style = self._add_combo("Gallery Style", ["Floating", "Dock"], "gallery_style", "Dock", signal=self.gallery_style_changed)
        self.gallery_interaction = self._add_combo("Interaction", ["Checkbox", "File explorer"], "gallery_interaction", "Checkbox", signal=self.gallery_interaction_changed)
        self.thumbnail_size = self._add_combo("Thumbsize", self.thumbnail_size_options, "thumbnail_size", 128, signal=self.thumbnail_size_changed, type_cast=int)
        self.gallery_font = self._add_combo("Font", self.fonts, "gal_font", "Arial", signal=self.font_changed)
        self.animate_gifs = self._add_check("Animate gifs:", "animate_gifs", True, signal=self.animate_gifs_toggled)
        self.antialiase_gifs = self._add_check("Antialiase gifs:", "antialiase_gifs", False, signal=self.antialiase_gifs_toggled)
        self.gallery_headers_check = self._add_check("Header:", "gal_header", True, signal=self.gal_header_toggled)

        self._add_divider()
        self.aa_check = self._add_check("Antialiasing:", "antialiasing", True, signal=self.antialiasing_toggled)
        self.aa_check = self._add_check("Mipmapping:", "mipmapping", True, signal=self.mipmapping_toggled)

        self._add_divider()
        self.acrylic_check = self._add_check("Transparency:", "acrylic_enabled", False, signal=self.acrylic_toggled)
        
        self._add_divider()
        self.si_check = self._add_check("Single instance:", "single_instance", True, signal=self.single_instance_toggled)
        self.top_check = self._add_check("Always on top:", "always_on_top", False, signal=self.always_on_top_toggle)
        self.tray_check = self._add_check("Close to tray:", "tray_enabled", False, signal=self.tray_enabled)
        #self._add_divider()

        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setMinimumWidth(265)
        scroll_area.setMaximumWidth(265)
        scroll_area.setWidget(self.container)
        
        self.setWidget(scroll_area)

    def open_predict_menu(self):
        from widgets.train import MainWindow
        dialog = MainWindow()
        dialog.exec()
        self.refresh_model_options()
        #window.show()

    def _add_divider(self):
        line = QFrame(frameShape=QFrame.Shape.HLine)
        line.setStyleSheet("QFrame { color: rgba(255,255,255,30); }")
        self.form_layout.addRow(line)

    def helper(self, setting_key, text):
        if text == "None": return
        path_dict = {x:os.path.join(Settingspanel.models_dir, x) for x in os.listdir(Settingspanel.models_dir)}
        path = path_dict[text]
        self.save.setValue(setting_key, path)
    
    def _add_combo(self, label, items, setting_key, default, signal=None, type_cast=str, callback=None):
        combo = FastComboBox()
        combo.addItems(items)
        combo.setCurrentText(self.save.value(setting_key, default, type=str))
        if label == "Model":
            combo.currentTextChanged.connect(lambda text: self.helper(setting_key, text))
        else:
            combo.currentTextChanged.connect(lambda text: (
                self.save.setValue(setting_key, text),
                signal.emit(type_cast(text)) if signal else None,
                callback() if callback else None
            ))
        self.form_layout.addRow(label, combo)
        return combo

    def _add_check(self, label, setting_key, default, signal=None):
        has_colon = ":" in label
        check = QCheckBox("" if has_colon else label)
        check.setChecked(self.save.value(setting_key, default, type=bool))
        check.toggled.connect(lambda state: (
            self.save.setValue(setting_key, bool(state)),
            signal.emit(state) if signal else None
        ))
        self.form_layout.addRow(label.strip(":"), check) if has_colon else self.form_layout.addRow(check)
        return check

    def _emit_sort_state(self):
        self.sort_changed.emit()

    def _scroll_thumbnail_size(self, step):
        if 0 <= (new_idx := self.thumbnail_size_options.index(self.thumbnail_size.currentText()) + step) < len(self.thumbnail_size_options):
            self.thumbnail_size.setCurrentText(self.thumbnail_size_options[new_idx])

    def update_thumbnail_combo_box(self, int):
        self.thumbnail_size.setCurrentText(str(int))

    def closeEvent(self, event=None):
        self.settings_closed.emit(True)
        super().closeEvent(event)

    def refresh_model_options(self):
        models_dir = Settingspanel.models_dir
        os.makedirs(models_dir, exist_ok=True)

        entries = sorted(
            x for x in os.listdir(models_dir)
            if os.path.isdir(os.path.join(models_dir, x))
        )
        self.model_paths = {name: os.path.join(models_dir, name) for name in entries}
        options = ["None"] + entries

        saved_path = self.save.value("selected_model", "None", type=str)
        saved_name = next(
            (name for name, path in self.model_paths.items() if path == saved_path),
            "None",
        )

        combo = self.selected_model
        combo.blockSignals(True)
        try:
            combo.clear()
            combo.addItems(options)
            combo.setCurrentText(saved_name if saved_name in options else "None")
        finally:
            combo.blockSignals(False)
            