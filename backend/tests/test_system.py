import json
import sys
import time
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas

BACKEND_DIR = Path(__file__).resolve().parents[1]
ROOT_DIR = BACKEND_DIR.parent
sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings
from app.database.session import Base, engine
from app.main import app
from app.models.models import Invoice, InvoiceLineItem, ValidationStatus
from app.schemas.schemas import ExtractedInvoicePayload
from app.services.ai_extraction.extractor import OpenAIExtractionProvider
from app.services.document_processor.processor import DocumentProcessor
from app.services.validation.validator import FinancialValidator


HEADERS = {"X-API-Key": get_settings().API_KEY}
SAMPLE_DIR = ROOT_DIR / "sample_data"


@pytest.fixture(scope="module", autouse=True)
def setup_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


# ---------------------------------------------------------------------------
# 1. Document Processing Tests (PDF, Scanned PDF, JPG/PNG/TIFF, Excel, CSV, Corrupted, Large Multi-page)
# ---------------------------------------------------------------------------
def test_digital_pdf_extraction():
    proc = DocumentProcessor()
    res = proc.process_file(SAMPLE_DIR / "inv_digital_valid_01.pdf", ".pdf")
    assert res.page_count == 1
    assert res.ocr_used is False
    assert "INV-2026-001" in res.segments[0].raw_text


def test_scanned_pdf_ocr():
    proc = DocumentProcessor()
    res = proc.process_file(SAMPLE_DIR / "inv_scanned_pdf_07.pdf", ".pdf")
    assert res.ocr_used is True
    assert "INV-2026-007" in res.segments[0].raw_text or "Beacon" in res.segments[0].raw_text


def test_png_and_jpg_ocr():
    proc = DocumentProcessor()
    png_res = proc.process_file(SAMPLE_DIR / "inv_image_png_09.png", ".png")
    jpg_res = proc.process_file(SAMPLE_DIR / "inv_image_jpg_10.jpg", ".jpg")
    assert png_res.ocr_used is True
    assert jpg_res.ocr_used is True
    assert "INV-2026-009" in png_res.segments[0].raw_text
    assert "INV-2026-010" in jpg_res.segments[0].raw_text


def test_multiframe_tiff_processing():
    proc = DocumentProcessor()
    res = proc.process_file(SAMPLE_DIR / "inv_image_tiff_11.tiff", ".tiff")
    assert res.page_count == 2
    assert res.ocr_used is True
    assert "INV-2026-011" in res.segments[0].raw_text


def test_multisheet_excel_and_csv_parsing():
    proc = DocumentProcessor()
    xlsx_res = proc.process_file(SAMPLE_DIR / "ledger_multisheet_12.xlsx", ".xlsx")
    assert xlsx_res.page_count == 2
    assert xlsx_res.segments[0].sheet_name == "Invoices"
    assert xlsx_res.segments[1].sheet_name == "Summary"
    assert len(xlsx_res.segments[0].rows) == 2

    csv_res = proc.process_file(SAMPLE_DIR / "ledger_invoices_13.csv", ".csv")
    assert csv_res.page_count == 1
    assert len(csv_res.segments[0].rows) == 2


def test_corrupted_file_handling():
    proc = DocumentProcessor()
    with pytest.raises(ValueError, match="Corrupted"):
        proc.process_file(SAMPLE_DIR / "corrupted_invalid_15.pdf", ".pdf")


def test_large_1000_page_pdf_streaming(tmp_path):
    large_pdf = tmp_path / "large_1000_pages.pdf"
    c = canvas.Canvas(str(large_pdf))
    for i in range(1, 1001):
        c.drawString(50, 750, f"Page {i} - Invoice INV-2026-1000 Batch Record {i}")
        c.showPage()
    c.save()

    proc = DocumentProcessor()
    pages_seen = 0
    for page in proc.pdf_processor.iter_pages(large_pdf):
        pages_seen += 1
        assert page.extraction_source == "digital"
    assert pages_seen == 1000


# ---------------------------------------------------------------------------
# 2. AI Extraction Schema, Missing Fields, Invalid JSON Retry, Uncertain Data
# ---------------------------------------------------------------------------
def test_openai_provider_valid_json_and_retry_on_invalid_json():
    provider = OpenAIExtractionProvider(api_key="dummy-key", base_url="https://api.openai.com/v1", model="gpt-4o-mini", max_retries=2)

    valid_json = json.dumps({
        "invoice_number": "INV-900",
        "invoice_date": "2026-12-01",
        "supplier_name": "Test Supplier",
        "customer_name": None,
        "subtotal": 100.0,
        "tax": 10.0,
        "total": 110.0,
        "currency": "USD",
        "line_items": [{"description": "Service", "quantity": 1, "unit_price": 100.0, "amount": 100.0, "page_number": 1}],
        "field_confidences": {"invoice_number": 0.99, "customer_name": 0.0},
        "evidence": {},
        "uncertain_fields": ["customer_name"],
    })

    bad_resp = MagicMock()
    bad_resp.choices = [MagicMock(message=MagicMock(content="{not valid json"))]

    bad_schema_resp = MagicMock()
    bad_schema_resp.choices = [MagicMock(message=MagicMock(content='{"subtotal": "not_a_number"}'))]

    good_resp = MagicMock()
    good_resp.choices = [MagicMock(message=MagicMock(content=valid_json))]

    provider.client = MagicMock()
    provider.client.chat.completions.create.side_effect = [bad_resp, bad_schema_resp, good_resp]

    payload, _, _ = provider.extract("Invoice INV-900", "test.pdf", 1)
    assert isinstance(payload, ExtractedInvoicePayload)
    assert payload.invoice_number == "INV-900"
    assert payload.customer_name is None
    assert "customer_name" in payload.uncertain_fields
    assert provider.client.chat.completions.create.call_count == 3


# ---------------------------------------------------------------------------
# 3. Deterministic Financial Validation Unit Tests
# ---------------------------------------------------------------------------
def test_financial_validator_rules():
    from app.database.session import SessionLocal

    db = SessionLocal()
    validator = FinancialValidator()
    try:
        # Valid invoice
        inv_ok = Invoice(
            id="v-ok",
            document_id="d-ok",
            invoice_number="INV-VAL-1",
            invoice_date="2026-12-01",
            supplier_name="Valid Ltd",
            subtotal=200.0,
            tax=20.0,
            total=220.0,
            currency="USD",
            line_items=[InvoiceLineItem(description="Item", quantity=2, unit_price=100.0, amount=200.0)],
        )
        res_ok = validator.validate_invoice(inv_ok, db)
        assert res_ok.status == ValidationStatus.VALID.value

        # Math error + line item mismatch + negative value + missing fields
        inv_bad = Invoice(
            id="v-bad",
            document_id="d-bad",
            invoice_number=None,
            invoice_date="not-a-date",
            supplier_name="Bad Ltd",
            subtotal=300.0,
            tax=30.0,
            total=999.0,
            currency="USD",
            line_items=[InvoiceLineItem(description="Item", quantity=2, unit_price=100.0, amount=250.0)],
        )
        res_bad = validator.validate_invoice(inv_bad, db)
        codes = {i.error_code for i in res_bad.issues}
        assert "MISSING_REQUIRED_FIELD" in codes
        assert "TOTAL_MISMATCH" in codes
        assert "LINE_ITEM_CALCULATION_MISMATCH" in codes
        assert "SUBTOTAL_LINE_ITEMS_MISMATCH" in codes
        assert "INVALID_DATE_FORMAT" in codes
        assert res_bad.status == ValidationStatus.NEEDS_REVIEW.value
    finally:
        db.close()


# ---------------------------------------------------------------------------
# 4. End-to-End REST API Tests (Upload, Polling, Results, Search, Corrections, Compare, Reprocess)
# ---------------------------------------------------------------------------
def _wait_for_completion(client: TestClient, doc_id: str, timeout: float = 15.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        r = client.get(f"/api/documents/{doc_id}/status", headers=HEADERS)
        assert r.status_code == 200
        data = r.json()
        if data["processing_status"] in {"COMPLETED", "NEEDS_REVIEW", "FAILED"}:
            return data
        time.sleep(0.25)
    raise TimeoutError(f"Document {doc_id} did not finish processing within {timeout}s")


def test_api_auth_required(client: TestClient):
    r = client.get("/api/documents")
    assert r.status_code == 401


def test_api_end_to_end_workflow(client: TestClient):
    # Upload multiple documents simultaneously (PDF, Math Error PDF, Excel, Corrupted PDF)
    files_to_upload = [
        ("files", ("inv_digital_valid_01.pdf", (SAMPLE_DIR / "inv_digital_valid_01.pdf").read_bytes(), "application/pdf")),
        ("files", ("inv_math_error_03.pdf", (SAMPLE_DIR / "inv_math_error_03.pdf").read_bytes(), "application/pdf")),
        ("files", ("ledger_multisheet_12.xlsx", (SAMPLE_DIR / "ledger_multisheet_12.xlsx").read_bytes(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")),
        ("files", ("corrupted_invalid_15.pdf", (SAMPLE_DIR / "corrupted_invalid_15.pdf").read_bytes(), "application/pdf")),
    ]
    up_resp = client.post("/api/documents/upload", files=files_to_upload, headers=HEADERS)
    assert up_resp.status_code == 201
    up_data = up_resp.json()
    assert up_data["uploaded_count"] == 4

    doc_ids = {item["filename"]: item["document_id"] for item in up_data["items"]}

    # Verify duplicate file upload prevention
    dup_resp = client.post(
        "/api/documents/upload",
        files=[("files", ("inv_digital_valid_01.pdf", (SAMPLE_DIR / "inv_digital_valid_01.pdf").read_bytes(), "application/pdf"))],
        headers=HEADERS,
    )
    assert dup_resp.status_code == 201
    assert dup_resp.json()["duplicate_count"] == 1

    # Wait for background jobs
    statuses = {name: _wait_for_completion(client, did) for name, did in doc_ids.items()}
    assert statuses["inv_digital_valid_01.pdf"]["processing_status"] == "COMPLETED"
    assert statuses["inv_digital_valid_01.pdf"]["validation_status"] == "VALID"
    assert statuses["inv_math_error_03.pdf"]["validation_status"] == "NEEDS_REVIEW"
    assert statuses["corrupted_invalid_15.pdf"]["processing_status"] == "FAILED"

    # Now upload inv_pdf_compare_conflict_14.pdf (same INV-2026-001, different tax -> triggers DUPLICATE_INVOICE + comparison conflict)
    up2 = client.post(
        "/api/documents/upload",
        files=[("files", ("inv_pdf_compare_conflict_14.pdf", (SAMPLE_DIR / "inv_pdf_compare_conflict_14.pdf").read_bytes(), "application/pdf"))],
        headers=HEADERS,
    )
    assert up2.status_code == 201
    conflict_id = up2.json()["items"][0]["document_id"]
    doc_ids["inv_pdf_compare_conflict_14.pdf"] = conflict_id
    conflict_status = _wait_for_completion(client, conflict_id)
    assert conflict_status["validation_status"] == "NEEDS_REVIEW"
    conflict_errs = client.get(f"/api/documents/{conflict_id}/validation", headers=HEADERS).json()
    assert any(e["error_code"] == "DUPLICATE_INVOICE" for e in conflict_errs)

    # Check results, text, and validation endpoints
    doc1_id = doc_ids["inv_digital_valid_01.pdf"]
    res1 = client.get(f"/api/documents/{doc1_id}/results", headers=HEADERS).json()
    assert res1[0]["invoice_number"] == "INV-2026-001"
    assert res1[0]["total"] == 1150.0

    text1 = client.get(f"/api/documents/{doc1_id}/text", headers=HEADERS).json()
    assert len(text1) == 1

    # Manual correction on inv_math_error_03.pdf (fix total 1250 -> 1150)
    err_id = doc_ids["inv_math_error_03.pdf"]
    val_errs = client.get(f"/api/documents/{err_id}/validation", headers=HEADERS).json()
    assert any(e["error_code"] == "TOTAL_MISMATCH" for e in val_errs)

    corr_resp = client.patch(
        f"/api/documents/{err_id}/corrections",
        json={"total": 1150.0, "reason": "Verified against bank receipt"},
        headers=HEADERS,
    )
    assert corr_resp.status_code == 200
    assert corr_resp.json()["validation_status"] == "VALID"

    # Search endpoint
    search_resp = client.get("/api/search?q=ABC%20Limited&min_amount=1000", headers=HEADERS)
    assert search_resp.status_code == 200
    assert search_resp.json()["total"] >= 1

    # Cross-document verification: PDF-to-PDF conflict & PDF-to-Excel
    comp_resp = client.post(
        "/api/compare",
        json={
            "source_document_id": doc1_id,
            "reference_document_ids": [
                doc_ids["inv_pdf_compare_conflict_14.pdf"],
                doc_ids["ledger_multisheet_12.xlsx"],
            ],
        },
        headers=HEADERS,
    )
    assert comp_resp.status_code == 200
    comps = comp_resp.json()["comparisons"]
    assert len(comps) == 2
    assert comps[0]["verification_status"] == "DISCREPANCY_FOUND"
    assert comps[1]["verification_status"] == "VERIFIED"

    # Reprocess document
    reproc = client.post(f"/api/documents/{doc1_id}/reprocess", headers=HEADERS)
    assert reproc.status_code == 200
    _wait_for_completion(client, doc1_id)

    # Analytics endpoint
    analytics = client.get("/api/analytics", headers=HEADERS)
    assert analytics.status_code == 200
    assert analytics.json()["total_documents"] >= 5


def test_load_demo_samples_endpoint(client: TestClient):
    r = client.post("/api/documents/load-samples", headers=HEADERS)
    assert r.status_code == 201
    data = r.json()
    assert data["uploaded_count"] + data["duplicate_count"] >= 8
    for item in data["items"]:
        if item["document_id"]:
            _wait_for_completion(client, item["document_id"])
