import os, sys, threading
from PyQt6.QtCore import QObject, pyqtSignal, QTimer, QMimeData, QUrl, QByteArray, QSize, Qt
from PyQt6.QtWidgets import QApplication, QFileDialog, QInputDialog, QDialog

import time

class _FolderWatcherThread(threading.Thread):
    def __init__(self, folder: str, on_changes, stop_event: threading.Event):
        super().__init__(daemon=True, name="FileManagerWatchfiles")
        self.folder = folder
        self.on_changes = on_changes
        self.stop_event = stop_event

    def run(self):
        try:
            from watchfiles import Change, watch
            for changes in watch(self.folder, recursive=False, stop_event=self.stop_event):
                if self.stop_event.is_set():
                    break
                if changes:
                    self.on_changes(list(changes))
        except Exception as e:
            if not self.stop_event.is_set():
                print(f"watchfiles error for {self.folder}: {e}")

class FileInfo:
    def __init__(self, path, ext=None):
        self.path = path
        self.name = os.path.basename(path)
        self.ext = ext if ext is not None else os.path.splitext(self.name)[1].lower()
        self.size = None
        self.m_time = None
        self.c_time = None
        self.a_ratio = None
        self.n_group = None
        self.elidedname = None # for gallery
        self.hist = None
        self.color_embed = None
        self.embed = None
        self.category = ".&!"
        self.conf = None

    def getmtime(self):
        self.m_time = self.m_time if self.m_time is not None else os.path.getmtime(self.path)
        return self.m_time

    def getctime(self):
        self.c_time = self.c_time if self.c_time is not None else os.path.getctime(self.path)
        return self.c_time

    def getsize(self):
        self.size = self.size if self.size is not None else os.path.getsize(self.path)
        return self.size

    def getaspectratio(self):
       self.a_ratio = self.a_ratio if self.a_ratio is not None else Sorts.get_aspect_ratio(self.path)
       return self.a_ratio

    def getsignature(self):
        self.n_group = self.n_group if self.n_group is not None else Sorts.get_structural_signature(self.name)
        return self.n_group
    
class LogicalKey:
    import ctypes
    cmp_func = ctypes.windll.shlwapi.StrCmpLogicalW
    def __init__(self, value): self.value = value
    def __lt__(self, other): return self.cmp_func(self.value, other.value) < 0
    def __gt__(self, other): return self.cmp_func(self.value, other.value) > 0
    def __eq__(self, other): return self.cmp_func(self.value, other.value) == 0
    def __le__(self, other): return self.cmp_func(self.value, other.value) <= 0
    def __ge__(self, other): return self.cmp_func(self.value, other.value) >= 0
    def __ne__(self, other): return self.cmp_func(self.value, other.value) != 0
    def __hash__(self): return hash(self.value)

class Sorts:
    @staticmethod
    def logical_sort(files, reverse=False): return sorted(files, key=lambda x: LogicalKey(x.name), reverse=reverse)

    @staticmethod
    def name_sort(files, reverse):
        if os.name == 'nt': return Sorts.logical_sort(files, reverse=reverse)
        else:
            import re
            natural_key = lambda path: [int(t) if t.isdigit() else t.lower() for t in re.split(r'(\d+)', path.rpartition(os.sep)[2])]
            return sorted(files, key=natural_key, reverse=reverse)

    @staticmethod
    def get_aspect_ratio(file_path: str):
        ext = file_path[file_path.rfind("."):]
        try:
            import CONFIGURATION
            import av
            if ext in CONFIGURATION.Paths.VIDEO_EXTENSIONS:
                with av.open(file_path) as container:
                    stream = container.streams.video[0] if container.streams.video else None
                    if stream: width, height = (stream.cctx.width, stream.cctx.width)
                    else: return 0
            else:
                from PyQt6.QtGui import QImageReader
                size = QImageReader(file_path).size()
                if not size.isValid(): return 0
                width, height = size.width(), size.height()
        except Exception as e:
            print(e)
            return 0
        return round(width / height, 3) if width and height else 0

    @staticmethod
    def classify(text: str):
        return "#" if text.isdigit() else ("@" if text.isalpha() else "&") if text else ""

    @staticmethod
    def get_structural_signature(name: str):
        prefix_sep, prefix_txt, second_sep, suffix_txt = "", "", "", ""
        name = name.rpartition('/')[2][:name.rfind('.')]
        i = 0
        while i < len(name) and not name[i].isalnum():
            prefix_sep += name[i]; i += 1
        rem = name[i:]
        i = 0
        while i < len(rem) and rem[i].isalnum():
            prefix_txt += rem[i]; i += 1
        rem = rem[i:]
        i = 0
        while i < len(rem) and not rem[i].isalnum():
            second_sep += rem[i]; i += 1
        for char in reversed(rem):
            if char.isalnum(): suffix_txt = char + suffix_txt
            elif suffix_txt: break
        return f"{prefix_sep}?{Sorts.classify(prefix_txt)}?{second_sep}?{Sorts.classify(suffix_txt)}"

    @staticmethod
    def group_by_similarity(files):
        import collections
        groups = collections.defaultdict(list)
        for p in files: groups[p.getsignature()].append(p)
        return groups

    @staticmethod
    def smart_sort(files, reverse):
        groups = sorted(Sorts.group_by_similarity(files).values(), key=len, reverse=reverse)
        return [f for g in groups for f in Sorts.name_sort(g, True)]
    
    @staticmethod
    def prediction_sort(files, reverse, parent, on_map_loaded=None):
        import os, json
         # load from settings

        model_path = parent.settings.value("selected_model", "None", type=str)
        import CONFIGURATION
        json_path = CONFIGURATION.Paths.get_paths_json_path(model_path)

        paths_map = {}
        if os.path.exists(json_path):
            try:
                with open(json_path, "r") as f:
                    paths_map = json.load(f).get("names_2_path", {})
            except Exception as e:
                print(f"Failed parsing mapping dictionary data: {e}")

        # Trigger color generation NOW before starting the heavy inference process
        if on_map_loaded:
            on_map_loaded(paths_map)
        a = [x for x in files if x.category != ".&!"]
        b = [x for x in files if x.category == ".&!"]
        if b:
            from widgets.train import InferenceThread
            infer_thread = InferenceThread(model_path, b, paths_map)
            
            # Unpack the new lightweight parsed_data
            parsed_data, valid_paths, invalid_paths, model = infer_thread.run()

            # Iterate through the extracted tuples
            for obj, (label, conf) in zip(valid_paths, parsed_data):
                obj.category = label
                obj.conf = conf
                obj.pred_dest = paths_map.get(label, "Unknown Mapping Path")

            infer_thread.model = None

        # Consolidated sorting loop
        grouped = {}
        no_cat = []
        for x in files:
            if x.category == ".&!": no_cat.append(x)
            else: grouped.setdefault(x.category, []).append(x)
                
        for cat in grouped:
            grouped[cat].sort(key=lambda x: x.conf, reverse=True)
            
        sorted_groups = sorted(grouped.items(), key=lambda x: (len(x[1]), x[1][0].category), reverse=True)
        no_cat = Sorts.name_sort(no_cat, False)
        
        results1 = []
        for key, cat in sorted_groups:
            results1.extend(cat)
        results1.extend(no_cat)
        
        if reverse: results1.reverse()
        return results1, paths_map

    @staticmethod
    def type_sort(files, reverse):
        d = {}
        for x in files: # groups
            if d.get(x.ext): d[x.ext].append(x)
            else: d[x.ext] = [x]
        order = sorted(d, reverse=reverse)
        files = []
        for key in order:
            files.extend(Sorts.name_sort(d[key], reverse=False))
        return files

    @staticmethod
    def gen_thumb(obj, size, mode="default"):
        import CONFIGURATION
        from PyQt6.QtGui import QImage, QImageReader, QPainter
        import numpy as np
        
        obj.ext = obj.ext if hasattr(obj, 'ext') else os.path.splitext(obj.path)[1].lower()
            
        qimg = QImage()

        # Video decoding via PyAV using worker.py patterns
        if obj.ext in CONFIGURATION.Paths.VIDEO_EXTENSIONS:
            try:
                import av
                with av.open(obj.path) as container:
                    if container.streams.video:
                        stream = container.streams.video[0]
                        stream.cctx.thread_count = 0
                        target_sec = 1.5
                        if stream.duration and stream.time_base:
                            dur = float(stream.duration * stream.time_base)
                            if dur < target_sec: target_sec = dur * 0.1
                        try:
                            container.seek(int(target_sec * av.time_base))
                            stream.codec_context.skip_frame = "NONKEY"
                            frame = next(container.decode(stream))
                        except (StopIteration, av.AVError):
                            container.seek(0)
                            stream.codec_context.skip_frame = "DEFAULT"
                            frame = next(container.decode(stream))

                        src_w, src_h = frame.width, frame.height
                        scale = size / max(src_w, src_h)
                        new_w = max(1, int(src_w * scale))
                        new_h = max(1, int(src_h * scale))
                        
                        rescaled = frame.reformat(width=new_w, height=new_h, format='rgb24')
                        plane = rescaled.planes[0]
                        qimg = QImage(bytes(plane), rescaled.width, rescaled.height, plane.line_size, QImage.Format.Format_RGB888).copy()
            except Exception as e:
                print(f"PyAV thumbnail error for {os.path.basename(obj.path)}: {e}")
        else:
            # Standard image reading via QImageReader
            reader = QImageReader(obj.path)
            reader.setQuality(100)
            reader.setAutoTransform(True)
            orig_size = reader.size()
            if orig_size.isValid():
                a = QSize(size, size)
                reader.setScaledSize(orig_size.scaled(a, Qt.AspectRatioMode.KeepAspectRatio))
            qimg = reader.read()

        if qimg.isNull(): return None if mode != "letterbox" else (None, obj)

        # Handle the letterbox mode needed for PyTorch/MobileNet
        if mode == "letterbox":
            qimg = qimg.convertToFormat(QImage.Format.Format_RGB888)
            
            # Create a black square image
            padded = QImage(size, size, QImage.Format.Format_RGB888)
            padded.fill(Qt.GlobalColor.black)
            
            # Draw the original image onto the center
            painter = QPainter(padded)
            x = (size - qimg.width()) // 2
            y = (size - qimg.height()) // 2
            painter.drawImage(x, y, qimg)
            painter.end()
            
            # Extract memory safely to NumPy (copy=True is strictly required to prevent segfaults)
            ptr = padded.constBits()
            ptr.setsize(size * size * 3)
            arr = np.array(ptr, copy=True).reshape((size, size, 3))
            
            return arr, obj

        # Default GUI thumbnail return
        qimg = qimg.convertToFormat(QImage.Format.Format_RGBA8888)
        return qimg

    @staticmethod
    def histogram_sort(files, reverse):
        from concurrent.futures import ThreadPoolExecutor
        from time import perf_counter
        import numpy as np

        start = perf_counter()

        def extract_features(obj):
            try:
                # Safer check in case the attribute doesn't exist yet
                if hasattr(obj, 'hist') and obj.hist is not None: 
                    return obj.hist, obj
                
                qimg = Sorts.gen_thumb(obj, 224)
                if qimg is None or qimg.isNull(): return None, None

                w, h = qimg.width(), qimg.height()
                ptr = qimg.bits()
                ptr.setsize(qimg.sizeInBytes())
                rgb = np.array(ptr).reshape(h, w, 4)[:, :, :3]

                rgb_norm = rgb.astype(np.float32) / 255.0
                r, g, b = rgb_norm[..., 0], rgb_norm[..., 1], rgb_norm[..., 2]
                maxc, minc = rgb_norm.max(axis=-1), rgb_norm.min(axis=-1)
                range_c = maxc - minc

                v = maxc * 255.0
                s = np.where(maxc == 0, 0, range_c / np.where(maxc == 0, 1, maxc)) * 255.0
                
                rc = np.where(range_c == 0, 1, range_c)
                h_ch = np.zeros_like(maxc)
                m_r = (maxc == r)
                m_g = (maxc == g) & (~m_r)
                m_b = (maxc == b) & (~m_r) & (~m_g)
                
                h_ch[m_r] = ((g[m_r] - b[m_r]) / rc[m_r]) % 6
                h_ch[m_g] = ((b[m_g] - r[m_g]) / rc[m_g]) + 2
                h_ch[m_b] = ((r[m_b] - g[m_b]) / rc[m_b]) + 4
                h_ch = (h_ch * 30.0) % 180.0

                # ---> THE FIX <---
                # Force all "colorless" pixels into the exact same bucket.
                # 25 out of 255 is ~10%. Below this, humans just see grey/black.
                is_achromatic = (s < 25.0) | (v < 25.0)
                h_ch[is_achromatic] = 0.0
                s[is_achromatic] = 0.0

                # 3D Histogram (8 bins per channel)
                hist, _ = np.histogramdd(
                    (h_ch.ravel(), s.ravel(), v.ravel()),
                    bins=(np.linspace(0, 180, 9), np.linspace(0, 256, 9), np.linspace(0, 256, 9))
                )
                
                hist = hist.astype(np.float32)
                total = hist.sum()
                if total > 0: hist /= total

                obj.hist = hist.flatten()
                return obj.hist, obj
            except Exception: 
                return None, None

        #def extract_features(obj): # other method
        #    try:
        #        if obj.hist: return obj.hist, obj
        #        qimg = gen_thumb(obj, 224)
        #        if qimg is None or qimg.isNull(): return None, None

        #        w, h = qimg.width(), qimg.height()
        #        ptr = qimg.bits()
        #        ptr.setsize(qimg.sizeInBytes())
        #        rgb = np.array(ptr).reshape(h, w, 4)[:, :, :3]

        #        rgb_norm = rgb.astype(np.float32) / 255.0
        #        r, g, b = rgb_norm[..., 0], rgb_norm[..., 1], rgb_norm[..., 2]
        #        maxc, minc = rgb_norm.max(axis=-1), rgb_norm.min(axis=-1)
        #        range_c = maxc - minc

        #        v = maxc * 255.0
        #        s = np.where(maxc == 0, 0, range_c / np.where(maxc == 0, 1, maxc)) * 255.0
        #        
        #        rc = np.where(range_c == 0, 1, range_c)
        #        h_ch = np.zeros_like(maxc)
        #        m_r = (maxc == r)
        #        m_g = (maxc == g) & (~m_r)
        #        m_b = (maxc == b) & (~m_r) & (~m_g)
        #        
        #        h_ch[m_r] = ((g[m_r] - b[m_r]) / rc[m_r]) % 6
        #        h_ch[m_g] = ((b[m_g] - r[m_g]) / rc[m_g]) + 2
        #        h_ch[m_b] = ((r[m_b] - g[m_b]) / rc[m_b]) + 4
        #        h_ch = (h_ch * 30.0) % 180.0

        #        # 3D Histogram (8 bins per channel)
        #        hist, _ = np.histogramdd((h_ch.ravel(), s.ravel(), v.ravel()),bins=(np.linspace(0, 180, 9), np.linspace(0, 256, 9), np.linspace(0, 256, 9)))
        #        
        #        hist = hist.astype(np.float32)
        #        total = hist.sum()
        #        if total > 0: hist /= total

        #        obj.hist = hist.flatten()
        #        return obj.hist, obj
        #    except Exception: return None, None

        presort = Sorts.name_sort(files, reverse=False)
        
        with ThreadPoolExecutor(max_workers=max(1, 4 - 1)) as executor:
            results = list(executor.map(extract_features, presort))

        features_list = [f for f, o in results if f is not None]
        objs_to_encode = [o for f, o in results if o is not None]

        if not objs_to_encode: return

        unvisited = list(range(len(features_list)))
        current_idx = unvisited.pop(0)
        order = [current_idx]

        def bhattacharyya_dist(h1, h2):
            bc = np.sum(np.sqrt(h1 * h2))
            return np.sqrt(max(0.0, 1.0 - bc))

        while unvisited:
            best_local, min_dist = -1, float('inf')
            curr_feat = features_list[current_idx]

            for i, cand_idx in enumerate(unvisited):
                dist = bhattacharyya_dist(curr_feat, features_list[cand_idx])
                if dist < min_dist:
                    min_dist, best_local = dist, i

            current_idx = unvisited.pop(best_local)
            order.append(current_idx)

        ordered_objs = [objs_to_encode[idx] for idx in order]
        loaded_paths = {o.path for o in objs_to_encode}
        remaining = [o for o in files if o.path not in loaded_paths]

        files[:] = ordered_objs + remaining
        if not reverse: files.reverse()

        print(f"✅ PyQt6 Color Sort complete: {len(ordered_objs)} images in {perf_counter()-start:.4f}s")

        return files

    @staticmethod
    def similarity_sort(files, reverse=False):
        from PIL import Image
        import numpy as np
        from concurrent.futures import ThreadPoolExecutor, as_completed
        from time import perf_counter
        BATCH_SIZE = 64
        PRESET = 1 
        start = perf_counter()
        TARGET_SIZE = 224  

        def load_images_threadsafe(files):
            """Load, resize, and pad images with black bars to TARGET_SIZE using QImage (multi-threaded)."""
            images = [None] * len(files)
            objs = [None] * len(files)

            with ThreadPoolExecutor(max_workers=max(1, 4 - 1), thread_name_prefix="mobilenet_thumbs") as executor:
                # FIX: Correctly map enumerate values to prevent unpack crashing
                futures = {
                    executor.submit(Sorts.gen_thumb, obj, size=TARGET_SIZE, mode="letterbox"): i 
                    for i, obj in enumerate(files)
                }

                for f in as_completed(futures):
                    i = futures[f]
                    result = f.result()
                    if isinstance(result, tuple):
                        img, obj = result
                        if img is not None and obj is not None:
                            images[i] = img
                            objs[i] = obj

            # Filter out failed loads while preserving order
            valid = [(img, obj) for img, obj in zip(images, objs) if img is not None and obj is not None]
            if not valid: 
                return np.empty((0, TARGET_SIZE, TARGET_SIZE, 3), dtype=np.uint8), []

            images_out, objs_out = zip(*valid)
            return np.stack(images_out), list(objs_out)

        def get_mobilenet_embeddings(images):
            import torch
            import torchvision.transforms as T
            import torchvision.models as models
            from torchvision.models import MobileNet_V2_Weights
            
            device = "cuda" if torch.cuda.is_available() else "cpu"
            model = models.mobilenet_v2(weights=MobileNet_V2_Weights.IMAGENET1K_V1).to(device)
            model.eval()
            
            preprocess = T.Compose([
                T.Resize(224),
                T.CenterCrop(224),
                T.ToTensor(),
                T.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225])
            ])
            
            all_emb = []
            with torch.no_grad():
                for i in range(0, len(images), BATCH_SIZE):
                    print("Embed:", i+BATCH_SIZE)
                    batch = images[i:i+BATCH_SIZE]
                    batch_tensor = torch.stack([preprocess(Image.fromarray(img)) for img in batch]).to(device)
                    feats = model.features(batch_tensor)
                    pooled = torch.nn.functional.adaptive_avg_pool2d(feats, (1, 1)).view(len(batch), -1)
                    all_emb.append(pooled.cpu().numpy())
                    
            embeddings = np.concatenate(all_emb, axis=0)
            embeddings /= np.linalg.norm(embeddings, axis=1, keepdims=True)
            return embeddings

        def get_dominant_center_color(img, crop_ratio=0.6, similarity_threshold=32):
            try:
                img_f = img.astype(np.float32)
                h, w, _ = img_f.shape
                ch, cw = int(h * crop_ratio), int(w * crop_ratio)
                top, left = (h - ch) // 2, (w - cw) // 2
                center_crop = img_f[top:top+ch, left:left+cw].reshape(-1, 3)
                mask = np.ones((h, w), dtype=bool)
                mask[top:top+ch, left:left+cw] = False
                background_crop = img_f[mask].reshape(-1, 3)
                if len(background_crop) == 0: return np.median(center_crop, axis=0)
                bg_median = np.median(background_crop, axis=0)
                dists = np.linalg.norm(center_crop - bg_median[None, :], axis=1)
                fg_pixels = center_crop[dists > similarity_threshold]
                if len(fg_pixels) == 0: fg_pixels = center_crop
                dominant_color = np.median(fg_pixels, axis=0)
                return np.clip(dominant_color, 0, 255)
            except Exception: 
                return np.median(img_f.reshape(-1, 3), axis=0)

        def get_median_center_color(img, crop_ratio=0.5):
            try:
                h, w, _ = img.shape
                ch, cw = int(h * crop_ratio), int(w * crop_ratio)
                top = (h - ch) // 2
                left = (w - cw) // 2
                crop = img[top:top+ch, left:left+cw]
                return np.median(crop.reshape(-1, 3), axis=0)
            except Exception: 
                return np.zeros(3)

        def get_order_tsp(combined, k=20):
            import numpy as np
            X = np.asarray(combined, dtype=np.float32)
            n = len(X)
            if n == 0:
                return []
            if n == 1:
                return [0]

            # Pairwise squared L2 distances: ||a - b||^2 = ||a||^2 + ||b||^2 - 2 a.b
            sq_norms = np.sum(X * X, axis=1, keepdims=True)
            dist2 = np.maximum(sq_norms + sq_norms.T - 2.0 * (X @ X.T), 0.0)
            np.fill_diagonal(dist2, np.inf)

            k_eff = min(k, n - 1)
            knn_idx = np.argpartition(dist2, kth=k_eff - 1, axis=1)[:, :k_eff]
            # Sort each row's k neighbors by actual distance
            row_arange = np.arange(n)[:, None]
            knn_idx = knn_idx[row_arange, np.argsort(dist2[row_arange, knn_idx], axis=1)]

            visited = np.zeros(n, dtype=bool)
            order = [0]
            visited[0] = True

            for _ in range(1, n):
                last = order[-1]
                next_idx = -1

                for nb in knn_idx[last]:
                    if not visited[nb]:
                        next_idx = int(nb)
                        break

                if next_idx == -1:
                    # Exact fallback to closest remaining unvisited node
                    cand = dist2[last].copy()
                    cand[visited] = np.inf
                    next_idx = int(np.argmin(cand))

                order.append(next_idx)
                visited[next_idx] = True

            return order

        # START OF SIMILARITY LOGIC
        test = sorted(files, key=lambda x: getattr(x, 'name', ''))
        test1 = [x for x in test if x.color_embed is None and x.embed is None]
        test2 = [x for x in test if x.color_embed is not None and x.embed is not None]
        test = test1
        objs_with_both = []
        images, objs_to_encode = load_images_threadsafe(test)
        
        if not objs_to_encode and not test2:
            print("No valid images could be loaded — aborting similarity sort.")
            return

        alpha = 0.7 if PRESET == 1 else 0.4

        if objs_to_encode:
            with ThreadPoolExecutor(max_workers=max(1, 4-1), thread_name_prefix="mobilenet-colors") as executor:
                func = get_dominant_center_color if PRESET == 1 else get_median_center_color
                futures = {executor.submit(func, img): i for i, img in enumerate(images)}
                dominant_colors = [None] * len(images)

                for f in as_completed(futures):
                    i = futures[f]
                    dominant_colors[i] = f.result()

            color_emb_new = np.array(dominant_colors, dtype=np.float32)

            for obj, col in zip(objs_to_encode, color_emb_new):
                obj.color_embed = np.asarray(col, dtype=np.float32)

            embeddings_new = get_mobilenet_embeddings(images)
            for obj, emb in zip(objs_to_encode, embeddings_new):
                obj.embed = np.asarray(emb, dtype=np.float32)

            objs_with_both = [obj for obj in test if getattr(obj, "embed", None) is not None and getattr(obj, "color_embed", None) is not None]
        objs_with_both.extend(test2)
        if len(objs_with_both) == 0:
            print("No objects with both embed and color_embed — aborting.")
            return
        
        all_emb = np.vstack([np.asarray(obj.embed, dtype=np.float32).reshape(1, -1) for obj in objs_with_both])
        color_emb = np.vstack([np.asarray(obj.color_embed, dtype=np.float32).reshape(1, -1) for obj in objs_with_both])

        norms = np.linalg.norm(color_emb, axis=1, keepdims=True)
        norms[norms == 0] = 1e-8
        color_emb /= norms

        combined = np.concatenate([alpha * all_emb, (1 - alpha) * color_emb], axis=1)
        order = get_order_tsp(combined)

        ordered_objs = [objs_with_both[idx] for idx in reversed(order)]

        remaining = [o for o in files if o not in objs_with_both]
        files[:] = ordered_objs + remaining
        
        if reverse: files.reverse()
        print("Reorder nearest time:", perf_counter() - start)
        return files
    
class FileManager(QObject):
    directory_loaded = pyqtSignal(int)
    files_changed = pyqtSignal()
    item_removed = pyqtSignal(str)
    selection_changed = pyqtSignal()
    cut_changed = pyqtSignal()
    active_changed = pyqtSignal(int)
    load_neighbours = pyqtSignal(int)

    def __init__(self, parent, settings):
        super().__init__()
        self.parent = parent
        self.cancel_list = set()
        self.cat_to_path = {}
        self.settings = settings
        self.cat_to_color = settings.value("cat_to_color", {}, type=dict)
        self.directory_path, self.image_files = "", []
        self.path_to_index, self.selected_indices, self.cut_indices, self.undo_stack, self.redo_stack = {}, set(), set(), [], []
        self.active_index = -1
        self.current_sort, self.sorting_in_progress, self.current_ascending, self.model = "name", False, True, None

        def helper():
            self.parent.viewer.update_stats()
            if not self.directory_path: return
            if not hasattr(self, "osd_notification"):
                from misc import OSDNotification
                self.osd_notification = OSDNotification(parent.viewer)
                self.osd_notification.show_message(os.path.basename(self.directory_path))
            else:
                self.osd_notification.show_message(os.path.basename(self.directory_path))
            
            
        self.directory_loaded.connect(helper)

        self._watcher_stop = None
        self._watcher_thread = None
        self._pending_watch_events = []
        self._watch_lock = threading.Lock()
        self._watch_ignore_until = {}  # norm_path -> monotonic timestamp

        self._watch_debounce_timer = QTimer(self)
        self._watch_debounce_timer.setSingleShot(True)
        self._watch_debounce_timer.setInterval(120)
        self._watch_debounce_timer.timeout.connect(self._flush_watch_events)

    def _norm_path(self, p: str) -> str:
        return os.path.normcase(os.path.abspath(p))

    def _ignore_watch_paths(self, paths, seconds: float = 1.5):
        until = time.monotonic() + seconds
        with self._watch_lock:
            for p in paths:
                self._watch_ignore_until[self._norm_path(p)] = until

    def start_watching(self, folder_path: str):
        self.stop_watching()
        if not folder_path or not os.path.isdir(folder_path):
            return

        stop_event = threading.Event()
        self._watcher_stop = stop_event

        def on_changes(changes):
            with self._watch_lock:
                self._pending_watch_events.extend(changes)
            # Marshal onto FileManager's GUI thread
            QTimer.singleShot(0, self._watch_debounce_timer.start)

        thread = _FolderWatcherThread(folder_path, on_changes, stop_event)
        self._watcher_thread = thread
        thread.start()

    def stop_watching(self):
        if self._watcher_stop is not None:
            self._watcher_stop.set()
        self._watcher_stop = None
        self._watcher_thread = None
        self._watch_debounce_timer.stop()
        with self._watch_lock:
            self._pending_watch_events.clear()

    def _flush_watch_events(self):
        import CONFIGURATION

        with self._watch_lock:
            events = self._pending_watch_events
            self._pending_watch_events = []
            now = time.monotonic()
            expired = [k for k, t in self._watch_ignore_until.items() if t <= now]
            for k in expired:
                del self._watch_ignore_until[k]
            ignored = set(self._watch_ignore_until.keys())

        if not events or not self.directory_path:
            return

        allow_videos = self.parent.settings.value("allow_videos", True, type=bool)
        valid_exts = (
            CONFIGURATION.Paths.VALID_EXTENSIONS
            if allow_videos
            else CONFIGURATION.Paths.VALID_EXTENSIONS - CONFIGURATION.Paths.VIDEO_EXTENSIONS
        )

        added, removed, modified = [], [], []
        for change, raw_path in events:
            norm = self._norm_path(raw_path)
            if norm in ignored:
                continue
            ext = os.path.splitext(raw_path)[1].lower()
            if ext not in valid_exts:
                continue
            from watchfiles import Change, watch
            if change == Change.added:
                if os.path.isfile(raw_path):
                    added.append(raw_path)
            elif change == Change.deleted:
                removed.append(raw_path)
            elif change == Change.modified:
                if os.path.isfile(raw_path):
                    modified.append(raw_path)

        if removed:
            self.remove_items(removed)

        for path in added:
            self.add_item(path)

        if modified:
            modified_in_model = [p for p in modified if p in self.path_to_index]
            if modified_in_model:
                for p in modified_in_model:
                    info = self.image_files[self.path_to_index[p]]
                    info.size = None
                    info.m_time = None
                    info.elidedname = None
                    self.item_removed.emit(p)
                self.files_changed.emit()

    def set_sort(self):
        if self.image_files:
            def helper():
                self.undo_stack.clear(); self.redo_stack.clear()
                path = self.image_files[self.active_index]
                self.image_files = self.sort_files(self.image_files)
                self._rebuild_index_map()
                self.active_index = self.path_to_index[path.path]
                self.directory_loaded.emit(self.active_index)
            sort_by = self.parent.settings.value("sort_method", "name", type=str).lower()
            if sort_by in ("aspect ratio", "histogram", "similarity", "prediction"):
                if not hasattr(self, "osd_notification"):
                    from misc import OSDNotification
                    self.osd_notification = OSDNotification(self.parent.viewer)
                self.osd_notification.show_message("Sorting...")
            threading.Thread(target=helper, daemon=True).start()

    def scan_directory(self, path="", update_viewer=False, premade_list=None, initial_path=None, force_active=None):
        import CONFIGURATION
        def scan():
            self.image_files.clear(); self.selected_indices.clear(); self.cut_indices.clear(); self.undo_stack.clear(); self.redo_stack.clear()
            self.active_index = -1
            VALID_EXT = CONFIGURATION.Paths.VALID_EXTENSIONS if self.parent.settings.value("allow_videos", True, type=bool) else CONFIGURATION.Paths.VALID_EXTENSIONS-CONFIGURATION.Paths.VIDEO_EXTENSIONS
            def test():
                files = []
                with os.scandir(path) as entries:
                    for e in entries:
                        if e.is_file():
                            ext = os.path.splitext(e.name)[1].lower()
                            if ext in VALID_EXT:
                                files.append(FileInfo(e.path, ext))
                return files
            if premade_list:
                files = []
                for e in premade_list:
                    if os.path.isfile(e):
                        ext = os.path.splitext(e)[1].lower()
                        if ext in VALID_EXT:
                            files.append(FileInfo(e, ext))

                self.image_files = self.sort_files(files)
                
            elif os.path.exists(path):
                files = test()
                self.image_files = self.sort_files(files)

            if initial_path:
                flag = False
                for x in self.image_files:
                    x.path == initial_path
                    flag = True
                    break
                if not flag:
                    ext = os.path.splitext(os.path.basename(initial_path))[1].lower()
                    mockup = FileInfo(initial_path, ext)
                    self.image_files = [mockup]

                ext = os.path.splitext(os.path.basename(initial_path))[1].lower()
                mockup = FileInfo(initial_path, ext)
            
            self._rebuild_index_map()
            self.active_index = 0 if self.image_files else -1
            if force_active is not None: self.active_index = len(self.image_files)-1 if force_active == -1 else 0

            if initial_path and self.path_to_index.get(initial_path): 
                self.active_index = self.path_to_index[initial_path]

            self.directory_loaded.emit(self.active_index)
            if update_viewer: self.active_changed.emit(self.active_index)
            else: self.load_neighbours.emit(self.active_index)
 
        self.directory_path = path
        threading.Thread(target=scan, daemon=True).start()
        
        if not premade_list:
            self.start_watching(path)
        else:
            self.stop_watching()

    def sort_files(self, files) -> list:
        self.sorting_in_progress = True
        sort_by = self.parent.settings.value("sort_method", "name", type=str).lower()
        reverse = self.parent.settings.value("sort_order", "ascending", type=str).lower() == "descending"

        match sort_by:
            case "date modified": files.sort(key=lambda x: x.getmtime(), reverse=reverse)
            case "date created": files.sort(key=lambda x: x.getctime(), reverse=reverse)
            case "size": files.sort(key=lambda x: x.getsize(), reverse=reverse)
            case "aspect ratio": files.sort(key=lambda x: x.getaspectratio(), reverse=reverse)
            case "type": files = Sorts.type_sort(files, reverse)
            case "name groups": files = Sorts.smart_sort(files, reverse)
            case "histogram": files = Sorts.histogram_sort(files, reverse)
            case "similarity": files = Sorts.similarity_sort(files, reverse)
            case "prediction":
                import threading
                from widgets.destinations import ColorWorker

                def helper(p, c, key):
                    r, g, b = int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)
                    self.cat_to_color[key] = (r, g, b)
                    self.settings.setValue("cat_to_color", self.cat_to_color)

                # This starts early generation while inference runs
                def start_colors_early(paths_map):
                    def worker_spawner():
                        # Save references to avoid garbage collection if they are QThreads
                        for key, path in paths_map.items():
                            if key in self.cat_to_color: continue
                            if key in self.cancel_list: continue
                            worker = ColorWorker(path)
                            worker.signals.finished.connect(lambda p, c, k=key: helper(p, c, k))
                            worker.run() # Fallback inside our background python thread
                            if hasattr(self.parent, "gallery_widget"): self.parent.gallery_widget.update()

                    # Spawn immediately in background so it doesn't block inference preparation
                    threading.Thread(target=worker_spawner, daemon=True).start()

                model_path = self.parent.settings.value("selected_model", "None", type=str)

                if model_path != "None":
                    # Pass the callback function down to prediction_sort
                    files, cat_to_path = Sorts.prediction_sort(files, reverse, self.parent, on_map_loaded=start_colors_early)
                    self.cat_to_path = cat_to_path
                    categories_all = set([x for x in cat_to_path.keys()])
                    categories_seen = set([x.category for x in files])
                    categories_to_cancel = categories_all.difference(categories_seen)
                    self.cancel_list = categories_to_cancel
                
            case _: files = Sorts.name_sort(files, reverse)

        self.sorting_in_progress = False
        return files

    def _rebuild_index_map(self):
        self.path_to_index = {f.path: idx for idx, f in enumerate(self.image_files)}

    def add_item(self, file_path: str):
        # file watcher adds or undo adds using this. for undo, we can just save the index and insert to there. file watcher must insert using sort, so we must save some metadata to each path.
        if not os.path.exists(file_path) or file_path in self.path_to_index: return
        self.image_files.append(FileInfo(file_path)) # file class which stores "sort_info"(for aspect ratio, date, created, size, type, name group results)
        self.image_files = self.sort_files(self.image_files) # will check whether it has the info, if not, it populates it.        
        self._rebuild_index_map()
        insert_idx = self.path_to_index[file_path]
        self.selected_indices = {s + 1 if s >= insert_idx else s for s in self.selected_indices} # change to paths maybe?

        self.active_index = insert_idx
        self.active_changed.emit(self.active_index)
        self.files_changed.emit()

    def remove_items(self, file_paths: list[str]):
        to_remove = [p for p in file_paths if p in self.path_to_index]
        self.parent.gallery_widget.canvas.cancel_animations_for_paths(file_paths, evict_cache=True)
        
        if not to_remove: return
        indices_to_remove = sorted([self.path_to_index[p] for p in to_remove], reverse=True)
        removed_set = set(indices_to_remove)

        for idx in indices_to_remove: self.image_files.pop(idx)
        self._rebuild_index_map()

        self.selected_indices = {sel - sum(1 for i in indices_to_remove if i < sel) for sel in self.selected_indices if sel not in removed_set}
        if not self.image_files: self.active_index = -1
        else:
            shift = sum(1 for i in indices_to_remove if i < self.active_index)
            self.active_index = min(max(0, self.active_index - shift), len(self.image_files) - 1)

        self.active_changed.emit(self.active_index)
        for p in to_remove: self.item_removed.emit(p)
        self.files_changed.emit()

    def remove_item(self, file_path: str):
        self.remove_items([file_path])

    def undo_last_action(self):
        if not self.undo_stack: return
        action, current_path, restore_path, index = self.undo_stack.pop()
        self.redo_stack.append((action, current_path, restore_path, index))
        try:
            if action == "trash":
                if os.name == 'nt':
                    import winshell
                    for item in winshell.recycle_bin():
                        if os.path.normpath(item.original_filename()) == os.path.normpath(restore_path):
                            if not os.path.exists(restore_path):
                                item.undelete()
                                self.add_item(restore_path)
                            else: 
                                print("Can't restore, file already exists. Skipping.")
                            break
                            
                elif os.name == 'posix':
                    import shutil
                    # --- LINUX IMPLEMENTATION ---
                    trash_info_dir = os.path.expanduser('~/.local/share/Trash/info')
                    trash_files_dir = os.path.expanduser('~/.local/share/Trash/files')

                    if os.path.exists(trash_info_dir) and os.path.exists(trash_files_dir):
                        for info_filename in os.listdir(trash_info_dir):
                            if not info_filename.endswith('.trashinfo'):
                                continue
                            
                            info_file_path = os.path.join(trash_info_dir, info_filename)
                            
                            # Read the .trashinfo file to find the original path
                            original_path = None
                            with open(info_file_path, 'r', encoding='utf-8') as f:
                                for line in f:
                                    if line.startswith('Path='):
                                        # The FreeDesktop spec requires Paths to be URL-encoded
                                        original_path = urllib.parse.unquote(line.strip()[5:])
                                        break
                            
                            if original_path and os.path.normpath(original_path) == target_restore_path:
                                if not os.path.exists(restore_path):
                                    # The actual trashed file has the same exact base name as its info file
                                    trashed_item_name = info_filename[:-10] # remove '.trashinfo'
                                    trashed_file_path = os.path.join(trash_files_dir, trashed_item_name)
                                    
                                    if os.path.exists(trashed_file_path):
                                        # Move the file back
                                        shutil.move(trashed_file_path, restore_path)
                                        self.add_item(restore_path)
                                        
                                        # Crucial: Delete the metadata file so Linux doesn't leave an orphan behind
                                        os.remove(info_file_path)
                                        break
            elif action in ('move', 'rename') and os.path.exists(current_path):
                import shutil
                if os.path.exists(restore_path): return
                if action == 'move':
                    shutil.move(current_path, restore_path)
                    self.add_item(restore_path)
                else:
                    os.rename(current_path, restore_path)
                    if current_path in self.path_to_index:
                        idx = self.path_to_index[current_path]
                        self.image_files[idx] = FileInfo(restore_path)
                        self._rebuild_index_map()
                        self.files_changed.emit()
        except Exception as e: print("UNDO FAILED", e)

    def redo_last_undo(self):
        if not self.redo_stack: return
        action, current_path, restore_path, index = self.redo_stack.pop() # restore path is the original path, current_path is where it was before UNDO.
        
        if action == "move":
            self.move_items(os.path.dirname(current_path), (restore_path,))
        elif action == "trash":
            self.trash(self.path_to_index(restore_path)) # should be same as index, though
            
        self.undo_stack.append((action, current_path, restore_path, index))


    def set_active_index(self, index: int):
        index = max(0, index)
        if -1 <= index < len(self.image_files):
            self.active_index = index
            self.active_changed.emit(self.active_index)
            if index != -1: self.parent.settings.setValue("previous_location", self.image_files[index].path)

    def navigate(self, direction: int):
        if self.image_files:
            idx = self.active_index + direction
            if idx < 0: self.previous_folder()
            elif idx >= len(self.image_files): self.next_folder()
            elif idx != self.active_index: self.set_active_index(idx)
        else: 
            idx = 0 + direction
            if idx < 0: self.previous_folder()
            elif idx >= len(self.image_files): self.next_folder()

    def previous_folder(self):
        if hasattr(self.parent, "explorer_dock") and self.parent.explorer_dock is not None:
            a = self.parent.settings.value("eol_behaviour", "", type=str)
            if a == "Next Folder": self.parent.explorer_dock.navigate_up() # dig deepest subdir
            elif a == "Loop": self.set_active_index(len(self.image_files)-1) if len(self.image_files) != 1 else None
    
    def next_folder(self):
        if hasattr(self.parent, "explorer_dock") and self.parent.explorer_dock is not None:
            a = self.parent.settings.value("eol_behaviour", "", type=str)
            if a == "Next Folder": self.parent.explorer_dock.navigate_down() # nav to either one down or expand current for next subdir
            elif a == "Loop": self.set_active_index(0) if len(self.image_files) != 1 else None
            
    def set_selection(self, indices: set): self.selected_indices = indices; self.selection_changed.emit()
    
    def select_all(self): 
        if not self.selected_indices:
            self.set_selection(set(range(len(self.image_files))))
        else: 
            self.set_cut_indices(set())
            QApplication.clipboard().clear()
            self.set_selection(set())

    def set_cut_indices(self, indices: set): self.cut_indices = indices; self.cut_changed.emit()

    def move_active_item(self, destination_path, force_current=False):
        if self.selected_indices and not force_current: self.move_items(destination_path, [self.image_files[i].path for i in self.selected_indices])
        elif self.active_index != -1: self.move_items(destination_path, [self.image_files[self.active_index].path])

    def move_items(self, destination_path, file_paths):
        def helper(destination_path, file_paths):
            success = []
            from misc import FileConflictDialog
            import shutil
            for path in file_paths:
                try:
                    dest = os.path.join(destination_path, os.path.basename(path))
                    skip = False
                    while os.path.exists(dest):
                        dialog = FileConflictDialog(path, dest, parent=self.parent)
                        if dialog.exec() == QDialog.DialogCode.Accepted: dest = dialog.new_path
                        else: skip = True; break
                    if skip: continue
                    shutil.move(path, dest)
                    success.append(path)
                    self.undo_stack.append(('move', dest, path, self.path_to_index.get(path, -1)))
                except Exception as e: print(f"Move failed: {e}")
            if success: self.remove_items(success)
        if hasattr(self.parent, "gallery_widget") and self.parent.gallery_widget:
            self.parent.gallery_widget.canvas.cancel_animations_for_paths(file_paths, evict_cache=True)

        self.parent.viewer._cleanup_media()
        QTimer.singleShot(0, lambda: helper(destination_path, file_paths))

    def copy_to_clipboard(self, indexes, cut=False):
        def helper(indexes, cut):
            self.set_cut_indices(set(indexes) if cut else set())
            mime = QMimeData()
            mime.setUrls([QUrl.fromLocalFile(self.image_files[idx].path) for idx in indexes])
            if cut:
                flags = QByteArray()
                flags.append(b'\x02\x00\x00\x00')
                mime.setData("Preferred DropEffect", flags)
            QApplication.clipboard().setMimeData(mime)

        if cut and hasattr(self.parent, "gallery_widget") and self.parent.gallery_widget:
            paths = [self.image_files[idx].path for idx in indexes if 0 <= idx < len(self.image_files)]
            self.parent.gallery_widget.canvas.cancel_animations_for_paths(paths, evict_cache=False)

        if not indexes and self.active_index != -1: indexes = {self.active_index}
        if cut: self.selected_indices = indexes # so when select_all toggles, it can deactivate the cut.
        if self.active_index in indexes: 
            self.parent.viewer._cleanup_media(freeze=True)
        QTimer.singleShot(0, lambda: helper(indexes, cut))

    def copy_paths_to_clipboard(self, indexes=None, path=None):
        if not indexes and not path: return
        path = path or "\n".join(self.image_files[idx].path for idx in indexes)
        QApplication.clipboard().setText(path)
        self.set_cut_indices(set())

    def open_in_explorer(self, indexes=None, path=None):
        if not indexes and not path: return
        path = path if path else self.image_files[next(iter(indexes))].path
        if os.path.exists(path):
            try:
                
                if sys.platform == 'win32': 
                    import subprocess
                    subprocess.Popen(f'explorer /select,"{path}"')
                else: 
                    from PyQt6.QtGui import QDesktopServices
                    QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path)))
            except Exception as e: print("Explorer error:", e)

    def trash(self, indexes=None):
        def helper(indexes):
            try:
                trashed = []
                if indexes is None:
                    indexes = self.selected_indices if self.active_index != -1 and self.active_index in self.selected_indices else [self.active_index]
                for idx in sorted(indexes, reverse=True):
                    path = self.image_files[idx].path
                    try:
                        import send2trash
                        send2trash.send2trash(os.path.normpath(path))
                        trashed.append(path)
                        self.undo_stack.append(('trash', None, path, idx))
                    except Exception as e: 
                        print("Trash failed:", e); continue
            except Exception as e:
                print(e)
                
            if trashed: self.remove_items(trashed)
        self.parent.viewer._cleanup_media()
        if indexes is None and self.image_files:
            indexes = self.selected_indices if self.active_index != -1 and self.active_index in self.selected_indices else [self.active_index]
            paths = [x.path for x in self.image_files]
            for path in [x.path for x in self.image_files]:
                self.parent.gallery_widget.canvas._stop_movie(path)
            self.parent.gallery_widget.canvas.cancel_animations_for_paths(paths, evict_cache=True)
        QTimer.singleShot(0, lambda: helper(indexes))

    def rename(self, index=None):
        if index is None and self.active_index != -1: index = self.active_index
        old_path = self.image_files[index].path
        directory = os.path.dirname(old_path)
        new_name, ok = QInputDialog.getText(self.parent, "Rename File", "Enter new file name:", text=os.path.basename(old_path))
        if not ok or not new_name.strip(): return
        new_path = os.path.join(directory, new_name.strip())
        skip = False
        from misc import FileConflictDialog
        while os.path.exists(new_path):
            dialog = FileConflictDialog(old_path, new_path, parent=self.parent)
            if dialog.exec() == QDialog.DialogCode.Accepted: new_path = dialog.new_path
            else: skip = True; break
        if skip: return
        self.parent.viewer._cleanup_media()

        def helper(old_path, new_path):
            try:
                os.rename(old_path, new_path)
                self.image_files[index] = FileInfo(new_path)
                self._rebuild_index_map()
                self.undo_stack.append(('rename', new_path, old_path, index))
                self.files_changed.emit()
                self.parent.viewer.load_active_image(index)
            except Exception as e: print(f"Rename failed: {e}")
        QTimer.singleShot(0, lambda: helper(old_path, new_path))

    def open_dialogue(self):
        import CONFIGURATION
        a, b = QFileDialog.getOpenFileName(None, "Select file(s)", self.parent.settings.value("last_opened", None, type=str), f"Images: ({" ".join([f"*{x}" for x in CONFIGURATION.Paths.VALID_EXTENSIONS])})")
        self.parent.settings.setValue("last_opened", os.path.dirname(a))
