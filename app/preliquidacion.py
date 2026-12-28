"""Cálculo de la preliquidación y generación del Excel de control.

El cálculo usa solo la configuración del cliente (escala salarial y tabla de
conceptos con su forma de cálculo). No hay reglas de liquidación escondidas en el
código: si un concepto no tiene forma de cálculo configurada, queda como
informativo (solo cantidad) y se marca para revisar.

Redondeo: cada línea se redondea a 2 decimales (mitad hacia arriba) al final del
cálculo; los totales suman las líneas ya redondeadas.
"""
from __future__ import annotations

import calendar
import io
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .models import Client, Concept, Employee, NoveltyLine, SalaryScale

CENT = Decimal("0.01")


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass
class Line:
    legajo: str
    employee: str
    category: str
    code: str
    payroll_code: str
    description: str
    concept_class: str
    quantity: Decimal | None
    unit_value: Decimal | None
    amount: Decimal
    source: str  # "automático" o "novedad fila N"
    calc_mode: str = ""

    def as_dict(self) -> dict:
        return {k: (str(v) if isinstance(v, Decimal) else v) for k, v in self.__dict__.items()}


@dataclass
class EmployeeSummary:
    legajo: str
    employee: str
    category: str
    basic: Decimal | None
    scale_label: str
    remunerativo: Decimal = Decimal("0.00")
    no_remunerativo: Decimal = Decimal("0.00")
    descuentos: Decimal = Decimal("0.00")

    @property
    def neto(self) -> Decimal:
        return self.remunerativo + self.no_remunerativo + self.descuentos

    def as_dict(self) -> dict:
        d = {k: (str(v) if isinstance(v, Decimal) else v) for k, v in self.__dict__.items()}
        d["neto"] = str(self.neto)
        return d


@dataclass
class Result:
    lines: list[Line] = field(default_factory=list)
    summaries: list[EmployeeSummary] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    scales_used: dict[str, str] = field(default_factory=dict)
    adjustments: list[str] = field(default_factory=list)  # ajustes manuales aplicados, para el registro


def resolve_scales(scales: list[SalaryScale], year: int, month: int) -> dict[str, SalaryScale]:
    """Para cada categoría, la escala con la vigencia más reciente que no supere el período."""
    best: dict[str, SalaryScale] = {}
    for s in scales:
        if (s.valid_year, s.valid_month) > (year, month):
            continue
        cur = best.get(s.category)
        if cur is None or (s.valid_year, s.valid_month) > (cur.valid_year, cur.valid_month):
            best[s.category] = s
    return best


def scale_status(client: Client, year: int, month: int) -> dict:
    """Revisa si la escala está cargada y si tiene vigencia del período (para alertar).

    Los empleados con sueldo pactado no dependen de la escala: se listan aparte."""
    resolved = resolve_scales(client.scales, year, month)
    active = [e for e in client.employees if e.active]
    pactados = sorted(e.legajo for e in active if e.basic_salary is not None)
    categories = sorted({e.category for e in active if e.basic_salary is None})
    missing = [c for c in categories if c not in resolved]
    outdated = {c: f"{resolved[c].valid_month:02d}/{resolved[c].valid_year}" for c in categories
                if c in resolved and (resolved[c].valid_year, resolved[c].valid_month) != (year, month)}
    return {"categories": categories, "missing": missing, "outdated": outdated, "pactados": pactados,
            "current": {c: str(resolved[c].amount) for c in categories if c in resolved}}


def years_of_service(hire: date, year: int, month: int) -> int:
    """Años completos de antigüedad al último día del período."""
    last = date(year, month, calendar.monthrange(year, month)[1])
    years = last.year - hire.year - ((last.month, last.day) < (hire.month, hire.day))
    return max(years, 0)


def base_codes(concept: Concept) -> list[str]:
    return [c for c in re.split(r"[\s,;+]+", (concept.base_codes or "").upper()) if c]


def _amount(concept: Concept, basic: Decimal | None, qty: Decimal | None, informed: Decimal | None,
            base: Decimal | None, years: int | None,
            pct: Decimal | None = None) -> tuple[Decimal | None, Decimal | None, str | None]:
    """Devuelve (valor_unitario, importe, error). `base` es la base ya resuelta para porcentajes;
    `pct` reemplaza el porcentaje del concepto (ajuste manual)."""
    percentage = pct if pct is not None else concept.percentage
    factor = concept.factor if concept.factor is not None else Decimal(1)
    mode = concept.calc_mode
    if mode == "informativo":
        return None, Decimal("0.00"), None
    if mode == "basico_escala":
        if basic is None:
            return None, None, "sin básico de escala ni sueldo pactado"
        return basic, money(basic * factor), None
    if mode in ("dias_basico", "horas_basico"):
        if basic is None:
            return None, None, "sin básico de escala ni sueldo pactado"
        if not concept.divisor:
            return None, None, f"el concepto {concept.code} no tiene divisor configurado"
        unit = basic / concept.divisor
        return unit.quantize(Decimal("0.0001"), ROUND_HALF_UP), money(unit * (qty or 0) * factor), None
    if mode == "valor_unitario":
        if concept.unit_value is None:
            return None, None, f"el concepto {concept.code} no tiene valor unitario configurado"
        # un concepto automático sin cantidad informada se aplica una vez
        cantidad = qty if qty is not None else (Decimal(1) if concept.automatic else Decimal(0))
        return concept.unit_value, money(concept.unit_value * cantidad * factor), None
    if mode == "importe_informado":
        if informed is None:
            return None, None, "falta el importe informado"
        return None, money(informed * factor), None
    if mode == "porcentaje_remunerativo":
        if percentage is None:
            return None, None, f"el concepto {concept.code} no tiene porcentaje configurado"
        return percentage, money(base * percentage / 100 * factor), None
    if mode == "antiguedad":
        if percentage is None:
            return None, None, f"el concepto {concept.code} no tiene porcentaje por año configurado"
        if years is None:
            return None, None, "falta la fecha de ingreso para calcular la antigüedad"
        return percentage, money(base * percentage / 100 * years * factor), None
    return None, None, f"forma de cálculo desconocida: {mode}"


LATE_MODES = ("porcentaje_remunerativo", "antiguedad")


def compute(client: Client, year: int, month: int, novelties: list[NoveltyLine]) -> Result:
    res = Result()
    scales = resolve_scales(client.scales, year, month)
    concepts = [c for c in client.concepts if c.active]
    automatic = sorted([c for c in concepts if c.automatic], key=lambda c: c.order_index)

    by_emp: dict[int, list[NoveltyLine]] = defaultdict(list)
    for nl in novelties:
        if nl.employee_id and nl.concept_id and nl.status != "error":
            by_emp[nl.employee_id].append(nl)

    adjustments = [a for a in getattr(client, "adjustments", []) if a.active and a.covers(year, month)]

    def adjustment_for(emp: Employee, concept: Concept):
        mine = [a for a in adjustments if a.concept_id == concept.id and a.employee_id == emp.id]
        general = [a for a in adjustments if a.concept_id == concept.id and a.employee_id is None]
        found = (mine or general)
        return found[-1] if found else None  # el más reciente manda

    employees: list[Employee] = [e for e in client.employees if e.active or e.id in by_emp]
    for emp in employees:
        scale = scales.get(emp.category)
        if emp.basic_salary is not None:
            basic = emp.basic_salary
            label = "sueldo pactado"
            if emp.en_convenio and scale and emp.basic_salary < scale.amount:
                res.warnings.append(
                    f"Legajo {emp.legajo} ({emp.full_name}): el sueldo pactado {emp.basic_salary} es menor que el "
                    f"básico de convenio de '{emp.category}' ({scale.amount}). Por convenio no puede estar por debajo.")
        else:
            basic = scale.amount if scale else None
            label = f"{scale.valid_month:02d}/{scale.valid_year}" if scale else ""
            if scale:
                res.scales_used[emp.category] = label
            else:
                res.errors.append(f"Legajo {emp.legajo} ({emp.full_name}): no hay escala para la categoría "
                                  f"'{emp.category or 'sin categoría'}' ni sueldo pactado")
        summary = EmployeeSummary(emp.legajo, emp.full_name, emp.category, basic, label)
        years = years_of_service(emp.hire_date, year, month) if emp.hire_date else None
        mine = [c for c in automatic if c.applies(emp)]
        auto_first = [c for c in mine if c.calc_mode not in LATE_MODES]
        auto_last = [c for c in mine if c.calc_mode in LATE_MODES]
        done: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
        pending = {c.code for c in mine}

        def resolve_base(concept: Concept) -> tuple[Decimal | None, str | None]:
            codes = base_codes(concept)
            if not codes:
                return (basic, None) if concept.calc_mode == "antiguedad" else (summary.remunerativo, None)
            total = Decimal("0.00")
            for code in codes:
                if code == "REM":
                    total += summary.remunerativo
                elif code == "NOREM":
                    total += summary.no_remunerativo
                elif code in pending and code != concept.code:
                    return None, (f"la base usa {code}, que se calcula después; "
                                  f"poné {code} antes en el orden")
                else:
                    total += done[code]
            return total, None

        used_adjustments: set[int] = set()

        def note(adj, text):
            res.adjustments.append(f"Legajo {emp.legajo}, {adj.concept.code}: {text}. Motivo: {adj.reason} "
                                   f"(cargado por {adj.created_by})")

        def add(concept: Concept, qty, informed, source):
            pending.discard(concept.code)
            adj = adjustment_for(emp, concept)
            pct_override = None
            if adj is not None:
                if adj.id in used_adjustments:
                    return  # un importe fijo reemplaza al concepto completo del mes
                used_adjustments.add(adj.id)
                if adj.kind == "no_aplicar":
                    note(adj, "no se liquida")
                    return
                if adj.kind == "importe":
                    sign = Decimal(-1) if (concept.factor or Decimal(1)) < 0 else Decimal(1)
                    amount = money(abs(adj.value) * sign)
                    note(adj, f"importe fijo {amount} en lugar del calculado")
                    record(concept, None, None, amount, f"ajuste manual: {adj.reason}")
                    return
                if adj.kind == "porcentaje":
                    pct_override = adj.value
                    note(adj, f"porcentaje {adj.value} en lugar de {concept.percentage}")
                    source = f"{source} · ajuste manual"
            base, err = (None, None)
            if concept.calc_mode in LATE_MODES:
                base, err = resolve_base(concept)
            if not err:
                if concept.calc_mode == "antiguedad" and years is not None:
                    qty = Decimal(years)
                unit, amount, err = _amount(concept, basic, qty, informed, base, years, pct_override)
            if err:
                res.errors.append(f"Legajo {emp.legajo}, concepto {concept.code}: {err}")
                return
            if concept.calc_mode == "informativo":
                res.warnings.append(f"Legajo {emp.legajo}: el concepto {concept.code} es informativo "
                                    "(sin importe en la preliquidación)")
            record(concept, qty, unit, amount, source)

        def record(concept, qty, unit, amount, source):
            line = Line(emp.legajo, emp.full_name, emp.category, concept.code, concept.payroll_code,
                        concept.description, concept.concept_class, qty, unit, amount, source, concept.calc_mode)
            res.lines.append(line)
            done[concept.code] += amount
            if concept.concept_class == "remunerativo":
                summary.remunerativo += amount
            elif concept.concept_class == "no_remunerativo":
                summary.no_remunerativo += amount
            else:
                summary.descuentos += amount

        for c in auto_first:
            add(c, None, None, "automático")
        for nl in sorted(by_emp.get(emp.id, []), key=lambda n: (n.concept.order_index, n.row_number)):
            add(nl.concept, nl.quantity, nl.amount, f"novedad fila {nl.row_number}")
        # importes fijos de conceptos que este mes no se calculaban (por ejemplo, un pago excepcional)
        handled = {c.code for c in mine} | {nl.concept.code for nl in by_emp.get(emp.id, [])}
        extra = sorted({adjustment_for(emp, a.concept).id: adjustment_for(emp, a.concept)
                        for a in adjustments if a.kind == "importe" and a.concept.active
                        and a.concept.code not in handled
                        and (a.employee_id == emp.id or (a.employee_id is None and a.concept.applies(emp)))
                        }.values(), key=lambda a: a.concept.order_index)
        for a in extra:
            if a.concept.calc_mode not in LATE_MODES:
                add(a.concept, None, None, "ajuste manual")
        late = sorted(auto_last + [a.concept for a in extra if a.concept.calc_mode in LATE_MODES],
                      key=lambda c: c.order_index)
        for c in late:
            add(c, None, None, "automático")
        res.summaries.append(summary)
    return res


# ---------------------------------------------------------------- Excel

HEADER_FILL = PatternFill("solid", fgColor="1F3A5F")
HEADER_FONT = Font(color="FFFFFF", bold=True)
MONEY_FMT = '#,##0.00'

DETAIL_HEADERS = ["Legajo", "Empleado", "Categoría", "Código cliente", "Código sistema", "Concepto", "Clase",
                  "Cantidad", "Valor unitario", "Importe", "Origen"]
SUMMARY_HEADERS = ["Legajo", "Empleado", "Categoría", "Básico", "Básico tomado de", "Remunerativo",
                   "No remunerativo", "Descuentos", "Neto"]


def _header(ws, row: int, headers: list[str]):
    for i, h in enumerate(headers, start=1):
        cell = ws.cell(row=row, column=i, value=h)
        cell.fill, cell.font = HEADER_FILL, HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)


def _num(value: Decimal | None):
    return float(value) if value is not None else None


def _write_detail(ws, res: Result, start_row: int) -> int:
    _header(ws, start_row, DETAIL_HEADERS)
    r = start_row
    for ln in res.lines:
        r += 1
        values = [ln.legajo, ln.employee, ln.category, ln.code, ln.payroll_code, ln.description, ln.concept_class,
                  _num(ln.quantity), _num(ln.unit_value), _num(ln.amount), ln.source]
        for c, v in enumerate(values, start=1):
            cell = ws.cell(row=r, column=c, value=v)
            if c in (9, 10):
                cell.number_format = MONEY_FMT
    return r


def _write_summary(ws, res: Result, start_row: int) -> int:
    _header(ws, start_row, SUMMARY_HEADERS)
    r = start_row
    for s in res.summaries:
        r += 1
        values = [s.legajo, s.employee, s.category, _num(s.basic), s.scale_label, _num(s.remunerativo),
                  _num(s.no_remunerativo), _num(s.descuentos), _num(s.neto)]
        for c, v in enumerate(values, start=1):
            cell = ws.cell(row=r, column=c, value=v)
            if c in (4, 6, 7, 8, 9):
                cell.number_format = MONEY_FMT
    r += 1
    ws.cell(row=r, column=1, value="TOTAL").font = Font(bold=True)
    for c, attr in ((6, "remunerativo"), (7, "no_remunerativo"), (8, "descuentos"), (9, "neto")):
        total = sum((getattr(s, attr) for s in res.summaries), Decimal(0))
        cell = ws.cell(row=r, column=c, value=float(total))
        cell.number_format, cell.font = MONEY_FMT, Font(bold=True)
    return r


def _autosize(ws):
    for col in ws.columns:
        length = max((len(str(c.value)) for c in col if c.value is not None), default=8)
        ws.column_dimensions[get_column_letter(col[0].column)].width = min(max(10, length + 2), 45)


def build_workbook(client: Client, year: int, month: int, res: Result, meta: dict) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Preliquidación"
    ws["A1"] = f"Preliquidación {client.name} - {month:02d}/{year}"
    ws["A1"].font = Font(bold=True, size=14)
    _write_detail(ws, res, 3)
    _autosize(ws)

    ws2 = wb.create_sheet("Resumen")
    _write_summary(ws2, res, 1)
    _autosize(ws2)

    ws3 = wb.create_sheet("Control")
    rows = [("Cliente", client.name), ("CUIT", client.cuit), ("Período", f"{month:02d}/{year}"),
            ("Generado", datetime.now().strftime("%d/%m/%Y %H:%M")),
            ("Redondeo", "Cada línea a 2 decimales, mitad hacia arriba")]
    rows += [(k, str(v)) for k, v in meta.items()]
    rows += [(f"Escala '{cat}'", f"vigente desde {lbl}") for cat, lbl in sorted(res.scales_used.items())]
    rows += [("Ajuste manual", txt) for txt in res.adjustments]
    for i, (k, v) in enumerate(rows, start=1):
        ws3.cell(row=i, column=1, value=k).font = Font(bold=True)
        ws3.cell(row=i, column=2, value=v)
    _autosize(ws3)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def add_period_sheet(workbook_bytes: bytes, filename: str, year: int, month: int, res: Result) -> bytes:
    """Agrega (o rehace) la pestaña del período en una copia de la planilla de trabajo del cliente."""
    keep_vba = filename.lower().endswith(".xlsm")
    wb = load_workbook(io.BytesIO(workbook_bytes), keep_vba=keep_vba)
    title = f"Preliq {month:02d}-{year}"
    if title in wb.sheetnames:
        del wb[title]
    ws = wb.create_sheet(title)
    ws["A1"] = f"Preliquidación {month:02d}/{year} (generada {datetime.now().strftime('%d/%m/%Y %H:%M')})"
    ws["A1"].font = Font(bold=True, size=13)
    end = _write_detail(ws, res, 3)
    ws.cell(row=end + 2, column=1, value="Resumen por empleado").font = Font(bold=True)
    _write_summary(ws, res, end + 3)
    _autosize(ws)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
