import os, json, shutil, random, concurrent.futures, hashlib
from time import perf_counter
from PyQt6.QtWidgets import (QDialog, QTreeWidget, QTreeWidgetItem,
                             QPushButton, QVBoxLayout, QHBoxLayout,
                             QLabel, QLineEdit, QAbstractItemView)
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QDir
from PyQt6.QtGui import QColor, QBrush

from CONFIGURATION import Paths

def _load_model_bg(model_path: str):
    from ultralytics import YOLO
    import torch
    return YOLO(model_path)

def extract_raw_frame_or_image(path, target_dim=Paths.DEFAULT_IMG_SIZE):
    """Extracts a PIL Image and scales it down so its longest side is target_dim"""
    try:
        from PIL import Image
        if not isinstance(path, str): path = path.path
        ext = f".{path.lower().split('.')[-1]}"
        img = None
    
        if ext in Paths.VIDEO_EXTENSIONS:
            import av
            with av.open(path) as container:
                stream = container.streams.video[0]
                for frame in container.decode(stream):
                    img = frame.to_image()
                    break
        else: img = Image.open(path)
            
        if not img: return
        if img.mode != "RGB": img = img.convert("RGB")
        ratio = img.width/img.height
        if ratio >= 4.48 or ratio <= 0.23: return None
        img.thumbnail((target_dim, target_dim), Image.Resampling.LANCZOS)
        return img
    except Exception as e:
        print(f"Failed to process {path}: {e}")
        return None

def _hash_filename(path: str) -> str:
    return hashlib.sha256(path.encode("utf-8")).hexdigest() + ".jpg"
class TrainingThread(QThread):
    progress_update = pyqtSignal(str)
    finished = pyqtSignal(str)
    error_occurred = pyqtSignal(str)

    def __init__(self, categories, excludes, model_name):
        super().__init__()
        self.categories = categories
        self.excludes = excludes
        self.dataset_dir = Paths.DATASET_DIR
        self.model_name = model_name
        self.model_run_dir = Paths.get_model_run_dir(self.model_name)

    def _save_thumb_worker(self, src_path, dest_dir, hex_hash):
        """Saves downscaled, unpadded frames/images to the dataset folder."""
        save_name = os.path.join(dest_dir, hex_hash)
        if os.path.exists(save_name): return
        img = extract_raw_frame_or_image(src_path)
        if img: img.save(save_name, quality=95)

    def run(self):
        self.progress_update.emit("Building Dataset & Pre-Caching Thumbnails...")
        try: self.build_yolo_dataset()
        except ValueError as ve: self.error_occurred.emit(str(ve)); return
        
        self.progress_update.emit("Training Model...")
        import torch
        device = "cuda" if torch.cuda.is_available() else "cpu"

        from ultralytics import YOLO
        
        model = YOLO("yolo26x-cls.pt")

        model.train(
            project=self.model_run_dir, data=self.dataset_dir, device=device,
            workers=4, amp=True,
            batch=Paths.DEFAULT_BATCH_SIZE,
            imgsz=Paths.DEFAULT_IMG_SIZE,
            epochs=Paths.DEFAULT_EPOCHS,
            fliplr=0.5, flipud=0.01,
            hsv_h=0.03, hsv_s=1.0, hsv_v=0.4,
            erasing=0.4, auto_augment=None, #"randaugment"
        )

        best_weights = Paths.get_weights_path(self.model_run_dir)
        self.progress_update.emit("Training Complete ✅")
        self.finished.emit(best_weights)

    def build_yolo_dataset(self, split_ratio=0.8):        
        os.makedirs(Paths.TRAIN_DIR, exist_ok=True)
        os.makedirs(Paths.VAL_DIR, exist_ok=True)

        categories_abs = [os.path.abspath(p) for p in self.categories]
        excludes_abs = [os.path.abspath(p) for p in self.excludes]
        
        names_2_path = {}
        
        # --- NEW: Trackers for Smart Cleanup ---
        expected_files = set()
        expected_dirs = set()

        for category_path in self.categories:
            cat_path = os.path.abspath(category_path)
            label = os.path.basename(category_path)
            names_2_path[label] = cat_path
            files = []
            
            for root, dirs, filenames in os.walk(category_path):                
                pruned_dirs = []
                for d in dirs:
                    d_abs = os.path.abspath(os.path.join(root, d))
                    if any(d_abs == ex or d_abs.startswith(ex + os.sep) for ex in excludes_abs):
                        continue
                    if any(d_abs == cat for cat in categories_abs if cat != cat_path):
                        continue
                    pruned_dirs.append(d)
                dirs[:] = pruned_dirs
                
                for f in filenames:
                    if os.path.splitext(f)[1].lower() in Paths.VALID_EXTENSIONS:
                        files.append(os.path.join(root, f))
            
            if len(files) < 18:
                print(f"Category '{label}' only has {len(files)} files. Minimum required is 18.")
                continue

            random.seed(42)
            random.shuffle(files)
            split_idx = int(len(files) * split_ratio)
            train_files, val_files = files[:split_idx], files[split_idx:]

            cat_train_dest = os.path.join(Paths.TRAIN_DIR, label)
            cat_val_dest = os.path.join(Paths.VAL_DIR, label)
            os.makedirs(cat_train_dest, exist_ok=True)
            os.makedirs(cat_val_dest, exist_ok=True)
            
            # Add category folders to expected directories list
            expected_dirs.add(os.path.normpath(cat_train_dest))
            expected_dirs.add(os.path.normpath(cat_val_dest))

            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
                futures = []
                for f in train_files:
                    # Pre-calculate the expected thumbnail path
                    hex_hash = _hash_filename(f)
                    expected_files.add(os.path.normpath(os.path.join(cat_train_dest, hex_hash)))
                    futures.append(executor.submit(self._save_thumb_worker, f, cat_train_dest, hex_hash))
                    
                for f in val_files:
                    hex_hash = _hash_filename(f)
                    expected_files.add(os.path.normpath(os.path.join(cat_val_dest, hex_hash)))
                    futures.append(executor.submit(self._save_thumb_worker, f, cat_val_dest, hex_hash))
                    
                concurrent.futures.wait(futures)

        # --- NEW: Smart Cleanup Pass ---
        # Traverse topdown=False to safely delete files before the folders containing them
        for target_dir in [Paths.TRAIN_DIR, Paths.VAL_DIR]:
            if not os.path.exists(target_dir):
                continue
                
            for root, dirs, files in os.walk(target_dir, topdown=False):
                # 1. Prune unneeded files (old thumbnails, deleted originals)
                for file_name in files:
                    file_path = os.path.normpath(os.path.join(root, file_name))
                    if file_path not in expected_files:
                        try:
                            os.remove(file_path)
                            print(f"Cleanup: Removed obsolete file -> {file_path}")
                        except Exception as e:
                            print(f"Cleanup Error: Failed to remove file {file_path}: {e}")

                # 2. Prune unneeded directories (categories that were deselected this run)
                current_dir = os.path.normpath(root)
                if current_dir != os.path.normpath(target_dir) and current_dir not in expected_dirs:
                    try:
                        shutil.rmtree(current_dir)
                        print(f"Cleanup: Removed obsolete category folder -> {current_dir}")
                    except Exception as e:
                        print(f"Cleanup Error: Failed to remove directory {current_dir}: {e}")


        os.makedirs(self.model_run_dir, exist_ok=True)
        with open(Paths.get_paths_json_path(self.model_run_dir), "w") as sf:
            json.dump({"names_2_path": names_2_path}, sf, indent=4)

class InferenceThread(QThread):
    progress_update = pyqtSignal(str)
    finished = pyqtSignal(list)

    def __init__(self, model_path, image_paths, paths_map=None):
        super().__init__()
        self.model_path = model_path
        self.image_paths = image_paths
        self.paths_map = paths_map or {}
        self.model = None

    def run(self):
        self.progress_update.emit("Extracting frames and loading model...")
        start_time = perf_counter()
        # 1. Parallelize model loading and frame extraction!
        weights_file = Paths.get_weights_path(self.model_path)
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
            # Submit model loading to run in the background
            model_future = executor.submit(_load_model_bg, model_path = weights_file)
            
            # Concurrently extract frames using the rest of the workers
            extraction_results = list(executor.map(extract_raw_frame_or_image, [x.path for x in self.image_paths]))
            
            # Wait for the model to finish loading (if it hasn't already)
            self.model = model_future.result()

        # 2. Filter valid items
        valid_items, invalid_paths = [], []
        
        for img, obj in zip(extraction_results, self.image_paths):
            if img is not None: valid_items.append((img, obj))
            else: invalid_paths.append(obj)

        if not valid_items:
            self.progress_update.emit("Processing completed.")
            self.finished.emit([])
            # Returning here because the original code calls .run() directly and expects returns
            return [], [], invalid_paths, self.model

        self.progress_update.emit("Running Inference...")

        # 3. Native YOLO batch prediction on manually chunked PIL images
        import torch
        device = "cuda" if torch.cuda.is_available() else "cpu"
        batch_size = Paths.INFERENCE_BATCH_SIZE
        
        pil_images = [item[0] for item in valid_items]
        valid_paths = [item[1] for item in valid_items]
        parsed_data = []

        for i in range(0, len(pil_images), batch_size):
            batch_images = pil_images[i : i + batch_size]
            
            # Run inference strictly on the current chunk
            results = self.model.predict(source=batch_images, stream=True, device=device, verbose=False)

            for result in results:
                pred_idx = int(result.probs.top1)
                conf = float(result.probs.top1conf.item())
                label = self.model.names[pred_idx]
                parsed_data.append((label, conf))
                del result
                
            # Force Python and PyTorch to release the memory for this batch
            if torch.cuda.is_available():
                torch.cuda.empty_cache()

        print(f"Total pipeline completed in {perf_counter() - start_time:.2f}s")
        return parsed_data, valid_paths, invalid_paths, self.model

class FileSystemTree(QTreeWidget):
    def __init__(self, parent):
        super().__init__()
        self.setHeaderLabel("Category selector:")
        self.folder_states = {}
        self.parent1 = parent

        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)

        self.load_states()
        self._sync_window_title()

        # Automatically detects cross-platform root storage environments
        self.populate_roots()
        self.itemExpanded.connect(self.on_expand)
        self.expand_saved_states()

        for i in range(self.topLevelItemCount()):
            item = self.topLevelItem(i)
            path = item.data(0, Qt.ItemDataRole.UserRole)
            self.update_item_style(item, path)

    def _selection_counts(self):
        c_count = sum(1 for v in self.folder_states.values() if v == "category")
        e_count = sum(1 for v in self.folder_states.values() if v == "exclude")
        return c_count, e_count

    def _sync_window_title(self):
        c_count, e_count = self._selection_counts()
        self.parent1.window().setWindowTitle(
            f"Prediction Menu: Categories: {c_count}, Exclusions: {e_count}"
        )

    def save_states(self):
        try:
            with open(Paths.GUI_STATE_FILE, 'w') as f:
                json.dump(self.folder_states, f, indent=4)
            self._sync_window_title()
        except Exception as e:
            print(f"Failed to save states: {e}")

    def load_states(self):
        """Loads previous folder selections from a JSON file if it exists."""
        if os.path.exists(Paths.GUI_STATE_FILE):
            try:
                with open(Paths.GUI_STATE_FILE, 'r') as f:
                    self.folder_states = json.load(f)
            except Exception as e: print(f"Failed to load states: {e}")

    def expand_saved_states(self):
        target_paths = set(os.path.dirname(p) for p, state in self.folder_states.items() if state in ("category", "exclude") and p)

        if not target_paths: return
        
        self.blockSignals(True)
        try:
            for target_path in sorted(target_paths, key=lambda p: len(os.path.normpath(p))):
                self._expand_to_path(target_path)
        finally: self.blockSignals(False)

    def _expand_to_path(self, target_path: str):
        norm_target = os.path.normcase(os.path.normpath(target_path))

        # Find the matching drive root item
        current_item = None
        for i in range(self.topLevelItemCount()):
            root_item = self.topLevelItem(i)
            root_path = root_item.data(0, Qt.ItemDataRole.UserRole)
            if not root_path:
                continue
            norm_root = os.path.normcase(os.path.normpath(root_path))
            if norm_target == norm_root or norm_target.startswith(norm_root.rstrip("\\/") + os.sep):
                current_item = root_item
                break

        if current_item is None:
            return

        root_path = os.path.normpath(current_item.data(0, Qt.ItemDataRole.UserRole))
        rel = os.path.relpath(os.path.normpath(target_path), root_path)
        parts = [] if rel == "." else rel.split(os.sep)

        # Expand root so its immediate children are populated
        if not current_item.isExpanded():
            current_item.setExpanded(True)
            self.on_expand(current_item)

        for part in parts:
            next_item = None
            for idx in range(current_item.childCount()):
                child = current_item.child(idx)
                child_path = child.data(0, Qt.ItemDataRole.UserRole)
                if child_path == "dummy":
                    continue
                if os.path.normcase(os.path.basename(child_path)) == os.path.normcase(part):
                    next_item = child
                    break

            if next_item is None:
                break

            self.update_item_style(next_item, next_item.data(0, Qt.ItemDataRole.UserRole))
            current_item = next_item
            if not current_item.isExpanded():
                current_item.setExpanded(True)
                self.on_expand(current_item)

    def populate_roots(self):
        for drive in QDir.drives():
            drive_path = drive.absoluteFilePath()
            item = QTreeWidgetItem(self, [drive_path])
            item.setData(0, Qt.ItemDataRole.UserRole, drive_path)
            self.add_dummy_child(item)

    def add_dummy_child(self, item):
        dummy = QTreeWidgetItem(item, ["Loading..."])
        dummy.setData(0, Qt.ItemDataRole.UserRole, "dummy")

    def on_expand(self, item):
        path = item.data(0, Qt.ItemDataRole.UserRole)
        if not path or path == "dummy": return

        if item.childCount() == 1 and item.child(0).data(0, Qt.ItemDataRole.UserRole) == "dummy":
            item.removeChild(item.child(0))

            try:
                for entry in sorted(os.scandir(path), key=lambda e: e.name):
                    if entry.is_dir():
                        child = QTreeWidgetItem(item, [entry.name])
                        child.setData(0, Qt.ItemDataRole.UserRole, entry.path)
                        self.add_dummy_child(child)
                        # This existing line naturally applies the loaded colors when you expand folders!
                        self.update_item_style(child, entry.path)
            except (PermissionError, FileNotFoundError): pass

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.RightButton:
            self.cycle_states_at_pos(event.position().toPoint())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.RightButton:
            self.cycle_states_at_pos(event.position().toPoint())
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def cycle_states_at_pos(self, position):
        clicked_item = self.itemAt(position)
        if not clicked_item: return

        path = clicked_item.data(0, Qt.ItemDataRole.UserRole)
        if not path or path == "dummy": return

        items_to_cycle = self.selectedItems()
        if clicked_item not in items_to_cycle:
            items_to_cycle = [clicked_item]

        for item in items_to_cycle:
            item_path = item.data(0, Qt.ItemDataRole.UserRole)
            if not item_path or item_path == "dummy": continue

            current_state = self.folder_states.get(item_path)
            if current_state is None: next_state = "category"
            elif current_state == "category": next_state = "exclude"
            else: next_state = None
                
            if next_state:
                self.folder_states[item_path] = next_state
            else:
                self.folder_states.pop(item_path, None)
            self.update_item_style(item, item_path)

        self.save_states()

    def clear_all_states(self):
        self.folder_states.clear()

        def reset_item(item):
            path = item.data(0, Qt.ItemDataRole.UserRole)
            if path and path != "dummy":
                self.update_item_style(item, path)
            for idx in range(item.childCount()):
                reset_item(item.child(idx))

        for i in range(self.topLevelItemCount()):
            reset_item(self.topLevelItem(i))

        self.save_states()

    def update_item_style(self, item, path):
        state = self.folder_states.get(path)
        base_name = os.path.basename(path) or path
        
        if state == "category":
            item.setText(0, f"{base_name} [Category]")
            item.setForeground(0, QBrush(QColor("darkgreen")))
            item.setBackground(0, QBrush(QColor("lightgreen")))
        elif state == "exclude":
            item.setText(0, f"{base_name} [Exclude]")
            item.setForeground(0, QBrush(QColor("darkred")))
            item.setBackground(0, QBrush(QColor("lightcoral")))
        else:
            item.setText(0, base_name)
            item.setForeground(0, QBrush(QColor("white")))
            item.setBackground(0, QBrush(QColor("transparent")))

class MainWindow(QDialog):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Prediction Menu")
        self.resize(500, 650)

        self.dataset_dir = Paths.DATASET_DIR
        self.latest_model_path = None
        self.paths_map = {}

        self.setup_ui()

    def setup_ui(self):
        main_layout = QHBoxLayout(self)

        self.tree = FileSystemTree(self) 
        main_layout.addWidget(self.tree, stretch=2)

        control_layout = QVBoxLayout()
        main_layout.addLayout(control_layout, stretch=1)

        self.model_name_input = QLineEdit("my_model")
        self.model_name_input.setPlaceholderText("Model Name")
        control_layout.addWidget(QLabel("Model Name:"))
        control_layout.addWidget(self.model_name_input)

        self.train_btn = QPushButton("Train New Model")
        self.train_btn.clicked.connect(self.start_training)
        control_layout.addWidget(self.train_btn)

        self.clear_all_btn = QPushButton("Clear All Folder Selection States")
        self.clear_all_btn.clicked.connect(self.tree.clear_all_states)
        control_layout.addWidget(self.clear_all_btn)

        c_count, e_count = self.tree._selection_counts()
        self.status_label = QLabel(f"Choose your category folders to begin. (Right-click)\n\nA subcategory will be excluded from the main category.\n\nCurrently selected {c_count}, and excluded {e_count} folders")
        self.status_label.setWordWrap(True)
        control_layout.addWidget(self.status_label)
        control_layout.addStretch()

    def start_training(self):
        categories = [p for p, s in self.tree.folder_states.items() if s == "category"]
        excludes = [p for p, s in self.tree.folder_states.items() if s == "exclude"]

        if len(categories) < 2:
            self.status_label.setText("Error: Select at least 2 Category folders.")
            return

        self.train_btn.setEnabled(False)
        self.paths_map = {os.path.basename(p): p for p in categories}
        self.train_thread = TrainingThread(categories, excludes, self.model_name_input.text())
        self.train_thread.progress_update.connect(self.status_label.setText)
        self.train_thread.error_occurred.connect(self.on_training_failed)
        self.train_thread.finished.connect(self.on_training_finished)
        self.train_thread.start()

    def on_training_failed(self, error_msg):
        self.train_btn.setEnabled(True)
        self.status_label.setText(f"Training Cancelled:\n{error_msg}")

    def on_training_finished(self, model_path):
        self.latest_model_path = model_path
        self.train_btn.setEnabled(True)
        self.status_label.setText(f"Finished! Model and metadata structure saved at:\n{model_path}")
