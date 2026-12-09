import math
import mimetypes
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.core.config import BASE_DIR, ROOT_DIR, get_settings
from app.core.security import (
    compute_sha256,
    resolve_safe_storage_path,
    sanitize_filename,
    validate_upload_metadata,
    verify_api_key,
)
from app.database.session import get_db
from app.models.models import (
    Document,
    DocumentComparison,
    ExtractedText,
    Invoice,
    InvoiceLineItem,
    ManualCorrection,
    ProcessingHistory,
    ProcessingJob,
    ProcessingStatus,
    ValidationError,
    ValidationStatus,
)
from app.schemas.schemas import (
    AnalyticsResponse,
    CompareRequest,
    CompareResponse,
    CorrectionRequest,
    DocumentComparisonResult,
    DocumentDetailResponse,
    DocumentListResponse,
    DocumentStatusResponse,
    DocumentSummaryResponse,
    ExtractedTextResponse,
    InvoiceResponse,
    ProcessingHistoryResponse,
    SearchResponse,
    UploadItemResult,
    UploadResponse,
    ValidationErrorResponse,
)
from app.services.ai_extraction.extractor import AIExtractionService
from app.services.comparison.comparator import CrossDocumentComparator
from app.services.ocr.ocr_service import OCRService
from app.services.search.search_service import SearchService
from app.services.validation.validator import FinancialValidator
from app.workers.tasks import enqueue_document_processing

router = APIRouter()


def _build_document_summary(doc: Document) -> DocumentSummaryResponse:
    invoices = doc.invoices or []
    first_inv = invoices[0] if invoices else None
    total_amt = sum((inv.total or 0.0) for inv in invoices) if invoices else None
    return DocumentSummaryResponse(
        id=doc.id,
        original_filename=doc.original_filename,
        file_extension=doc.file_extension,
        mime_type=doc.mime_type,
        file_size_bytes=doc.file_size_bytes,
        page_count=doc.page_count,
        processing_status=doc.processing_status,
        validation_status=doc.validation_status,
        error_message=doc.error_message,
        processing_time_ms=doc.processing_time_ms,
        ocr_used=doc.ocr_used,
        extraction_method=doc.extraction_method,
        invoice_number=first_inv.invoice_number if first_inv else None,
        supplier_name=first_inv.supplier_name if first_inv else None,
        total_amount=round(total_amt, 2) if total_amt is not None else None,
        currency=first_inv.currency if first_inv else None,
        invoice_count=len(invoices),
        error_count=len([e for e in (doc.validation_errors or []) if not e.is_resolved]),
        created_at=doc.created_at,
        updated_at=doc.updated_at,
    )


@router.get("/health", tags=["System"])
def health_check(db: Session = Depends(get_db)):
    settings = get_settings()
    db_ok = True
    try:
        db.execute(func.now())
    except Exception:
        try:
            db.query(Document).limit(1).all()
        except Exception:
            db_ok = False

    ocr_available = OCRService().is_available()
    ai_service = AIExtractionService()
    return {
        "status": "healthy" if db_ok else "degraded",
        "database": "connected" if db_ok else "error",
        "ocr_tesseract_available": ocr_available,
        "ai_provider": settings.AI_PROVIDER if ai_service.is_llm_configured else "rule_based_fallback",
        "llm_configured": ai_service.is_llm_configured,
        "semantic_search_configured": ai_service.is_llm_configured,
        "queue_backend": "celery_redis" if settings.USE_CELERY else "local_async_pool",
    }


@router.post(
    "/documents/upload",
    response_model=UploadResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(verify_api_key)],
    tags=["Documents"],
)
async def upload_documents(
    files: List[UploadFile] = File(...),
    allow_duplicates: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    settings = get_settings()
    results: List[UploadItemResult] = []
    uploaded_count = 0
    duplicate_count = 0
    rejected_count = 0

    for file in files:
        raw_filename = file.filename or "unnamed"
        try:
            content = await file.read()
            ext = validate_upload_metadata(
                raw_filename, file.content_type, len(content), content[:16]
            )
            file_hash = compute_sha256(content)

            if not allow_duplicates:
                existing = db.query(Document).filter(Document.file_hash == file_hash).first()
                if existing:
                    duplicate_count += 1
                    results.append(
                        UploadItemResult(
                            filename=raw_filename,
                            document_id=existing.id,
                            status="DUPLICATE_SKIPPED",
                            duplicate_of=existing.id,
                            message=f"File '{raw_filename}' matches already uploaded document '{existing.original_filename}'.",
                        )
                    )
                    continue

            safe_name = sanitize_filename(raw_filename)
            guessed_mime, _ = mimetypes.guess_type(raw_filename)
            mime_type = (file.content_type or guessed_mime or "application/octet-stream").split(";")[0].strip()

            doc = Document(
                original_filename=raw_filename,
                stored_filename=safe_name,
                file_path="pending",
                file_extension=ext,
                mime_type=mime_type,
                file_size_bytes=len(content),
                file_hash=file_hash,
                processing_status=ProcessingStatus.UPLOADED.value,
                validation_status=ValidationStatus.PENDING.value,
            )
            db.add(doc)
            db.flush()

            target_path = resolve_safe_storage_path(settings.storage_path, doc.id, safe_name)
            target_path.write_bytes(content)
            doc.stored_filename = target_path.name
            doc.file_path = str(target_path)
            db.commit()
            db.refresh(doc)

            db.add(
                ProcessingHistory(
                    document_id=doc.id,
                    stage="UPLOAD",
                    status="UPLOADED",
                    message=f"Uploaded '{raw_filename}' ({len(content)} bytes).",
                )
            )
            db.commit()

            enqueue_document_processing(doc.id, db)
            uploaded_count += 1
            results.append(
                UploadItemResult(
                    filename=raw_filename,
                    document_id=doc.id,
                    status="QUEUED",
                    message="Uploaded and queued for processing.",
                )
            )
        except HTTPException as exc:
            rejected_count += 1
            results.append(
                UploadItemResult(
                    filename=raw_filename,
                    status="REJECTED",
                    message=str(exc.detail),
                )
            )
        except Exception as exc:
            rejected_count += 1
            results.append(
                UploadItemResult(
                    filename=raw_filename,
                    status="REJECTED",
                    message=f"Upload error: {exc}",
                )
            )

    if uploaded_count == 0 and duplicate_count == 0 and rejected_count > 0:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "All uploaded files were rejected.",
                "items": [r.model_dump() for r in results],
            },
        )

    return UploadResponse(
        uploaded_count=uploaded_count,
        duplicate_count=duplicate_count,
        rejected_count=rejected_count,
        items=results,
    )


@router.post(
    "/documents/load-samples",
    response_model=UploadResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(verify_api_key)],
    tags=["Documents"],
)
def load_demo_samples(db: Session = Depends(get_db)):
    """Ingest curated real demo documents (PDF, scanned OCR PDF, PNG, XLSX, CSV, conflict & corrupted PDF)."""
    settings = get_settings()
    demo_dir = BASE_DIR / "demo_samples"
    if not demo_dir.is_dir():
        demo_dir = ROOT_DIR / "sample_data"
    if not demo_dir.is_dir():
        raise HTTPException(status_code=404, detail="Demo sample directory not found.")

    sample_names = [
        "inv_digital_valid_01.pdf",
        "inv_scanned_pdf_07.pdf",
        "inv_image_png_09.png",
        "ledger_multisheet_12.xlsx",
        "ledger_invoices_13.csv",
        "inv_math_error_03.pdf",
        "inv_pdf_compare_conflict_14.pdf",
        "corrupted_invalid_15.pdf",
    ]

    results: List[UploadItemResult] = []
    uploaded_count = 0
    duplicate_count = 0
    rejected_count = 0

    for fname in sample_names:
        fpath = demo_dir / fname
        if not fpath.is_file():
            continue
        try:
            content = fpath.read_bytes()
            guessed_mime, _ = mimetypes.guess_type(fname)
            mime_type = guessed_mime or "application/octet-stream"
            ext = validate_upload_metadata(fname, mime_type, len(content), content[:16])
            file_hash = compute_sha256(content)

            existing = db.query(Document).filter(Document.file_hash == file_hash).first()
            if existing:
                duplicate_count += 1
                results.append(
                    UploadItemResult(
                        filename=fname,
                        document_id=existing.id,
                        status="DUPLICATE_SKIPPED",
                        duplicate_of=existing.id,
                        message=f"Already loaded as '{existing.original_filename}'.",
                    )
                )
                continue

            safe_name = sanitize_filename(fname)
            doc = Document(
                original_filename=fname,
                stored_filename=safe_name,
                file_path="pending",
                file_extension=ext,
                mime_type=mime_type,
                file_size_bytes=len(content),
                file_hash=file_hash,
                processing_status=ProcessingStatus.UPLOADED.value,
                validation_status=ValidationStatus.PENDING.value,
            )
            db.add(doc)
            db.flush()

            target_path = resolve_safe_storage_path(settings.storage_path, doc.id, safe_name)
            target_path.write_bytes(content)
            doc.stored_filename = target_path.name
            doc.file_path = str(target_path)
            db.commit()
            db.refresh(doc)

            db.add(
                ProcessingHistory(
                    document_id=doc.id,
                    stage="UPLOAD",
                    status="UPLOADED",
                    message=f"Loaded demo sample '{fname}' ({len(content)} bytes).",
                )
            )
            db.commit()

            enqueue_document_processing(doc.id, db)
            uploaded_count += 1
            results.append(
                UploadItemResult(
                    filename=fname,
                    document_id=doc.id,
                    status="QUEUED",
                    message="Demo sample loaded and queued for processing.",
                )
            )
        except Exception as exc:
            rejected_count += 1
            results.append(
                UploadItemResult(
                    filename=fname,
                    status="REJECTED",
                    message=str(exc),
                )
            )

    return UploadResponse(
        uploaded_count=uploaded_count,
        duplicate_count=duplicate_count,
        rejected_count=rejected_count,
        items=results,
    )


@router.get(
    "/documents",
    response_model=DocumentListResponse,
    dependencies=[Depends(verify_api_key)],
    tags=["Documents"],
)
def list_documents(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    processing_status: Optional[str] = Query(default=None),
    validation_status: Optional[str] = Query(default=None),
    file_type: Optional[str] = Query(default=None),
    q: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    query = db.query(Document).options(
        joinedload(Document.invoices),
        joinedload(Document.validation_errors),
    )

    if processing_status:
        query = query.filter(Document.processing_status == processing_status)
    if validation_status:
        query = query.filter(Document.validation_status == validation_status)
    if file_type:
        ft = file_type.lower() if file_type.startswith(".") else f".{file_type.lower()}"
        query = query.filter(Document.file_extension == ft)
    if q and q.strip():
        lq = q.strip().lower()
        matching_doc_ids = (
            db.query(Invoice.document_id)
            .filter(
                (func.lower(Invoice.invoice_number).contains(lq))
                | (func.lower(Invoice.supplier_name).contains(lq))
                | (func.lower(Invoice.customer_name).contains(lq))
            )
        )
        query = query.filter(
            (func.lower(Document.original_filename).contains(lq))
            | (Document.id.in_(matching_doc_ids))
        )

    total = query.count()
    total_pages = max(1, math.ceil(total / page_size))
    docs = (
        query.order_by(Document.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    return DocumentListResponse(
        items=[_build_document_summary(d) for d in docs],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get(
    "/documents/{document_id}",
    response_model=DocumentDetailResponse,
    dependencies=[Depends(verify_api_key)],
    tags=["Documents"],
)
def get_document(document_id: str, db: Session = Depends(get_db)):
    doc = (
        db.query(Document)
        .options(
            joinedload(Document.invoices).joinedload(Invoice.line_items),
            joinedload(Document.validation_errors),
            joinedload(Document.processing_history),
            joinedload(Document.manual_corrections),
        )
        .filter(Document.id == document_id)
        .first()
    )
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")

    summary = _build_document_summary(doc)
    return DocumentDetailResponse(
        **summary.model_dump(),
        file_hash=doc.file_hash,
        invoices=[InvoiceResponse.model_validate(inv) for inv in doc.invoices],
        validation_errors=[ValidationErrorResponse.model_validate(ve) for ve in doc.validation_errors],
        processing_history=[
            ProcessingHistoryResponse.model_validate(ph)
            for ph in sorted(doc.processing_history, key=lambda x: x.created_at, reverse=True)
        ],
        manual_corrections=doc.manual_corrections,
    )


@router.get(
    "/documents/{document_id}/status",
    response_model=DocumentStatusResponse,
    dependencies=[Depends(verify_api_key)],
    tags=["Documents"],
)
def get_document_status(document_id: str, db: Session = Depends(get_db)):
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    latest_job = (
        db.query(ProcessingJob)
        .filter(ProcessingJob.document_id == document_id)
        .order_by(ProcessingJob.created_at.desc())
        .first()
    )
    job_dict = None
    if latest_job:
        job_dict = {
            "id": latest_job.id,
            "task_id": latest_job.task_id,
            "queue_backend": latest_job.queue_backend,
            "status": latest_job.status,
            "retry_count": latest_job.retry_count,
            "error_message": latest_job.error_message,
            "started_at": latest_job.started_at,
            "completed_at": latest_job.completed_at,
        }
    return DocumentStatusResponse(
        document_id=doc.id,
        original_filename=doc.original_filename,
        processing_status=doc.processing_status,
        validation_status=doc.validation_status,
        ocr_used=doc.ocr_used,
        page_count=doc.page_count,
        error_message=doc.error_message,
        latest_job=job_dict,
        updated_at=doc.updated_at,
    )


@router.get(
    "/documents/{document_id}/results",
    response_model=List[InvoiceResponse],
    dependencies=[Depends(verify_api_key)],
    tags=["Documents"],
)
def get_document_results(document_id: str, db: Session = Depends(get_db)):
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    invoices = (
        db.query(Invoice)
        .options(joinedload(Invoice.line_items))
        .filter(Invoice.document_id == document_id)
        .order_by(Invoice.record_index.asc())
        .all()
    )
    return [InvoiceResponse.model_validate(inv) for inv in invoices]


@router.get(
    "/documents/{document_id}/text",
    response_model=List[ExtractedTextResponse],
    dependencies=[Depends(verify_api_key)],
    tags=["Documents"],
)
def get_document_text(document_id: str, db: Session = Depends(get_db)):
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    texts = (
        db.query(ExtractedText)
        .filter(ExtractedText.document_id == document_id)
        .order_by(ExtractedText.page_number.asc())
        .all()
    )
    return [ExtractedTextResponse.model_validate(t) for t in texts]


@router.get(
    "/documents/{document_id}/validation",
    response_model=List[ValidationErrorResponse],
    dependencies=[Depends(verify_api_key)],
    tags=["Documents"],
)
def get_document_validation(document_id: str, db: Session = Depends(get_db)):
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    errors = (
        db.query(ValidationError)
        .filter(ValidationError.document_id == document_id)
        .order_by(ValidationError.created_at.desc())
        .all()
    )
    return [ValidationErrorResponse.model_validate(e) for e in errors]


@router.get(
    "/documents/{document_id}/file",
    dependencies=[Depends(verify_api_key)],
    tags=["Documents"],
)
def download_or_preview_document_file(document_id: str, db: Session = Depends(get_db)):
    settings = get_settings()
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")

    storage_root = settings.storage_path.resolve()
    file_path = Path(doc.file_path).resolve()
    if not str(file_path).startswith(str(storage_root)) or not file_path.is_file():
        raise HTTPException(status_code=404, detail="Stored file not found.")

    return FileResponse(
        path=str(file_path),
        media_type=doc.mime_type,
        filename=doc.original_filename,
        headers={"Content-Disposition": f'inline; filename="{doc.stored_filename}"'},
    )


@router.patch(
    "/documents/{document_id}/corrections",
    response_model=DocumentDetailResponse,
    dependencies=[Depends(verify_api_key)],
    tags=["Documents"],
)
def apply_manual_corrections(
    document_id: str,
    payload: CorrectionRequest,
    db: Session = Depends(get_db),
):
    doc = (
        db.query(Document)
        .options(joinedload(Document.invoices).joinedload(Invoice.line_items))
        .filter(Document.id == document_id)
        .first()
    )
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    if not doc.invoices:
        raise HTTPException(status_code=400, detail="No extracted invoice found to correct.")

    target_invoice: Optional[Invoice] = None
    if payload.invoice_id:
        target_invoice = next((i for i in doc.invoices if i.id == payload.invoice_id), None)
    else:
        target_invoice = doc.invoices[0]

    if not target_invoice:
        raise HTTPException(status_code=404, detail="Target invoice record not found.")

    scalar_fields = [
        "invoice_number",
        "invoice_date",
        "supplier_name",
        "customer_name",
        "subtotal",
        "tax",
        "total",
        "currency",
    ]
    changes_made = 0
    provided = payload.model_dump(exclude_unset=True)

    for fname in scalar_fields:
        if fname in provided:
            old_val = getattr(target_invoice, fname)
            new_val = provided[fname]
            if fname == "currency" and isinstance(new_val, str):
                new_val = new_val.upper().strip()
            if old_val != new_val:
                db.add(
                    ManualCorrection(
                        document_id=doc.id,
                        invoice_id=target_invoice.id,
                        field_name=fname,
                        previous_value=str(old_val) if old_val is not None else None,
                        new_value=str(new_val) if new_val is not None else None,
                        corrected_by=payload.corrected_by,
                        reason=payload.reason,
                    )
                )
                setattr(target_invoice, fname, new_val)
                if target_invoice.uncertain_fields and fname in target_invoice.uncertain_fields:
                    target_invoice.uncertain_fields = [
                        f for f in target_invoice.uncertain_fields if f != fname
                    ]
                changes_made += 1

    if "line_items" in provided and payload.line_items is not None:
        db.add(
            ManualCorrection(
                document_id=doc.id,
                invoice_id=target_invoice.id,
                field_name="line_items",
                previous_value=f"{len(target_invoice.line_items)} item(s)",
                new_value=f"{len(payload.line_items)} item(s)",
                corrected_by=payload.corrected_by,
                reason=payload.reason,
            )
        )
        db.query(InvoiceLineItem).filter(InvoiceLineItem.invoice_id == target_invoice.id).delete()
        db.flush()
        for idx, li in enumerate(payload.line_items):
            db.add(
                InvoiceLineItem(
                    invoice_id=target_invoice.id,
                    line_index=idx,
                    description=li.description,
                    quantity=li.quantity,
                    unit_price=li.unit_price,
                    amount=li.amount,
                    page_number=li.page_number,
                )
            )
        changes_made += 1

    if changes_made > 0:
        target_invoice.is_manually_corrected = True
        db.flush()
        db.refresh(target_invoice)

        # Re-run deterministic financial validation on this document
        db.query(ValidationError).filter(ValidationError.document_id == doc.id).delete()
        raw_texts = [t.raw_text for t in doc.extracted_texts]
        raw_text = "\n".join(raw_texts)
        validator = FinancialValidator()

        statuses = []
        for inv in doc.invoices:
            db.refresh(inv)
            res = validator.validate_invoice(inv, db, raw_text=raw_text)
            statuses.append(res.status)
            for issue in res.issues:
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

        if ValidationStatus.FAILED.value in statuses:
            doc.validation_status = ValidationStatus.FAILED.value
            doc.processing_status = ProcessingStatus.NEEDS_REVIEW.value
        elif ValidationStatus.NEEDS_REVIEW.value in statuses:
            doc.validation_status = ValidationStatus.NEEDS_REVIEW.value
            doc.processing_status = ProcessingStatus.NEEDS_REVIEW.value
        elif ValidationStatus.WARNING.value in statuses:
            doc.validation_status = ValidationStatus.WARNING.value
            doc.processing_status = ProcessingStatus.COMPLETED.value
        else:
            doc.validation_status = ValidationStatus.VALID.value
            doc.processing_status = ProcessingStatus.COMPLETED.value

        db.add(
            ProcessingHistory(
                document_id=doc.id,
                stage="MANUAL_CORRECTION",
                status=doc.validation_status,
                message=f"Applied {changes_made} manual correction(s) by '{payload.corrected_by}'. Validation status: {doc.validation_status}.",
            )
        )
        db.commit()

    return get_document(document_id, db)


@router.post(
    "/documents/{document_id}/reprocess",
    response_model=DocumentStatusResponse,
    dependencies=[Depends(verify_api_key)],
    tags=["Documents"],
)
def reprocess_document(document_id: str, db: Session = Depends(get_db)):
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")

    enqueue_document_processing(doc.id, db)
    return get_document_status(document_id, db)


@router.get(
    "/search",
    response_model=SearchResponse,
    dependencies=[Depends(verify_api_key)],
    tags=["Search"],
)
def search_documents(
    q: Optional[str] = Query(default=None),
    mode: str = Query(default="keyword", pattern="^(keyword|semantic)$"),
    processing_status: Optional[str] = Query(default=None),
    validation_status: Optional[str] = Query(default=None),
    supplier: Optional[str] = Query(default=None),
    currency: Optional[str] = Query(default=None),
    file_type: Optional[str] = Query(default=None),
    date_from: Optional[str] = Query(default=None),
    date_to: Optional[str] = Query(default=None),
    min_amount: Optional[float] = Query(default=None),
    max_amount: Optional[float] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    service = SearchService()
    items, effective_mode, semantic_configured, parsed_filters = service.search(
        db=db,
        q=q,
        mode=mode,
        processing_status=processing_status,
        validation_status=validation_status,
        supplier=supplier,
        currency=currency,
        file_type=file_type,
        date_from=date_from,
        date_to=date_to,
        min_amount=min_amount,
        max_amount=max_amount,
        limit=limit,
    )
    return SearchResponse(
        query=q,
        search_mode=effective_mode,
        semantic_configured=semantic_configured,
        parsed_filters=parsed_filters,
        total=len(items),
        items=items,
    )


@router.post(
    "/compare",
    response_model=CompareResponse,
    dependencies=[Depends(verify_api_key)],
    tags=["Cross Verification"],
)
def compare_documents(request: CompareRequest, db: Session = Depends(get_db)):
    source_doc = (
        db.query(Document)
        .options(joinedload(Document.invoices))
        .filter(Document.id == request.source_document_id)
        .first()
    )
    if not source_doc:
        raise HTTPException(status_code=404, detail="Source document not found.")

    comparator = CrossDocumentComparator()
    results: List[DocumentComparisonResult] = []

    for ref_id in request.reference_document_ids:
        if ref_id == source_doc.id:
            continue
        ref_doc = (
            db.query(Document)
            .options(joinedload(Document.invoices))
            .filter(Document.id == ref_id)
            .first()
        )
        if not ref_doc:
            raise HTTPException(status_code=404, detail=f"Reference document '{ref_id}' not found.")

        comp_data = comparator.compare_documents(source_doc, ref_doc)
        record = DocumentComparison(
            source_document_id=source_doc.id,
            reference_document_id=ref_doc.id,
            comparison_type=comp_data["comparison_type"],
            verification_status=comp_data["verification_status"],
            match_score=comp_data["match_score"],
            matched_records=comp_data["matched_records"],
            conflicts=comp_data["conflicts"],
            summary=comp_data["summary"],
        )
        db.add(record)
        db.commit()
        db.refresh(record)

        results.append(
            DocumentComparisonResult(
                id=record.id,
                source_document_id=source_doc.id,
                source_filename=source_doc.original_filename,
                reference_document_id=ref_doc.id,
                reference_filename=ref_doc.original_filename,
                comparison_type=record.comparison_type,
                verification_status=record.verification_status,
                match_score=record.match_score,
                matched_records=comp_data["matched_records"],
                conflicts=comp_data["conflicts"],
                summary=comp_data["summary"],
                created_at=record.created_at,
            )
        )

    return CompareResponse(comparisons=results)


@router.get(
    "/comparisons",
    response_model=List[DocumentComparisonResult],
    dependencies=[Depends(verify_api_key)],
    tags=["Cross Verification"],
)
def list_comparisons(limit: int = Query(default=25, ge=1, le=100), db: Session = Depends(get_db)):
    records = (
        db.query(DocumentComparison)
        .order_by(DocumentComparison.created_at.desc())
        .limit(limit)
        .all()
    )
    doc_ids = {r.source_document_id for r in records} | {r.reference_document_id for r in records}
    docs = {d.id: d.original_filename for d in db.query(Document).filter(Document.id.in_(doc_ids)).all()} if doc_ids else {}
    return [
        DocumentComparisonResult(
            id=r.id,
            source_document_id=r.source_document_id,
            source_filename=docs.get(r.source_document_id, r.source_document_id),
            reference_document_id=r.reference_document_id,
            reference_filename=docs.get(r.reference_document_id, r.reference_document_id),
            comparison_type=r.comparison_type,
            verification_status=r.verification_status,
            match_score=r.match_score,
            matched_records=r.matched_records or [],
            conflicts=r.conflicts or [],
            summary=r.summary or {},
            created_at=r.created_at,
        )
        for r in records
    ]


@router.get(
    "/validation",
    dependencies=[Depends(verify_api_key)],
    tags=["Validation"],
)
def list_validation_issues(
    severity: Optional[str] = Query(default=None),
    validation_status: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    query = (
        db.query(ValidationError, Document, Invoice)
        .join(Document, ValidationError.document_id == Document.id)
        .outerjoin(Invoice, ValidationError.invoice_id == Invoice.id)
    )
    if severity:
        query = query.filter(ValidationError.severity == severity)
    if validation_status:
        query = query.filter(Document.validation_status == validation_status)

    rows = query.order_by(ValidationError.created_at.desc()).limit(limit).all()
    return [
        {
            "id": err.id,
            "document_id": doc.id,
            "original_filename": doc.original_filename,
            "validation_status": doc.validation_status,
            "invoice_id": err.invoice_id,
            "invoice_number": inv.invoice_number if inv else None,
            "supplier_name": inv.supplier_name if inv else None,
            "error_code": err.error_code,
            "field_name": err.field_name,
            "expected_value": err.expected_value,
            "actual_value": err.actual_value,
            "description": err.description,
            "severity": err.severity,
            "is_resolved": err.is_resolved,
            "created_at": err.created_at,
        }
        for err, doc, inv in rows
    ]


@router.get(
    "/history",
    dependencies=[Depends(verify_api_key)],
    tags=["Processing History"],
)
def list_processing_history(
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(ProcessingHistory, Document)
        .join(Document, ProcessingHistory.document_id == Document.id)
        .order_by(ProcessingHistory.created_at.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": h.id,
            "document_id": h.document_id,
            "original_filename": doc.original_filename,
            "job_id": h.job_id,
            "stage": h.stage,
            "status": h.status,
            "message": h.message,
            "details": h.details,
            "created_at": h.created_at,
        }
        for h, doc in rows
    ]


@router.get(
    "/analytics",
    response_model=AnalyticsResponse,
    dependencies=[Depends(verify_api_key)],
    tags=["Analytics"],
)
def get_analytics(db: Session = Depends(get_db)):
    settings = get_settings()
    docs = db.query(Document).all()
    invoices = db.query(Invoice).all()

    status_breakdown: Dict[str, int] = {}
    validation_breakdown: Dict[str, int] = {}
    file_type_breakdown: Dict[str, int] = {}

    for d in docs:
        status_breakdown[d.processing_status] = status_breakdown.get(d.processing_status, 0) + 1
        validation_breakdown[d.validation_status] = validation_breakdown.get(d.validation_status, 0) + 1
        ext = d.file_extension.lstrip(".").upper()
        file_type_breakdown[ext] = file_type_breakdown.get(ext, 0) + 1

    currency_breakdown: Dict[str, float] = {}
    total_invoice_amount = 0.0
    for inv in invoices:
        if inv.total is not None:
            total_invoice_amount += inv.total
            ccy = (inv.currency or "UNKNOWN").upper()
            currency_breakdown[ccy] = round(currency_breakdown.get(ccy, 0.0) + inv.total, 2)

    recent_rows = (
        db.query(ProcessingHistory, Document)
        .join(Document, ProcessingHistory.document_id == Document.id)
        .order_by(ProcessingHistory.created_at.desc())
        .limit(12)
        .all()
    )
    recent_activity = [
        {
            "id": h.id,
            "document_id": h.document_id,
            "filename": doc.original_filename,
            "stage": h.stage,
            "status": h.status,
            "message": h.message,
            "created_at": h.created_at,
        }
        for h, doc in recent_rows
    ]

    ai_service = AIExtractionService()
    return AnalyticsResponse(
        total_documents=len(docs),
        completed_documents=status_breakdown.get(ProcessingStatus.COMPLETED.value, 0),
        processing_documents=(
            status_breakdown.get(ProcessingStatus.UPLOADED.value, 0)
            + status_breakdown.get(ProcessingStatus.QUEUED.value, 0)
            + status_breakdown.get(ProcessingStatus.PROCESSING.value, 0)
        ),
        needs_review_documents=status_breakdown.get(ProcessingStatus.NEEDS_REVIEW.value, 0),
        failed_documents=status_breakdown.get(ProcessingStatus.FAILED.value, 0),
        total_invoices=len(invoices),
        total_invoice_amount=round(total_invoice_amount, 2),
        currency_breakdown=currency_breakdown,
        validation_breakdown=validation_breakdown,
        status_breakdown=status_breakdown,
        file_type_breakdown=file_type_breakdown,
        recent_activity=recent_activity,
        system_capabilities={
            "llm_configured": ai_service.is_llm_configured,
            "ai_provider": settings.AI_PROVIDER if ai_service.is_llm_configured else "rule_based_fallback",
            "ai_model": settings.OPENAI_MODEL if ai_service.is_llm_configured else "rule-based-v1",
            "ocr_available": OCRService().is_available(),
            "queue_backend": "celery_redis" if settings.USE_CELERY else "local_async_pool",
            "semantic_search_configured": ai_service.is_llm_configured,
            "auth_required": settings.REQUIRE_AUTH,
        },
    )
