"""The upload service: read, tokenise, link, warn and store a document in one transaction.

What is kept (ADR-026): the original, encrypted with the document key, in
document_originals; page text and the file name only tokenised; a keyed MAC of the bytes
(duplicate check) and, for photos, a perceptual hash. Clear text exists only in memory
during the request. A document never opens a claim (ADR-027).
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from cryptography.fernet import Fernet
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import audit, claims, idempotency
from app.db import Database
from app.domain import (
    FORMAT_INTAKE_KIND,
    INTAKE_KIND_DOCUMENT_KIND,
    INTAKE_KIND_FORMAT,
    DocumentLink,
    DocumentWarningCode,
    IntakeKind,
    OcrStatus,
    SourceFormat,
)
from app.errors import Conflict, NotFound
from app.intake import free_text, linking, photos, readers
from app.models import (
    Claim,
    Document,
    DocumentOriginal,
    DocumentPage,
    DocumentWarning,
    User,
)
from app.observability import log_event
from app.privacy.tokens import Tokenizer
from app.schemas import ClaimSummaryOut, DocumentOut, DocumentSummaryOut, DocumentWarningOut

SCOPE = "documents"
_MAX_FILENAME = 255


@dataclass(frozen=True)
class Upload:
    kind: IntakeKind
    content: bytes
    filename: str | None
    claim_id: str | None
    content_type: str | None = None


@dataclass(frozen=True)
class NewDocument:
    """Everything needed to store one document; texts are clear, tokenised on store."""

    kind: IntakeKind
    original: bytes
    reading: readers.Reading
    filename: str | None
    claim_id: str | None
    known: dict[str, str] | None = None


def fingerprint(tokenizer: Tokenizer, content: bytes) -> str:
    return tokenizer.mac(b"document-content\x1f" + content)


def upload(
    db: Database, tokenizer: Tokenizer, cipher: Fernet, item: Upload, key: str, user: User
) -> tuple[str, bool]:
    """Store an uploaded document once per idempotency key. Returns (document_id, created)."""
    filename = item.filename or None
    if filename is not None and len(filename) > _MAX_FILENAME:
        raise readers.UnsupportedFile("filename_too_long")  # refused, not cut (review F14)
    request = idempotency.Request(
        tokenizer,
        f"{SCOPE}:{user.username}",
        key,
        {
            "kind": item.kind.value,
            "claim_id": item.claim_id,
            "content": fingerprint(tokenizer, item.content),
            "filename": tokenizer.mac(b"document-filename\x1f" + (filename or "").encode()),
            # The media type decides how an email is read (review R14).
            "media_type": readers.media_type(item.content_type),
        },
    )
    with db.session() as session:
        replay = request.lookup(session)
        if replay is not None:
            return replay, False
        if item.claim_id is not None and session.get(Claim, item.claim_id) is None:
            raise NotFound("claim_not_found")

    # Read outside the write transaction: OCR can take seconds.
    reading = readers.read(item.kind, item.content, item.content_type)
    new = NewDocument(item.kind, item.content, reading, filename, item.claim_id)
    # A second attempt settles a race with an upload of the same file under another key
    # (review F04): the unique fingerprint per claim refuses the later insert, and the
    # retry finds the stored document and answers 200 with it.
    for attempt in range(2):
        try:
            with db.session() as session:
                replay = request.lookup(session)
                if replay is not None:
                    return replay, False
                document_id, created = store(session, tokenizer, cipher, new, user)
                request.remember(session, document_id)
            return document_id, created
        except IntegrityError:
            with db.session() as session:
                replay = request.lookup(session)
            if replay is not None:
                return replay, False
            if attempt:
                raise
    raise AssertionError("unreachable")


def store(
    session: Session, tokenizer: Tokenizer, cipher: Fernet, new: NewDocument, user: User
) -> tuple[str, bool]:
    """Store one document in the caller's transaction. Returns (document_id, created);
    created is False when the same bytes are already on the same claim."""
    if new.claim_id is not None and session.get(Claim, new.claim_id) is None:
        raise NotFound("claim_not_found")
    content_mac = fingerprint(tokenizer, new.original)
    if new.claim_id is not None:
        # Before anything is tokenised, so a refused upload leaves no vault row (R18).
        _refuse_other_kind(session, new.claim_id, content_mac, new.kind)
    known = new.known
    if known is None and new.claim_id is not None:
        known = claims.known_values(session, tokenizer, new.claim_id)

    tokenised = _tokenised_pages(session, tokenizer, new.reading.pages, known, new.kind)
    page_texts = [None if page is None else page.text for page in tokenised]
    filename = (
        None
        if new.filename is None
        else free_text.tokenise_name(session, tokenizer, new.filename, known)
    )

    claim_id = new.claim_id
    if claim_id is None and any(page is not None for page in tokenised):
        # Only tokens the recognisers issued in this call count, never token-like text
        # the sender wrote into the document.
        policies = {t for page in tokenised if page for t in page.of("policy.number")}
        plates = {t for page in tokenised if page for t in page.of("vehicle.plate")}
        mentioned = linking.dates_in(
            "\n".join(page.text for page in new.reading.pages if page.text)
        )
        claim_id = linking.match_claim(session, policies, plates, mentioned)
        if claim_id is not None:
            # Defence in depth (review S1): tokenised again from the clear text with the
            # matched claim's declared values, so they are replaced wherever the
            # recognisers missed them, as when the sender names the claim.
            matched = claims.known_values(session, tokenizer, claim_id)
            again = _tokenised_pages(session, tokenizer, new.reading.pages, matched, new.kind)
            page_texts = [None if page is None else page.text for page in again]
            filename = (
                None
                if new.filename is None
                else free_text.tokenise_name(session, tokenizer, new.filename, matched)
            )

    if claim_id is not None:
        same = session.scalars(
            select(Document).where(
                Document.claim_id == claim_id, Document.content_fingerprint == content_mac
            )
        ).first()
        if same is not None:
            _ensure_same_kind(same.source_format, new.kind)
            _refresh_if_unread(session, same, new.reading, page_texts, user)
            return same.document_id, False

    document_id = str(uuid.uuid4())
    storage_ref = f"orig-{uuid.uuid4().hex}"
    link = DocumentLink.ATTACHED if claim_id is not None else DocumentLink.NEEDS_REVIEW
    source_format = INTAKE_KIND_FORMAT[new.kind]
    session.add(
        Document(
            document_id=document_id,
            claim_id=claim_id,
            link=link,
            kind=INTAKE_KIND_DOCUMENT_KIND[new.kind],
            source_format=source_format,
            content_fingerprint=content_mac,
            perceptual_hash=new.reading.perceptual_hash,
            page_count=len(new.reading.pages),
            ocr_status=new.reading.ocr_status,
            storage_ref=storage_ref,
            filename_tokenised=filename,
            received_by=user.username,
        )
    )
    session.flush()
    session.add(
        DocumentOriginal(
            storage_ref=storage_ref,
            document_id=document_id,
            ciphertext=cipher.encrypt(new.original),
        )
    )
    for page_no, (page, text) in enumerate(
        zip(new.reading.pages, page_texts, strict=True), start=1
    ):
        session.add(
            DocumentPage(
                document_id=document_id,
                page_no=page_no,
                ocr_status=page.ocr_status,
                ocr_confidence=page.ocr_confidence,
                text_tokenised=text
                if page.ocr_status in (OcrStatus.DONE, OcrStatus.NOT_REQUIRED)
                else None,
            )
        )
    reused_on = (
        []
        if new.reading.perceptual_hash is None
        else _claims_with_same_picture(session, new.reading.perceptual_hash, claim_id)
    )
    for other in reused_on:
        session.add(
            DocumentWarning(
                document_id=document_id,
                code=DocumentWarningCode.PHOTO_REUSED,
                other_claim_id=other,
            )
        )
    session.flush()
    audit.record(
        session,
        actor=user.username,
        action="document.received",
        claim_id=claim_id,
        target_id=document_id,
        reason=link.value,
    )
    if reused_on:
        audit.record(
            session,
            actor=user.username,
            action="document.photo_reused",
            claim_id=claim_id,
            target_id=document_id,
            reason=DocumentWarningCode.PHOTO_REUSED.value,
        )
    _log_received(user.username, new.kind, link, new.reading.ocr_status, claim_id)
    return document_id, True


def _refuse_other_kind(session: Session, claim_id: str, content_mac: str, kind: IntakeKind) -> None:
    """The same bytes under another kind would skip that kind's checks (a photo's reuse
    check, say): refused, not silently merged (review F07)."""
    other = session.scalars(
        select(Document.source_format).where(
            Document.claim_id == claim_id, Document.content_fingerprint == content_mac
        )
    ).first()
    if other is not None:
        _ensure_same_kind(other, kind)


def _ensure_same_kind(stored: SourceFormat, kind: IntakeKind) -> None:
    if stored is not INTAKE_KIND_FORMAT[kind]:
        raise Conflict("document_exists_with_other_kind")


def _log_received(
    actor: str, kind: IntakeKind, link: DocumentLink, ocr: OcrStatus, claim_id: str | None
) -> None:
    """A waiting document has no claim: claim_id is left out rather than logged as None."""
    stage, status, outcome = kind.value, link.value, ocr.value
    if claim_id is None:
        log_event("document.received", actor=actor, stage=stage, status=status, outcome=outcome)
    else:
        log_event(
            "document.received",
            claim_id=claim_id,
            actor=actor,
            stage=stage,
            status=status,
            outcome=outcome,
        )


def _refresh_if_unread(
    session: Session,
    document: Document,
    reading: readers.Reading,
    page_texts: list[str | None],
    user: User,
) -> None:
    """A resend of a stored document that could not be read then (OCR pending, or text
    withheld because it could not be tokenised) fills in what reads now (review F08). The
    same bytes give the same pages; pages that already hold text are left alone."""
    pages = session.scalars(
        select(DocumentPage)
        .where(DocumentPage.document_id == document.document_id)
        .order_by(DocumentPage.page_no)
    ).all()
    if len(pages) != len(reading.pages):
        return
    # Fail closed per document, as on first receipt (review R05): page_texts is all None
    # when any page could not be tokenised; each readable page then gets its text, as
    # store() does.
    whole = all(
        page.text is None or text is not None
        for page, text in zip(reading.pages, page_texts, strict=True)
    )
    changed = False
    for row, page, text in zip(pages, reading.pages, page_texts, strict=True):
        if row.text_tokenised is not None:
            continue
        if row.ocr_status is OcrStatus.PENDING and page.ocr_status is not OcrStatus.PENDING:
            row.ocr_status = page.ocr_status
            changed = True
        readable = page.ocr_status in (OcrStatus.DONE, OcrStatus.NOT_REQUIRED)
        if whole and readable and text is not None:
            row.ocr_status = page.ocr_status
            row.text_tokenised = text
            changed = True
    if not changed:
        return
    statuses = readers.Reading(
        [readers.PageText(r.text_tokenised, r.ocr_status) for r in pages]
    ).ocr_status
    if document.ocr_status is not OcrStatus.NOT_REQUIRED:
        document.ocr_status = statuses
    session.flush()
    audit.record(
        session,
        actor=user.username,
        action="document.reread",
        claim_id=document.claim_id,
        target_id=document.document_id,
        reason=document.ocr_status.value,
    )


def _tokenised_pages(
    session: Session,
    tokenizer: Tokenizer,
    pages: list[readers.PageText],
    known: dict[str, str] | None,
    kind: IntakeKind,
) -> list[free_text.TokenisedText | None]:
    """Each page's text, tokenised. Fail closed per document (review F06): if any page
    that has text cannot be tokenised, no page text is kept and the content is not used to
    link, because the pages that did tokenise would be judged without the rest."""
    out: list[free_text.TokenisedText | None] = []
    for page in pages:
        if page.text is None:
            out.append(None)
            continue
        result = free_text.tokenise(
            session, tokenizer, page.text, known, stage=f"intake.{kind.value}"
        )
        if result is None:
            return [None] * len(pages)
        out.append(result)
    return out


def _claims_with_same_picture(session: Session, phash: str, claim_id: str | None) -> list[str]:
    """Other claims that already hold a photo of the same picture (ADR-035)."""
    rows = session.execute(
        select(Document.claim_id, Document.perceptual_hash).where(
            Document.perceptual_hash.is_not(None), Document.claim_id.is_not(None)
        )
    ).all()
    others = {
        other
        for other, other_hash in rows
        if other is not None
        and other != claim_id
        and other_hash is not None
        and photos.same_picture(phash, other_hash)
    }
    return sorted(others)


# --- views ---


def _warnings(session: Session, document_id: str) -> list[DocumentWarningOut]:
    rows = session.scalars(
        select(DocumentWarning)
        .where(DocumentWarning.document_id == document_id)
        .order_by(DocumentWarning.id)
    )
    return [DocumentWarningOut(code=row.code.value, claim_id=row.other_claim_id) for row in rows]


def _summary(session: Session, document: Document) -> DocumentSummaryOut:
    return DocumentSummaryOut(
        document_id=document.document_id,
        kind=FORMAT_INTAKE_KIND[document.source_format].value,
        claim_id=document.claim_id,
        link=document.link.value,
        warnings=_warnings(session, document.document_id),
        ocr_status=document.ocr_status.value,
        page_count=document.page_count,
        filename=document.filename_tokenised,
        received_at=document.received_at,
    )


def summary(db: Database, document_id: str) -> DocumentSummaryOut:
    with db.session() as session:
        document = session.get(Document, document_id)
        if document is None:
            raise NotFound("document_not_found")
        return _summary(session, document)


def view(db: Database, document_id: str) -> DocumentOut:
    with db.session() as session:
        document = session.get(Document, document_id)
        if document is None:
            raise NotFound("document_not_found")
        pages: Sequence[DocumentPage] = session.scalars(
            select(DocumentPage)
            .where(DocumentPage.document_id == document_id)
            .order_by(DocumentPage.page_no)
        ).all()
        texts = [page.text_tokenised for page in pages if page.text_tokenised is not None]
        return DocumentOut(
            **_summary(session, document).model_dump(),
            text="\n\n".join(texts) if texts else None,
        )


def list_for_claim(db: Database, claim_id: str) -> list[DocumentSummaryOut]:
    with db.session() as session:
        if session.get(Claim, claim_id) is None:
            raise NotFound("claim_not_found")
        documents = session.scalars(
            select(Document)
            .where(Document.claim_id == claim_id)
            .order_by(Document.received_at, Document.document_id)
        ).all()
        return [_summary(session, document) for document in documents]


def list_claims(db: Database) -> list[ClaimSummaryOut]:
    with db.session() as session:
        rows = session.scalars(select(Claim).order_by(Claim.claim_id)).all()
        return [ClaimSummaryOut(claim_id=row.claim_id, status=row.status.value) for row in rows]
