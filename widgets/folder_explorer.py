from PyQt6.QtCore import Qt, pyqtSignal, QDir, QUrl, QSortFilterProxyModel, QModelIndex
from PyQt6.QtWidgets import QDockWidget, QMenu, QMessageBox, QTreeView
from PyQt6.QtGui import QFileSystemModel, QDesktopServices

import os
import ctypes, re, send2trash

class NaturalSortProxyModel(QSortFilterProxyModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.is_windows = os.name == 'nt'
        if self.is_windows: self._cmp_func = ctypes.windll.shlwapi.StrCmpLogicalW
        else: self._natural_re = re.compile(r'(\d+)')

    def lessThan(self, left: QModelIndex, right: QModelIndex) -> bool:
        left_name, right_name = self.sourceModel().fileName(left), self.sourceModel().fileName(right)
        if self.is_windows: return self._cmp_func(left_name, right_name) > 0

        def natural_key(text):
            return [int(c) if c.isdigit() else c.lower() for c in self._natural_re.split(text)]
        return natural_key(left_name) < natural_key(right_name)

class FolderExplorerDock(QDockWidget):
    folder_selected, explorer_closed = pyqtSignal(str, int), pyqtSignal(bool)

    def __init__(self, parent=None, title="Explorer"):
        super().__init__(title, parent)
        self.setStyleSheet("""
            QDockWidget { background: transparent; }
            QDockWidget::title { background: rgba(0,0,0,0.15); }
            QTreeView { background: transparent; border: none; }
        """)

        self.flag = 0

        self._last_selected_path = ""
        self._root_path_set = False

        self.file_model = QFileSystemModel()
        self.file_model.setReadOnly(False)
        self.file_model.setNameFilterDisables(False)
        self.file_model.setFilter(QDir.Filter.NoDotAndDotDot | QDir.Filter.AllDirs)

        self.proxy_model = NaturalSortProxyModel()
        self.proxy_model.setSourceModel(self.file_model)

        self.tree_view = QTreeView()
        self.tree_view.setModel(self.proxy_model)
        self.tree_view.setSortingEnabled(True)
        self.tree_view.setHeaderHidden(True)
        self.tree_view.setIndentation(12)
        self.tree_view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree_view.customContextMenuRequested.connect(self._on_custom_context_menu)

        for i in range(1, 4): self.tree_view.setColumnHidden(i, True)

        self.setObjectName("FolderExplorerDock")
        self.setWidget(self.tree_view)
        self.tree_view.selectionModel().currentChanged.connect(self._on_selection_changed)

    def closeEvent(self, event=None):
        self.explorer_closed.emit(True)
        super().closeEvent(event)

    def _on_custom_context_menu(self, pos):
        if not (index := self.tree_view.indexAt(pos)).isValid(): return
        source_index = self.proxy_model.mapToSource(index)
        path = self.file_model.filePath(source_index)

        menu = QMenu(self)
        open_act = menu.addAction("Open in File Manager")
        rename_act = menu.addAction("Rename")
        menu.addSeparator()
        delete_act = menu.addAction("Delete")

        action = menu.exec(self.tree_view.viewport().mapToGlobal(pos))
        if action == open_act and os.path.exists(path): QDesktopServices.openUrl(QUrl.fromLocalFile(path))
        elif action == rename_act: self.tree_view.edit(index)
        elif action == delete_act: self._delete_folder(path)

    def _delete_folder(self, path):
        if QMessageBox.question(
            self, "Confirm Move to Trash",
            f"Are you sure you want to move the following folder to the recycle bin?\n\n{os.path.basename(path)}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        ) == QMessageBox.StandardButton.Yes:
            try: send2trash.send2trash(os.path.normpath(path))
            except Exception as e: QMessageBox.critical(self, "Error", f"Could not move the folder to the trash.\n\nError: {e}")

    def _ensure_root_path(self):
        if not self._root_path_set:
            self.file_model.setRootPath(QDir.rootPath())
            self._root_path_set = True

    def _on_selection_changed(self, current):
        if not current.isValid(): return
        source_current = self.proxy_model.mapToSource(current)
        path = os.path.normpath(self.file_model.filePath(source_current))
        if path == self._last_selected_path: return
        self._last_selected_path = path
        if self.file_model.isDir(source_current): self.folder_selected.emit(path, self.flag)
        self.flag = 0

    def nav_right(self):
        if (idx := self.tree_view.currentIndex()).isValid():
            if not self.tree_view.isExpanded(idx):
                self.tree_view.expand(idx)
            else: self.navigate_down()

    def toggle_expansion(self):
        if (idx := self.tree_view.currentIndex()).isValid():
            (self.tree_view.collapse if self.tree_view.isExpanded(idx) else self.tree_view.expand)(idx)

    def expand(self):
        if (idx := self.tree_view.currentIndex()).isValid(): self.tree_view.expand(idx)

    def expand_index(self, index):
        if index.isValid(): self.tree_view.expand(index)

    def navigate_up(self):
        if (idx := self.tree_view.indexAbove(self.tree_view.currentIndex())).isValid(): 
            self.flag = -1 if self.window().settings.value("eol_behaviour", "", type=str) == "Next Folder" else 0
            self.tree_view.setCurrentIndex(idx)

    def navigate_down(self):
        if (idx := self.tree_view.indexBelow(self.tree_view.currentIndex())).isValid(): 
            self.tree_view.setCurrentIndex(idx)

    def sync_to_path(self, drop_path):
        # Otherwise, wait for the background thread to finish loading the directory
        def on_directory_loaded(path):
            if os.path.normpath(path) == os.path.normpath(folder_path):
                try:
                    self.file_model.directoryLoaded.disconnect(on_directory_loaded)
                except (TypeError, RuntimeError):
                    pass
                si = self.file_model.index(folder_path)
                pi = self.proxy_model.mapFromSource(si)
                if pi.isValid():
                    self.tree_view.scrollTo(pi)

        self.file_model.directoryLoaded.connect(on_directory_loaded)
        
        self._ensure_root_path()
        if not drop_path: return
        folder_path = os.path.dirname(drop_path) if os.path.isfile(drop_path) else drop_path
        source_index = self.file_model.index(folder_path)
        if not source_index.isValid() or not (proxy_index := self.proxy_model.mapFromSource(source_index)).isValid(): return
        if folder_path == self._last_selected_path: return
        self._last_selected_path = folder_path

        self.tree_view.setCurrentIndex(proxy_index)
        self.tree_view.expand(proxy_index)

        self.tree_view.scrollTo(proxy_index)
