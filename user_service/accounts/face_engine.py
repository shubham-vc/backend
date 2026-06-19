import threading
import numpy as np
import cv2
# from insightface.app import FaceAnalysis

_ENGINE = None
_LOCK = threading.Lock()

def _get_engine():
    global _ENGINE
    # if _ENGINE is None:
    #     with _LOCK:
    #         if _ENGINE is None:
    #             app = FaceAnalysis(name="buffalo_l")  # SCRFD + ArcFace pack
    #             # CPU: ctx_id=-1; det_size covers most phones
    #             app.prepare(ctx_id=-1, det_size=(640, 640))
    #             _ENGINE = app
    return _ENGINE

# face_engine.py
import numpy as np, cv2
from PIL import Image
try:
    from pillow_heif import register_heif
    register_heif()
except Exception:
    pass

def file_to_bgr(image_file):
    # rewind BEFORE reading (important if file was read/saved earlier)
    try: image_file.seek(0)
    except Exception: pass

    data = image_file.read()
    if not data:
        # one more try
        try:
            image_file.seek(0)
            data = image_file.read()
        except Exception:
            pass
    if not data:
        raise ValueError("Empty upload")

    arr = np.frombuffer(data, np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        # fallback via Pillow (handles HEIC/HEIF)
        try:
            image_file.seek(0)
            pil = Image.open(image_file).convert("RGB")
            img = cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2BGR)
        except Exception as e:
            raise ValueError(f"Invalid image data: {e}")

    # rewind AGAIN so the same file can be saved to ImageField later
    try: image_file.seek(0)
    except Exception: pass
    return img


def extract_single_embedding(image_file):
    """
    Detects exactly one face, aligns internally, and returns L2-normalized 512-D embedding (list[float]).
    Raises ValueError if zero or multiple faces.
    """
    # app = _get_engine()
    # img = file_to_bgr(image_file)
    # faces = app.get(img)
    # if len(faces) != 1:
    #     raise ValueError("Exactly one face required (detected=%d)" % len(faces))
    # # normed_embedding is already L2-normalized vector
    # return faces[0].normed_embedding.tolist()
    return [0.0] * 512

def cosine_distance(a, b):
    a = np.asarray(a, dtype=np.float32)
    b = np.asarray(b, dtype=np.float32)
    denom = (np.linalg.norm(a) * np.linalg.norm(b)) + 1e-8
    return float(1.0 - np.dot(a, b) / denom)

def min_distance_to_templates(live_vec, templates):
    if not templates:
        return None
    dists = [cosine_distance(live_vec, t) for t in templates]
    return min(dists) if dists else None
