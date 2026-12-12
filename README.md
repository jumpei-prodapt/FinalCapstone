# AI-Powered Motor Insurance Claims Copilot (prototype)

## Data

The datasets are not in git (`/data/` is ignored) and must not go into the submission zip (the few
modified, attributed photos in `tests/fixtures/synthetic/` are the exception, ADR-030).
Download them as below. Licences were checked on the source pages on 2026-12-12.

| Dataset | Source and attribution | Licence | Put it at |
|---|---|---|---|
| Vehicle Insurance Claim Fraud Detection (15,420 rows, 33 columns) | Shivam Bansal, [Kaggle](https://www.kaggle.com/datasets/shivamb/vehicle-claim-fraud-detection) | CC0: Public Domain | `data/fraud_oracle.csv` |
| insurance_claims (1,000 rows, 40 columns) | AQQAD, Abdelrahim (2023), [Mendeley Data, V2](https://data.mendeley.com/datasets/992mh7dk9y/2), doi:10.17632/992mh7dk9y.2 | CC BY 4.0 | `data/insurance_claims/insurance_claims.csv` |
| Car Damages Kaggle, v1 (2,116 images, 8 damage classes) | AI Proyect, [Roboflow Universe](https://universe.roboflow.com/ai-proyect/car-damages-kaggle) | CC BY 4.0 | `data/Car Damages Kaggle.v1i.coco-segmentation/` |

### How to download

1. Kaggle (sign-in required): download the dataset zip and extract `fraud_oracle.csv` into `data/`.
2. Mendeley: download `insurance_claims.csv` into `data/insurance_claims/`.
3. Roboflow (sign-in required): open [version 1](https://universe.roboflow.com/ai-proyect/car-damages-kaggle/dataset/1),
   choose *Download Dataset*, format **COCO Segmentation**, *Download zip to computer*, and
   extract the zip into the folder in the table.

SHA-256 of the files used here:

```text
8b6aa59764ef4f8b058598d3e8f325ef3623f52f4b1cd4ef946baebb5ccfa9a6  data/fraud_oracle.csv
be11b9370c0cda353a4519832803d07bb90a494e91dfd9d56a85aa4093ba5378  data/insurance_claims/insurance_claims.csv
0a96504d1fcaac43a7ab6d8e9c05a98f89603e7a7b396c347daf5bf74d1b3dc7  data/Car Damages Kaggle.v1i.coco-segmentation/train/_annotations.coco.json
ea0befc1359c4a471a4628e3c528ed8346ee08ade6a9e3ae720901cae9b3fb0d  data/Car Damages Kaggle.v1i.coco-segmentation/valid/_annotations.coco.json
1b5dcc8c96dd6e9bc40634342c9dd03de008db20129044c3f0537c8e020b2c06  data/Car Damages Kaggle.v1i.coco-segmentation/test/_annotations.coco.json
```

### Things to know before using the data

- Missing values: Kaggle has `Age = 0` in 320 rows; Mendeley marks missing values with `?` and
  has an empty column `_c39`.
- Roboflow has 814 source images. Train holds three augmented copies of each; valid and test
  hold one. Group by the file name before `.rf.` and use one copy per source image, or photo
  reuse checks will fire on the augmented copies.
- Category id 0 (`car-damages`) in the COCO files has no annotations; skip it.
- The photos have no Exif data. They have not been reviewed for number plates or faces:
  blur them before any model sees them.

Synthetic data (policy wording, claims, documents, photos with plates, fraud cases and labels) comes
from `uv run python -m scripts.datagen` ([scripts/datagen](scripts/datagen/README.md)). The committed
copy in `tests/fixtures/synthetic/` includes photos derived from the Roboflow dataset (CC BY 4.0, see
its `ATTRIBUTION.md`).

The PDF's ground-truth columns `gt_fraud` and `gt_coverage` are not on the claims table: they
live in the evaluation-only table `eval_claim_labels` (ADR-024), which the application never reads.

Scans without a text layer are read by a local [Tesseract](https://github.com/tesseract-ocr/tesseract)
(`brew install tesseract`, or `apt-get install tesseract-ocr`); without it, scans are stored and
wait for OCR (`pending`), and `tests/integration/test_intake_ocr.py` fails with that message.
