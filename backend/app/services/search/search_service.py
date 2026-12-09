import json
import logging
import math
import re
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.models import Document, Invoice
from app.schemas.schemas import SearchResultItem
from app.services.ai_extraction.extractor import AIExtractionService

logger = logging.getLogger("doc_intel.search")


def _cosine_similarity(a: List[float], b: List[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


class SearchService:
    """
    Keyword search, advanced filtering, and semantic search (embeddings + NL query parser when OpenAI is configured).
    When semantic embeddings are unavailable, explicitly runs and labels search as keyword search.
    """

    def __init__(self):
        self.ai_service = AIExtractionService()
        self.settings = get_settings()

    def _parse_nl_heuristics(self, query: str) -> Dict[str, Any]:
        """Lightweight rule parser for natural-language filter hints (e.g. 'above 10000 BDT')."""
        parsed: Dict[str, Any] = {}
        above_m = re.search(
            r"(?:above|over|greater\s+than|more\s+than|>|>=)\s*(?:[A-Z]{3}\s*)?([\d,]+(?:\.\d+)?)\s*(BDT|USD|EUR|GBP|INR)?",
            query,
            re.IGNORECASE,
        )
        if above_m:
            parsed["min_amount"] = float(above_m.group(1).replace(",", ""))
            if above_m.group(2):
                parsed["currency"] = above_m.group(2).upper()

        below_m = re.search(
            r"(?:below|under|less\s+than|<|<=)\s*(?:[A-Z]{3}\s*)?([\d,]+(?:\.\d+)?)\s*(BDT|USD|EUR|GBP|INR)?",
            query,
            re.IGNORECASE,
        )
        if below_m:
            parsed["max_amount"] = float(below_m.group(1).replace(",", ""))
            if below_m.group(2) and "currency" not in parsed:
                parsed["currency"] = below_m.group(2).upper()

        curr_m = re.search(r"\b(BDT|USD|EUR|GBP|INR|CAD|AUD)\b", query)
        if curr_m and "currency" not in parsed:
            parsed["currency"] = curr_m.group(1)

        from_m = re.search(
            r"(?:from|supplier|vendor)\s+([A-Z][A-Za-z0-9\s&.,-]{2,40}?)(?:\s+(?:with|above|over|below|under|in|dated|$))",
            query,
        )
        if from_m:
            parsed["supplier_name"] = from_m.group(1).strip()
        return parsed

    def _parse_nl_with_llm(self, query: str) -> Dict[str, Any]:
        if not self.ai_service.is_llm_configured or not self.ai_service._llm_provider:
            return {}
        try:
            resp = self.ai_service._llm_provider.client.chat.completions.create(
                model=self.settings.OPENAI_MODEL,
                temperature=0.0,
                response_format={"type": "json_object"},
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "Translate the user's invoice search query into JSON filters: "
                            "{keywords:[str], supplier_name:str|null, customer_name:str|null, "
                            "currency:str|null, min_amount:float|null, max_amount:float|null, "
                            "date_from:str|null, date_to:str|null, validation_status:str|null}."
                        ),
                    },
                    {"role": "user", "content": query},
                ],
            )
            return json.loads(resp.choices[0].message.content or "{}")
        except Exception as exc:
            logger.warning("LLM NL query parsing failed, using heuristic keyword search: %s", exc)
            return {}

    def search(
        self,
        db: Session,
        q: Optional[str] = None,
        mode: str = "keyword",
        processing_status: Optional[str] = None,
        validation_status: Optional[str] = None,
        supplier: Optional[str] = None,
        currency: Optional[str] = None,
        file_type: Optional[str] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        min_amount: Optional[float] = None,
        max_amount: Optional[float] = None,
        limit: int = 50,
    ) -> Tuple[List[SearchResultItem], str, bool, Dict[str, Any]]:
        semantic_configured = self.ai_service.is_llm_configured
        parsed_filters: Dict[str, Any] = {}

        effective_mode = "keyword"
        query_embedding: Optional[List[float]] = None

        if mode == "semantic" and q and q.strip():
            if semantic_configured:
                effective_mode = "semantic_hybrid"
                llm_parsed = self._parse_nl_with_llm(q)
                parsed_filters.update({k: v for k, v in llm_parsed.items() if v is not None})
                query_embedding = self.ai_service.generate_embedding(q)
            else:
                # Explicitly fall back to keyword search & label clearly
                effective_mode = "keyword"
                parsed_filters = self._parse_nl_heuristics(q)

        # Merge explicit filters with parsed NL filters (explicit filters take precedence)
        eff_supplier = supplier or parsed_filters.get("supplier_name")
        eff_currency = currency or parsed_filters.get("currency")
        eff_val_status = validation_status or parsed_filters.get("validation_status")
        eff_date_from = date_from or parsed_filters.get("date_from")
        eff_date_to = date_to or parsed_filters.get("date_to")
        eff_min = min_amount if min_amount is not None else parsed_filters.get("min_amount")
        eff_max = max_amount if max_amount is not None else parsed_filters.get("max_amount")

        query = db.query(Invoice, Document).join(Document, Invoice.document_id == Document.id)

        if processing_status:
            query = query.filter(Document.processing_status == processing_status)
        if eff_val_status:
            query = query.filter(Document.validation_status == eff_val_status)
        if eff_supplier:
            query = query.filter(func.lower(Invoice.supplier_name).contains(eff_supplier.lower()))
        if eff_currency:
            query = query.filter(func.upper(Invoice.currency) == eff_currency.upper())
        if file_type:
            ft = file_type.lower() if file_type.startswith(".") else f".{file_type.lower()}"
            query = query.filter(Document.file_extension == ft)
        if eff_date_from:
            query = query.filter(Invoice.invoice_date >= eff_date_from)
        if eff_date_to:
            query = query.filter(Invoice.invoice_date <= eff_date_to)
        if eff_min is not None:
            query = query.filter(Invoice.total >= eff_min)
        if eff_max is not None:
            query = query.filter(Invoice.total <= eff_max)

        # Keyword matching when in keyword mode (or when NL query didn't extract structured filters)
        if q and q.strip() and effective_mode == "keyword":
            terms = parsed_filters.get("keywords") or [
                t for t in re.split(r"\s+", q.strip()) if len(t) >= 2 and t.lower() not in {
                    "find", "invoices", "invoice", "from", "with", "above", "over", "below",
                    "under", "amount", "total", "the", "and", "for", "show", "all",
                }
            ]
            # If user passed a direct search string like INV-2026-001 or ABC Limited
            if not parsed_filters and q.strip():
                like_q = q.strip().lower()
                query = query.filter(
                    or_(
                        func.lower(Invoice.invoice_number).contains(like_q),
                        func.lower(Invoice.supplier_name).contains(like_q),
                        func.lower(Invoice.customer_name).contains(like_q),
                        func.lower(Invoice.invoice_date).contains(like_q),
                        func.lower(Invoice.currency).contains(like_q),
                        func.lower(Document.original_filename).contains(like_q),
                    )
                )
            elif terms and not eff_supplier:
                # Filter by remaining terms if no supplier was extracted
                term_clauses = []
                for term in terms[:5]:
                    lt = term.lower()
                    term_clauses.append(
                        or_(
                            func.lower(Invoice.invoice_number).contains(lt),
                            func.lower(Invoice.supplier_name).contains(lt),
                            func.lower(Invoice.customer_name).contains(lt),
                            func.lower(Document.original_filename).contains(lt),
                        )
                    )
                if term_clauses:
                    query = query.filter(or_(*term_clauses))

        rows = query.order_by(Document.created_at.desc()).limit(max(limit, 200)).all()

        results: List[SearchResultItem] = []
        for inv, doc in rows:
            score = 1.0
            if effective_mode == "semantic_hybrid" and query_embedding and inv.embedding_vector:
                score = round(max(0.0, _cosine_similarity(query_embedding, inv.embedding_vector)), 4)
            results.append(
                SearchResultItem(
                    invoice_id=inv.id,
                    document_id=doc.id,
                    original_filename=doc.original_filename,
                    file_extension=doc.file_extension,
                    processing_status=doc.processing_status,
                    validation_status=doc.validation_status,
                    invoice_number=inv.invoice_number,
                    invoice_date=inv.invoice_date,
                    supplier_name=inv.supplier_name,
                    customer_name=inv.customer_name,
                    subtotal=inv.subtotal,
                    tax=inv.tax,
                    total=inv.total,
                    currency=inv.currency,
                    relevance_score=score,
                    search_mode=effective_mode,
                )
            )

        if effective_mode == "semantic_hybrid":
            results.sort(key=lambda r: r.relevance_score, reverse=True)

        return results[:limit], effective_mode, semantic_configured, parsed_filters
