"""Read an upload's multipart body into memory only (ADR-037).

FastAPI's form parameters spool a file above 1 MiB to an unencrypted temporary file, and
they parse before authentication. The upload route instead reads the raw body itself,
after the caller is authenticated: a declared length above the limit is refused before
reading, the stream is cut off at the limit, and the parts are parsed in memory. One file
part, one kind and at most one claim id; anything else is refused.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field

from python_multipart.multipart import MultipartParser, parse_options_header

from app.intake.readers import MAX_UPLOAD_BYTES, PayloadTooLarge, UnsupportedFile

# Room for the part headers, the boundary lines and the two small fields.
_ENVELOPE_BYTES = 64 * 1024
MAX_BODY_BYTES = MAX_UPLOAD_BYTES + _ENVELOPE_BYTES
_MAX_FIELD_BYTES = 256
_FIELDS = frozenset({"kind", "claim_id", "document_kind"})
_FILE_FIELD = "file"
# kind, claim_id, document_kind and file; a few more only so that the refusal names the
# real problem.
_MAX_PARTS = 8

__all__ = ["MAX_BODY_BYTES", "PayloadTooLarge", "UploadForm", "parse", "read_body"]


class _TooManyParts(Exception):
    pass


class _DuplicateHeader(Exception):
    pass


@dataclass
class _Part:
    headers: dict[bytes, bytes] = field(default_factory=dict)
    data: bytearray = field(default_factory=bytearray)


@dataclass(frozen=True)
class UploadForm:
    kind: str
    content: bytes
    filename: str | None
    content_type: str | None
    claim_id: str | None
    # None when the field is absent; an empty field is "" and refused by the route.
    document_kind: str | None = None


async def read_body(content_length: str | None, stream: AsyncIterator[bytes]) -> bytes:
    """The whole body, in memory, never more than MAX_BODY_BYTES."""
    if content_length is not None:
        try:
            declared = int(content_length)
        except ValueError:
            raise UnsupportedFile("invalid_content_length") from None
        if declared > MAX_BODY_BYTES:
            raise PayloadTooLarge("upload_too_large")  # refused before reading
    body = bytearray()
    async for chunk in stream:
        body += chunk
        if len(body) > MAX_BODY_BYTES:
            raise PayloadTooLarge("upload_too_large")
    return bytes(body)


def parse(content_type: str | None, body: bytes) -> UploadForm:
    media, params = parse_options_header(content_type or "")
    boundary = params.get(b"boundary")
    if media != b"multipart/form-data" or not boundary:
        raise UnsupportedFile("multipart_required")

    parts: list[_Part] = []
    header_name = bytearray()
    header_value = bytearray()
    parts_ended = 0
    body_ended = False

    def on_part_begin() -> None:
        if len(parts) >= _MAX_PARTS:
            raise _TooManyParts
        parts.append(_Part())

    def on_part_end() -> None:
        nonlocal parts_ended
        parts_ended += 1

    def on_end() -> None:
        nonlocal body_ended
        body_ended = True

    def on_header_field(data: bytes, start: int, end: int) -> None:
        header_name.extend(data[start:end])

    def on_header_value(data: bytes, start: int, end: int) -> None:
        header_value.extend(data[start:end])

    def on_header_end() -> None:
        name = bytes(header_name).lower()
        if name in parts[-1].headers:
            # A repeated header would let the last copy hide the first (a filename on a
            # field, say): refused.
            raise _DuplicateHeader
        parts[-1].headers[name] = bytes(header_value)
        header_name.clear()
        header_value.clear()

    def on_part_data(data: bytes, start: int, end: int) -> None:
        parts[-1].data.extend(data[start:end])

    try:
        # The constructor refuses a boundary above 256 bytes: inside the try (R11).
        parser = MultipartParser(
            boundary,
            {
                "on_part_begin": on_part_begin,
                "on_header_field": on_header_field,
                "on_header_value": on_header_value,
                "on_header_end": on_header_end,
                "on_part_data": on_part_data,
                "on_part_end": on_part_end,
                "on_end": on_end,
            },
            max_size=MAX_BODY_BYTES,
        )
        parser.write(body)
        parser.finalize()
    except _TooManyParts:
        raise UnsupportedFile("too_many_parts") from None
    except _DuplicateHeader:
        raise UnsupportedFile("malformed_multipart") from None
    except Exception:  # noqa: BLE001 - a malformed body; the parser's message may quote it
        raise UnsupportedFile("malformed_multipart") from None
    # finalize() does not check that the closing boundary came, and the parser stops at
    # the first "--boundary--" even when junk follows it: a body cut off, or closed early,
    # would be stored as if complete (R02). The first closing delimiter must end the body.
    closing = b"\r\n--" + boundary + b"--"
    at = body.find(closing)
    if (
        not body_ended
        or parts_ended != len(parts)
        or at < 0
        or body[at + len(closing) :] not in (b"", b"\r\n")
    ):
        raise UnsupportedFile("malformed_multipart")
    return _form(parts)


def _form(parts: list[_Part]) -> UploadForm:
    fields: dict[str, str] = {}
    files: list[tuple[_Part, str | None]] = []
    for part in parts:
        disposition, params = parse_options_header(part.headers.get(b"content-disposition"))
        name = params.get(b"name", b"").decode("utf-8", errors="replace")
        if disposition != b"form-data" or not name:
            raise UnsupportedFile("malformed_multipart")
        raw_name = params.get(b"filename")
        if name == _FILE_FIELD:
            if raw_name is None:  # a file part carries a filename, maybe empty (R12)
                raise UnsupportedFile("exactly_one_file_and_kind")
            files.append((part, raw_name.decode("utf-8", "replace")))
            continue
        if (
            raw_name is not None
            or name not in _FIELDS
            or name in fields
            or len(part.data) > _MAX_FIELD_BYTES
        ):
            raise UnsupportedFile("exactly_one_file_and_kind")
        fields[name] = part.data.decode("utf-8", errors="replace").strip()
    if len(files) != 1 or "kind" not in fields:
        raise UnsupportedFile("exactly_one_file_and_kind")
    part, filename = files[0]
    if len(part.data) > MAX_UPLOAD_BYTES:
        raise PayloadTooLarge("upload_too_large")
    content_type = part.headers.get(b"content-type")
    return UploadForm(
        kind=fields["kind"],
        content=bytes(part.data),
        filename=filename or None,
        content_type=None if content_type is None else content_type.decode("latin-1"),
        claim_id=fields.get("claim_id") or None,
        document_kind=fields.get("document_kind"),
    )
