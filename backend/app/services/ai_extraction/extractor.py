import json
import logging
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from openai import OpenAI
from pydantic import ValidationError as PydanticValidationError

from app.core.config import get_settings
from app.schemas.schemas import EvidenceItem, ExtractedInvoicePayload, LineItemSchema
from app.services.document_processor.processor import ExtractedSegment, ProcessedDocumentContent

logger = logging.getLogger("doc_intel.ai_extraction")


@dataclass
class ExtractionOutcome:
    payload: ExtractedInvoicePayload
    provider: str  # "openai" | "openai_compatible" | "rule_based_fallback" | "spreadsheet_mapper"
    model: Optional[str]
    raw_response: Optional[dict]
    sheet_name: Optional[str] = None
    row_reference: Optional[str] = None


def _parse_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip()
    if not s:
        return None
    # Remove currency symbols and commas
    cleaned = re.sub(r"[^\d.\-]", "", s.replace(",", ""))
    if not cleaned or cleaned in {"-", "."}:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def _normalize_date(raw: Optional[str]) -> Tuple[Optional[str], bool]:
    """Normalize date to YYYY-MM-DD if unambiguous; return (value, is_uncertain)."""
    if not raw:
        return None, False
    s = str(raw).strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d-%m-%Y", "%d/%m/%Y", "%m/%d/%Y", "%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y"):
        try:
            dt = datetime.strptime(s, fmt)
            return dt.strftime("%Y-%m-%d"), False
        except ValueError:
            continue
    return s, True


class BaseExtractionProvider(ABC):
    @abstractmethod
    def extract(
        self, document_text: str, filename: str, total_pages: int
    ) -> Tuple[ExtractedInvoicePayload, Optional[dict], Optional[str]]:
        raise NotImplementedError


class OpenAIExtractionProvider(BaseExtractionProvider):
    """Configurable OpenAI / OpenAI-compatible structured JSON extraction provider."""

    def __init__(self, api_key: str, base_url: str, model: str, max_retries: int = 2, timeout: int = 60):
        self.client = OpenAI(api_key=api_key, base_url=base_url, timeout=timeout)
        self.model = model
        self.max_retries = max_retries
        self.prompts_dir = Path(get_settings().PROMPTS_DIR)

    def _load_prompt(self, name: str, fallback: str) -> str:
        path = self.prompts_dir / name
        if path.is_file():
            return path.read_text(encoding="utf-8")
        return fallback

    def extract(
        self, document_text: str, filename: str, total_pages: int
    ) -> Tuple[ExtractedInvoicePayload, Optional[dict], Optional[str]]:
        system_prompt = self._load_prompt(
            "invoice_extraction_system.md",
            "Extract invoice fields strictly as JSON matching ExtractedInvoicePayload. Return null for missing values.",
        )
        user_template = self._load_prompt(
            "invoice_extraction_user.md",
            "Filename: {{filename}}\nPages: {{total_pages}}\n\n{{document_text}}",
        )
        # Bound text length for very large multi-page PDFs while preserving first and last pages (totals often at end)
        bounded_text = document_text
        if len(bounded_text) > 45000:
            bounded_text = (
                bounded_text[:28000]
                + "\n\n[... MIDDLE PAGES TRUNCATED FOR LLM CONTEXT LIMIT ...]\n\n"
                + bounded_text[-15000:]
            )

        user_prompt = (
            user_template.replace("{{filename}}", filename)
            .replace("{{total_pages}}", str(total_pages))
            .replace("{{document_text}}", bounded_text)
        )

        messages: List[Dict[str, str]] = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

        last_error: Optional[str] = None
        for attempt in range(self.max_retries + 1):
            try:
                response = self.client.chat.completions.create(
                    model=self.model,
                    messages=messages,
                    temperature=0.0,
                    response_format={"type": "json_object"},
                )
                content = (response.choices[0].message.content or "").strip()
                # Strip accidental markdown fences
                content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content, flags=re.DOTALL).strip()
                raw_json = json.loads(content)
                payload = ExtractedInvoicePayload.model_validate(raw_json)
                return payload, raw_json, self.model
            except (json.JSONDecodeError, PydanticValidationError) as exc:
                last_error = str(exc)
                logger.warning(
                    "Invalid JSON/schema from LLM on attempt %d/%d for %s: %s",
                    attempt + 1,
                    self.max_retries + 1,
                    filename,
                    last_error,
                )
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            f"Your previous JSON failed schema validation with error: {last_error}. "
                            "Return ONLY valid JSON matching the schema. Do not invent missing values; use null."
                        ),
                    }
                )
            except Exception as exc:
                raise RuntimeError(f"LLM API request failed: {exc}") from exc

        raise ValueError(f"LLM failed to produce valid schema after retries: {last_error}")


class RuleBasedExtractionProvider(BaseExtractionProvider):
    """
    Deterministic regex/heuristic fallback extractor when no LLM API key is configured.
    Clearly labeled as `rule_based_fallback`—not equivalent to AI extraction.
    """

    CURRENCY_CODES = ("BDT", "USD", "EUR", "GBP", "INR", "CAD", "AUD", "JPY", "SGD", "AED")

    def extract(
        self, document_text: str, filename: str, total_pages: int
    ) -> Tuple[ExtractedInvoicePayload, Optional[dict], Optional[str]]:
        lines = [ln.strip() for ln in document_text.splitlines() if ln.strip()]
        uncertain: List[str] = []
        confidences: Dict[str, float] = {}
        evidence: Dict[str, Optional[EvidenceItem]] = {}

        def find_page_for_snippet(snippet: str) -> Optional[int]:
            idx = document_text.find(snippet)
            if idx == -1:
                return 1
            preceding = document_text[:idx]
            matches = re.findall(r"\[Page\s+(\d+)\]", preceding)
            return int(matches[-1]) if matches else 1

        def match_field(patterns: List[str], field_name: str, default_conf: float = 0.82) -> Optional[str]:
            for pat in patterns:
                m = re.search(pat, document_text, re.IGNORECASE | re.MULTILINE)
                if m:
                    val = m.group(1).strip().strip(":").strip()
                    if val:
                        confidences[field_name] = default_conf
                        snippet = m.group(0).strip()[:160]
                        evidence[field_name] = EvidenceItem(
                            page=find_page_for_snippet(snippet), snippet=snippet
                        )
                        return val
            confidences[field_name] = 0.0
            return None

        invoice_number = match_field(
            [
                r"(?:Invoice\s*(?:No\.?|Number|#)|Inv\s*(?:No\.?|#))\s*[:\-]?\s*([A-Z0-9][A-Z0-9\-/]{2,})",
                r"\b(INV[-/]\d{2,4}[-/]\d{1,6})\b",
            ],
            "invoice_number",
            0.85,
        )

        raw_date = match_field(
            [
                r"(?:Invoice\s*Date|Date\s*of\s*Issue|Dated?)\s*[:\-]?\s*([0-9]{4}[-/][0-9]{1,2}[-/][0-9]{1,2}|[0-9]{1,2}[-/][0-9]{1,2}[-/][0-9]{2,4}|[A-Za-z]{3,9}\s+\d{1,2},?\s+\d{4}|\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4})",
            ],
            "invoice_date",
            0.80,
        )
        invoice_date, date_uncertain = _normalize_date(raw_date)
        if date_uncertain:
            uncertain.append("invoice_date")
            confidences["invoice_date"] = 0.55

        supplier_name = match_field(
            [
                r"(?:Supplier|Vendor|Seller|From|Billed\s*By)\s*(?:Name)?\s*[:\-]\s*([^\n|]{2,80})",
            ],
            "supplier_name",
            0.80,
        )
        # Fallback: first prominent company line if "INVOICE" appears near top
        if not supplier_name and lines:
            for ln in lines[:5]:
                if (
                    not re.search(r"^(?:invoice|tax\s*invoice|bill\s*to|customer|date|page|\[page)", ln, re.I)
                    and len(ln) >= 3
                    and re.search(r"(?:Ltd|Limited|Inc|Corp|LLC|Pvt|Co\.|Solutions|Technologies|Enterprises)", ln, re.I)
                ):
                    supplier_name = ln[:100]
                    confidences["supplier_name"] = 0.65
                    uncertain.append("supplier_name")
                    evidence["supplier_name"] = EvidenceItem(page=1, snippet=ln[:120])
                    break

        customer_name = match_field(
            [
                r"(?:Customer|Buyer|Bill\s*To|Billed\s*To|Client|Ship\s*To)\s*(?:Name)?\s*[:\-]\s*([^\n|]{2,80})",
            ],
            "customer_name",
            0.78,
        )

        # Currency
        currency = match_field(
            [
                r"(?:Currency)\s*[:\-]\s*([A-Z]{3})\b",
                r"\b(BDT|USD|EUR|GBP|INR|CAD|AUD|SGD|AED)\b",
            ],
            "currency",
            0.85,
        )
        if not currency:
            if "$" in document_text:
                currency = "USD"
                confidences["currency"] = 0.60
                uncertain.append("currency")
            elif "€" in document_text:
                currency = "EUR"
                confidences["currency"] = 0.60
                uncertain.append("currency")
            elif "£" in document_text:
                currency = "GBP"
                confidences["currency"] = 0.60
                uncertain.append("currency")
            elif "৳" in document_text:
                currency = "BDT"
                confidences["currency"] = 0.70

        def match_amount(patterns: List[str], field_name: str) -> Optional[float]:
            raw_val = match_field(patterns, field_name, 0.82)
            if raw_val is None:
                return None
            num = _parse_float(raw_val)
            if num is None:
                uncertain.append(field_name)
                confidences[field_name] = 0.40
            return num

        subtotal = match_amount(
            [r"(?:Sub\s*-?\s*Total|Taxable\s*Amount|Net\s*Amount)\s*[:\-]?\s*(?:[A-Z]{3}|[$€£৳])?\s*([\d,]+(?:\.\d{1,4})?)"],
            "subtotal",
        )
        tax = match_amount(
            [r"(?:Tax|VAT|GST|Sales\s*Tax)(?:\s*\(\s*\d+(?:\.\d+)?%\s*\))?\s*[:\-]?\s*(?:[A-Z]{3}|[$€£৳])?\s*([\d,]+(?:\.\d{1,4})?)"],
            "tax",
        )
        total = match_amount(
            [r"(?:Grand\s*Total|Total\s*Amount|Amount\s*Due|Balance\s*Due|Invoice\s*Total|^Total)\s*[:\-]?\s*(?:[A-Z]{3}|[$€£৳])?\s*([\d,]+(?:\.\d{1,4})?)"],
            "total",
        )

        # Extract line items from tabular lines: Description | Qty | Unit Price | Amount (or whitespace separated)
        line_items: List[LineItemSchema] = []
        current_page = 1
        line_pattern_pipe = re.compile(
            r"^(?:\d+\s*\|\s*)?(.+?)\s*\|\s*([\d,.]+)\s*\|\s*(?:[A-Z]{3}|[$€£৳])?\s*([\d,.]+)\s*\|\s*(?:[A-Z]{3}|[$€£৳])?\s*([\d,.]+)$"
        )
        line_pattern_space = re.compile(
            r"^(?:\d+[.)]?\s+)?([A-Za-z][A-Za-z0-9\s\-/&(),]{2,60}?)\s{2,}([\d,.]+)\s+(?:[A-Z]{3}|[$€£৳])?\s*([\d,.]+)\s+(?:[A-Z]{3}|[$€£৳])?\s*([\d,.]+)$"
        )
        for ln in lines:
            page_m = re.match(r"\[Page\s+(\d+)\]", ln)
            if page_m:
                current_page = int(page_m.group(1))
                continue
            if re.search(r"^(?:description|item|qty|quantity|subtotal|tax|vat|total|grand\s*total)", ln, re.I):
                continue
            m = line_pattern_pipe.match(ln) or line_pattern_space.match(ln)
            if m:
                desc = m.group(1).strip()
                qty = _parse_float(m.group(2))
                unit_p = _parse_float(m.group(3))
                amt = _parse_float(m.group(4))
                if desc and (qty is not None or amt is not None):
                    line_items.append(
                        LineItemSchema(
                            description=desc,
                            quantity=qty,
                            unit_price=unit_p,
                            amount=amt,
                            page_number=current_page,
                        )
                    )

        confidences["line_items"] = 0.80 if line_items else 0.0

        payload = ExtractedInvoicePayload(
            invoice_number=invoice_number,
            invoice_date=invoice_date,
            supplier_name=supplier_name,
            customer_name=customer_name,
            subtotal=subtotal,
            tax=tax,
            total=total,
            currency=currency.upper() if currency else None,
            line_items=line_items,
            field_confidences=confidences,
            evidence=evidence,
            uncertain_fields=sorted(set(uncertain)),
        )
        return payload, payload.model_dump(), "rule-based-v1"


class AIExtractionService:
    """
    Facade over configurable AI extraction providers and structured spreadsheet mappers.
    Supports OpenAI, OpenAI-compatible APIs, and clearly-labeled rule-based fallback.
    """

    def __init__(self):
        self.settings = get_settings()
        self.fallback_provider = RuleBasedExtractionProvider()
        self._llm_provider: Optional[OpenAIExtractionProvider] = None
        if (
            self.settings.AI_PROVIDER in {"openai", "openai_compatible"}
            and self.settings.OPENAI_API_KEY.strip()
        ):
            self._llm_provider = OpenAIExtractionProvider(
                api_key=self.settings.OPENAI_API_KEY.strip(),
                base_url=self.settings.OPENAI_BASE_URL.strip(),
                model=self.settings.OPENAI_MODEL.strip(),
                max_retries=self.settings.AI_MAX_RETRIES,
                timeout=self.settings.AI_TIMEOUT_SECONDS,
            )

    @property
    def is_llm_configured(self) -> bool:
        return self._llm_provider is not None

    def extract_from_processed_content(
        self, content: ProcessedDocumentContent, filename: str
    ) -> List[ExtractionOutcome]:
        # Handle tabular Excel / CSV files directly when columns represent invoice rows
        if content.extraction_method.startswith(("excel_", "csv_")):
            spreadsheet_outcomes = self._extract_from_spreadsheets(content, filename)
            if spreadsheet_outcomes:
                return spreadsheet_outcomes

        # Concatenate pages with explicit [Page N] markers for evidence tracking
        combined_text = "\n\n".join(
            f"[Page {seg.page_number}]\n{seg.raw_text}" for seg in content.segments if seg.raw_text.strip()
        )
        if not combined_text.strip():
            empty_payload = ExtractedInvoicePayload(uncertain_fields=["all"])
            return [
                ExtractionOutcome(
                    payload=empty_payload,
                    provider="rule_based_fallback",
                    model="none",
                    raw_response=None,
                )
            ]

        if self._llm_provider is not None:
            try:
                payload, raw_resp, model = self._llm_provider.extract(
                    combined_text, filename, content.page_count
                )
                return [
                    ExtractionOutcome(
                        payload=payload,
                        provider=self.settings.AI_PROVIDER,
                        model=model,
                        raw_response=raw_resp,
                    )
                ]
            except Exception as exc:
                logger.error("LLM extraction failed for %s (%s). Falling back to rule-based extractor.", filename, exc)

        payload, raw_resp, model = self.fallback_provider.extract(
            combined_text, filename, content.page_count
        )
        return [
            ExtractionOutcome(
                payload=payload,
                provider="rule_based_fallback",
                model=model,
                raw_response=raw_resp,
            )
        ]

    def _extract_from_spreadsheets(
        self, content: ProcessedDocumentContent, filename: str
    ) -> List[ExtractionOutcome]:
        outcomes: List[ExtractionOutcome] = []
        for seg in content.segments:
            if seg.headers and seg.rows and self._has_invoice_columns(seg.headers):
                outcomes.extend(self._map_tabular_segment(seg))
            else:
                # Key-value form sheet: use LLM or rule-based extractor on the sheet text
                if self._llm_provider is not None:
                    try:
                        payload, raw_resp, model = self._llm_provider.extract(
                            seg.raw_text, f"{filename}#{seg.sheet_name}", 1
                        )
                        outcomes.append(
                            ExtractionOutcome(
                                payload=payload,
                                provider=self.settings.AI_PROVIDER,
                                model=model,
                                raw_response=raw_resp,
                                sheet_name=seg.sheet_name,
                            )
                        )
                        continue
                    except Exception:
                        pass
                payload, raw_resp, model = self.fallback_provider.extract(
                    seg.raw_text, f"{filename}#{seg.sheet_name}", 1
                )
                outcomes.append(
                    ExtractionOutcome(
                        payload=payload,
                        provider="rule_based_fallback",
                        model=model,
                        raw_response=raw_resp,
                        sheet_name=seg.sheet_name,
                    )
                )
        return outcomes

    @staticmethod
    def _normalize_col(name: str) -> str:
        return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")

    def _has_invoice_columns(self, headers: List[str]) -> bool:
        norm = {self._normalize_col(h) for h in headers}
        invoice_keys = {
            "invoice_number", "invoice_no", "inv_no", "invoice_id", "invoice",
            "supplier", "supplier_name", "vendor", "total", "total_amount", "amount",
        }
        return len(norm & invoice_keys) >= 2

    def _map_tabular_segment(self, seg: ExtractedSegment) -> List[ExtractionOutcome]:
        col_map = {self._normalize_col(h): h for h in seg.headers}

        def pick(row: dict, *candidates: str) -> Any:
            for c in candidates:
                if c in col_map and row.get(col_map[c]) is not None:
                    return row.get(col_map[c])
            return None

        # Group rows by invoice_number when multiple rows belong to the same invoice
        grouped: Dict[str, List[Tuple[int, dict]]] = {}
        standalone_idx = 0
        for row_num, row in zip(seg.row_numbers, seg.rows):
            inv_no = pick(row, "invoice_number", "invoice_no", "inv_no", "invoice_id", "invoice")
            key = str(inv_no).strip() if inv_no else f"__ROW_{standalone_idx}"
            if not inv_no:
                standalone_idx += 1
            grouped.setdefault(key, []).append((row_num, row))

        outcomes: List[ExtractionOutcome] = []
        for key, group_rows in grouped.items():
            first_row_num, first_row = group_rows[0]
            last_row_num, _ = group_rows[-1]
            row_ref = (
                f"Row {first_row_num}"
                if first_row_num == last_row_num
                else f"Rows {first_row_num}-{last_row_num}"
            )

            inv_no = None if key.startswith("__ROW_") else key
            raw_date = pick(first_row, "invoice_date", "date", "inv_date", "issue_date")
            norm_date, date_uncertain = _normalize_date(str(raw_date) if raw_date is not None else None)
            supplier = pick(first_row, "supplier_name", "supplier", "vendor", "vendor_name", "seller")
            customer = pick(first_row, "customer_name", "customer", "buyer", "client", "bill_to")
            currency = pick(first_row, "currency", "curr", "ccy")
            subtotal = _parse_float(pick(first_row, "subtotal", "sub_total", "net_amount"))
            tax = _parse_float(pick(first_row, "tax", "vat", "gst", "tax_amount"))
            total = _parse_float(pick(first_row, "total", "total_amount", "grand_total", "amount_due"))

            line_items: List[LineItemSchema] = []
            for r_num, r in group_rows:
                desc = pick(r, "description", "item_description", "item", "product", "service")
                qty = _parse_float(pick(r, "quantity", "qty"))
                unit_p = _parse_float(pick(r, "unit_price", "price", "rate"))
                amt = _parse_float(pick(r, "line_amount", "item_amount", "amount", "line_total"))
                if desc is not None or qty is not None or unit_p is not None or amt is not None:
                    line_items.append(
                        LineItemSchema(
                            description=str(desc or "Line item"),
                            quantity=qty,
                            unit_price=unit_p,
                            amount=amt,
                            page_number=seg.page_number,
                        )
                    )

            uncertain = ["invoice_date"] if date_uncertain else []
            payload = ExtractedInvoicePayload(
                invoice_number=str(inv_no) if inv_no else None,
                invoice_date=norm_date,
                supplier_name=str(supplier) if supplier else None,
                customer_name=str(customer) if customer else None,
                subtotal=subtotal,
                tax=tax,
                total=total,
                currency=str(currency).upper() if currency else None,
                line_items=line_items,
                field_confidences={
                    "invoice_number": 0.98 if inv_no else 0.0,
                    "invoice_date": 0.60 if date_uncertain else (0.98 if norm_date else 0.0),
                    "supplier_name": 0.98 if supplier else 0.0,
                    "customer_name": 0.98 if customer else 0.0,
                    "subtotal": 0.98 if subtotal is not None else 0.0,
                    "tax": 0.98 if tax is not None else 0.0,
                    "total": 0.98 if total is not None else 0.0,
                    "currency": 0.98 if currency else 0.0,
                    "line_items": 0.98 if line_items else 0.0,
                },
                evidence={
                    "invoice_number": EvidenceItem(
                        page=seg.page_number,
                        snippet=f"{seg.sheet_name} {row_ref}: {inv_no}",
                    )
                    if inv_no
                    else None
                },
                uncertain_fields=uncertain,
            )
            outcomes.append(
                ExtractionOutcome(
                    payload=payload,
                    provider="spreadsheet_mapper",
                    model="deterministic-column-mapper",
                    raw_response={"sheet": seg.sheet_name, "row_ref": row_ref, "rows": [r for _, r in group_rows]},
                    sheet_name=seg.sheet_name,
                    row_reference=row_ref,
                )
            )
        return outcomes

    def generate_embedding(self, text: str) -> Optional[List[float]]:
        if not self._llm_provider or not text.strip():
            return None
        try:
            resp = self._llm_provider.client.embeddings.create(
                model=self.settings.OPENAI_EMBEDDING_MODEL,
                input=text[:8000],
            )
            return list(resp.data[0].embedding)
        except Exception as exc:
            logger.warning("Embedding generation failed: %s", exc)
            return None
