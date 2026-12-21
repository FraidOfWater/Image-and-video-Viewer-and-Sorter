from PyQt6.QtCore import Qt, pyqtSignal, QObject, QEvent, QSize, QPoint, QThread
from PyQt6.QtWidgets import QFrame, QLabel, QFileDialog, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QHBoxLayout, QVBoxLayout
import os

class FolderCacheWorker(QObject):
    finished = pyqtSignal(list, dict)

    def __init__(self, include_folder, exclude_folder):
        super().__init__()
        self.include_folder, self.exclude_folder = include_folder, exclude_folder

    def run(self):
        cached_dirs, cached_dirs_dict = [], {}
        exclude_lower = [ex.lower() for ex in self.exclude_folder]

        for root, dirs, _ in os.walk(self.include_folder):
            root_lower = root.lower()
            dirs[:] = [d for d in dirs if not any(ex in os.path.join(root_lower, d.lower()) for ex in exclude_lower)]
            dirs.sort()

            for d in dirs:
                p = os.path.join(root, d)
                rel = os.path.relpath(p, self.include_folder)
                cache_entry = (d, rel, d.lower(), rel.lower().replace("/", "\\"), rel.count(os.sep))
                cached_dirs.append(cache_entry)
                cached_dirs_dict[rel] = cache_entry

        self.finished.emit(cached_dirs, cached_dirs_dict)

class SearchOverlay(QFrame):
    search_closed = pyqtSignal(bool)

    def __init__(self, viewer, fm, save):
        super().__init__(viewer)
        self.setObjectName("SearchOverlay")
        self.fm, self.save = fm, save
        self.search_to_result, self.exclude_folder, self.cached_dirs, self.cached_dirs_dict = {}, set(), [], {}
        self.include_folder = lambda: save.value("search_root_path", "", type=str)
        self.max_visible, self.is_minimized, self.current_minimized_path, self.is_loading = 6, False, "", False
        self._drag_position, self._is_dragging, self._has_been_moved, self._custom_pos = QPoint(), False, False, QPoint()
        self._cache_thread, self._cache_worker = None, None
        self.mem, self.recent_paths, self.query_history = {}, [], {}

        self.setStyleSheet("""
            QFrame#SearchOverlay {
                background-color: rgba(30, 30, 30, 0.95);
                border: 1px solid rgba(255, 255, 255, 0.15);
                border-radius: 8px;
            }
            QLineEdit {
                background-color: transparent;
                color: white;
                font-family: 'Consolas', monospace;
                font-size: 14px;
                border: none;
                padding: 5px;
            }
            QPushButton#RootBtn {
                background-color: rgba(255, 255, 255, 0.1);
                color: #FFF;
                border-radius: 4px;
                padding: 4px 8px;
                font-weight: bold;
            }
            QPushButton#RootBtn:hover {
                background-color: rgba(255, 87, 51, 0.4);
            }
            QListWidget {
                background-color: transparent;
                border: none;
                outline: none;
            }
            QListWidget::item {
                color: #AAA;
                font-family: 'Segoe UI', sans-serif;
                font-size: 13px;
                padding: 6px;
                border-bottom: 1px solid rgba(255, 255, 255, 0.05);
            }
            QListWidget::item:selected {
                background-color: rgba(255, 255, 255, 0.15);
                color: #00ff99;
                font-weight: bold;
                border-radius: 4px;
            }
            QScrollBar:vertical {
                border: none; background: transparent; width: 6px;
            }
            QScrollBar::handle:vertical {
                background: #555; border-radius: 3px;
            }
        """)

        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(10, 10, 10, 10)
        self.layout.setSpacing(5)

        self.top_bar = QHBoxLayout()
        self.top_bar.setContentsMargins(0, 0, 0, 0)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("> Type to search...")
        self.search_input.textChanged.connect(self._on_text_changed)
        self.search_input.installEventFilter(self)

        self.root_btn = QPushButton("📁 Set Root")
        self.root_btn.setObjectName("RootBtn")
        self.root_btn.setToolTip("Click to set the folder to search within")
        self.root_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.root_btn.clicked.connect(self._select_root)

        self.top_bar.addWidget(self.search_input)
        self.top_bar.addWidget(self.root_btn)

        self.results_list = QListWidget()
        self.results_list.itemClicked.connect(self._confirm_selection)

        self.layout.addLayout(self.top_bar)
        self.layout.addWidget(self.results_list)
        self.hide()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._is_dragging = True
            self._drag_position = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event):
        if event.buttons() == Qt.MouseButton.LeftButton and self._is_dragging:
            self._has_been_moved = True
            self._custom_pos = event.globalPosition().toPoint() - self._drag_position
            self.move(self._custom_pos)
            event.accept()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._is_dragging = False
            event.accept()
        self.search_input.setFocus()

    def _select_root(self):
        if folder := QFileDialog.getExistingDirectory(self, "Select Root Folder", self.include_folder()):
            self.set_inclusion(folder)
            self.search_input.setFocus()

    def set_inclusion(self, folder_path):
        folder = os.path.normpath(folder_path)
        if os.path.exists(folder):
            self.save.setValue("search_root_path", folder)
            self.search_input.setPlaceholderText(f"> Loading {os.path.basename(folder)}...")
            self.is_loading = True
            self._cache_folders_threaded()

    def _cache_folders_threaded(self):
        try:
            if self._cache_thread and self._cache_thread.isRunning():
                self._cache_thread.quit(); self._cache_thread.wait()
        except: pass

        self._cache_thread = QThread(self)
        self._cache_worker = FolderCacheWorker(self.include_folder(), self.exclude_folder)
        self._cache_worker.moveToThread(self._cache_thread)
        self._cache_thread.started.connect(self._cache_worker.run)
        self._cache_worker.finished.connect(self._on_cache_finished)
        self._cache_worker.finished.connect(self._cache_thread.quit)
        self._cache_worker.finished.connect(self._cache_worker.deleteLater)
        self._cache_thread.finished.connect(self._cache_thread.deleteLater)
        self._cache_thread.start()

    def _on_cache_finished(self, cached_dirs, cached_dirs_dict):
        self.cached_dirs, self.cached_dirs_dict, self.is_loading = cached_dirs, cached_dirs_dict, False
        self.search_input.setPlaceholderText(f"> {os.path.basename(self.include_folder())}...")
        self._update_search()

    def _on_text_changed(self):
        if self.is_minimized: self._unminimize_search()
        self._update_search()

    def _update_search(self):
        self.results_list.clear()
        if self.is_loading:
            item = QListWidgetItem(self.results_list)
            item.setSizeHint(QSize(0, 40))
            label = QLabel('<span style="color: #FF9900; font-size: 13px;">Indexing folders... Please wait</span>')
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            self.results_list.addItem(item)
            self.results_list.setItemWidget(item, label)
            self._resize_overlay()
            return

        query = self.search_input.text().lower().strip()
        if not query:
            shown_rels = set()
            for rel in self.recent_paths:
                if rel in self.cached_dirs_dict:
                    self._add_result_item(self.cached_dirs_dict[rel][0], rel)
                    shown_rels.add(rel)
            for dirname, rel_path, _, _, _ in self.cached_dirs:
                if len(shown_rels) >= self.max_visible * 2: break
                if rel_path not in shown_rels:
                    self._add_result_item(dirname, rel_path)
                    shown_rels.add(rel_path)
            self._resize_overlay()
            return

        plain_queries = query.split()
        path_queries, word_queries = [], []

        for q in plain_queries:
            q = q.replace("/", "\\")
            if "\\" in q:
                path_queries.append(q.strip("\\"))
            elif q.startswith("dir:"):
                path_queries.append(q[4:])
            else:
                word_queries.append(q)

        filtered_cache = []
        for dirname, rel_path, name_low, rel_low_norm, depth in self.cached_dirs:
            if path_queries and any(pq not in rel_low_norm for pq in path_queries):
                continue
            if word_queries and any(wq not in name_low for wq in word_queries):
                continue
            filtered_cache.append((dirname, rel_path, 0, depth))

        filtered_cache.sort(key=lambda x: (x[2], x[3], len(x[0]), x[0]))

        if historical_rels := self.query_history.get(query, []):
            history_items = []
            for h_rel in historical_rels:
                for i, item in enumerate(filtered_cache):
                    if item[1] == h_rel:
                        history_items.append(filtered_cache.pop(i))
                        break
            filtered_cache = history_items + filtered_cache

        for dirname, rel_path, clicks, depth in filtered_cache[:self.max_visible * 3]:
            self._add_result_item(dirname, rel_path)

        if self.results_list.count() > 0: self.results_list.setCurrentRow(0)
        self._resize_overlay()

    def _add_result_item(self, dirname, rel_path):
        item = QListWidgetItem(self.results_list)
        item.setSizeHint(QSize(0, 55))
        full_path = os.path.join(self.include_folder(), rel_path)
        item.setData(Qt.ItemDataRole.UserRole, full_path)
        item.setData(Qt.ItemDataRole.UserRole + 1, dirname)

        label = QLabel(f'<div style="line-height: 1.2;"><span style="color: #FFFFFF; font-size: 13px;">{dirname}</span><br><span style="color: #777777; font-size: 13px;">{rel_path}</span></div>')
        label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.results_list.addItem(item)
        self.results_list.setItemWidget(item, label)

    def _confirm_selection(self):
        if not (current_item := self.results_list.currentItem()) or self.is_loading: return
        full_path = current_item.data(Qt.ItemDataRole.UserRole)
        dirname = current_item.data(Qt.ItemDataRole.UserRole + 1)
        rel_path = os.path.relpath(full_path, self.include_folder())
        query = self.search_input.text().lower().strip()

        if rel_path in self.recent_paths: self.recent_paths.remove(rel_path)
        self.recent_paths.insert(0, rel_path)
        self.recent_paths = self.recent_paths[:20]

        if query:
            prefix = ""
            for char in query:
                prefix += char
                if prefix not in self.query_history: self.query_history[prefix] = []
                if prefix == query:
                    if rel_path in self.query_history[prefix]: self.query_history[prefix].remove(rel_path)
                    self.query_history[prefix].insert(0, rel_path)
                    self.mem[prefix] = rel_path
                elif rel_path not in self.query_history[prefix]:
                    self.query_history[prefix].append(rel_path)

        self.current_minimized_path = full_path
        self.search_input.blockSignals(True)
        self.search_input.setText(dirname)
        self.search_input.selectAll()
        self.search_input.blockSignals(False)

        self.is_minimized = True
        self.results_list.hide()
        self._resize_overlay()
        self.fm.move_active_item(full_path)

    def _unminimize_search(self):
        if not self.is_minimized: return
        self.is_minimized = False
        self.results_list.show()
        self._resize_overlay()

    def escape(self):
        self.close_search()
        self.search_closed.emit(True)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.KeyPress:
            key = event.key()
            if self.is_minimized:
                if key == Qt.Key.Key_Return:
                    if self.current_minimized_path:
                        self.fm.move_active_item(self.current_minimized_path)
                    return True
                elif key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
                    self._unminimize_search()
                    return True
                elif key == Qt.Key.Key_Escape:
                    self.close_search()
                    return True
                return super().eventFilter(obj, event)

            if key == Qt.Key.Key_Down:
                row = self.results_list.currentRow()
                if row < self.results_list.count() - 1:
                    self.results_list.setCurrentRow(row + 1)
                return True
            elif key == Qt.Key.Key_Up:
                row = self.results_list.currentRow()
                if row > 0:
                    self.results_list.setCurrentRow(row - 1)
                return True
            elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_section):
                self._confirm_selection()
                return True
            elif key == Qt.Key.Key_Escape:
                self.close_search()
                self.search_closed.emit(True)
                return True

        return super().eventFilter(obj, event)

    def trigger_search(self):
        path = self.include_folder()
        first_launch_with_known_folder = path and not self.cached_dirs and not self.is_loading
        if first_launch_with_known_folder and os.path.isdir(path):
            self.set_inclusion(path)
        self.show()
        self.raise_()
        self.search_input.setFocus()
        self.search_input.selectAll()
        self._resize_overlay()

    def close_search(self):
        self.hide()
        if self.parent(): self.parent().setFocus()

    def _resize_overlay(self):
        if not self.parent(): return
        parent_rect = self.parent().rect()

        if self.is_minimized:
            height = 50
            text_width = self.search_input.fontMetrics().horizontalAdvance(self.search_input.text())
            width = max(200, min(text_width + 125, 600))
        else:
            width = 450
            item_count = min(max(self.results_list.count(), 1), self.max_visible)
            height = min(60 + (item_count * 55), parent_rect.height() - 40)

        if self._has_been_moved:
            self.setGeometry(self._custom_pos.x(), self._custom_pos.y(), width, height)
        else:
            x = (parent_rect.width() - width) // 2
            y = max(20, (parent_rect.height() - height) // 3)
            self.setGeometry(max(0, x), max(0, y), width, height)
