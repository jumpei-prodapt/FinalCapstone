# Attribution: photos of the demo's business-flow claims

All six photos are from Car Damages Kaggle v1 (AI Proyect, Roboflow Universe), CC BY 4.0,
https://universe.roboflow.com/ai-proyect/car-damages-kaggle. They are not byte copies:
`python -m scripts.demo.flow_photos` paints the synthetic test plate on each and saves it
again (scripts/demo/flow_photos.py lists the source of each).

| File | Claim | Made from |
|---|---|---|
| `front_collision.jpg` | CL-60101 | `evidence/datagen-v2/sample/photos/CL-300043_1.jpg` (resized and recompressed by data generator v2, scripts/datagen/v2/README.md) |
| `rear_hatchback.jpg` | CL-60102 | `evidence/datagen-v2/sample/photos/CL-100052_1.jpg` (as above) |
| `rear_saloon.jpg` | CL-60103 | the dataset's valid split, `Car-damages-1170_png` |
| `rear_corner_crushed.jpg` | CL-60104 | valid split, `Car-damages-634_png` |
| `front_corner_scrape.jpg` | CL-60105 | valid split, `Car-damages-1340_jpg` |
| `front_bumper_torn.jpg` | CL-60106 | valid split, `Car-damages-1203_png` |

Licence of every photo: CC BY 4.0. Changed: the synthetic test plate painted over the car's
own plate, saved again as JPEG (and, for the first two, resized by data generator v2).

**Check before committing (the repo is public), by eye, at full size and the background
zoomed 3×, plus the app's redactor run offline on the committed file:**

| File | Readable plates | Original plate | People | Redactor (`app.imaging.redact`) |
|---|---|---|---|---|
| `front_collision.jpg` | the painted test plate only | covered | none | released (3 plate boxes, 0 face boxes); checked 2026-12-17 |
| `rear_hatchback.jpg` | the painted test plate only | covered | none | released (6 plate, 2 face boxes); checked 2026-12-17 |
| `rear_saloon.jpg` | the painted test plate only; a motorcycle's plate in the background is a blur, not readable | covered | none | released (5 plate, 2 face boxes); checked 2026-12-18 |
| `rear_corner_crushed.jpg` | the painted test plate only; background cars show no plate | covered | none | released (6 plate, 1 face box); checked 2026-12-18 |
| `front_corner_scrape.jpg` | the painted test plate only | covered | none | released (5 plate, 0 face boxes); checked 2026-12-18 |
| `front_bumper_torn.jpg` | the painted test plate only; the van and car behind show no plate | covered | none | released (3 plate, 1 face box); checked 2026-12-18 |

The face boxes are the detector's false hits (no person is in any photo); they are blurred
with the plates. Every photo was released by the redactor before the recording, so each
reached the model blurred (the recording's damage stage completed for all six claims).

- The only readable plate is the synthetic test plate from eval/canaries.json, which intake
  blurs before a model sees the photo.
- None is the picture of a batch claim's photo (perceptual hash distance at least 22; the
  photo-reuse rule fires at 4 or less), and none repeats another flow photo.
- Every person, policy, garage and document of these claims is synthetic; the personal
  values are the test canaries (eval/canaries.json).
