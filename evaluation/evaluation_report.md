# Evaluation Report (Measured Metrics)

- **Extractor Mode:** `rule_based_fallback + spreadsheet_mapper`
- **Total Documents Tested:** 13
- **Successfully Processed:** 12
- **Failed Documents (Expected Corrupted File):** 1
- **Processing Success Rate:** 92.31%
- **Processing Failure Rate:** 7.69%
- **Overall Field Extraction Accuracy:** 98.96%
- **OCR Field Accuracy (4 scanned/image docs):** 96.88%
- **Financial Validation Accuracy:** 84.62%
- **Total Processing Time:** 18869.51 ms (avg 1451.50 ms/doc)

## Field-Level Accuracy

| Field | Accuracy |
| --- | --- |
| `invoice_number` | 100.00% |
| `invoice_date` | 91.67% |
| `supplier_name` | 100.00% |
| `customer_name` | 100.00% |
| `subtotal` | 100.00% |
| `tax` | 100.00% |
| `total` | 100.00% |
| `currency` | 100.00% |

## Per-Document Results

| File | Status | OCR | Field Accuracy | Validation (Actual / Expected) | Time (ms) |
| --- | --- | --- | --- | --- | --- |
| `inv_digital_valid_01.pdf` | PROCESSED | False | 100.0% | VALID / VALID | 148.46 |
| `inv_digital_valid_02.pdf` | PROCESSED | False | 100.0% | VALID / VALID | 93.81 |
| `inv_math_error_03.pdf` | PROCESSED | False | 100.0% | NEEDS_REVIEW / NEEDS_REVIEW | 88.12 |
| `inv_line_mismatch_04.pdf` | PROCESSED | False | 100.0% | NEEDS_REVIEW / NEEDS_REVIEW | 97.09 |
| `inv_missing_fields_05.pdf` | PROCESSED | False | 100.0% | NEEDS_REVIEW / NEEDS_REVIEW | 81.6 |
| `inv_scanned_pdf_07.pdf` | PROCESSED | True | 87.5% | NEEDS_REVIEW / VALID | 3452.37 |
| `inv_multipage_20p_08.pdf` | PROCESSED | False | 100.0% | VALID / VALID | 205.95 |
| `inv_image_png_09.png` | PROCESSED | True | 100.0% | VALID / VALID | 2842.18 |
| `inv_image_jpg_10.jpg` | PROCESSED | True | 100.0% | VALID / VALID | 3676.52 |
| `inv_image_tiff_11.tiff` | PROCESSED | True | 100.0% | VALID / VALID | 8079.63 |
| `ledger_multisheet_12.xlsx` | PROCESSED | False | 100.0% | NEEDS_REVIEW / NEEDS_REVIEW | 54.24 |
| `ledger_invoices_13.csv` | PROCESSED | False | 100.0% | WARNING / NEEDS_REVIEW | 44.48 |
| `corrupted_invalid_15.pdf` | FAILED | False | N/A | FAILED / FAILED | 5.06 |

## Measured vs Untested Scope

- **Measured above:** Local digital PDF extraction, Tesseract OCR on scanned PDF/PNG/JPG/TIFF, multi-sheet XLSX & CSV parsing, rule-based/spreadsheet extraction, deterministic financial validation, and corrupted file recovery.
- **Untested without external credentials:** Live OpenAI LLM extraction and OpenAI vector embeddings (requires `OPENAI_API_KEY`); live Redis/Celery broker dispatch (local `ThreadPoolExecutor` fallback was exercised; Celery/Redis is mocked in unit tests).