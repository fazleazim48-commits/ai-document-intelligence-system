import logging
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

import openpyxl
import pandas as pd

logger = logging.getLogger("doc_intel.spreadsheet")


@dataclass
class SheetExtraction:
    sheet_name: str
    raw_text: str
    headers: List[str]
    rows: List[Dict[str, Any]] = field(default_factory=list)
    row_numbers: List[int] = field(default_factory=list)


class SpreadsheetProcessor:
    """
    Processes XLSX, XLS, and CSV files.
    Preserves worksheet names, row numbers, and handles missing cells and mixed formatting.
    """

    @staticmethod
    def _clean_cell(val: Any) -> Any:
        if val is None:
            return None
        if isinstance(val, float) and (math.isnan(val) or math.isinf(val)):
            return None
        if hasattr(val, "isoformat"):
            return val.isoformat()[:10]
        s = str(val).strip()
        return s if s != "" and s.lower() not in {"nan", "none", "nat"} else None

    def process_csv(self, file_path: Path) -> List[SheetExtraction]:
        try:
            df = None
            for enc in ("utf-8-sig", "utf-8", "latin-1"):
                try:
                    df = pd.read_csv(file_path, encoding=enc, dtype=object)
                    break
                except UnicodeDecodeError:
                    continue
            if df is None:
                raise ValueError("Unable to decode CSV encoding.")
        except Exception as exc:
            raise ValueError(f"Corrupted or invalid CSV file '{file_path.name}': {exc}") from exc

        return [self._dataframe_to_sheet("CSV", df)]

    def process_excel(self, file_path: Path, ext: str) -> List[SheetExtraction]:
        sheets: List[SheetExtraction] = []
        if ext == ".xlsx":
            try:
                wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
            except Exception as exc:
                raise ValueError(f"Corrupted or unreadable XLSX file '{file_path.name}': {exc}") from exc
            try:
                for sheet_name in wb.sheetnames:
                    ws = wb[sheet_name]
                    raw_rows = list(ws.iter_rows(values_only=True))
                    sheet_ext = self._raw_rows_to_sheet(sheet_name, raw_rows)
                    if sheet_ext is not None:
                        sheets.append(sheet_ext)
            finally:
                wb.close()
        else:
            # .xls legacy Excel via python-calamine (or openpyxl/xlrd fallback)
            try:
                excel_file = pd.ExcelFile(file_path, engine="calamine")
                for sheet_name in excel_file.sheet_names:
                    df = excel_file.parse(sheet_name=sheet_name, dtype=object)
                    if not df.empty:
                        sheets.append(self._dataframe_to_sheet(str(sheet_name), df))
            except Exception as exc:
                raise ValueError(f"Corrupted or unreadable XLS file '{file_path.name}': {exc}") from exc

        if not sheets:
            raise ValueError(f"Spreadsheet '{file_path.name}' has no non-empty worksheets.")
        return sheets

    def _dataframe_to_sheet(self, sheet_name: str, df: pd.DataFrame) -> SheetExtraction:
        df = df.dropna(how="all")
        headers = [str(c).strip() if c is not None else f"col_{idx}" for idx, c in enumerate(df.columns)]
        rows: List[Dict[str, Any]] = []
        row_numbers: List[int] = []
        text_lines = [f"[Sheet: {sheet_name}]", " | ".join(headers)]
        for idx, (_, series) in enumerate(df.iterrows(), start=2):
            row_dict: Dict[str, Any] = {}
            parts: List[str] = []
            for col_name, val in zip(headers, series.tolist()):
                cleaned = self._clean_cell(val)
                row_dict[col_name] = cleaned
                if cleaned is not None:
                    parts.append(f"{col_name}: {cleaned}")
            if any(v is not None for v in row_dict.values()):
                rows.append(row_dict)
                row_numbers.append(idx)
                text_lines.append(f"Row {idx}: " + " | ".join(parts))

        return SheetExtraction(
            sheet_name=sheet_name,
            raw_text="\n".join(text_lines),
            headers=headers,
            rows=rows,
            row_numbers=row_numbers,
        )

    def _raw_rows_to_sheet(self, sheet_name: str, raw_rows: List[tuple]) -> Optional[SheetExtraction]:
        non_empty = [r for r in raw_rows if r and any(self._clean_cell(c) is not None for c in r)]
        if not non_empty:
            return None

        # Check if first non-empty row is a header row (multiple columns populated)
        first_row = [self._clean_cell(c) for c in non_empty[0]]
        non_null_in_first = [c for c in first_row if c is not None]

        # If it looks like a tabular sheet (>= 3 header columns and >= 2 rows)
        if len(non_null_in_first) >= 3 and len(non_empty) >= 2:
            headers = [
                str(c) if c is not None else f"col_{i}" for i, c in enumerate(first_row)
            ]
            rows: List[Dict[str, Any]] = []
            row_numbers: List[int] = []
            text_lines = [f"[Sheet: {sheet_name}]", " | ".join(headers)]
            for row_idx, r in enumerate(non_empty[1:], start=2):
                row_dict: Dict[str, Any] = {}
                parts: List[str] = []
                for i, h in enumerate(headers):
                    val = self._clean_cell(r[i]) if i < len(r) else None
                    row_dict[h] = val
                    if val is not None:
                        parts.append(f"{h}: {val}")
                if any(v is not None for v in row_dict.values()):
                    rows.append(row_dict)
                    row_numbers.append(row_idx)
                    text_lines.append(f"Row {row_idx}: " + " | ".join(parts))

            return SheetExtraction(
                sheet_name=sheet_name,
                raw_text="\n".join(text_lines),
                headers=headers,
                rows=rows,
                row_numbers=row_numbers,
            )

        # Key-value / form-style worksheet (e.g., an invoice formatted on an Excel sheet)
        text_lines = [f"[Sheet: {sheet_name}]"]
        kv_rows: List[Dict[str, Any]] = []
        row_numbers = []
        for row_idx, r in enumerate(raw_rows, start=1):
            cleaned_cells = [self._clean_cell(c) for c in r if self._clean_cell(c) is not None]
            if cleaned_cells:
                line = " | ".join(str(c) for c in cleaned_cells)
                text_lines.append(f"Row {row_idx}: {line}")
                kv_rows.append({"row_text": line})
                row_numbers.append(row_idx)

        return SheetExtraction(
            sheet_name=sheet_name,
            raw_text="\n".join(text_lines),
            headers=[],
            rows=kv_rows,
            row_numbers=row_numbers,
        )
