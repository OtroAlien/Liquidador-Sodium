"""Comparación entre el resultado del sistema de liquidación y la preliquidación Excel.

El resultado del sistema se carga como planilla (Excel/CSV/TXT) con al menos:
Legajo, Código de concepto e Importe (Cantidad es opcional). Los códigos se
comparan contra el "código sistema" de cada concepto (o su código de cliente si
no tiene uno distinto). La comparación es exacta al centavo.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal

from . import tabular
from .preliquidacion import money

ALIASES = {
    "legajo": ["legajo", "leg", "nro legajo", "numero de legajo", "nro de legajo"],
    "codigo": ["codigo", "cod", "codigo concepto", "concepto", "cod concepto"],
    "descripcion": ["descripcion", "detalle", "nombre concepto", "concepto descripcion"],
    "cantidad": ["cantidad", "cant", "unidades"],
    "importe": ["importe", "monto", "valor", "total"],
}
REQUIRED = ["legajo", "codigo", "importe"]


@dataclass
class SystemFile:
    items: dict[tuple[str, str], dict] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)


def _key_legajo(value: str) -> str:
    return value.strip().lstrip("0") or "0"


def parse_system_file(filename: str, content: bytes) -> SystemFile:
    out = SystemFile()
    try:
        sheets = tabular.read_file(filename, content)
        sheet, header_row, cols = tabular.find_header(sheets, ALIASES, REQUIRED)
    except tabular.TabularError as exc:
        out.errors.append(str(exc))
        return out

    def get(values, name):
        idx = cols.get(name)
        return values[idx] if idx is not None and idx < len(values) else None

    for row_number, values in sheet.rows:
        if row_number <= header_row:
            continue
        legajo = tabular.cell_str(get(values, "legajo"))
        code = tabular.cell_str(get(values, "codigo")).upper()
        if not legajo and not code:
            continue
        if not legajo or not code:
            out.errors.append(f"Fila {row_number}: falta legajo o código")
            continue
        try:
            amount = tabular.parse_decimal(get(values, "importe"))
            qty = tabular.parse_decimal(get(values, "cantidad"))
        except ValueError as exc:
            out.errors.append(f"Fila {row_number}: {exc}")
            continue
        key = (_key_legajo(legajo), code)
        item = out.items.setdefault(key, {"amount": Decimal("0.00"), "quantity": None, "rows": [],
                                          "description": tabular.cell_str(get(values, "descripcion"))})
        item["amount"] += money(amount or Decimal(0))
        if qty is not None:
            item["quantity"] = (item["quantity"] or Decimal(0)) + qty
        item["rows"].append(row_number)
    return out


def aggregate_preliq(lines: list[dict]) -> dict[tuple[str, str], dict]:
    agg: dict[tuple[str, str], dict] = defaultdict(lambda: {"amount": Decimal("0.00"), "quantity": None,
                                                           "description": "", "employee": ""})
    for ln in lines:
        key = (_key_legajo(ln["legajo"]), (ln["payroll_code"] or ln["code"]).upper())
        item = agg[key]
        item["amount"] += Decimal(ln["amount"])
        if ln.get("quantity") not in (None, "None"):
            item["quantity"] = (item["quantity"] or Decimal(0)) + Decimal(ln["quantity"])
        item["description"] = ln["description"]
        item["employee"] = ln["employee"]
    return dict(agg)


def compare(preliq_lines: list[dict], system: SystemFile) -> list[dict]:
    """Devuelve la lista de diferencias. Lista vacía = coinciden exactamente."""
    preliq = aggregate_preliq(preliq_lines)
    diffs = []
    for key in sorted(set(preliq) | set(system.items)):
        legajo, code = key
        p = preliq.get(key)
        s = system.items.get(key)
        base = {"legajo": legajo, "codigo": code,
                "empleado": p["employee"] if p else "",
                "concepto": (p["description"] if p else "") or (s["description"] if s else ""),
                "preliquidacion": str(p["amount"]) if p else None,
                "sistema": str(s["amount"]) if s else None,
                "filas_sistema": s["rows"] if s else []}
        if p and not s:
            if p["amount"] != 0:
                diffs.append(base | {"tipo": "falta_en_sistema",
                                     "detalle": "El concepto está en la preliquidación pero no en el sistema"})
        elif s and not p:
            if s["amount"] != 0:
                diffs.append(base | {"tipo": "falta_en_preliquidacion",
                                     "detalle": "El sistema liquidó un concepto que no está en la preliquidación"})
        else:
            if p["amount"] != s["amount"]:
                diffs.append(base | {"tipo": "importe_distinto",
                                     "diferencia": str(s["amount"] - p["amount"]),
                                     "detalle": "Los importes no coinciden"})
            elif p["quantity"] is not None and s["quantity"] is not None and p["quantity"] != s["quantity"]:
                diffs.append(base | {"tipo": "cantidad_distinta",
                                     "detalle": f"Cantidad preliquidación {p['quantity']} / sistema {s['quantity']}"})
    return diffs
