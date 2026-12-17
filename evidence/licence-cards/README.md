# Licence cards: the app's OCR and recognisers (ADR-162, proposed)

Synthetic Form 7-like cards from the owner's OCR pack generator, printing the test
canaries (6 cases x front/back x clean/phone/small/copy = 48 images). Re-run:

    uv run python -m scripts.datagen.licence_cards.generate --values canary --count 6 --out data/licence_cards/canary
    uv run python -m scripts.datagen.licence_cards.measure --cards data/licence_cards/canary

Measured 2026-12-17, local Tesseract (`measure.json`, counts only):

| | hit / total |
|---|---|
| sensitive values read exactly | 107 / 144 |
| ... licence numbers | 16 / 48 |
| ... names / addresses / phones | 24/24, 21/24, 46/48 |
| seen in the OCR text, misreads included | 144 / 144 |
| left in clear after tokenisation (recognisers only) | 0 / 144 |
| left in clear after tokenisation (with declared values) | 0 / 144 |
| licence number tokenised as a licence (recognisers only) | 39 / 48 |

By render, read exactly: clean 27/36, phone 29/36, copy 28/36, small 23/36.
Limits: synthetic cards, 6 values per class, not Sarathi layout (W306, W307).
