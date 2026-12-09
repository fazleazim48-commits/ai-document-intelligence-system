from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.services.document_processor.pdf_processor import PDFProcessor
from app.services.document_processor.spreadsheet_processor import SpreadsheetProcessor
from app.services.ocr.ocr_service import OCRService


@dataclass
class ExtractedSegment:
    page_number: int
    raw_text: str
    extraction_source: str  # digital | ocr | spreadsheet | csv
    sheet_name: Optional[str] = None
    ocr_confidence: Optional[float] = None
    headers: List[str] = field(default_factory=list)
    rows: List[Dict[str, Any]] = field(default_factory=list)
    row_numbers: List[int] = field(default_factory=list)


@dataclass
class ProcessedDocumentContent:
    page_count: int
    ocr_used: bool
    extraction_method: str
    segments: List[ExtractedSegment]


class DocumentProcessor:
    """Unified document ingestion dispatcher for PDFs, images, Excel, and CSV."""

    def __init__(self):
        self.ocr_service = OCRService()
        self.pdf_processor = PDFProcessor(ocr_service=self.ocr_service)
        self.spreadsheet_processor = SpreadsheetProcessor()

    def process_file(self, file_path: Path, extension: str) -> ProcessedDocumentContent:
        ext = extension.lower()
        if ext == ".pdf":
            pages = self.pdf_processor.process(file_path)
            ocr_used = any(p.extraction_source == "ocr" for p in pages)
            digital_used = any(p.extraction_source == "digital" for p in pages)
            if ocr_used and digital_used:
                method = "pdf_hybrid_digital_ocr"
            elif ocr_used:
                method = "pdf_ocr"
            else:
                method = "pdf_digital"
            segments = [
                ExtractedSegment(
                    page_number=p.page_number,
                    raw_text=p.raw_text,
                    extraction_source=p.extraction_source,
                    ocr_confidence=p.ocr_confidence,
                )
                for p in pages
            ]
            return ProcessedDocumentContent(
                page_count=len(pages),
                ocr_used=ocr_used,
                extraction_method=method,
                segments=segments,
            )

        if ext in {".jpg", ".jpeg", ".png", ".tiff", ".tif"}:
            ocr_pages = self.ocr_service.extract_from_image_file(file_path)
            segments = [
                ExtractedSegment(
                    page_number=p.page_number,
                    raw_text=p.text,
                    extraction_source="ocr",
                    ocr_confidence=p.confidence,
                )
                for p in ocr_pages
            ]
            return ProcessedDocumentContent(
                page_count=len(ocr_pages),
                ocr_used=True,
                extraction_method=f"image_ocr_{ext.lstrip('.')}",
                segments=segments,
            )

        if ext in {".xlsx", ".xls"}:
            sheets = self.spreadsheet_processor.process_excel(file_path, ext)
            segments = [
                ExtractedSegment(
                    page_number=idx,
                    sheet_name=s.sheet_name,
                    raw_text=s.raw_text,
                    extraction_source="spreadsheet",
                    headers=s.headers,
                    rows=s.rows,
                    row_numbers=s.row_numbers,
                )
                for idx, s in enumerate(sheets, start=1)
            ]
            return ProcessedDocumentContent(
                page_count=len(sheets),
                ocr_used=False,
                extraction_method=f"excel_{ext.lstrip('.')}",
                segments=segments,
            )

        if ext == ".csv":
            sheets = self.spreadsheet_processor.process_csv(file_path)
            segments = [
                ExtractedSegment(
                    page_number=1,
                    sheet_name=s.sheet_name,
                    raw_text=s.raw_text,
                    extraction_source="csv",
                    headers=s.headers,
                    rows=s.rows,
                    row_numbers=s.row_numbers,
                )
                for s in sheets
            ]
            return ProcessedDocumentContent(
                page_count=1,
                ocr_used=False,
                extraction_method="csv_parser",
                segments=segments,
            )

        raise ValueError(f"Unsupported file extension: {ext}")
