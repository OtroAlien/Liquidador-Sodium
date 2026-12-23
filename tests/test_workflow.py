from decimal import Decimal

import pytest

from app import storage, workflow
from app.models import Approval, AuditLog
from conftest import HEADER, MONTH, YEAR, good_novedades, xlsx

U = "flor"


def upload(s, period, kind, content, name="archivo.xlsx"):
    doc, new = storage.save(s, client=period.client, period=period, kind=kind, filename=name, content=content, actor=U)
    if new:
        workflow.on_document_uploaded(s, period, kind, U)
    s.commit()
    return doc


def system_file_matching(period) -> bytes:
    rows = ["Legajo;Codigo;Importe"]
    for ln in workflow.stage(period, "preliquidacion").result["lineas"]:
        if Decimal(ln["amount"]):
            rows.append(f"{ln['legajo']};{ln['payroll_code']};{ln['amount']}")
    return "\n".join(rows).encode()


@pytest.fixture
def period(session, client):
    p = workflow.create_period(session, client, YEAR, MONTH, U)
    session.commit()
    return p


def run_to_first_approval(s, period):
    st = workflow.advance(s, period, U)
    assert st.key == "novedades" and st.status == "esperando_carga"
    upload(s, period, "novedades", good_novedades())
    st = workflow.advance(s, period, U)
    assert st.key == "liquidacion_sistema" and st.status == "esperando_carga", st.message
    upload(s, period, "liquidacion_sistema", system_file_matching(period), "sistema.csv")
    st = workflow.advance(s, period, U)
    assert st.key == "aprobacion_liquidacion" and st.status == "requiere_aprobacion", st.message
    return st


def test_flujo_completo(session, period):
    s = session
    run_to_first_approval(s, period)
    # La preliquidación generó el Excel
    assert storage.current(s, period.client_id, period.id, "preliquidacion") is not None
    # no se puede cerrar ni saltear la aprobación
    with pytest.raises(workflow.WorkflowError):
        workflow.approve(s, period, "aprobacion_cargas", U)
    workflow.approve(s, period, "aprobacion_liquidacion", U, "ok")
    st = workflow.advance(s, period, U)
    assert st.key == "libro_sueldos"
    upload(s, period, "libro_sueldos", b"%PDF libro", "libro.pdf")
    upload(s, period, "cargas_sociales", b"%PDF cargas", "f931.pdf")
    st = workflow.advance(s, period, U)
    assert st.key == "boletas_sindicales" and st.status == "esperando_carga"
    workflow.mark_not_applicable(s, period, "boletas_sindicales", U, "Fuera de convenio")
    st = workflow.advance(s, period, U)
    assert st.key == "aprobacion_cargas" and st.status == "requiere_aprobacion"
    workflow.approve(s, period, "aprobacion_cargas", U)
    st = workflow.advance(s, period, U)
    assert st.key == "cierre" and st.status == "bloqueada" and "Recibos" in st.message
    upload(s, period, "recibos", b"%PDF recibos", "recibos.pdf")
    st = workflow.advance(s, period, U)
    assert st.key == "envio" and st.status == "requiere_confirmacion"
    assert st.result["asunto"] == f"Cliente Test - Recibos {MONTH:02d}/{YEAR}"
    assert [a["tipo"] for a in st.result["adjuntos"]] == ["recibos", "libro_sueldos", "cargas_sociales"]
    with pytest.raises(workflow.WorkflowError):
        workflow.confirm(s, period, "envio", U, "")
    workflow.confirm(s, period, "envio", U, "Enviado a rrhh@example.com")
    assert workflow.advance(s, period, U) is None
    assert workflow.period_status(period) == "finalizada"
    assert period.closed_at is not None
    assert s.query(AuditLog).filter_by(period_id=period.id, action="etapa_aprobada").count() == 2


def test_diferencias_bloquean_la_aprobacion(session, period):
    s = session
    workflow.advance(s, period, U)
    upload(s, period, "novedades", good_novedades())
    workflow.advance(s, period, U)
    upload(s, period, "liquidacion_sistema", b"Legajo;Codigo;Importe\n101;100;1000000,00\n", "sistema.csv")
    st = workflow.advance(s, period, U)
    assert st.key == "comparacion" and st.status == "bloqueada"
    assert st.result["diferencias"]
    # avanzar de nuevo no la saltea
    st = workflow.advance(s, period, U)
    assert st.key == "comparacion" and st.status == "bloqueada"
    with pytest.raises(workflow.WorkflowError):
        workflow.approve(s, period, "aprobacion_liquidacion", U)
    # corregir subiendo el archivo correcto reabre y pasa
    upload(s, period, "liquidacion_sistema", system_file_matching(period), "sistema_v2.csv")
    st = workflow.advance(s, period, U)
    assert st.key == "aprobacion_liquidacion"


def test_errores_en_novedades_bloquean(session, period):
    s = session
    workflow.advance(s, period, U)
    upload(s, period, "novedades", xlsx([HEADER, ["999", "X", "VAC", 1]]))
    st = workflow.advance(s, period, U)
    assert st.key == "validacion" and st.status == "bloqueada"


def test_escala_desactualizada_requiere_confirmacion(session, client):
    s = session
    p = workflow.create_period(s, client, YEAR + 1, 1, U)
    s.commit()
    workflow.advance(s, p, U)
    upload(s, p, "novedades", xlsx([HEADER, ["101", "Gómez", "AUS", 1]]))
    st = workflow.advance(s, p, U)
    assert st.key == "escala" and st.status == "requiere_confirmacion"
    workflow.confirm(s, p, "escala", U, "Sin paritaria en enero")
    st = workflow.advance(s, p, U)
    assert st.key == "liquidacion_sistema"
    assert s.query(Approval).filter_by(period_id=p.id, decision="confirmacion").count() == 1


def test_nuevo_documento_reabre_etapas(session, period):
    s = session
    run_to_first_approval(s, period)
    content = xlsx([HEADER, ["101", "Gómez", "AUS", 1]])
    doc1 = upload(s, period, "novedades", content)
    for key in ("novedades", "validacion", "preliquidacion", "comparacion", "aprobacion_liquidacion"):
        assert workflow.stage(period, key).status == "pendiente"
    # el mismo archivo dos veces no duplica el documento
    doc2 = upload(s, period, "novedades", content)
    assert doc1.id == doc2.id and doc1.version == 2


def test_correccion_vuelve_atras(session, period):
    s = session
    run_to_first_approval(s, period)
    workflow.request_correction(s, period, "aprobacion_liquidacion", "escala", U, "Revisar básico Adm A")
    assert workflow.stage(period, "escala").status == "pendiente"
    assert workflow.stage(period, "validacion").status == "completada"
    # tras la corrección, el proceso retoma desde la escala y vuelve a pedir aprobación
    st = workflow.advance(s, period, U)
    assert st.key == "aprobacion_liquidacion"
    assert s.query(Approval).filter_by(period_id=period.id, decision="correccion").count() == 1


def test_pausa(session, period):
    workflow.set_paused(session, period, True, U)
    with pytest.raises(workflow.WorkflowError):
        workflow.advance(session, period, U)
    workflow.set_paused(session, period, False, U)
    assert workflow.advance(session, period, U).key == "novedades"


def test_recuperacion_de_proceso_interrumpido(session, period):
    workflow.stage(period, "validacion").status = "en_proceso"
    session.commit()
    workflow.recover_interrupted(session)
    assert workflow.stage(period, "validacion").status == "pendiente"


def test_datos_de_demo(session):
    from app import demo
    from app.models import Client
    assert demo.seed(session) is True
    assert demo.seed(session) is False
    states = {c.name.split(" (")[0]: workflow.period_status(max(c.periods, key=lambda p: (p.year, p.month)))
              for c in session.query(Client).all()}
    assert states == {
        "Panadería La Espiga": "finalizada",
        "Transportes del Sur": "requiere_intervencion",
        "Farmacia Central": "con_errores",
        "Estudio Contable Norte": "con_errores",
        "Ferretería El Tornillo": "esperando_documento",
        "Café Plaza": "requiere_intervencion",
        "Librería Alfa": "requiere_intervencion",
    }, states


def test_reordenar_etapas_en_meses_abiertos(session, period):
    """Un mes abierto con el orden viejo (okay de cargas antes de boletas) se realinea
    y el segundo okay se vuelve a pedir, porque no cubrió las boletas."""
    s = session
    run_to_first_approval(s, period)
    workflow.approve(s, period, "aprobacion_liquidacion", U)
    workflow.advance(s, period, U)
    upload(s, period, "libro_sueldos", b"%PDF libro", "libro.pdf")
    upload(s, period, "cargas_sociales", b"%PDF cargas", "f931.pdf")
    # simula el orden viejo: aprobación de cargas en 9 y boletas en 10, ya aprobada
    workflow.stage(period, "boletas_sindicales").order_index = 10
    ap = workflow.stage(period, "aprobacion_cargas")
    ap.order_index, ap.status = 9, "completada"
    s.commit()
    assert workflow.sync_stage_order(s) == 1
    assert workflow.stage(period, "boletas_sindicales").order_index == 9
    assert ap.order_index == 10 and ap.status == "pendiente"
    st = workflow.advance(s, period, U)
    assert st.key == "boletas_sindicales"
    assert workflow.sync_stage_order(s) == 0
