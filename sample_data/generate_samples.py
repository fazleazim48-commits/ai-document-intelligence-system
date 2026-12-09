"""
Generates realistic multi-format test and evaluation documents plus ground truth labels.
Run from repo root or backend/.venv:
    python sample_data/generate_samples.py
"""
import csv
import json
from pathlib import Path

import cv2
import numpy as np
import openpyxl
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

BASE_DIR = Path(__file__).resolve().parent
EVAL_DIR = BASE_DIR.parent / "evaluation"


def _draw_pdf_invoice(path: Path, lines: list[str], extra_pages: int = 0) -> None:
    c = canvas.Canvas(str(path), pagesize=letter)
    y = 750
    c.setFont("Helvetica", 11)
    for line in lines:
        if line.startswith("INVOICE") or line.startswith("TAX INVOICE"):
            c.setFont("Helvetica-Bold", 15)
        elif line.startswith("Total") or line.startswith("Grand Total"):
            c.setFont("Helvetica-Bold", 11)
        else:
            c.setFont("Helvetica", 11)
        c.drawString(50, y, line)
        y -= 20
        if y < 60:
            c.showPage()
            y = 750
    for p in range(2, extra_pages + 2):
        c.showPage()
        c.setFont("Helvetica", 10)
        c.drawString(50, 750, f"Appendix / Terms Page {p} - Supporting schedule")
        c.drawString(50, 730, "No additional line item charges on this page.")
    c.save()


def _render_invoice_image(
    lines: list[str],
    width: int = 1240,
    height: int = 1500,
    skew_deg: float = 0.0,
    add_noise: bool = False,
) -> Image.Image:
    img = Image.new("RGB", (width, height), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 28)
        bold_font = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 34)
    except Exception:
        font = ImageFont.load_default()
        bold_font = font

    y = 60
    for line in lines:
        f = bold_font if line.startswith(("INVOICE", "TAX INVOICE", "Total")) else font
        draw.text((70, y), line, fill=(15, 15, 15), font=f)
        y += 50

    if skew_deg != 0.0 or add_noise:
        arr = np.array(img)
        if add_noise:
            rng = np.random.default_rng(42)
            noise = rng.integers(-12, 13, size=arr.shape, dtype=np.int16)
            arr = np.clip(arr.astype(np.int16) + noise, 0, 255).astype(np.uint8)
        if skew_deg != 0.0:
            h, w = arr.shape[:2]
            mat = cv2.getRotationMatrix2D((w // 2, h // 2), skew_deg, 1.0)
            arr = cv2.warpAffine(arr, mat, (w, h), borderValue=(255, 255, 255))
        img = Image.fromarray(arr)
    return img


def generate_all() -> None:
    BASE_DIR.mkdir(parents=True, exist_ok=True)
    EVAL_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Valid Digital PDF 01
    _draw_pdf_invoice(
        BASE_DIR / "inv_digital_valid_01.pdf",
        [
            "TAX INVOICE",
            "Supplier: ABC Limited",
            "Customer: XYZ Company",
            "Invoice Number: INV-2026-001",
            "Invoice Date: 2026-12-01",
            "Currency: BDT",
            "",
            "Description | Qty | Unit Price | Amount",
            "Product A | 2 | 500.00 | 1000.00",
            "",
            "Subtotal: BDT 1000.00",
            "Tax: BDT 150.00",
            "Total Amount: BDT 1150.00",
        ],
    )

    # 2. Valid Digital PDF 02
    _draw_pdf_invoice(
        BASE_DIR / "inv_digital_valid_02.pdf",
        [
            "INVOICE",
            "Supplier: Apex Tech Solutions",
            "Customer: Global Retail Ltd",
            "Invoice Number: INV-2026-002",
            "Invoice Date: 2026-11-20",
            "Currency: USD",
            "",
            "Description | Qty | Unit Price | Amount",
            "Cloud Hosting Plan | 5 | 400.00 | 2000.00",
            "Support Retainer | 1 | 500.00 | 500.00",
            "",
            "Subtotal: USD 2500.00",
            "Tax: USD 250.00",
            "Total Amount: USD 2750.00",
        ],
    )

    # 3. Digital PDF with subtotal + tax != total math error
    _draw_pdf_invoice(
        BASE_DIR / "inv_math_error_03.pdf",
        [
            "INVOICE",
            "Supplier: Meridian Traders",
            "Customer: XYZ Company",
            "Invoice Number: INV-2026-003",
            "Invoice Date: 2026-12-02",
            "Currency: USD",
            "",
            "Description | Qty | Unit Price | Amount",
            "Office Chairs | 4 | 250.00 | 1000.00",
            "",
            "Subtotal: USD 1000.00",
            "Tax: USD 150.00",
            "Total Amount: USD 1250.00",
        ],
    )

    # 4. Digital PDF with line item calculation mismatch
    _draw_pdf_invoice(
        BASE_DIR / "inv_line_mismatch_04.pdf",
        [
            "INVOICE",
            "Supplier: Vertex Office Corp",
            "Customer: Alpha Industries",
            "Invoice Number: INV-2026-004",
            "Invoice Date: 2026-12-03",
            "Currency: EUR",
            "",
            "Description | Qty | Unit Price | Amount",
            "Monitor 27 inch | 3 | 300.00 | 950.00",
            "",
            "Subtotal: EUR 900.00",
            "Tax: EUR 90.00",
            "Total Amount: EUR 990.00",
        ],
    )

    # 5. Digital PDF missing required fields (missing invoice_number & invoice_date)
    _draw_pdf_invoice(
        BASE_DIR / "inv_missing_fields_05.pdf",
        [
            "INVOICE",
            "Supplier: Summit Services Ltd",
            "Customer: Beta Corp",
            "Currency: BDT",
            "Subtotal: BDT 500.00",
            "Tax: BDT 50.00",
            "Total Amount: BDT 550.00",
        ],
    )

    # 6. Duplicate invoice of INV-2026-001 (slightly different text so SHA-256 differs, triggering business duplicate detection)
    _draw_pdf_invoice(
        BASE_DIR / "inv_duplicate_06.pdf",
        [
            "DUPLICATE COPY - TAX INVOICE",
            "Supplier: ABC Limited",
            "Customer: XYZ Company",
            "Invoice Number: INV-2026-001",
            "Invoice Date: 2026-12-01",
            "Currency: BDT",
            "Subtotal: BDT 1000.00",
            "Tax: BDT 150.00",
            "Total Amount: BDT 1150.00",
        ],
    )

    # 7. Scanned PDF (image-only PDF containing rasterized invoice)
    scanned_img = _render_invoice_image(
        [
            "INVOICE",
            "Supplier: Beacon Industrial Ltd",
            "Customer: XYZ Company",
            "Invoice Number: INV-2026-007",
            "Invoice Date: 2026-12-04",
            "Currency: USD",
            "Description | Qty | Unit Price | Amount",
            "Steel Valves | 10 | 120.00 | 1200.00",
            "Subtotal: USD 1200.00",
            "Tax: USD 120.00",
            "Total Amount: USD 1320.00",
        ],
        skew_deg=1.4,
        add_noise=True,
    )
    scanned_img.save(BASE_DIR / "inv_scanned_pdf_07.pdf", "PDF", resolution=200.0)

    # 8. Multi-page PDF (20 pages)
    _draw_pdf_invoice(
        BASE_DIR / "inv_multipage_20p_08.pdf",
        [
            "INVOICE",
            "Supplier: Atlas Manufacturing",
            "Customer: Metro Retail",
            "Invoice Number: INV-2026-008",
            "Invoice Date: 2026-12-05",
            "Currency: BDT",
            "Description | Qty | Unit Price | Amount",
            "Industrial Cable | 10 | 200.00 | 2000.00",
            "Subtotal: BDT 2000.00",
            "Tax: BDT 300.00",
            "Total Amount: BDT 2300.00",
        ],
        extra_pages=19,
    )

    # 9. PNG Invoice Image
    png_img = _render_invoice_image(
        [
            "INVOICE",
            "Supplier: Horizon Logistics",
            "Customer: XYZ Company",
            "Invoice Number: INV-2026-009",
            "Invoice Date: 2026-12-06",
            "Currency: EUR",
            "Subtotal: EUR 400.00",
            "Tax: EUR 40.00",
            "Total Amount: EUR 440.00",
        ]
    )
    png_img.save(BASE_DIR / "inv_image_png_09.png", "PNG")

    # 10. JPG Invoice Image (skewed + noisy)
    jpg_img = _render_invoice_image(
        [
            "INVOICE",
            "Supplier: Nimbus Cloud Inc",
            "Customer: Delta Holdings",
            "Invoice Number: INV-2026-010",
            "Invoice Date: 2026-12-07",
            "Currency: USD",
            "Subtotal: USD 800.00",
            "Tax: USD 80.00",
            "Total Amount: USD 880.00",
        ],
        skew_deg=-1.8,
        add_noise=True,
    )
    jpg_img.save(BASE_DIR / "inv_image_jpg_10.jpg", "JPEG", quality=92)

    # 11. Multi-frame TIFF Invoice Image
    tiff_p1 = _render_invoice_image(
        [
            "INVOICE",
            "Supplier: Orion Supplies",
            "Customer: XYZ Company",
            "Invoice Number: INV-2026-011",
            "Invoice Date: 2026-12-08",
            "Currency: BDT",
            "Subtotal: BDT 600.00",
            "Tax: BDT 60.00",
            "Total Amount: BDT 660.00",
        ]
    )
    tiff_p2 = _render_invoice_image(
        [
            "DELIVERY NOTE PAGE 2",
            "Reference: INV-2026-011",
            "Received in good condition",
        ]
    )
    tiff_p1.save(
        BASE_DIR / "inv_image_tiff_11.tiff",
        save_all=True,
        append_images=[tiff_p2],
        compression="tiff_deflate",
    )

    # 12. Multi-sheet Excel Workbook
    wb = openpyxl.Workbook()
    ws1 = wb.active
    ws1.title = "Invoices"
    ws1.append(
        ["invoice_number", "invoice_date", "supplier_name", "customer_name", "description", "quantity", "unit_price", "amount", "subtotal", "tax", "total", "currency"]
    )
    ws1.append(["INV-2026-001", "2026-12-01", "ABC Limited", "XYZ Company", "Product A", 2, 500, 1000, 1000, 150, 1150, "BDT"])
    # Intentional conflict with inv_digital_valid_02.pdf (total=2900 vs 2750)
    ws1.append(["INV-2026-002", "2026-11-20", "Apex Tech Solutions", "Global Retail Ltd", "Cloud Hosting Plan", 5, 400, 2000, 2650, 250, 2900, "USD"])

    ws2 = wb.create_sheet("Summary")
    ws2.append(["Notes", "Department"])
    ws2.append(["December AP Reconciliation Batch", "Finance"])
    wb.save(BASE_DIR / "ledger_multisheet_12.xlsx")

    # 13. CSV Ledger
    with open(BASE_DIR / "ledger_invoices_13.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["invoice_number", "invoice_date", "supplier_name", "customer_name", "subtotal", "tax", "total", "currency"])
        writer.writerow(["INV-2026-001", "2026-12-01", "ABC Limited", "XYZ Company", 1000, 150, 1150, "BDT"])
        writer.writerow(["INV-2026-009", "2026-12-06", "Horizon Logistics", "XYZ Company", 400, 40, 440, "EUR"])

    # 14. PDF with conflicting tax for PDF-to-PDF comparison
    _draw_pdf_invoice(
        BASE_DIR / "inv_pdf_compare_conflict_14.pdf",
        [
            "INVOICE",
            "Supplier: ABC Limited",
            "Customer: XYZ Company",
            "Invoice Number: INV-2026-001",
            "Invoice Date: 2026-12-01",
            "Currency: BDT",
            "Subtotal: BDT 1000.00",
            "Tax: BDT 200.00",
            "Total Amount: BDT 1200.00",
        ],
    )

    # 15. Corrupted invalid PDF
    (BASE_DIR / "corrupted_invalid_15.pdf").write_bytes(b"%PDF-1.4\nCORRUPTED_GARBAGE_BYTES_NOT_READABLE")

    # Ground Truth Dataset for Evaluation
    ground_truth = {
        "documents": [
            {
                "filename": "inv_digital_valid_01.pdf",
                "expect_success": True,
                "expected_ocr": False,
                "expected_validation_status": "VALID",
                "ground_truth": {
                    "invoice_number": "INV-2026-001",
                    "invoice_date": "2026-12-01",
                    "supplier_name": "ABC Limited",
                    "customer_name": "XYZ Company",
                    "subtotal": 1000.0,
                    "tax": 150.0,
                    "total": 1150.0,
                    "currency": "BDT",
                },
            },
            {
                "filename": "inv_digital_valid_02.pdf",
                "expect_success": True,
                "expected_ocr": False,
                "expected_validation_status": "VALID",
                "ground_truth": {
                    "invoice_number": "INV-2026-002",
                    "invoice_date": "2026-11-20",
                    "supplier_name": "Apex Tech Solutions",
                    "customer_name": "Global Retail Ltd",
                    "subtotal": 2500.0,
                    "tax": 250.0,
                    "total": 2750.0,
                    "currency": "USD",
                },
            },
            {
                "filename": "inv_math_error_03.pdf",
                "expect_success": True,
                "expected_ocr": False,
                "expected_validation_status": "NEEDS_REVIEW",
                "ground_truth": {
                    "invoice_number": "INV-2026-003",
                    "invoice_date": "2026-12-02",
                    "supplier_name": "Meridian Traders",
                    "customer_name": "XYZ Company",
                    "subtotal": 1000.0,
                    "tax": 150.0,
                    "total": 1250.0,
                    "currency": "USD",
                },
            },
            {
                "filename": "inv_line_mismatch_04.pdf",
                "expect_success": True,
                "expected_ocr": False,
                "expected_validation_status": "NEEDS_REVIEW",
                "ground_truth": {
                    "invoice_number": "INV-2026-004",
                    "invoice_date": "2026-12-03",
                    "supplier_name": "Vertex Office Corp",
                    "customer_name": "Alpha Industries",
                    "subtotal": 900.0,
                    "tax": 90.0,
                    "total": 990.0,
                    "currency": "EUR",
                },
            },
            {
                "filename": "inv_missing_fields_05.pdf",
                "expect_success": True,
                "expected_ocr": False,
                "expected_validation_status": "NEEDS_REVIEW",
                "ground_truth": {
                    "invoice_number": None,
                    "invoice_date": None,
                    "supplier_name": "Summit Services Ltd",
                    "customer_name": "Beta Corp",
                    "subtotal": 500.0,
                    "tax": 50.0,
                    "total": 550.0,
                    "currency": "BDT",
                },
            },
            {
                "filename": "inv_scanned_pdf_07.pdf",
                "expect_success": True,
                "expected_ocr": True,
                "expected_validation_status": "VALID",
                "ground_truth": {
                    "invoice_number": "INV-2026-007",
                    "invoice_date": "2026-12-04",
                    "supplier_name": "Beacon Industrial Ltd",
                    "customer_name": "XYZ Company",
                    "subtotal": 1200.0,
                    "tax": 120.0,
                    "total": 1320.0,
                    "currency": "USD",
                },
            },
            {
                "filename": "inv_multipage_20p_08.pdf",
                "expect_success": True,
                "expected_ocr": False,
                "expected_validation_status": "VALID",
                "ground_truth": {
                    "invoice_number": "INV-2026-008",
                    "invoice_date": "2026-12-05",
                    "supplier_name": "Atlas Manufacturing",
                    "customer_name": "Metro Retail",
                    "subtotal": 2000.0,
                    "tax": 300.0,
                    "total": 2300.0,
                    "currency": "BDT",
                },
            },
            {
                "filename": "inv_image_png_09.png",
                "expect_success": True,
                "expected_ocr": True,
                "expected_validation_status": "VALID",
                "ground_truth": {
                    "invoice_number": "INV-2026-009",
                    "invoice_date": "2026-12-06",
                    "supplier_name": "Horizon Logistics",
                    "customer_name": "XYZ Company",
                    "subtotal": 400.0,
                    "tax": 40.0,
                    "total": 440.0,
                    "currency": "EUR",
                },
            },
            {
                "filename": "inv_image_jpg_10.jpg",
                "expect_success": True,
                "expected_ocr": True,
                "expected_validation_status": "VALID",
                "ground_truth": {
                    "invoice_number": "INV-2026-010",
                    "invoice_date": "2026-12-07",
                    "supplier_name": "Nimbus Cloud Inc",
                    "customer_name": "Delta Holdings",
                    "subtotal": 800.0,
                    "tax": 80.0,
                    "total": 880.0,
                    "currency": "USD",
                },
            },
            {
                "filename": "inv_image_tiff_11.tiff",
                "expect_success": True,
                "expected_ocr": True,
                "expected_validation_status": "VALID",
                "ground_truth": {
                    "invoice_number": "INV-2026-011",
                    "invoice_date": "2026-12-08",
                    "supplier_name": "Orion Supplies",
                    "customer_name": "XYZ Company",
                    "subtotal": 600.0,
                    "tax": 60.0,
                    "total": 660.0,
                    "currency": "BDT",
                },
            },
            {
                "filename": "ledger_multisheet_12.xlsx",
                "expect_success": True,
                "expected_ocr": False,
                "expected_validation_status": "NEEDS_REVIEW",
                "ground_truth": {
                    "invoice_number": "INV-2026-001",
                    "invoice_date": "2026-12-01",
                    "supplier_name": "ABC Limited",
                    "customer_name": "XYZ Company",
                    "subtotal": 1000.0,
                    "tax": 150.0,
                    "total": 1150.0,
                    "currency": "BDT",
                },
            },
            {
                "filename": "ledger_invoices_13.csv",
                "expect_success": True,
                "expected_ocr": False,
                "expected_validation_status": "NEEDS_REVIEW",
                "ground_truth": {
                    "invoice_number": "INV-2026-001",
                    "invoice_date": "2026-12-01",
                    "supplier_name": "ABC Limited",
                    "customer_name": "XYZ Company",
                    "subtotal": 1000.0,
                    "tax": 150.0,
                    "total": 1150.0,
                    "currency": "BDT",
                },
            },
            {
                "filename": "corrupted_invalid_15.pdf",
                "expect_success": False,
                "expected_ocr": False,
                "expected_validation_status": "FAILED",
                "ground_truth": {},
            },
        ]
    }
    (EVAL_DIR / "ground_truth.json").write_text(json.dumps(ground_truth, indent=2), encoding="utf-8")
    print(f"Generated {len(list(BASE_DIR.iterdir())) - 1} sample files and ground_truth.json.")


if __name__ == "__main__":
    generate_all()
