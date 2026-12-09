import re
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional, Tuple

from app.models.models import Document, Invoice
from app.schemas.schemas import ComparisonRecordMatch, FieldConflict


def _norm_str(val: Optional[str]) -> str:
    if not val:
        return ""
    return re.sub(r"[^a-z0-9]", "", val.lower())


def _str_similarity(a: Optional[str], b: Optional[str]) -> float:
    na, nb = _norm_str(a), _norm_str(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    return SequenceMatcher(None, na, nb).ratio()


def _num_equal(a: Optional[float], b: Optional[float], tol: float = 0.05) -> bool:
    if a is None or b is None:
        return False
    return abs(a - b) <= tol


class CrossDocumentComparator:
    """
    Compares extracted invoice records across PDF, Excel, and CSV documents.
    Enforces strict matching evidence before declaring two records related.
    """

    COMPARED_FIELDS = [
        ("invoice_number", "string"),
        ("invoice_date", "string"),
        ("supplier_name", "fuzzy_string"),
        ("customer_name", "fuzzy_string"),
        ("subtotal", "float"),
        ("tax", "float"),
        ("total", "float"),
        ("currency", "string"),
    ]

    def determine_comparison_type(self, source_doc: Document, ref_doc: Document) -> str:
        s_ext = source_doc.file_extension.lstrip(".").upper()
        r_ext = ref_doc.file_extension.lstrip(".").upper()
        if r_ext in {"XLSX", "XLS"}:
            r_label = "Excel"
        else:
            r_label = r_ext
        s_label = "Excel" if s_ext in {"XLSX", "XLS"} else s_ext
        return f"{s_label}-to-{r_label}"

    def _pair_evidence_score(self, src: Invoice, ref: Invoice) -> float:
        """
        Compute evidence score that src and ref describe the same invoice.
        Returns 0.0 if insufficient matching evidence exists.
        """
        inv_sim = _str_similarity(src.invoice_number, ref.invoice_number)
        sup_sim = _str_similarity(src.supplier_name, ref.supplier_name)

        # Strong anchor: exact normalized invoice number
        if src.invoice_number and ref.invoice_number and inv_sim == 1.0:
            # If both have supplier names and they are totally unrelated (< 0.35), be cautious
            if src.supplier_name and ref.supplier_name and sup_sim < 0.35:
                return 0.55
            return 0.95 if sup_sim >= 0.70 else 0.85

        # Secondary anchor: same supplier (>= 0.80) AND (same date or same total)
        if sup_sim >= 0.80:
            date_match = bool(src.invoice_date and ref.invoice_date and src.invoice_date == ref.invoice_date)
            total_match = _num_equal(src.total, ref.total, tol=1.0)
            if date_match and total_match:
                return 0.80
            if date_match or total_match:
                return 0.65

        return 0.0

    def _compare_pair(
        self, src: Invoice, ref: Invoice, confidence: float
    ) -> Tuple[ComparisonRecordMatch, List[FieldConflict]]:
        matched_fields: List[str] = []
        matching_values: Dict[str, Any] = {}
        conflicts: List[FieldConflict] = []

        for fname, ftype in self.COMPARED_FIELDS:
            s_val = getattr(src, fname)
            r_val = getattr(ref, fname)

            if s_val is None and r_val is None:
                continue

            if s_val is None or r_val is None:
                conflicts.append(
                    FieldConflict(
                        field_name=fname,
                        source_value=s_val,
                        reference_value=r_val,
                        severity="WARNING",
                        description=f"Field '{fname}' is present in one document ({s_val if s_val is not None else r_val}) and missing in the other.",
                    )
                )
                continue

            is_match = False
            if ftype == "float":
                is_match = _num_equal(float(s_val), float(r_val))
            elif ftype == "fuzzy_string":
                is_match = _str_similarity(str(s_val), str(r_val)) >= 0.85
            else:
                is_match = _norm_str(str(s_val)) == _norm_str(str(r_val))

            if is_match:
                matched_fields.append(fname)
                matching_values[fname] = s_val
            else:
                severity = "ERROR" if fname in {"invoice_number", "total", "subtotal", "tax", "currency"} else "WARNING"
                conflicts.append(
                    FieldConflict(
                        field_name=fname,
                        source_value=s_val,
                        reference_value=r_val,
                        severity=severity,
                        description=f"Mismatch in '{fname}': source='{s_val}' vs reference='{r_val}'.",
                    )
                )

        record_status = "MATCHED" if not conflicts else "CONFLICT"
        match_obj = ComparisonRecordMatch(
            source_invoice_id=src.id,
            reference_invoice_id=ref.id,
            invoice_number=src.invoice_number or ref.invoice_number,
            supplier_name=src.supplier_name or ref.supplier_name,
            match_confidence=round(confidence, 3),
            matched_fields=matched_fields,
            matching_values=matching_values,
            conflicting_values=conflicts,
            status=record_status,
        )
        return match_obj, conflicts

    def compare_documents(
        self, source_doc: Document, ref_doc: Document
    ) -> Dict[str, Any]:
        src_invoices: List[Invoice] = list(source_doc.invoices)
        ref_invoices: List[Invoice] = list(ref_doc.invoices)
        comparison_type = self.determine_comparison_type(source_doc, ref_doc)

        if not src_invoices or not ref_invoices:
            return {
                "comparison_type": comparison_type,
                "verification_status": "INSUFFICIENT_EVIDENCE",
                "match_score": 0.0,
                "matched_records": [],
                "conflicts": [],
                "summary": {
                    "reason": "One or both documents have no extracted invoice records.",
                    "source_invoice_count": len(src_invoices),
                    "reference_invoice_count": len(ref_invoices),
                    "matched_count": 0,
                    "conflict_count": 0,
                },
            }

        matched_records: List[ComparisonRecordMatch] = []
        all_conflicts: List[FieldConflict] = []
        used_refs: set[str] = set()

        for src in src_invoices:
            best_ref: Optional[Invoice] = None
            best_score = 0.0
            for ref in ref_invoices:
                if ref.id in used_refs and len(ref_invoices) > 1:
                    continue
                score = self._pair_evidence_score(src, ref)
                if score > best_score:
                    best_score = score
                    best_ref = ref

            if best_ref is not None and best_score >= 0.60:
                used_refs.add(best_ref.id)
                rec_match, rec_conflicts = self._compare_pair(src, best_ref, best_score)
                matched_records.append(rec_match)
                all_conflicts.extend(rec_conflicts)

        if not matched_records:
            return {
                "comparison_type": comparison_type,
                "verification_status": "INSUFFICIENT_EVIDENCE",
                "match_score": 0.0,
                "matched_records": [],
                "conflicts": [],
                "summary": {
                    "reason": "No invoice records shared sufficient matching evidence (invoice number or supplier + date/total).",
                    "source_invoice_count": len(src_invoices),
                    "reference_invoice_count": len(ref_invoices),
                    "matched_count": 0,
                    "conflict_count": 0,
                },
            }

        total_fields_checked = sum(
            len(r.matched_fields) + len(r.conflicting_values) for r in matched_records
        )
        total_matched_fields = sum(len(r.matched_fields) for r in matched_records)
        match_score = round(
            (total_matched_fields / total_fields_checked) if total_fields_checked > 0 else 0.0,
            4,
        )

        verification_status = "VERIFIED" if not all_conflicts else "DISCREPANCY_FOUND"
        return {
            "comparison_type": comparison_type,
            "verification_status": verification_status,
            "match_score": match_score,
            "matched_records": [r.model_dump() for r in matched_records],
            "conflicts": [c.model_dump() for c in all_conflicts],
            "summary": {
                "source_invoice_count": len(src_invoices),
                "reference_invoice_count": len(ref_invoices),
                "matched_count": len(matched_records),
                "conflict_count": len(all_conflicts),
                "matched_fields_total": total_matched_fields,
                "fields_compared_total": total_fields_checked,
            },
        }
