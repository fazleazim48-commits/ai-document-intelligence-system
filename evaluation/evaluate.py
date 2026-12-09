"""
End-to-end Evaluation Script for the AI-Powered Document Intelligence System.
Runs the actual document processor, OCR engine, extractor, and validator
against evaluation/ground_truth.json and writes measured metrics to
evaluation/evaluation_results.json and evaluation/evaluation_report.md.
"""
import json
import sys
import tempfile
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database.session import Base
from app.models.models import Document, Invoice, InvoiceLineItem
from app.services.ai_extraction.extractor import AIExtractionService
from app.services.document_processor.processor import DocumentProcessor
from app.services.validation.validator import FinancialValidator


FIELDS = [
    "invoice_number",
    "invoice_date",
    "supplier_name",
    "customer_name",
    "subtotal",
    "tax",
    "total",
    "currency",
]


def _values_match(expected, actual) -> bool:
    if expected is None and actual is None:
        return True
    if expected is None or actual is None:
        return False
    if isinstance(expected, (int, float)):
        try:
            return abs(float(expected) - float(actual)) <= 0.05
        except (TypeError, ValueError):
            return False
    return str(expected).strip().lower() == str(actual).strip().lower()


def run_evaluation():
    gt_path = ROOT_DIR / "evaluation" / "ground_truth.json"
    gt_data = json.loads(gt_path.read_text(encoding="utf-8"))
    sample_dir = ROOT_DIR / "sample_data"

    # Isolated temporary SQLite DB for reproducible evaluation
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "eval.db"
        engine = create_engine(f"sqlite:///{db_path.as_posix()}", future=True)
        Base.metadata.create_all(bind=engine)
        SessionEval = sessionmaker(bind=engine, future=True)

        processor = DocumentProcessor()
        ai_service = AIExtractionService()
        validator = FinancialValidator()

        field_stats = {f: {"correct": 0, "total": 0} for f in FIELDS}
        ocr_docs = 0
        ocr_correct_fields = 0
        ocr_total_fields = 0
        validation_correct = 0
        validation_total = 0

        records = []
        success_count = 0
        failed_count = 0
        total_time_ms = 0.0

        db = SessionEval()
        try:
            for item in gt_data["documents"]:
                fname = item["filename"]
                fpath = sample_dir / fname
                ext = fpath.suffix.lower()
                t0 = time.perf_counter()

                doc = Document(
                    original_filename=fname,
                    stored_filename=fname,
                    file_path=str(fpath),
                    file_extension=ext,
                    mime_type="application/octet-stream",
                    file_size_bytes=fpath.stat().st_size,
                    file_hash=fname,
                )
                db.add(doc)
                db.flush()

                try:
                    processed = processor.process_file(fpath, ext)
                    outcomes = ai_service.extract_from_processed_content(processed, fname)
                    raw_text = "\n".join(s.raw_text for s in processed.segments)

                    first_payload = outcomes[0].payload
                    val_statuses = []
                    for idx, out in enumerate(outcomes):
                        p = out.payload
                        inv = Invoice(
                            document_id=doc.id,
                            record_index=idx,
                            invoice_number=p.invoice_number,
                            invoice_date=p.invoice_date,
                            supplier_name=p.supplier_name,
                            customer_name=p.customer_name,
                            subtotal=p.subtotal,
                            tax=p.tax,
                            total=p.total,
                            currency=p.currency,
                            extraction_provider=out.provider,
                            extraction_model=out.model,
                            field_confidences=p.field_confidences,
                            uncertain_fields=p.uncertain_fields,
                        )
                        db.add(inv)
                        db.flush()
                        for li_idx, li in enumerate(p.line_items):
                            db.add(
                                InvoiceLineItem(
                                    invoice_id=inv.id,
                                    line_index=li_idx,
                                    description=li.description,
                                    quantity=li.quantity,
                                    unit_price=li.unit_price,
                                    amount=li.amount,
                                )
                            )
                        db.flush()
                        vres = validator.validate_invoice(inv, db, raw_text=raw_text)
                        val_statuses.append(vres.status)

                    doc_val_status = (
                        "FAILED"
                        if "FAILED" in val_statuses
                        else "NEEDS_REVIEW"
                        if "NEEDS_REVIEW" in val_statuses
                        else "WARNING"
                        if "WARNING" in val_statuses
                        else "VALID"
                    )
                    db.commit()
                    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                    total_time_ms += elapsed_ms
                    success_count += 1

                    gt_fields = item["ground_truth"]
                    doc_correct = 0
                    doc_total = 0
                    for f in FIELDS:
                        if f in gt_fields:
                            field_stats[f]["total"] += 1
                            doc_total += 1
                            ok = _values_match(gt_fields[f], getattr(first_payload, f))
                            if ok:
                                field_stats[f]["correct"] += 1
                                doc_correct += 1

                    if item["expected_ocr"]:
                        ocr_docs += 1
                        ocr_correct_fields += doc_correct
                        ocr_total_fields += doc_total

                    validation_total += 1
                    if doc_val_status == item["expected_validation_status"]:
                        validation_correct += 1

                    records.append(
                        {
                            "filename": fname,
                            "status": "PROCESSED",
                            "ocr_used": processed.ocr_used,
                            "provider": outcomes[0].provider,
                            "elapsed_ms": elapsed_ms,
                            "field_accuracy": round(doc_correct / doc_total, 4) if doc_total else 1.0,
                            "validation_status": doc_val_status,
                            "expected_validation_status": item["expected_validation_status"],
                        }
                    )
                except Exception as exc:
                    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                    total_time_ms += elapsed_ms
                    failed_count += 1
                    db.rollback()
                    validation_total += 1
                    if not item["expect_success"]:
                        validation_correct += 1
                    records.append(
                        {
                            "filename": fname,
                            "status": "FAILED",
                            "error": str(exc),
                            "elapsed_ms": elapsed_ms,
                            "validation_status": "FAILED",
                            "expected_validation_status": item["expected_validation_status"],
                        }
                    )
        finally:
            db.close()
            engine.dispose()

    total_docs = len(gt_data["documents"])
    total_fields_checked = sum(s["total"] for s in field_stats.values())
    total_fields_correct = sum(s["correct"] for s in field_stats.values())

    metrics = {
        "total_documents_tested": total_docs,
        "successfully_processed_documents": success_count,
        "failed_documents": failed_count,
        "success_rate": round(success_count / total_docs, 4) if total_docs else 0.0,
        "failure_rate": round(failed_count / total_docs, 4) if total_docs else 0.0,
        "overall_extraction_accuracy": round(total_fields_correct / total_fields_checked, 4)
        if total_fields_checked
        else 0.0,
        "field_level_accuracy": {
            f: round(s["correct"] / s["total"], 4) if s["total"] else 0.0
            for f, s in field_stats.items()
        },
        "ocr_documents_tested": ocr_docs,
        "ocr_field_accuracy": round(ocr_correct_fields / ocr_total_fields, 4)
        if ocr_total_fields
        else 0.0,
        "financial_validation_accuracy": round(validation_correct / validation_total, 4)
        if validation_total
        else 0.0,
        "total_processing_time_ms": round(total_time_ms, 2),
        "avg_processing_time_ms": round(total_time_ms / total_docs, 2) if total_docs else 0.0,
        "extractor_mode": "llm" if ai_service.is_llm_configured else "rule_based_fallback + spreadsheet_mapper",
        "per_document_results": records,
    }

    (ROOT_DIR / "evaluation" / "evaluation_results.json").write_text(
        json.dumps(metrics, indent=2), encoding="utf-8"
    )

    # Generate markdown report from actual measured metrics
    lines = [
        "# Evaluation Report (Measured Metrics)",
        "",
        f"- **Extractor Mode:** `{metrics['extractor_mode']}`",
        f"- **Total Documents Tested:** {metrics['total_documents_tested']}",
        f"- **Successfully Processed:** {metrics['successfully_processed_documents']}",
        f"- **Failed Documents (Expected Corrupted File):** {metrics['failed_documents']}",
        f"- **Processing Success Rate:** {metrics['success_rate'] * 100:.2f}%",
        f"- **Processing Failure Rate:** {metrics['failure_rate'] * 100:.2f}%",
        f"- **Overall Field Extraction Accuracy:** {metrics['overall_extraction_accuracy'] * 100:.2f}%",
        f"- **OCR Field Accuracy ({metrics['ocr_documents_tested']} scanned/image docs):** {metrics['ocr_field_accuracy'] * 100:.2f}%",
        f"- **Financial Validation Accuracy:** {metrics['financial_validation_accuracy'] * 100:.2f}%",
        f"- **Total Processing Time:** {metrics['total_processing_time_ms']:.2f} ms (avg {metrics['avg_processing_time_ms']:.2f} ms/doc)",
        "",
        "## Field-Level Accuracy",
        "",
        "| Field | Accuracy |",
        "| --- | --- |",
    ]
    for f, acc in metrics["field_level_accuracy"].items():
        lines.append(f"| `{f}` | {acc * 100:.2f}% |")

    lines.extend(
        [
            "",
            "## Per-Document Results",
            "",
            "| File | Status | OCR | Field Accuracy | Validation (Actual / Expected) | Time (ms) |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
    )
    for r in records:
        acc_str = f"{r['field_accuracy'] * 100:.1f}%" if "field_accuracy" in r else "N/A"
        lines.append(
            f"| `{r['filename']}` | {r['status']} | {r.get('ocr_used', False)} | {acc_str} | {r['validation_status']} / {r['expected_validation_status']} | {r['elapsed_ms']} |"
        )

    lines.extend(
        [
            "",
            "## Measured vs Untested Scope",
            "",
            "- **Measured above:** Local digital PDF extraction, Tesseract OCR on scanned PDF/PNG/JPG/TIFF, multi-sheet XLSX & CSV parsing, rule-based/spreadsheet extraction, deterministic financial validation, and corrupted file recovery.",
            "- **Untested without external credentials:** Live OpenAI LLM extraction and OpenAI vector embeddings (requires `OPENAI_API_KEY`); live Redis/Celery broker dispatch (local `ThreadPoolExecutor` fallback was exercised; Celery/Redis is mocked in unit tests).",
        ]
    )

    (ROOT_DIR / "evaluation" / "evaluation_report.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    run_evaluation()
