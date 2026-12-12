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

from app.errors import DomainError
from app.intake.readers import MAX_UPLOAD_BYTES, UnsupportedFile

# Room for the part headers, the boundary lines and the two small fields.
_ENVELOPE_BYTES = 64 * 1024
MAX_BODY_BYTES = MAX_UPLOAD_BYTES + _ENVELOPE_BYTES
_MAX_FIELD_BYTES = 256
_FIELDS = frozenset({"kind", "claim_id"})
_FILE_FIELD = "file"


class PayloadTooLarge(DomainError):
    status_code = 413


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

    def on_part_begin() -> None:
        parts.append(_Part())

    def on_header_field(data: bytes, start: int, end: int) -> None:
        header_name.extend(data[start:end])

    def on_header_value(data: bytes, start: int, end: int) -> None:
        header_value.extend(data[start:end])

    def on_header_end() -> None:
        parts[-1].headers[bytes(header_name).lower()] = bytes(header_value)
        header_name.clear()
        header_value.clear()

    def on_part_data(data: bytes, start: int, end: int) -> None:
        parts[-1].data.extend(data[start:end])

    parser = MultipartParser(
        boundary,
        {
            "on_part_begin": on_part_begin,
            "on_header_field": on_header_field,
            "on_header_value": on_header_value,
            "on_header_end": on_header_end,
            "on_part_data": on_part_data,
        },
        max_size=MAX_BODY_BYTES,
    )
    try:
        parser.write(body)
        parser.finalize()
    except Exception:  # noqa: BLE001 - a malformed body; the parser's message may quote it
        raise UnsupportedFile("malformed_multipart") from None
    return _form(parts)


def _form(parts: list[_Part]) -> UploadForm:
    fields: dict[str, str] = {}
    files: list[tuple[_Part, str | None]] = []
    for part in parts:
        disposition, params = parse_options_header(part.headers.get(b"content-disposition"))
        name = params.get(b"name", b"").decode("utf-8", errors="replace")
        if disposition != b"form-data" or not name:
            raise UnsupportedFile("malformed_multipart")
        if name == _FILE_FIELD:
            raw_name = params.get(b"filename")
            files.append((part, None if raw_name is None else raw_name.decode("utf-8", "replace")))
            continue
        if name not in _FIELDS or name in fields or len(part.data) > _MAX_FIELD_BYTES:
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
    )
