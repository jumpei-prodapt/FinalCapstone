---
id: ADR-037
title: Uploads are read only into memory, after authentication and within a size limit, so a clear original never lands on disk
importance: high
criteria: [red_line_control]
decided_by: human
status: accepted
approved_in: Owner in chat in the I2 intake session on 2026-12-12 (chose "Memory only, 20 MB")
date: 2026-12-12
sources:
  - "command: grep -n 'spool_max_size\\|SpooledTemporaryFile' .venv/lib/python3.13/site-packages/starlette/formparsers.py (Starlette 1.10.0: each uploaded file is a SpooledTemporaryFile that moves to a temporary file on disk past 1 MiB)"
  - "command: uv run --frozen python -c 'import starlette, fastapi; print(starlette.__version__, fastapi.__version__)' (1.10.0, 0.168.0 on 2026-12-12)"
  - Independent review of PR task/intake-formats, finding F02 (Codex, 2026-12-12); FastAPI parses form parameters before it resolves the authentication dependency
  - docs/adr/ADR-026-document-content-at-rest.md (originals only encrypted at rest)
  - AGENTS.md red line 1
revisit_when: Uploads above the limit are needed (long scanned files), or intake moves to direct-to-storage uploads (Azure Blob with a customer-managed key)
---

## Context

ADR-026 keeps originals encrypted at rest. But `POST /intake/documents` declares an
`UploadFile`, so Starlette parses the multipart body before our code runs: a file above
1 MiB is spooled to an unencrypted temporary file in the system temp directory, and the
parse happens before authentication, so even an anonymous request writes to disk. The
photos and scans of a claim are routinely above 1 MiB. Deleting the temp file afterwards
does not erase it from the disk.

## Options

1. **Read into memory only (PM's recommendation, and mine).** A fixed upload limit (20 MB,
   the limit the readers already apply). The route takes the raw request: authentication,
   role and idempotency-key checks run first; a `Content-Length` above the limit is refused
   with 413 before reading; the body is then streamed into memory and cut off at the limit
   (also when no `Content-Length` is sent), and the multipart is parsed in memory with
   python-multipart. Exactly one file part, `kind` and an optional `claim_id`; anything else
   is 422. Costs: our own small multipart handling instead of FastAPI's form parameters, and
   memory for at most the limit per concurrent upload.
2. **Raise Starlette's spool threshold above the limit.** One line (`spool_max_size`), but a
   process-wide patch of a library internal, still parsed before authentication, and silently
   undone by a library change.
3. **Encrypted temporary storage.** Spool to disk, encrypted with an ephemeral key. Allows
   large files, but more code and a key to handle for little gain at a 20 MB limit.
4. **Accept and document.** Rely on the host (encrypted disk, tmpfs). No guarantee in the
   prototype, and the red line says no clear data at rest.

## Decision

Option 1, with a 20 MB limit, approved by the owner. Built in `app/intake/multipart.py`;
the route reads the body itself after authentication, role and idempotency-key checks.

## Consequences

Files above 20 MB are refused (413); a long scan has to be split. Memory per upload is
bounded by the limit. `tests/integration/test_intake_upload_memory.py` checks that an upload above 1 MiB creates
no temporary file, that an unauthenticated upload is refused first, and that FastAPI's own
form parsing would have created one (positive control).
