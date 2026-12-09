# System Architecture — AI-Powered Document Intelligence System

## High-Level Architecture Diagram

```mermaid
flowchart LR
    U["User / Reviewer (React + Vite UI)"] -->|"REST + X-API-Key"| API["FastAPI REST Gateway (/api)"]
    API -->|"Validate MIME, Extension, Size, Hash"| SEC["Security & Safe Storage"]
    SEC -->|"Persist File"| FS["Local / Object File Storage"]
    API -->|"Create Document + Job"| DB[("SQLite / PostgreSQL + pgvector-ready")]
    API -->|"Enqueue Task"| Q{"Background Queue"}
    Q -->|"USE_CELERY=true"| CEL["Celery Worker + Redis"]
    Q -->|"Local Dev Fallback"| TP["Async ThreadPool Worker"]

    subgraph Pipeline["Document Processing & Intelligence Pipeline"]
        DISP["DocumentProcessor Dispatcher"]
        PDF["PDFProcessor (PyMuPDF + pdfplumber, Batched Streaming)"]
        OCR["OCRService (OpenCV Preprocess + Deskew + Tesseract OCR)"]
        XLS["SpreadsheetProcessor (openpyxl + pandas + calamine)"]
        AI["AIExtractionService (OpenAI Structured JSON / Rule-Based Fallback)"]
        VAL["FinancialValidator (10 Deterministic Rules)"]
    end

    CEL --> DISP
    TP --> DISP
    DISP --> PDF
    DISP --> OCR
    DISP --> XLS
    PDF -->|"Scanned Page Fallback"| OCR
    PDF --> AI
    OCR --> AI
    XLS --> AI
    AI --> VAL
    VAL -->|"Store Invoices, LineItems, Errors, Logs"| DB

    API -->|"Cross-Document Engine"| COMP["CrossDocumentComparator (PDF/Excel/CSV)"]
    API -->|"Keyword / Hybrid Vector Search"| SRCH["SearchService"]
```

## Key Architectural Decisions

1. **Memory-Efficient Large PDF Processing**:
   `PDFProcessor.iter_pages` processes PDFs page-by-page in configurable batches (`PDF_BATCH_SIZE=25`), releasing rendered page pixmaps immediately and calling `gc.collect()` between batches so 1000+ page PDFs run within bounded RAM.
2. **Digital-First, Automatic Per-Page OCR**:
   Each PDF page is checked for usable digital text first via `PyMuPDF` and `pdfplumber`. Only scanned or image-only pages are rasterized at 220 DPI and sent through OpenCV preprocessing (upscaling, grayscale, NLM denoising, deskewing, Otsu/adaptive thresholding) and Tesseract OCR.
3. **Configurable AI Provider & Honest Fallback**:
   `AIExtractionService` isolates LLM calls behind `BaseExtractionProvider` (`OpenAIExtractionProvider` with Pydantic schema validation and JSON retry). When `OPENAI_API_KEY` is absent, it uses a clearly labeled `rule_based_fallback` and `spreadsheet_mapper`.
4. **Deterministic Financial Validation**:
   `FinancialValidator` never alters extracted invoice amounts to force arithmetic to pass. It flags discrepancies (`TOTAL_MISMATCH`, `LINE_ITEM_CALCULATION_MISMATCH`, `DUPLICATE_INVOICE`, `MISSING_REQUIRED_FIELD`, etc.) for human review.
5. **Cross-Document Verification**:
   `CrossDocumentComparator` enforces evidence thresholds (exact invoice number or supplier + date/total) before pairing records across PDF, Excel, and CSV files, preventing false comparisons.
6. **Non-Blocking Background Queue**:
   Supports Redis + Celery in production (`USE_CELERY=true`) and falls back seamlessly to a resilient `ThreadPoolExecutor` worker with retry handling in local development.
