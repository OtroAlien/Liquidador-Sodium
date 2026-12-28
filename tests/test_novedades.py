from datetime import date
from decimal import Decimal

from app import novedades
from conftest import HEADER, MONTH, YEAR, good_novedades, xlsx


def parse(client, content, name="nov.xlsx"):
    return novedades.parse(name, content, client, YEAR, MONTH)


def test_planilla_correcta(client):
    res = parse(client, good_novedades())
    assert res.errors == 0
    assert len(res.lines) == 3
    assert res.header_row == 2
    vac = res.lines[0]
    assert vac.employee.legajo == "101" and vac.concept.code == "VAC" and vac.quantity == Decimal(10)
    assert res.lines[2].amount == Decimal("50000.00")  # formato argentino


def test_codigo_y_legajo_inexistentes(client):
    res = parse(client, xlsx([HEADER, ["999", "Nadie", "VAC", 1], ["101", "Gómez, Ana", "XYZ", 1]]))
    msgs = [i["message"] for ln in res.lines for i in ln.issues]
    assert any("999 no existe" in m for m in msgs)
    assert any("XYZ no está en la tabla" in m for m in msgs)
    assert res.errors == 2


def test_falta_cantidad_e_importe(client):
    res = parse(client, xlsx([HEADER, ["101", "Gómez", "HE50", None], ["101", "Gómez", "PRE", None]]))
    msgs = [i["message"] for ln in res.lines for i in ln.issues if i["severity"] == "error"]
    assert any("Falta la cantidad" in m for m in msgs)
    assert any("Falta el importe" in m for m in msgs)


def test_fechas_fuera_de_periodo_e_invertidas(client):
    res = parse(client, xlsx([HEADER,
                              ["101", "Gómez", "VAC", 5, date(YEAR, MONTH - 2, 1), date(YEAR, MONTH - 2, 5)],
                              ["102", "Ruiz", "AUS", 2, date(YEAR, MONTH, 10), date(YEAR, MONTH, 9)]]))
    msgs = [i["message"] for ln in res.lines for i in ln.issues if i["severity"] == "error"]
    assert any("no corresponden al período" in m for m in msgs)
    assert any("posterior a la fecha hasta" in m for m in msgs)


def test_dias_inconsistentes_y_superposicion(client):
    res = parse(client, xlsx([HEADER,
                              ["101", "Gómez", "VAC", 7, date(YEAR, MONTH, 1), date(YEAR, MONTH, 10)],
                              ["101", "Gómez", "LSG", 3, date(YEAR, MONTH, 9), date(YEAR, MONTH, 11)]]))
    warns = [i["message"] for ln in res.lines for i in ln.issues if i["severity"] == "advertencia"]
    assert any("10 días corridos" in m for m in warns)
    assert any("Se superpone" in m for m in warns)


def test_exceso_de_dias_y_duplicados(client):
    res = parse(client, xlsx([HEADER, ["101", "Gómez", "VAC", 20], ["101", "Gómez", "LSG", 15],
                              ["102", "Ruiz", "AUS", 1], ["102", "Ruiz", "AUS", 1]]))
    msgs = [i["message"] for ln in res.lines for i in ln.issues if i["severity"] == "error"]
    assert any("suma 35 días" in m for m in msgs)
    assert any("duplicada" in m for m in msgs)


def test_nombre_no_coincide(client):
    res = parse(client, xlsx([HEADER, ["101", "Pérez, Juan", "AUS", 1]]))
    assert any("no coincide" in i["message"] for i in res.lines[0].issues)


def test_csv_con_punto_y_coma_y_mapeo_de_columnas(client):
    client.novedades_column_map = {"legajo": "Nro Emp", "codigo": "Cod Nov"}
    content = "Nro Emp;Cod Nov;Cantidad\n101;AUS;2\n".encode("cp1252")
    res = parse(client, content, "nov.csv")
    assert res.errors == 0 and res.lines[0].concept.code == "AUS"


def test_archivo_sin_encabezados(client):
    res = parse(client, xlsx([["a", "b"], [1, 2]]))
    assert res.errors == 1 and "encabezados" in res.general[0]["message"]


def test_empleados_sin_novedades_informados(client):
    res = parse(client, xlsx([HEADER, ["101", "Gómez", "AUS", 1]]))
    assert any("sin novedades" in g["message"] and "102" in g["message"] for g in res.general)
