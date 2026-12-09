import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from sqlalchemy.orm import Session

from app.database.session import SessionLocal
from app.models.models import (
    Document,
    ExtractedText,
    Invoice,
    InvoiceLineItem,
    ProcessingHistory,
    ProcessingJob,
    ProcessingStatus,
    ValidationError,
    ValidationStatus,
)
from app.services.ai_extraction.extractor import AIExtractionService
from app.services.document_processor.processor import DocumentProcessor
from app.services.validation.validator import FinancialValidator

logger = logging.getLogger("doc_intel.pipeline")


def _log_history(
    db: Session,
    document_id: str,
    stage: str,
    status: str,
    message: str,
    job_id: Optional[str] = None,
    details: Optional[dict] = None,
) -> None:
    entry = ProcessingHistory(
        document_id=document_id,
        job_id=job_id,
        stage=stage,
        status=status,
        message=message,
        details=details,
    )
    db.add(entry)
    db.commit()


def run_document_pipeline(document_id: str, job_id: Optional[str] = None) -> None:
    """
    End-to-end synchronous document processing pipeline executed by background workers:
    1. Extract text / OCR
    2. Save ExtractedTexts
    3. AI / structured extraction -> Invoices + InvoiceLineItems
    4. Financial validation -> ValidationErrors + status
    5. Update document & job status cleanly even on individual failures.
    """
    db = SessionLocal()
    start_time = time.perf_counter()
    job: Optional[ProcessingJob] = None

    try:
        doc = db.query(Document).filter(Document.id == document_id).first()
        if not doc:
            logger.error("Document %s not found in database.", document_id)
            return

        if job_id:
            job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
            if job:
                job.status = ProcessingStatus.PROCESSING.value
                job.started_at = datetime.now(timezone.utc)

        doc.processing_status = ProcessingStatus.PROCESSING.value
        doc.error_message = None
        db.commit()
        _log_history(db, doc.id, "INGESTION", "STARTED", f"Started processing '{doc.original_filename}'.", job_id)

        # Clean previous derived data on reprocess
        db.query(ValidationError).filter(ValidationError.document_id == doc.id).delete()
        db.query(Invoice).filter(Invoice.document_id == doc.id).delete()
        db.query(ExtractedText).filter(ExtractedText.document_id == doc.id).delete()
        db.commit()

        # Step 1: Document Parsing & OCR
        processor = DocumentProcessor()
        processed = processor.process_file(Path(doc.file_path), doc.file_extension)

        doc.page_count = processed.page_count
        doc.ocr_used = processed.ocr_used
        doc.extraction_method = processed.extraction_method

        full_raw_text_parts = []
        for seg in processed.segments:
            structured_rows = (
                {"headers": seg.headers, "rows": seg.rows, "row_numbers": seg.row_numbers}
                if seg.rows
                else None
            )
            db.add(
                ExtractedText(
                    document_id=doc.id,
                    page_number=seg.page_number,
                    sheet_name=seg.sheet_name,
                    extraction_source=seg.extraction_source,
                    ocr_confidence=seg.ocr_confidence,
                    raw_text=seg.raw_text,
                    structured_rows=structured_rows,
                )
            )
            if seg.raw_text:
                full_raw_text_parts.append(seg.raw_text)

        db.commit()
        _log_history(
            db,
            doc.id,
            "TEXT_EXTRACTION",
            "COMPLETED",
            f"Extracted {processed.page_count} page(s)/sheet(s) via {processed.extraction_method}.",
            job_id,
            {"page_count": processed.page_count, "ocr_used": processed.ocr_used},
        )

        # Step 2: AI / Structured Extraction
        ai_service = AIExtractionService()
        outcomes = ai_service.extract_from_processed_content(processed, doc.original_filename)

        full_raw_text = "\n\n".join(full_raw_text_parts)
        validator = FinancialValidator()

        overall_validation_statuses = []
        for idx, outcome in enumerate(outcomes):
            p = outcome.payload
            summary_for_embed = (
                f"Invoice {p.invoice_number or ''} Supplier {p.supplier_name or ''} "
                f"Customer {p.customer_name or ''} Date {p.invoice_date or ''} "
                f"Total {p.total or ''} {p.currency or ''}"
            )
            embedding = ai_service.generate_embedding(summary_for_embed)

            inv = Invoice(
                document_id=doc.id,
                record_index=idx,
                sheet_name=outcome.sheet_name,
                row_reference=outcome.row_reference,
                invoice_number=p.invoice_number,
                invoice_date=p.invoice_date,
                supplier_name=p.supplier_name,
                customer_name=p.customer_name,
                subtotal=p.subtotal,
                tax=p.tax,
                total=p.total,
                currency=p.currency,
                extraction_provider=outcome.provider,
                extraction_model=outcome.model,
                raw_ai_response=outcome.raw_response,
                field_confidences=p.field_confidences,
                evidence={k: v.model_dump() if v else None for k, v in p.evidence.items()},
                uncertain_fields=p.uncertain_fields,
                embedding_vector=embedding,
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
                        page_number=li.page_number,
                    )
                )
            db.flush()

            # Step 3: Financial Validation
            val_result = validator.validate_invoice(inv, db, raw_text=full_raw_text)
            overall_validation_statuses.append(val_result.status)
            for issue in val_result.issues:
                db.add(
                    ValidationError(
                        document_id=doc.id,
                        invoice_id=inv.id,
                        error_code=issue.error_code,
                        field_name=issue.field_name,
                        expected_value=issue.expected_value,
                        actual_value=issue.actual_value,
                        description=issue.description,
                        severity=issue.severity,
                    )
                )

        db.commit()

        # Aggregate document validation & processing status
        if ValidationStatus.FAILED.value in overall_validation_statuses:
            doc.validation_status = ValidationStatus.FAILED.value
            doc.processing_status = ProcessingStatus.NEEDS_REVIEW.value
        elif ValidationStatus.NEEDS_REVIEW.value in overall_validation_statuses:
            doc.validation_status = ValidationStatus.NEEDS_REVIEW.value
            doc.processing_status = ProcessingStatus.NEEDS_REVIEW.value
        elif ValidationStatus.WARNING.value in overall_validation_statuses:
            doc.validation_status = ValidationStatus.WARNING.value
            doc.processing_status = ProcessingStatus.COMPLETED.value
        else:
            doc.validation_status = ValidationStatus.VALID.value
            doc.processing_status = ProcessingStatus.COMPLETED.value

        elapsed_ms = round((time.perf_counter() - start_time) * 1000.0, 2)
        doc.processing_time_ms = elapsed_ms

        if job:
            job.status = doc.processing_status
            job.completed_at = datetime.now(timezone.utc)

        db.commit()
        _log_history(
            db,
            doc.id,
            "VALIDATION",
            doc.processing_status,
            f"Completed extraction ({len(outcomes)} invoice record(s)) and validation ({doc.validation_status}) in {elapsed_ms} ms.",
            job_id,
            {"validation_status": doc.validation_status, "invoice_count": len(outcomes), "elapsed_ms": elapsed_ms},
        )
    except Exception as exc:
        logger.exception("Processing failed for document %s: %s", document_id, exc)
        db.rollback()
        doc = db.query(Document).filter(Document.id == document_id).first()
        if doc:
            doc.processing_status = ProcessingStatus.FAILED.value
            doc.validation_status = ValidationStatus.FAILED.value
            doc.error_message = str(exc)[:1000]
            doc.processing_time_ms = round((time.perf_counter() - start_time) * 1000.0, 2)
        if job_id:
            job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
            if job:
                job.status = ProcessingStatus.FAILED.value
                job.error_message = str(exc)[:1000]
                job.completed_at = datetime.now(timezone.utc)
        db.commit()
        if doc:
            _log_history(db, doc.id, "PIPELINE_ERROR", "FAILED", f"Processing failed: {exc}", job_id)
    finally:
        db.close()
