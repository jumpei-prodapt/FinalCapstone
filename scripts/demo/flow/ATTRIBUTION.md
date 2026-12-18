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

- No real plate can be read on them (checked by eye on 2026-12-17 and 2026-12-18). The only
  readable plate is the synthetic test plate from eval/canaries.json, which intake blurs
  before a model sees the photo.
- None is the picture of a batch claim's photo (perceptual hash distance at least 22; the
  photo-reuse rule fires at 4 or less), and none repeats another flow photo.
- Every person, policy, garage and document of these claims is synthetic; the personal
  values are the test canaries (eval/canaries.json).
