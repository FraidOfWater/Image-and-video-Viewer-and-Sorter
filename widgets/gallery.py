import os, math, collections, threading
from PyQt6.QtCore import Qt, QTimer, pyqtSignal, pyqtSlot, QRect, QSize, QPoint, QThreadPool, QMimeData, QUrl
from PyQt6.QtWidgets import QApplication, QMainWindow, QWidget, QDockWidget, QMenu, QDialog, QColorDialog, QDoubleSpinBox, QFormLayout, QPushButton, QScrollBar, QBoxLayout, QScrollArea, QVBoxLayout
from PyQt6.QtGui import QPixmap, QPainter, QFontMetrics, QColor, QPen, QDrag, QCursor, QFont, QShortcut, QKeySequence, QMovie, QRegion
from worker import ThumbnailSignals, ThumbnailWorker, AnimationFrameWorker, AnimationSignals
import CONFIGURATION

class ThemeEditor(QDialog):
    def __init__(self, target_widget: QWidget, parent=None):
        super().__init__(parent)
        self.target = target_widget
        self.setWindowTitle("Live Theme Editor")
        self.resize(350, 500)

        # Set up a scroll area in case you add lots of colors
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        content_widget = QWidget()
        self.layout = QFormLayout(content_widget)

        # Populate the layout with controls based on the THEME dictionary
        for key, value in self.target.THEME.items():
            if isinstance(value, QColor):
                btn = QPushButton()
                self._update_button_color(btn, value)

                btn.clicked.connect(lambda checked=False, key=key, btn=btn: self.open_color_picker(key, btn))

                self.layout.addRow(key, btn)

            elif isinstance(value, float):
                spinbox = QDoubleSpinBox()
                spinbox.setRange(0.0, 1.0)
                spinbox.setSingleStep(0.1)
                spinbox.setValue(value)

                spinbox.valueChanged.connect(lambda value, key=key: self.update_float(key, value))

                self.layout.addRow(key, spinbox)


        scroll.setWidget(content_widget)
        
        # Main dialog layout
        main_layout = QVBoxLayout(self)
        main_layout.addWidget(scroll)

    def open_color_picker(self, key, button):
        # Save the original color in case the user clicks "Cancel"
        original_color = self.target.THEME[key]
        
        # Create a dialog instance instead of using the static method
        dialog = QColorDialog(original_color, self)
        dialog.setWindowTitle(f"Select Color for {key}")
        dialog.setOption(QColorDialog.ColorDialogOption.ShowAlphaChannel)

        # Function to handle live updates as you drag the picker around
        def on_color_changed(new_color):
            if new_color.isValid():
                self.target.THEME[key] = new_color
                self._update_button_color(button, new_color)
                self.target.update() # TRIGGER THE LIVE REDRAW

        # Function to revert if the user hits "Cancel"
        def on_rejected():
            self.target.THEME[key] = original_color
            self._update_button_color(button, original_color)
            self.target.update()

        # Connect the signals
        dialog.currentColorChanged.connect(on_color_changed)
        dialog.rejected.connect(on_rejected)

        # Open the dialog
        dialog.exec()

    def update_float(self, key, new_value):
        self.target.THEME[key] = new_value
        self.target.update() # TRIGGER THE REDRAW

    def _update_button_color(self, button, color):
        # Format color to #AARRGGBB for the stylesheet so transparency shows accurately
        hex_color = color.name(QColor.NameFormat.HexArgb)
        # Using a checkerboard background image for the button would be fancy, 
        # but a simple stylesheet works perfectly to show the color!
        button.setStyleSheet(f"""
            QPushButton {{
                background-color: {hex_color};
                border: 1px solid #aaa;
                border-radius: 4px;
                min-height: 24px;
            }}
        """)

class SnappingDockWidget(QDockWidget):
    def __init__(self, title, parent=None):
        super().__init__(title, parent)
        self.resize_timer = QTimer(self, singleShot=True, interval=10)
        self.resize_timer.timeout.connect(self.snap_to_grid)
        self._force_capacity = None
        self.setStyleSheet("""
            QDockWidget {
                color: #FFFFFF; /* Title text color */
                titlebar-close-icon: url();
                titlebar-normal-icon: url();
            }
            QDockWidget::title {
                background: transparent;
                padding-left: 8px;
                padding-top: 4px;
            }
        """)
        self.setFeatures(
        QDockWidget.DockWidgetFeature.DockWidgetMovable | 
        QDockWidget.DockWidgetFeature.DockWidgetFloatable | QDockWidget.DockWidgetFeature.DockWidgetClosable
        )
        

    def setWidget(self, widget):
        super().setWidget(widget)
        if hasattr(widget, 'canvas'):
            widget.canvas.size_changed.connect(self.snap_from_zoom)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if QApplication.mouseButtons() != Qt.MouseButton.NoButton:
            self.resize_timer.start()
        else:
            self.snap_to_grid()
            
    def snap_from_zoom(self, state):
        if isinstance(state, tuple):was_single, _ = state
        else: was_single = state
        if was_single: self._force_capacity = 1
        self.snap_to_grid()

    def snap_to_grid(self):
        if getattr(self, "_snapping", False):
            return
        if QApplication.mouseButtons() != Qt.MouseButton.NoButton:
            self.resize_timer.start()
            return

        main_window, gallery = self.window(), self.widget()
        if not isinstance(main_window, QMainWindow) or not hasattr(gallery, "canvas"):
            return

        canvas = gallery.canvas
        is_horiz = canvas.orientation == Qt.Orientation.Horizontal
        if (is_horiz and self.height() <= 16) or (not is_horiz and self.width() <= 16):
            return

        self._snapping = True
        try:
            if is_horiz:
                cell_size, current_size = canvas.cell_height, canvas.height()
                margin = canvas.MARGIN_TOP + canvas.MARGIN_BOTTOM - canvas.SPACING_Y
                target = self._force_capacity if self._force_capacity is not None else max(1, round((current_size - margin) / cell_size))
                ideal = (target * cell_size) + margin
                diff = ideal - current_size
                if diff != 0:
                    if self.isFloating() or main_window.dockWidgetArea(self) == Qt.DockWidgetArea.NoDockWidgetArea:
                        self.resize(self.width(), self.height() + diff)
                    else:
                        main_window.resizeDocks([self], [self.height() + diff], Qt.Orientation.Vertical)
            else:
                cell_size, current_size = canvas.cell_width, canvas.width()
                margin = canvas.MARGIN_LEFT + canvas.MARGIN_RIGHT - canvas.SPACING_X
                target = self._force_capacity if self._force_capacity is not None else max(1, round((current_size - margin) / cell_size))
                ideal = (target * cell_size) + margin
                diff = ideal - current_size
                if diff != 0:
                    if self.isFloating() or main_window.dockWidgetArea(self) == Qt.DockWidgetArea.NoDockWidgetArea:
                        self.resize(self.width() + diff, self.height())
                    else:
                        main_window.resizeDocks([self], [self.width() + diff], Qt.Orientation.Horizontal)
        finally:
            self._force_capacity = None
            self._snapping = False

class CustomScrollBar(QScrollBar):
    def __init__(self, orientation=Qt.Orientation.Horizontal, parent=None):
        super().__init__(orientation, parent)
        self.setStyleSheet("""
            QScrollBar:horizontal { border: none; background-color: transparent; height: 12px; margin: 0px; }
            QScrollBar::handle:horizontal { background-color: rgba(0, 0, 0, 0.8); min-width: 20px; border: none; }
            QScrollBar::handle:horizontal:hover { background-color: rgba(75, 75, 75, 0.6); }
            QScrollBar::handle:horizontal:pressed { background-color: rgba(97, 97, 97, 0.8); }
            QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0px; height: 0px; }
            QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: none; }
            QScrollBar:vertical { border: none; background-color: transparent; width: 12px; margin: 0px; }
            QScrollBar::handle:vertical { background-color: rgba(0, 0, 0, 0.8); min-height: 20px; border: none; }
            QScrollBar::handle:vertical:hover { background-color: rgba(75, 75, 75, 0.6); }
            QScrollBar::handle:vertical:pressed { background-color: rgba(97, 97, 97, 0.8); }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { width: 0px; height: 0px; }
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: none; }
        """)
    def wheelEvent(self, event):
        delta = event.angleDelta().y() or event.angleDelta().x()
        if delta != 0:
            offset = -int((1 if delta > 0 else -1) * 12)
            self.setValue(max(0, min(self.maximum(), self.value() + offset)))
            event.accept()
        else:
            super().wheelEvent(event)

class ResponsiveGalleryWindow(QWidget):
    def __init__(self, file_manager, parent=None):
        super().__init__(parent)
        self.scrollbar = QScrollBar(Qt.Orientation.Horizontal)
        self.scrollbar.setFixedHeight(8)
        self.canvas = GalleryCanvas(file_manager, self.scrollbar)
        self.canvas.size_changed.connect(self.update_constraints)
        # Apply to a specific scrollbar

        self.setStyleSheet("""
            QScrollBar:horizontal {
                height: 8px;
                background: rgba(255, 255, 255, 0.08);
                border-radius: 4px;
                margin: 0px 1px;
            }
            QScrollBar::handle:horizontal {
                background-color: rgba(100, 100, 100, 0.9);
                min-width: 30px;
                border: none;
                border-radius: 4px;
                margin: 0px;
            }
            QScrollBar::handle:horizontal:hover {
                background: rgba(255, 255, 255, 0.6);
            }
            QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0px; }
            QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: none; }
            
            QScrollBar:vertical {
                width: 8px;
                background: rgba(255, 255, 255, 0.08);
                border-radius: 4px;
                margin: 1px 0px;
            }
            QScrollBar::handle:vertical {
                background: rgba(255, 255, 255, 0.6);
                min-height: 30px;
                border: none;
                border-radius: 4px;
                margin: 0px;
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: none; }
        """)

        self.layout = QBoxLayout(QBoxLayout.Direction.TopToBottom, self)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.layout.setSpacing(0)
        self.layout.addWidget(self.canvas)
        self.layout.addWidget(self.scrollbar)
        self.update_constraints()

    def update_constraints(self, state=None):
        min_h = self.canvas.MARGIN_TOP + (self.canvas.cell_height - self.canvas.SPACING_Y) + self.canvas.MARGIN_BOTTOM
        min_w = self.canvas.MARGIN_LEFT + (self.canvas.cell_width - self.canvas.SPACING_X) + self.canvas.MARGIN_RIGHT
        if self.canvas.orientation == Qt.Orientation.Horizontal:
            self.setMinimumHeight(min_h + self.scrollbar.sizeHint().height())
            self.setMinimumWidth(0)
        else:
            self.setMinimumWidth(min_w + self.scrollbar.sizeHint().width())
            self.setMinimumHeight(0)

    def set_orientation(self, orientation: Qt.Orientation, area: Qt.DockWidgetArea):
        self.scrollbar.setOrientation(orientation)
        if orientation == Qt.Orientation.Horizontal:
            self.scrollbar.setMinimumHeight(0)
            self.scrollbar.setMaximumHeight(16777215)
            self.scrollbar.setMinimumWidth(0)
            self.scrollbar.setMaximumWidth(16777215)
            self.scrollbar.setFixedHeight(9)
        else:
            self.scrollbar.setMinimumWidth(0)
            self.scrollbar.setMaximumWidth(16777215)
            self.scrollbar.setMinimumHeight(0)
            self.scrollbar.setMaximumHeight(16777215)
            self.scrollbar.setFixedWidth(9)
        self.canvas.set_orientation(orientation)
        match area:
            case Qt.DockWidgetArea.TopDockWidgetArea: direction = QBoxLayout.Direction.BottomToTop
            case Qt.DockWidgetArea.BottomDockWidgetArea: direction = QBoxLayout.Direction.TopToBottom
            case Qt.DockWidgetArea.LeftDockWidgetArea: direction = QBoxLayout.Direction.RightToLeft
            case Qt.DockWidgetArea.RightDockWidgetArea: direction = QBoxLayout.Direction.LeftToRight
            case _: direction = QBoxLayout.Direction.TopToBottom if orientation == Qt.Orientation.Horizontal else QBoxLayout.Direction.LeftToRight

        self.layout.setDirection(direction)
        self.update_constraints()

class GalleryCanvas(QWidget):
    size_changed = pyqtSignal(bool, int)
    ORIGIN = "GALLERY"
    BUFFER_COUNT, MAX_CACHE_SIZE = 2, 500

    # In GalleryCanvas:
    THUMB_SIZE_CORRECTION = 22

    CARD_PAD_X = 14          # left & right overhang past thumb_box (128 + 28 = 156)
    CARD_PAD_TOP = 2         # top overhang above thumb_box (set to 8 for 156x156 card)
    CARD_PAD_BOTTOM = 0      # extra overhang below (thumb + label_area)

    LABEL_HEIGHT = 17        # vertical space reserved below thumbnail for filename
    LABEL_OFFSET_Y = -1      # fine vertical nudge relative to thumb_box.bottom()
    LABEL_OVERHANG_X = 10     # how far past thumb_box left/right the label can extend

    CELL_GAP_X = 3           # horizontal gap between adjacent cards
    CELL_GAP_Y = 2           # vertical gap between adjacent cards

    EDGE_MARGIN_X = 5        # extra outer canvas padding left/right of cards
    EDGE_MARGIN_TOP = 0      # extra outer canvas padding above top card
    EDGE_MARGIN_BOTTOM = 3   # extra outer canvas padding below bottom card

    ROUNDING = 10

    def _maybe_start_animation_for_path(self, file_path: str, priority: int = 1000):
        raw_anim = self.fm.parent.settings.value("animate_gifs", True)
        animate_enabled = (
            raw_anim
            if isinstance(raw_anim, bool)
            else str(raw_anim).lower() in ("1", "true", "yes")
        )
        if not animate_enabled:
            return
        if not self._is_animated_candidate(file_path):
            return
        if not self._is_anim_path_needed(file_path):
            return

        entry = self.anim_cache.get(file_path)
        if entry and entry["complete"]:
            return
        if file_path in self.anim_pending:
            return

        visible_set = self._visible_path_set()
        visible_set.add(file_path)
        self._evict_anim_cache_if_needed(visible_set)

        norm_path = self._norm_anim_path(file_path)
        cancel_event = threading.Event()
        self.anim_cancel_events[norm_path] = cancel_event

        self.anim_pending.add(file_path)
        target_qsize = QSize(
            self.item_width + self.THUMB_SIZE_CORRECTION,
            self.item_height,
        )
        worker = AnimationFrameWorker(
            file_path=file_path,
            target_size=target_qsize,
            signals=self.anim_signals,
            is_valid_func=self._is_anim_path_needed,
            generation=self.generation,
            max_frames=CONFIGURATION.Paths.ANIM_FRAME_CAP,
            target_fps=CONFIGURATION.Paths.ANIM_TARGET_FPS,
            cancel_event=cancel_event,
        )
        self.anim_thread_pool.start(worker, priority=priority)

    def sync_visible_animations(self, visible_paths):
        raw_anim = self.fm.parent.settings.value("animate_gifs", True)
        animate_enabled = (
            raw_anim
            if isinstance(raw_anim, bool)
            else str(raw_anim).lower() in ("1", "true", "yes")
        )
        if not animate_enabled:
            self._reset_animation_state(clear_pool=True)
            return

        target_paths = [
            p for p in visible_paths[:CONFIGURATION.Paths.MAX_ANIMATED_THUMBS]
            if self._is_animated_candidate(p)
        ]
        target_set = set(target_paths)

        for p in target_paths:
            if p in self.anim_cache:
                self.anim_cache.move_to_end(p)

        self._evict_anim_cache_if_needed(target_set)

        center_idx = self.get_center_index()
        for path in target_paths:
            if path not in self.cache:
                continue  # wait for ThumbnailWorker to finish this item first
            idx = self.fm.path_to_index.get(path, -1)
            priority = 1000 - abs(idx - center_idx) if idx != -1 else 0
            self._maybe_start_animation_for_path(path, priority=priority)
            
    def update_visible_animations(self):
        first_idx, last_idx = self.get_visible_range()
        if first_idx == -1 or last_idx == -1:
            self.sync_visible_animations([])
            return

        center_idx = (first_idx + 1 + last_idx) // 2
        ordered_indices = sorted(
            range(first_idx, last_idx + 1),
            key=lambda idx: abs(idx - center_idx),
        )[:CONFIGURATION.Paths.MAX_ANIMATED_THUMBS]
        visible_paths = [self.fm.image_files[idx].path for idx in ordered_indices]
        self.sync_visible_animations(visible_paths)

    def _total_cached_anim_frames(self) -> int:
        return sum(len(entry["frames"]) for entry in self.anim_cache.values())

    def _evict_anim_cache_if_needed(self, protect_paths: set[str], incoming_frames: int = 0):
        while self.anim_cache and (
            len(self.anim_cache) > CONFIGURATION.Paths.MAX_ANIM_CACHE_ITEMS
            or self._total_cached_anim_frames() + incoming_frames > CONFIGURATION.Paths.MAX_ANIM_TOTAL_FRAMES
        ):
            evicted = False
            for path in list(self.anim_cache.keys()):
                if path not in protect_paths:
                    self.anim_cache.pop(path, None)
                    evicted = True
                    break
            if not evicted:
                break

    def _is_anim_path_needed(self, file_path: str) -> bool:
        if (idx := self.fm.path_to_index.get(file_path, -1)) == -1:
            return False
        return max(0, self.visible_start_idx - self.BUFFER_COUNT) <= idx <= self.visible_end_idx + self.BUFFER_COUNT

    @pyqtSlot(str, list, int, bool)
    def on_animation_frames_ready(
        self,
        file_path: str,
        qimage_batches: list,
        generation: int,
        is_complete: bool,
    ):
        if generation != self.generation:
            return

        norm_path = self._norm_anim_path(file_path)
        cancel_event = self.anim_cancel_events.get(norm_path)
        if cancel_event is not None and cancel_event.is_set():
            self.anim_pending.discard(file_path)
            self.anim_pending.discard(norm_path)
            return

        converted = [
            (QPixmap.fromImage(qimg), delay_ms)
            for qimg, delay_ms in (qimage_batches or [])
            if qimg is not None and not qimg.isNull()
        ]

        entry = self.anim_cache.get(file_path)
        if converted:
            if entry is None:
                entry = {
                    "frames": [],
                    "idx": 0,
                    "accum_ms": 0,
                    "complete": False,
                }
                self.anim_cache[file_path] = entry
            entry["frames"].extend(converted)
            self.anim_cache.move_to_end(file_path)

            visible_set = self._visible_path_set()
            visible_set.add(file_path)
            self._evict_anim_cache_if_needed(visible_set)

        if is_complete:
            if entry is not None:
                entry["complete"] = True
            self.anim_pending.discard(file_path)
            self.anim_pending.discard(norm_path)
            self.anim_cancel_events.pop(norm_path, None)

        # Start the global tick timer once at least one multi-frame entry is cached
        if (
            self.isVisible()
            and not self._global_anim_timer.isActive()
            and any(len(e["frames"]) > 1 for e in self.anim_cache.values())
        ):
            import time
            self._last_anim_tick_ms = int(time.monotonic() * 1000)
            self._global_anim_timer.start()

        idx = self.fm.path_to_index.get(file_path, -1)
        if self.visible_start_idx <= idx <= self.visible_end_idx:
            rect = self._card_viewport_rect_for_index(idx)
            if rect.isValid():
                self.update(rect)
            else:
                self.update()

    @pyqtSlot(str)
    def on_animation_cancelled(self, file_path: str):
        norm_path = self._norm_anim_path(file_path)
        self.anim_pending.discard(file_path)
        self.anim_pending.discard(norm_path)
        self.anim_cancel_events.pop(norm_path, None)

    def _reset_animation_state(self, *, clear_pool: bool = True):
        if hasattr(self, "anim_cancel_events"):
            for ev in self.anim_cancel_events.values():
                ev.set()
            self.anim_cancel_events.clear()
        if clear_pool and hasattr(self, "anim_thread_pool"):
            self.anim_thread_pool.clear()
        if hasattr(self, "anim_pending"):
            self.anim_pending.clear()
        if hasattr(self, "anim_cache"):
            self.anim_cache.clear()
        self._last_anim_tick_ms = None
        if hasattr(self, "_global_anim_timer"):
            self._global_anim_timer.stop()

    @pyqtSlot(str)
    def on_item_removed(self, file_path: str):
        norm_path = self._norm_anim_path(file_path)
        ev = self.anim_cancel_events.pop(norm_path, None)
        if ev is not None:
            ev.set()
        self.anim_pending.discard(file_path)
        self.anim_pending.discard(norm_path)
        self.anim_cache.pop(file_path, None)
        self.anim_cache.pop(norm_path, None)
        self.cache.pop(file_path, None)
        self.pending_requests.discard(file_path)
        if file_path in self._pending_movie_paths:
            self._pending_movie_paths = collections.deque(
                p for p in self._pending_movie_paths if p != file_path
            )
        self.update_visible_animations()

    def _visible_path_set(self) -> set[str]:
        start, end = self.get_visible_range()
        if start == -1 or end == -1:
            return set()
        return {self.fm.image_files[i].path for i in range(start, end + 1)}

   
    def _on_global_animation_tick(self):
        if not self.anim_cache:
            self._global_anim_timer.stop()
            self._last_anim_tick_ms = None
            return

        import time
        now_ms = int(time.monotonic() * 1000)
        dt_ms = 33 if self._last_anim_tick_ms is None else max(0, now_ms - self._last_anim_tick_ms)
        self._last_anim_tick_ms = now_ms

        viewport = self.rect().normalized()
        dirty = QRegion()

        for file_path, entry in list(self.anim_cache.items()):
            frames = entry["frames"]
            if len(frames) <= 1:
                continue

            entry["accum_ms"] += dt_ms
            _, delay_ms = frames[entry["idx"]]
            advanced = False
            while entry["accum_ms"] >= delay_ms:
                entry["accum_ms"] -= delay_ms
                entry["idx"] = (entry["idx"] + 1) % len(frames)
                _, delay_ms = frames[entry["idx"]]
                advanced = True

            if advanced:
                idx = self.fm.path_to_index.get(file_path, -1)
                if self.visible_start_idx <= idx <= self.visible_end_idx:
                    rect = self._card_viewport_rect_for_index(idx)
                    if rect.isValid():
                        dirty = dirty.united(rect.intersected(viewport))

        if not dirty.isEmpty():
            self.update(dirty)

    def card_rect_for(self, x_pos: int, y_pos: int) -> QRect:
        base = QRect(x_pos, y_pos, self.item_width, self.item_height + self.LABEL_HEIGHT)
        return base.adjusted(*self.card_rect_adjust)

    @property
    def card_rect_adjust(self) -> tuple[int, int, int, int]:
        return (-self.CARD_PAD_X, -self.CARD_PAD_TOP, self.CARD_PAD_X, self.CARD_PAD_BOTTOM)

    @property
    def HOVER_RANGE(self) -> tuple[int, int, int, int]:
        return self.card_rect_adjust
    
    THEME = {
        # Empty State
        "empty_text": QColor(135, 140, 150),

        # General Card States
        "cut_opacity": 0.25,

        # Selected
        "selected_active_outline": QColor(100, 175, 255, 255),
        "selected_outline": QColor(100, 175, 255, 230),
        "selected_bg": QColor(65, 140, 220, 65),

        # Active
        "active_outline": QColor(90, 190, 170, 230),
        "active_hover_bg": QColor(90, 190, 170, 65),
        "active_bg": QColor(90, 190, 170, 30),

        # Hover
        "hover_outline": QColor(190, 200, 215, 200),
        "hover_bg": QColor(190, 200, 215, 30),

        # Thumbnail Placeholder & Loading
        "thumb_placeholder_outline": QColor(85, 90, 100, 180),
        "thumb_placeholder_bg": QColor(45, 48, 55, 180),
        "thumb_loading_text": QColor(175, 180, 190, 210),

        # Text Labels
        "text_hover": QColor(255, 255, 255, 255),
        "text_default": QColor(225, 228, 235, 230),

        # Drag Selection Box
        "selection_box_outline": QColor(80, 160, 255, 255),
        "selection_box_bg": QColor(80, 160, 255, 65),
    }
    
    def __init__(self, fm, scrollbar: QScrollBar, parent=None):
        super().__init__(parent)
        font = fm.parent.settings.value("gal_font", None, type=str)
        self.update_font_pad(font)

        self.last_pos = None
        self.category_brush_size = 11
        self.interaction_mode = True
        self.animation_smoothing = False
        self.theme_shortcut = QShortcut(QKeySequence("Ctrl+T"), self)
        self.theme_shortcut.activated.connect(self.show_theme_editor)

        
        # Keep a reference so it doesn't get garbage collected
        self.theme_editor = None

        self.font1 = QFont(font, 9) if font else QFont()
        self.fm = fm
        self.visible_start_idx = self.visible_end_idx = -1
        self.is_selecting = False
        self.selection_start_pos = self.selection_current_pos = self.drag_start_pos = None
        self.base_selected_indices = set()
        self.selection_modifiers = Qt.KeyboardModifier.NoModifier

        self.drag_start_index = -1
        self.last_clicked_index = 0
        self.press_is_exact = False
        self.toggle_mode = True
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self.item_width = self.item_height = int(self.fm.parent.settings.value("thumbnail_size", 128))
        self.generation = 0
        self.update_cell_dimensions()

        self.scrollbar = scrollbar
        self.orientation = Qt.Orientation.Horizontal

        self.cache = collections.OrderedDict()
        self.movies = {}          # file_path -> QMovie
        self.movie_pixmaps = {}   # file_path -> scaled QPixmap for current frame

        self.pending_requests = set()
        self.hovered_index = -1

        self.thread_pool = QThreadPool.globalInstance()
        self.thread_pool.setMaxThreadCount(3)
        self.signals = ThumbnailSignals()
        self.signals.loaded.connect(self.on_thumbnail_loaded)
        self.signals.cancelled.connect(self.on_thumbnail_cancelled)

        self.scroll_value = 0
        self.scrollbar.valueChanged.connect(self.on_scroll)
        self.setMouseTracking(True)
        self.setAcceptDrops(True)

        #background-color: rgba(150, 100, 100, 0.3); hover
        #border: 1px solid rgba(150, 100, 100, 0.8);

        #background-color: rgba(150, 100, 100, 0.5); selected
        # border: 1px solid rgba(150, 100, 100, 1);

        self.fm.directory_loaded.connect(self.on_directory_loaded)
        self.fm.files_changed.connect(self.on_files_changed)
        self.fm.item_removed.connect(self.on_item_removed)
        self.fm.selection_changed.connect(self.update)
        self.fm.cut_changed.connect(self.update)
        self.fm.active_changed.connect(self.on_active_changed)
        self.fm.thumbnail_cache = self.cache

        
        self.movies = {}                 # file_path -> QMovie (active)
        self.movie_pixmaps = {}          # file_path -> (scaled QPixmap, orig_size_key)
        self.movie_last_paint_ms = {}    # file_path -> last monotonic ms
        self._movie_pool = collections.deque()
        self._pending_movie_paths = collections.deque()
        self._dirty_movie_rects = []
        self._movie_target_paths = set()

        self._dirty_paint_timer = QTimer(self, singleShot=True, interval=0)
        self._dirty_paint_timer.timeout.connect(self._flush_dirty_movie_rects)

        self.movie_last_frame_num = {}     # file_path -> last consumed frameNumber()
        anim_fps = 30


        self._init_animation_system()
        
    def _fit_size_keep_aspect(self, src_size: QSize) -> QSize:
        if not src_size.isValid() or src_size.width() <= 0 or src_size.height() <= 0:
            return QSize(self.item_width+self.THUMB_SIZE_CORRECTION, self.item_height)
        fitted = src_size.scaled(
            QSize(self.item_width+self.THUMB_SIZE_CORRECTION, self.item_height),
            Qt.AspectRatioMode.KeepAspectRatio,
        )
        return QSize(max(1, fitted.width()), max(1, fitted.height()))

    def _movie_target_size(self, movie: QMovie) -> QSize:
        rect = movie.frameRect()
        if rect.isValid() and rect.width() > 0 and rect.height() > 0:
            return self._fit_size_keep_aspect(rect.size())
        img = movie.currentImage()
        if not img.isNull():
            return self._fit_size_keep_aspect(img.size())
        return QSize(self.item_width, self.item_height)

    def _flush_dirty_movie_rects(self):
        if not self._dirty_movie_rects:
            return
        region = self.rect()
        region = region.normalized()
        # Coalesce into a unioned rect (or QRegion) to avoid N separate paintEvents
        qreg = QRegion()
        for r in self._dirty_movie_rects:
            qreg = qreg.united(r.intersected(region))
        self._dirty_movie_rects.clear()
        if not qreg.isEmpty():
            self.update(qreg)

    def _card_viewport_rect_for_index(self, idx: int) -> QRect:
        capacity = self.cross_capacity
        if capacity <= 0 or idx < 0 or idx >= len(self.fm.image_files):
            return QRect()
        margin_x, margin_y = self.current_margins
        if self.orientation == Qt.Orientation.Horizontal:
            col, row = idx // capacity, idx % capacity
            x_pos = margin_x + (col * self.cell_width) - self.scroll_value
            y_pos = margin_y + (row * self.cell_height)
        else:
            row, col = idx // capacity, idx % capacity
            x_pos = margin_x + (col * self.cell_width)
            y_pos = margin_y + (row * self.cell_height) - self.scroll_value
        return self.card_rect_for(x_pos, y_pos)

    def _acquire_movie(self, file_path: str) -> QMovie | None:
        if self._movie_pool:
            movie = self._movie_pool.popleft()
            movie.setFileName(file_path)
        else:
            movie = QMovie(file_path, parent=self)

        if not movie.isValid():
            movie.deleteLater()
            return None

        # Clear any stale scaledSize from a pooled movie before inspecting dimensions
        movie.setScaledSize(QSize())
        movie.jumpToFrame(0)

        # Skip static single-frame images
        frame_count = movie.frameCount()
        if frame_count == 1:
            self._movie_pool.appendleft(movie)
            return None

        # CacheAll avoids repeated codec re-decodes on loops for reasonable sizes
        rect = movie.frameRect()
        pixel_area = rect.width() * rect.height() if rect.isValid() else 0
        if 0 < pixel_area <= 512 * 512 and (frame_count <= 0 or frame_count <= 120):
            movie.setCacheMode(QMovie.CacheMode.CacheAll)
        else:
            movie.setCacheMode(QMovie.CacheMode.CacheNone)

        target_sz = self._movie_target_size(movie)
        if target_sz.isValid():
            movie.setScaledSize(target_sz)
        return movie

    def _is_animated_candidate(self, file_path: str) -> bool:
        return os.path.splitext(file_path)[1].lower() in CONFIGURATION.Paths.ANIMATED_EXTENSIONS

    def _scale_movie_frame(self, file_path: str, movie: QMovie):
        frame = movie.currentPixmap()
        if frame.isNull():
            return
        scaled = frame.scaled(
            self.item_width,
            self.item_height,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation if self.animation_smoothing else Qt.TransformationMode.FastTransformation,
        )
        self.movie_pixmaps[file_path] = scaled
        if self.visible_start_idx <= self.fm.path_to_index.get(file_path, -1) <= self.visible_end_idx:
            self.update()

    def _stop_movie(self, file_path: str):
        movie = self.movies.pop(file_path, None)
        self.movie_pixmaps.pop(file_path, None)
        if movie is not None:
            movie.stop()
            movie.deleteLater()

    def show_theme_editor(self):
        if self.theme_editor is None:
            self.theme_editor = ThemeEditor(target_widget=self)
        self.theme_editor.show()
        self.theme_editor.raise_() # Bring to front

    def update_font_pad(self, name):
        match name:
            case "Arial": p = 1
            case "Calibri": p = 1
            case "Courier New": p = 2
            case "Times New Roman": p = 1
            case "Comic Sans MS": p = 0
            case "Trebuchet MS": p = 1
            case "Lato": p = 1
            case "Consolas": p = 1
            case "Segoe UI": p = 0
            case _: p = 0
        self.TEXT_PAD_Y = p
        
    def change_font(self, name):
        self.update_font_pad(name)
        self.font1 = QFont(name, 10 if name == "Calibri" else 9) if name != "None" else QFont()
        self.update()
        
    def elide_file_name(self, file_name: str, font_metrics: QFontMetrics, max_width: int) -> str:
        if font_metrics.horizontalAdvance(file_name) <= max_width: return file_name
        stem, ext = os.path.splitext(file_name)
        ext = ext.strip(".")
        ext_w = font_metrics.horizontalAdvance(ext)
        if (avail := max_width - ext_w) > 0:
            return font_metrics.elidedText(stem, Qt.TextElideMode.ElideRight, avail) + ext
        return font_metrics.elidedText(file_name, Qt.TextElideMode.ElideRight, max_width)

    def set_toggle_mode(self, enabled: bool):
        self.toggle_mode = enabled
        self.update()

    @pyqtSlot(int)
    def on_directory_loaded(self, index): # dont clear cache if its a simple sort request. videos we need to, though.
        self.cache = collections.OrderedDict((x, self.cache[x]) for x in self.cache if x in self.fm.path_to_index)
        self.generation += 1; self.pending_requests.clear()
        self.scroll_value = 0; self.scrollbar.setValue(0)
        #self._reset_animation_state(clear_pool=True)
        self.update_visible_animations()
        self.update_scroll_limits(); self.update_viewport_loads()
        self.on_active_changed(index)

    @pyqtSlot()
    def on_files_changed(self):
        self.update_visible_animations()
        self.update_scroll_limits(); self.update_viewport_loads(); self.update()

    def hideEvent(self, event):
        if hasattr(self, "_global_anim_timer"):
            self._global_anim_timer.stop()
        super().hideEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        if hasattr(self, "anim_cache") and self.anim_cache and not self._global_anim_timer.isActive():
            import time
            self._last_anim_tick_ms = int(time.monotonic() * 1000)
            self._global_anim_timer.start()

    def closeEvent(self, event):
        self._reset_animation_state(clear_pool=True)
        if hasattr(self, "anim_thread_pool"):
            self.anim_thread_pool.waitForDone(500)
        super().closeEvent(event)
        
    @pyqtSlot(int)
    def on_active_changed(self, index: int):
        self.update()
        if index == -1 or (capacity := self.cross_capacity) <= 0: return
        
        margin_x, margin_y = self.current_margins
        
        if self.orientation == Qt.Orientation.Horizontal:
            cell_center = margin_x + (index // capacity) * self.cell_width + (self.cell_width // 2)
            target = cell_center - (self.width() // 2)
        else:
            cell_center = margin_y + (index // capacity) * self.cell_height + (self.cell_height // 2)
            target = cell_center - (self.height() // 2)
            
        self.scrollbar.setValue(max(0, min(self.scrollbar.maximum(), target)))

    def get_center_index(self) -> int:
        if not self.fm.image_files: return 0
        
        margin_x, margin_y = self.current_margins
        capacity = self.cross_capacity
        
        if self.orientation == Qt.Orientation.Horizontal:
            center_col = max(0, (self.scroll_value + (self.width() // 2) - margin_x) // self.cell_width)
            return max(0, min(len(self.fm.image_files) - 1, center_col * capacity))
            
        center_row = max(0, (self.scroll_value + (self.height() // 2) - margin_y) // self.cell_height)
        return max(0, min(len(self.fm.image_files) - 1, center_row * capacity))

    def get_visible_range(self) -> tuple[int, int]:
        if not self.fm.image_files or self.width() <= 0 or self.height() <= 0: return -1, -1
        
        margin_x, margin_y = self.current_margins
        capacity = self.cross_capacity
        
        if self.orientation == Qt.Orientation.Horizontal:
            first_line = max(0, (self.scroll_value - margin_x) // self.cell_width)
            last_line = max(0, (self.scroll_value + self.width() - 1 - margin_x) // self.cell_width)
        else:
            first_line = max(0, (self.scroll_value - margin_y) // self.cell_height)
            last_line = max(0, (self.scroll_value + self.height() - 1 - margin_y) // self.cell_height)
            
        first_vis_idx, last_vis_idx = first_line * capacity, min(len(self.fm.image_files) - 1, ((last_line + 1) * capacity) - 1)
        return (first_vis_idx, last_vis_idx) if first_vis_idx <= last_vis_idx else (-1, -1)

    def update_cell_dimensions(self):
        card_w = self.item_width + (2 * self.CARD_PAD_X)
        card_h = self.item_height + self.LABEL_HEIGHT + self.CARD_PAD_TOP + self.CARD_PAD_BOTTOM
        self.cell_width = card_w + self.CELL_GAP_X
        self.cell_height = card_h + self.CELL_GAP_Y

    @property
    def cross_capacity(self) -> int:
        if self.orientation == Qt.Orientation.Horizontal:
            return max(1, (self.height() - self.MARGIN_TOP - self.MARGIN_BOTTOM + self.SPACING_Y) // self.cell_height)
        return max(1, (self.width() - self.MARGIN_LEFT - self.MARGIN_RIGHT + self.SPACING_X) // self.cell_width)

    def snap_scroll_position(self):
        cell_size = self.cell_width if self.orientation == Qt.Orientation.Horizontal else self.cell_height
        if cell_size <= 0: return
        
        current = self.scrollbar.value()
        maximum = self.scrollbar.maximum()
        
        # Prevent snapping if we are already locked exactly at the edge
        if current >= maximum: return
            
        snapped = max(0, min(maximum, round(current / cell_size) * cell_size))
        if snapped != current: self.scrollbar.setValue(snapped)
        self.update_visible_animations()

    def update_scroll_limits(self):
        capacity = self.cross_capacity
        lines = math.ceil(len(self.fm.image_files) / capacity) if capacity > 0 else 0
        
        if self.orientation == Qt.Orientation.Horizontal:
            cell_size = self.cell_width
            total_size = self.MARGIN_LEFT + (lines * cell_size) - self.SPACING_X + self.MARGIN_RIGHT
            viewport_size = self.width()
        else:
            cell_size = self.cell_height
            total_size = self.MARGIN_TOP + (lines * cell_size) - self.SPACING_Y + self.MARGIN_BOTTOM
            viewport_size = self.height()

        self.scrollbar.setSingleStep(cell_size)
        self.scrollbar.setPageStep(viewport_size)
        
        # Calculate maximum based on precise pixel difference to lock exactly at the end
        max_scroll = max(0, total_size - viewport_size)
        self.scrollbar.setMaximum(max_scroll)
        
        self.snap_scroll_position()

    def _cleanup_drag_state(self):
        self.drag_start_pos = None
        self.drag_start_index = -1

    def _reconcile_moved_paths(self, paths: list[str], drop_action: Qt.DropAction):
        def check():
            removed_any = False
            for p in paths:
                if not os.path.exists(p):
                    self.fm.remove_item(p)
                    removed_any = True
            if removed_any:
                self.update_visible_animations()
                self.update_scroll_limits()
                self.update()

        check()
        QTimer.singleShot(250, check)

    # Canvas margins (outer edge to first/last card border)
    MARGIN_LEFT = EDGE_MARGIN_X + CARD_PAD_X
    MARGIN_RIGHT = EDGE_MARGIN_X + CARD_PAD_X
    MARGIN_TOP = EDGE_MARGIN_TOP + CARD_PAD_TOP
    MARGIN_BOTTOM = EDGE_MARGIN_BOTTOM + CARD_PAD_BOTTOM

    # Distance between grid cells (card size + gap)
    SPACING_X = (2 * CARD_PAD_X) + CELL_GAP_X
    SPACING_Y = CARD_PAD_TOP + CARD_PAD_BOTTOM + CELL_GAP_Y

    def _draw_rounded_card(self, painter: QPainter, rect: QRect, radius: int, pen_color: QColor | None, brush_color: QColor | None):
        from PyQt6.QtGui import QPainterPath
        if radius <= 0:
            if brush_color is not None:
                painter.fillRect(rect, brush_color)
            if pen_color is not None:
                painter.save()
                painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
                painter.setPen(QPen(pen_color, 1))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRect(rect.adjusted(0, 0, -1, -1))
                painter.restore()
            return

        r = min(float(radius), rect.width() / 2.0, rect.height() / 2.0)
        # Inset by 0.5px so a 1px stroke lands cleanly on pixel centers
        bounds = rect.toRectF().adjusted(0.5, 0.5, -0.5, -0.5)

        path = QPainterPath()
        path.addRoundedRect(bounds, r, r)

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if brush_color is not None:
            painter.fillPath(path, brush_color)
        if pen_color is not None:
            pen = QPen(pen_color, 1.0)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.strokePath(path, pen)
        painter.restore()

    def paint_text(self, painter, text):
        painter.setPen(self.THEME["empty_text"])
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, text)
        painter.end()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform, False)
        painter.fillRect(event.rect(), Qt.GlobalColor.transparent)
        painter.setFont(self.font1)

        # ---------------------------------------------------------
        # Phase 1: Handle Empty State
        # ---------------------------------------------------------

        if self.fm.sorting_in_progress == True:
            self.paint_text(painter, "Sorting...")
            return
        
        if not self.fm.image_files:
            self.paint_text(painter, "No images found in directory.")
            return

        # ---------------------------------------------------------
        # Phase 2: Calculate Visible Range
        # ---------------------------------------------------------
        font_metrics = QFontMetrics(painter.font())
        capacity = self.cross_capacity
        rect = event.rect()
        margin_x, margin_y = self.current_margins

        if self.orientation == Qt.Orientation.Horizontal:
            first_line = max(0, (rect.left() + self.scroll_value - margin_x) // self.cell_width)
            last_line = max(0, (rect.right() + self.scroll_value - margin_x) // self.cell_width)
        else:
            first_line = max(0, (rect.top() + self.scroll_value - margin_y) // self.cell_height)
            last_line = max(0, (rect.bottom() + self.scroll_value - margin_y) // self.cell_height)

        first_idx = first_line * capacity
        last_idx = min(len(self.fm.image_files) - 1, ((last_line + 1) * capacity) - 1)

        # ---------------------------------------------------------
        # Phase 3: Draw Visible Items
        # ---------------------------------------------------------

        for i in range(first_idx, last_idx + 1):
            
            # Calculate positions
            if self.orientation == Qt.Orientation.Horizontal:
                col, row = i // capacity, i % capacity
                x_pos = margin_x + (col * self.cell_width) - self.scroll_value
                y_pos = margin_y + (row * self.cell_height)
            else:
                row, col = i // capacity, i % capacity
                x_pos = margin_x + (col * self.cell_width)
                y_pos = margin_y + (row * self.cell_height) - self.scroll_value

            # Define geometries and states
            thumb_box = QRect(x_pos, y_pos, self.item_width, self.item_height)
            base_rect = QRect(x_pos, y_pos, self.item_width, self.item_height + self.LABEL_HEIGHT)
            card_rect = self.card_rect_for(x_pos, y_pos)
            if not event.region().intersects(QRegion(card_rect)):
                continue
            
            is_selected = i in self.fm.selected_indices
            is_hovered = (i == self.hovered_index)
            is_cut = i in self.fm.cut_indices
            is_active = (i == self.fm.active_index)

            # Apply Cut Opacity
            if is_cut: 
                painter.setOpacity(self.THEME["cut_opacity"])

            # --- A. Draw Card Background ---
            if is_selected:
                pen_color = self.THEME["selected_active_outline"] if is_active else self.THEME["selected_outline"]
                self._draw_rounded_card(painter, card_rect, self.ROUNDING, pen_color, self.THEME["selected_bg"])
            elif is_active:
                self._draw_rounded_card(painter, card_rect, self.ROUNDING, self.THEME["active_outline"], self.THEME["active_hover_bg"])
            elif is_hovered:
                self._draw_rounded_card(painter, card_rect, self.ROUNDING, self.THEME["hover_outline"], self.THEME["hover_bg"])

            # --- B. Draw Thumbnail ---
            file_path = self.fm.image_files[i].path
            pixmap = None
            anim_entry = self.anim_cache.get(file_path)
            if anim_entry and anim_entry["frames"]:
                pixmap = anim_entry["frames"][anim_entry["idx"] % len(anim_entry["frames"])][0]
            if pixmap is None:
                cached = self.cache.get(file_path)
                if cached is not None:
                    pixmap, _ = cached
            if pixmap is None:
                cached = self.cache.get(file_path)
                if cached is not None:
                    pixmap, _ = cached

            if pixmap is not None:
                px_w = int(pixmap.width() / pixmap.devicePixelRatio())
                px_h = int(pixmap.height() / pixmap.devicePixelRatio())
                painter.drawPixmap(
                    (thumb_box.x() + (self.item_width - px_w) // 2),
                    thumb_box.y() + (self.item_height - px_h) // 2,
                    pixmap,
                )
            else:
                self._draw_rounded_card(
                    painter,
                    thumb_box,
                    self.ROUNDING,
                    self.THEME["thumb_placeholder_outline"],
                    self.THEME["thumb_placeholder_bg"],
                )
                if file_path in self.pending_requests:
                    painter.setPen(self.THEME["thumb_loading_text"])
                    painter.drawText(thumb_box, Qt.AlignmentFlag.AlignCenter, "Loading...")

            if self.fm.image_files[i].category != ".&!":
                font = painter.font()
                original_size = font.pointSize()

                # Category
                font.setPointSize(self.category_brush_size)
                font.setBold(True)
                painter.setFont(font)
                
                cat_r, cat_g, cat_b = self.fm.cat_to_color.get(self.fm.image_files[i].category, (255, 255, 255))
                cat_color = QColor(cat_r, cat_g, cat_b)

                category_rect = QRect(thumb_box.left(), thumb_box.top(), thumb_box.width(), font.pointSize() + 4)
                
                # Semi-transparent background for category (Alpha: 160 out of 255)
                painter.fillRect(category_rect, QColor(0, 0, 0, 160))
                
                painter.setPen(QPen(cat_color))
                painter.drawText(category_rect, Qt.AlignmentFlag.AlignTop, self.fm.image_files[i].category)

                # Confidence
                conf = max(0.0, min(1.0, self.fm.image_files[i].conf))

                # Red -> Orange -> Green
                if conf <= 0.5:
                    t_val = conf / 0.5
                    conf_r = 255
                    conf_g = int(255 * t_val)
                    conf_b = 0
                else:
                    t_val = (conf - 0.5) / 0.5
                    conf_r = int(255 * (1 - t_val))
                    conf_g = 255
                    conf_b = 0

                conf_color = QColor(conf_r, conf_g, conf_b)

                conf_rect = QRect(
                    thumb_box.left(),
                    thumb_box.top() + font.pointSize() + 4,
                    thumb_box.width(),
                    font.pointSize() + 4
                )

                # Semi-transparent background for confidence
                painter.fillRect(conf_rect, QColor(0, 0, 0, 160))

                painter.setPen(QPen(conf_color))
                painter.drawText(
                    conf_rect,
                    Qt.AlignmentFlag.AlignTop,
                    f"{conf:.2f}"
                )

                # Restore font
                font.setPointSize(original_size)
                font.setBold(False)
                painter.setFont(font)
            # Reset Opacity after card/thumbnail
            if is_cut: 
                painter.setOpacity(1.0)

            # --- D. Draw Filename Text ---
            text_rect = QRect(
                x_pos - self.LABEL_OVERHANG_X,
                y_pos + self.item_height + self.LABEL_OFFSET_Y,
                self.item_width + (2 * self.LABEL_OVERHANG_X),
                self.LABEL_HEIGHT,
            )
            
            f = self.fm.image_files[i]
            if f.elidedname is None: f.elidedname = self.elide_file_name(self.fm.image_files[i].name, font_metrics, text_rect.width())
            
            painter.setPen(self.THEME["text_hover"] if is_hovered else self.THEME["text_default"])
            painter.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, f.elidedname)

        # ---------------------------------------------------------
        # Phase 4: Draw Drag Selection Box
        # ---------------------------------------------------------
        if self.is_selecting and self.selection_start_pos and self.selection_current_pos:
            select_rect = QRect(
                self.get_viewport_pos(self.selection_start_pos), 
                self.get_viewport_pos(self.selection_current_pos)
            ).normalized()
            
            painter.setPen(QPen(self.THEME["selection_box_outline"], 1))
            painter.setBrush(self.THEME["selection_box_bg"])
            painter.drawRect(select_rect)

        painter.end()
        
    @property
    def current_margins(self) -> tuple[int, int]:
        if not hasattr(self, 'fm') or getattr(self.fm, 'image_files', None) is None:
            return self.MARGIN_LEFT, self.MARGIN_TOP

        c = self.cross_capacity
        if c != 1:
            return self.MARGIN_LEFT, self.MARGIN_TOP

        n = len(self.fm.image_files)
        if c <= 0:
            return self.MARGIN_LEFT, self.MARGIN_TOP

        if self.orientation == Qt.Orientation.Horizontal:
            rows = min(n, c)
            cols = math.ceil(n / rows) if rows > 0 else 0
            w_grid = cols * self.cell_width - self.SPACING_X
            h_grid = rows * self.cell_height - self.SPACING_Y
        else:
            cols = min(n, c)
            rows = math.ceil(n / cols) if cols > 0 else 0
            w_grid = cols * self.cell_width - self.SPACING_X
            h_grid = rows * self.cell_height - self.SPACING_Y

        # Calculate slack space and divide by 2 for perfect centering
        offset_x = max(0, (self.width() - self.MARGIN_LEFT - self.MARGIN_RIGHT - w_grid) // 2)
        offset_y = max(0, (self.height() - self.MARGIN_TOP - self.MARGIN_BOTTOM - h_grid) // 2)

        return self.MARGIN_LEFT + offset_x, self.MARGIN_TOP + offset_y
    
    @pyqtSlot(str, QPixmap, int, QSize)
    def on_thumbnail_loaded(self, file_path: str, pixmap: QPixmap, generation: int, orig_size: QSize):
        if generation != self.generation:
            return
        self.pending_requests.discard(file_path)
        self.cache[file_path] = (pixmap, orig_size)
        self.cache.move_to_end(file_path)
        while len(self.cache) > self.MAX_CACHE_SIZE:
            self.cache.popitem(last=False)
        self.update()

        idx = self.fm.path_to_index.get(file_path, -1)
        center_idx = self.get_center_index()
        priority = 1000 - abs(idx - center_idx) if idx != -1 else 0
        self._maybe_start_animation_for_path(file_path, priority=priority)

    @pyqtSlot(str)
    def on_thumbnail_cancelled(self, file_path: str):
        self.pending_requests.discard(file_path)

    def set_orientation(self, orientation: Qt.Orientation):
        if self.orientation == orientation: return
        center_idx = self.get_center_index()
        self.orientation = orientation
        self.update_scroll_limits()
        capacity = self.cross_capacity
        cell_size = self.cell_width if orientation == Qt.Orientation.Horizontal else self.cell_height
        self.scrollbar.setValue((center_idx // capacity if capacity > 0 else 0) * cell_size)
        self.snap_scroll_position()
        self.update()

    def is_path_needed(self, file_path: str) -> bool:
        if file_path in self.cache or (idx := self.fm.path_to_index.get(file_path, -1)) == -1: return False
        return max(0, self.visible_start_idx-self.BUFFER_COUNT) <= idx <= self.visible_end_idx+self.BUFFER_COUNT

    def update_viewport_loads(self):
        if not self.fm.image_files:
            self.visible_start_idx = self.visible_end_idx = -1
            return
        self.visible_start_idx, self.visible_end_idx = self.get_visible_range()
        if self.visible_start_idx == -1: return
        self.thread_pool.clear(); self.pending_requests.clear()
        for idx in range(max(0, self.visible_start_idx-self.BUFFER_COUNT), min(self.visible_end_idx + self.BUFFER_COUNT, len(self.fm.image_files))):
            file_path = self.fm.image_files[idx].path
            if file_path not in self.cache:
                self.pending_requests.add(file_path)
                worker = ThumbnailWorker(file_path=file_path, target_size=QSize(self.item_width+self.THUMB_SIZE_CORRECTION, self.item_height), signals=self.signals, is_valid_func=self.is_path_needed, generation=self.generation)
                self.thread_pool.start(worker, priority=2000000 - idx)

    def wheelEvent(self, event):
        modifiers = event.modifiers()
        if not self.is_selecting and (modifiers & Qt.KeyboardModifier.ControlModifier and modifiers & Qt.KeyboardModifier.ShiftModifier):
            delta = event.angleDelta().y()
            if delta > 0: self.resize_thumbnails(amount=16)
            elif delta < 0: self.resize_thumbnails(amount=-16)
        else:
            delta = event.angleDelta().y() or event.angleDelta().x()
            if delta != 0:
                cell_size = self.cell_width if self.orientation == Qt.Orientation.Horizontal else self.cell_height
                steps = round(delta / 120) if abs(delta) >= 120 else (1 if delta > 0 else -1)
                target = max(0, min(self.scrollbar.maximum(), (round(self.scrollbar.value() / cell_size) * cell_size) - (steps * cell_size)))
                self.scrollbar.setValue(target)

    def resize_thumbnails(self, size=None, amount=None):
        old_capacity = self.cross_capacity
        new_size = size if size else max(32, min(512, self.item_width + amount))
        if new_size != self.item_width:
            self._reset_animation_state(clear_pool=True)
            was_single = (self.cross_capacity == 1)
            self.item_width = self.item_height = new_size
            self.update_cell_dimensions()
            self.size_changed.emit(was_single, new_size)
            self.fm.parent.settings.setValue("thumbnail_size", new_size)
            for x in self.fm.image_files:
                x.elidedname = None
            self.generation += 1; self.cache.clear(); self.pending_requests.clear()
            self.update_visible_animations()
            self.update_scroll_limits(); self.update(); self.update_viewport_loads()

    def get_absolute_pos(self, pos: QPoint) -> QPoint:
        return pos + QPoint(self.scroll_value, 0) if self.orientation == Qt.Orientation.Horizontal else pos + QPoint(0, self.scroll_value)

    def get_viewport_pos(self, pos: QPoint) -> QPoint:
        return pos - QPoint(self.scroll_value, 0) if self.orientation == Qt.Orientation.Horizontal else pos - QPoint(0, self.scroll_value)

    def get_item_at_pos(self, pos: QPoint):
        margin_x, margin_y = self.current_margins
        abs_pos = self.get_absolute_pos(pos)
        rel_x = abs_pos.x() - margin_x
        rel_y = abs_pos.y() - margin_y

        capacity = self.cross_capacity
        if capacity <= 0 or not self.fm.image_files:
            return -1, False

        base_col = rel_x // self.cell_width
        base_row = rel_y // self.cell_height

        # Include -1 so left/top card overhangs on row/col 0 still hit
        cols = range(max(-1, base_col - 1), base_col + 2)
        rows = range(max(-1, base_row - 1), base_row + 2)

        for col in cols:
            for row in rows:
                if self.orientation == Qt.Orientation.Horizontal:
                    if row < 0 or row >= capacity or col < 0:
                        continue
                    i = (col * capacity) + row
                else:
                    if col < 0 or col >= capacity or row < 0:
                        continue
                    i = (row * capacity) + col

                if not (0 <= i < len(self.fm.image_files)):
                    continue

                x_pos = margin_x + col * self.cell_width
                y_pos = margin_y + row * self.cell_height
                card_rect = self.card_rect_for(x_pos, y_pos)

                if card_rect.contains(abs_pos):
                    thumb_box = QRect(x_pos, y_pos, self.item_width, self.item_height)
                    file_path = self.fm.image_files[i].path
                    anim_entry = self.anim_cache.get(file_path)
                    pixmap = (
                        anim_entry["frames"][anim_entry["idx"] % len(anim_entry["frames"])][0]
                        if anim_entry and anim_entry["frames"]
                        else None
                    )
                    if pixmap is None and file_path in self.cache:
                        pixmap, _ = self.cache[file_path]

                    if pixmap is not None:
                        px_w = int(pixmap.width() / pixmap.devicePixelRatio())
                        px_h = int(pixmap.height() / pixmap.devicePixelRatio())
                        exact_thumb_rect = QRect(
                            (thumb_box.x() + (self.item_width - px_w) // 2) + 1,
                            thumb_box.y() + (self.item_height - px_h) // 2,
                            px_w,
                            px_h,
                        )
                    else:
                        exact_thumb_rect = thumb_box

                    return i, exact_thumb_rect.contains(abs_pos)

        return -1, False
    
    def on_scroll(self, value):
        self.scroll_value = value
        self.update_hover_index()
                
        self.update_visible_animations()
        
        if self.is_selecting:
            self.selection_current_pos = self.get_absolute_pos(self.mapFromGlobal(QCursor.pos()))
            self._update_selection()
        
        self.update(); self.update_viewport_loads()
        
        
    def leaveEvent(self, event):
        self.hovered_index = -1; self.update()

    def _update_selection(self):
        if not self.selection_start_pos or not self.selection_current_pos: return
        margin_x, margin_y = self.current_margins
        select_rect = QRect(self.selection_start_pos, self.selection_current_pos).normalized()
        current_drag_selection = set()
        capacity = self.cross_capacity
        rel_left, rel_right = max(0, select_rect.left() - margin_x), max(0, select_rect.right() - margin_x)
        rel_top, rel_bottom = max(0, select_rect.top() - margin_y), max(0, select_rect.bottom() - margin_y)
        start_col, end_col = rel_left // self.cell_width, rel_right // self.cell_width
        start_row, end_row = rel_top // self.cell_height, rel_bottom // self.cell_height

        if self.orientation == Qt.Orientation.Horizontal:
            end_col = min(end_col, (len(self.fm.image_files) + capacity - 1) // capacity - 1)
            end_row = min(end_row, capacity - 1)
            for col in range(start_col, end_col + 1):
                for row in range(start_row, end_row + 1):
                    i = (col * capacity) + row
                    if 0 <= i < len(self.fm.image_files):
                        x_pos, y_pos = margin_x + col * self.cell_width, margin_y + row * self.cell_height
                        if select_rect.intersects(self.card_rect_for(x_pos, y_pos)):
                            current_drag_selection.add(i)
        else:
            end_row = min(end_row, (len(self.fm.image_files) + capacity - 1) // capacity - 1)
            end_col = min(end_col, capacity - 1)
            for row in range(start_row, end_row + 1):
                for col in range(start_col, end_col + 1):
                    i = (row * capacity) + col
                    if 0 <= i < len(self.fm.image_files):
                        x_pos, y_pos = margin_x + col * self.cell_width, margin_y + row * self.cell_height
                        if select_rect.intersects(self.card_rect_for(x_pos, y_pos)):
                            current_drag_selection.add(i)
        # if there is base indices, clear them wehn current-drag_selection exists when in file explore rmode¨
        if self.selection_modifiers & Qt.KeyboardModifier.ControlModifier:
            self.fm.set_selection(self.base_selected_indices ^ current_drag_selection)
        elif self.selection_modifiers & Qt.KeyboardModifier.ShiftModifier:
            self.fm.set_selection(self.base_selected_indices | current_drag_selection)
        else:
            if self.interaction_mode:
                drag_to_add = set(current_drag_selection)
                if self.toggle_mode and self.drag_start_index != -1: drag_to_add.discard(self.drag_start_index)
                self.fm.set_selection(self.base_selected_indices | drag_to_add if self.toggle_mode else current_drag_selection)
            else: self.fm.set_selection(current_drag_selection)

    def mousePressEvent(self, event):
        btn, modifiers = event.button(), event.modifiers()
        if btn == Qt.MouseButton.LeftButton: #########
            index, is_over_thumbnail = self.get_item_at_pos(event.position().toPoint())
            self.press_is_exact = is_over_thumbnail
            self.pre_press_selected_indices = set(self.fm.selected_indices)

            if index == -1:
                self.is_selecting = True
                self.selection_start_pos = self.selection_current_pos = self.get_absolute_pos(event.position().toPoint())
                self.selection_modifiers = modifiers
                if not self.toggle_mode and not (modifiers & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)):
                    self.fm.clear_selection()
                self.base_selected_indices = set(self.fm.selected_indices)
            else:
                self.drag_start_pos, self.drag_start_index = event.position().toPoint(), index
                if modifiers & Qt.KeyboardModifier.ControlModifier:
                    self.fm.set_selection(self.fm.selected_indices ^ {index})
                elif modifiers & Qt.KeyboardModifier.ShiftModifier:
                    start, end = min(self.last_clicked_index, index), max(self.last_clicked_index, index)
                    self.fm.set_selection(self.fm.selected_indices | set(range(start, end + 1)))
                else:
                    self.fm.set_selection(self.fm.selected_indices ^ {index} if self.toggle_mode else ({index} if index not in self.fm.selected_indices else self.fm.selected_indices))
                self.base_selected_indices = set(self.fm.selected_indices)
                self.last_clicked_index = index
        elif btn == Qt.MouseButton.RightButton:
            if not (modifiers & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)):
                index, is_over_thumbnail = self.get_item_at_pos(event.position().toPoint())
                if index != -1: # is_over_thumbnail == the thumbnail itself, not the bounding box
                    self.fm.set_active_index(index)
        super().mousePressEvent(event)

    @staticmethod
    def _norm_anim_path(file_path: str) -> str:
        return os.path.normcase(os.path.abspath(file_path))

    def _init_animation_system(self):
        self.anim_thread_pool = QThreadPool(self)
        self.anim_thread_pool.setMaxThreadCount(2)

        self.anim_signals = AnimationSignals()
        self.anim_signals.frames_ready.connect(self.on_animation_frames_ready)
        self.anim_signals.cancelled.connect(self.on_animation_cancelled)

        self.anim_cache = collections.OrderedDict()
        self.anim_pending = set()
        self.anim_cancel_events: dict[str, threading.Event] = {}
        self._last_anim_tick_ms = None

        self._global_anim_timer = QTimer(self, interval=33)
        self._global_anim_timer.timeout.connect(self._on_global_animation_tick)

    def cancel_animations_for_paths(
        self,
        paths,
        *,
        evict_cache: bool = False,
        bump_generation: bool = False,
    ):
        if not paths:
            return

        if bump_generation:
            self.generation += 1

        norm_paths = [self._norm_anim_path(p) for p in paths if p]
        if not norm_paths:
            return

        norm_set = set(norm_paths)

        # Signal any in-flight AnimationFrameWorker threads for these paths to stop
        for norm in norm_set:
            ev = self.anim_cancel_events.pop(norm, None)
            if ev is not None:
                ev.set()
            self.anim_pending.discard(norm)
            self.anim_pending.discard(norm)

        # Also discard raw paths in case anything inserted unnormalized keys
        for raw in paths:
            self.anim_pending.discard(raw)
            self._stop_movie(raw)
            if evict_cache:
                self.anim_cache.pop(raw, None)

        if evict_cache:
            for norm in list(self.anim_cache.keys()):
                if self._norm_anim_path(norm) in norm_set:
                    self.anim_cache.pop(norm, None)

        # Drop any queued (not-yet-started) runnables in the pool
        self.anim_thread_pool.clear()

        if not self.anim_cache:
            self._global_anim_timer.stop()
            self._last_anim_tick_ms = None

        self.update()

    def mouseMoveEvent(self, event):
        pos = event.position().toPoint()
        self.last_pos = pos
        if not self.is_selecting and self.drag_start_index != -1 and self.drag_start_pos is not None:
            if (pos - self.drag_start_pos).manhattanLength() > QApplication.startDragDistance():
                if self.press_is_exact:
                    if self.drag_start_index in self.pre_press_selected_indices:
                        self.fm.set_selection(self.pre_press_selected_indices)

                    file_path = os.path.abspath(self.fm.image_files[self.drag_start_index].path)
                    drag = QDrag(self)
                    mime = QMimeData()
                    mime.setUrls([QUrl.fromLocalFile(file_path)])
                    drag.setMimeData(mime)

                    if file_path in self.cache:
                        drag.setPixmap(
                            self.cache[file_path][0].scaled(
                                64, 64, Qt.AspectRatioMode.KeepAspectRatio
                            )
                        )

                    viewer = getattr(self.fm.parent, "viewer", None)
                    viewer_snap = None
                    if (
                        viewer is not None
                        and getattr(viewer, "current_image_path", "")
                        and os.path.normcase(os.path.abspath(viewer.current_image_path))
                        == os.path.normcase(file_path)
                        and hasattr(viewer, "_freeze_for_drag_out")
                    ):
                        viewer_snap = viewer._freeze_for_drag_out()

                    self.cancel_animations_for_paths([file_path], evict_cache=False, bump_generation=False)
                    if hasattr(self, "anim_thread_pool"):
                        self.anim_thread_pool.waitForDone(250)

                    # Drop queued ThumbnailWorker tasks so they don't race a move
                    self.generation += 1
                    self.thread_pool.clear()
                    self.pending_requests.clear()

                    try:
                        drop_action = drag.exec(Qt.DropAction.MoveAction | Qt.DropAction.CopyAction)
                    finally:
                        self._cleanup_drag_state()
                        if viewer_snap is not None and hasattr(viewer, "_thaw_after_drag_out"):
                            viewer._thaw_after_drag_out(viewer_snap)
                        self.update_viewport_loads()

                    self._reconcile_moved_paths([file_path], drop_action)
                    self.update_visible_animations()
                    return
                else:
                    self._cleanup_drag_state()
                    self.is_selecting = True
                    self.selection_start_pos = self.selection_current_pos = self.get_absolute_pos(pos)
                    self.selection_modifiers = event.modifiers()
                    self.base_selected_indices = self.pre_press_selected_indices
                    return

        if self.is_selecting:
            self.selection_current_pos = self.get_absolute_pos(pos)
            self._update_selection()
            return

        if self.update_hover_index():
            self.update()


    def update_hover_index(self) -> bool:
        if self.last_pos is None:
            return False
        target_index, _ = self.get_item_at_pos(self.last_pos)
        if self.hovered_index != target_index:
            self.hovered_index = target_index
            return True
        return False

    def mouseReleaseEvent(self, event):
        if (event.button() == Qt.MouseButton.LeftButton) or (not self.interaction_mode and event.button() == Qt.MouseButton.RightButton):
            if self.is_selecting:
                self.is_selecting = False
                self._update_selection()
            elif self.drag_start_index != -1 and not self.toggle_mode and not (event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)):
                self.fm.set_selection({self.drag_start_index})
            self.drag_start_pos, self.drag_start_index = None, -1
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        modifiers = event.modifiers()

        # SELECT USING KEYBOARD / RETURN
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.fm.active_index != -1:
            self.fm.set_selection(self.fm.selected_indices ^ {self.fm.active_index})
            event.accept(); return

        # COPY/CUT/SELECT/UNSELECT
        if modifiers == Qt.KeyboardModifier.ControlModifier:
            match event.key():
                case Qt.Key.Key_A: self.fm.select_all() # toggles
                case Qt.Key.Key_C: self.fm.copy_to_clipboard(self.fm.selected_indices, cut=False)
                case Qt.Key.Key_X: self.fm.copy_to_clipboard(self.fm.selected_indices, cut=True)

        # UP, DOWN, LEFT, RIGHT
        if self.fm.image_files:
            current = self.fm.active_index if self.fm.active_index != -1 else 0
            capacity = self.cross_capacity
            new_idx = current
            key = event.key()
            on_corner_positive = self.fm.active_index % capacity == 0
            on_corner_negative = self.fm.active_index % capacity == capacity-1
            if self.orientation == Qt.Orientation.Horizontal:
                match key:
                    case Qt.Key.Key_Up:
                        if not on_corner_positive: new_idx -= 1
                    case Qt.Key.Key_Down: 
                        if not on_corner_negative: new_idx += 1
                    case Qt.Key.Key_Left: new_idx -= capacity
                    case Qt.Key.Key_Right: new_idx += capacity
            else:
                match key:
                    case Qt.Key.Key_Left: new_idx -= 1
                    case Qt.Key.Key_Right: new_idx += 1
                    case Qt.Key.Key_Up: new_idx -= capacity
                    case Qt.Key.Key_Down: new_idx += capacity
                if new_idx < 0: new_idx = current

            main = self.fm.parent
            eol_behaviour = main.settings.value("eol_behaviour", "", type=str)
            does_next_folder = eol_behaviour == "Next Folder"
            does_looping = eol_behaviour == "Loop"

            if does_next_folder and hasattr(main, "explorer_dock") and main.explorer_dock is not None:
                if new_idx < 0: main.explorer_dock.navigate_up()
                elif new_idx > len(self.fm.image_files) - 1: main.explorer_dock.navigate_down()

            if does_looping:
                if new_idx > len(self.fm.image_files) - 1: new_idx = 0
                elif new_idx < 0: new_idx = len(self.fm.image_files) - 1
            else: new_idx = max(0, min(new_idx, len(self.fm.image_files) - 1))

            if new_idx != current:
                self.fm.set_active_index(new_idx)
                if modifiers & Qt.KeyboardModifier.ShiftModifier:
                    start, end = new_idx, new_idx
                    self.fm.set_selection(self.fm.selected_indices | set(range(start, end + 1)))
        super().keyPressEvent(event)

    def contextMenuEvent(self, event):
        if not (event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)): return
        index, _ = self.get_item_at_pos(event.pos())
        if index == -1: return

        menu = QMenu(self)
        is_multiple = index in self.fm.selected_indices
        indexes = self.fm.selected_indices if is_multiple else {index}
        open_act = rename_act = None

        if not is_multiple:
            open_act = menu.addAction("Open in Explorer")
            menu.addSeparator()

        copy_path_act = menu.addAction("Copy Paths" if is_multiple else "Copy Path")
        copy_act = menu.addAction("Copy Selected" if is_multiple else "Copy")
        cut_act = menu.addAction("Cut Selected"if is_multiple else "Cut")
        if not is_multiple: rename_act = menu.addAction("Rename")
        trash_act = menu.addAction("Trash Selected" if is_multiple else "Trash")

        action = menu.exec(event.globalPos())
        if not action: return
        if action == open_act: self.fm.open_in_explorer(indexes)
        elif action == copy_path_act: self.fm.copy_paths_to_clipboard(indexes)
        elif action == copy_act: self.fm.copy_to_clipboard(indexes, cut=False)
        elif action == cut_act: self.fm.copy_to_clipboard(indexes, cut=True)
        elif action == rename_act: self.fm.rename(index)
        elif action == trash_act: self.fm.trash(indexes)

    def dragEnterEvent(self, event): self.window().dragEnterEvent(event)
    def dragMoveEvent(self, event): self.window().dragMoveEvent(event)
    def dropEvent(self, event): self.window().dropEvent(event)
        
    def resizeEvent(self, event):
        super().resizeEvent(event)
        # Check if there's an active item to recenter
        if hasattr(self.fm, 'active_index') and self.fm.active_index != -1:
            max_scroll = self.scrollbar.maximum()
            
            # Calculate where the active item *would* be centered
            margin_x, margin_y = self.current_margins
            capacity = self.cross_capacity
            if capacity > 0:
                if self.orientation == Qt.Orientation.Horizontal:
                    cell_center = margin_x + (self.fm.active_index // capacity) * self.cell_width + (self.cell_width // 2)
                    target = cell_center - (self.width() // 2)
                else:
                    cell_center = margin_y + (self.fm.active_index // capacity) * self.cell_height + (self.cell_height // 2)
                    target = cell_center - (self.height() // 2)
                
                # If the ideal center position exceeds the max scroll limit, 
                # lock it to the maximum edge instead of introducing empty space.
                self.update_scroll_limits()
                self.update_viewport_loads()
                self.on_active_changed(self.fm.active_index)
                self.update_visible_animations()
