import re
from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional

from sqlalchemy.orm import Session

from app.models.models import Invoice, ValidationSeverity, ValidationStatus

VALID_ISO_CURRENCIES = {
    "BDT", "USD", "EUR", "GBP", "INR", "CAD", "AUD", "JPY", "SGD", "AED",
    "CNY", "CHF", "MYR", "THB", "SAR", "QAR", "SEK", "NOK", "DKK", "NZD",
}


@dataclass
class ValidationIssue:
    error_code: str
    field_name: str
    expected_value: Optional[str]
    actual_value: Optional[str]
    description: str
    severity: str


@dataclass
class ValidationResult:
    status: str
    issues: List[ValidationIssue]


class FinancialValidator:
    """
    Deterministic financial validation engine.
    Never modifies original invoice fields to force math to reconcile.
    """

    ROUNDING_TOLERANCE = 0.05

    def validate_invoice(
        self,
        invoice: Invoice,
        db: Session,
        raw_text: str = "",
    ) -> ValidationResult:
        issues: List[ValidationIssue] = []

        # 1. Missing required invoice fields
        required_fields = [
            ("invoice_number", invoice.invoice_number),
            ("invoice_date", invoice.invoice_date),
            ("supplier_name", invoice.supplier_name),
            ("total", invoice.total),
        ]
        for fname, fval in required_fields:
            if fval is None or (isinstance(fval, str) and not fval.strip()):
                issues.append(
                    ValidationIssue(
                        error_code="MISSING_REQUIRED_FIELD",
                        field_name=fname,
                        expected_value="non-empty value",
                        actual_value="null",
                        description=f"Required invoice field '{fname}' is missing.",
                        severity=ValidationSeverity.ERROR.value,
                    )
                )

        # 2. Invalid or negative numeric values
        if invoice.subtotal is not None and invoice.subtotal < 0:
            issues.append(
                ValidationIssue(
                    error_code="NEGATIVE_NUMERIC_VALUE",
                    field_name="subtotal",
                    expected_value=">= 0",
                    actual_value=str(invoice.subtotal),
                    description=f"Subtotal cannot be negative ({invoice.subtotal}).",
                    severity=ValidationSeverity.ERROR.value,
                )
            )
        if invoice.tax is not None and invoice.tax < 0:
            issues.append(
                ValidationIssue(
                    error_code="NEGATIVE_NUMERIC_VALUE",
                    field_name="tax",
                    expected_value=">= 0",
                    actual_value=str(invoice.tax),
                    description=f"Tax cannot be negative ({invoice.tax}).",
                    severity=ValidationSeverity.ERROR.value,
                )
            )
        if invoice.total is not None and invoice.total <= 0:
            issues.append(
                ValidationIssue(
                    error_code="INVALID_TOTAL_AMOUNT",
                    field_name="total",
                    expected_value="> 0",
                    actual_value=str(invoice.total),
                    description=f"Invoice total must be greater than zero ({invoice.total}).",
                    severity=ValidationSeverity.ERROR.value,
                )
            )

        # 3. Verify subtotal + tax = total (within rounding tolerance)
        if invoice.subtotal is not None and invoice.tax is not None and invoice.total is not None:
            expected_total = round(invoice.subtotal + invoice.tax, 2)
            diff = abs(expected_total - invoice.total)
            if diff > self.ROUNDING_TOLERANCE:
                issues.append(
                    ValidationIssue(
                        error_code="TOTAL_MISMATCH",
                        field_name="total",
                        expected_value=f"{expected_total:.2f}",
                        actual_value=f"{invoice.total:.2f}",
                        description=(
                            f"Subtotal ({invoice.subtotal:.2f}) + Tax ({invoice.tax:.2f}) = "
                            f"{expected_total:.2f}, which differs from Total ({invoice.total:.2f}) by {diff:.2f}."
                        ),
                        severity=ValidationSeverity.ERROR.value,
                    )
                )
        elif invoice.subtotal is not None and invoice.tax is None and invoice.total is not None:
            if abs(invoice.subtotal - invoice.total) > self.ROUNDING_TOLERANCE:
                issues.append(
                    ValidationIssue(
                        error_code="MISSING_TAX_WITH_TOTAL_DIFF",
                        field_name="tax",
                        expected_value=f"{invoice.total - invoice.subtotal:.2f}",
                        actual_value="null",
                        description=(
                            f"Subtotal ({invoice.subtotal:.2f}) differs from Total ({invoice.total:.2f}) "
                            "but Tax is missing."
                        ),
                        severity=ValidationSeverity.WARNING.value,
                    )
                )

        # 4 & 5. Line item arithmetic checks
        line_sum = 0.0
        line_amounts_present = 0
        for idx, item in enumerate(invoice.line_items):
            if item.quantity is not None and item.quantity <= 0:
                issues.append(
                    ValidationIssue(
                        error_code="INVALID_LINE_QUANTITY",
                        field_name=f"line_items[{idx}].quantity",
                        expected_value="> 0",
                        actual_value=str(item.quantity),
                        description=f"Line item '{item.description}' has non-positive quantity ({item.quantity}).",
                        severity=ValidationSeverity.ERROR.value,
                    )
                )
            if item.unit_price is not None and item.unit_price < 0:
                issues.append(
                    ValidationIssue(
                        error_code="NEGATIVE_LINE_PRICE",
                        field_name=f"line_items[{idx}].unit_price",
                        expected_value=">= 0",
                        actual_value=str(item.unit_price),
                        description=f"Line item '{item.description}' has negative unit price ({item.unit_price}).",
                        severity=ValidationSeverity.ERROR.value,
                    )
                )
            if item.quantity is not None and item.unit_price is not None and item.amount is not None:
                expected_amt = round(item.quantity * item.unit_price, 2)
                if abs(expected_amt - item.amount) > self.ROUNDING_TOLERANCE:
                    issues.append(
                        ValidationIssue(
                            error_code="LINE_ITEM_CALCULATION_MISMATCH",
                            field_name=f"line_items[{idx}].amount",
                            expected_value=f"{expected_amt:.2f}",
                            actual_value=f"{item.amount:.2f}",
                            description=(
                                f"Line item '{item.description}': {item.quantity} × {item.unit_price:.2f} = "
                                f"{expected_amt:.2f}, does not match line amount {item.amount:.2f}."
                            ),
                            severity=ValidationSeverity.ERROR.value,
                        )
                    )
            if item.amount is not None:
                line_sum += item.amount
                line_amounts_present += 1

        if line_amounts_present > 0 and invoice.subtotal is not None:
            line_sum_rounded = round(line_sum, 2)
            if abs(line_sum_rounded - invoice.subtotal) > self.ROUNDING_TOLERANCE:
                issues.append(
                    ValidationIssue(
                        error_code="SUBTOTAL_LINE_ITEMS_MISMATCH",
                        field_name="subtotal",
                        expected_value=f"{line_sum_rounded:.2f}",
                        actual_value=f"{invoice.subtotal:.2f}",
                        description=(
                            f"Sum of line item amounts ({line_sum_rounded:.2f}) does not match "
                            f"invoice subtotal ({invoice.subtotal:.2f})."
                        ),
                        severity=ValidationSeverity.ERROR.value,
                    )
                )

        # 6. Duplicate invoice detection across other invoice documents
        # Note: Reconciliation ledgers (.xlsx, .xls, .csv) are excluded when checking PDF/image duplicates
        # so uploading an AP ledger for cross-verification does not falsely flag the primary PDF as a duplicate.
        from app.models.models import Document

        curr_doc = db.query(Document).filter(Document.id == invoice.document_id).first()
        curr_is_ledger = bool(curr_doc and curr_doc.file_extension in {".xlsx", ".xls", ".csv"})

        if invoice.invoice_number and invoice.supplier_name and not curr_is_ledger:
            duplicates = (
                db.query(Invoice)
                .join(Document, Invoice.document_id == Document.id)
                .filter(
                    Invoice.id != invoice.id,
                    Invoice.document_id != invoice.document_id,
                    Invoice.invoice_number == invoice.invoice_number,
                    Invoice.supplier_name == invoice.supplier_name,
                    ~Document.file_extension.in_([".xlsx", ".xls", ".csv"]),
                )
                .all()
            )
            if duplicates:
                dup_doc_ids = ", ".join(d.document_id[:8] for d in duplicates[:3])
                issues.append(
                    ValidationIssue(
                        error_code="DUPLICATE_INVOICE",
                        field_name="invoice_number",
                        expected_value="unique invoice per supplier",
                        actual_value=f"{invoice.invoice_number} ({invoice.supplier_name})",
                        description=(
                            f"Duplicate invoice detected: {invoice.invoice_number} from '{invoice.supplier_name}' "
                            f"already exists in document(s): {dup_doc_ids}."
                        ),
                        severity=ValidationSeverity.ERROR.value,
                    )
                )
        elif invoice.supplier_name and invoice.invoice_date and invoice.total is not None and not curr_is_ledger:
            near_dups = (
                db.query(Invoice)
                .join(Document, Invoice.document_id == Document.id)
                .filter(
                    Invoice.id != invoice.id,
                    Invoice.document_id != invoice.document_id,
                    Invoice.supplier_name == invoice.supplier_name,
                    Invoice.invoice_date == invoice.invoice_date,
                    Invoice.total == invoice.total,
                    ~Document.file_extension.in_([".xlsx", ".xls", ".csv"]),
                )
                .all()
            )
            if near_dups:
                issues.append(
                    ValidationIssue(
                        error_code="POTENTIAL_DUPLICATE_INVOICE",
                        field_name="total",
                        expected_value="unique supplier/date/total combination",
                        actual_value=f"{invoice.supplier_name} | {invoice.invoice_date} | {invoice.total}",
                        description="Potential duplicate invoice with identical supplier, date, and total amount.",
                        severity=ValidationSeverity.WARNING.value,
                    )
                )

        # 7. Invoice date consistency
        if invoice.invoice_date:
            try:
                dt = datetime.strptime(invoice.invoice_date, "%Y-%m-%d")
                if dt.year < 2000 or dt.year > 2035:
                    issues.append(
                        ValidationIssue(
                            error_code="IMPLAUSIBLE_INVOICE_DATE",
                            field_name="invoice_date",
                            expected_value="year between 2000 and 2035",
                            actual_value=invoice.invoice_date,
                            description=f"Invoice date '{invoice.invoice_date}' is outside expected range.",
                            severity=ValidationSeverity.WARNING.value,
                        )
                    )
            except ValueError:
                issues.append(
                    ValidationIssue(
                        error_code="INVALID_DATE_FORMAT",
                        field_name="invoice_date",
                        expected_value="YYYY-MM-DD",
                        actual_value=invoice.invoice_date,
                        description=f"Invoice date '{invoice.invoice_date}' could not be normalized to ISO YYYY-MM-DD.",
                        severity=ValidationSeverity.WARNING.value,
                    )
                )

        # 8. Currency check and mismatch against document text
        if not invoice.currency:
            issues.append(
                ValidationIssue(
                    error_code="MISSING_CURRENCY",
                    field_name="currency",
                    expected_value="ISO-4217 code (e.g. BDT, USD, EUR)",
                    actual_value="null",
                    description="Invoice currency could not be determined.",
                    severity=ValidationSeverity.WARNING.value,
                )
            )
        else:
            curr = invoice.currency.upper().strip()
            if curr not in VALID_ISO_CURRENCIES:
                issues.append(
                    ValidationIssue(
                        error_code="INVALID_CURRENCY_CODE",
                        field_name="currency",
                        expected_value="valid ISO-4217 currency code",
                        actual_value=curr,
                        description=f"Unrecognized currency code '{curr}'.",
                        severity=ValidationSeverity.WARNING.value,
                    )
                )
            elif raw_text:
                found_currencies = set(re.findall(r"\b(BDT|USD|EUR|GBP|INR|CAD|AUD)\b", raw_text))
                if len(found_currencies) > 1 and curr in found_currencies:
                    others = sorted(found_currencies - {curr})
                    issues.append(
                        ValidationIssue(
                            error_code="CURRENCY_MISMATCH",
                            field_name="currency",
                            expected_value=curr,
                            actual_value=", ".join(sorted(found_currencies)),
                            description=f"Multiple currencies detected in document text ({curr} vs {', '.join(others)}).",
                            severity=ValidationSeverity.WARNING.value,
                        )
                    )

        # 9. Uncertain AI-extracted values & low confidence
        uncertain = set(invoice.uncertain_fields or [])
        confs = invoice.field_confidences or {}
        for fname, score in confs.items():
            if score is not None and 0.0 < score < 0.70:
                uncertain.add(fname)
        for fname in sorted(uncertain):
            issues.append(
                ValidationIssue(
                    error_code="UNCERTAIN_EXTRACTED_VALUE",
                    field_name=fname,
                    expected_value="confidence >= 0.70",
                    actual_value=str(confs.get(fname, "uncertain")),
                    description=f"Extracted field '{fname}' has low confidence or uncertain formatting and requires review.",
                    severity=ValidationSeverity.WARNING.value,
                )
            )

        # Determine final validation status
        has_critical = any(i.severity == ValidationSeverity.CRITICAL.value for i in issues)
        has_error = any(i.severity == ValidationSeverity.ERROR.value for i in issues)
        has_warning = any(i.severity == ValidationSeverity.WARNING.value for i in issues)

        if has_critical:
            status = ValidationStatus.FAILED.value
        elif has_error:
            status = ValidationStatus.NEEDS_REVIEW.value
        elif has_warning:
            status = ValidationStatus.WARNING.value
        else:
            status = ValidationStatus.VALID.value

        return ValidationResult(status=status, issues=issues)
