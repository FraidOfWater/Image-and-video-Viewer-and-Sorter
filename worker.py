from PyQt6.QtCore import Qt, QObject, pyqtSignal, pyqtSlot, QSize, QRunnable
from PyQt6.QtGui import QPixmap, QImage

import os
import CONFIGURATION

os.environ["QT_IMAGEIO_MAXALLOC"] = "700"

from widgets.exe_icons import load_embedded_icon_qimage, make_ext_placeholder_qimage, _load_largest_ico_from_disk

from PIL import Image, ImageOps


def _choose_pil_resample(orig_w: int, orig_h: int, target_w: int, target_h: int, pixel_art_max_dim: int = 256):
    if orig_w <= 0 or orig_h <= 0 or target_w <= 0 or target_h <= 0:
        return Image.Resampling.LANCZOS

    is_small_sprite = orig_w <= pixel_art_max_dim and orig_h <= pixel_art_max_dim
    exact_up = (target_w % orig_w == 0) and (target_h % orig_h == 0) and (target_w >= orig_w)
    exact_down = (orig_w % target_w == 0) and (orig_h % target_h == 0) and (orig_w >= target_w)

    if is_small_sprite or exact_up or exact_down:
        return Image.Resampling.NEAREST
    return Image.Resampling.LANCZOS

EXE_PATH = "Prototype.exe"  # or Path to your compiled exe


def _pil_to_qimage(pil_img) -> QImage:
    if pil_img.mode != "RGBA":
        pil_img = pil_img.convert("RGBA")
    data = pil_img.tobytes("raw", "RGBA")
    return QImage(
        data,
        pil_img.width,
        pil_img.height,
        pil_img.width * 4,
        QImage.Format.Format_RGBA8888,
    ).copy()


class ThumbnailSignals(QObject):
    loaded = pyqtSignal(str, QPixmap, int, QSize)
    cancelled = pyqtSignal(str)


class ThumbnailWorker(QRunnable):
    _FALLBACK_IMAGE_CACHE = {}
    def __init__(self, file_path: str, target_size: QSize, signals: ThumbnailSignals, is_valid_func, generation: int):
        super().__init__()
        self.file_path, self.target_size, self.signals, self.is_valid, self.generation = (
            file_path, target_size, signals, is_valid_func, generation
        )

    def get_fallback_image(self) -> QImage:
        ext = self.file_path.rsplit(".", 1)[-1].upper() if "." in self.file_path else "FILE"
        if ext not in ThumbnailWorker._FALLBACK_IMAGE_CACHE:
            master_img = None

            if f".{ext.lower()}" in CONFIGURATION.Paths.VIDEO_EXTENSIONS:
                ext = "MJPEG"
            if os.name == "nt":
                master_img = load_embedded_icon_qimage(EXE_PATH, ext)

            if master_img is None or master_img.isNull():
                icon_path = os.path.join(CONFIGURATION.Icons.EXT_THUMBNAILS_DIR, f"{ext}.ico")
                master_img = _load_largest_ico_from_disk(icon_path)

            if master_img is None or master_img.isNull():
                master_img = make_ext_placeholder_qimage(ext)

            ThumbnailWorker._FALLBACK_IMAGE_CACHE[ext] = master_img

        return ThumbnailWorker._FALLBACK_IMAGE_CACHE[ext].scaled(
            self.target_size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )

    @pyqtSlot()
    def run(self):
        if not self.is_valid(self.file_path):
            return self.signals.cancelled.emit(self.file_path)

        ext = os.path.splitext(self.file_path)[1].lower()
        image = QImage()
        orig_size = QSize(0, 0)

        if ext in CONFIGURATION.Paths.VIDEO_EXTENSIONS:
            try:
                import av
                with av.open(self.file_path) as container:
                    if container.streams.video:
                        stream = container.streams.video[0]
                        stream.cctx.thread_count = 0
                        target_sec = 1.5
                        if stream.duration and stream.time_base:
                            dur = float(stream.duration * stream.time_base)
                            if dur < target_sec:
                                target_sec = dur * 0.1
                        try:
                            container.seek(int(target_sec * av.time_base))
                            stream.codec_context.skip_frame = "NONKEY"
                            frame = next(container.decode(stream))
                        except (StopIteration, av.AVError):
                            container.seek(0)
                            stream.codec_context.skip_frame = "DEFAULT"
                            frame = next(container.decode(stream))

                        orig_size = QSize(frame.width, frame.height)
                        pil_img = frame.to_image()

                        if self.target_size and self.target_size.isValid():
                            scaled_size = orig_size.scaled(
                                self.target_size, Qt.AspectRatioMode.KeepAspectRatio
                            )
                            pil_img = pil_img.resize(
                                (max(1, scaled_size.width()), max(1, scaled_size.height())),
                                Image.Resampling.LANCZOS,
                            )

                        image = _pil_to_qimage(pil_img)
            except Exception as e:
                orig_size = QSize()
                print(f"PyAV thumbnail error for {os.path.basename(self.file_path)}: {e}")
        else:
            try:
                with Image.open(self.file_path) as pil_img:
                    exif = pil_img.getexif()
                    orientation = exif.get(274, 1)  # 274 = EXIF Orientation
                    is_rotated_90 = orientation in (5, 6, 7, 8)

                    orig_w, orig_h = pil_img.width, pil_img.height
                    if is_rotated_90:
                        orig_w, orig_h = orig_h, orig_w
                    orig_size = QSize(orig_w, orig_h)

                    if self.target_size and self.target_size.isValid():
                        scaled_size = orig_size.scaled(
                            self.target_size, Qt.AspectRatioMode.KeepAspectRatio
                        )
                        target_w = max(1, scaled_size.width())
                        target_h = max(1, scaled_size.height())

                        resample = _choose_pil_resample(orig_w, orig_h, target_w, target_h)

                        if (
                            resample == Image.Resampling.LANCZOS
                            and pil_img.format == "JPEG"
                            and pil_img.mode in ("RGB", "L", "YCbCr")
                        ):
                            draft_w, draft_h = (
                                (target_h * 2, target_w * 2)
                                if is_rotated_90
                                else (target_w * 2, target_h * 2)
                            )
                            pil_img.draft("RGB", (draft_w, draft_h))

                        pil_img = ImageOps.exif_transpose(pil_img)

                        if (target_w, target_h) != (pil_img.width, pil_img.height):
                            pil_img = pil_img.resize((target_w, target_h), resample)
                    else:
                        pil_img = ImageOps.exif_transpose(pil_img)

                    image = _pil_to_qimage(pil_img)
            except Exception as pil_e:
                orig_size = QSize()
                print(f"PIL thumbnail error for {self.file_path}: {pil_e}")

        if not self.is_valid(self.file_path):
            return self.signals.cancelled.emit(self.file_path)
        if image.isNull():
            image = self.get_fallback_image()
        self.signals.loaded.emit(self.file_path, QPixmap.fromImage(image), self.generation, orig_size) 
        #If you ever hit random crashes/warnings under load, move QPixmap.fromImage(image) into the loaded receiver.

import math
from typing import Callable

def compute_frame_stride_and_delay(
    native_fps: float,
    default_delay_ms: int,
    target_fps: float,
    max_frames: int,  # kept for signature compatibility; capping happens on frame count
    total_frames_hint: int | None = None,
) -> tuple[int, int]:
    """
    Returns (stride, effective_delay_ms) prioritized for target_fps.
    Longer clips are capped by frame count in the worker rather than increasing stride.
    Example: 24 fps with target_fps=12 -> stride=2, delay ~166ms (every 2nd frame).
    """
    _ = (max_frames, total_frames_hint)
    fps = native_fps if native_fps and native_fps > 0 else (1000.0 / max(1, default_delay_ms))
    stride = max(1, int(round(fps / max(1.0, target_fps))))

    base_delay = default_delay_ms if default_delay_ms > 0 else int(round(1000.0 / fps))
    effective_delay = max(16, int(round(base_delay * stride)))
    return stride, effective_delay

class AnimationSignals(QObject):
    # (file_path, frames[(QImage, delay_ms)], generation, is_complete)
    frames_ready = pyqtSignal(str, list, int, bool)
    cancelled = pyqtSignal(str)

import threading

class AnimationFrameWorker(QRunnable):
    def __init__(
        self,
        file_path: str,
        target_size: QSize,
        signals: AnimationSignals,
        is_valid_func: Callable[[str], bool],
        generation: int,
        *,
        max_frames: int,
        target_fps: float,
        batch_emit_size: int = 12,
        cancel_event: threading.Event | None = None,
    ):
        super().__init__()
        self.file_path = file_path
        self.target_size = target_size
        self.signals = signals
        self.is_valid = is_valid_func
        self.generation = generation
        self.max_frames = max_frames
        self.target_fps = target_fps
        self.batch_emit_size = max(1, batch_emit_size)
        self.cancel_event = cancel_event or threading.Event()

    def _is_cancelled(self) -> bool:
        return self.cancel_event.is_set() or not self.is_valid(self.file_path)

    def _fit_pil(self, pil_img: Image.Image) -> Image.Image:
        rgba = pil_img.convert("RGBA") if pil_img.mode != "RGBA" else pil_img
        if not self.target_size or not self.target_size.isValid():
            return rgba.copy()

        max_w = max(1, self.target_size.width())
        max_h = max(1, self.target_size.height())
        orig_w, orig_h = rgba.size

        scale = min(max_w / orig_w, max_h / orig_h, 1.0)
        target_w = max(1, int(round(orig_w * scale)))
        target_h = max(1, int(round(orig_h * scale)))

        if (target_w, target_h) == (orig_w, orig_h):
            return rgba.copy()

        resample = _choose_pil_resample(orig_w, orig_h, target_w, target_h)
        return rgba.resize((target_w, target_h), resample)

    def _emit_video_batch(self, frames: list[tuple[QImage, int]], emitted_count: int, is_complete: bool) -> int:
        if len(frames) > emitted_count:
            batch = frames[emitted_count:]
            self.signals.frames_ready.emit(self.file_path, batch, self.generation, is_complete)
            return len(frames)
        if is_complete:
            self.signals.frames_ready.emit(self.file_path, [], self.generation, True)
        return emitted_count

    @pyqtSlot()
    def run(self):
        if not self.is_valid(self.file_path):
            self.signals.cancelled.emit(self.file_path)
            return

        ext = os.path.splitext(self.file_path)[1].lower()
        frames: list[tuple[QImage, int]] = []
        emitted_count = 0

        try:
            if ext in CONFIGURATION.Paths.VIDEO_EXTENSIONS:
                import av

                with av.open(self.file_path) as container:
                    if not container.streams.video:
                        return
                    stream = container.streams.video[0]
                    stream.cctx.thread_count = 0
                    native_fps = float(stream.average_rate) if stream.average_rate else 24.0
                    duration = (
                        float(container.duration) / av.time_base
                        if container.duration
                        else 0.0
                    )
                    est_total = int(duration * native_fps) if duration > 0 else 0
                    stride, delay_ms = compute_frame_stride_and_delay(
                        native_fps=native_fps,
                        default_delay_ms=int(round(1000.0 / max(1.0, native_fps))),
                        target_fps=self.target_fps,
                        max_frames=self.max_frames,
                        total_frames_hint=est_total or None,
                    )

                    decoded_idx = 0
                    for frame in container.decode(stream):
                        if self._is_cancelled():
                            self.signals.cancelled.emit(self.file_path)
                            return
                        if decoded_idx % stride == 0:
                            pil_img = self._fit_pil(frame.to_image())
                            frames.append((_pil_to_qimage(pil_img), max(16, delay_ms)))

                            if len(frames) - emitted_count >= self.batch_emit_size:
                                emitted_count = self._emit_video_batch(frames, emitted_count, False)

                            if len(frames) >= self.max_frames:
                                break
                        decoded_idx += 1

                if frames and self.is_valid(self.file_path):
                    self._emit_video_batch(frames, emitted_count, True)
            else:
                with Image.open(self.file_path) as img:
                    n_frames = getattr(img, "n_frames", 1)
                    if n_frames <= 1:
                        return

                    first_delay = int(img.info.get("duration", 100) or 100)
                    native_fps = 1000.0 / max(16, first_delay)
                    stride, _ = compute_frame_stride_and_delay(
                        native_fps=native_fps,
                        default_delay_ms=first_delay,
                        target_fps=self.target_fps,
                        max_frames=self.max_frames,
                        total_frames_hint=n_frames,
                    )

                    for i in range(0, n_frames, stride):
                        if self._is_cancelled():
                            self.signals.cancelled.emit(self.file_path)
                            return

                        img.seek(i)
                        raw_delay = img.info.get("duration", first_delay)
                        delay_ms = max(20, int(raw_delay or first_delay) * stride)

                        pil_img = self._fit_pil(img)
                        frames.append((_pil_to_qimage(pil_img), delay_ms))

                        if len(frames) - emitted_count >= self.batch_emit_size:
                            batch = frames[emitted_count:]
                            emitted_count = len(frames)
                            self.signals.frames_ready.emit(self.file_path, batch, self.generation, False)

                        if len(frames) >= self.max_frames:
                            break

                if frames and self.is_valid(self.file_path):
                    tail = frames[emitted_count:] if len(frames) > emitted_count else []
                    self.signals.frames_ready.emit(self.file_path, tail, self.generation, True)
        except Exception as e:
            print(f"Animation frame worker error for {self.file_path}: {e}")
