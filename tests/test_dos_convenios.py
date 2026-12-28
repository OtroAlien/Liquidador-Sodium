"""Caso de prueba de la reunión: una empresa, un empleado en convenio y otro fuera de convenio."""
from datetime import date
from decimal import Decimal

from app import importers, preliquidacion, workflow
from app.models import Client, Employee, SalaryScale
from conftest import MONTH, YEAR


def _empresa(session):
    c = Client(name="Empresa de prueba")
    session.add(c)
    session.flush()
    importers.add_starter_concepts(session, c, "test")
    session.flush()
    session.refresh(c)
    con = {x.code: x for x in c.concepts}
    # completar lo del convenio (valores de ejemplo para el test)
    con["ANT"].percentage, con["ANT"].active = Decimal(1), True
    con["PRES"].percentage, con["PRES"].active = Decimal("8.33"), True
    con["SIND"].percentage, con["SIND"].active = Decimal(2), True
    session.add_all([
        SalaryScale(client_id=c.id, category="Vendedor B", amount=Decimal("1200000"), valid_year=YEAR,
                    valid_month=MONTH),
        Employee(client_id=c.id, legajo="1", full_name="En convenio", category="Vendedor B",
                 convenio="CCT 130/75", hire_date=date(2021, 3, 1)),
        Employee(client_id=c.id, legajo="2", full_name="Fuera de convenio", category="Gerente",
                 hire_date=date(2015, 1, 1), basic_salary=Decimal("2500000")),
    ])
    session.flush()
    session.refresh(c)
    return c


def test_dos_convenios_en_una_empresa(session):
    c = _empresa(session)
    res = preliquidacion.compute(c, YEAR, MONTH, [])
    assert res.errors == []
    by = {(ln.legajo, ln.code): ln.amount for ln in res.lines}
    # en convenio: básico de escala, 5 años de antigüedad al 31/12/2026, presentismo sobre básico + antigüedad
    assert by[("1", "BAS")] == Decimal("1200000.00")
    assert by[("1", "ANT")] == Decimal("60000.00")            # 1.200.000 × 1% × 5
    assert by[("1", "PRES")] == Decimal("104958.00")          # 1.260.000 × 8,33%
    rem1 = Decimal("1364958.00")
    assert by[("1", "JUB")] == Decimal("-150145.38")          # 11% de 1.364.958
    assert by[("1", "PAMI")] == Decimal("-40948.74")
    assert by[("1", "OS")] == Decimal("-40948.74")
    assert by[("1", "SIND")] == Decimal("-27299.16")          # 2% de 1.364.958
    s1 = next(s for s in res.summaries if s.legajo == "1")
    assert s1.remunerativo == rem1
    assert s1.neto == rem1 - Decimal("150145.38") - 2 * Decimal("40948.74") - Decimal("27299.16")
    # fuera de convenio: sueldo pactado, sin antigüedad, presentismo ni cuota sindical
    assert by[("2", "BAS")] == Decimal("2500000.00")
    assert ("2", "ANT") not in by and ("2", "PRES") not in by and ("2", "SIND") not in by
    s2 = next(s for s in res.summaries if s.legajo == "2")
    assert s2.neto == Decimal("2500000.00") - Decimal("275000.00") - 2 * Decimal("75000.00")


def test_escala_no_bloquea_por_el_fuera_de_convenio(session):
    c = _empresa(session)
    st = preliquidacion.scale_status(c, YEAR, MONTH)
    assert st["categories"] == ["Vendedor B"] and st["missing"] == [] and st["pactados"] == ["2"]


def test_pactado_por_debajo_del_convenio_avisa(session):
    c = _empresa(session)
    emp = next(e for e in c.employees if e.legajo == "1")
    emp.basic_salary = Decimal("1000000")
    res = preliquidacion.compute(c, YEAR, MONTH, [])
    assert any("no puede estar por debajo" in w for w in res.warnings)


def test_base_con_concepto_posterior_es_error(session):
    c = _empresa(session)
    con = {x.code: x for x in c.concepts}
    con["ANT"].base_codes = "BAS PRES"   # PRES se calcula después que ANT
    res = preliquidacion.compute(c, YEAR, MONTH, [])
    assert any("se calcula después" in e for e in res.errors)


def test_antiguedad_cuenta_anios_completos():
    assert preliquidacion.years_of_service(date(2021, 12, 31), 2026, 12) == 5
    assert preliquidacion.years_of_service(date(2022, 1, 1), 2026, 12) == 4
    assert preliquidacion.years_of_service(date(2026, 12, 15), 2026, 12) == 0


def _ajuste(session, c, code, kind, value=None, legajo=None, desde=(YEAR, MONTH), hasta=(YEAR, MONTH)):
    from app.models import Adjustment
    con = next(x for x in c.concepts if x.code == code)
    emp = next((e for e in c.employees if e.legajo == legajo), None)
    session.add(Adjustment(client_id=c.id, concept_id=con.id, employee_id=emp.id if emp else None, kind=kind,
                           value=Decimal(value) if value is not None else None, from_year=desde[0],
                           from_month=desde[1], to_year=hasta[0] if hasta else None,
                           to_month=hasta[1] if hasta else None, reason="caso de prueba", created_by="test"))
    session.flush()
    session.refresh(c)


def test_ajuste_porcentaje_de_antiguedad_por_encima_del_convenio(session):
    c = _empresa(session)
    _ajuste(session, c, "ANT", "porcentaje", "2", legajo="1", hasta=None)
    res = preliquidacion.compute(c, YEAR, MONTH, [])
    by = {(ln.legajo, ln.code): ln.amount for ln in res.lines}
    assert by[("1", "ANT")] == Decimal("120000.00")           # 1.200.000 × 2% × 5
    assert by[("1", "PRES")] == Decimal("109956.00")          # (1.200.000 + 120.000) × 8,33%
    assert any("ANT" in a and "caso de prueba" in a for a in res.adjustments)


def test_ajuste_importe_fijo_no_aplicar_y_concepto_agregado(session):
    c = _empresa(session)
    _ajuste(session, c, "SIND", "no_aplicar", legajo="1")
    _ajuste(session, c, "HE50", "importe", "50000", legajo="2")      # pago excepcional sin novedad
    _ajuste(session, c, "OS", "importe", "70000", legajo="2")         # descuento: el signo lo pone el concepto
    res = preliquidacion.compute(c, YEAR, MONTH, [])
    by = {(ln.legajo, ln.code): ln.amount for ln in res.lines}
    assert ("1", "SIND") not in by
    assert by[("2", "HE50")] == Decimal("50000.00")
    assert by[("2", "JUB")] == Decimal("-280500.00")          # 11% de 2.550.000: el agregado entra en la base
    assert by[("2", "OS")] == Decimal("-70000.00")


def test_ajuste_fuera_del_rango_no_aplica(session):
    c = _empresa(session)
    _ajuste(session, c, "BAS", "importe", "1", legajo="2", desde=(YEAR + 1, 1), hasta=None)
    res = preliquidacion.compute(c, YEAR, MONTH, [])
    assert {(ln.legajo, ln.code): ln.amount for ln in res.lines}[("2", "BAS")] == Decimal("2500000.00")
