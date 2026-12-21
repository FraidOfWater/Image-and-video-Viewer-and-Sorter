# TODO: Navigation by controller.
# TODO: Transparency in Linux. Trash safety in linux. (does it work?)

# To reduce undo lag for prediction, we could save pos to undo cache, and restore from there.

import os

class Icons:
    EXT_THUMBNAILS_DIR = os.path.join(os.path.dirname(__file__), "C", "icons")
    ASSET_DIR = os.path.join(os.path.dirname(__file__), "icons")

    REFRESH = os.path.join(ASSET_DIR, "Refresh.svg")
    COLOR_PICKER = os.path.join(ASSET_DIR, "Color_picker.svg")
    EXPAND = os.path.join(ASSET_DIR, "Expand.svg")
    PLUS = os.path.join(ASSET_DIR, "Plus.svg")

    PLAY = os.path.join(ASSET_DIR, "Play.svg")
    PAUSE = os.path.join(ASSET_DIR, "Pause.svg")

    LEFT = os.path.join(ASSET_DIR, "LeftArrow.svg")
    RIGHT = os.path.join(ASSET_DIR, "RightArrow.svg")

    FLIP_V = os.path.join(ASSET_DIR, "FlipVers.svg")
    FLIP_H = os.path.join(ASSET_DIR, "FlipHors.svg")

    ROTATE_L = os.path.join(ASSET_DIR, "RotateL.svg")
    ROTATE_R = os.path.join(ASSET_DIR, "RotateR.svg")

    FIT = os.path.join(ASSET_DIR, "ScaleToFit.svg")
    LOCK_ZOOM = os.path.join(ASSET_DIR, "LockZoom.svg")
    FILL = os.path.join(ASSET_DIR, "ScaleToFill.svg")

    EXPLORER = os.path.join(ASSET_DIR, "Browse.svg")
    GALLERY = os.path.join(ASSET_DIR, "Gallery.svg")
    DESTINATIONS = os.path.join(ASSET_DIR, "Categories.svg")

    SEARCH = os.path.join(ASSET_DIR, "Search.svg")

    INFO = os.path.join(ASSET_DIR, "Info.svg")
    FRAMELESS = os.path.join(ASSET_DIR, "Frameless.svg")
    TRASH = os.path.join(ASSET_DIR, "Trash.svg")

    OPEN = os.path.join(ASSET_DIR, "OpenFile.svg")
    SETTINGS = os.path.join(ASSET_DIR, "MainMenu.svg")
    TOOLBAR = os.path.join(ASSET_DIR, "Toolbar.svg")
    EXIT = os.path.join(ASSET_DIR, "Exit.svg")

    DEFAULT = os.path.join(os.path.dirname(__file__), "C", "icons", "default.ico")

class Paths:
    BASE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "widgets")
    RUNS_DIR = os.path.join(BASE_DIR, "runs")
    DATASET_DIR = os.path.join(BASE_DIR, "dataset")
    TRAIN_DIR = os.path.join(DATASET_DIR, "train")
    VAL_DIR = os.path.join(DATASET_DIR, "val")
    GUI_STATE_FILE = os.path.join(BASE_DIR, "gui_state.json")
    EXE_PATH = os.path.join(BASE_DIR, "Prototype.exe")

    DEFAULT_BASE_MODEL = "yolo26x-cls.pt"
    WEIGHTS_REL_PATH = os.path.join("train", "weights", "best.pt")

    VIDEO_EXTENSIONS = {".m4v", ".mkv", ".mov", ".mp4", ".webm", ".avi"}
    IMAGE_EXTENSIONS = {".avif", ".dds", ".gif", ".jfif", ".jpeg", ".jpg", ".png", ".psd", ".tif", ".webp"} # .svg
    VALID_EXTENSIONS = IMAGE_EXTENSIONS | VIDEO_EXTENSIONS
    ANIMATED_EXTENSIONS = {".gif", ".webp", ".m4v", ".mkv", ".mov", ".mp4", ".webm", ".avi"}

    QMOVIE_EXTENSIONS = {'.gif', '.webp'}
    PIL_EXTENSIONS = (".avif", "")

    DEFAULT_IMG_SIZE = 224
    DEFAULT_BATCH_SIZE = 80
    DEFAULT_EPOCHS = 5
    DEFAULT_SPLIT_RATIO = 0.8
    MIN_CATEGORY_FILES = 18
    INFERENCE_BATCH_SIZE = 16

    MAX_ANIMATED_THUMBS = 16
    MAX_ANIM_CACHE_ITEMS = 24
    MAX_ANIM_TOTAL_FRAMES = 1200
    ANIM_FRAME_CAP = 100
    ANIM_TARGET_FPS = 24

    def get_model_run_dir(model_name: str) -> str:
        return os.path.join(Paths.RUNS_DIR, model_name)

    def get_weights_path(model_dir: str) -> str:
        return os.path.join(model_dir, Paths.WEIGHTS_REL_PATH)

    def get_paths_json_path(model_dir: str) -> str:
        model_name = os.path.basename(os.path.normpath(model_dir))
        return os.path.join(model_dir, f"{model_name}_paths.json")
    