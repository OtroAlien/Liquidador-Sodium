from __future__ import annotations

import io
import os
import sys
import tempfile
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("LIQ_DATA_DIR", tempfile.mkdtemp(prefix="liq_test_"))

from openpyxl import Workbook  # noqa: E402

from app import config, db  # noqa: E402
from app.models import Client, Concept, Employee, SalaryScale  # noqa: E402

YEAR, MONTH = 2026, 12


@pytest.fixture
def session(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DOCS_DIR", tmp_path / "docs")
    config.DOCS_DIR.mkdir()
    db.init_engine(f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    s = db.new_session()
    yield s
    s.close()


def C(code, sysc, desc, tipo, clase, modo, div=None, fac=1, val=None, pct=None, auto=False, orden=100):
    return dict(code=code, system_code=sysc, description=desc, novedad_tipo=tipo, concept_class=clase,
                calc_mode=modo, divisor=Decimal(div) if div else None, factor=Decimal(str(fac)),
                unit_value=Decimal(val) if val else None, percentage=Decimal(pct) if pct else None,
                automatic=auto, order_index=orden)


CONCEPTS = [
    C("BAS", "100", "Básico", "otro", "remunerativo", "basico_escala", auto=True, orden=1),
    C("VAC", "150", "Vacaciones", "vacaciones", "remunerativo", "dias_basico", div=25, orden=20),
    C("LSG", "200", "Licencia sin goce", "licencia_sin_goce", "remunerativo", "dias_basico", div=30, fac=-1, orden=30),
    C("AUS", "210", "Días no trabajados", "dias_no_trabajados", "remunerativo", "dias_basico", div=30, fac=-1),
    C("MAT", "220", "Maternidad", "maternidad", "remunerativo", "informativo"),
    C("HE50", "300", "Horas extra 50%", "horas_extra", "remunerativo", "horas_basico", div=200, fac="1.5"),
    C("PRE", "400", "Premio", "otro", "no_remunerativo", "importe_informado"),
    C("JUB", "500", "Jubilación", "otro", "descuento", "porcentaje_remunerativo", fac=-1, pct=11, auto=True, orden=900),
]


@pytest.fixture
def client(session):
    c = Client(name="Cliente Test", cuit="30-1", contact_emails="rrhh@example.com")
    session.add(c)
    session.flush()
    for kw in CONCEPTS:
        session.add(Concept(client_id=c.id, **kw))
    for leg, name, cat in [("101", "Gómez, Ana", "Adm A"), ("102", "Ruiz, Carlos", "Adm B")]:
        session.add(Employee(client_id=c.id, legajo=leg, full_name=name, category=cat))
    session.add(SalaryScale(client_id=c.id, category="Adm A", amount=Decimal("1000000"), valid_year=YEAR,
                            valid_month=MONTH))
    session.add(SalaryScale(client_id=c.id, category="Adm B", amount=Decimal("900000"), valid_year=YEAR,
                            valid_month=MONTH))
    session.commit()
    session.refresh(c)
    return c


def xlsx(rows: list[list], preamble: int = 0) -> bytes:
    wb = Workbook()
    ws = wb.active
    for _ in range(preamble):
        ws.append(["Planilla de novedades"])
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


HEADER = ["Legajo", "Apellido y nombre", "Código", "Cantidad", "Desde", "Hasta", "Importe", "Observaciones"]


def good_novedades() -> bytes:
    return xlsx([HEADER,
                 ["101", "Gómez, Ana", "VAC", 10, date(YEAR, MONTH, 1), date(YEAR, MONTH, 10), None, ""],
                 ["102", "Ruiz Carlos", "HE50", 8, None, None, None, ""],
                 ["102", "Ruiz Carlos", "PRE", None, None, None, "50.000,00", ""]], preamble=1)
