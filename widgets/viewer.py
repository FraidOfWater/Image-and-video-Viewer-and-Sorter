import os, collections
from PyQt6.QtCore import Qt, QObject, pyqtSignal, pyqtSlot, QTimer, QThreadPool, QRunnable, QUrl, QSizeF, QLoggingCategory, qInstallMessageHandler, QtMsgType, QMimeData, QByteArray, QEvent, QPointF
from PyQt6.QtWidgets import QGraphicsView, QGraphicsScene, QGraphicsPixmapItem, QWidget, QFrame, QLabel, QMenu, QVBoxLayout, QApplication
from PyQt6.QtGui import QPixmap, QImage, QImageReader, QPainter, QColor, QMovie, QDrag, QMouseEvent
import CONFIGURATION

QLoggingCategory.setFilterRules("qt.multimedia*=false\nqt.multimedia.ffmpeg*=false")

def suppress_ffmpeg_warnings(msg_type, context, message):
    if "wildcard call disconnects from destroyed signal of QFFmpeg" in message: return
    mapping = {QtMsgType.QtDebugMsg: "Debug", QtMsgType.QtInfoMsg: "Info", QtMsgType.QtWarningMsg: "Warning", QtMsgType.QtCriticalMsg: "Critical", QtMsgType.QtFatalMsg: "Fatal"}
    if msg_type in mapping: print(f"{mapping[msg_type]}: {message}")

qInstallMessageHandler(suppress_ffmpeg_warnings)

use_mipmaps = True

class MockMetadata:
    def __init__(self, filepath, pixmap=None):
        self.full_path, self.name = filepath, os.path.basename(filepath)
        try: self.size = MockMetadata.format_size(os.path.getsize(filepath))
        except: self.size = "0 Bytes"
        self.res = "0x0"
        self.length = "1"
        
    def get_res(self, pixmap=None, qsize=None):
        if pixmap is None and qsize is None: return
        if pixmap and not pixmap.isNull(): w, h = pixmap.width(), pixmap.height()
        elif qsize and qsize.isValid(): w, h = qsize.width(), qsize.height()
        else: w, h = -1, -1
        self.res = f"{w:.0f}x{h:.0f}" if w != -1 else "0x0"
    
    @staticmethod
    def format_size(b):
        for unit in ['Bytes', 'KB', 'MB', 'GB']:
            if b < 1024.0: return f"{int(b)} Bytes" if unit == 'Bytes' else f"{b:.1f} {unit}"
            b /= 1024.0
        return f"{b:.1f} TB"
    
class ImageLoadSignals(QObject):
    loaded = pyqtSignal(str, object)

class ImageLoadWorker(QRunnable):
    def __init__(self, file_path, signals, generation, get_generation_cb):
        super().__init__()
        self.file_path = os.path.abspath(file_path)
        self.signals = signals
        self.generation = generation
        self.get_generation_cb = get_generation_cb

    def run(self):
        result = None
        try:
            if self.generation != self.get_generation_cb(): return
            is_unsupported_by_qt = self.file_path.endswith(CONFIGURATION.Paths.PIL_EXTENSIONS)

            if not is_unsupported_by_qt:
                reader = QImageReader(self.file_path)
                reader.setAutoTransform(True)
                image = reader.read()

            if is_unsupported_by_qt or image.isNull():
                from PIL import Image, ImageOps
                try:
                    pil_img = Image.open(self.file_path)
                    
                    # Match Qt's setAutoTransform(True) for EXIF rotation
                    pil_img = ImageOps.exif_transpose(pil_img)
                    
                    # Force RGBA so we have predictable byte sizing
                    if pil_img.mode != "RGBA":
                        pil_img = pil_img.convert("RGBA")
                        
                    data = pil_img.tobytes("raw", "RGBA")
                    
                    # IMPORTANT: .copy() is required! 
                    # Otherwise, the 'data' byte array gets garbage collected 
                    # when this function exits, causing random segfaults.
                    image = QImage(
                        data, 
                        pil_img.width, 
                        pil_img.height, 
                        QImage.Format.Format_RGBA8888  # Use QImage.Format.Format_RGBA8888 for PyQt6/PySide6
                    ).copy()
                    
                except Exception as pil_e:
                    print(f"PIL fallback failed for {self.file_path}: {pil_e}")
                    result = None
                    return
    
            if not image.isNull():
                global use_mipmaps
                if use_mipmaps:
                    result = [image]
                    curr = image
                    while curr.width() > 256 and curr.height() > 256:
                        curr = curr.scaled(
                            curr.width() // 2, curr.height() // 2,
                            Qt.AspectRatioMode.IgnoreAspectRatio, 
                            Qt.TransformationMode.SmoothTransformation
                        )
                        result.append(curr)
                else:
                    result = image

        except Exception as e:
            print("Image loader errored:", e)
        finally:
            if result is None:
                self.signals.loaded.emit(self.file_path, None)
            else:
                self.signals.loaded.emit(self.file_path, result)

class ViewerWidget(QGraphicsView):
    MAX_CACHE_SIZE = 9
    ORIGIN = "VIEWER"

    def __init__(self, file_manager, save):
        super().__init__()
        self.mipmaps = []
        global use_mipmaps
        use_mipmaps = save.value("mipmapping", True, type=bool)
        self.current_lod = 0
        self.metadata = None
        self.fm, self.save = file_manager, save
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self.show_context_menu)

        self._volume_save_timer = QTimer(self)
        self._volume_save_timer.setSingleShot(True)
        self._volume_save_timer.setInterval(400)
        self._volume_save_timer.timeout.connect(
            lambda: self.save.setValue("volume", self.volume)
        )
        
        self.image_item, self.movie, self.duration, self.volume = None, None, 0, self.save.value("volume", 1.0, type=float)
        self.is_video = False
        self.zoom_factor, self.current_rotation = 1.0, 0
        self.is_flipped_horizontally = self.is_flipped_vertically = False
        self.media_player, self.audio_output, self.video_controls, self.stats_panel = None, None, None, None
        self.current_image_path = ""

        self.scene = QGraphicsScene(self)
        self.setScene(self.scene)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setBackgroundBrush(Qt.GlobalColor.transparent)
        self.viewport().setStyleSheet("background: transparent;")

        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setAcceptDrops(True)
        enabled = self.save.value("antialiasing", False, type=bool)
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, enabled)
        self.setRenderHint(QPainter.RenderHint.Antialiasing, enabled)

        self.thread_pool = QThreadPool(self)
        self.thread_pool.setMaxThreadCount(3)
        self.signals = ImageLoadSignals()
        self.signals.loaded.connect(self.on_image_loaded)

        self.cache, self.pending_loads = collections.OrderedDict(), {}
        self.generation = 0
        self.fm.active_changed.connect(self.load_active_image)
        self.fm.load_neighbours.connect(self.preload_neighbours)

        self._loading_label = QLabel("Loading...", self.viewport())
        self._loading_label.setStyleSheet(
            "color: #888888; background: transparent; font-size: 14px; padding: 8px;"
        )
        self._loading_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._loading_label.hide()

        # Replace single thread_pool setup with two pools + debounce timer
        self.active_pool = QThreadPool(self)
        self.active_pool.setMaxThreadCount(2)

        self.preload_pool = QThreadPool(self)
        self.preload_pool.setMaxThreadCount(2)

        self._preload_timer = QTimer(self)
        self._preload_timer.setSingleShot(True)
        self._preload_timer.setInterval(40)
        self._pending_preload_index = None
        self._preload_timer.timeout.connect(self._flush_preload_neighbours)

        self._video_gen = 0
        self._pending_video_path = None
        self._video_load_timer = QTimer(self)
        self._video_load_timer.setSingleShot(True)
        self._video_load_timer.setInterval(40)
        self._video_load_timer.timeout.connect(self._commit_video_load)

        def helper1():
            text_item = self.scene.addText("Ctrl+O")
            text_item.setDefaultTextColor(QColor("#FCFAFA"))

        QTimer.singleShot(0, helper1)

    def _set_loading_overlay(self, visible: bool):
        if not hasattr(self, "_loading_label"):
            return
        if visible:
            self._loading_label.adjustSize()
            vp = self.viewport().rect()
            self._loading_label.move(
                max(0, (vp.width() - self._loading_label.width()) // 2),
                max(0, (vp.height() - self._loading_label.height()) // 2),
            )
            self._loading_label.show()
            self._loading_label.raise_()
        else:
            self._loading_label.hide()
            
    def update_stats(self):
        if self.metadata is None: return
        index = 0 if self.fm.active_index == -1 else self.fm.active_index
        self.window().setWindowTitle(f"{self.metadata.name}   |  {index+1}/{len(self.fm.image_files)}  |  {self.metadata.res}   |  {self.metadata.size}")
        if self.stats_panel: self.stats_panel.update_stats(self.metadata)

    def update_res(self, pixmap=None, qsize=None):
        if self.metadata is None: return
        if pixmap is None and qsize is None: return
        self.metadata.get_res(pixmap or qsize)
        index = 0 if self.fm.active_index == -1 else self.fm.active_index
        self.window().setWindowTitle(f"{self.metadata.name}   |  {index+1}/{len(self.fm.image_files)}  |  {self.metadata.res}   |  {self.metadata.size}")
        if self.stats_panel: self.stats_panel.update_res(self.metadata)

    def _detach_video_item(self):
        item = self.image_item
        from PyQt6.QtMultimediaWidgets import QGraphicsVideoItem
        if isinstance(item, QGraphicsVideoItem):
            try:
                item.nativeSizeChanged.disconnect(self._on_video_native_size_changed)
            except (RuntimeError, TypeError):
                pass
        if self.media_player is not None:
            try:
                self.media_player.stop()
                self.media_player.setVideoOutput(None)
                self.media_player.setSource(QUrl())
            except RuntimeError:
                pass
        self.image_item = None

    def _commit_video_load(self):
        file_path = self._pending_video_path
        if not file_path or not self.is_video or self.current_image_path != os.path.abspath(file_path):
            return
        self._init_media_player()
        self._detach_video_item()
        self.scene.clear()

        from PyQt6.QtMultimediaWidgets import QGraphicsVideoItem
        video_item = QGraphicsVideoItem()
        self.scene.addItem(video_item)
        self.image_item = video_item
        video_item.nativeSizeChanged.connect(self._on_video_native_size_changed)
        self.media_player.setVideoOutput(video_item)
        self.media_player.setSource(QUrl.fromLocalFile(file_path))
        self.set_fit_mode()
        self.media_player.setLoops(self.media_player.Loops.Infinite)
        self.media_player.play()
        self._get_video_controls()

    def update_lod(self, effective_scale):
        """Swaps the pixmap to the appropriate Level of Detail (mipmap) based on scale."""
        if not getattr(self, 'mipmaps', None) or not isinstance(self.image_item, QGraphicsPixmapItem):
            return

        if effective_scale > 0:
            import math
            # -math.log2(0.5) = 1 (LOD 1), -math.log2(0.25) = 2 (LOD 2)
            lod = max(0, math.floor(-math.log2(effective_scale)))
            lod = min(lod, len(self.mipmaps) - 1)
        else:
            lod = len(self.mipmaps) - 1

        if getattr(self, 'current_lod', -1) != lod:
            self.current_lod = lod
            self.image_item.setPixmap(self.mipmaps[lod])
            # Scale the item UP internally so its scene bounding box always matches the original 1:1 image size
            self.image_item.setScale(2 ** lod)

    def _auto_hide_controls(self):
        if self.video_controls and self.video_controls.isVisible():
            # Keep controls visible if user is interacting with sliders/buttons
            if not self.video_controls.underMouse():
                self.video_controls.hide()

    def _check_controls_proximity(self, pos):
        if not self.video_controls or not self.media_player or self.media_player.source().isEmpty(): return

        activation_height = 30

        # Zone spanning the full width across the bottom of the viewer
        view_rect = self.viewport().rect()
        proximity_zone = view_rect.adjusted(0, view_rect.height() - activation_height, 0, 0)

        if proximity_zone.contains(pos):
            if not self.video_controls.isVisible():
                self.video_controls.show()
        else:
            if self.video_controls.isVisible() and not self.video_controls.underMouse():
                self.video_controls.hide()

    def leaveEvent(self, event):
        """Triggers when the mouse leaves the ViewerWidget or application bounds."""
        if self.video_controls and self.video_controls.isVisible():
            # Avoid hiding if a slider is actively being dragged or clicked
            if not self.video_controls.underMouse():
                self.video_controls.hide()
        super().leaveEvent(event)
                
    def _get_video_controls(self):
        if self.video_controls is None:
            from widgets.video_controls import VideoControlPanel
            self.video_controls = VideoControlPanel(self)
            self.video_controls.play_btn.pressed.connect(self.toggle_playback)
            self.video_controls.hide()
            if self.layout() is None:
                layout = QVBoxLayout(self)
                layout.setContentsMargins(0, 0, 0, 0)
                layout.setAlignment(Qt.AlignmentFlag.AlignBottom)
            self.layout().addWidget(self.video_controls)
        return self.video_controls

    def _set_volume(self, value: float):
        self.volume = max(0.0, min(1.0, value))
        if self.audio_output is not None:
            self.audio_output.setVolume(self.volume)

    def _init_media_player(self):
        if self.media_player is not None: return
        from PyQt6.QtMultimedia import QMediaPlayer, QAudioOutput
        self.media_player, self.audio_output = QMediaPlayer(), QAudioOutput()
        self.audio_output.setVolume(self.volume)
        self.media_player.setAudioOutput(self.audio_output)

        vc = self._get_video_controls()
        vc.deferred_slider(self.volume, self._set_volume, self.save)

        vc.timeline.sliderMoved.connect(self.media_player.setPosition)
        self.media_player.playbackStateChanged.connect(
            lambda state: vc.play_btn.setIcon(vc.pause_icon if state == self.media_player.PlaybackState.PlayingState else vc.play_icon)
        )
        def helper(dur):
            self.duration = dur
            if self.stats_panel:
                self.stats_panel.update_time(duration=dur)
        def helper2(pos):
            if self.stats_panel:
                self.stats_panel.update_time(duration=self.duration, pos=pos)

        self.media_player.durationChanged.connect(lambda dur: (helper(dur), vc.timeline.setMaximum(dur), vc.timeline.setValue(0)) if dur > 0 else vc.hide())
        self.media_player.positionChanged.connect(lambda pos: (helper2(pos), vc.timeline.setValue(pos) if not vc.timeline.isSliderDown() else None))

    def _release_movie_handle(self, keep_frame: bool = False):
        """Stops and detaches QMovie so Windows drops its file handle; optionally returns a frame."""
        snapshot = None
        if self.movie is not None:
            movie = self.movie
            self.movie = None
            frame_pix = movie.currentPixmap() if keep_frame else None
            snapshot = {
                "movie_path": movie.fileName(),
                "movie_frame": movie.currentFrameNumber(),
                "frame_pix": frame_pix if (frame_pix and not frame_pix.isNull()) else None,
            }
            try:
                movie.stop()
                movie.setFileName("")
            except RuntimeError:
                pass
            if self.scene is not None:
                for item in self.scene.items():
                    widget = item.widget() if hasattr(item, "widget") else None
                    if widget is not None:
                        for lbl in widget.findChildren(QLabel):
                            lbl.setMovie(None)
            movie.deleteLater()
        return snapshot

    def _cleanup_media(self, clear_source=True, clear_output=True, freeze=False):
        self.current_rotation, self.is_flipped_horizontally, self.is_flipped_vertically, self.duration = 0, False, False, 0

        freeze_pix = None
        if freeze:
            if isinstance(self.image_item, QGraphicsPixmapItem) and not self.image_item.pixmap().isNull():
                freeze_pix = self.image_item.pixmap()
            elif self.mipmaps and not self.mipmaps[0].isNull():
                freeze_pix = self.mipmaps[0]

        movie_snap = self._release_movie_handle(keep_frame=freeze and freeze_pix is None)
        if freeze and freeze_pix is None and movie_snap and movie_snap.get("frame_pix") is not None:
            freeze_pix = movie_snap["frame_pix"]

        if self.media_player:
            if not freeze and self.media_player.playbackState() != self.media_player.PlaybackState.StoppedState:
                self.media_player.stop()
            if clear_output:
                self.media_player.setVideoOutput(None)
            if clear_source:
                self.media_player.setSource(QUrl())
            self.image_item = None

        if freeze and freeze_pix is not None and self.scene is not None:
            self.scene.clear()
            freeze_item = QGraphicsPixmapItem(freeze_pix)
            self.scene.addItem(freeze_item)
            self.image_item = freeze_item
            self.apply_fit_mode()

        if self.video_controls:
            self.video_controls.hide()

    def _freeze_for_drag_out(self):
        snapshot = {
            "was_video": self.is_video,
            "was_playing": False,
            "position_ms": 0,
            "source": QUrl(),
            "movie_was_running": False,
            "froze_movie": False,
            "movie_path": "",
            "movie_frame": 0,
            "freeze_item": None,
        }

        if self.movie is not None:
            snapshot["movie_was_running"] = (self.movie.state() == QMovie.MovieState.Running)
            snapshot["froze_movie"] = True
            movie_snap = self._release_movie_handle(keep_frame=True)
            frame_pix = None
            if movie_snap:
                snapshot["movie_path"] = movie_snap.get("movie_path", "")
                snapshot["movie_frame"] = movie_snap.get("movie_frame", 0)
                frame_pix = movie_snap.get("frame_pix")

            self._cleanup_media(clear_source=True, clear_output=True, freeze=False)
            if frame_pix and not frame_pix.isNull():
                self.scene.clear()
                freeze_item = QGraphicsPixmapItem(frame_pix)
                self.scene.addItem(freeze_item)
                self.image_item = freeze_item
                snapshot["freeze_item"] = freeze_item
                self.apply_fit_mode()
            return snapshot

        frame_pix = None
        if isinstance(self.image_item, QGraphicsPixmapItem) and not self.image_item.pixmap().isNull():
            frame_pix = self.image_item.pixmap()
        elif self.mipmaps and not self.mipmaps[0].isNull():
            frame_pix = self.mipmaps[0]

        if self.media_player is not None:
            snapshot["was_playing"] = (
                self.media_player.playbackState() == self.media_player.PlaybackState.PlayingState
            )
            snapshot["position_ms"] = self.media_player.position()
            snapshot["source"] = self.media_player.source()
            if frame_pix is None:
                sink = self.media_player.videoSink()
                if sink is not None:
                    vframe = sink.videoFrame()
                    if vframe.isValid():
                        qimg = vframe.toImage()
                        if not qimg.isNull():
                            frame_pix = QPixmap.fromImage(qimg)

        if (frame_pix is None or frame_pix.isNull()) and self.current_image_path:
            thumb_cache = getattr(self.fm, "thumbnail_cache", {}) or {}
            cached = thumb_cache.get(self.current_image_path)
            if cached and cached[0] and not cached[0].isNull():
                frame_pix = cached[0]

        self._cleanup_media(clear_source=True, clear_output=True, freeze=False)

        if frame_pix and not frame_pix.isNull():
            self.scene.clear()
            freeze_item = QGraphicsPixmapItem(frame_pix)
            self.scene.addItem(freeze_item)
            self.image_item = freeze_item
            snapshot["freeze_item"] = freeze_item
            self.apply_fit_mode()

        return snapshot

    def _thaw_after_drag_out(self, snapshot):
        active_path = os.path.abspath(self.current_image_path) if self.current_image_path else ""
        if not active_path or not os.path.exists(active_path):
            freeze_item = snapshot.get("freeze_item")
            if freeze_item is not None and freeze_item.scene() is self.scene:
                self.scene.removeItem(freeze_item)
            return

        if snapshot.get("was_video") and not snapshot["source"].isEmpty():
            self._init_media_player()
            self._detach_video_item()
            self.scene.clear()

            from PyQt6.QtMultimediaWidgets import QGraphicsVideoItem
            from PyQt6.QtMultimedia import QMediaPlayer

            video_item = QGraphicsVideoItem()
            self.scene.addItem(video_item)
            self.image_item = video_item
            video_item.nativeSizeChanged.connect(self._on_video_native_size_changed)

            target_pos = snapshot.get("position_ms", 0)
            should_play = snapshot.get("was_playing", False)

            def _on_status(status):
                if status in (
                    QMediaPlayer.MediaStatus.LoadedMedia,
                    QMediaPlayer.MediaStatus.BufferedMedia,
                ):
                    try:
                        self.media_player.mediaStatusChanged.disconnect(_on_status)
                    except (RuntimeError, TypeError):
                        pass
                    if target_pos > 0:
                        self.media_player.setPosition(target_pos)
                    if should_play:
                        self.media_player.play()

            try:
                self.media_player.mediaStatusChanged.disconnect()
            except Exception:
                pass
            self.media_player.mediaStatusChanged.connect(_on_status)

            self.media_player.setVideoOutput(video_item)
            self.media_player.setSource(snapshot["source"])
            self.set_fit_mode()
            self._get_video_controls()
            return

        if snapshot.get("froze_movie"):
            movie_path = snapshot.get("movie_path") or active_path
            if not movie_path or not os.path.exists(movie_path):
                self._release_movie_handle()
                self.scene.clear()
                self.image_item = None
                return

            self._release_movie_handle()
            self.scene.clear()
            self.movie = QMovie(movie_path)
            self.movie.setCacheMode(QMovie.CacheMode.CacheAll)
            self.movie.frameChanged.connect(self._frame_changed)

            proxy_widget = QWidget()
            proxy_widget.setStyleSheet("background: transparent;")
            proxy_layout = QVBoxLayout(proxy_widget)
            proxy_layout.setContentsMargins(0, 0, 0, 0)

            movie_label = QLabel()
            movie_label.setMovie(self.movie)
            movie_label.setStyleSheet("background: transparent;")
            proxy_layout.addWidget(movie_label)

            self.image_item = self.scene.addWidget(proxy_widget)
            reader = QImageReader(movie_path)
            try:
                movie_size = reader.size()
                if movie_size.isValid():
                    proxy_widget.resize(movie_size)
                    self.scene.setSceneRect(0, 0, movie_size.width(), movie_size.height())
            finally:
                del reader

            target_frame = snapshot.get("movie_frame", 0)
            if target_frame > 0:
                self.movie.jumpToFrame(target_frame)
            if snapshot.get("movie_was_running"):
                self.movie.start()
            else:
                self.movie.setPaused(True)
            self.apply_fit_mode()
            return
            
    def _on_video_native_size_changed(self, size):
        QTimer.singleShot(0, lambda: self.update_res(qsize=size))
        if not size.isValid() or self.image_item is None: return
        self.image_item.setSize(QSizeF(size))
        self.scene.setSceneRect(0, 0, size.width(), size.height())
        self.apply_fit_mode()

    def load_active_image(self, index):
        self._set_loading_overlay(False)
        if index is not None:
            if index == -1 or not self.fm.image_files:
                self.scene.clear()
                self.current_image_path = ""
                return
            self.current_image_path = os.path.abspath(self.fm.image_files[index].path)

        self.generation += 1
        file_path = self.current_image_path
        ext = os.path.splitext(file_path)[1].lower()
        if not ext in CONFIGURATION.Paths.VALID_EXTENSIONS: return
        is_video = ext in CONFIGURATION.Paths.VIDEO_EXTENSIONS
        self.is_video = is_video
        self._cleanup_media(clear_source=not is_video, clear_output=not is_video)

        self.save.setValue("previous_location", file_path)

        self.metadata = MockMetadata(file_path)
        QTimer.singleShot(0, self.update_stats)

        if is_video:
            if self.media_player is not None and self.media_player.error() != self.media_player.Error.NoError:
                self._detach_video_item()
            self.movie = None
            self.mipmaps = []
            self.current_lod = -1
            self.scene.clear()
            self.image_item = None
            self._detach_video_item()

            self._video_gen = self.generation
            self._pending_video_path = file_path
            self._video_load_timer.start()
            return

        elif ext in CONFIGURATION.Paths.QMOVIE_EXTENSIONS:
            reader = None
            try:
                reader = QImageReader(file_path)
                if reader.supportsAnimation() and reader.imageCount() > 1:
                    self.scene.clear()
                    self.movie = QMovie(file_path)
                    self.movie.setCacheMode(QMovie.CacheMode.CacheAll)
                    self.movie.frameChanged.connect(self._frame_changed)

                    proxy_widget = QWidget()
                    proxy_widget.setStyleSheet("background: transparent;")
                    proxy_layout = QVBoxLayout(proxy_widget)
                    proxy_layout.setContentsMargins(0, 0, 0, 0)

                    movie_label = QLabel()
                    movie_label.setMovie(self.movie)
                    movie_label.setStyleSheet("background: transparent;")
                    proxy_layout.addWidget(movie_label)

                    self.image_item = self.scene.addWidget(proxy_widget)
                    movie_size = reader.size()
                    proxy_widget.resize(movie_size)
                    self.scene.setSceneRect(0, 0, movie_size.width(), movie_size.height())
                    self.movie.start()

                    def helper():
                        if self.movie:
                            self.update_res(self.movie.currentPixmap())
                    QTimer.singleShot(0, helper)

                    self.apply_fit_mode()
                    return
            except Exception as e:
                print("GIF load error:", e)
            finally: del reader
        elif ext in CONFIGURATION.Paths.PIL_EXTENSIONS:
            "Convert to QImage and QPixmap, should be able to make avif work too."

        if file_path in self.cache:
            self.cache.move_to_end(file_path)
            self.display_image(file_path, self.cache[file_path])
        else:
            placeholder_set = False
            thumb_cache = getattr(self.fm, 'thumbnail_cache', {})
            if thumb_cache and file_path in thumb_cache:
                thumb, orig_size = thumb_cache[file_path]
                if thumb and not thumb.isNull() and orig_size.isValid():
                    self.display_image(file_path, thumb)
                    placeholder_set = True

            if not placeholder_set:
                self.scene.clear()
                self.image_item = None
                self.mipmaps = []
                self.current_lod = -1
                self.resetTransform()
                self.zoom_factor = 1.0
                self._set_loading_overlay(True)

            self.queue_load(file_path, priority=3000000)

        if index is not None: self.preload_neighbours(index)

    def display_image(self, file_path, pixmap_or_image_data, apply_fit=True):
        self._set_loading_overlay(False)
        if self.current_image_path != file_path: return
        self.scene.clear()
        global use_mipmaps
        
        # Safely isolate the base image in case a list was passed from the cache
        base_image_data = pixmap_or_image_data[0] if isinstance(pixmap_or_image_data, list) else pixmap_or_image_data

        if use_mipmaps:
            self.mipmaps = []
            self.current_lod = 0

            # If it's our pre-computed list from the background worker
            if isinstance(pixmap_or_image_data, list):
                for img in pixmap_or_image_data:
                    self.mipmaps.append(QPixmap.fromImage(img))
            
            # Fallback for cached thumbnails (single QImage or QPixmap)
            else:
                pix = QPixmap.fromImage(base_image_data) if isinstance(base_image_data, QImage) else base_image_data
                self.mipmaps.append(pix)
        else:
            # Safely use the base image regardless of what the cache provided
            pixmap = QPixmap.fromImage(base_image_data) if isinstance(base_image_data, QImage) else base_image_data

        if (not self.mipmaps[0].isNull() if use_mipmaps else not pixmap.isNull()):
            self.image_item = QGraphicsPixmapItem(self.mipmaps[0] if use_mipmaps else pixmap)
            enabled = self.save.value("antialiasing", False, type=bool)
            self.image_item.setTransformationMode(Qt.TransformationMode.SmoothTransformation if enabled else Qt.TransformationMode.FastTransformation)
            self.scene.addItem(self.image_item)
            
            if use_mipmaps: self.scene.setSceneRect(self.image_item.sceneBoundingRect())
            else: self.scene.setSceneRect(self.image_item.boundingRect())
            
            # --- THE FIX IS HERE ---
            if apply_fit:
                self.apply_fit_mode()
            else:
                # If we skipped fitting, manually trigger the LOD calculation
                # using the preserved view transform so the mipmap applies instantly!
                self.toggle_antialiasing() 
                
        else:
            text_item = self.scene.addText("Failed to load image.")
            text_item.setDefaultTextColor(QColor("#FCFAFA"))
            #text_item.setFont(QFont("Segoe UI", 16, QFont.Weight.Bold))

        QTimer.singleShot(0, lambda: self.update_res(self.mipmaps[0] if self.mipmaps else pixmap))

    def queue_load(self, file_path, priority=3000000, is_preload=False):
        norm = os.path.abspath(file_path)
        if not norm:
            return
        if is_preload and self.active_pool.activeThreadCount() >= self.active_pool.maxThreadCount():
            return
        if norm not in self.cache and norm not in self.pending_loads:
            self.pending_loads[norm] = True
            pool = self.preload_pool if is_preload else self.active_pool
            worker = ImageLoadWorker(
                file_path,
                self.signals,
                generation=self.generation,
                get_generation_cb=lambda: self.generation,
            )
            pool.start(worker, priority=priority)

    def preload_neighbours(self, index):
        self._pending_preload_index = index
        self._preload_timer.start()

    def _flush_preload_neighbours(self):
        index = self._pending_preload_index
        if index is None:
            return
        left, right = -1, 1
        if hasattr(self.fm.parent, "gallery_widget"):
            rows = self.fm.parent.gallery_widget.canvas.cross_capacity
            vertical = self.fm.parent.gallery_widget.canvas.orientation != Qt.Orientation.Horizontal
            style = "+"
            
            below, above = rows, -rows
            if style == "rect":
                left_edge = (index % rows) == 0
                right_edge = (index+1) % rows == 0
                below_row = (None if left_edge else below-1, None if right_edge else below+1)
                above_row = (None if left_edge else above-1, None if right_edge else above+1)
                order = (left, right, below, above) + below_row + above_row
                order = order if vertical else (below, above, right, left) + above_row + below_row
            elif style == "+":
                order = (left, right, below, above) if vertical else (below, above, right, left)
        else: order = (right, left)
        for offset in order:
            if offset is None:
                continue
            n_idx = index + offset
            if 0 <= n_idx < len(self.fm.image_files):
                ext = self.fm.image_files[n_idx].ext
                if ext not in CONFIGURATION.Paths.VIDEO_EXTENSIONS and ext not in CONFIGURATION.Paths.QMOVIE_EXTENSIONS:
                    self.queue_load(self.fm.image_files[n_idx].path, priority=2500000, is_preload=True)


    @pyqtSlot(str, object) # Update the decorator type
    def on_image_loaded(self, file_path, image_data):
        self.pending_loads.pop(file_path, None)

        # image_data could be None, a QImage, or a list of QImages
        is_invalid = image_data is None or (isinstance(image_data, QImage) and image_data.isNull()) or (isinstance(image_data, list) and not image_data)
        
        if is_invalid:
            if self.current_image_path == file_path:
                self.scene.clear()
                text_item = self.scene.addText("Failed to load full-size image.")
                text_item.setDefaultTextColor(QColor("#FCFAFA"))
            return

        self.cache[file_path] = image_data

        while len(self.cache) > self.MAX_CACHE_SIZE:
            self.cache.popitem(last=False)

        if self.current_image_path == file_path:
            self.display_image(file_path, image_data)

    def resizeEvent(self, event): 
        super().resizeEvent(event)
        self.apply_fit_mode()
        if self._loading_label.isVisible(): self._set_loading_overlay(True)

    def dragEnterEvent(self, event): self.window().dragEnterEvent(event)
    def dragMoveEvent(self, event): self.window().dragMoveEvent(event)
    def dropEvent(self, event): self.window().dropEvent(event)

    def set_fit_mode(self):
        self.zoom_factor = 1.0
        self.apply_fit_mode()

    def apply_fit_mode(self):
        if not self.image_item: return
        self.resetTransform()
        if self.is_flipped_horizontally: self.scale(-1, 1)
        if self.is_flipped_vertically: self.scale(1, -1)
        if self.current_rotation != 0: self.rotate(self.current_rotation)

        view_w, view_h = float(self.viewport().width()), float(self.viewport().height())
        global use_mipmaps
        try:
            if use_mipmaps: bounds = self.image_item.sceneBoundingRect()
            else: bounds = self.image_item.boundingRect()
        except Exception as e: print(e); return
        img_w, img_h = (bounds.width(), bounds.height()) if self.current_rotation % 180 == 0 else (bounds.height(), bounds.width())
        if img_w == 0 or img_h == 0: return

        scale_x, scale_y = view_w / img_w, view_h / img_h
        fit_mode = self.save.value("fit_mode", "fit")
        match fit_mode:
            case "fit":
                scale = min(scale_x, scale_y)
                self.scale(scale, scale)
                self.centerOn(bounds.center())
                self.zoom_factor = 1.0
            case 'ratio':
                total_scale = min(scale_x, scale_y) * self.zoom_factor
                self.scale(total_scale, total_scale)
            case 'fill':
                scale = max(scale_x, scale_y) * 1.002
                self.scale(scale, scale)
                self.centerOn(bounds.center())
                self.zoom_factor = 1.0

        # Update antialiasing after transformations are applied
        self.toggle_antialiasing()
    def flip_horizontal(self): self.is_flipped_horizontally = not self.is_flipped_horizontally; self.apply_fit_mode()
    def flip_vertical(self): self.is_flipped_vertically = not self.is_flipped_vertically; self.apply_fit_mode()
    def rotate_view(self, angle_delta): self.current_rotation = (self.current_rotation + angle_delta) % 360; self.apply_fit_mode()

    def toggle_playback(self):
        if self.movie and self.movie.isValid():
            self.movie.setPaused(self.movie.state() == QMovie.MovieState.Running)
            return 
        if self.media_player and self.media_player.playbackState() != self.media_player.PlaybackState.StoppedState:
            state = self.media_player.playbackState()
            if state == self.media_player.PlaybackState.PlayingState: self.media_player.pause()
            elif state == self.media_player.PlaybackState.PausedState: self.media_player.play()

    def step_movie_frame(self, direction: int):
        if self.movie and self.movie.isValid() and self.movie.state() == QMovie.MovieState.Paused:
            total = self.movie.frameCount()
            if total > 1:
                self.movie.jumpToFrame((self.movie.currentFrameNumber() + direction) % total)
        else: self.toggle_playback()
    
    def _frame_changed(self, frame_number):
        if self.movie and self.stats_panel: self.stats_panel.update_frames(f"{frame_number + 1}/{self.movie.frameCount()}")

    def reset_view(self):
        self.current_rotation, self.is_flipped_horizontally, self.is_flipped_vertically = 0, False, False
        self.set_fit_mode()

    def _is_zoomed_in(self) -> bool:
        """Returns True if the user has zoomed in past the fitted view."""
        if getattr(self, "zoom_factor", 1.0) > 1.01:
            return True
        if self.image_item and self.save.value("fit_mode", "fit") == "ratio":
            import math
            t = self.transform()
            effective_scale = math.hypot(t.m11(), t.m12())
            view_w, view_h = float(self.viewport().width()), float(self.viewport().height())
            bounds = self.image_item.sceneBoundingRect() if use_mipmaps else self.image_item.boundingRect()
            img_w, img_h = (bounds.width(), bounds.height()) if self.current_rotation % 180 == 0 else (bounds.height(), bounds.width())
            if img_w > 0 and img_h > 0:
                fit_scale = min(view_w / img_w, view_h / img_h)
                return effective_scale > fit_scale * 1.01
        return False
    
    def show_context_menu(self, position):
        if not self.current_image_path: return
        menu = QMenu(self)

        open_act = menu.addAction("Open in Explorer")
        menu.addSeparator()
        copy_path_act, copy_act, cut_act = menu.addAction("Copy Path"), menu.addAction("Copy"), menu.addAction("Cut")
        menu.addSeparator()
        rename_act = menu.addAction("Rename")
        menu.addSeparator()
        trash_act = menu.addAction("Trash")

        action = menu.exec(self.mapToGlobal(position))
        indexes = {self.fm.active_index}
        if action == open_act: self.fm.open_in_explorer(indexes)
        elif action == copy_path_act: self.fm.copy_paths_to_clipboard(indexes)
        elif action == copy_act: self.fm.copy_to_clipboard(indexes, cut=False)
        elif action == cut_act: self.fm.copy_to_clipboard(indexes, cut=True)
        elif action == rename_act: self.fm.rename(self.fm.active_index)
        elif action == trash_act: self.fm.trash()

    def adjust_volume(self, delta: float):
        new_volume = max(0.0, min(1.0, self.volume + delta))
        if abs(new_volume - self.volume) < 1e-6:
            return

        self.volume = new_volume
        if self.audio_output is not None:
            self.audio_output.setVolume(self.volume)

        if self.video_controls is not None and hasattr(self.video_controls, "volume_slider"):
            slider = self.video_controls.volume_slider
            slider.blockSignals(True)
            slider.setValue(round(self.volume * 100))
            slider.blockSignals(False)

        self._volume_save_timer.start()

    def wheelEvent(self, event):
        delta_y = event.angleDelta().y()
        if delta_y == 0:
            return

        modifiers = event.modifiers()
        zoom_in = delta_y > 0

        # Adjust video volume on plain scroll (or Alt+Scroll if you prefer)
        if self.is_video and modifiers == Qt.KeyboardModifier.NoModifier:
            # Standard mouse wheel notch is 120 units; ~5% per notch
            step = (delta_y / 120.0) * 0.05
            self.adjust_volume(step)
            event.accept()
            return

        if modifiers == Qt.KeyboardModifier.ControlModifier and not self.is_video:
            step = 15 if zoom_in else -15
            self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
            self.rotate(step)
            self.current_rotation = (self.current_rotation + step) % 360
            event.accept()
            return

        if (modifiers == Qt.KeyboardModifier.ControlModifier and self.is_video) or not self.is_video:
            factor = 1.15 if zoom_in else 1 / 1.15
            new_zoom = self.zoom_factor * factor
            if 0.001 < new_zoom < 100.0:
                self.zoom_factor = new_zoom
                self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
                self.scale(factor, factor)

                # Re-evaluate antialiasing for the new absolute scale
                self.toggle_antialiasing()

                event.accept()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            can_drag_out = (not self._is_zoomed_in()) and self._is_over_image(event.pos())
            if can_drag_out:
                self._drag_start_pos = event.pos()
                event.accept()
                return

            self._drag_start_pos = None

            win = self.window()
            if hasattr(win, "mixin_mousePressEvent"):
                if (event.modifiers() & Qt.KeyboardModifier.ShiftModifier):
                    win.mixin_mousePressEvent(event)
                    return

        super().mousePressEvent(event)
    
    def mouseReleaseEvent(self, event):
        self._cleanup_drag_states()
        super().mouseReleaseEvent(event)

    def _cleanup_drag_states(self):
        """Resets all local and window-mixin drag tracking states."""
        self._drag_start_pos = None
        win = self.window()
        if win:
            if hasattr(win, '_drag_pos'):
                win._drag_pos = None
            if hasattr(win, '_is_ctrl_resizing'):
                win._is_ctrl_resizing = False

    def mouseMoveEvent(self, event):
        self._check_controls_proximity(event.pos())

        # Safety check: If physical mouse buttons are released, clear stuck drag states
        if QApplication.mouseButtons() == Qt.MouseButton.NoButton:
            self._cleanup_drag_states()
            super().mouseMoveEvent(event)
            return

        can_drag_out = not self._is_zoomed_in()

        if can_drag_out and (event.buttons() & Qt.MouseButton.LeftButton) and getattr(self, '_drag_start_pos', None):
            if (event.pos() - self._drag_start_pos).manhattanLength() >= QApplication.startDragDistance():
                self._start_drag_out(event.pos())
                return

        win = self.window()
        if getattr(win, '_is_ctrl_resizing', False) or getattr(win, '_drag_pos', None) is not None:
            if hasattr(win, "mixin_mouseMoveEvent"):
                win.mixin_mouseMoveEvent(event)
                return

        super().mouseMoveEvent(event)

    def _is_internal_drag(self, event) -> bool:
        source = event.source()
        if source is None:
            return False
        return source is self or self.isAncestorOf(source) or source.window() is self.window()

    def dragEnterEvent(self, event):
        if self._is_internal_drag(event):
            event.ignore()
            return
        self.window().dragEnterEvent(event)

    def _is_over_image(self, pos):
        """Checks if a viewport coordinate is positioned directly over the active image/video item."""
        if not self.image_item:
            return False
        try:
            if not self.image_item.scene():
                return False
            # Map viewport position to local image coordinates
            scene_pos = self.mapToScene(pos)
            item_pos = self.image_item.mapFromScene(scene_pos)
            return self.image_item.contains(item_pos)
        except Exception:
            return False
        
    def _start_drag_out(self, current_pos=None):
        file_path = self.current_image_path
        if not file_path or not os.path.exists(file_path):
            return

        target_pos = self._drag_start_pos if self._drag_start_pos is not None else current_pos
        if target_pos is None:
            target_pos = self.rect().center()

        # Clear Qt's internal press state before starting a modal QDrag
        release_event = QMouseEvent(
            QEvent.Type.MouseButtonRelease,
            QPointF(target_pos),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(self, release_event)

        # Match GalleryCanvas: include selected items when appropriate
        mods = QApplication.keyboardModifiers()
        active_idx = self.fm.active_index
        selected = getattr(self.fm, "selected_indices", set())
        if selected and (
            mods & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
            or active_idx in selected
        ):
            paths = [
                os.path.abspath(self.fm.image_files[i].path)
                for i in selected
                if 0 <= i < len(self.fm.image_files)
            ]
        else: paths = [os.path.abspath(file_path)]

        drag = QDrag(self)
        mime_data = QMimeData()
        mime_data.setUrls([QUrl.fromLocalFile(p) for p in paths])
        drag.setMimeData(mime_data)

        if self.mipmaps and not self.mipmaps[0].isNull():
            drag.setPixmap(
                self.mipmaps[0].scaled(
                    64, 64,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )

        snapshot = self._freeze_for_drag_out()
        try:
            drop_action = drag.exec(Qt.DropAction.MoveAction | Qt.DropAction.CopyAction)
        finally:
            self._cleanup_drag_states()
            self._thaw_after_drag_out(snapshot)

        # Only reconcile items that actually disappeared from disk
        def reconcile():
            removed_any = False
            for p in paths:
                if not os.path.exists(p):
                    self.fm.remove_item(p)
                    removed_any = True
            if removed_any and self.current_image_path and not os.path.exists(self.current_image_path):
                self._cleanup_media()
        if drop_action == Qt.DropAction.MoveAction or any(not os.path.exists(p) for p in paths):
            reconcile()
            QTimer.singleShot(250, reconcile)

    def _reconcile_moved_paths(self, paths: list[str], drop_action: Qt.DropAction):
        def check():
            for p in paths:
                if drop_action == Qt.DropAction.MoveAction or not os.path.exists(p):
                    self.fm.remove_item(p)

        check()
        QTimer.singleShot(200, check)
        
    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            if self.is_video:
                self.toggle_playback()
            else:
                self.reset_view()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def toggle_antialiasing(self, enabled: bool = None) -> bool:
        if enabled is None:
            enabled = self.save.value("antialiasing", False, type=bool)

        t = self.transform()
        import math
        effective_scale = math.hypot(t.m11(), t.m12())
        if effective_scale > 1.0:
            enabled = False

        self.setRenderHint(QPainter.RenderHint.Antialiasing, enabled)
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, enabled)

        if isinstance(self.image_item, QGraphicsPixmapItem):
            mode = Qt.TransformationMode.SmoothTransformation if enabled else Qt.TransformationMode.FastTransformation
            self.image_item.setTransformationMode(mode)

        # Trigger mipmap swap based on the current scale
        global use_mipmaps
        if use_mipmaps:
            self.update_lod(effective_scale)

        self.viewport().update()
        return enabled

    def toggle_mipmapping(self, enabled):
        global use_mipmaps
        if use_mipmaps == enabled: return
        use_mipmaps = enabled
        
        # Instantly redraw the current image, passing apply_fit=False to preserve zoom
        if self.current_image_path in self.cache:
            self.display_image(self.current_image_path, self.cache[self.current_image_path], apply_fit=False)
