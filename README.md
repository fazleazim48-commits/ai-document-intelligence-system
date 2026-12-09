# AI-Powered Document Intelligence System

A full-stack enterprise document processing, OCR, AI invoice extraction, deterministic financial validation, cross-document verification, and searchable analytics platform.

## Key Capabilities

- **Multi-Format Ingestion**: Digital PDFs, scanned PDFs, JPG/JPEG/PNG/TIFF images (including multi-page TIFF), multi-sheet XLSX/XLS workbooks, and CSV files.
- **Memory-Efficient Large PDF Processing**: Streams 1000+ page PDFs in batches (`PDF_BATCH_SIZE`), extracting digital text first (`PyMuPDF` + `pdfplumber`) and triggering OpenCV preprocessing + Tesseract OCR only on scanned/image-only pages.
- **Configurable AI Extraction**: Prompt-driven OpenAI / OpenAI-compatible structured JSON extraction with strict Pydantic schema validation, retry on malformed JSON, confidence scores, page evidence, and a clearly labeled `rule_based_fallback` when no API key is configured.
- **Deterministic Financial Validation**: 10 deterministic checks (missing fields, negative amounts, `subtotal + tax = total`, line-item arithmetic, `sum(line_items) = subtotal`, duplicate detection, date validation, currency consistency, confidence flags) without ever altering original extracted numbers.
- **Cross-Document Verification**: Evidence-gated PDF-to-PDF, PDF-to-Excel, and PDF-to-CSV comparison generating field-level discrepancy reports.
- **REST API & Modern React SaaS Dashboard**: FastAPI + Swagger UI (`/docs`), API key authentication, React + Vite + TypeScript + Tailwind CSS dashboard connected to real endpoints.

## Project Structure

```text
├── backend/
│   ├── alembic/                  # Database migrations
│   ├── app/
│   │   ├── api/                  # FastAPI REST endpoints
│   │   ├── core/                 # Config, logging, security & auth
│   │   ├── database/             # SQLAlchemy engine & session
│   │   ├── models/               # 9 relational ORM models
│   │   ├── schemas/              # Pydantic request/response schemas
│   │   ├── services/
│   │   │   ├── ai_extraction/    # Configurable LLM & rule-based fallback
│   │   │   ├── comparison/       # Cross-document verification engine
│   │   │   ├── document_processor/ # PDF & spreadsheet processors
│   │   │   ├── ocr/              # OpenCV preprocessing & Tesseract OCR
│   │   │   ├── search/           # Keyword & semantic hybrid search
│   │   │   └── validation/       # Deterministic financial validator
│   │   └── workers/              # Celery/Redis + local ThreadPool worker
│   ├── tests/                    # Pytest unit & E2E API tests
│   └── requirements.txt
├── frontend/                     # React + Vite + TypeScript + Tailwind CSS
├── prompts/                      # Externalized AI extraction prompts
├── sample_data/                  # Sample multi-format dataset & generator
├── evaluation/                   # Ground truth, eval script, measured report
├── docs/                         # Architecture, DB schema, walkthrough
└── .env.example
```

## Documentation

- [Architecture Diagram & Design](docs/architecture.md)
- [Database Schema & Migrations](docs/database-schema.md)
- [Walkthrough Guide](docs/walkthrough.md)
- [Evaluation Report](evaluation/evaluation_report.md)

## Quick Start

### 1. Environment Configuration

Copy `.env.example` to `.env` at the repository root and update values as needed (e.g., `OPENAI_API_KEY` for live LLM extraction and semantic embeddings; leave empty to use the labeled rule-based fallback).

### 2. Backend Setup & Run

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 8000 --reload
```

API Swagger Documentation: `http://localhost:8000/docs`

*(Optional Celery Worker when Redis is running and `USE_CELERY=true`)*:

```powershell
cd backend
.\.venv\Scripts\celery.exe -A app.workers.tasks.celery_app worker --loglevel=info
```

### 3. Frontend Setup & Run

```powershell
cd frontend
npm install
npm run dev
```

Frontend Dashboard: `http://localhost:5173`

## Running Tests & Evaluation

```powershell
# Backend tests
cd backend
.\.venv\Scripts\pytest.exe -v

# Frontend tests
cd frontend
npm test

# Generate sample dataset & run evaluation
cd ..
.\backend\.venv\Scripts\python.exe sample_data\generate_samples.py
.\backend\.venv\Scripts\python.exe evaluation\evaluate.py
```
