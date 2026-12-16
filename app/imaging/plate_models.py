"""The two trained plate detectors behind the release rule of ADR-137, and the text
detector of ADR-157's small-plate pass.

- **LPD-YuNet** (OpenCV Zoo, Apache-2.0, trained on Chinese plates), run through OpenCV's
  `cv2.dnn` (ADR-055). Its outputs (`loc`, `conf`, `iou` per prior box) are decoded here:
  each prior carries the four corners of a plate; the box is their bounding rectangle and
  the score is sqrt(class score x predicted IoU), as the model's authors define it.
- **YOLOv9-t, 640, end-to-end** (open-image-models, weights published under MIT), run
  through ONNX Runtime: it applies its own non-maximum suppression and answers rows of
  (batch, x0, y0, x1, y1, class, score) in the letterboxed 640 x 640 input.

- **PP-OCRv3 text detection, English** (OpenCV Zoo, Apache-2.0), run through OpenCV's
  `cv2.dnn.TextDetectionModel_DB` (ADR-055): it finds rows of text of any kind. Its
  boxes are the bounding rectangles of the rows it reports; the score is the model's.

The files are committed under `app/imaging/models/` with their licences. A file that is
missing or whose SHA-256 differs from the one pinned below raises DetectorUnavailable, so
the photo is held (`image_detector_failed`), never released on a model nobody checked.
Models load on first use only. Each answers boxes `(x0, y0, x1, y1, score)` in the pixels
of the image given, unfiltered; the release rule lives in `app.imaging.detectors`.
"""

from __future__ import annotations

import functools
import hashlib
import threading
from itertools import product
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import numpy as np
    from numpy.typing import NDArray

MODELS = Path(__file__).resolve().parent / "models"

LPD_FILE = "license_plate_detection_lpd_yunet_2023mar.onnx"
LPD_SHA256 = "6d4978a7b6d25514d5e24811b82bfb511d166bdd8ca3b03aa63c1623d4d039c7"
YOLO_FILE = "yolo-v9-t-640-license-plates-end2end.onnx"
YOLO_SHA256 = "c3c1026ca7d0585dd88084d68182dd897113712fa734ae1557ca70174440c076"
TEXT_FILE = "text_detection_en_ppocrv3_2023may.onnx"
TEXT_SHA256 = "03f550c6b406fda8bf54bd8327815f6c7e2edd98cea02348c93d879254366587"

# Both models look at the photo scaled to this long side (ADR-137, tuned on the valid split).
MODEL_SIDE_PX = 640
# LPD-YuNet: candidates below this score are dropped before non-maximum suppression.
LPD_SCORE_FLOOR = 0.05
LPD_NMS_IOU = 0.3
_LPD_MIN_SIZES = ((10, 16, 24), (32, 48), (64, 96), (128, 192, 256))
_LPD_STEPS = (8, 16, 32, 64)
_LPD_VARIANCE = 0.1
# YOLOv9 letterbox padding grey, as the model was trained.
YOLO_PAD = 114
# PP-OCRv3: the photo's long side for the text detector (ADR-157, chosen on the train and
# valid splits; 736, the model card's size, found fewer small plates). Sides are rounded
# to a multiple of 32, as the network needs.
TEXT_SIDE_PX = 1024
# The model card's post-processing values.
TEXT_BINARY_THRESHOLD = 0.3
TEXT_POLYGON_THRESHOLD = 0.5
TEXT_UNCLIP_RATIO = 2.0
TEXT_MAX_CANDIDATES = 200
_TEXT_MEAN = (123.675, 116.28, 103.53)
_TEXT_STD = (0.229, 0.224, 0.225)

Detection = tuple[float, float, float, float, float]

# cv2.dnn does not promise that one Net may run in two threads at once.
_LPD_LOCK = threading.Lock()
_TEXT_LOCK = threading.Lock()


class ModelUnavailable(RuntimeError):
    """A model file is missing or is not the file pinned here. Carries no data."""


def _checked(name: str, sha256: str) -> bytes:
    path = MODELS / name
    try:
        data = path.read_bytes()
    except OSError:
        raise ModelUnavailable("plate_model_missing") from None
    if hashlib.sha256(data).hexdigest() != sha256:
        raise ModelUnavailable("plate_model_checksum")
    return data


@functools.cache
def _lpd_net() -> Any:
    import cv2
    import numpy as np

    data = _checked(LPD_FILE, LPD_SHA256)
    return cv2.dnn.readNetFromONNX(np.frombuffer(data, dtype=np.uint8))


@functools.cache
def _yolo_session() -> Any:
    import onnxruntime as ort  # type: ignore[import-untyped]  # ships no type information

    data = _checked(YOLO_FILE, YOLO_SHA256)
    ort.disable_telemetry_events()  # no usage events leave the process
    options = ort.SessionOptions()
    # One thread per call: the API serves photos concurrently (W158's lesson for Tesseract).
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    options.log_severity_level = 3
    return ort.InferenceSession(data, options, providers=["CPUExecutionProvider"])


@functools.cache
def _text_model() -> Any:
    import cv2
    import numpy as np

    data = _checked(TEXT_FILE, TEXT_SHA256)
    model = cv2.dnn.TextDetectionModel_DB(cv2.dnn.readNetFromONNX(np.frombuffer(data, np.uint8)))
    model.setBinaryThreshold(TEXT_BINARY_THRESHOLD)
    model.setPolygonThreshold(TEXT_POLYGON_THRESHOLD)
    model.setUnclipRatio(TEXT_UNCLIP_RATIO)
    model.setMaxCandidates(TEXT_MAX_CANDIDATES)
    model.setInputMean(_TEXT_MEAN)
    model.setInputScale(tuple(1.0 / 255.0 / s for s in _TEXT_STD))
    return model


def load() -> None:
    """Load and check every model now (raises ModelUnavailable)."""
    _lpd_net()
    _yolo_session()
    _text_model()


def _scaled(cv2: Any, image: NDArray[np.uint8]) -> tuple[Any, float]:
    height, width = image.shape[:2]
    scale = MODEL_SIDE_PX / max(height, width)
    size = (max(32, round(width * scale)), max(32, round(height * scale)))
    method = cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR
    return cv2.resize(image, size, interpolation=method), scale


@functools.lru_cache(maxsize=64)
def _priors(width: int, height: int) -> Any:
    """LPD-YuNet's prior boxes (centre x, centre y, width, height, as shares) for an input
    of this size: four feature maps at strides 8 to 64, several sizes each."""
    import numpy as np

    rows, cols = ((height + 1) // 2) // 2, ((width + 1) // 2) // 2
    priors = []
    for k in range(4):
        rows, cols = rows // 2, cols // 2
        for i, j in product(range(rows), range(cols)):
            for size in _LPD_MIN_SIZES[k]:
                cx, cy = (j + 0.5) * _LPD_STEPS[k] / width, (i + 0.5) * _LPD_STEPS[k] / height
                priors.append((cx, cy, size / width, size / height))
    return np.array(priors, dtype=np.float32).reshape(-1, 4)


def lpd_yunet(rgb: NDArray[np.uint8]) -> list[Detection]:
    """LPD-YuNet's plates in an RGB image, scored 0 to 1, in the image's pixels."""
    import cv2
    import numpy as np

    net = _lpd_net()
    bgr = np.ascontiguousarray(rgb[:, :, ::-1])
    small, scale = _scaled(cv2, bgr)
    height, width = small.shape[:2]
    priors = _priors(width, height)
    with _LPD_LOCK:
        net.setInput(cv2.dnn.blobFromImage(small))
        loc, conf, iou = net.forward(["loc", "conf", "iou"])
    if loc.shape[0] != priors.shape[0]:
        raise ModelUnavailable("plate_model_output")
    score = np.sqrt(conf[:, 1] * np.clip(iou[:, 0], 0.0, 1.0))
    keep = np.flatnonzero(score >= LPD_SCORE_FLOOR)
    if keep.size == 0:
        return []
    size = np.array([width, height], dtype=np.float32)
    corners = np.stack(
        [
            (priors[keep, 0:2] + loc[keep, at : at + 2] * _LPD_VARIANCE * priors[keep, 2:4]) * size
            for at in (4, 6, 10, 12)
        ],
        axis=1,
    )
    x0, y0 = corners[:, :, 0].min(axis=1), corners[:, :, 1].min(axis=1)
    x1, y1 = corners[:, :, 0].max(axis=1), corners[:, :, 1].max(axis=1)
    rects = [
        [float(a), float(b), float(c - a), float(d - b)]
        for a, b, c, d in zip(x0, y0, x1, y1, strict=True)
    ]
    chosen = cv2.dnn.NMSBoxes(rects, score[keep].tolist(), LPD_SCORE_FLOOR, LPD_NMS_IOU)
    return [
        (
            float(x0[i]) / scale,
            float(y0[i]) / scale,
            float(x1[i]) / scale,
            float(y1[i]) / scale,
            float(score[keep][i]),
        )
        for i in np.asarray(chosen, dtype=int).reshape(-1)
    ]


def yolo_plates(rgb: NDArray[np.uint8]) -> list[Detection]:
    """YOLOv9-t's plates in an RGB image, scored 0 to 1, in the image's pixels."""
    import cv2
    import numpy as np

    session = _yolo_session()
    height, width = rgb.shape[:2]
    scale = MODEL_SIDE_PX / max(height, width)
    new_w, new_h = max(1, round(width * scale)), max(1, round(height * scale))
    canvas = np.full((MODEL_SIDE_PX, MODEL_SIDE_PX, 3), YOLO_PAD, dtype=np.uint8)
    dx, dy = (MODEL_SIDE_PX - new_w) // 2, (MODEL_SIDE_PX - new_h) // 2
    method = cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR
    canvas[dy : dy + new_h, dx : dx + new_w] = cv2.resize(rgb, (new_w, new_h), interpolation=method)
    tensor = canvas.transpose(2, 0, 1)[None].astype(np.float32) / 255.0
    rows = session.run(None, {"images": tensor})[0]
    if rows.ndim != 2 or (len(rows) and rows.shape[1] != 7):
        raise ModelUnavailable("plate_model_output")
    return [
        (
            (float(r[1]) - dx) / scale,
            (float(r[2]) - dy) / scale,
            (float(r[3]) - dx) / scale,
            (float(r[4]) - dy) / scale,
            float(r[6]),
        )
        for r in rows
    ]


def text_rows(rgb: NDArray[np.uint8]) -> list[Detection]:
    """PP-OCRv3's rows of text in an RGB image, in the image's pixels: the bounding
    rectangle of each row and the model's score."""
    import cv2
    import numpy as np

    model = _text_model()
    height, width = rgb.shape[:2]
    scale = TEXT_SIDE_PX / max(height, width)
    size = (max(32, round(width * scale / 32) * 32), max(32, round(height * scale / 32) * 32))
    method = cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR
    bgr = cv2.resize(np.ascontiguousarray(rgb[:, :, ::-1]), size, interpolation=method)
    with _TEXT_LOCK:
        model.setInputSize(size)
        quads, scores = model.detect(bgr)
    if len(quads) != len(scores):
        raise ModelUnavailable("plate_model_output")
    found: list[Detection] = []
    for quad, score in zip(quads, scores, strict=True):
        corners = np.asarray(quad, dtype=np.float64).reshape(-1, 2)
        xs = corners[:, 0] * width / size[0]
        ys = corners[:, 1] * height / size[1]
        found.append(
            (float(xs.min()), float(ys.min()), float(xs.max()), float(ys.max()), float(score))
        )
    return found
