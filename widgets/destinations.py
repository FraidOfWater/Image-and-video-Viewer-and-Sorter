from PyQt6.QtCore import Qt, QObject, pyqtSignal, QEvent, QMimeData, QUrl, QRunnable, QThreadPool
from PyQt6.QtWidgets import QWidget, QDockWidget, QFrame, QLabel, QPushButton,  QInputDialog, QFileDialog, QHBoxLayout, QVBoxLayout, QScrollArea, QSizePolicy
from PyQt6.QtGui import QKeySequence, QDrag, QIcon, QCursor, QDesktopServices

import os, random

from CONFIGURATION import Icons
random.seed(1)

class ColorUtils:
    @staticmethod
    def random_color():
        r, g, b = (int(random.random() * 256) for _ in range(3))
        if (r * 0.299 + g * 0.587 + b * 0.114) > 200:
            m = max(r, g, b)
            if m == r: r = max(0, r - 50)
            elif m == g: g = max(0, g - 50)
            else: b = max(0, b - 50)
        return f'#{r:02X}{g:02X}{b:02X}'

    @staticmethod
    def _rgb_to_hsv(r, g, b):
        maxc, minc = max(r, g, b), min(r, g, b)
        v = maxc
        if minc == maxc: return 0.0, 0.0, v
        s = (maxc - minc) / maxc
        rc, gc, bc = (maxc - r) / (maxc - minc), (maxc - g) / (maxc - minc), (maxc - b) / (maxc - minc)
        h = (bc - gc) if r == maxc else (2.0 + rc - bc if g == maxc else 4.0 + gc - rc)
        return (h % 6.0) / 6.0, s, v

    @staticmethod
    def _hsv_to_rgb(h, s, v):
        if s == 0.0: return v, v, v
        i = int(h * 6.0) % 6
        f, p, q, t = (h * 6.0) - int(h * 6.0), v * (1.0 - s), v * (1.0 - s * ((h * 6.0) - int(h * 6.0))), v * (1.0 - s * (1.0 - ((h * 6.0) - int(h * 6.0))))
        return [(v, t, p), (q, v, p), (p, v, t), (p, q, v), (t, p, v), (v, p, q)][i]

    @staticmethod
    def darken_color(hex_color, warmth=0.04, richness=0.15, dim=0.1, shadow=0.15):
        if not hex_color or len(c := hex_color.lstrip('#')) != 6: return "#444444"
        r, g, b = (int(c[i:i+2], 16) / 255.0 for i in (0, 2, 4))
        h, s, v = ColorUtils._rgb_to_hsv(r, g, b)
        r, g, b = ColorUtils._hsv_to_rgb((h - warmth + 0.02) % 1.0, min((s + richness) * 1.1, 1.0), max((v - dim) * (1 - shadow), 0.0))
        return f"#{int(r * 255):02x}{int(g * 255):02x}{int(b * 255):02x}"

    @staticmethod
    def get_contrast(hex_color):
        try:
            r, g, b = (int(hex_color.lstrip('#')[i:i+2], 16) for i in (0, 2, 4))
            return 'black' if (0.299 * r + 0.587 * g + 0.114 * b) > 128 else 'white'
        except: return 'black'

class ColorWorkerSignals(QObject):
    finished = pyqtSignal(str, str)

class ColorWorker(QRunnable):
    def __init__(self, path):
        super().__init__()
        self.path = path
        self.signals = ColorWorkerSignals()
        self.cfg = {'max_img': 30, 'thumb': 400, 'crop': 0.6, 'min_var': 30, 'gamma': 1.1, 'sat': 1.5, 'val': 1.5}

    def run(self):
        try:
            cfg = self.cfg
            images = []
            exts = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tiff")
            import numpy as np
            for root, _, files in os.walk(self.path):
                for filename in files:
                    if not filename.lower().endswith(exts): continue
                    try:
                        from PIL import Image
                        with Image.open(os.path.join(root, filename)) as img:
                            img.thumbnail((cfg["thumb"], cfg["thumb"]), Image.Resampling.LANCZOS)
                            images.append(np.asarray(img.convert("RGB"), dtype=np.uint8))
                    except Exception as e: print(e); continue
                    if len(images) >= cfg["max_img"]: break
                if len(images) >= cfg["max_img"]: break
            if not images: return
            reds, greens, blues = [], [], []
            crop_fraction = cfg["crop"]
            min_var = cfg["min_var"]
            for img in images:
                h, w = img.shape[:2]
                ch, cw = int(h * crop_fraction), int(w * crop_fraction)
                y0, x0 = (h - ch) // 2, (w - cw) // 2
                crop = img[y0:y0 + ch, x0:x0 + cw]
                variation = crop.max(axis=2) - crop.min(axis=2)
                mask = variation > min_var
                if not np.any(mask): continue
                pixels = crop[mask]
                reds.append(pixels[:, 0])
                greens.append(pixels[:, 1])
                blues.append(pixels[:, 2])
            if not reds: return
            r, g, b = np.median(np.concatenate(reds)), np.median(np.concatenate(greens)), np.median(np.concatenate(blues))
            gamma = cfg["gamma"]
            if gamma != 1.0:
                inv_gamma = 1.0 / gamma
                r, g, b = (r / 255.0) ** inv_gamma, (g / 255.0) ** inv_gamma, (b / 255.0) ** inv_gamma
            else: r /= 255.0; g /= 255.0; b /= 255.0
            h, s, v = ColorUtils._rgb_to_hsv(r, g, b)
            s, v = min(s * cfg["sat"], 1.0), min(v * cfg["val"], 1.0)
            r, g, b = ColorUtils._hsv_to_rgb(h, s, v)
            color = f"#{int(r * 255):02x}{int(g * 255):02x}{int(b * 255):02x}"
            self.signals.finished.emit(self.path, color)
        except Exception as e:
            print(f"Color calculation failed: {e}")

class DestinationButton(QPushButton):
    item_dropped = pyqtSignal(str, list)

    def __init__(self, path, colors, font_family, font_size, parent=None):
        super().__init__(parent)
        self.path, self.font_spec = path, (font_family, font_size)
        self.setAcceptDrops(True)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.set_colors(*colors)

    def set_colors(self, *colors):
        self.colors = colors
        self._apply_style()

    def _apply_style(self, drag_active=False):
        bg, fg = (self.colors[1], self.colors[3]) if drag_active else (self.colors[0], self.colors[2])
        self.setStyleSheet(f"""
            QPushButton {{
                background-color: {bg}; color: {fg}; text-align: left; padding-left: 10px;
                font-family: '{self.font_spec[0]}'; font-size: {self.font_spec[1]};
                border: none; border-top-right-radius: 4px; border-bottom-right-radius: 4px;
            }}
            QPushButton:hover {{ background-color: {self.colors[1]}; color: {self.colors[3]}; }}
        """)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self._apply_style(True)
        else: event.ignore()

    def dragLeaveEvent(self, event): self._apply_style(False)

    def dropEvent(self, event):
        if event.mimeData().hasUrls() and (urls := [os.path.normpath(u.toLocalFile()) for u in event.mimeData().urls() if u.isLocalFile()]):
            self.item_dropped.emit(self.path, urls)
            event.acceptProposedAction()
        self._apply_style(False)

class DestinationRow(QFrame):
    left_clicked, right_clicked, handle_double_clicked = pyqtSignal(str, str), pyqtSignal(str), pyqtSignal(str)
    middle_clicked, item_dropped = pyqtSignal(object), pyqtSignal(str, list)

    def __init__(self, path, depth, hotkey, color, suffix, parent=None):
        super().__init__(parent)
        self.path, self.depth, self.hotkey, self.suffix = path, depth, hotkey, suffix
        self.setFixedHeight(34)

        self.layout = QHBoxLayout(self)
        self.layout.setContentsMargins(depth * 20, 0, 0, 0)
        self.layout.setSpacing(0)

        self.grab = QLabel("≡")
        self.grab.setFixedSize(24, 34)
        self.grab.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.grab.setCursor(QCursor(Qt.CursorShape.SizeAllCursor))
        self.grab.installEventFilter(self)

        self.btn = DestinationButton(path, (color,)*4, "Consolas", "15px")
        self.btn.item_dropped.connect(self.item_dropped.emit)
        self.btn.installEventFilter(self)
        self.btn.mousePressEvent = self._handle_mouse_press

        self.layout.addWidget(self.grab)
        self.layout.addWidget(self.btn)
        self.set_color(color)
        self.update_text()

    def set_color(self, hex_color):
        self.default_c, self.darkened_c = hex_color, ColorUtils.darken_color(hex_color)
        hover_c = ColorUtils.get_contrast(self.darkened_c)
        self.grab.setStyleSheet(f"background-color: {self.darkened_c}; color: {hover_c}; border-radius: 4px 0 0 4px;")
        self.btn.set_colors(self.default_c, self.darkened_c, ColorUtils.get_contrast(self.default_c), hover_c)

    def update_text(self):
        self.btn.setText(f"{self.suffix}{f'{self.hotkey}: ' if self.hotkey else ''}{os.path.basename(self.path)}")

    def eventFilter(self, obj, event):
        if obj == self.btn and event.type() == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.RightButton and not (event.modifiers() & Qt.KeyboardModifier.ControlModifier):
            self.right_clicked.emit(self.path); return True
        if obj == self.grab and event.type() == QEvent.Type.MouseButtonDblClick and event.button() == Qt.MouseButton.RightButton:
            self.handle_double_clicked.emit(self.path); return True
        return super().eventFilter(obj, event)

    def _handle_mouse_press(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.left_clicked.emit(self.path, self.default_c)
        elif event.button() == Qt.MouseButton.MiddleButton or (event.button() == Qt.MouseButton.RightButton and event.modifiers() & Qt.KeyboardModifier.ControlModifier):
            self.middle_clicked.emit(self)
        QPushButton.mousePressEvent(self.btn, event)

    def mouseMoveEvent(self, event):
        if event.buttons() == Qt.MouseButton.LeftButton and self.grab.underMouse():
            drag, mime = QDrag(self), QMimeData()
            mime.setText(f"INTERNAL_DRAG:{self.path}")
            drag.setMimeData(mime)
            drag.exec(Qt.DropAction.MoveAction)

class DestinationExplorer(QDockWidget):
    hotkeys_changed, destination_closed = pyqtSignal(), pyqtSignal(bool)

    def __init__(self, hotkeys, parent, fm, save):
        super().__init__("Destinations", parent)
        self.setObjectName("DestinationsDock")
        self.fm, self.save, self.hotkeys = fm, save, hotkeys
        self.threadpool = QThreadPool.globalInstance()
        self.threadpool.setMaxThreadCount(2)

        self.root_path = self.reassign_target = None
        self.expanded, self.active_shortcuts = {}, {}
        self.assigned_hotkeys = save.value("assigned_hotkeys", {}, type=dict)
        self.color_cache = save.value("color_cache", {}, type=dict)
        self.saved_order = [str(p) for p in save.value("destination_order", [], type=list)]

        self._setup_ui()
        self._deferred_icons()

    def _setup_ui(self):
        self.setStyleSheet("QDockWidget { background: #1e1e1e; } QDockWidget::title { background: rgba(0,0,0,0.15); }")
        container = QWidget()
        container.setStyleSheet(
            "QWidget { background-color: #1e1e1e; }"
            "QScrollArea, QScrollArea > QWidget, QWidget#ScrollContent { background: transparent; border: none; }"
            "QPushButton.ToolbarBtn { background: transparent; color: white; border-radius: 0px; padding: 0px; font-weight: bold; }"
            "QPushButton.ToolbarBtn:hover { background: rgba(255, 255, 255, 0.1); }"
        )

        self.main_layout = QVBoxLayout(container)
        self.main_layout.setContentsMargins(0, 0, 0, 0)

        self.toolbar_layout = QHBoxLayout()
        self.tools = {
            "btn_set_root": (self.choose_root, "Select Root"),
            "btn_reload": (self.clear_all, "Refresh"),
            "btn_expand": (self.collapse_all, "Toggle Expand"),
            "btn_recolor": (self.recolor_all, "Auto-color"),
            "btn_new": (self.create_folder, "New Folder")
        }
        for name, (cb, hint) in self.tools.items():
            btn = QPushButton(toolTip=hint, cursor=QCursor(Qt.CursorShape.PointingHandCursor))
            btn.setProperty("class", "ToolbarBtn")
            btn.clicked.connect(cb)
            setattr(self, name, btn)
            self.toolbar_layout.addWidget(btn)

        self.main_layout.addLayout(self.toolbar_layout)

        self.scroll_area = QScrollArea(widgetResizable=True, acceptDrops=True)
        self.scroll_area.dragEnterEvent = self._drag_enter_event
        self.scroll_area.dropEvent = self._drop_event

        self.scroll_content = QWidget(objectName="ScrollContent")
        self.scroll_layout = QVBoxLayout(self.scroll_content)
        self.scroll_layout.setContentsMargins(0, 0, 0, 0)
        self.scroll_layout.setSpacing(2)
        self.scroll_layout.addStretch()

        self.scroll_area.setWidget(self.scroll_content)
        self.main_layout.addWidget(self.scroll_area)
        self.setWidget(container)

    def _deferred_icons(self):
        for btn_name, icon in zip(self.tools.keys(), [Icons.EXPLORER, Icons.REFRESH, Icons.EXPAND, Icons.COLOR_PICKER, Icons.PLUS]):
            getattr(self, btn_name).setIcon(QIcon(icon))

    def choose_root(self):
        if folder := QFileDialog.getExistingDirectory(self, "Select Root", self.save.value("last_dest_path", self.root_path or "", type=str)):
            self.save.setValue("last_dest_path", folder)
            self.set_view(folder)

    def set_view(self, path):
        if self.root_path != (target := os.path.normpath(path)):
            self.root_path = target
            self.clear_all()
            if self.root_path and os.path.exists(self.root_path): self.populate_buttons(self.root_path, 0)

    def clear_all(self):
        while self.scroll_layout.count() > 1:
            if w := self.scroll_layout.takeAt(0).widget(): w.deleteLater()
        self.expanded.clear(); self.active_shortcuts.clear()

    def collapse_all(self):
        for x in list(self.expanded): self.collapse_folder(x)
        self.expanded.clear()

    def populate_buttons(self, path, depth):
        if not path or not os.path.exists(path): return
        try: folders = [f for f in os.listdir(path) if os.path.isdir(os.path.join(path, f))]
        except: return

        order = {p: i for i, p in enumerate(self.saved_order)}
        folders.sort(key=lambda f: order.get(os.path.join(path, f), float('inf')))

        for i, folder in enumerate(folders):
            full_path = os.path.join(path, folder)
            hk = self.assigned_hotkeys.get(full_path, None if depth > 0 or len(self.hotkeys) <= i else self.hotkeys[i].upper())
            self.assigned_hotkeys[full_path] = hk
            self.add_folder_button(full_path, depth, hotkey=hk)

        if depth == 0: self.save.setValue("assigned_hotkeys", self.assigned_hotkeys)

    def has_subdirectories(self, path):
        try:
            with os.scandir(path) as it: return any(e.is_dir() for e in it)
        except: return False

    def add_folder_button(self, path, depth, idx=-1, hotkey=None):
        if depth > 0 and not self.expanded.get(os.path.dirname(path), False): return

        has_sub = self.has_subdirectories(path)
        color = self.color_cache.setdefault(path, ColorUtils.random_color())

        row = DestinationRow(path, depth, hotkey, color, "▶ " if has_sub else "")
        row.left_clicked.connect(self.fm.move_active_item)
        row.right_clicked.connect(lambda p: self.collapse_folder(p) if self.expanded.get(os.path.normpath(p)) else self.expand_folder(p))
        row.middle_clicked.connect(self.start_reassign)
        row.handle_double_clicked.connect(lambda p: QDesktopServices.openUrl(QUrl.fromLocalFile(p)) if os.path.exists(p) else None)
        row.item_dropped.connect(self.fm.move_items)

        self.scroll_layout.insertWidget(self.scroll_layout.count() - 1 if idx == -1 else idx, row)
        if hotkey: self.active_shortcuts[hotkey.upper()] = path

    def expand_folder(self, path):
        if not (row := self._find_row(path := os.path.normpath(path))[0]): return
        self.expanded[path] = True

        if subs := [f for f in os.listdir(path) if os.path.isdir(os.path.join(path, f))]:
            for i, sub in enumerate(subs):
                full = os.path.join(path, sub)
                self.add_folder_button(full, row.depth + 1, self._find_row(path)[1] + i + 1, self.assigned_hotkeys.get(full))
            row.suffix = "▼ "; row.update_text()

    def collapse_folder(self, path):
        if not (row := self._find_row(path := os.path.normpath(path))[0]): return
        self.expanded[path] = False
        idx = self._find_row(path)[1]

        while (idx + 1) < self.scroll_layout.count() - 1:
            if (w := self.scroll_layout.itemAt(idx + 1).widget()) and isinstance(w, DestinationRow) and w.depth > row.depth:
                self.scroll_layout.takeAt(idx + 1).widget().deleteLater()
            else: break

        row.suffix = "▶ " if self.has_subdirectories(path) else ""
        row.update_text()

    def create_folder(self):
        if self.root_path and (name := QInputDialog.getText(self, "New Folder", "Name:")[0]):
            try:
                os.makedirs(new_path := os.path.join(self.root_path, name), exist_ok=False)
                self.add_folder_button(new_path, 0)
            except Exception as e: print(f"Creation failed: {e}")

    def handle_key_press(self, event):
        key, key_str = event.key(), QKeySequence(event.keyCombination()).toString()
        if self.reassign_target:
            if key in (Qt.Key.Key_Shift, Qt.Key.Key_Control, Qt.Key.Key_Alt, Qt.Key.Key_Meta) or not key_str: return True
            if key == Qt.Key.Key_Escape:
                self.reassign_target.update_text()
            else:
                for p, hk in list(self.assigned_hotkeys.items()):
                    if hk == key_str:
                        self.assigned_hotkeys[p] = None
                        if r := self._find_row(p)[0]: r.hotkey = None; r.update_text()
                        self.active_shortcuts.pop(hk, None)

                self.active_shortcuts.pop(self.reassign_target.hotkey, None)
                self.reassign_target.hotkey = self.assigned_hotkeys[self.reassign_target.path] = key_str
                self.active_shortcuts[key_str] = self.reassign_target.path
                self.reassign_target.update_text()

                self.save.setValue("assigned_hotkeys", self.assigned_hotkeys)
                self.hotkeys_changed.emit()
            self.reassign_target = None; self.releaseKeyboard()
            return True

        if key_str in self.active_shortcuts:
            self.fm.move_active_item(self.active_shortcuts[key_str]); return True
        if key == Qt.Key.Key_Escape: self.hide(); return True
        return False

    def event(self, event):
        if getattr(self, 'reassign_target', None) and event.type() == QEvent.Type.ShortcutOverride:
            event.accept(); return True
        return super().event(event)

    def keyPressEvent(self, event):
        event.accept() if self.handle_key_press(event) else super().keyPressEvent(event)

    def start_reassign(self, row):
        self.reassign_target = row
        row.btn.setText(f"{row.suffix}[Press Key...] {os.path.basename(row.path)}")
        self.grabKeyboard()

    def _drag_enter_event(self, event):
        if event.source() and getattr(event.source(), 'ORIGIN', None) == "GALLERY":
            return event.ignore()
        if event.mimeData().hasText() and event.mimeData().text().startswith("INTERNAL_DRAG:"):
            return event.acceptProposedAction()
        if event.mimeData().hasUrls():
            urls = event.mimeData().urls()
            if len(urls) == 1 and urls[0].isLocalFile():
                if os.path.isdir(os.path.normpath(urls[0].toLocalFile())):
                    return event.acceptProposedAction()
        event.ignore()

    def _drop_event(self, event):
        if event.source() and getattr(event.source(), 'ORIGIN', None) == "GALLERY":
            return event.ignore()
        if event.mimeData().hasText() and event.mimeData().text().startswith("INTERNAL_DRAG:"):
            pos = event.position().toPoint() if hasattr(event, 'position') else event.pos()
            self._reorder_rows(event.mimeData().text().replace("INTERNAL_DRAG:", ""), self.scroll_area.widget().mapFrom(self.scroll_area, pos).y())
            self.saved_order = self.get_folder_order()
            self.save.setValue("destination_order", self.saved_order)
            event.acceptProposedAction()
            return
        if event.mimeData().hasUrls():
            urls = event.mimeData().urls()
            if len(urls) == 1 and urls[0].isLocalFile():
                local_path = os.path.normpath(urls[0].toLocalFile())
                if os.path.isdir(local_path):
                    self.set_view(local_path)
                    event.acceptProposedAction()
                    return
        event.ignore()

    def get_folder_order(self):
        return [w.path for i in range(self.scroll_layout.count() - 1) if isinstance(w := self.scroll_layout.itemAt(i).widget(), DestinationRow)]

    def _reorder_rows(self, source_path, drop_y):
        if not (src_row := self._find_row(source_path)[0]): return
        src_idx = self._find_row(source_path)[1]

        block = [src_row]
        while (src_idx + 1) < self.scroll_layout.count() - 1:
            if (w := self.scroll_layout.itemAt(src_idx + 1).widget()) and isinstance(w, DestinationRow) and w.depth > src_row.depth:
                block.append(self.scroll_layout.takeAt(src_idx + 1).widget())
            else: break
        self.scroll_layout.takeAt(src_idx)

        min_idx, max_idx = 0, self.scroll_layout.count() - 1
        if src_row.depth > 0:
            parent_path = os.path.dirname(src_row.path)
            for j in range(max_idx):
                if isinstance(w := self.scroll_layout.itemAt(j).widget(), DestinationRow):
                    if w.path == parent_path: min_idx = j + 1
                    elif min_idx > 0 and w.depth < src_row.depth: max_idx = j; break

        target_idx = next((j for j in range(max_idx) if isinstance(w := self.scroll_layout.itemAt(j).widget(), DestinationRow) and drop_y < w.geometry().center().y()), max_idx)
        target_idx = max(min_idx, min(target_idx, max_idx))

        while target_idx < max_idx:
            if (w := self.scroll_layout.itemAt(target_idx).widget()) and isinstance(w, DestinationRow) and w.depth > src_row.depth: target_idx += 1
            else: break

        for idx, widget in enumerate(block): self.scroll_layout.insertWidget(target_idx + idx, widget)

    def recolor_all(self):
        for i in range(self.scroll_layout.count() - 1):
            if isinstance(w := self.scroll_layout.itemAt(i).widget(), DestinationRow):
                worker = ColorWorker(w.path)
                worker.signals.finished.connect(lambda p, c: (self.color_cache.update({p: c}), (row := self._find_row(p)[0]) and row.set_color(c)))
                self.threadpool.start(worker)

    def _find_row(self, path):
        for i in range(self.scroll_layout.count() - 1):
            if isinstance(w := self.scroll_layout.itemAt(i).widget(), DestinationRow) and w.path == path: return w, i
        return None, -1

    def closeEvent(self, event=None):
        self.destination_closed.emit(True)
        super().closeEvent(event)
