"""Datos de demostración: empresas FICTICIAS en distintas etapas del flujo.

Todos los nombres, CUIT, CUIL y documentos son inventados. Los archivos "del
sistema de liquidación", libros y cargas sociales son de ejemplo y lo dicen en
su nombre: sirven solo para recorrer el flujo en la demo.

Se carga con `python scripts/demo.py` o, en un servidor, con la variable
LIQ_DEMO_SEED=1 (solo si todavía no hay empresas de demostración).
"""
from __future__ import annotations

import calendar
import io
from datetime import date
from decimal import Decimal

from openpyxl import Workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import audit, storage, workflow
from .models import Client, ClientUnion, Concept, Employee, ExternalAccess, Period, SalaryScale, Union

ACTOR = "demo"
MARK = "(ficticia)"

CONCEPTS = [
    ("BAS", "100", "Sueldo básico", "otro", "remunerativo", "basico_escala", None, 1, None, True, 1),
    ("VAC", "150", "Vacaciones", "vacaciones", "remunerativo", "dias_basico", 25, 1, None, False, 20),
    ("LSG", "200", "Licencia sin goce", "licencia_sin_goce", "remunerativo", "dias_basico", 30, -1, None, False, 30),
    ("AUS", "210", "Días no trabajados", "dias_no_trabajados", "remunerativo", "dias_basico", 30, -1, None, False, 31),
    ("MAT", "220", "Licencia por maternidad", "maternidad", "remunerativo", "informativo", None, 1, None, False, 40),
    ("PAT", "230", "Licencia por paternidad", "paternidad", "remunerativo", "informativo", None, 1, None, False, 41),
    ("EST", "240", "Licencia por estudio", "estudio", "remunerativo", "informativo", None, 1, None, False, 42),
    ("HE50", "300", "Horas extra 50%", "horas_extra", "remunerativo", "horas_basico", 200, "1.5", None, False, 50),
    ("PRE", "400", "Premio no remunerativo", "otro", "no_remunerativo", "importe_informado", None, 1, None, False, 60),
    ("JUB", "500", "Jubilación (ejemplo)", "otro", "descuento", "porcentaje_remunerativo", None, -1, 11, True, 900),
    ("OS", "520", "Obra social (ejemplo)", "otro", "descuento", "porcentaje_remunerativo", None, -1, 3, True, 910),
]

HEADER = ["Legajo", "Apellido y nombre", "Código", "Cantidad", "Desde", "Hasta", "Importe", "Observaciones"]


def _prev(year: int, month: int) -> tuple[int, int]:
    return (year - 1, 12) if month == 1 else (year, month - 1)


def _xlsx(title: str, rows: list[list]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Novedades"
    ws.append([title])
    ws.append([])
    ws.append(HEADER)
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _example_doc(text: str) -> bytes:
    return f"DOCUMENTO DE EJEMPLO FICTICIO - solo para la demo\n{text}\n".encode()


def _client(db: Session, name, cuit, email, system_code, union_name, employees, scales, scale_period) -> Client:
    c = Client(name=f"{name} {MARK}", legal_name=f"{name} SRL", cuit=cuit, contact_emails=email,
               payroll_system="E-sueldos", payroll_company_code=system_code,
               notes="Empresa ficticia de demostración.")
    db.add(c)
    db.flush()
    for code, sysc, desc, tipo, clase, modo, div, fac, pct, auto, orden in CONCEPTS:
        db.add(Concept(client_id=c.id, code=code, system_code=sysc, description=desc, novedad_tipo=tipo,
                       concept_class=clase, calc_mode=modo, divisor=Decimal(div) if div else None,
                       factor=Decimal(str(fac)), percentage=Decimal(pct) if pct else None, automatic=auto,
                       order_index=orden))
    for leg, full, cuil, cat in employees:
        db.add(Employee(client_id=c.id, legajo=leg, full_name=full, cuil=cuil, category=cat,
                        union_name=union_name or ""))
    y, m = scale_period
    for cat, amount in scales.items():
        db.add(SalaryScale(client_id=c.id, category=cat, amount=Decimal(amount), valid_year=y, valid_month=m,
                           source="escala de ejemplo"))
    if union_name:
        union = db.scalar(select(Union).where(Union.name == union_name))
        if union is None:
            union = Union(name=union_name, import_format="excel")
            db.add(union)
            db.flush()
        db.add(ClientUnion(client_id=c.id, union_id=union.id, member_number="0000-EJEMPLO"))
    db.add(ExternalAccess(client_id=c.id, system="E-sueldos", url="https://www.esueldos.com.ar",
                          username="(a completar)", credential_ref="Gestor de contraseñas del estudio"))
    audit.log(db, ACTOR, "cliente_demo_creado", entity="cliente", entity_id=c.id, client_id=c.id)
    db.commit()
    db.refresh(c)
    return c


def _upload(db: Session, period: Period, kind: str, content: bytes, filename: str):
    doc, new = storage.save(db, client=period.client, period=period, kind=kind, filename=filename,
                            content=content, actor=ACTOR, notes="Archivo de ejemplo ficticio")
    if new:
        workflow.on_document_uploaded(db, period, kind, ACTOR)
    db.commit()


def _system_result(period: Period, tweak: dict | None = None) -> bytes:
    rows = ["Legajo;Codigo;Descripcion;Importe"]
    for ln in workflow.stage(period, "preliquidacion").result["lineas"]:
        amount = Decimal(ln["amount"])
        if tweak and (ln["legajo"], ln["code"]) in tweak:
            amount += tweak[(ln["legajo"], ln["code"])]
        if amount:
            rows.append(f"{ln['legajo']};{ln['payroll_code']};{ln['description']};{str(amount).replace('.', ',')}")
    return "\n".join(rows).encode()


def _go(db: Session, period: Period) -> str | None:
    st = workflow.advance(db, period, ACTOR)
    return st.key if st else None


def _run(db: Session, period: Period, novedades: bytes, until: str, tweak: dict | None = None):
    """Avanza el período hasta la etapa `until` usando archivos de ejemplo."""
    label = f"{period.month:02d}-{period.year}"
    _go(db, period)
    _upload(db, period, "novedades", novedades, f"Novedades_{label}.xlsx")
    if _go(db, period) != "liquidacion_sistema" or until == "liquidacion_sistema":
        return
    _upload(db, period, "liquidacion_sistema", _system_result(period, tweak), f"Resultado_sistema_EJEMPLO_{label}.csv")
    if _go(db, period) != "aprobacion_liquidacion" or until == "aprobacion_liquidacion":
        return
    workflow.approve(db, period, "aprobacion_liquidacion", ACTOR, "Aprobación de ejemplo")
    _go(db, period)
    _upload(db, period, "libro_sueldos", _example_doc("Libro de sueldos"), f"Libro_sueldos_EJEMPLO_{label}.txt")
    _upload(db, period, "cargas_sociales", _example_doc("Cargas sociales"), f"Cargas_sociales_EJEMPLO_{label}.txt")
    _go(db, period)
    if period.client.unions:
        _upload(db, period, "boleta_sindical", _example_doc("Boleta sindical"), f"Boleta_sindical_EJEMPLO_{label}.txt")
    else:
        workflow.mark_not_applicable(db, period, "boletas_sindicales", ACTOR, "Personal fuera de convenio")
    if _go(db, period) != "aprobacion_cargas" or until == "aprobacion_cargas":
        return
    workflow.approve(db, period, "aprobacion_cargas", ACTOR, "Aprobación de ejemplo")
    _upload(db, period, "recibos", _example_doc("Recibos"), f"Recibos_EJEMPLO_{label}.txt")
    _upload(db, period, "asientos", _example_doc("Asiento de sueldos"), f"Asiento_EJEMPLO_{label}.txt")
    if _go(db, period) != "envio" or until == "envio":
        return
    workflow.confirm(db, period, "envio", ACTOR, "Ejemplo: enviado al cliente")
    _go(db, period)


def seed(db: Session) -> bool:
    """Crea las empresas de demostración. Devuelve False si ya existían."""
    if db.scalar(select(Client).where(Client.name == f"Panadería La Espiga {MARK}")):
        return False
    today = date.today()
    y, m = today.year, today.month
    py, pm = _prev(y, m)
    last = calendar.monthrange(y, m)[1]
    d = lambda day: date(y, m, day)  # noqa: E731
    pd = lambda day: date(py, pm, day)  # noqa: E731

    # 1. Finalizada (y con historial del mes anterior)
    c1 = _client(db, "Panadería La Espiga", "30-71000001-1", "administracion@laespiga.example", "EMP-001",
                 "La Estrella",
                 [("1", "Acosta, Lucía", "27-30000001-1", "Maestro panadero"),
                  ("2", "Benítez, Jorge", "20-30000002-2", "Ayudante"),
                  ("3", "Castro, Romina", "27-30000003-3", "Vendedora"),
                  ("4", "Díaz, Pablo", "20-30000004-4", "Ayudante")],
                 {"Maestro panadero": "1180000", "Ayudante": "930000", "Vendedora": "960000"}, (py, pm))
    p = workflow.create_period(db, c1, py, pm, ACTOR)
    db.commit()
    _run(db, p, _xlsx("Novedades La Espiga", [["2", "Benítez, Jorge", "AUS", 1, pd(10), pd(10), None, ""]]), "fin")
    for sc in list(c1.scales):  # aumento de escala en el mes actual
        db.add(SalaryScale(client_id=c1.id, category=sc.category, amount=(sc.amount * Decimal("1.05")).quantize(
            Decimal("1")), valid_year=y, valid_month=m, source="escala de ejemplo (aumento 5%)"))
    db.commit()
    db.refresh(c1)
    p = workflow.create_period(db, c1, y, m, ACTOR)
    db.commit()
    _run(db, p, _xlsx("Novedades La Espiga", [
        ["1", "Acosta, Lucía", "VAC", 14, d(1), d(14), None, "Vacaciones de verano"],
        ["3", "Castro, Romina", "HE50", 6, None, None, None, ""],
        ["4", "Díaz, Pablo", "PAT", 2, d(9), d(10), None, "Nacimiento"]]), "fin")

    # 2. Esperando la aprobación de la liquidación
    c2 = _client(db, "Transportes del Sur", "30-71000002-2", "rrhh@transportesdelsur.example", "EMP-002",
                 "Camioneros",
                 [("10", "Fernández, Hugo", "20-31000010-1", "Chofer 1ra"),
                  ("11", "García, Matías", "20-31000011-2", "Chofer 1ra"),
                  ("12", "Herrera, Silvia", "27-31000012-3", "Administrativa"),
                  ("13", "Ibáñez, Raúl", "20-31000013-4", "Peón"),
                  ("14", "Juárez, Nicolás", "20-31000014-5", "Chofer 2da"),
                  ("15", "López, Daniela", "27-31000015-6", "Administrativa")],
                 {"Chofer 1ra": "1450000", "Chofer 2da": "1320000", "Administrativa": "1050000",
                  "Peón": "990000"}, (y, m))
    p = workflow.create_period(db, c2, y, m, ACTOR)
    db.commit()
    _run(db, p, _xlsx("Novedades Transportes del Sur", [
        ["10", "Fernández, Hugo", "HE50", 12, None, None, None, ""],
        ["11", "García, Matías", "HE50", 8, None, None, None, ""],
        ["13", "Ibáñez, Raúl", "LSG", 5, d(15), d(19), None, "Pedido personal"],
        ["15", "López, Daniela", "EST", 2, d(4), d(5), None, "Exámenes"],
        ["12", "Herrera, Silvia", "PRE", None, None, None, 80000, "Premio presentismo"]]), "aprobacion_liquidacion")

    # 3. Diferencias entre el sistema y la preliquidación
    c3 = _client(db, "Farmacia Central", "30-71000003-3", "contacto@farmaciacentral.example", "EMP-003", "SEFA",
                 [("100", "Martínez, Carla", "27-32000100-1", "Farmacéutica"),
                  ("101", "Núñez, Tomás", "20-32000101-2", "Cadete"),
                  ("102", "Ortiz, Valeria", "27-32000102-3", "Cajera")],
                 {"Farmacéutica": "1600000", "Cadete": "880000", "Cajera": "970000"}, (y, m))
    p = workflow.create_period(db, c3, y, m, ACTOR)
    db.commit()
    _run(db, p, _xlsx("Novedades Farmacia Central", [
        ["101", "Núñez, Tomás", "AUS", 2, d(11), d(12), None, ""],
        ["102", "Ortiz, Valeria", "HE50", 4, None, None, None, ""]]), "fin",
         tweak={("102", "HE50"): Decimal("1450.00"), ("100", "BAS"): Decimal("0.50")})

    # 4. Errores en la planilla de novedades
    c4 = _client(db, "Estudio Contable Norte", "30-71000004-4", "socios@estudionorte.example", "EMP-004", None,
                 [("7", "Paredes, Inés", "27-33000007-1", "Administrativa"),
                  ("8", "Quiroga, Esteban", "20-33000008-2", "Auxiliar")],
                 {"Administrativa": "1100000", "Auxiliar": "950000"}, (y, m))
    p = workflow.create_period(db, c4, y, m, ACTOR)
    db.commit()
    _run(db, p, _xlsx("Novedades Estudio Norte", [
        ["7", "Paredes, Inés", "VAC", 10, d(1), d(10), None, ""],
        ["9", "Romero, Ana", "AUS", 1, d(5), d(5), None, "Legajo que no existe"],
        ["8", "Quiroga, Esteban", "HX", 3, None, None, None, "Código que no está en la tabla"]]), "fin")

    # 5. Esperando la planilla de novedades
    c5 = _client(db, "Ferretería El Tornillo", "30-71000005-5", "ventas@eltornillo.example", "EMP-005", None,
                 [("21", "Sánchez, Diego", "20-34000021-1", "Vendedor"),
                  ("22", "Torres, Paula", "27-34000022-2", "Cajera"),
                  ("23", "Uriarte, Leandro", "20-34000023-3", "Depósito"),
                  ("24", "Vega, Julieta", "27-34000024-4", "Vendedor"),
                  ("25", "Zapata, Gustavo", "20-34000025-5", "Depósito")],
                 {"Vendedor": "1020000", "Cajera": "970000", "Depósito": "940000"}, (y, m))
    p = workflow.create_period(db, c5, y, m, ACTOR)
    db.commit()
    _go(db, p)

    # 6. Esperando la aprobación de cargas sociales
    c6 = _client(db, "Café Plaza", "30-71000006-6", "hola@cafeplaza.example", "EMP-006", None,
                 [("31", "Aguirre, Martina", "27-35000031-1", "Moza"),
                  ("32", "Blanco, Federico", "20-35000032-2", "Cocinero"),
                  ("33", "Cabrera, Sofía", "27-35000033-3", "Moza")],
                 {"Moza": "940000", "Cocinero": "1080000"}, (y, m))
    p = workflow.create_period(db, c6, y, m, ACTOR)
    db.commit()
    _run(db, p, _xlsx("Novedades Café Plaza", [
        ["31", "Aguirre, Martina", "MAT", last, d(1), d(last), None, "Licencia por maternidad"],
        ["32", "Blanco, Federico", "HE50", 10, None, None, None, ""]]), "aprobacion_cargas")

    # 7. Escala sin actualizar al período: pide confirmación
    c7 = _client(db, "Librería Alfa", "30-71000007-7", "libreria@alfa.example", "EMP-007", "SEFA",
                 [("51", "Domínguez, Rocío", "27-36000051-1", "Vendedora"),
                  ("52", "Escobar, Iván", "20-36000052-2", "Repositor")],
                 {"Vendedora": "960000", "Repositor": "900000"}, (py, pm))
    p = workflow.create_period(db, c7, y, m, ACTOR)
    db.commit()
    _run(db, p, _xlsx("Novedades Librería Alfa", [["52", "Escobar, Iván", "AUS", 1, d(3), d(3), None, ""]]), "fin")
    return True
