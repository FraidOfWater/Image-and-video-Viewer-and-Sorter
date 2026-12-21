from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QWidget, QToolBar, QMenu, QSizePolicy
from PyQt6.QtGui import QAction, QActionGroup, QPixmap, QIcon
from misc import WindowDragResizeMixin

class CustomToolbar(QToolBar, WindowDragResizeMixin):
    def __init__(self, title, main_window):
        super().__init__(title, main_window)
        self.mw, self.settings, self.hotkeys, self._deferred_icons = main_window, main_window.settings, [], []

        pm = QPixmap(24, 24)
        pm.fill(Qt.GlobalColor.transparent)
        self._blank_icon = QIcon(pm)

        self.setMovable(False)
        self.setObjectName("MainToolbar")

        self._apply_stylesheet()
        self._setup_actions()
        self._build_layout()

        self.mw.file_manager.active_changed.connect(self.on_active_changed)

    def on_active_changed(self):
        for act in (self.flip_h_act, self.flip_v_act):
            act.blockSignals(True); act.setChecked(False); act.blockSignals(False)

    def _apply_stylesheet(self):
        self.setStyleSheet("""
            QToolBar {
                border: 0px; background: rgba(10, 10, 10, 0.30);
                padding-left: 5px; padding-right: 5px;
                padding-top: 5px; padding-bottom: 5px; spacing: 5px;
            }
            QToolButton {
                border: 1px solid transparent; background: transparent;
                border-radius: 8px; min-width: 31px; min-height: 31px;
                margin: 2px; padding-top: 0px; padding-left: 0px;
            }
            QToolButton:hover {
                background-color: rgba(150, 100, 100, 0.3);
                border: 1px solid rgba(150, 100, 100, 1);
            }
            QToolButton:checked {
                background-color: rgba(150, 100, 100, 0.7);
                border: 1px solid rgba(150, 100, 100, 1);
            }
            QToolBar::separator {
                background: rgba(255, 255, 255, 0.5);
                width: 1px; max-width: 1px; margin: 6px 4px;
            }
        """)

    def showEvent(self, event):
        super().showEvent(event)
        self.setStyleSheet(self.styleSheet())

    def _setup_actions(self):
        self.fit_group = QActionGroup(self)
        self.fit_group.setExclusive(True)

        def attach_act(name, icon_path=None, fit=False):
            if not (action := self.mw.action_registry.get(name)):
                print(f"CRITICAL: '{name}' missing from main.py action_registry!")
                action = QAction("MISSING", self)
            if icon_path:
                if getattr(self.mw, 'fast_icons', True):
                    action.setIcon(self._blank_icon)
                    self._deferred_icons.append((action, icon_path))
                else:
                    action.setIcon(QIcon(icon_path))
            if fit: self.fit_group.addAction(action)
            return action

        # Map all actions and icons exactly as they are needed for layout
        from CONFIGURATION import Icons
        self.left = attach_act("Previous", Icons.LEFT)
        self.right = attach_act("Next", Icons.RIGHT)

        self.flip_v_act = attach_act("Flip Vertically", Icons.FLIP_V)
        self.flip_h_act = attach_act("Flip Horizontally", Icons.FLIP_H)

        self.rotateL_act = attach_act("Rotate Left", Icons.ROTATE_L)
        self.rotateR_act = attach_act("Rotate Right", Icons.ROTATE_R)

        self.fit_act = attach_act("Scale to fit", Icons.FIT, fit=True)
        self.lock_zoom_act = attach_act("Scale to ratio", Icons.LOCK_ZOOM, fit=True)
        self.fill_act = attach_act("Scale to fill", Icons.FILL, fit=True)

        self.explorer_act = attach_act("Explorer", Icons.EXPLORER)
        self.gallery_act = attach_act("Gallery", Icons.GALLERY)
        self.destinations_act = attach_act("Destinations", Icons.DESTINATIONS)

        self.search_act = attach_act("Destination Search", Icons.SEARCH)

        self.stats_act = attach_act("Stats", Icons.INFO)
        self.frameless_act = attach_act("Frameless", Icons.FRAMELESS)

        self.trash_act = attach_act("Trash", Icons.TRASH)
        self.open_act = attach_act("Open", Icons.OPEN)
        self.settings_act = attach_act("Settings", Icons.SETTINGS)
        self.toggle_toolbar_act = attach_act("Toolbar", Icons.TOOLBAR)
        self.exit_act = attach_act("Exit", Icons.EXIT)

    def _build_layout(self):
        left_spacer, right_spacer = QWidget(), QWidget()
        for sp in (left_spacer, right_spacer): sp.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        left_spacer.setMinimumWidth(25)

        self.addWidget(left_spacer)
        self.addActions([self.left, self.right]); self.addSeparator()
        self.addActions([self.flip_v_act, self.flip_h_act]); self.addSeparator()
        self.addActions([self.rotateL_act, self.rotateR_act]); self.addSeparator()
        self.addActions([self.fit_act, self.lock_zoom_act, self.fill_act]); self.addSeparator()
        self.addActions([self.explorer_act, self.gallery_act, self.destinations_act]); self.addSeparator()
        self.addActions([self.search_act]); self.addSeparator()
        self.addActions([self.stats_act, self.frameless_act]); self.addSeparator()
        self.addActions([self.trash_act])
        self.addWidget(right_spacer)
        self.addActions([self.open_act])
        self.addActions([self.settings_act])
        self.exit_sep = self.addSeparator()
        self.addActions([self.exit_act])
        visible = self.settings.value("frameless", False, type=bool)
        self.exit_sep.setVisible(visible)
        self.exit_act.setVisible(visible)

    def load_deferred_icons(self):
        for action, icon_path in self._deferred_icons: action.setIcon(QIcon(icon_path))
        self._deferred_icons.clear()

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        menu.setStyleSheet(self.styleSheet())
        for act in [self.flip_v_act, self.flip_h_act, None, self.fit_act, self.lock_zoom_act, self.fill_act, None, self.explorer_act, self.gallery_act, self.destinations_act, None, self.stats_act, self.frameless_act, None, self.trash_act, None, self.settings_act, self.toggle_toolbar_act, None, self.exit_act]:
            if act is None: menu.addSeparator()
            else: menu.addAction(act)
        menu.exec(event.globalPos())

    def mousePressEvent(self, event): self.mixin_mousePressEvent(event)
    def mouseMoveEvent(self, event): self.mixin_mouseMoveEvent(event)
    def mouseReleaseEvent(self, event): self.mixin_mouseReleaseEvent(event)
