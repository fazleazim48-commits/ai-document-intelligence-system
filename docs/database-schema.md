# Database Schema & Migrations

The database layer uses **SQLAlchemy 2.0** and **Alembic** migrations (`backend/alembic/versions/0001_initial_schema.py`). It runs on **SQLite** by default for zero-setup local development and is fully compatible with **PostgreSQL** (and `pgvector` for `embedding_vector`) in production by updating `DATABASE_URL`.

## Entity-Relationship Diagram

```mermaid
erDiagram
    documents ||--o{ extracted_texts : "has segments"
    documents ||--o{ invoices : "contains"
    documents ||--o{ validation_errors : "flags"
    documents ||--o{ processing_jobs : "runs"
    documents ||--o{ processing_history : "logs"
    documents ||--o{ manual_corrections : "tracks"
    invoices ||--o{ invoice_line_items : "details"
    invoices ||--o{ validation_errors : "triggers"
    invoices ||--o{ manual_corrections : "audits"
    documents ||--o{ document_comparisons : "source / reference"

    documents {
        string id PK
        string original_filename
        string stored_filename
        string file_path
        string file_extension
        string mime_type
        int file_size_bytes
        string file_hash
        int page_count
        string processing_status
        string validation_status
        text error_message
        float processing_time_ms
        bool ocr_used
        string extraction_method
        datetime created_at
        datetime updated_at
    }

    extracted_texts {
        string id PK
        string document_id FK
        int page_number
        string sheet_name
        string extraction_source
        float ocr_confidence
        text raw_text
        json structured_rows
        datetime created_at
    }

    invoices {
        string id PK
        string document_id FK
        int record_index
        string sheet_name
        string row_reference
        string invoice_number
        string invoice_date
        string supplier_name
        string customer_name
        float subtotal
        float tax
        float total
        string currency
        string extraction_provider
        string extraction_model
        json raw_ai_response
        json field_confidences
        json evidence
        json uncertain_fields
        json embedding_vector
        bool is_manually_corrected
        datetime created_at
        datetime updated_at
    }

    invoice_line_items {
        string id PK
        string invoice_id FK
        int line_index
        text description
        float quantity
        float unit_price
        float amount
        int page_number
    }

    validation_errors {
        string id PK
        string document_id FK
        string invoice_id FK
        string error_code
        string field_name
        string expected_value
        string actual_value
        text description
        string severity
        bool is_resolved
        datetime created_at
    }

    processing_jobs {
        string id PK
        string document_id FK
        string task_id
        string queue_backend
        string status
        int retry_count
        int max_retries
        text error_message
        datetime started_at
        datetime completed_at
        datetime created_at
    }

    processing_history {
        string id PK
        string document_id FK
        string job_id
        string stage
        string status
        text message
        json details
        datetime created_at
    }

    manual_corrections {
        string id PK
        string document_id FK
        string invoice_id FK
        string field_name
        text previous_value
        text new_value
        string corrected_by
        text reason
        datetime created_at
    }

    document_comparisons {
        string id PK
        string source_document_id FK
        string reference_document_id FK
        string comparison_type
        string verification_status
        float match_score
        json matched_records
        json conflicts
        json summary
        datetime created_at
    }
```

## Running Migrations

```powershell
cd backend
.\.venv\Scripts\alembic.exe upgrade head
```

To migrate to PostgreSQL + `pgvector` in production, set `DATABASE_URL=postgresql+psycopg2://user:pass@host:5432/doc_intel` in `.env` and run `alembic upgrade head`.
