"""A scan sent without a claim id is linked by what OCR reads in it.

The follow-up of ADR-027, with OCR run locally by Tesseract (ADR-004). The scan is an
image-only PDF of a typed garage estimate for CL-30418: the policy number, registration
and incident date exist only as pixels. Linking it to the claim proves that intake ran
OCR, tokenised what it read, and matched it by content like an email (ADR-027).

Tesseract must be installed where the tests run: CI installs it (.github/workflows/ci.yml),
locally `brew install tesseract`. The control test fails, saying so, when it is missing.
"""

import io
import shutil
import subprocess  # nosec B404 - runs the local tesseract binary on test data only

import pytest
from pypdf import PdfReader

from harness.leak_scan import LeakScanner
from tests.support import documents
from tests.support.api import Api
from tests.support.forms import canary

SCANNER = LeakScanner.from_file()
SCAN_LINES = [
    "SRI MURUGAN MOTORS, ADYAR",
    "GARAGE ESTIMATE",
    f"Policy: {canary('policy.number')}",
    f"Vehicle: {canary('vehicle.plate')}",
    "Date of loss: 01/12/2026",
    "Rear bumper replacement: Rs 42,000",
]


def test_the_scan_has_no_text_layer_and_tesseract_reads_it() -> None:
    """Control: the identifiers are not in the file as text, and OCR can read them."""
    scan = documents.scanned_text_page(SCAN_LINES)
    page = PdfReader(io.BytesIO(scan)).pages[0]
    assert page.extract_text().strip() == "", "no text layer: only OCR can read it"
    assert SCANNER.scan(scan.decode("latin-1")) == [], "the values are pixels, not bytes"

    tesseract = shutil.which("tesseract")
    assert tesseract, "Tesseract is not installed (brew install tesseract; CI installs it)"
    read = subprocess.run(  # noqa: S603  # nosec B603 - fixed binary, test image on stdin
        [tesseract, "stdin", "stdout"], input=page.images[0].data, capture_output=True, check=True
    ).stdout.decode("utf-8", "replace")
    assert {hit.data_class for hit in SCANNER.scan(read)} >= {"policy.number", "vehicle.plate"}
    assert "01/12/2026" in read


@pytest.mark.req("INTAKE-4-FORMATS-ONE-CLAIM")
def test_a_scan_sent_without_a_claim_id_is_linked_by_its_ocr_text(api: Api) -> None:
    claim_id = api.submitted_claim_id()  # the web form, CL-30418

    scan = api.uploaded(
        "document", "scan-0001.pdf", documents.scanned_text_page(SCAN_LINES), documents.PDF
    )

    summary = {key: scan.get(key) for key in ("kind", "claim_id", "link")}
    assert summary == {"kind": "document", "claim_id": claim_id, "link": "attached"}, summary
    assert api.claim_ids() == [claim_id], "the scan joined the claim; no second claim"
    assert [d["document_id"] for d in api.documents_of(claim_id)] == [scan["document_id"]]

    text = api.document(scan["document_id"])["text"]
    assert isinstance(text, str) and "Rear bumper" in text, "the OCR text is kept, tokenised"
    claim = api.call("adj_a", "GET", f"/claims/{claim_id}").json()
    missing = [k for k in ("policy_number", "vehicle_reg") if claim[k] not in text]
    assert missing == [], f"the OCR text carries the form's tokens; missing {missing}"
    assert SCANNER.scan(text) == [], "no clear value in the OCR text"
