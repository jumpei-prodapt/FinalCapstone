"""Read an uploaded file into page texts, in memory only.

Nothing here writes to disk or calls a network service: OCR is the local Tesseract binary
fed through a pipe (ADR-027), so no clear text lands in a temporary file. The texts
returned are clear and must go through app.intake.free_text before they are kept.
"""

from __future__ import annotations

import io
import logging
import shutil
import subprocess  # nosec B404 - runs the local tesseract binary only, no shell
import warnings
from dataclasses import dataclass, field
from email import message_from_bytes, policy
from email.message import EmailMessage

from PIL import Image, UnidentifiedImageError
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.domain import IntakeKind, OcrStatus
from app.errors import DomainError
from app.intake.photos import perceptual_hash

MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_PDF_PAGES = 50
OCR_TIMEOUT_SECONDS = 60
# A page is read by OCR when its text layer has fewer letters than this: a scan has none,
# and a stray page number is not a text layer.
_MIN_TEXT_LAYER_LETTERS = 3
_OCR_LANGUAGE = "eng"

_JPEG = b"\xff\xd8\xff"
_PNG = b"\x89PNG\r\n\x1a\n"
_PDF = b"%PDF-"


# Libraries that parse untrusted files log what they repair, quoting the file's content
# (pypdf names dictionary keys and values; Pillow logs chunk data at debug). That text is
# clear and bypasses app.observability, so their loggers are cut off entirely: no level
# passes, nothing propagates to the root logger, and the NullHandler keeps logging's
# last-resort stderr handler from printing them either.
_UNTRUSTED_PARSER_LOGGERS = ("pypdf", "PIL")


def _silence_parser_logs() -> None:
    for name in _UNTRUSTED_PARSER_LOGGERS:
        logger = logging.getLogger(name)
        logger.setLevel(logging.CRITICAL + 1)
        logger.propagate = False
        if not any(isinstance(h, logging.NullHandler) for h in logger.handlers):
            logger.addHandler(logging.NullHandler())


_silence_parser_logs()


class UnsupportedFile(DomainError):
    status_code = 422


class OcrUnavailable(Exception):
    """Tesseract is not installed: scans wait (ocr pending), they do not fail."""


@dataclass
class PageText:
    text: str | None
    ocr_status: OcrStatus
    ocr_confidence: float | None = None


@dataclass
class Reading:
    pages: list[PageText] = field(default_factory=list)
    perceptual_hash: str | None = None

    @property
    def ocr_status(self) -> OcrStatus:
        """The document's state from its pages: done only when every page read."""
        statuses = {page.ocr_status for page in self.pages}
        if statuses <= {OcrStatus.NOT_REQUIRED}:
            return OcrStatus.NOT_REQUIRED
        if statuses <= {OcrStatus.DONE, OcrStatus.NOT_REQUIRED}:
            return OcrStatus.DONE
        if OcrStatus.DONE in statuses:
            return OcrStatus.PARTIAL
        if OcrStatus.PENDING in statuses:
            return OcrStatus.PENDING
        return OcrStatus.FAILED


def read(kind: IntakeKind, content: bytes) -> Reading:
    """Page texts of one file. Library warnings are suppressed while parsing: their
    messages can quote the file (warnings go to stderr, outside the log filter)."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return _read(kind, content)


def _read(kind: IntakeKind, content: bytes) -> Reading:
    if not content:
        raise UnsupportedFile("empty_file")
    if len(content) > MAX_UPLOAD_BYTES:
        raise UnsupportedFile("file_too_large")
    if kind is IntakeKind.EMAIL:
        return Reading([PageText(email_text(content), OcrStatus.NOT_REQUIRED)])
    if kind is IntakeKind.TRANSCRIPT:
        return Reading([PageText(plain_text(content), OcrStatus.NOT_REQUIRED)])
    if kind is IntakeKind.PHOTO:
        if not content.startswith((_JPEG, _PNG)):
            raise UnsupportedFile("unsupported_file")
        return Reading(
            [PageText(None, OcrStatus.NOT_REQUIRED)], perceptual_hash=perceptual_hash(content)
        )
    if kind is IntakeKind.DOCUMENT:
        if content.startswith(_PDF):
            return Reading(pdf_pages(content))
        if content.startswith((_JPEG, _PNG)):
            return Reading([ocr_page(_open_image(content))])
        raise UnsupportedFile("unsupported_file")
    raise UnsupportedFile("unsupported_kind")


# --- email and plain text ---


def plain_text(content: bytes) -> str:
    try:
        return content.decode("utf-8")
    except UnicodeDecodeError:
        return content.decode("latin-1")


def email_text(content: bytes) -> str:
    """Subject and body of an .eml file, MIME-decoded. The sender's address is left out:
    it says who wrote, not what happened, and it is a contact detail. A file with no
    headers at all (an email pasted as text) is read as plain text."""
    message = message_from_bytes(content, policy=policy.default)
    if not isinstance(message, EmailMessage) or not message.keys():
        return plain_text(content)
    subject = str(message.get("Subject", "") or "")
    body_part = message.get_body(preferencelist=("plain", "html"))
    body = ""
    if body_part is not None:
        try:
            content_value = body_part.get_content()
        except (LookupError, ValueError):
            content_value = ""
        body = content_value if isinstance(content_value, str) else ""
        if body_part.get_content_subtype() == "html":
            body = _strip_html(body)
    elif not message.is_multipart():
        body = plain_text(message.get_payload(decode=True) or b"")  # type: ignore[arg-type]
    return f"{subject}\n\n{body}".strip()


def _strip_html(html: str) -> str:
    from html.parser import HTMLParser

    parts: list[str] = []

    class _Text(HTMLParser):
        def handle_data(self, data: str) -> None:
            parts.append(data)

    _Text().feed(html)
    return " ".join(" ".join(parts).split())


# --- PDF and OCR ---


def pdf_pages(content: bytes) -> list[PageText]:
    try:
        reader = PdfReader(io.BytesIO(content))
        pages = list(reader.pages)
    except (PdfReadError, ValueError, KeyError, TypeError) as exc:
        raise UnsupportedFile("unreadable_pdf") from exc
    if not pages:
        raise UnsupportedFile("unreadable_pdf")
    if len(pages) > MAX_PDF_PAGES:
        raise UnsupportedFile("too_many_pages")
    out = []
    for page in pages:
        try:
            layer = page.extract_text() or ""
        except (PdfReadError, ValueError, KeyError, TypeError):
            layer = ""
        if sum(ch.isalpha() for ch in layer) >= _MIN_TEXT_LAYER_LETTERS:
            # A text layer (digital or a searchable scan): read, no OCR needed.
            out.append(PageText(layer, OcrStatus.DONE))
            continue
        out.append(_ocr_pdf_page(page))
    return out


def _ocr_pdf_page(page: object) -> PageText:
    try:
        images = [image.image for image in page.images]  # type: ignore[attr-defined]
    except (PdfReadError, ValueError, KeyError, TypeError, OSError, NotImplementedError):
        return PageText(None, OcrStatus.FAILED)
    pictures = [picture for picture in images if picture is not None]
    if not pictures:
        return PageText(None, OcrStatus.FAILED)
    results = [ocr_page(picture) for picture in pictures]
    if any(result.ocr_status is OcrStatus.PENDING for result in results):
        return PageText(None, OcrStatus.PENDING)
    texts = [result.text for result in results if result.text]
    if not texts:
        return PageText(None, OcrStatus.FAILED)
    return PageText("\n".join(texts), OcrStatus.DONE)


def _open_image(content: bytes) -> Image.Image:
    try:
        picture = Image.open(io.BytesIO(content))
        picture.load()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise UnsupportedFile("unreadable_image") from exc
    return picture


def tesseract_path() -> str | None:
    return shutil.which("tesseract")


def ocr_image(picture: Image.Image) -> str:
    """Text of one image by the local Tesseract (English). Raises OcrUnavailable when the
    binary is missing, RuntimeError when it fails. The image goes in by stdin and the text
    comes back by stdout: nothing is written to disk."""
    binary = tesseract_path()
    if binary is None:
        raise OcrUnavailable
    buffer = io.BytesIO()
    picture.convert("L").save(buffer, "PNG")
    try:
        done = subprocess.run(  # noqa: S603  # nosec B603 - fixed argv, local binary, no shell
            [binary, "-", "-", "-l", _OCR_LANGUAGE],
            input=buffer.getvalue(),
            capture_output=True,
            timeout=OCR_TIMEOUT_SECONDS,
            check=False,
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        raise RuntimeError("ocr_failed") from exc
    if done.returncode != 0:
        raise RuntimeError("ocr_failed")  # stderr is not read: it can quote the image text
    return done.stdout.decode("utf-8", errors="replace")


def ocr_page(picture: Image.Image) -> PageText:
    try:
        text = ocr_image(picture)
    except OcrUnavailable:
        return PageText(None, OcrStatus.PENDING)
    except RuntimeError:
        return PageText(None, OcrStatus.FAILED)
    if not text.strip():
        return PageText(None, OcrStatus.FAILED)
    return PageText(text, OcrStatus.DONE)
