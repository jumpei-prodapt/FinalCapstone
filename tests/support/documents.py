"""Files in the intake formats, built with the standard library (and Pillow for a typed
page that only OCR can read).

Emails (.eml), call transcripts (plain text), PDFs (with a text layer, or image-only as a
scanner without OCR makes them) and JPEG photos. The same inputs always give the same
bytes, so a resend in a test is byte-identical.

Photos need no image library: the JPEG writer encodes pictures made of flat 8x8 blocks. A
decoder or a perceptual hash treats the result as an ordinary greyscale photo.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import math
from email import policy
from email.message import EmailMessage
from email.utils import format_datetime

# Content types of the intake formats (the multipart part's Content-Type).
EML = "message/rfc822"
TEXT = "text/plain"
PDF = "application/pdf"
JPEG = "image/jpeg"


# --- email and transcript ---


def eml(subject: str, body: str, sender: str, to: str = "claims@insurer.example") -> bytes:
    """An email as an .eml file. The body is base64-encoded, as mail clients do for text
    with non-ASCII characters, so its words are readable only after MIME decoding."""
    message = EmailMessage()
    message["From"] = sender
    message["To"] = to
    message["Subject"] = subject
    message["Date"] = format_datetime(dt.datetime(2026, 12, 2, 9, 30, tzinfo=dt.UTC))
    digest = hashlib.sha256(f"{subject}\n{body}".encode()).hexdigest()[:16]
    message["Message-ID"] = f"<{digest}@mail.example>"
    message.set_content(body, charset="utf-8", cte="base64")
    return message.as_bytes(policy=policy.SMTP)


def email_text(raw: bytes) -> str:
    """Subject, sender and decoded body of an .eml file, for positive controls in tests."""
    from email import message_from_bytes

    message = message_from_bytes(raw, policy=policy.default)
    assert isinstance(message, EmailMessage)
    body = message.get_body(preferencelist=("plain",))
    assert body is not None
    return f"{message['From']}\n{message['Subject']}\n{body.get_content()}"


def transcript(text: str) -> bytes:
    return text.encode("utf-8")


# --- PDF ---


def _pdf(objects: list[bytes]) -> bytes:
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    ).encode()
    return bytes(out)


def _stream(dictionary: str, data: bytes) -> bytes:
    return f"<< {dictionary} /Length {len(data)} >>\nstream\n".encode() + data + b"\nendstream"


def _pdf_literal(text: str) -> str:
    if not text.isascii():
        raise ValueError("PDF test text is ASCII only (the standard Helvetica font)")
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    return f"({escaped})"


_CATALOG = b"<< /Type /Catalog /Pages 2 0 R >>"
_PAGES = b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"


def pdf_with_text(lines: list[str]) -> bytes:
    """A one-page PDF with a text layer: a digital estimate or police report, or a scan
    that the scanner has already read (a searchable PDF). The text is uncompressed."""
    ops = ["BT", "/F1 11 Tf", "14 TL", "50 800 Td"]
    ops += [f"{_pdf_literal(line)} Tj T*" for line in lines]
    ops.append("ET")
    return _pdf(
        [
            _CATALOG,
            _PAGES,
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
            _stream("", "\n".join(ops).encode("ascii")),
        ]
    )


def scanned_pdf(picture: bytes, width: int, height: int) -> bytes:
    """A one-page PDF that holds only a JPEG image, as a scanner without OCR makes it:
    there is no text layer, so its text can come only from OCR."""
    return _pdf(
        [
            _CATALOG,
            _PAGES,
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
            b"/Resources << /XObject << /Im1 4 0 R >> >> /Contents 5 0 R >>",
            _stream(
                f"/Type /XObject /Subtype /Image /Width {width} /Height {height} "
                "/ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /DCTDecode",
                picture,
            ),
            _stream("", b"q 595 0 0 842 0 0 cm /Im1 Do Q"),
        ]
    )


# --- JPEG ---

# Huffman tables: the standard luminance DC table, and an AC table with one code, end of
# block, because every block is flat (all AC coefficients are zero).
_DC_BITS = (0, 1, 5, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0)
_DC_VALUES = tuple(range(12))
_AC_BITS = (1,) + (0,) * 15
_AC_VALUES = (0x00,)
_JFIF = b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"


def _huffman_codes(bits: tuple[int, ...], values: tuple[int, ...]) -> dict[int, tuple[int, int]]:
    """Canonical codes: symbol -> (code, length), as JPEG decoders rebuild them."""
    codes: dict[int, tuple[int, int]] = {}
    code, k = 0, 0
    for length, count in enumerate(bits, start=1):
        for _ in range(count):
            codes[values[k]] = (code, length)
            code += 1
            k += 1
        code <<= 1
    return codes


class _BitWriter:
    def __init__(self) -> None:
        self.out = bytearray()
        self._acc = 0
        self._count = 0

    def write(self, value: int, length: int) -> None:
        for shift in range(length - 1, -1, -1):
            self._acc = (self._acc << 1) | ((value >> shift) & 1)
            self._count += 1
            if self._count == 8:
                self.out.append(self._acc)
                if self._acc == 0xFF:
                    self.out.append(0x00)  # byte stuffing
                self._acc, self._count = 0, 0

    def finish(self) -> bytes:
        if self._count:
            pad = 8 - self._count
            self.write((1 << pad) - 1, pad)
        return bytes(self.out)


def _segment(marker: int, payload: bytes) -> bytes:
    return bytes([0xFF, marker]) + (len(payload) + 2).to_bytes(2, "big") + payload


def jpeg(blocks: list[list[int]], quality_step: int = 1, comment: str | None = None) -> bytes:
    """A greyscale baseline JPEG whose pixels are flat 8x8 blocks.

    blocks[row][col] is the grey level (0-255) of one block. quality_step (1-255) is the DC
    quantiser: encoding the same blocks with another step gives other bytes for the same
    picture (a pixel moves by at most step/16 grey levels), as re-saving a photo does.
    comment adds a JPEG comment segment (metadata that changes the bytes, not the picture).
    """
    if not 1 <= quality_step <= 255:
        raise ValueError("quality_step must be 1-255")
    rows, cols = len(blocks), len(blocks[0])
    dc_codes = _huffman_codes(_DC_BITS, _DC_VALUES)
    end_of_block = _huffman_codes(_AC_BITS, _AC_VALUES)[0x00]

    bits = _BitWriter()
    previous = 0
    for row in blocks:
        for level in row:
            quantised = round(8 * (max(0, min(255, level)) - 128) / quality_step)
            diff, previous = quantised - previous, quantised
            size = abs(diff).bit_length()
            bits.write(*dc_codes[size])
            if size:
                bits.write(diff if diff >= 0 else diff + (1 << size) - 1, size)
            bits.write(*end_of_block)

    out = b"\xff\xd8" + _segment(0xE0, _JFIF)
    if comment is not None:
        out += _segment(0xFE, comment.encode("utf-8"))
    out += _segment(0xDB, bytes([0, quality_step]) + bytes([1] * 63))
    out += _segment(
        0xC0,
        bytes([8])
        + (8 * rows).to_bytes(2, "big")
        + (8 * cols).to_bytes(2, "big")
        + bytes([1, 1, 0x11, 0]),
    )
    out += _segment(
        0xC4,
        bytes([0x00, *_DC_BITS, *_DC_VALUES, 0x10, *_AC_BITS, *_AC_VALUES]),
    )
    out += _segment(0xDA, bytes([1, 1, 0x00, 0, 63, 0]))
    return out + bits.finish() + b"\xff\xd9"


PHOTO_ROWS, PHOTO_COLS = 24, 32  # 256 x 192 pixels


def photo_blocks(seed: int) -> list[list[int]]:
    """A 'damage photo': a shaded panel with a dark dent. The seed sets the light direction
    and where the dent is, so different seeds are visibly different pictures."""
    angle = seed * 1.7
    dent_row, dent_col = (seed * 5) % PHOTO_ROWS, (seed * 11) % PHOTO_COLS
    picture = []
    for row in range(PHOTO_ROWS):
        line = []
        for col in range(PHOTO_COLS):
            level = 128 + 90 * math.cos(angle) * (col - 16) / 16
            level += 90 * math.sin(angle) * (row - 12) / 12
            if (row - dent_row) ** 2 + (col - dent_col) ** 2 <= 25:
                level -= 110
            line.append(int(max(0, min(255, level))))
        picture.append(line)
    return picture


def damage_photo(seed: int = 1, quality_step: int = 1, comment: str | None = None) -> bytes:
    """A JPEG damage photo. The same seed with another quality_step or comment is the same
    picture in other bytes (a re-saved copy); another seed is another picture."""
    return jpeg(photo_blocks(seed), quality_step=quality_step, comment=comment)


def scanned_estimate() -> bytes:
    """A scanned garage estimate: an image-only PDF of a pale page with darker text rows."""
    rows, cols = 33, 24  # 192 x 264 pixels, A4-like
    page = [
        [70 if 3 <= row <= 29 and row % 3 == 0 and 2 <= col <= 21 else 235 for col in range(cols)]
        for row in range(rows)
    ]
    return scanned_pdf(jpeg(page), width=8 * cols, height=8 * rows)


def scanned_text_page(lines: list[str]) -> bytes:
    """An image-only PDF of a typed page, as a scanner without OCR makes it: the words
    are pixels (rendered with Pillow, black on white, A4 at 150 dpi), so only OCR can read
    them. Large plain type, so Tesseract reads it without errors."""
    import io

    from PIL import Image, ImageDraw, ImageFont

    width, height = 1240, 1754
    page = Image.new("L", (width, height), 255)
    draw = ImageDraw.Draw(page)
    font = ImageFont.load_default(size=40)
    for number, line in enumerate(lines):
        draw.text((100, 150 + 80 * number), line, fill=0, font=font)
    out = io.BytesIO()
    page.save(out, "JPEG", quality=90)
    return scanned_pdf(out.getvalue(), width=width, height=height)
