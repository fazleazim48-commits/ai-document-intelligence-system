from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class EvidenceItem(BaseModel):
    page: Optional[int] = None
    snippet: str = ""


class LineItemSchema(BaseModel):
    description: str = ""
    quantity: Optional[float] = None
    unit_price: Optional[float] = None
    amount: Optional[float] = None
    page_number: Optional[int] = None


class ExtractedInvoicePayload(BaseModel):
    """Strict Pydantic schema for AI/rule-based invoice extraction output."""
    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = None
    supplier_name: Optional[str] = None
    customer_name: Optional[str] = None
    subtotal: Optional[float] = None
    tax: Optional[float] = None
    total: Optional[float] = None
    currency: Optional[str] = None
    line_items: List[LineItemSchema] = Field(default_factory=list)
    field_confidences: Dict[str, float] = Field(default_factory=dict)
    evidence: Dict[str, Optional[EvidenceItem]] = Field(default_factory=dict)
    uncertain_fields: List[str] = Field(default_factory=list)


class LineItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    line_index: int
    description: str
    quantity: Optional[float] = None
    unit_price: Optional[float] = None
    amount: Optional[float] = None
    page_number: Optional[int] = None


class InvoiceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    document_id: str
    record_index: int
    sheet_name: Optional[str] = None
    row_reference: Optional[str] = None
    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = None
    supplier_name: Optional[str] = None
    customer_name: Optional[str] = None
    subtotal: Optional[float] = None
    tax: Optional[float] = None
    total: Optional[float] = None
    currency: Optional[str] = None
    extraction_provider: str
    extraction_model: Optional[str] = None
    field_confidences: Optional[Dict[str, float]] = None
    evidence: Optional[Dict[str, Any]] = None
    uncertain_fields: Optional[List[str]] = None
    is_manually_corrected: bool
    line_items: List[LineItemResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class ValidationErrorResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    document_id: str
    invoice_id: Optional[str] = None
    error_code: str
    field_name: str
    expected_value: Optional[str] = None
    actual_value: Optional[str] = None
    description: str
    severity: str
    is_resolved: bool
    created_at: datetime


class ExtractedTextResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    page_number: int
    sheet_name: Optional[str] = None
    extraction_source: str
    ocr_confidence: Optional[float] = None
    raw_text: str
    structured_rows: Optional[Dict[str, Any]] = None
    created_at: datetime


class ProcessingHistoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    document_id: str
    job_id: Optional[str] = None
    stage: str
    status: str
    message: str
    details: Optional[Dict[str, Any]] = None
    created_at: datetime


class ManualCorrectionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    document_id: str
    invoice_id: Optional[str] = None
    field_name: str
    previous_value: Optional[str] = None
    new_value: Optional[str] = None
    corrected_by: str
    reason: Optional[str] = None
    created_at: datetime


class DocumentSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    original_filename: str
    file_extension: str
    mime_type: str
    file_size_bytes: int
    page_count: int
    processing_status: str
    validation_status: str
    error_message: Optional[str] = None
    processing_time_ms: Optional[float] = None
    ocr_used: bool
    extraction_method: Optional[str] = None
    invoice_number: Optional[str] = None
    supplier_name: Optional[str] = None
    total_amount: Optional[float] = None
    currency: Optional[str] = None
    invoice_count: int = 0
    error_count: int = 0
    created_at: datetime
    updated_at: datetime


class DocumentDetailResponse(DocumentSummaryResponse):
    file_hash: str
    invoices: List[InvoiceResponse] = Field(default_factory=list)
    validation_errors: List[ValidationErrorResponse] = Field(default_factory=list)
    processing_history: List[ProcessingHistoryResponse] = Field(default_factory=list)
    manual_corrections: List[ManualCorrectionResponse] = Field(default_factory=list)


class DocumentListResponse(BaseModel):
    items: List[DocumentSummaryResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class UploadItemResult(BaseModel):
    filename: str
    document_id: Optional[str] = None
    status: str
    duplicate_of: Optional[str] = None
    message: str


class UploadResponse(BaseModel):
    uploaded_count: int
    duplicate_count: int
    rejected_count: int
    items: List[UploadItemResult]


class DocumentStatusResponse(BaseModel):
    document_id: str
    original_filename: str
    processing_status: str
    validation_status: str
    ocr_used: bool
    page_count: int
    error_message: Optional[str] = None
    latest_job: Optional[Dict[str, Any]] = None
    updated_at: datetime


class LineItemPatch(BaseModel):
    description: str = ""
    quantity: Optional[float] = None
    unit_price: Optional[float] = None
    amount: Optional[float] = None
    page_number: Optional[int] = None


class CorrectionRequest(BaseModel):
    invoice_id: Optional[str] = None
    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = None
    supplier_name: Optional[str] = None
    customer_name: Optional[str] = None
    subtotal: Optional[float] = None
    tax: Optional[float] = None
    total: Optional[float] = None
    currency: Optional[str] = None
    line_items: Optional[List[LineItemPatch]] = None
    corrected_by: str = "reviewer"
    reason: Optional[str] = None


class CompareRequest(BaseModel):
    source_document_id: str
    reference_document_ids: List[str] = Field(min_length=1)


class FieldConflict(BaseModel):
    field_name: str
    source_value: Any = None
    reference_value: Any = None
    severity: str
    description: str


class ComparisonRecordMatch(BaseModel):
    source_invoice_id: Optional[str] = None
    reference_invoice_id: Optional[str] = None
    invoice_number: Optional[str] = None
    supplier_name: Optional[str] = None
    match_confidence: float
    matched_fields: List[str] = Field(default_factory=list)
    matching_values: Dict[str, Any] = Field(default_factory=dict)
    conflicting_values: List[FieldConflict] = Field(default_factory=list)
    status: str  # MATCHED | CONFLICT | UNMATCHED


class DocumentComparisonResult(BaseModel):
    id: str
    source_document_id: str
    source_filename: str
    reference_document_id: str
    reference_filename: str
    comparison_type: str
    verification_status: str  # VERIFIED | DISCREPANCY_FOUND | INSUFFICIENT_EVIDENCE
    match_score: float
    matched_records: List[ComparisonRecordMatch] = Field(default_factory=list)
    conflicts: List[FieldConflict] = Field(default_factory=list)
    summary: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class CompareResponse(BaseModel):
    comparisons: List[DocumentComparisonResult]


class SearchResultItem(BaseModel):
    invoice_id: str
    document_id: str
    original_filename: str
    file_extension: str
    processing_status: str
    validation_status: str
    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = None
    supplier_name: Optional[str] = None
    customer_name: Optional[str] = None
    subtotal: Optional[float] = None
    tax: Optional[float] = None
    total: Optional[float] = None
    currency: Optional[str] = None
    relevance_score: float = 1.0
    search_mode: str = "keyword"


class SearchResponse(BaseModel):
    query: Optional[str] = None
    search_mode: str  # keyword | semantic_hybrid
    semantic_configured: bool
    parsed_filters: Dict[str, Any] = Field(default_factory=dict)
    total: int
    items: List[SearchResultItem]


class AnalyticsResponse(BaseModel):
    total_documents: int
    completed_documents: int
    processing_documents: int
    needs_review_documents: int
    failed_documents: int
    total_invoices: int
    total_invoice_amount: float
    currency_breakdown: Dict[str, float]
    validation_breakdown: Dict[str, int]
    status_breakdown: Dict[str, int]
    file_type_breakdown: Dict[str, int]
    recent_activity: List[Dict[str, Any]]
    system_capabilities: Dict[str, Any]
