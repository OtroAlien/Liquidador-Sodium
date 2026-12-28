"""Lectura e interpretación de la planilla de novedades que envía cada cliente.

La planilla estándar tiene una fila por novedad con: Legajo, Apellido y nombre,
Código, Cantidad, Desde, Hasta, Importe, Observaciones. Los encabezados se
detectan por nombre (con sinónimos) y cada cliente puede definir su propio
mapeo de columnas. Los códigos se interpretan con la tabla de conceptos del
cliente; nunca se adivina un código que no esté en esa tabla.
"""
from __future__ import annotations

import calendar
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from . import tabular
from .models import Client, Concept, Employee

ALIASES = {
    "legajo": ["legajo", "leg", "nro legajo", "n legajo", "numero de legajo", "nro de legajo", "legajo nro"],
    "nombre": ["apellido y nombre", "nombre", "empleado", "nombre y apellido", "apellido y nombres", "trabajador"],
    "codigo": ["codigo", "cod", "codigo concepto", "concepto", "cod concepto", "codigo novedad", "novedad"],
    "cantidad": ["cantidad", "cant", "dias", "horas", "unidades", "cantidad dias"],
    "desde": ["desde", "fecha desde", "inicio", "fecha inicio"],
    "hasta": ["hasta", "fecha hasta", "fin", "fecha fin"],
    "importe": ["importe", "monto", "valor", "importe informado"],
    "observaciones": ["observaciones", "obs", "comentarios", "detalle", "nota"],
}
REQUIRED = ["legajo", "codigo"]

DAY_TYPES = {"vacaciones", "licencia_sin_goce", "maternidad", "paternidad", "estudio", "dias_no_trabajados",
             "enfermedad"}
NEEDS_QUANTITY = {"dias_basico", "horas_basico", "valor_unitario"}


@dataclass
class ParsedLine:
    row_number: int
    legajo: str = ""
    employee_name: str = ""
    code: str = ""
    quantity: Decimal | None = None
    amount: Decimal | None = None
    date_from: date | None = None
    date_to: date | None = None
    observations: str = ""
    employee: Employee | None = None
    concept: Concept | None = None
    issues: list[dict] = field(default_factory=list)

    def add(self, severity: str, message: str):
        self.issues.append({"severity": severity, "message": message})

    @property
    def status(self) -> str:
        sev = {i["severity"] for i in self.issues}
        return "error" if "error" in sev else "advertencia" if "advertencia" in sev else "ok"


@dataclass
class ParseResult:
    lines: list[ParsedLine]
    general: list[dict]  # problemas que no son de una fila puntual
    sheet_name: str = ""
    header_row: int = 0

    @property
    def errors(self) -> int:
        return sum(1 for ln in self.lines for i in ln.issues if i["severity"] == "error") + \
            sum(1 for i in self.general if i["severity"] == "error")

    @property
    def warnings(self) -> int:
        return sum(1 for ln in self.lines for i in ln.issues if i["severity"] == "advertencia") + \
            sum(1 for i in self.general if i["severity"] == "advertencia")


def parse(filename: str, content: bytes, client: Client, year: int, month: int) -> ParseResult:
    try:
        sheets = tabular.read_file(filename, content)
        sheet, header_row, cols = tabular.find_header(sheets, ALIASES, REQUIRED, client.novedades_column_map or {})
    except tabular.TabularError as exc:
        return ParseResult([], [{"severity": "error", "message": str(exc)}])

    def get(values, name):
        idx = cols.get(name)
        return values[idx] if idx is not None and idx < len(values) else None

    lines: list[ParsedLine] = []
    for row_number, values in sheet.rows:
        if row_number <= header_row:
            continue
        line = ParsedLine(row_number=row_number)
        line.legajo = tabular.cell_str(get(values, "legajo"))
        line.employee_name = tabular.cell_str(get(values, "nombre"))
        line.code = tabular.cell_str(get(values, "codigo")).upper()
        line.observations = tabular.cell_str(get(values, "observaciones"))
        if not line.legajo and not line.code:
            # fila de totales o comentario: se ignora solo si no trae datos numéricos
            if any(get(values, f) not in (None, "") for f in ("cantidad", "importe")):
                line.add("error", "Fila con valores pero sin legajo ni código")
                lines.append(line)
            continue
        for fname, parser, attr in (("cantidad", tabular.parse_decimal, "quantity"),
                                    ("importe", tabular.parse_decimal, "amount"),
                                    ("desde", tabular.parse_date, "date_from"),
                                    ("hasta", tabular.parse_date, "date_to")):
            try:
                setattr(line, attr, parser(get(values, fname)))
            except ValueError as exc:
                line.add("error", f"Columna {fname}: {exc}")
        lines.append(line)

    result = ParseResult(lines, [], sheet.name, header_row)
    validate(result, client, year, month)
    return result


def _name_tokens(text: str) -> set[str]:
    return {t for t in tabular.norm(text).split() if len(t) > 2}


def validate(result: ParseResult, client: Client, year: int, month: int) -> None:
    employees = {e.legajo.strip().lstrip("0") or "0": e for e in client.employees}
    concepts = {c.code.strip().upper(): c for c in client.concepts}
    first = date(year, month, 1)
    last = date(year, month, calendar.monthrange(year, month)[1])
    days_in_month = last.day

    if not result.lines and not result.general:
        result.general.append({"severity": "error", "message": "La planilla no tiene novedades cargadas"})

    seen: dict[tuple, int] = {}
    for line in result.lines:
        # Empleado
        if not line.legajo:
            line.add("error", "Falta el legajo")
        else:
            emp = employees.get(line.legajo.lstrip("0") or "0")
            if emp is None:
                line.add("error", f"El legajo {line.legajo} no existe en la nómina del cliente")
            else:
                line.employee = emp
                if not emp.active:
                    line.add("advertencia", f"El legajo {line.legajo} figura inactivo")
                if line.employee_name and not (_name_tokens(line.employee_name) & _name_tokens(emp.full_name)):
                    line.add("advertencia", f"El nombre informado '{line.employee_name}' no coincide con "
                                            f"el del legajo ({emp.full_name})")
        # Concepto
        if not line.code:
            line.add("error", "Falta el código de concepto")
        else:
            concept = concepts.get(line.code)
            if concept is None:
                line.add("error", f"El código {line.code} no está en la tabla de conceptos del cliente")
            elif not concept.active:
                line.add("error", f"El código {line.code} ({concept.description}) está dado de baja")
            else:
                line.concept = concept
                if concept.automatic:
                    line.add("advertencia", f"El código {line.code} se calcula automáticamente; "
                                            "revisar si corresponde informarlo como novedad")
        # Cantidades e importes
        if line.quantity is not None and line.quantity <= 0:
            line.add("error", "La cantidad debe ser mayor a cero")
        if line.amount is not None and line.amount < 0:
            line.add("error", "El importe no puede ser negativo (el signo lo define el concepto)")
        concept = line.concept
        if concept:
            if concept.calc_mode in NEEDS_QUANTITY and line.quantity is None:
                line.add("error", f"Falta la cantidad para {concept.description}")
            if concept.calc_mode == "importe_informado" and line.amount is None:
                line.add("error", f"Falta el importe para {concept.description}")
            if concept.novedad_tipo in DAY_TYPES and line.quantity is not None:
                if line.quantity != line.quantity.to_integral_value():
                    line.add("advertencia", "Cantidad de días con decimales")
                if line.quantity > days_in_month:
                    line.add("error", f"{line.quantity} días supera los {days_in_month} días del período")
        # Fechas
        if line.date_from and line.date_to and line.date_from > line.date_to:
            line.add("error", "La fecha desde es posterior a la fecha hasta")
        if line.date_from or line.date_to:
            d_from = line.date_from or line.date_to
            d_to = line.date_to or line.date_from
            if d_to < first or d_from > last:
                line.add("error", f"Las fechas no corresponden al período {month:02d}/{year}")
            elif d_from >= first and d_to <= last and concept and concept.novedad_tipo in DAY_TYPES \
                    and line.quantity is not None:
                span = (d_to - d_from).days + 1
                if Decimal(span) != line.quantity:
                    line.add("advertencia", f"Las fechas abarcan {span} días corridos y se informaron "
                                            f"{line.quantity}")
            else:
                if d_from < first or d_to > last:
                    line.add("advertencia", "La novedad abarca días fuera del período; verificar la cantidad")
        elif concept and concept.novedad_tipo in DAY_TYPES - {"dias_no_trabajados"}:
            line.add("advertencia", f"{concept.description} sin fechas desde/hasta")
        # Duplicados
        key = (line.legajo.lstrip("0"), line.code, line.quantity, line.amount, line.date_from, line.date_to)
        if key in seen:
            line.add("error", f"Fila duplicada (igual a la fila {seen[key]})")
        else:
            seen[key] = line.row_number

    # Controles por empleado
    by_emp: dict[int, list[ParsedLine]] = defaultdict(list)
    for line in result.lines:
        if line.employee and line.concept:
            by_emp[line.employee.id].append(line)
    for lines in by_emp.values():
        day_lines = [ln for ln in lines if ln.concept.novedad_tipo in DAY_TYPES and ln.quantity]
        total_days = sum((ln.quantity for ln in day_lines), Decimal(0))
        if total_days > days_in_month:
            for ln in day_lines:
                ln.add("error", f"El empleado suma {total_days} días de licencias/ausencias en un mes "
                                f"de {days_in_month} días")
        dated = [ln for ln in day_lines if ln.date_from and ln.date_to]
        for i, a in enumerate(dated):
            for b in dated[i + 1:]:
                if a.date_from <= b.date_to and b.date_from <= a.date_to:
                    msg = f"Se superpone con la fila {b.row_number}"
                    a.add("advertencia", msg)
                    b.add("advertencia", f"Se superpone con la fila {a.row_number}")

    informed = {ln.employee.id for ln in result.lines if ln.employee}
    missing = [e for e in client.employees if e.active and e.id not in informed]
    if missing and result.lines:
        result.general.append({"severity": "info",
                               "message": f"{len(missing)} empleado(s) activos sin novedades: "
                                          + ", ".join(f"{e.legajo} {e.full_name}" for e in missing[:15])})
