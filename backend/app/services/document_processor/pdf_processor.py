import gc
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, List, Optional

import cv2
import numpy as np
import pdfplumber
import pypdfium2 as pdfium

from app.core.config import get_settings
from app.services.ocr.ocr_service import OCRService

try:
    import fitz  # PyMuPDF
except (ImportError, OSError) as exc:
    fitz = None
    logging.getLogger("doc_intel.pdf").warning(
        "PyMuPDF (fitz) unavailable (%s); using pdfplumber + pypdfium2 backend.", exc
    )

logger = logging.getLogger("doc_intel.pdf")


@dataclass
class PageExtraction:
    page_number: int
    raw_text: str
    extraction_source: str  # "digital" | "ocr"
    ocr_confidence: Optional[float] = None


class PDFProcessor:
    """
    Memory-efficient PDF text and OCR processor.
    Uses PyMuPDF when available, with automatic fallback to pdfplumber + pypdfium2.
    Processes PDFs page-by-page in configurable batches so 1000+ page documents
    do not exhaust RAM.
    """

    def __init__(self, ocr_service: Optional[OCRService] = None):
        self.ocr_service = ocr_service or OCRService()
        self.batch_size = get_settings().PDF_BATCH_SIZE

    @staticmethod
    def _is_usable_text(text: str) -> bool:
        stripped = (text or "").strip()
        if len(stripped) < 20:
            return False
        alnum_count = sum(1 for ch in stripped if ch.isalnum())
        return alnum_count >= 12

    def get_page_count(self, file_path: Path) -> int:
        if fitz is not None:
            try:
                with fitz.open(file_path) as doc:
                    return len(doc)
            except Exception as exc:
                raise ValueError(f"Corrupted or unreadable PDF '{file_path.name}': {exc}") from exc
        try:
            pdf = pdfium.PdfDocument(str(file_path))
            try:
                return len(pdf)
            finally:
                pdf.close()
        except Exception as exc:
            raise ValueError(f"Corrupted or unreadable PDF '{file_path.name}': {exc}") from exc

    def iter_pages(self, file_path: Path) -> Iterator[PageExtraction]:
        """Yield extracted text per page using digital extraction first, OCR fallback per scanned page."""
        if fitz is not None:
            yield from self._iter_pages_pymupdf(file_path)
        else:
            yield from self._iter_pages_pdfium(file_path)

    def _iter_pages_pymupdf(self, file_path: Path) -> Iterator[PageExtraction]:
        try:
            doc = fitz.open(file_path)
        except Exception as exc:
            raise ValueError(f"Corrupted or unreadable PDF '{file_path.name}': {exc}") from exc

        plumber_doc = None
        try:
            try:
                plumber_doc = pdfplumber.open(file_path)
            except Exception:
                plumber_doc = None

            total_pages = len(doc)
            if total_pages == 0:
                raise ValueError(f"PDF '{file_path.name}' contains 0 pages.")

            for batch_start in range(0, total_pages, self.batch_size):
                batch_end = min(batch_start + self.batch_size, total_pages)
                for page_idx in range(batch_start, batch_end):
                    page_num = page_idx + 1
                    page = doc.load_page(page_idx)
                    digital_text = page.get_text("text") or ""

                    if not self._is_usable_text(digital_text) and plumber_doc is not None:
                        try:
                            p_text = plumber_doc.pages[page_idx].extract_text() or ""
                            if len(p_text.strip()) > len(digital_text.strip()):
                                digital_text = p_text
                        except Exception:
                            pass

                    if self._is_usable_text(digital_text):
                        yield PageExtraction(
                            page_number=page_num,
                            raw_text=digital_text.strip(),
                            extraction_source="digital",
                            ocr_confidence=None,
                        )
                    else:
                        pix = page.get_pixmap(dpi=220, alpha=False)
                        img_array = np.frombuffer(pix.samples, dtype=np.uint8).reshape(
                            pix.height, pix.width, pix.n
                        )
                        if pix.n == 4:
                            bgr = cv2.cvtColor(img_array, cv2.COLOR_RGBA2BGR)
                        elif pix.n == 3:
                            bgr = cv2.cvtColor(img_array, cv2.COLOR_RGB2BGR)
                        else:
                            bgr = cv2.cvtColor(img_array, cv2.COLOR_GRAY2BGR)
                        del pix
                        ocr_res = self.ocr_service.ocr_numpy_bgr(bgr, page_number=page_num)
                        yield PageExtraction(
                            page_number=page_num,
                            raw_text=ocr_res.text,
                            extraction_source="ocr",
                            ocr_confidence=ocr_res.confidence,
                        )
                gc.collect()
        finally:
            if plumber_doc is not None:
                try:
                    plumber_doc.close()
                except Exception:
                    pass
            doc.close()

    def _iter_pages_pdfium(self, file_path: Path) -> Iterator[PageExtraction]:
        try:
            pdf = pdfium.PdfDocument(str(file_path))
        except Exception as exc:
            raise ValueError(f"Corrupted or unreadable PDF '{file_path.name}': {exc}") from exc

        plumber_doc = None
        try:
            try:
                plumber_doc = pdfplumber.open(file_path)
            except Exception:
                plumber_doc = None

            total_pages = len(pdf)
            if total_pages == 0:
                raise ValueError(f"PDF '{file_path.name}' contains 0 pages.")

            for batch_start in range(0, total_pages, self.batch_size):
                batch_end = min(batch_start + self.batch_size, total_pages)
                for page_idx in range(batch_start, batch_end):
                    page_num = page_idx + 1
                    page = pdf[page_idx]
                    digital_text = ""

                    # 1. Try pdfplumber first for layout-faithful digital text
                    if plumber_doc is not None:
                        try:
                            digital_text = plumber_doc.pages[page_idx].extract_text() or ""
                        except Exception:
                            digital_text = ""

                    # 2. Fallback to PDFium textpage if pdfplumber returned sparse text
                    if not self._is_usable_text(digital_text):
                        try:
                            textpage = page.get_textpage()
                            p_text = textpage.get_text_bounded() or ""
                            textpage.close()
                            if len(p_text.strip()) > len(digital_text.strip()):
                                digital_text = p_text
                        except Exception:
                            pass

                    if self._is_usable_text(digital_text):
                        yield PageExtraction(
                            page_number=page_num,
                            raw_text=digital_text.strip(),
                            extraction_source="digital",
                            ocr_confidence=None,
                        )
                    else:
                        # Scanned / image-only page -> render single page at ~220 DPI and run OCR
                        bitmap = page.render(scale=220 / 72.0)
                        pil_img = bitmap.to_pil()
                        rgb = np.array(pil_img.convert("RGB"))
                        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
                        bitmap.close()
                        del pil_img
                        ocr_res = self.ocr_service.ocr_numpy_bgr(bgr, page_number=page_num)
                        yield PageExtraction(
                            page_number=page_num,
                            raw_text=ocr_res.text,
                            extraction_source="ocr",
                            ocr_confidence=ocr_res.confidence,
                        )
                gc.collect()
        finally:
            if plumber_doc is not None:
                try:
                    plumber_doc.close()
                except Exception:
                    pass
            pdf.close()

    def process(self, file_path: Path) -> List[PageExtraction]:
        return list(self.iter_pages(file_path))
