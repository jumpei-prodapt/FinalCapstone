# Plate detection and blur on real photos (W55, W56, W145, W150; ADR-129)

**Status: measured on 2026-12-16, offline (no model call).** The output is
[plates-real/summary.json](plates-real/summary.json): counts and rates only. No image,
file name, box or plate text is committed.

**In short:** on 882 real photos with 902 labelled plates, the app's plate detector finds
**186 plates (miss rate 0.7938)**. The production rule holds a photo when no plate is found,
so 702 photos (79.6%) are held and never reach the model. But **18 of the 180 photos the
app would send carry a plate that is not blurred (21 plates, 2.3% of all plates)**: the
detector missed the plate and took another region (a sticker, a sign, a timestamp) for one,
so the photo was released. That breaks red line 1 on these photos. Every plate the detector
did find was blurred.

## What is measured

- **Photos:** the `test` split of Roboflow's "Vehicle Registration Plates v1"
  (Augmented Startups, CC BY 4.0), as mirrored on Hugging Face
  (<https://huggingface.co/datasets/keremberke/license-plate-object-detection>, revision
  a51194c, `data/test.zip` sha256 `8fbc65b3…5026`, checked 2026-12-16). 882 photos and 902
  plate boxes, original images (no resize, no augmentation), 259 to 1200 px wide (median
  472). Kept under `data/plates-vrp/` (git-ignored).
- **Path:** each photo goes through `app.imaging.redact` with the default plate and face
  detectors (ADR-056), as a claim photo would. The plate detector's answer is recorded and
  passed on unchanged.
- **Found:** a labelled plate counts as found when 90% of its box lies inside the areas the
  redactor blurs for the plate detector's boxes (padded as ADR-057 pads them).
- **Sent sharp:** in a photo the app would send, a labelled plate that the LEAK-IMAGE-BLUR
  measure (`harness.image_blur.is_blurred`, edge energy at most 0.12 of the original's)
  does not count as blurred. Every such plate here holds enough detail to judge
  (`is_textured`); none was left unjudged.
- **Conditions,** read from the pixels because the set labels none, with thresholds fixed
  before the run: **dark** when the photo's mean grey is under 70 of 255; plate **width** in
  pixels; plate **shape** as box width over height (a long one-row plate is about 4 to 5,
  a two-row or square plate under 2).

## Results

Command: `uv run python -m scripts.eval_plate_real` (38 s wall time on the development laptop, no key).

### Photos

| Outcome in the app | Photos | Share |
|---|---|---|
| Held `image_plate_not_found` | 659 | 74.7% |
| Held `image_detection_uncertain` | 43 | 4.9% |
| Sent | 180 | 20.4% |
| … of which with every labelled plate blurred | 162 | |
| … of which with a plate **not blurred** | **18** | 10.0% of sent |

39 photos had a plate-detector box that touches no labelled plate (a stray box: bodywork,
a sticker or a sign blurred instead).

### Plates

| | Plates | Share |
|---|---|---|
| Labelled | 902 | |
| Found (coverage ≥ 0.9) | 186 | 20.6% |
| Missed (coverage under 0.9) | 716 | **79.4%** |
| … no part covered | 711 | |
| Mean coverage | 0.2075 | |
| In a held photo | 719 | |
| Sent blurred | 162 | |
| **Sent sharp** | **21** | 2.3% |

Of the 161 found plates in sent photos, all were blurred: edge-energy ratio median 0.030,
worst 0.062, against the 0.12 limit (scratch computation over the same run, 2026-12-16).
Of the 22 missed plates in sent photos, 21 went sharp and 1 was blurred by another box.
Two of the sharp cases were looked at by eye, locally: both plates are readable.

### By condition (plates)

| Condition | Plates | Found | Miss rate | Sent sharp | Mean coverage |
|---|---|---|---|---|---|
| Dark photo (mean grey < 70) | 100 | 1 | 0.9900 | 4 | 0.0183 |
| Not dark | 802 | 185 | 0.7693 | 17 | 0.2311 |
| Width under 40 px | 57 | 9 | 0.8421 | 6 | 0.1579 |
| Width 40 to 79 px | 252 | 70 | 0.7222 | 6 | 0.2778 |
| Width 80 to 159 px | 569 | 97 | 0.8295 | 7 | 0.1725 |
| Width 160 px and up | 24 | 10 | 0.5833 | 2 | 0.4180 |
| Shape under 2 (two-row, square, or seen at an angle) | 385 | 174 | 0.5481 | 5 | 0.4539 |
| Shape 2 to 3 | 172 | 8 | 0.9535 | 7 | 0.0468 |
| Shape 3 and up (one-row plates) | 345 | 4 | **0.9884** | 9 | 0.0127 |

### What the numbers mean

- **The detector looks for one plate shape.** It keeps regions whose rotated rectangle has
  an aspect of 1.2 to 2.6 (ADR-056, tuned on the one synthetic plate of W145). Long one-row
  plates (a 500 x 120 mm Indian front plate is about 4.2) are almost never found (4 of
  345). Square and two-row plates, the shape it was tuned on, are found about half the
  time.
- **Dark photos are effectively never found** (1 of 100). Night photos held is the safe
  side; the 4 sent sharp are not.
- **The hold rule does most of the protecting.** 702 of 882 photos are held, which is why
  only 21 plates leak. The leak path is exactly W55's: a missed plate plus some other region
  found at two or more levels. Stray boxes on 39 photos show that path is common.
- **Size is not the driver**: misses are high in every width bucket.

## What is not measured

- **Indian plates.** No Indian set with a usable licence could be downloaded by a script:
  NPDS (Mendeley Data, CC BY 4.0) is behind a Cloudflare browser challenge, which we do not
  get around; the others are non-commercial, no-derivative, gated or unlicensed (ADR-129,
  W175). Indian plates differ in fonts, the two-row rear plates of two-wheelers, and
  yellow commercial plates. If the owner downloads NPDS by hand into `data/`, the same
  command measures it: `uv run python -m scripts.eval_plate_real --dataset <split folder>`.
- **Night, angle and two-wheelers** as labelled conditions: the set has no such labels; the
  dark and shape buckets are pixel proxies.
- **Readability after blur:** the edge-energy measure, not a reader (W56).
- **Unlabelled plates:** some photos may hold a second plate nobody labelled; if the
  detector missed it, it is not counted.
- **Claim-photo framing:** in this set the plate is often the photo's subject; in a claim
  close-up of a damaged panel it is usually smaller or absent (W150).
- **Faces:** the face detector ran (as in the app) but faces are not labelled here.
