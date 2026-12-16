"""Carga un cliente ficticio de demostración y genera una planilla de novedades de ejemplo.

Uso:  python scripts/demo.py
Crea "Empresa Demo (ficticia)" con nómina, tabla de conceptos y escala, y deja
la planilla de ejemplo en data/ejemplos/novedades_demo.xlsx.

Los conceptos y porcentajes son SOLO de ejemplo para probar el flujo; no son
una configuración de liquidación válida para ningún convenio.
"""
from __future__ import annotations

import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from openpyxl import Workbook  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app import audit, config, db  # noqa: E402
from app.models import Client, Concept, Employee, SalaryScale  # noqa: E402

NAME = "Empresa Demo (ficticia)"

CONCEPTS = [
    # code, sys, desc, tipo, clase, modo, divisor, factor, valor, pct, auto, orden
    ("BAS", "100", "Sueldo básico", "otro", "remunerativo", "basico_escala", None, 1, None, None, True, 1),
    ("VAC", "150", "Vacaciones (ejemplo)", "vacaciones", "remunerativo", "dias_basico", 25, 1, None, None, False, 20),
    ("LSG", "200", "Licencia sin goce", "licencia_sin_goce", "remunerativo", "dias_basico", 30, -1, None, None, False, 30),
    ("AUS", "210", "Días no trabajados", "dias_no_trabajados", "remunerativo", "dias_basico", 30, -1, None, None, False, 31),
    ("MAT", "220", "Licencia por maternidad", "maternidad", "remunerativo", "informativo", None, 1, None, None, False, 40),
    ("PAT", "230", "Licencia por paternidad", "paternidad", "remunerativo", "informativo", None, 1, None, None, False, 41),
    ("EST", "240", "Licencia por estudio", "estudio", "remunerativo", "informativo", None, 1, None, None, False, 42),
    ("HE50", "300", "Horas extra 50%", "horas_extra", "remunerativo", "horas_basico", 200, Decimal("1.5"), None, None, False, 50),
    ("PRE", "400", "Premio (no remunerativo)", "otro", "no_remunerativo", "importe_informado", None, 1, None, None, False, 60),
    ("JUB", "500", "Jubilación (ejemplo)", "otro", "descuento", "porcentaje_remunerativo", None, -1, None, 11, True, 900),
    ("OS", "520", "Obra social (ejemplo)", "otro", "descuento", "porcentaje_remunerativo", None, -1, None, 3, True, 910),
]
EMPLOYEES = [
    ("101", "Gómez, Ana", "27-11111111-1", "Administrativo A"),
    ("102", "Ruiz, Carlos", "20-22222222-2", "Administrativo B"),
    ("103", "Sosa, Laura", "27-33333333-3", "Administrativo A"),
    ("104", "Paz, Martín", "20-44444444-4", "Maestranza"),
]
SCALES = [("Administrativo A", "1250000"), ("Administrativo B", "1100000"), ("Maestranza", "980000")]


def main():
    db.init_engine()
    today = date.today()
    with db.new_session() as s:
        if s.scalar(select(Client).where(Client.name == NAME)):
            print("El cliente de demostración ya existe.")
        else:
            c = Client(name=NAME, legal_name="Demo SA", cuit="30-00000000-0", payroll_system="(a definir)",
                       notes="Cliente ficticio para probar el flujo.")
            s.add(c)
            s.flush()
            for code, sysc, desc, tipo, clase, modo, div, fac, val, pct, auto, orden in CONCEPTS:
                s.add(Concept(client_id=c.id, code=code, system_code=sysc, description=desc, novedad_tipo=tipo,
                              concept_class=clase, calc_mode=modo, divisor=Decimal(div) if div else None,
                              factor=Decimal(fac), unit_value=val, percentage=Decimal(pct) if pct else None,
                              automatic=auto, order_index=orden))
            for leg, name, cuil, cat in EMPLOYEES:
                s.add(Employee(client_id=c.id, legajo=leg, full_name=name, cuil=cuil, category=cat))
            for cat, amount in SCALES:
                s.add(SalaryScale(client_id=c.id, category=cat, amount=Decimal(amount), valid_year=today.year,
                                  valid_month=today.month, source="ejemplo"))
            audit.log(s, "consola", "cliente_demo_creado", entity="cliente", entity_id=c.id, client_id=c.id)
            s.commit()
            print(f"Cliente '{NAME}' creado.")

    out = config.DATA_DIR / "ejemplos"
    out.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "Novedades"
    ws.append([f"Novedades {today.month:02d}/{today.year} - {NAME}"])
    ws.append([])
    ws.append(["Legajo", "Apellido y nombre", "Código", "Cantidad", "Desde", "Hasta", "Importe", "Observaciones"])
    y, m = today.year, today.month
    ws.append(["101", "Gómez, Ana", "VAC", 10, date(y, m, 1), date(y, m, 10), None, ""])
    ws.append(["102", "Ruiz, Carlos", "AUS", 2, date(y, m, 15), date(y, m, 16), None, "Injustificadas"])
    ws.append(["102", "Ruiz, Carlos", "HE50", 8, None, None, None, ""])
    ws.append(["103", "Sosa, Laura", "PRE", None, None, None, 50000, "Premio presentismo"])
    ws.append(["104", "Paz, Martín", "LSG", 5, date(y, m, 20), date(y, m, 24), None, ""])
    path = out / "novedades_demo.xlsx"
    wb.save(path)
    print(f"Planilla de ejemplo: {path}")


if __name__ == "__main__":
    main()
