import ctypes
import os
import struct
from ctypes import wintypes
from PyQt6.QtCore import QByteArray, Qt
from PyQt6.QtGui import QColor, QImage, QPainter, QImageReader

LOAD_LIBRARY_AS_DATAFILE = 0x00000002
RT_ICON = 3
RT_GROUP_ICON = 14
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

EXT_TO_RESOURCE_ID: dict[str, int] = {
    "DEFAULT": 1,
    "JPEG": 2,
    "JPG": 3,
    "PNG": 4,
    "WEBP": 5,
    "GIF": 6,
    "AVIF": 7,
    "JFIF": 8,
    "TIF": 9,
    "TIFF": 9,
    "DDS": 10,
    "SVG": 11,
    "PSD": 12,
    "MJPEG": 13,
    # Video extensions (point to a new ID in icons.rc if you add VIDEO.ico)
    "MP4": 13,
    "WEBM": 13,
    "AVI": 13,
    "MKV": 13,
    "MOV": 13,
    "M4V": 13,
}

VIDEO_EXTENSIONS = {"MP4", "WEBM", "AVI", "MKV", "MOV", "M4V", "MJPEG"}

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.LoadLibraryExW.restype = ctypes.c_void_p
_kernel32.LoadLibraryExW.argtypes = [wintypes.LPCWSTR, wintypes.HANDLE, wintypes.DWORD]
_kernel32.FindResourceW.restype = ctypes.c_void_p
_kernel32.FindResourceW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
_kernel32.LoadResource.restype = ctypes.c_void_p
_kernel32.LoadResource.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
_kernel32.LockResource.restype = ctypes.c_void_p
_kernel32.LockResource.argtypes = [ctypes.c_void_p]
_kernel32.SizeofResource.restype = wintypes.DWORD
_kernel32.SizeofResource.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
_kernel32.FreeLibrary.restype = wintypes.BOOL
_kernel32.FreeLibrary.argtypes = [ctypes.c_void_p]


def _read_resource(module: int, res_id: int, res_type: int) -> bytes:
    res = _kernel32.FindResourceW(
        module,
        ctypes.c_void_p(res_id),
        ctypes.c_void_p(res_type),
    )
    if not res:
        raise OSError(ctypes.get_last_error(), "FindResourceW failed")

    loaded = _kernel32.LoadResource(module, res)
    size = _kernel32.SizeofResource(module, res)
    ptr = _kernel32.LockResource(loaded)
    if not loaded or not ptr or not size:
        raise OSError(ctypes.get_last_error(), "LoadResource/LockResource failed")

    return ctypes.string_at(ptr, size)


def _ico_container_from_entry(entry_bytes: bytes, width: int, height: int, bpp: int) -> bytes:
    """Wrap a raw RT_ICON payload (PNG or BMP/DIB) into a minimal single-icon .ico."""
    if entry_bytes.startswith(PNG_SIGNATURE):
        return entry_bytes

    header = struct.pack("<HHH", 0, 1, 1)  # reserved, type=ICON, count=1
    w = 0 if width >= 256 else width
    h = 0 if height >= 256 else height
    planes = 1
    entry = struct.pack(
        "<BBBBHHII",
        w,
        h,
        0,
        0,
        planes,
        bpp,
        len(entry_bytes),
        6 + 16,
    )
    return header + entry + entry_bytes

def load_embedded_icon_qimage(
    exe_path: str | os.PathLike,
    ext: str,
    *,
    allow_bmp_fallback: bool = True,
    ) -> QImage | None:
    """Return the largest embedded QImage for `ext` from `exe_path`, or None."""
    key = ext.upper()
    group_id = EXT_TO_RESOURCE_ID.get(key, EXT_TO_RESOURCE_ID["DEFAULT"])

    module = _kernel32.LoadLibraryExW(str(exe_path), None, LOAD_LIBRARY_AS_DATAFILE)
    if not module:
        return None

    try:
        group = _read_resource(module, group_id, RT_GROUP_ICON)
        count = struct.unpack_from("<H", group, 4)[0]

        best_png: QImage | None = None
        best_png_area = 0
        best_any: QImage | None = None
        best_any_area = 0

        for i in range(count):
            offset = 6 + i * 14
            width, height, _colors, _res, _planes, bpp, _size, icon_id = struct.unpack_from(
                "<BBBBHHIH", group, offset
            )
            data = _read_resource(module, icon_id, RT_ICON)

            if data.startswith(PNG_SIGNATURE):
                img = QImage()
                if img.loadFromData(QByteArray(data), "PNG") and not img.isNull():
                    area = img.width() * img.height()
                    if area > best_png_area:
                        best_png_area = area
                        best_png = img
            elif allow_bmp_fallback:
                ico_bytes = _ico_container_from_entry(data, width, height, bpp)
                img = QImage()
                if img.loadFromData(QByteArray(ico_bytes), "ICO") and not img.isNull():
                    area = img.width() * img.height()
                    if area > best_any_area:
                        best_any_area = area
                        best_any = img

        return best_png if best_png is not None else best_any
    except OSError:
        return None
    finally:
        _kernel32.FreeLibrary(module)

def _load_largest_ico_from_disk(icon_path: str) -> QImage:
    if not os.path.isfile(icon_path):
        return QImage()

    reader = QImageReader(icon_path)
    reader.setAutoDetectImageFormat(True)

    # Multi-frame ICO support in Qt
    count = reader.imageCount()
    if count > 1:
        best_img = QImage()
        best_area = 0
        for i in range(count):
            if not reader.jumpToImage(i):
                continue
            img = reader.read()
            if img.isNull():
                continue
            area = img.width() * img.height()
            if area > best_area:
                best_area = area
                best_img = img
        if not best_img.isNull():
            return best_img

    # Single-frame or fallback read
    img = reader.read()
    return img if not img.isNull() else QImage()

def make_ext_placeholder_qimage(ext: str, size: int = 256) -> QImage:
    img = QImage(size, size, QImage.Format.Format_RGB32)
    img.fill(QColor(60, 60, 60))
    painter = QPainter(img)
    painter.setPen(QColor(150, 150, 150))
    font = painter.font()
    font.setPointSize(32)
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(img.rect(), Qt.AlignmentFlag.AlignCenter, ext)
    painter.end()
    return img
