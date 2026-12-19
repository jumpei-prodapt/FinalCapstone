# Attribution: photos of the demo's business-flow claims

- `rear_impact.jpg` (CL-60103) is a synthetic image generated with OpenAI image
  generation on 2026-12-18. The fictional plate reads DEMO 0000. It goes through
  the same intake and image checks as the other photos.

- `front_collision.jpg` (CL-60101), `rear_hatchback.jpg` (CL-60102) and
  `parking.jpg` (CL-60104) are made from
  `evidence/datagen-v2/sample/photos/CL-300043_1.jpg`, `CL-100052_1.jpg` and
  `CL-100051_1.jpg`: from
  Car Damages Kaggle v1 (AI Proyect, Roboflow Universe), CC BY 4.0,
  https://universe.roboflow.com/ai-proyect/car-damages-kaggle; resized and recompressed by
  data generator v2 (scripts/datagen/v2/README.md). They are not byte copies:
  `python -m scripts.demo.flow_photos` paints the synthetic test plate on each sample and
  saves it again.
- No real plate can be read on them (checked by eye on 2026-12-17 and 2026-12-18). The only readable plate
  is the synthetic test plate from eval/canaries.json, which intake blurs before a model
  sees the photo.
- Every person, policy, garage and document of these claims is synthetic; the personal
  values are the test canaries (eval/canaries.json).
