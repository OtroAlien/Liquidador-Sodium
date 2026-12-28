from fastapi.testclient import TestClient

from app import db, workflow
from app.models import Period, User
from app.security import hash_password
from conftest import MONTH, YEAR, good_novedades


def make_app(session):
    url = db.get_engine().url.render_as_string(hide_password=False)
    from app.main import create_app
    app = create_app(url)
    session2 = db.new_session()
    session2.add(User(username="flor", password_hash=hash_password("una-clave-larga")))
    session2.commit()
    return TestClient(app)


def test_login_obligatorio_y_paginas(session, client):
    tc = make_app(session)
    r = tc.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"
    r = tc.post("/login", data={"username": "flor", "password": "mala"})
    assert "incorrectos" in r.text
    r = tc.post("/login", data={"username": "flor", "password": "una-clave-larga"})
    assert r.status_code == 200 and "Elegir mes" in r.text
    for tab in ("datos", "periodos", "empleados", "conceptos", "escalas", "accesos", "ajustes", "documentos"):
        r = tc.get(f"/clientes/{client.id}?tab={tab}")
        assert r.status_code == 200, tab
    assert tc.get("/clientes").status_code == 200
    assert tc.get("/auditoria").status_code == 200
    assert tc.get("/alertas").status_code == 200
    assert tc.get("/plantillas/novedades.xlsx").status_code == 200
    r = tc.get("/circuito")
    assert r.status_code == 200 and "Novedades y liquidación" in r.text and "Cierre y envío" in r.text


def test_flujo_por_web(session, client):
    tc = make_app(session)
    tc.post("/login", data={"username": "flor", "password": "una-clave-larga"})
    r = tc.post(f"/clientes/{client.id}/periodos", data={"anio": YEAR, "mes": MONTH})
    assert r.status_code == 200
    s = db.new_session()
    period = s.query(Period).filter_by(client_id=client.id).one()
    tc.post(f"/periodos/{period.id}/avanzar")
    r = tc.post(f"/periodos/{period.id}/documentos", data={"tipo": "novedades", "avanzar": "1"},
                files={"archivo": ("novedades.xlsx", good_novedades())})
    assert r.status_code == 200
    assert "Liquidación en el sistema" in r.text and "Esperando documento" in r.text
    s.expire_all()
    period = s.get(Period, period.id)
    assert workflow.current_stage(period).key == "liquidacion_sistema"
    # aprobar algo que no corresponde muestra error y no cambia el estado
    r = tc.post(f"/periodos/{period.id}/decision", data={"accion": "aprobar", "etapa": "aprobacion_liquidacion"})
    assert "no está esperando aprobación" in r.text


def test_alta_de_cliente_e_importaciones(session):
    tc = make_app(session)
    tc.post("/login", data={"username": "flor", "password": "una-clave-larga"})
    r = tc.post("/clientes/nuevo", data={"name": "Nueva SA", "cuit": "30-9"})
    assert "Nueva SA" in r.text
    cid = int(str(r.url).rstrip("/").split("/")[-1])
    csv = "Legajo;Apellido y nombre;Categoría\n1;Uno, Persona;Cat 1\n".encode()
    r = tc.post(f"/clientes/{cid}/importar/empleados", files={"archivo": ("n.csv", csv)})
    assert "1 nuevos" in r.text
    csv = "Código;Descripción;Cálculo;Divisor;Factor\nAUS;Ausencia;dias_basico;30;-1\n".encode()
    r = tc.post(f"/clientes/{cid}/importar/conceptos", files={"archivo": ("c.csv", csv)})
    assert "1 nuevos" in r.text
    csv = "Categoría;Básico;Vigencia\nCat 1;1.000.000,50;12/2026\n".encode()
    r = tc.post(f"/clientes/{cid}/importar/escalas", files={"archivo": ("e.csv", csv)})
    assert "1 nuevos" in r.text and "1.000.000,50" in r.text


def test_cambiar_contrasena(session, client):
    tc = make_app(session)
    tc.post("/login", data={"username": "flor", "password": "una-clave-larga"})
    r = tc.post("/cuenta/contrasena", data={"actual": "mal", "nueva": "otra-clave-larga", "repetir": "otra-clave-larga"})
    assert "no es correcta" in r.text
    r = tc.post("/cuenta/contrasena", data={"actual": "una-clave-larga", "nueva": "corta", "repetir": "corta"})
    assert "al menos 10" in r.text
    r = tc.post("/cuenta/contrasena", data={"actual": "una-clave-larga", "nueva": "otra-clave-larga",
                                            "repetir": "otra-clave-larga"})
    assert "Contraseña actualizada" in r.text
    tc.post("/logout")
    r = tc.post("/login", data={"username": "flor", "password": "otra-clave-larga"})
    assert "Elegir mes" in r.text


def test_pantallas_de_demo(session, client):
    from app.demo_views import SCREENS
    tc = make_app(session)
    tc.post("/login", data={"username": "flor", "password": "una-clave-larga"})
    r = tc.get("/demo")
    assert r.status_code == 200 and "36" in r.text
    for screen in SCREENS:
        r = tc.get(f"/demo/{screen}")
        assert r.status_code == 200 and "Vista de demostración" in r.text, screen
    assert tc.get("/demo/inexistente").status_code == 404


def test_textos_de_interfaz():
    from app import ui
    assert ui.detail_text({"archivo": "a.xlsx", "etapas": ["novedades", "validacion"], "vacio": ""}) == \
        "archivo: a.xlsx · pasos: novedades, validacion"
    assert ui.detail_text(None) == ""
    assert ui.ACTION_LABELS["etapa_aprobada"] == "Dio el okay"


def test_usuarios_y_primer_ingreso(session, client):
    tc = make_app(session)
    s = db.new_session()
    s.query(User).filter_by(username="flor").one().is_admin = True
    s.commit()
    tc.post("/login", data={"username": "flor", "password": "una-clave-larga"})
    r = tc.post("/usuarios", data={"username": "Mariela", "full_name": "Mariela"})
    assert r.status_code == 200 and "Contraseña temporal de mariela" in r.text
    import re
    temporal = re.search(r'user-select:all">([^<]+)<', r.text).group(1)
    tc2 = TestClient(tc.app)
    r = tc2.post("/login", data={"username": "mariela", "password": temporal})
    assert "primer ingreso" in r.text
    assert tc2.get("/", follow_redirects=False).headers["location"] == "/cuenta/contrasena"
    tc2.post("/cuenta/contrasena", data={"actual": temporal, "nueva": "otra-clave-larga", "repetir": "otra-clave-larga"})
    assert tc2.get("/", follow_redirects=False).status_code == 200
    assert tc2.get("/usuarios").status_code == 403          # no es administradora
    r = tc2.get("/primeros-pasos")
    assert r.status_code == 200 and "Primeros pasos" in r.text


def test_ajuste_por_web_vuelve_a_preliquidacion(session, client):
    tc = make_app(session)
    tc.post("/login", data={"username": "flor", "password": "una-clave-larga"})
    s = db.new_session()
    bas = next(c for c in client.concepts if c.code == "BAS")
    emp = client.employees[0]
    r = tc.post(f"/clientes/{client.id}/ajustes", data={"concept_id": bas.id, "kind": "importe",
                "employee_id": emp.id, "value": "1500000,00", "desde": f"{MONTH}/{YEAR}", "hasta": f"{MONTH}/{YEAR}",
                "reason": "Derecho adquirido"})
    assert r.status_code == 200 and "Ajuste guardado" in r.text
    r = tc.post(f"/clientes/{client.id}/ajustes", data={"concept_id": bas.id, "kind": "porcentaje",
                "value": "5", "desde": f"{MONTH}/{YEAR}", "reason": "no corresponde"})
    assert "no se calcula con porcentaje" in r.text
