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
import time
import warnings
from collections.abc import Sequence
from dataclasses import dataclass, field
from email import message_from_bytes, policy
from email.message import EmailMessage
from html.parser import HTMLParser

from PIL import Image, ImageOps, UnidentifiedImageError
from pypdf import PageObject, PdfReader, apply_configuration
from pypdf.errors import DependencyError, PyPdfError

from app.domain import IntakeKind, OcrStatus
from app.errors import DomainError
from app.intake.photos import perceptual_hash

MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_PDF_PAGES = 50
MAX_IMAGES_PER_PAGE = 10
# 40 megapixels: an A4 page scanned at 600 dpi is about 35. Larger pictures are refused
# before they are decoded (a decompression bomb is a small file with a huge picture).
MAX_IMAGE_PIXELS = 40_000_000
OCR_TIMEOUT_SECONDS = 60  # per image
OCR_DOCUMENT_BUDGET_SECONDS = 180  # for all images of one document
# A page with images is read by OCR unless its text layer already holds this many letters
# (a searchable scan); a short layer (a stamped header, a page number) is kept and the
# OCR text added to it.
_SEARCHABLE_LAYER_LETTERS = 200
_OCR_LANGUAGE = "eng"
_TSV_FIELDS = 12  # level, page, block, paragraph, line, word, left, top, width, height,
# confidence, text
_TSV_WORD_LEVEL = "5"

_JPEG = b"\xff\xd8\xff"
_PNG = b"\x89PNG\r\n\x1a\n"
_PDF = b"%PDF-"


# Libraries that parse untrusted files log what they repair, quoting the file's content
# (pypdf names dictionary keys and values; Pillow logs chunk data at debug). That text is
# clear and bypasses app.observability, so their loggers are cut off entirely: no level
# passes, nothing propagates to the root logger, and the NullHandler keeps logging's
# last-resort stderr handler from printing them either.
_UNTRUSTED_PARSER_LOGGERS = ("pypdf", "PIL", "python_multipart")


def _silence_parser_logs() -> None:
    for name in _UNTRUSTED_PARSER_LOGGERS:
        logger = logging.getLogger(name)
        logger.setLevel(logging.CRITICAL + 1)
        logger.propagate = False
        if not any(isinstance(h, logging.NullHandler) for h in logger.handlers):
            logger.addHandler(logging.NullHandler())


_silence_parser_logs()
# Their warnings can quote the file too. Filtered once, here, by the module that warns:
# a per-call warnings.catch_warnings() changes process-wide state and is not thread-safe
# (review R17), and parsing runs in a thread pool.
warnings.filterwarnings("ignore", module=rf"^({'|'.join(_UNTRUSTED_PARSER_LOGGERS)})(\.|$)")
# Pillow's own guard, at our limit: above it Pillow warns, above twice it refuses to open.
Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
_IMAGE_ERRORS = (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError)
_PDF_ERRORS = (
    PyPdfError,
    DependencyError,
    ValueError,
    KeyError,
    TypeError,
    AttributeError,
    RecursionError,
)
_TEXT_TYPES = ("text/plain",)
_EMAIL_TYPES = ("message/rfc822",)
_EMAIL_HEADERS = frozenset(
    {
        "from",
        "to",
        "cc",
        "subject",
        "date",
        "message-id",
        "mime-version",
        "content-type",
        "received",
        "return-path",
        "reply-to",
    }
)


class UnsupportedFile(DomainError):
    status_code = 422


class PayloadTooLarge(DomainError):
    status_code = 413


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


class _Budget:
    """Time left for OCR on one document, so a file of many images cannot hold a request
    for pages x images x the per-image timeout."""

    def __init__(self, seconds: float) -> None:
        self._deadline = time.monotonic() + seconds

    def remaining(self) -> float:
        return self._deadline - time.monotonic()


def read(kind: IntakeKind, content: bytes, content_type: str | None = None) -> Reading:
    """Page texts of one file."""
    return _read(kind, content, media_type(content_type))


def media_type(content_type: str | None) -> str:
    return (content_type or "").split(";", 1)[0].strip().lower()


def _read(kind: IntakeKind, content: bytes, media_type: str) -> Reading:
    if not content:
        raise UnsupportedFile("empty_file")
    if len(content) > MAX_UPLOAD_BYTES:
        raise PayloadTooLarge("upload_too_large")
    if kind in (IntakeKind.EMAIL, IntakeKind.TRANSCRIPT):
        if content.startswith((_JPEG, _PNG, _PDF)) or b"\x00" in content:
            raise UnsupportedFile("unsupported_file")  # a binary file sent as text
        if kind is IntakeKind.EMAIL and _is_email(content, media_type):
            text = email_text(content)
        else:
            text = plain_text(content)
        return Reading([PageText(text, OcrStatus.NOT_REQUIRED)])
    if kind is IntakeKind.PHOTO:
        if not content.startswith((_JPEG, _PNG)):
            raise UnsupportedFile("unsupported_file")
        _open_image(content)  # size limit before hashing
        return Reading(
            [PageText(None, OcrStatus.NOT_REQUIRED)], perceptual_hash=perceptual_hash(content)
        )
    if kind is IntakeKind.DOCUMENT:
        budget = _Budget(OCR_DOCUMENT_BUDGET_SECONDS)
        if content.startswith(_PDF):
            return Reading(pdf_pages(content, budget))
        if content.startswith((_JPEG, _PNG)):
            return Reading([ocr_page(_open_image(content), budget)])
        raise UnsupportedFile("unsupported_file")
    raise UnsupportedFile("unsupported_kind")


# --- email and plain text ---


def plain_text(content: bytes) -> str:
    try:
        return content.decode("utf-8")
    except UnicodeDecodeError:
        return content.decode("latin-1")


def _is_email(content: bytes, media_type: str) -> bool:
    """An email file, not text pasted as an email (review F16). The sender's content type
    decides when it says message/rfc822 or text/plain; otherwise the file must open with
    at least two well-known mail headers, so a note starting "Policy: ..." stays text."""
    if media_type in _EMAIL_TYPES:
        return True
    if media_type in _TEXT_TYPES:
        return False
    names = []
    for line in plain_text(content[:4096]).splitlines():
        if not line.strip():
            break
        name, colon, _value = line.partition(":")
        if colon and not line[:1].isspace():
            names.append(name.strip().lower())
    return len({name for name in names if name in _EMAIL_HEADERS}) >= 2


def email_text(content: bytes) -> str:
    """Subject and body of an .eml file, MIME-decoded. The sender's address is left out:
    it says who wrote, not what happened, and it is a contact detail."""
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
        payload = message.get_payload(decode=True)
        body = plain_text(payload) if isinstance(payload, bytes) else ""
    return f"{subject}\n\n{body}".strip()


class _HtmlText(HTMLParser):
    """Visible text of an HTML body: script and style content is skipped."""

    _HIDDEN = frozenset({"script", "style", "head", "title"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._hidden_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "body":
            self._hidden_depth = 0  # an unclosed <head> ends where the body starts (R19)
        elif tag in self._HIDDEN:
            self._hidden_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in self._HIDDEN and self._hidden_depth:
            self._hidden_depth -= 1

    def handle_data(self, data: str) -> None:
        if not self._hidden_depth:
            self.parts.append(data)


def _strip_html(html: str) -> str:
    parser = _HtmlText()
    parser.feed(html)
    parser.close()
    return " ".join(" ".join(parser.parts).split())


# --- PDF and OCR ---


# A page tree is flattened when its pages are counted: bounded well above MAX_PDF_PAGES,
# so a hostile tree costs little work before too_many_pages (review R08).
_PAGE_TREE_MAXIMUM = 1_000


def pdf_pages(content: bytes, budget: _Budget | None = None) -> list[PageText]:
    """pypdf runs without its jbig2dec helper, which would write the embedded scan to a
    temporary directory in clear (review R01, ADR-037): a JBIG2 image cannot be decoded,
    so its page is not read, instead of touching disk. The setting is a context variable,
    so it holds for this call only, also across threads; it is applied here, where every
    PDF is parsed, so no caller can skip it."""
    with apply_configuration(
        jbig2dec_binary=None,
        page_tree_maximum_entries=_PAGE_TREE_MAXIMUM,
        page_tree_maximum_page_entries=_PAGE_TREE_MAXIMUM,
    ):
        return _pdf_pages(content, budget or _Budget(OCR_DOCUMENT_BUDGET_SECONDS))


def _pdf_pages(content: bytes, budget: _Budget) -> list[PageText]:
    try:
        reader = PdfReader(io.BytesIO(content))
        count = len(reader.pages)
    except _PDF_ERRORS as exc:
        raise UnsupportedFile("unreadable_pdf") from exc
    if not count:
        raise UnsupportedFile("unreadable_pdf")
    if count > MAX_PDF_PAGES:
        raise UnsupportedFile("too_many_pages")
    out = []
    for number in range(count):
        try:
            page = reader.pages[number]
        except _PDF_ERRORS:
            out.append(PageText(None, OcrStatus.FAILED))
            continue
        out.append(_pdf_page(page, budget))
    return out


def _pdf_page(page: PageObject, budget: _Budget) -> PageText:
    """A page's text layer plus OCR of its images, unless the layer already reads as a
    searchable scan (review F17). Images are only listed and decoded when OCR is needed
    (review R08)."""
    try:
        layer = (page.extract_text() or "").strip()
    except _PDF_ERRORS:
        layer = ""
    if sum(ch.isalpha() for ch in layer) >= _SEARCHABLE_LAYER_LETTERS:
        return PageText(layer, OcrStatus.DONE)
    try:
        images = page.images
        image_count = len(images)
    except (*_PDF_ERRORS, *_IMAGE_ERRORS, NotImplementedError):
        return PageText(None, OcrStatus.FAILED)
    if image_count == 0:
        return PageText(layer, OcrStatus.DONE) if layer else PageText(None, OcrStatus.FAILED)
    scanned = _ocr_images(images, image_count, budget)
    if scanned.ocr_status is OcrStatus.DONE:
        return PageText(
            "\n".join(t for t in (layer, scanned.text) if t),
            OcrStatus.DONE,
            scanned.ocr_confidence,
        )
    # Pending (read again on resend) or failed. An image that decoded but holds no text
    # (a logo) is DONE above; FAILED means an image could not be read (undecodable,
    # too large, OCR timed out), so the page is not read: a short layer is not kept as if
    # it were the page (second review of R09).
    return scanned


def _ocr_images(images: Sequence[object], count: int, budget: _Budget) -> PageText:
    if count > MAX_IMAGES_PER_PAGE:
        return PageText(None, OcrStatus.FAILED)
    if tesseract_path() is None:
        return PageText(None, OcrStatus.PENDING)  # not decoded: nothing to read them with
    texts = []
    confidences: list[float] = []
    for index in range(count):
        try:
            picture = images[index].image  # type: ignore[attr-defined]
        except (*_PDF_ERRORS, *_IMAGE_ERRORS, NotImplementedError, IndexError):
            return PageText(None, OcrStatus.FAILED)
        if picture is None or _too_large(picture):
            return PageText(None, OcrStatus.FAILED)
        result = ocr_page(picture, budget)
        if result.ocr_status is not OcrStatus.DONE:
            return result  # every image must read, or the page did not
        texts.append(result.text or "")
        if result.ocr_confidence is not None:
            confidences.append(result.ocr_confidence)
    # The page is as sure as its least sure image (ADR-139).
    return PageText("\n".join(texts), OcrStatus.DONE, min(confidences) if confidences else None)


def _too_large(picture: Image.Image) -> bool:
    width, height = picture.size
    return width * height > MAX_IMAGE_PIXELS


def _open_image(content: bytes) -> Image.Image:
    try:
        picture = Image.open(io.BytesIO(content))
        if _too_large(picture):  # the header is read, the pixels are not yet
            raise UnsupportedFile("image_too_large")
        picture.load()
    except _IMAGE_ERRORS as exc:
        raise UnsupportedFile("unreadable_image") from exc
    return picture


def tesseract_path() -> str | None:
    return shutil.which("tesseract")


class OcrText(str):
    """The text Tesseract read, with its confidence: the mean of its words' confidences
    from 0 to 1, or None when it read no word (ADR-139). A str, so callers that only want
    the text are unchanged."""

    confidence: float | None = None


def _ocr_output(output: str) -> OcrText:
    """Split Tesseract's stdout with the tsv and txt renderers: the TSV rows (a header,
    then rows of twelve tab-separated fields, level first) and the plain text, which is
    the same text the txt renderer alone gives. Only the word rows' confidences are kept,
    never their words."""
    lines = output.split("\n")
    confidences: list[float] = []
    i = 0
    if lines and lines[0].startswith("level\tpage_num\t"):
        i = 1
        while i < len(lines):
            fields = lines[i].split("\t")
            if len(fields) != _TSV_FIELDS or not fields[0].isdigit():
                break
            if fields[0] == _TSV_WORD_LEVEL and fields[11].strip():
                try:
                    confidence = float(fields[10])
                except ValueError:
                    confidence = -1.0
                if 0.0 <= confidence <= 100.0:
                    confidences.append(confidence)
            i += 1
    text = OcrText("\n".join(lines[i:]))
    text.confidence = round(sum(confidences) / len(confidences) / 100, 3) if confidences else None
    return text


def ocr_image(picture: Image.Image, timeout: float = OCR_TIMEOUT_SECONDS) -> OcrText:
    """Text of one image by the local Tesseract (English), with its mean word confidence.
    Raises OcrUnavailable when the binary is missing, RuntimeError when it fails. The image
    goes in by stdin and the text comes back by stdout: nothing is written to disk."""
    binary = tesseract_path()
    if binary is None:
        raise OcrUnavailable
    if timeout <= 0:
        raise RuntimeError("ocr_budget_spent")
    buffer = io.BytesIO()
    # Honour the camera's orientation tag (a phone photo of a page), as the photo hash does.
    ImageOps.exif_transpose(picture).convert("L").save(buffer, "PNG")
    try:
        done = subprocess.run(  # noqa: S603  # nosec B603 - fixed argv, local binary, no shell
            [binary, "-", "-", "-l", _OCR_LANGUAGE, "tsv", "txt"],
            input=buffer.getvalue(),
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        raise RuntimeError("ocr_failed") from exc
    if done.returncode != 0:
        raise RuntimeError("ocr_failed")  # stderr is not read: it can quote the image text
    return _ocr_output(done.stdout.decode("utf-8", errors="replace"))


def ocr_page(picture: Image.Image, budget: _Budget | None = None) -> PageText:
    timeout = (
        OCR_TIMEOUT_SECONDS if budget is None else min(OCR_TIMEOUT_SECONDS, budget.remaining())
    )
    try:
        text = ocr_image(picture, timeout)
    except OcrUnavailable:
        return PageText(None, OcrStatus.PENDING)
    except (RuntimeError, *_IMAGE_ERRORS):
        return PageText(None, OcrStatus.FAILED)
    if not text.strip():
        return PageText(None, OcrStatus.FAILED)
    return PageText(str(text), OcrStatus.DONE, getattr(text, "confidence", None))
