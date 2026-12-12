"""Intake of the formats other than the JSON form (ADR-027).

readers: bytes to text (EML, plain text, PDF text layer, local OCR) and a photo's hash.
free_text: the one way document text and file names are tokenised (fail closed).
linking: which claim a document belongs to, deterministically.
documents: the upload service (store, link, warn) and the document views.
forms: a further claim form for an incident that already has a claim.
"""
