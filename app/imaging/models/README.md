# Plate and text detection models (ADR-137, ADR-157)

Three third-party models, committed so the redactor runs offline with no setup step. The
redactor checks each file's SHA-256 before loading it (`app/imaging/plate_models.py`) and
holds every photo (`image_detector_failed`) if a file is missing or differs.

| File | What | Source | Licence | SHA-256 |
|---|---|---|---|---|
| `license_plate_detection_lpd_yunet_2023mar.onnx` (4,146,213 bytes) | LPD-YuNet, a licence-plate detector contributed to OpenCV Zoo by Dong Xu (watrix.ai); trained on Chinese plates. Run with OpenCV `cv2.dnn`. | <https://huggingface.co/opencv/license_plate_detection_yunet> revision `962e8d8` (OpenCV Zoo mirror), downloaded 2026-12-16 | Apache-2.0, [LICENSE-lpd-yunet-Apache-2.0.txt](LICENSE-lpd-yunet-Apache-2.0.txt) | `6d4978a7b6d25514d5e24811b82bfb511d166bdd8ca3b03aa63c1623d4d039c7` |
| `yolo-v9-t-640-license-plates-end2end.onnx` (7,835,770 bytes) | YOLOv9-t licence-plate detector, 640 x 640 input, with its own non-maximum suppression. Run with ONNX Runtime. | open-image-models by ankandrew, GitHub release `assets` (<https://github.com/ankandrew/open-image-models/releases/tag/assets>), repository at `f22000e`, downloaded 2026-12-16 | MIT (repository licence), [LICENSE-open-image-models-MIT.txt](LICENSE-open-image-models-MIT.txt) | `c3c1026ca7d0585dd88084d68182dd897113712fa734ae1557ca70174440c076` |
| `text_detection_en_ppocrv3_2023may.onnx` (2,423,490 bytes) | PP-OCRv3 English text detector (DB), converted to ONNX by OpenCV Zoo from PaddleOCR's `en_PP-OCRv3_det`. Used by the small-plate pass (ADR-157) to blur small rows of text. Run with OpenCV `cv2.dnn.TextDetectionModel_DB`. | <https://huggingface.co/opencv/text_detection_ppocr> revision `c299e81`, downloaded 2026-12-17 | Apache-2.0 (PaddlePaddle Authors), [LICENSE-ppocr-det-Apache-2.0.txt](LICENSE-ppocr-det-Apache-2.0.txt) | `03f550c6b406fda8bf54bd8327815f6c7e2edd98cea02348c93d879254366587` |

Known limits (W199, W200):

- The YOLOv9-t training data is not published. It may include the public Roboflow plate
  set the redactor is measured on (ADR-129), which would make the measured numbers
  optimistic. The weights were trained with YOLOv9 code that is GPL-3.0; the weights are
  published under MIT. A production deployment needs a legal review of that.
- Neither plate model was trained on Indian plates (W175). The text detector finds text of
  any kind (badges, stickers, signs), so it is used only for small boxes (ADR-157).
- No file here is modified; the decoders are our own code.
