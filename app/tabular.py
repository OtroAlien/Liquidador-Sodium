"""Lectura de planillas Excel (.xlsx/.xlsm), CSV y TXT delimitado.

Devuelve filas crudas con su número de fila original, para que cada error
se pueda ubicar exactamente en el archivo del cliente.
"""
from __future__ import annotations

import csv
import io
import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

from openpyxl import load_workbook


class TabularError(Exception):
    pass


@dataclass
class Sheet:
    name: str
    rows: list[tuple[int, list]]  # (número de fila 1-based, valores)


def read_file(filename: str, content: bytes) -> list[Sheet]:
    ext = Path(filename).suffix.lower()
    if ext in (".xlsx", ".xlsm"):
        try:
            wb = load_workbook(io.BytesIO(content), data_only=True, read_only=True)
        except Exception as exc:  # archivo dañado o no es Excel
            raise TabularError(f"No se pudo abrir el Excel: {exc}") from exc
        sheets = []
        for ws in wb.worksheets:
            rows = []
            for idx, row in enumerate(ws.iter_rows(values_only=True), start=1):
                values = list(row)
                if any(v not in (None, "") for v in values):
                    rows.append((idx, values))
            sheets.append(Sheet(ws.title, rows))
        wb.close()
        return sheets
    if ext in (".csv", ".txt"):
        text = _decode(content)
        delimiter = _sniff_delimiter(text)
        reader = csv.reader(io.StringIO(text), delimiter=delimiter)
        rows = [(i, row) for i, row in enumerate(reader, start=1) if any(c.strip() for c in row)]
        return [Sheet(Path(filename).name, rows)]
    if ext == ".xls":
        raise TabularError("El formato .xls (Excel 97-2003) no está soportado. Guardá el archivo como .xlsx.")
    raise TabularError(f"Formato no soportado: {ext or 'sin extensión'}. Usá .xlsx, .csv o .txt")


def _decode(content: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return content.decode(enc)
        except UnicodeDecodeError:
            continue
    raise TabularError("No se pudo leer la codificación del archivo")


def _sniff_delimiter(text: str) -> str:
    sample = "\n".join(text.splitlines()[:20])
    counts = {d: sample.count(d) for d in (";", "\t", "|", ",")}
    best = max(counts, key=counts.get)
    return best if counts[best] else ","


def norm(text) -> str:
    """Normaliza un encabezado: minúsculas, sin tildes ni signos."""
    if text is None:
        return ""
    text = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def find_header(sheets: list[Sheet], aliases: dict[str, list[str]], required: list[str],
                overrides: dict[str, str] | None = None, max_scan: int = 15):
    """Busca la fila de encabezados. Devuelve (hoja, nro_fila, {campo: índice_columna})."""
    overrides = {k: norm(v) for k, v in (overrides or {}).items() if v}
    best = None
    for sheet in sheets:
        for row_number, values in sheet.rows[:max_scan]:
            headers = [norm(v) for v in values]
            mapping = {}
            for field, names in aliases.items():
                candidates = [overrides[field]] if field in overrides else [norm(n) for n in names]
                for i, h in enumerate(headers):
                    if h and h in candidates and i not in mapping.values():
                        mapping[field] = i
                        break
            if all(f in mapping for f in required):
                return sheet, row_number, mapping
            score = sum(1 for f in required if f in mapping)
            if best is None or score > best[0]:
                best = (score, sheet.name, [aliases_label(f) for f in required if f not in mapping])
    missing = best[2] if best else required
    raise TabularError("No se encontró la fila de encabezados. Faltan columnas: " + ", ".join(missing))


def aliases_label(field: str) -> str:
    return field.replace("_", " ")


def cell_str(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def parse_decimal(value) -> Decimal | None:
    """Acepta números de Excel y texto en formato argentino (1.234,56) o internacional (1234.56)."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, bool):
        raise ValueError("valor no numérico")
    if isinstance(value, (int, Decimal)):
        return Decimal(value)
    if isinstance(value, float):
        return Decimal(repr(value))
    text = str(value).strip().replace("$", "").replace(" ", "")
    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text:
        text = text.replace(",", ".")
    try:
        return Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f"'{value}' no es un número válido") from exc


def parse_date(value) -> date | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, (int, float)) and 20000 < float(value) < 80000:
        return date(1899, 12, 30) + timedelta(days=int(value))  # número de serie de Excel
    text = str(value).strip()
    for fmt in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d", "%d-%m-%Y", "%d.%m.%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"'{value}' no es una fecha válida (usar dd/mm/aaaa)")
