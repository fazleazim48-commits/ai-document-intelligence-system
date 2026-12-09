# Walkthrough & Demonstration Guide

Follow these steps to demonstrate every core capability end-to-end in the live web dashboard (`http://localhost:5173`):

1. **Dashboard Overview (`/`)**:
   - Inspect live KPIs (Total Documents, Successfully Processed, Needs Review, Failed, Total Invoice Amount) and System Capabilities banner.
2. **Multi-Format Upload & Processing (`/documents`)**:
   - Drag and drop multiple files from `sample_data/` at once:
     - `inv_digital_valid_01.pdf` (Digital PDF)
     - `inv_scanned_pdf_07.pdf` (Scanned PDF -> automatic OCR)
     - `inv_image_png_09.png` / `inv_image_jpg_10.jpg` / `inv_image_tiff_11.tiff` (Image OCR + multi-page TIFF)
     - `ledger_multisheet_12.xlsx` (Multi-sheet Excel)
     - `ledger_invoices_13.csv` (CSV)
     - `inv_math_error_03.pdf` (Intentional financial mismatch)
     - `corrupted_invalid_15.pdf` (Graceful individual failure without stopping the batch)
   - Observe real-time status transitions (`QUEUED` -> `PROCESSING` -> `COMPLETED` / `NEEDS_REVIEW` / `FAILED`).
   - Re-uploading the same file demonstrates duplicate upload prevention.
3. **Document Inspection & Manual Correction (`/documents/:id`)**:
   - Click **Inspect** on `inv_math_error_03.pdf`.
   - View the original PDF preview side-by-side with extracted fields, confidence scores, and the `TOTAL_MISMATCH` validation alert.
   - Edit `Total Amount` from `1250` to `1150` and click **Save Corrections**.
   - Refresh the page (`F5`) to confirm persistence, and check the **Audit & Corrections** tab for the recorded `ManualCorrection` diff.
4. **Cross-Document Verification (`/compare`)**:
   - Select `inv_digital_valid_01.pdf` as Source and compare against `inv_pdf_compare_conflict_14.pdf` (PDF-to-PDF conflict), `ledger_multisheet_12.xlsx` (PDF-to-Excel verified match), and `ledger_invoices_13.csv` (PDF-to-CSV verified match).
5. **Search & Validation Center (`/search`, `/validation`, `/history`)**:
   - Search by keyword (`ABC Limited`) or natural-language query (`Find invoices from ABC Limited above 1000 BDT`).
   - Filter errors by severity in **Validation Center** and inspect the full pipeline log in **Processing History**.
