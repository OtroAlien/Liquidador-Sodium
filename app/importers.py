"""Importación de nómina, tabla de conceptos y escalas desde Excel/CSV, y plantillas descargables."""
from __future__ import annotations

import io
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import audit, tabular
from .models import CALC_MODOS, CONCEPTO_CLASES, NOVEDAD_TIPOS, Client, Concept, Employee, SalaryScale

EMP_ALIASES = {
    "legajo": ["legajo", "nro legajo", "numero de legajo"],
    "nombre": ["apellido y nombre", "nombre", "empleado", "nombre y apellido"],
    "cuil": ["cuil", "cuil cuit"],
    "categoria": ["categoria", "cat", "categoria convenio"],
    "ingreso": ["fecha ingreso", "ingreso", "fecha de ingreso"],
    "sindicato": ["sindicato", "gremio"],
}
CONCEPT_ALIASES = {
    "codigo": ["codigo", "cod", "codigo cliente"],
    "codigo_sistema": ["codigo sistema", "cod sistema", "codigo liquidacion"],
    "descripcion": ["descripcion", "concepto", "detalle"],
    "tipo": ["tipo novedad", "tipo"],
    "clase": ["clase", "clase concepto"],
    "calculo": ["calculo", "forma de calculo", "modo calculo"],
    "divisor": ["divisor"],
    "factor": ["factor"],
    "valor": ["valor unitario", "valor"],
    "porcentaje": ["porcentaje", "%"],
    "automatico": ["automatico", "auto"],
    "orden": ["orden"],
}
SCALE_ALIASES = {
    "categoria": ["categoria", "cat"],
    "basico": ["basico", "importe", "sueldo basico", "monto"],
    "vigencia": ["vigencia", "vigencia desde", "periodo", "desde"],
}


class ImportError_(Exception):
    pass


def _rows(filename: str, content: bytes, aliases: dict, required: list[str]):
    try:
        sheets = tabular.read_file(filename, content)
        sheet, header_row, cols = tabular.find_header(sheets, aliases, required)
    except tabular.TabularError as exc:
        raise ImportError_(str(exc)) from exc
    for row_number, values in sheet.rows:
        if row_number <= header_row:
            continue
        yield row_number, {f: (values[i] if i < len(values) else None) for f, i in cols.items()}


def _yes(value) -> bool:
    return tabular.norm(value) in ("si", "s", "x", "1", "true", "verdadero", "yes")


def _key_from_label(value, options: dict, default: str) -> str:
    n = tabular.norm(value)
    if not n:
        return default
    for key, label in options.items():
        if n in (tabular.norm(key), tabular.norm(label)):
            return key
    raise ValueError(f"valor '{value}' no reconocido (opciones: {', '.join(options)})")


def import_employees(db: Session, client: Client, filename: str, content: bytes, actor: str) -> dict:
    existing = {e.legajo: e for e in client.employees}
    created = updated = 0
    errors = []
    for row, data in _rows(filename, content, EMP_ALIASES, ["legajo", "nombre"]):
        legajo = tabular.cell_str(data.get("legajo"))
        name = tabular.cell_str(data.get("nombre"))
        if not legajo and not name:
            continue
        if not legajo or not name:
            errors.append(f"Fila {row}: falta legajo o nombre")
            continue
        try:
            hire = tabular.parse_date(data.get("ingreso"))
        except ValueError as exc:
            errors.append(f"Fila {row}: {exc}")
            continue
        emp = existing.get(legajo)
        if emp is None:
            emp = Employee(client_id=client.id, legajo=legajo, full_name=name)
            db.add(emp)
            existing[legajo] = emp
            created += 1
        else:
            updated += 1
        emp.full_name = name
        emp.cuil = tabular.cell_str(data.get("cuil")) or emp.cuil
        emp.category = tabular.cell_str(data.get("categoria")) or emp.category
        emp.hire_date = hire or emp.hire_date
        emp.union_name = tabular.cell_str(data.get("sindicato")) or emp.union_name
    audit.log(db, actor, "nomina_importada", entity="cliente", entity_id=client.id, client_id=client.id,
              archivo=filename, nuevos=created, actualizados=updated, errores=len(errors))
    return {"creados": created, "actualizados": updated, "errores": errors}


def import_concepts(db: Session, client: Client, filename: str, content: bytes, actor: str) -> dict:
    existing = {c.code: c for c in client.concepts}
    created = updated = 0
    errors = []
    for row, data in _rows(filename, content, CONCEPT_ALIASES, ["codigo", "descripcion"]):
        code = tabular.cell_str(data.get("codigo")).upper()
        desc = tabular.cell_str(data.get("descripcion"))
        if not code and not desc:
            continue
        if not code or not desc:
            errors.append(f"Fila {row}: falta código o descripción")
            continue
        try:
            fields = {
                "system_code": tabular.cell_str(data.get("codigo_sistema")).upper(),
                "description": desc,
                "novedad_tipo": _key_from_label(data.get("tipo"), NOVEDAD_TIPOS, "otro"),
                "concept_class": _key_from_label(data.get("clase"), CONCEPTO_CLASES, "remunerativo"),
                "calc_mode": _key_from_label(data.get("calculo"), CALC_MODOS, "informativo"),
                "divisor": tabular.parse_decimal(data.get("divisor")),
                "factor": tabular.parse_decimal(data.get("factor")) or Decimal(1),
                "unit_value": tabular.parse_decimal(data.get("valor")),
                "percentage": tabular.parse_decimal(data.get("porcentaje")),
                "automatic": _yes(data.get("automatico")),
            }
            orden = tabular.parse_decimal(data.get("orden"))
        except ValueError as exc:
            errors.append(f"Fila {row}: {exc}")
            continue
        concept = existing.get(code)
        if concept is None:
            concept = Concept(client_id=client.id, code=code)
            db.add(concept)
            existing[code] = concept
            created += 1
        else:
            updated += 1
        for k, v in fields.items():
            setattr(concept, k, v)
        if orden is not None:
            concept.order_index = int(orden)
    audit.log(db, actor, "conceptos_importados", entity="cliente", entity_id=client.id, client_id=client.id,
              archivo=filename, nuevos=created, actualizados=updated, errores=len(errors))
    return {"creados": created, "actualizados": updated, "errores": errors}


def parse_vigencia(value) -> tuple[int, int]:
    if value is None or value == "":
        raise ValueError("falta la vigencia (mm/aaaa)")
    try:
        d = tabular.parse_date(value)
        return d.year, d.month
    except ValueError:
        pass
    text = str(value).strip().replace("-", "/")
    parts = text.split("/")
    if len(parts) == 2:
        a, b = parts
        month, year = (int(a), int(b)) if len(a) <= 2 else (int(b), int(a))
        if 1 <= month <= 12 and year > 1900:
            return year, month
    raise ValueError(f"vigencia '{value}' inválida (usar mm/aaaa)")


def import_scales(db: Session, client: Client, filename: str, content: bytes, actor: str) -> dict:
    created = updated = 0
    errors = []
    for row, data in _rows(filename, content, SCALE_ALIASES, ["categoria", "basico", "vigencia"]):
        cat = tabular.cell_str(data.get("categoria"))
        if not cat:
            continue
        try:
            amount = tabular.parse_decimal(data.get("basico"))
            if amount is None or amount <= 0:
                raise ValueError("básico vacío o no positivo")
            year, month = parse_vigencia(data.get("vigencia"))
        except ValueError as exc:
            errors.append(f"Fila {row}: {exc}")
            continue
        n = upsert_scale(db, client, cat, amount, year, month, f"importado de {filename}")
        created += n
        updated += 1 - n
    audit.log(db, actor, "escalas_importadas", entity="cliente", entity_id=client.id, client_id=client.id,
              archivo=filename, nuevas=created, actualizadas=updated, errores=len(errors))
    return {"creados": created, "actualizados": updated, "errores": errors}


def upsert_scale(db: Session, client: Client, category: str, amount: Decimal, year: int, month: int,
                 source: str) -> int:
    sc = db.scalar(select(SalaryScale).where(SalaryScale.client_id == client.id, SalaryScale.category == category,
                                             SalaryScale.valid_year == year, SalaryScale.valid_month == month))
    if sc is None:
        db.add(SalaryScale(client_id=client.id, category=category, amount=amount, valid_year=year,
                           valid_month=month, source=source))
        db.flush()
        return 1
    sc.amount, sc.source = amount, source
    return 0


# ------------------------------------------------------------------ plantillas

TEMPLATES = {
    "novedades": ("Novedades", ["Legajo", "Apellido y nombre", "Código", "Cantidad", "Desde", "Hasta", "Importe",
                                "Observaciones"],
                  [["101", "Pérez, Juan", "VAC", 14, "01/12/2026", "14/12/2026", None, ""]]),
    "empleados": ("Nómina", ["Legajo", "Apellido y nombre", "CUIL", "Categoría", "Fecha ingreso", "Sindicato"],
                  [["101", "Pérez, Juan", "20-12345678-9", "Administrativo A", "01/03/2020", "SEFA"]]),
    "conceptos": ("Conceptos", ["Código", "Código sistema", "Descripción", "Tipo novedad", "Clase", "Cálculo",
                                "Divisor", "Factor", "Valor unitario", "Porcentaje", "Automático", "Orden"],
                  [["VAC", "150", "Vacaciones", "vacaciones", "remunerativo", "dias_basico", 25, 1, None, None,
                    "no", 20]]),
    "escalas": ("Escalas", ["Categoría", "Básico", "Vigencia desde"], [["Administrativo A", 1000000, "12/2026"]]),
}


def template_bytes(name: str) -> bytes:
    title, headers, example = TEMPLATES[name]
    wb = Workbook()
    ws = wb.active
    ws.title = title
    for i, h in enumerate(headers, start=1):
        c = ws.cell(row=1, column=i, value=h)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F3A5F")
        ws.column_dimensions[c.column_letter].width = max(14, len(h) + 4)
    for r, row in enumerate(example, start=2):
        for i, v in enumerate(row, start=1):
            ws.cell(row=r, column=i, value=v)
    if name == "conceptos":
        ref = wb.create_sheet("Referencias")
        ref.append(["Tipos de novedad"] + list(NOVEDAD_TIPOS))
        ref.append(["Clases"] + list(CONCEPTO_CLASES))
        ref.append(["Formas de cálculo"] + list(CALC_MODOS))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
