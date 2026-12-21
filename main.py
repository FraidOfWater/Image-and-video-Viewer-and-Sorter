import os

from PyQt6.QtCore import Qt, QTimer, pyqtSignal, QEvent, QSettings
from PyQt6.QtWidgets import QApplication, QWidget, QGridLayout
from PyQt6.QtGui import QIcon, QKeySequence

from misc import FramelessWindow, SingleInstanceServer
from file_manager import FileManager
from widgets.viewer import ViewerWidget
import CONFIGURATION


class ApplicationWindow(FramelessWindow):
    size_changed = pyqtSignal(bool, int)
    thumbnail_size_changed = pyqtSignal(int)
    font_changed = pyqtSignal(str)

    def __init__(self, server_name, lock_file, start):
        super().__init__()
        self.setWindowTitle("Prototypical Gallery Viewer")
        self.gallery_dock = self.dest_dock = self.toolbar = self.explorer_dock = self.settings_dock = self.search_overlay = None
        self.server_name, self.lock_file = server_name, lock_file
        self.settings = QSettings("MyStudio", "GalleryApp")
        self.file_manager = FileManager(self, self.settings)

        self.setAcceptDrops(True)
        if self.settings.value("acrylic_enabled", False, type=bool):
            self._apply_native_acrylic(True)
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, self.settings.value("frameless", False, type=bool))
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, self.settings.value("always_on_top", False, type=bool))

        self._build_central_layout()

        geometry = self.settings.value("geometry", "")
        self.restoreGeometry(geometry) if geometry else self.resize(1200, 900)

        self.main_layout.addWidget(self.viewer_container)
        
        self._force_quit = False
        self.tray_controller = None

    def _build_central_layout(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        self.central_widget = central_widget

        self.main_layout = QGridLayout(central_widget)
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self.main_layout.setSpacing(0)

        self.viewer = ViewerWidget(self.file_manager, self.settings)
        self.viewer_container = QWidget()
        
        viewer_layout = QGridLayout(self.viewer_container) # QVBoxLayout
        viewer_layout.setContentsMargins(0, 0, 0, 0)
        viewer_layout.setSpacing(4)
        viewer_layout.addWidget(self.viewer, 0, 0)
        self.viewer_layout = viewer_layout

    def dragEnterEvent(self, event):
        eventtype = event.source()
        if hasattr(eventtype, "ORIGIN") and eventtype.ORIGIN in ("GALLERY", "VIEWER"):
            event.ignore()
            return
        if event.mimeData().hasUrls():
            urls = event.mimeData().urls()
            if len(urls) == 1:
                url = urls[0].path()
                if os.path.isfile(url) and os.path.splitext(url)[1].lower() in CONFIGURATION.Paths.VALID_EXTENSIONS: 
                    event.ignore()
                    return
            event.acceptProposedAction()
        else: event.ignore()

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls(): event.acceptProposedAction()
        else: event.ignore()

    def dropEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self._handle_drop([os.path.normpath(url.toLocalFile()) for url in event.mimeData().urls()])
        else: event.ignore()

    def _setup_actions(self):
        self.action_registry = {}
        from PyQt6.QtGui import QAction
        def create_act(name, keybind=None, checkable=False, hint=False, callback=None):
            action = QAction(name, self)
            if keybind: action.setShortcut(keybind)
            if checkable: action.setCheckable(True)
            if callback:
                if not checkable or "Scale" in name: action.triggered.connect(callback)
                else: action.toggled.connect(callback)
            if hint: action.setToolTip(f"{name} | {keybind if isinstance(keybind, str) else chr(keybind)}")
            self.addAction(action)
            self.action_registry[name] = action
            return action

        create_act("Previous", None, callback=lambda: self.file_manager.navigate(-1))
        create_act("Next", None, callback=lambda: self.file_manager.navigate(1))
        create_act("Gallery", "G", hint=True, checkable=True, callback=self.on_toggle_gallery_action)
        create_act("Destinations", "H", hint=True, checkable=True, callback=self.on_toggle_destinations_action)
        create_act("Toolbar", "T", checkable=True, callback=self.on_toggle_toolbar_action)
        create_act("Stats", "J", hint=True, checkable=True, callback=self.on_toggle_stats_action)
        create_act("Explorer", "F", hint=True, checkable=True, callback=self.on_toggle_explorer_action)
        create_act("Open", "Ctrl+O", hint=True, callback=self.file_manager.open_dialogue)
        create_act("Settings", "S", hint=True, checkable=True, callback=self.on_toggle_settings_action)
        create_act("Frameless", "F8", hint=True, checkable=True, callback=self.on_toggle_frameless_action)
        create_act("Destination Search", "Tab", hint=True, callback=self.toggle_search)
        create_act("Rename", "F2", callback=lambda state: self.file_manager.rename())
        create_act("Trash", "Delete", hint=True, callback=lambda state: self.file_manager.trash())
        create_act("Undo", "Ctrl+Z", callback=self.file_manager.undo_last_action)
        create_act("Redo", "Ctrl+Y", callback=self.file_manager.redo_last_undo)
        create_act("Exit", "Escape", hint=True, callback=self.close)
        create_act("Play", "Space", callback=self.viewer.toggle_playback)
        create_act("Step_Forward", Qt.Key.Key_Period, hint=True, callback=lambda: self.viewer.step_movie_frame(1))
        create_act("Step_Backward", Qt.Key.Key_Minus, hint=True, callback=lambda: self.viewer.step_movie_frame(-1))
        create_act("Rotate Left", "Q", hint=True, callback=lambda: self.viewer.rotate_view(-90))
        create_act("Rotate Right", "W", hint=True, callback=lambda: self.viewer.rotate_view(90))
        create_act("Flip Vertically", "V", checkable=True, hint=True, callback=self.viewer.flip_vertical)
        create_act("Flip Horizontally", "B", checkable=True, hint=True, callback=self.viewer.flip_horizontal)
        create_act("Scale to fit", "1", checkable=True, hint=True, callback=lambda c: c and self.on_fit_mode_changed("fit"))
        create_act("Scale to ratio", "2", checkable=True, hint=True, callback=lambda c: c and self.on_fit_mode_changed("ratio"))
        create_act("Scale to fill", "3", checkable=True, hint=True, callback=lambda c: c and self.on_fit_mode_changed("fill"))

        self.action_registry["Exit"].setIconVisibleInMenu(False)

        fit_mode = self.settings.value("fit_mode", "fit", type=str)
        fit_action_map = {"fit": "Scale to fit", "ratio": "Scale to ratio", "fill": "Scale to fill"}
        if action_name := fit_action_map.get(fit_mode):
            if act := self.action_registry.get(action_name):
                act.blockSignals(True); act.setChecked(True); act.blockSignals(False)

    def startup(self, path):
        def helper(path):
            path = path or self.settings.value("previous_location", "", type=str)
            if path:
                if os.path.isfile(path):
                    self.viewer.current_image_path = path
                    self.viewer.load_active_image(None)
                    QTimer.singleShot(1, lambda: self.file_manager.scan_directory(os.path.dirname(path), initial_path=path))
                elif os.path.isdir(path): self.file_manager.scan_directory(path, update_viewer=True)
                elif not os.path.exists(path):
                    parent_dir = os.path.dirname(path)
                    if os.path.exists(parent_dir): self.file_manager.scan_directory(parent_dir, update_viewer=True)
            QTimer.singleShot(0, self.defer)
        QTimer.singleShot(0, lambda: helper(path))

    def force_hwnd_icon(self, window, qicon: QIcon):
        import ctypes, sys
        from PyQt6.QtGui import QIcon
        if sys.platform != "win32" or qicon.isNull():
            return
        hwnd = int(window.winId())
        WM_SETICON = 0x0080
        ICON_SMALL = 0
        ICON_BIG = 1
        # Use Qt's QPixmap -> Win32 HICON via QImageWin32 or pywin32 if available;
        # otherwise prefer loading the HICON directly from your .exe / .ico resource.
        user32 = ctypes.windll.user32
        _ = (hwnd, WM_SETICON, ICON_SMALL, ICON_BIG, user32)

    def defer(self):
        self._setup_actions()
        QApplication.instance().installEventFilter(self)
        self.setWindowIcon(QIcon(CONFIGURATION.Icons.DEFAULT))
        if self.settings.value("single_instance", True, type=bool):
            QTimer.singleShot(0, self.deferred_server)
        self.batch_load_docks()
        
        # Uncomment the line below to restore dock positions and sizes
        if state := self.settings.value("windowState", ""): self.restoreState(state)
        self.on_gallery_dock_moved(self.dockWidgetArea(self.gallery_dock))

        # main.py — inside defer()
        self.setWindowIcon(QIcon(CONFIGURATION.Icons.DEFAULT))
        self.force_hwnd_icon(self, self.windowIcon())

        #self.setWindowOpacity(1.0)
        if self.settings.value("tray_enabled", True, type=bool):
            self._init_tray()

    def batch_load_docks(self):
        docks = [
            ("gallery"), ("destinations"),
            ("explorer"), ("settings"),
            ("toolbar")
        ]
        for name in docks:
            if self.settings.value(f"{name}_visible", name in ("gallery", "toolbar"), type=bool):
                if (act := self.action_registry.get(name.capitalize())): act.setChecked(True)

        if self.settings.value("stats_visible", False, type=bool):
            self.toggle_stats(force_state=True)
            if act := self.action_registry.get("Stats"):
                act.blockSignals(True); act.setChecked(True); act.blockSignals(False)

        act = self.action_registry.get("Frameless")
        if self.settings.value("Frameless", False, type=bool):
            act.blockSignals(True); act.setChecked(True); act.blockSignals(False)

    def deferred_server(self):
        self.server = SingleInstanceServer(self.server_name, self.lock_file)
        self.server.path_given.connect(self._handle_drop)
        if self.settings.value("single_instance", True, type=bool): self.server.start()

    def _handle_drop(self, paths):
        paths = [p for p in paths if p and p != "__SHOW__"]
        if len(paths) > 1:
            self.file_manager.scan_directory(path=None, update_viewer=True, premade_list=paths)
        elif len(paths) == 1:
            path = paths[0]
            if os.path.isfile(path):
                import CONFIGURATION
                if os.path.splitext(path)[1].lower() not in CONFIGURATION.Paths.VALID_EXTENSIONS:
                    return
                if not self.file_manager.path_to_index.get(path):
                    self.viewer.current_image_path = path
                    self.viewer.load_active_image(None)
                    QTimer.singleShot(1, lambda: self.file_manager.scan_directory(os.path.dirname(path), initial_path=path))
                else:
                    self.file_manager.set_active_index(self.file_manager.path_to_index[path])
            elif os.path.isdir(path):
                self.file_manager.scan_directory(path, update_viewer=True)
        self.unhide_window()

    def eventFilter(self, obj, event):
        # 1. Intercept shortcut sequences before QActions
        if event.type() == QEvent.Type.ShortcutOverride:
            #self.close()
            #return True
            if self.dest_dock and self.dest_dock.isVisible():
                key_str = QKeySequence(event.keyCombination()).toString()
                
                # Check if the dock wants this key. If yes, claim the override so QActions 
                # don't fire, but DO NOT execute the action here to prevent double-firing.
                is_dock_key = (
                    getattr(self.dest_dock, 'reassign_target', None) is not None or 
                    key_str in self.dest_dock.active_shortcuts or 
                    event.key() == Qt.Key.Key_Escape
                )
                
                if is_dock_key:
                    event.accept()
                    return True
                
        # 2. Handle normal key presses
        if event.type() == QEvent.Type.KeyPress:
            if event.key() == Qt.Key.Key_Escape: self.close()
            if (active_window := QApplication.activeWindow()) and active_window.inherits("QDialog"):
                return super().eventFilter(obj, event)
            key = event.key()
            if self.search_overlay and self.search_overlay.isVisible():
                return self.search_overlay.eventFilter(obj, event)

            # Route standard un-bound key presses to the dock as well (like Escape to hide)
            if self.dest_dock and self.dest_dock.isVisible():
                if self.dest_dock.handle_key_press(event):
                    return True

            is_nav = key in (Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Return)
            is_action = key in (Qt.Key.Key_A, Qt.Key.Key_C, Qt.Key.Key_X) and (event.modifiers() & Qt.KeyboardModifier.ControlModifier)
            is_control = event.modifiers() == Qt.KeyboardModifier.ControlModifier
            is_enter = key == Qt.Key.Key_Return
            is_space = key == Qt.Key.Key_Backspace
            if is_space:
                if self.file_manager.active_index != -1 and self.file_manager.active_index < len(self.file_manager.image_files):
                    cat = self.file_manager.image_files[self.file_manager.active_index].category
                    path = self.file_manager.cat_to_path.get(cat, None)
                    if path:
                        self.file_manager.move_active_item(path, force_current=True)
                return True
            if (is_nav or is_enter) and is_control:
                if not hasattr(self, "explorer_dock") or self.explorer_dock is None: return True
                if key == Qt.Key.Key_Up: self.explorer_dock.navigate_up()
                elif key == Qt.Key.Key_Down: self.explorer_dock.navigate_down()
                elif is_enter: self.explorer_dock.toggle_expansion()
                elif key == Qt.Key.Key_Right: self.explorer_dock.nav_right()
                elif key ==Qt.Key.Key_Left: self.explorer_dock.navigate_up()
                return True
            if is_nav or is_action:
                if self.gallery_dock and self.gallery_dock.isVisible():
                    if obj != self.gallery_widget.canvas:
                        self.gallery_widget.canvas.keyPressEvent(event)
                        return True
                else:
                    if key == Qt.Key.Key_Left: self.file_manager.navigate(-1); return True
                    elif key == Qt.Key.Key_Right: self.file_manager.navigate(1); return True
        return super().eventFilter(obj, event)

    def closeEvent(self, event):
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("windowState", self.saveState())

        tray_active = (
            not self._force_quit
            and self.tray_controller is not None
            and self.tray_controller.tray.isVisible()
        )
        if tray_active:
            event.ignore()
            self.viewer._cleanup_media(freeze=True)
            self.hide()
            return

        if hasattr(self, "server") and self.server:
            self.server.shutdown()
        self.file_manager.stop_watching()
        super().closeEvent(event)
        QApplication.quit()

    def quit_from_tray(self):
        self._force_quit = True
        if self.tray_controller is not None:
            self.tray_controller.stop()
            self.tray_controller = None
        self.close()
        QApplication.quit()

    def _init_tray(self):
        if self.tray_controller is not None:
            return
        from tray import TrayController
        app = QApplication.instance()
        self.tray_controller = TrayController(
            app=app,
            on_open=self.unhide_window,
            on_quit=self.quit_from_tray,
            exe_path=CONFIGURATION.Paths.EXE_PATH,
            fallback_ico=CONFIGURATION.Icons.DEFAULT,
        )
        self.tray_controller.start()

    def unhide_window(self):
        if geometry := self.settings.value("geometry", ""):
            self.restoreGeometry(geometry)
        self.setWindowState(
            (self.windowState() & ~Qt.WindowState.WindowMinimized)
            | Qt.WindowState.WindowActive
        )
        self.show()
        self.raise_()
        self.activateWindow()

    def on_sort_changed(self):
        self.file_manager.set_sort()

    def on_fit_mode_changed(self, mode_name):
        self.settings.setValue("fit_mode", mode_name)
        self.viewer.set_fit_mode()
        
    def toggle_frameless(self, force_state=None, target_state=None):
        geom = self.geometry()
        flag = Qt.WindowType.FramelessWindowHint
        self.setWindowFlags(self.windowFlags() | flag if target_state else self.windowFlags() & ~flag)
        if self.toolbar:
            self.toolbar.exit_sep.setVisible(target_state)
            self.toolbar.exit_act.setVisible(target_state)
        self.setGeometry(geom); self.show(); self.activateWindow(); self.setFocus()

    def toggle_always_on_top(self, state):
        geo = self.saveGeometry()
        self.hide()
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, state)
        self.show(); self.restoreGeometry(geo)

    def on_toggle_toolbar_action(self, checked): self.toggle_toolbar(target_state=checked); self.settings.setValue("toolbar_visible", checked)
    def on_toggle_gallery_action(self, checked): self.toggle_gallery(target_state=checked); self.settings.setValue("gallery_visible", checked)
    def on_toggle_explorer_action(self, checked): self.toggle_explorer(target_state=checked); self.settings.setValue("explorer_visible", checked)
    def on_toggle_destinations_action(self, checked): self.toggle_destinations(target_state=checked); self.settings.setValue("destinations_visible", checked)
    def on_toggle_stats_action(self, checked): self.toggle_stats(); self.settings.setValue("stats_visible", checked)
    def on_toggle_frameless_action(self, checked): self.toggle_frameless(target_state=checked); self.settings.setValue("frameless", checked)
    def on_toggle_settings_action(self, checked): self.toggle_settings(target_state=checked); self.settings.setValue("settings_visible", checked)

    def allow_video_toggled(self):
        self.file_manager.scan_directory(self.file_manager.directory_path, update_viewer=True)

    def on_gallery_dock_moved(self, area):
        orient = Qt.Orientation.Vertical if area in (Qt.DockWidgetArea.LeftDockWidgetArea, Qt.DockWidgetArea.RightDockWidgetArea) else Qt.Orientation.Horizontal
        if hasattr(self, "gallery_widget") and self.gallery_widget is not None:
            self.gallery_widget.set_orientation(orient, area)

    def _toggle_dock(self, dock, target_state=None, force_state=None):
        if not dock: return
        show = target_state if target_state is not None else (force_state if force_state is not None else not (dock.isVisible() and not dock.visibleRegion().isEmpty()))
        if show: dock.show(); dock.raise_()
        else: dock.hide()

    def toggle_toolbar(self, force_state=None, target_state=None):
        if not self.toolbar:
            from widgets.toolbar import CustomToolbar
            self.toolbar = CustomToolbar("Main Toolbar", self)
            self.addToolBar(Qt.ToolBarArea.TopToolBarArea, self.toolbar)
            QTimer.singleShot(0, self.toolbar.load_deferred_icons)
        show = target_state if target_state is not None else (not self.toolbar.isVisible() if force_state is None else force_state)
        self.toolbar.setVisible(show)

    def toggle_gallery(self, force_state=None, target_state=None):
        if not self.gallery_dock:
            from widgets.gallery import SnappingDockWidget, ResponsiveGalleryWindow
            self.gallery_dock = SnappingDockWidget("Gallery", self)
            self.gallery_dock.setObjectName("GalleryDock")
            self.gallery_dock.setAllowedAreas(Qt.DockWidgetArea.AllDockWidgetAreas)
            self.gallery_widget = ResponsiveGalleryWindow(self.file_manager)
            self.gallery_dock.setWidget(self.gallery_widget)
            self.toggle_floating(self.settings.value("gallery_style", "File explorer"))
            self.gallery_widget.canvas.size_changed.connect(self.size_changed.emit)
            self.thumbnail_size_changed.connect(lambda size: self.gallery_widget.canvas.resize_thumbnails(size=size))
            self.font_changed.connect(self.gallery_widget.canvas.change_font)
            self.gallery_widget.canvas.interaction_mode = True if self.settings.value("gallery_interaction", "Checkbox") == "Checkbox" else False
            self.gallery_widget.canvas.animation_smoothing = self.settings.value("antialiase_gifs", False)
            if not self.settings.value("gal_header", True, type=bool):
                self.gallery_dock.setTitleBarWidget(QWidget())
        self._toggle_dock(self.gallery_dock, target_state, force_state)
        
    def toggle_interaction(self, state):
        if not self.gallery_dock: return
        self.gallery_widget.canvas.interaction_mode = True if state == "Checkbox" else False

    def toggle_animations(self, state):
        if not self.gallery_dock: return
        self.gallery_widget.canvas.update_visible_animations()
        self.gallery_widget.canvas.update()

    def toggle_animation_smoothing(self, state):
        if hasattr(self, "gallery_widget") and self.gallery_widget is not None:
            self.gallery_widget.canvas.animation_smoothing = state

    def toggle_gal_header(self, state):
        if self.settings.value("gallery_style") != "Dock": return
        if not state:
            self.gallery_dock.setTitleBarWidget(QWidget())
            self.gallery_dock.snap_to_grid()
        else: 
            self.gallery_dock.setTitleBarWidget(None)
            self.gallery_dock.snap_to_grid()

    def toggle_floating(self, style_str):
        if not self.gallery_dock:
            return

        if style_str == "Dock":
            # 1. Remove from the viewer's grid layout if it's there
            if self.viewer_layout.indexOf(self.gallery_dock) != -1:
                self.viewer_layout.removeWidget(self.gallery_dock)
            
            # 2. Restore the default title bar by passing None
            if self.settings.value("gal_header", True, type=bool): self.gallery_dock.setTitleBarWidget(None)
            
            # 3. Safely connect the dock movement signal
            if self.gallery_dock.receivers(self.gallery_dock.dockLocationChanged) != 0:
                try: self.gallery_dock.dockLocationChanged.disconnect(self.on_gallery_dock_moved)
                except TypeError: pass
            self.gallery_dock.dockLocationChanged.connect(self.on_gallery_dock_moved)
            
            # 4. Set default dock orientation (vertical for the right side)
            #self.gallery_widget.set_orientation(self.gallery_widget.canvas.orientation, Qt.DockWidgetArea.BottomDockWidgetArea)

            # 5. Hand the widget back to QMainWindow's dock manager
            self.gallery_widget.setMinimumSize(0, 0)
            self.gallery_widget.setMaximumSize(16777215, 16777215)
            self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.gallery_dock)
            
            
        elif style_str == "Floating":
            # 1. Remove the widget from QMainWindow's dock manager
            area = self.dockWidgetArea(self.gallery_dock)
            self.removeDockWidget(self.gallery_dock)
            
            # 2. Disconnect movement signal (since it's locked to the layout now)
            if self.gallery_dock.receivers(self.gallery_dock.dockLocationChanged) != 0:
                try: self.gallery_dock.dockLocationChanged.disconnect(self.on_gallery_dock_moved)
                except TypeError: pass

            # 3. Hide the title bar for a flush overlay look
            self.gallery_dock.setTitleBarWidget(QWidget())
            
            # 4. Force horizontal orientation so it stretches across the bottom
            self.gallery_widget.set_orientation(self.gallery_widget.canvas.orientation, area)

            match area:
                case Qt.DockWidgetArea.BottomDockWidgetArea: alignment_flag = Qt.AlignmentFlag.AlignBottom
                case Qt.DockWidgetArea.LeftDockWidgetArea: alignment_flag = Qt.AlignmentFlag.AlignLeft
                case Qt.DockWidgetArea.RightDockWidgetArea: alignment_flag = Qt.AlignmentFlag.AlignRight
                case Qt.DockWidgetArea.TopDockWidgetArea: alignment_flag = Qt.AlignmentFlag.AlignTop
                case _: alignment_flag = Qt.AlignmentFlag.AlignBottom
            self.viewer_layout.addWidget(self.gallery_dock, 0, 0, alignment_flag)

        self.gallery_dock.show()

    def toggle_explorer(self, force_state=None, target_state=None):
        if not self.explorer_dock:
            from widgets.folder_explorer import FolderExplorerDock
            self.explorer_dock = FolderExplorerDock(parent=self)
            self.explorer_dock.setObjectName("ExplorerDock")
            self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.explorer_dock)
            self.explorer_dock.folder_selected.connect(lambda path, index: self.file_manager.scan_directory(path, update_viewer=True, force_active=index))
            self.explorer_dock.explorer_closed.connect(lambda: self.action_registry["Explorer"].setChecked(False))
            path = self.settings.value("previous_location", "", type=str)
            path = path if os.path.isdir(path) else os.path.dirname(path)
            QTimer.singleShot(0, lambda: self.explorer_dock.sync_to_path(path))
        self._toggle_dock(self.explorer_dock, target_state, force_state)

    def toggle_destinations(self, force_state=None, target_state=None):
        if not self.dest_dock:
            from widgets.destinations import DestinationExplorer
            self.dest_dock = DestinationExplorer(hotkeys=list("123456qwertyasdfg"), parent=self, fm=self.file_manager, save=self.settings)
            self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.dest_dock)
            if path := self.settings.value("last_dest_path", "", type=str): self.dest_dock.set_view(path)
        self._toggle_dock(self.dest_dock, target_state, force_state)

    def toggle_tray(self, state):
        if state:
            self._init_tray()
        else:
            self._force_quit = True
            if self.tray_controller is not None:
                self.tray_controller.stop()
                self.tray_controller = None

    def toggle_settings(self, force_state=None, target_state=None):
        if not self.settings_dock:
            from widgets.settingspanel import Settingspanel
            self.settings_dock = Settingspanel(save=self.settings, parent=self)
            self.settings_dock.setObjectName("SettingsDock")
            self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.settings_dock)
            self.settings_dock.settings_closed.connect(lambda: self.action_registry["Settings"].setChecked(False))
            self.settings_dock.acrylic_toggled.connect(self._toggle_acrylic_transparency)
            self.settings_dock.sort_changed.connect(self.on_sort_changed)
            self.settings_dock.single_instance_toggled.connect(lambda state: self.server.start() if state else self.server.shutdown())
            self.settings_dock.always_on_top_toggle.connect(self.toggle_always_on_top)
            self.settings_dock.tray_enabled.connect(self.toggle_tray)
            self.settings_dock.gallery_style_changed.connect(self.toggle_floating)
            self.settings_dock.gallery_interaction_changed.connect(self.toggle_interaction)
            self.settings_dock.animate_gifs_toggled.connect(self.toggle_animations)
            self.settings_dock.antialiase_gifs_toggled.connect(self.toggle_animation_smoothing)
            self.settings_dock.gal_header_toggled.connect(self.toggle_gal_header)
            self.size_changed.connect(lambda a, b: self.settings_dock.update_thumbnail_combo_box(b))
            self.settings_dock.font_changed.connect(self.font_changed.emit)
            self.settings_dock.thumbnail_size_changed.connect(self.thumbnail_size_changed.emit)
            self.settings_dock.allow_video_toggled.connect(self.allow_video_toggled)
            self.settings_dock.antialiasing_toggled.connect(self.viewer.toggle_antialiasing)
            self.settings_dock.mipmapping_toggled.connect(self.viewer.toggle_mipmapping)
        self._toggle_dock(self.settings_dock, target_state, force_state)

    def toggle_stats(self, force_state=None, target_state=None):
        if not hasattr(self, "stats_panel"):
            from widgets.stats import StatsPanel
            self.stats_panel = StatsPanel(self)
            self.viewer.stats_panel = self.stats_panel
            status_bar = self.statusBar()
            status_bar.addWidget(self.stats_panel, 1)
            status_bar.setContentsMargins(0, 0, 0, 0)
            status_bar.setStyleSheet("QStatusBar { background: transparent; border: none; padding: 0; } QStatusBar::item { border: none; }")

        show = target_state if target_state is not None else (not self.stats_panel.isVisible() if force_state is None else force_state)
        self.stats_panel.setVisible(show)
        self.statusBar().setVisible(show)
        if show: self.viewer.update_stats()

    def toggle_search(self):
        if not self.search_overlay:
            from widgets.search import SearchOverlay
            self.search_overlay = SearchOverlay(self.viewer, self.file_manager, self.settings)
        self.search_overlay.close_search() if self.search_overlay.isVisible() else self.search_overlay.trigger_search()
