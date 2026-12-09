import io
import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

import cv2
import numpy as np
import pytesseract
from PIL import Image, ImageSequence

from app.core.config import get_settings

logger = logging.getLogger("doc_intel.ocr")


@dataclass
class OCRPageResult:
    page_number: int
    text: str
    confidence: Optional[float]
    deskew_angle: float = 0.0


class OCRService:
    """Image preprocessing and Tesseract OCR extraction for scanned images and PDF pages."""

    def __init__(self):
        settings = get_settings()
        if settings.TESSERACT_CMD and os.path.isfile(settings.TESSERACT_CMD):
            pytesseract.pytesseract.tesseract_cmd = settings.TESSERACT_CMD

    def is_available(self) -> bool:
        try:
            _ = pytesseract.get_tesseract_version()
            return True
        except Exception:
            return False

    def preprocess_image(self, image_bgr: np.ndarray) -> tuple[np.ndarray, float]:
        """
        Apply image preprocessing pipeline:
        1. Upscale low-res images for sharper OCR glyphs
        2. Grayscale conversion
        3. Noise reduction
        4. Deskewing
        5. Adaptive / Otsu thresholding
        """
        h, w = image_bgr.shape[:2]
        if w < 1200:
            scale = min(2.5, 1400.0 / max(w, 1))
            image_bgr = cv2.resize(
                image_bgr, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC
            )

        gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)

        # Noise reduction (fast median + bilateral/NLM depending on size)
        denoised = cv2.fastNlMeansDenoising(gray, None, h=10, templateWindowSize=7, searchWindowSize=21)

        # Compute deskew angle using Otsu binary foreground pixels
        _, thresh_inv = cv2.threshold(
            denoised, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU
        )
        deskew_angle = self._estimate_skew_angle(thresh_inv)
        if abs(deskew_angle) > 0.35 and abs(deskew_angle) <= 15.0:
            denoised = self._rotate_image(denoised, deskew_angle)

        # Final adaptive thresholding + fallback Otsu check
        # For clean/medium contrast scans, Otsu thresholding produces crisp black text on white
        _, final_bin = cv2.threshold(
            denoised, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU
        )
        # If image is uneven lighting (too dark or too light after Otsu), use adaptive threshold
        white_ratio = float(np.mean(final_bin == 255))
        if white_ratio < 0.45 or white_ratio > 0.995:
            final_bin = cv2.adaptiveThreshold(
                denoised,
                255,
                cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                cv2.THRESH_BINARY,
                31,
                11,
            )

        return final_bin, deskew_angle

    def _estimate_skew_angle(self, binary_inv: np.ndarray) -> float:
        coords = np.column_stack(np.where(binary_inv > 0))
        if len(coords) < 100:
            return 0.0
        # Sample up to 20,000 points for speed
        if len(coords) > 20000:
            idx = np.linspace(0, len(coords) - 1, 20000, dtype=int)
            coords = coords[idx]
        rect = cv2.minAreaRect(coords[:, ::-1].astype(np.float32))
        angle = rect[-1]
        if angle < -45:
            angle = -(90 + angle)
        elif angle > 45:
            angle = 90 - angle
        else:
            angle = -angle
        return float(round(angle, 2))

    def _rotate_image(self, image: np.ndarray, angle: float) -> np.ndarray:
        h, w = image.shape[:2]
        center = (w // 2, h // 2)
        matrix = cv2.getRotationMatrix2D(center, angle, 1.0)
        return cv2.warpAffine(
            image,
            matrix,
            (w, h),
            flags=cv2.INTER_CUBIC,
            borderMode=cv2.BORDER_REPLICATE,
        )

    def ocr_numpy_bgr(self, image_bgr: np.ndarray, page_number: int = 1) -> OCRPageResult:
        preprocessed, angle = self.preprocess_image(image_bgr)
        pil_img = Image.fromarray(preprocessed)
        try:
            data = pytesseract.image_to_data(
                pil_img,
                config="--psm 6",
                output_type=pytesseract.Output.DICT,
            )
            words: List[str] = []
            confs: List[float] = []
            lines: dict[tuple[int, int, int], List[str]] = {}
            n = len(data.get("text", []))
            for i in range(n):
                txt = (data["text"][i] or "").strip()
                conf = float(data["conf"][i]) if data["conf"][i] != "-1" else -1.0
                if txt:
                    key = (
                        int(data["block_num"][i]),
                        int(data["par_num"][i]),
                        int(data["line_num"][i]),
                    )
                    lines.setdefault(key, []).append(txt)
                    words.append(txt)
                    if conf >= 0:
                        confs.append(conf / 100.0)

            reconstructed = "\n".join(" ".join(line_words) for line_words in lines.values())
            if not reconstructed.strip():
                reconstructed = pytesseract.image_to_string(pil_img, config="--psm 6")
            avg_conf = round(sum(confs) / len(confs), 4) if confs else None
            return OCRPageResult(
                page_number=page_number,
                text=reconstructed.strip(),
                confidence=avg_conf,
                deskew_angle=angle,
            )
        except Exception as exc:
            logger.error("Tesseract OCR failed on page %d: %s", page_number, exc)
            raise RuntimeError(f"OCR execution failed: {exc}") from exc

    def extract_from_image_file(self, file_path: Path) -> List[OCRPageResult]:
        """Extract text from JPG, JPEG, PNG, or multi-page TIFF image files."""
        results: List[OCRPageResult] = []
        try:
            with Image.open(file_path) as img:
                img.load()
                for idx, frame in enumerate(ImageSequence.Iterator(img), start=1):
                    rgb = frame.convert("RGB")
                    bgr = cv2.cvtColor(np.array(rgb), cv2.COLOR_RGB2BGR)
                    results.append(self.ocr_numpy_bgr(bgr, page_number=idx))
        except Exception as exc:
            raise ValueError(f"Unable to decode or OCR image file '{file_path.name}': {exc}") from exc

        if not results:
            raise ValueError(f"Image file '{file_path.name}' contained no readable frames.")
        return results

    def extract_from_image_bytes(self, raw_bytes: bytes, page_number: int = 1) -> OCRPageResult:
        try:
            with Image.open(io.BytesIO(raw_bytes)) as img:
                rgb = img.convert("RGB")
                bgr = cv2.cvtColor(np.array(rgb), cv2.COLOR_RGB2BGR)
            return self.ocr_numpy_bgr(bgr, page_number=page_number)
        except Exception as exc:
            raise ValueError(f"Unable to decode image bytes for page {page_number}: {exc}") from exc
