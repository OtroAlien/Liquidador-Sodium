import io
from decimal import Decimal

from openpyxl import load_workbook

from app import comparacion, preliquidacion
from app.models import NoveltyLine
from conftest import MONTH, YEAR


def nl(client, legajo, code, qty=None, amount=None, row=2):
    emp = next(e for e in client.employees if e.legajo == legajo)
    con = next(c for c in client.concepts if c.code == code)
    return NoveltyLine(row_number=row, legajo=legajo, employee_id=emp.id, concept_id=con.id, concept=con,
                       employee=emp, code=code, quantity=Decimal(qty) if qty else None,
                       amount=Decimal(amount) if amount else None, status="ok")


def test_calculo(client):
    lines = [nl(client, "101", "VAC", 10), nl(client, "102", "HE50", 8, row=3), nl(client, "102", "PRE", None, "50000", 4),
             nl(client, "102", "AUS", 2, row=5)]
    res = preliquidacion.compute(client, YEAR, MONTH, lines)
    assert res.errors == []
    by = {(ln.legajo, ln.code): ln.amount for ln in res.lines}
    assert by[("101", "BAS")] == Decimal("1000000.00")
    assert by[("101", "VAC")] == Decimal("400000.00")          # 1.000.000 / 25 * 10
    assert by[("101", "JUB")] == Decimal("-154000.00")         # 11% de 1.400.000
    assert by[("102", "HE50")] == Decimal("54000.00")          # 900.000 / 200 * 8 * 1,5
    assert by[("102", "AUS")] == Decimal("-60000.00")          # 900.000 / 30 * 2 * -1
    assert by[("102", "PRE")] == Decimal("50000.00")
    s102 = next(s for s in res.summaries if s.legajo == "102")
    assert s102.remunerativo == Decimal("894000.00")
    assert s102.descuentos == Decimal("-98340.00")
    assert s102.neto == Decimal("845660.00")


def test_redondeo_mitad_hacia_arriba(client):
    # 1.000.000 / 30 * 1 = 33.333,333... -> -33.333,33
    res = preliquidacion.compute(client, YEAR, MONTH, [nl(client, "101", "AUS", 1)])
    aus = next(ln for ln in res.lines if ln.code == "AUS")
    assert aus.amount == Decimal("-33333.33")


def test_sin_escala_es_error(client):
    client.employees[0].category = "Inexistente"
    res = preliquidacion.compute(client, YEAR, MONTH, [])
    assert any("no hay escala" in e for e in res.errors)


def test_escala_desactualizada(client):
    st = preliquidacion.scale_status(client, YEAR + 1, 1)
    assert st["missing"] == [] and set(st["outdated"]) == {"Adm A", "Adm B"}


def test_excel_generado(client):
    res = preliquidacion.compute(client, YEAR, MONTH, [nl(client, "101", "VAC", 10)])
    content = preliquidacion.build_workbook(client, YEAR, MONTH, res, {"x": "y"})
    wb = load_workbook(io.BytesIO(content))
    assert wb.sheetnames == ["Preliquidación", "Resumen", "Control"]
    assert wb["Preliquidación"]["A4"].value == "101"
    # agregar pestaña a una planilla de trabajo existente sin tocar las otras
    base = io.BytesIO()
    from openpyxl import Workbook
    w = Workbook()
    w.active.title = "Datos"
    w.active["A1"] = "original"
    w.save(base)
    out = preliquidacion.add_period_sheet(base.getvalue(), "trabajo.xlsx", YEAR, MONTH, res)
    wb2 = load_workbook(io.BytesIO(out))
    assert wb2.sheetnames == ["Datos", f"Preliq {MONTH:02d}-{YEAR}"]
    assert wb2["Datos"]["A1"].value == "original"


def _system_csv(lines, overrides=None):
    rows = ["Legajo;Código;Importe"]
    for ln in lines:
        amount = Decimal(ln["amount"])
        if overrides and (ln["legajo"], ln["payroll_code"]) in overrides:
            amount = overrides[(ln["legajo"], ln["payroll_code"])]
        if amount:
            rows.append(f"{ln['legajo']};{ln['payroll_code']};{str(amount).replace('.', ',')}")
    return "\n".join(rows).encode()


def test_comparacion_exacta_y_diferencias(client):
    res = preliquidacion.compute(client, YEAR, MONTH, [nl(client, "101", "VAC", 10)])
    pre = [ln.as_dict() for ln in res.lines]
    ok = comparacion.parse_system_file("sis.csv", _system_csv(pre))
    assert comparacion.compare(pre, ok) == []

    bad = comparacion.parse_system_file("sis.csv", _system_csv(pre, {("101", "150"): Decimal("400000.01")}))
    diffs = comparacion.compare(pre, bad)
    assert len(diffs) == 1
    d = diffs[0]
    assert d["tipo"] == "importe_distinto" and d["codigo"] == "150"
    assert d["preliquidacion"] == "400000.00" and d["sistema"] == "400000.01" and d["filas_sistema"] == [3]

    extra = _system_csv(pre) + b"\n102;999;100,00"
    diffs = comparacion.compare(pre, comparacion.parse_system_file("sis.csv", extra))
    assert diffs[0]["tipo"] == "falta_en_preliquidacion"
