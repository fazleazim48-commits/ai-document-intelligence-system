export interface LineItem {
  id?: string;
  line_index?: number;
  description: string;
  quantity: number | null;
  unit_price: number | null;
  amount: number | null;
  page_number?: number | null;
}

export interface InvoiceRecord {
  id: string;
  document_id: string;
  record_index: number;
  sheet_name: string | null;
  row_reference: string | null;
  invoice_number: string | null;
  invoice_date: string | null;
  supplier_name: string | null;
  customer_name: string | null;
  subtotal: number | null;
  tax: number | null;
  total: number | null;
  currency: string | null;
  extraction_provider: string;
  extraction_model: string | null;
  field_confidences: Record<string, number> | null;
  evidence: Record<string, { page: number | null; snippet: string } | null> | null;
  uncertain_fields: string[] | null;
  is_manually_corrected: boolean;
  line_items: LineItem[];
  created_at: string;
  updated_at: string;
}

export interface ValidationIssue {
  id: string;
  document_id: string;
  original_filename?: string;
  validation_status?: string;
  invoice_id: string | null;
  invoice_number?: string | null;
  supplier_name?: string | null;
  error_code: string;
  field_name: string;
  expected_value: string | null;
  actual_value: string | null;
  description: string;
  severity: 'INFO' | 'WARNING' | 'ERROR' | 'CRITICAL' | string;
  is_resolved: boolean;
  created_at: string;
}

export interface ProcessingHistoryItem {
  id: string;
  document_id: string;
  original_filename?: string;
  job_id: string | null;
  stage: string;
  status: string;
  message: string;
  details: Record<string, unknown> | null;
  created_at: string;
}

export interface ManualCorrectionItem {
  id: string;
  document_id: string;
  invoice_id: string | null;
  field_name: string;
  previous_value: string | null;
  new_value: string | null;
  corrected_by: string;
  reason: string | null;
  created_at: string;
}

export interface DocumentSummary {
  id: string;
  original_filename: string;
  file_extension: string;
  mime_type: string;
  file_size_bytes: number;
  page_count: number;
  processing_status: string;
  validation_status: string;
  error_message: string | null;
  processing_time_ms: number | null;
  ocr_used: boolean;
  extraction_method: string | null;
  invoice_number: string | null;
  supplier_name: string | null;
  total_amount: number | null;
  currency: string | null;
  invoice_count: number;
  error_count: number;
  created_at: string;
  updated_at: string;
}

export interface DocumentDetail extends DocumentSummary {
  file_hash: string;
  invoices: InvoiceRecord[];
  validation_errors: ValidationIssue[];
  processing_history: ProcessingHistoryItem[];
  manual_corrections: ManualCorrectionItem[];
}

export interface ExtractedTextSegment {
  id: string;
  page_number: number;
  sheet_name: string | null;
  extraction_source: string;
  ocr_confidence: number | null;
  raw_text: string;
  structured_rows: Record<string, unknown> | null;
  created_at: string;
}

export interface DocumentListResponse {
  items: DocumentSummary[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface UploadResponse {
  uploaded_count: number;
  duplicate_count: number;
  rejected_count: number;
  items: Array<{
    filename: string;
    document_id: string | null;
    status: string;
    duplicate_of: string | null;
    message: string;
  }>;
}

export interface FieldConflict {
  field_name: string;
  source_value: unknown;
  reference_value: unknown;
  severity: string;
  description: string;
}

export interface ComparisonRecordMatch {
  source_invoice_id: string | null;
  reference_invoice_id: string | null;
  invoice_number: string | null;
  supplier_name: string | null;
  match_confidence: number;
  matched_fields: string[];
  matching_values: Record<string, unknown>;
  conflicting_values: FieldConflict[];
  status: string;
}

export interface DocumentComparisonResult {
  id: string;
  source_document_id: string;
  source_filename: string;
  reference_document_id: string;
  reference_filename: string;
  comparison_type: string;
  verification_status: 'VERIFIED' | 'DISCREPANCY_FOUND' | 'INSUFFICIENT_EVIDENCE' | string;
  match_score: number;
  matched_records: ComparisonRecordMatch[];
  conflicts: FieldConflict[];
  summary: Record<string, unknown>;
  created_at: string;
}

export interface SearchResultItem {
  invoice_id: string;
  document_id: string;
  original_filename: string;
  file_extension: string;
  processing_status: string;
  validation_status: string;
  invoice_number: string | null;
  invoice_date: string | null;
  supplier_name: string | null;
  customer_name: string | null;
  subtotal: number | null;
  tax: number | null;
  total: number | null;
  currency: string | null;
  relevance_score: number;
  search_mode: string;
}

export interface SearchResponse {
  query: string | null;
  search_mode: string;
  semantic_configured: boolean;
  parsed_filters: Record<string, unknown>;
  total: number;
  items: SearchResultItem[];
}

export interface AnalyticsResponse {
  total_documents: number;
  completed_documents: number;
  processing_documents: number;
  needs_review_documents: number;
  failed_documents: number;
  total_invoices: number;
  total_invoice_amount: number;
  currency_breakdown: Record<string, number>;
  validation_breakdown: Record<string, number>;
  status_breakdown: Record<string, number>;
  file_type_breakdown: Record<string, number>;
  recent_activity: Array<{
    id: string;
    document_id: string;
    filename: string;
    stage: string;
    status: string;
    message: string;
    created_at: string;
  }>;
  system_capabilities: {
    llm_configured: boolean;
    ai_provider: string;
    ai_model: string;
    ocr_available: boolean;
    queue_backend: string;
    semantic_search_configured: boolean;
    auth_required: boolean;
  };
}
