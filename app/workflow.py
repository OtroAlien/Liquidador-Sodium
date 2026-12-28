"""Flujo de trabajo mensual por cliente.

Cada período tiene una secuencia fija de etapas. El motor ejecuta las etapas
automáticas en orden hasta que llega a un punto de control: falta un documento,
una validación falló, o hace falta una confirmación o aprobación humana.

Reglas que el motor garantiza:
* Una etapa solo corre si todas las anteriores están completadas.
* Las aprobaciones solo las registra una persona (nunca el sistema ni la IA).
* Cargar un documento nuevo invalida su etapa y todas las posteriores.
* No se puede cerrar un período con etapas sin completar.
* Si el proceso se interrumpe, al reiniciar se retoma desde la etapa pendiente.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import audit, comparacion, novedades, preliquidacion, storage
from .models import Alert, Approval, Client, NoveltyLine, Period, Stage, now


class WorkflowError(Exception):
    pass


@dataclass(frozen=True)
class StageDef:
    key: str
    title: str
    kind: str  # carga / auto / aprobacion / confirmacion
    description: str
    doc_kind: str | None = None
    pending_integration: str = ""  # integración externa todavía no disponible
    allow_not_applicable: bool = False


STAGES: list[StageDef] = [
    StageDef("novedades", "Recepción de novedades", "carga",
             "Planilla de novedades enviada por el cliente.", "novedades",
             "Lectura automática del correo: pendiente. Por ahora se carga la planilla recibida."),
    StageDef("validacion", "Validación de novedades", "auto",
             "Lee legajos, empleados y códigos, y valida formato, datos faltantes e inconsistencias."),
    StageDef("escala", "Escala salarial", "auto",
             "Verifica que todas las categorías tengan escala y que esté actualizada al período."),
    StageDef("preliquidacion", "Preliquidación Excel", "auto",
             "Calcula conceptos y genera la preliquidación y la pestaña del período en la planilla de trabajo."),
    StageDef("liquidacion_sistema", "Liquidación en el sistema", "carga",
             "Resultado de la liquidación exportado del sistema de liquidación.", "liquidacion_sistema",
             "Carga automática en el sistema de liquidación: pendiente. Por ahora se sube el resultado exportado."),
    StageDef("comparacion", "Control sistema vs. preliquidación", "auto",
             "Compara concepto por concepto y legajo por legajo. Cualquier diferencia frena el proceso."),
    StageDef("aprobacion_liquidacion", "Aprobación de la liquidación", "aprobacion",
             "Primer punto de aprobación obligatorio."),
    StageDef("libro_sueldos", "Libro de sueldos", "carga",
             "Libro de sueldos del período.", "libro_sueldos",
             "Descarga automática y cruce con la liquidación: pendiente."),
    StageDef("cargas_sociales", "Cargas sociales", "carga",
             "Documentación de cargas sociales del período.", "cargas_sociales",
             "Descarga y cruces automáticos con ARCA: pendiente."),
    StageDef("boletas_sindicales", "Boletas sindicales", "carga",
             "Boletas o archivos de importación de cada sindicato.", "boleta_sindical",
             "Generación con las plantillas de cada sindicato: pendiente.", allow_not_applicable=True),
    StageDef("aprobacion_cargas", "Aprobación de cargas sociales", "aprobacion",
             "Segundo punto de aprobación obligatorio: libro, cargas sociales y boletas."),
    StageDef("cierre", "Cierre del período", "auto",
             "Verifica que esté toda la documentación y que todas las etapas estén aprobadas."),
    StageDef("envio", "Envío al cliente", "confirmacion",
             "Prepara el correo estandarizado con la documentación del cierre.", None,
             "Envío automático por correo: pendiente. Se prepara el borrador y se registra el envío."),
]
STAGE_BY_KEY = {s.key: s for s in STAGES}
DOC_KIND_STAGE = {s.doc_kind: s.key for s in STAGES if s.doc_kind}

STATUS_LABELS = {
    "pendiente": "Pendiente",
    "esperando_carga": "Esperando documento",
    "en_proceso": "En proceso",
    "bloqueada": "Con errores",
    "requiere_confirmacion": "Requiere confirmación",
    "requiere_aprobacion": "Requiere aprobación",
    "completada": "Completada",
}

_locks: dict[int, threading.Lock] = {}
_locks_guard = threading.Lock()


def _lock_for(period_id: int) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(period_id, threading.Lock())


# ------------------------------------------------------------------ períodos

def create_period(db: Session, client: Client, year: int, month: int, actor: str) -> Period:
    if not 1 <= month <= 12:
        raise WorkflowError("Mes inválido")
    existing = db.scalar(select(Period).where(Period.client_id == client.id, Period.year == year,
                                              Period.month == month))
    if existing:
        return existing
    period = Period(client_id=client.id, year=year, month=month)
    period.stages = [Stage(key=s.key, order_index=i) for i, s in enumerate(STAGES)]
    db.add(period)
    db.flush()
    audit.log(db, actor, "periodo_creado", entity="periodo", entity_id=period.id, client_id=client.id,
              period_id=period.id, periodo=period.label)
    return period


def sync_stage_order(db: Session, actor: str = "sistema") -> int:
    """Alinea el orden guardado de las etapas con STAGES (para meses abiertos antes de un
    cambio de orden). Si una etapa quedó completada después de otra sin completar, se reabre
    desde la primera sin completar: una aprobación nunca queda dada sobre algo que no revisó."""
    order = {s.key: i for i, s in enumerate(STAGES)}
    fixed = 0
    for period in db.scalars(select(Period)):
        changed = False
        for st in period.stages:
            if st.key in order and st.order_index != order[st.key]:
                st.order_index = order[st.key]
                changed = True
        if not changed:
            continue
        fixed += 1
        period.stages.sort(key=lambda s: s.order_index)
        first_open = next((s for s in period.stages if s.status != "completada"), None)
        if first_open is not None:
            later_done = [s for s in period.stages
                          if s.order_index > first_open.order_index and s.status == "completada"]
            if later_done:
                reset_from(db, period, first_open.key, actor,
                           "Cambió el orden de las etapas: las boletas van antes del segundo okay")
    if fixed:
        db.commit()
    return fixed


def stage(period: Period, key: str) -> Stage:
    for st in period.stages:
        if st.key == key:
            return st
    raise WorkflowError(f"Etapa desconocida: {key}")


def current_stage(period: Period) -> Stage | None:
    for st in period.stages:
        if st.status != "completada":
            return st
    return None


def progress(period: Period) -> int:
    done = sum(1 for st in period.stages if st.status == "completada")
    return round(100 * done / len(period.stages)) if period.stages else 0


def period_status(period: Period) -> str:
    cur = current_stage(period)
    if cur is None:
        return "finalizada"
    if period.paused:
        return "pausada"
    if all(st.status == "pendiente" for st in period.stages):
        return "pendiente"
    if cur.status == "bloqueada":
        return "con_errores"
    if cur.status in ("requiere_aprobacion", "requiere_confirmacion"):
        return "requiere_intervencion"
    if cur.status == "esperando_carga":
        return "esperando_documento"
    return "en_proceso"


PERIOD_STATUS_LABELS = {
    "pendiente": "Sin iniciar",
    "en_proceso": "En proceso",
    "esperando_documento": "Esperando documento",
    "requiere_intervencion": "Requiere intervención",
    "con_errores": "Con errores",
    "pausada": "Pausada",
    "finalizada": "Finalizada",
}


# ------------------------------------------------------------------ alertas

def _clear_alerts(db: Session, period: Period, stage_key: str):
    for al in db.scalars(select(Alert).where(Alert.period_id == period.id, Alert.stage_key == stage_key,
                                             Alert.resolved.is_(False))):
        al.resolved = True


def _alert(db: Session, period: Period, stage_key: str, severity: str, message: str, **detail):
    db.add(Alert(period_id=period.id, stage_key=stage_key, severity=severity, message=message,
                 detail=audit._jsonable(detail)))


# ------------------------------------------------------------------ invalidación

def reset_from(db: Session, period: Period, key: str, actor: str, reason: str):
    """Vuelve a 'pendiente' la etapa indicada y todas las posteriores."""
    target = stage(period, key)
    touched = []
    for st in period.stages:
        if st.order_index >= target.order_index and st.status != "pendiente":
            touched.append(st.key)
            st.status, st.message, st.result = "pendiente", "", {}
            st.started_at = st.finished_at = None
            _clear_alerts(db, period, st.key)
    period.closed_at = None
    if touched:
        audit.log(db, actor, "etapas_reabiertas", entity="periodo", entity_id=period.id,
                  client_id=period.client_id, period_id=period.id, etapas=touched, motivo=reason)


def on_document_uploaded(db: Session, period: Period, doc_kind: str, actor: str):
    key = DOC_KIND_STAGE.get(doc_kind)
    if key:
        reset_from(db, period, key, actor, f"Se cargó un nuevo documento: {doc_kind}")


# ------------------------------------------------------------------ motor

def advance(db: Session, period: Period, actor: str) -> Stage | None:
    """Ejecuta etapas hasta el próximo punto de control. Devuelve la etapa donde se detuvo."""
    if period.paused:
        raise WorkflowError("El período está pausado. Reanudalo para continuar.")
    lock = _lock_for(period.id)
    if not lock.acquire(blocking=False):
        raise WorkflowError("Este período ya se está procesando.")
    try:
        while True:
            st = current_stage(period)
            if st is None:
                return None
            if st.status in ("requiere_aprobacion", "requiere_confirmacion"):
                return st
            sdef = STAGE_BY_KEY[st.key]
            st.status, st.started_at = "en_proceso", now()
            st.attempts += 1
            db.commit()  # deja registro de que la etapa empezó (recuperación ante cortes)
            try:
                HANDLERS[sdef.kind if sdef.kind != "auto" else st.key](db, period, st, sdef, actor)
            except Exception as exc:  # nunca perder el estado: la etapa queda con error
                db.rollback()
                st = stage(period, st.key)
                st.status, st.message = "bloqueada", f"Error inesperado: {exc}"
                _alert(db, period, st.key, "error", f"Error inesperado en {sdef.title}: {exc}")
                audit.log(db, actor, "etapa_error", entity="etapa", entity_id=st.id, client_id=period.client_id,
                          period_id=period.id, etapa=st.key, error=str(exc))
                db.commit()
                return st
            if st.status == "completada":
                st.finished_at = now()
            audit.log(db, actor, "etapa_ejecutada", entity="etapa", entity_id=st.id, client_id=period.client_id,
                      period_id=period.id, etapa=st.key, estado=st.status, mensaje=st.message)
            db.commit()
            if st.status != "completada":
                return st
    finally:
        lock.release()


def recover_interrupted(db: Session):
    """Al iniciar la aplicación: etapas que quedaron 'en proceso' por un corte vuelven a pendiente."""
    for st in db.scalars(select(Stage).where(Stage.status == "en_proceso")):
        st.status = "pendiente"
        st.message = "El proceso se interrumpió; se retomará desde esta etapa."
        audit.log(db, "sistema", "etapa_recuperada", entity="etapa", entity_id=st.id, period_id=st.period_id,
                  etapa=st.key)
    db.commit()


# ------------------------------------------------------------------ manejadores

def _handle_carga(db: Session, period: Period, st: Stage, sdef: StageDef, actor: str):
    doc = storage.current(db, period.client_id, period.id, sdef.doc_kind)
    if doc is None:
        if st.result.get("no_aplica"):
            st.status = "completada"
            return
        st.status = "esperando_carga"
        st.message = "Falta cargar: " + sdef.description
        return
    st.status = "completada"
    st.message = f"Documento: {doc.filename} (versión {doc.version})"
    st.result = {"document_id": doc.id, "sha256": doc.sha256}


def _handle_validacion(db: Session, period: Period, st: Stage, sdef: StageDef, actor: str):
    client = period.client
    doc = storage.current(db, client.id, period.id, "novedades")
    if doc is None:
        raise WorkflowError("No hay planilla de novedades cargada")
    _clear_alerts(db, period, st.key)
    db.execute(delete(NoveltyLine).where(NoveltyLine.period_id == period.id))
    parsed = novedades.parse(doc.filename, storage.read_bytes(doc), client, period.year, period.month)
    for ln in parsed.lines:
        db.add(NoveltyLine(period_id=period.id, document_id=doc.id, row_number=ln.row_number, legajo=ln.legajo,
                           employee_name=ln.employee_name, employee_id=ln.employee.id if ln.employee else None,
                           code=ln.code, concept_id=ln.concept.id if ln.concept else None, quantity=ln.quantity,
                           amount=ln.amount, date_from=ln.date_from, date_to=ln.date_to,
                           observations=ln.observations, status=ln.status, issues=ln.issues))
        for issue in ln.issues:
            if issue["severity"] in ("error", "advertencia"):
                _alert(db, period, st.key, issue["severity"], f"Fila {ln.row_number}: {issue['message']}",
                       fila=ln.row_number, legajo=ln.legajo, codigo=ln.code)
    for issue in parsed.general:
        _alert(db, period, st.key, issue["severity"], issue["message"])
    st.result = {"document_id": doc.id, "hoja": parsed.sheet_name, "fila_encabezado": parsed.header_row,
                 "lineas": len(parsed.lines), "errores": parsed.errors, "advertencias": parsed.warnings}
    if parsed.errors:
        st.status = "bloqueada"
        st.message = (f"{parsed.errors} error(es) en la planilla de novedades. Corregí la planilla o la "
                      "configuración del cliente y reintentá.")
    else:
        st.status = "completada"
        st.message = f"{len(parsed.lines)} novedades leídas" + \
                     (f", {parsed.warnings} advertencia(s) para revisar" if parsed.warnings else ", sin observaciones")


def _handle_escala(db: Session, period: Period, st: Stage, sdef: StageDef, actor: str):
    _clear_alerts(db, period, st.key)
    status = preliquidacion.scale_status(period.client, period.year, period.month)
    st.result = status | {"confirmada": st.result.get("confirmada", False)}
    if not status["categories"] and status["pactados"]:
        st.status, st.message = "completada", "Todos los empleados activos tienen sueldo pactado: no dependen de la escala."
        return
    if not status["categories"]:
        st.status, st.message = "bloqueada", "El cliente no tiene empleados activos con categoría ni sueldo pactado."
        _alert(db, period, st.key, "error", st.message)
        return
    if status["missing"]:
        st.status = "bloqueada"
        st.message = "Faltan escalas para: " + ", ".join(status["missing"])
        _alert(db, period, st.key, "error", st.message, categorias=status["missing"])
        return
    if status["outdated"] and not st.result["confirmada"]:
        st.status = "requiere_confirmacion"
        st.message = ("La escala no tiene vigencia del período " + period.label + ": " +
                      ", ".join(f"{c} (desde {v})" for c, v in status["outdated"].items()) +
                      ". Actualizala o confirmá que sigue vigente.")
        _alert(db, period, st.key, "advertencia", st.message, categorias=status["outdated"])
        return
    st.status, st.message = "completada", "Escala salarial vigente para todas las categorías" + \
        (f" ({len(status['pactados'])} con sueldo pactado)" if status["pactados"] else "")


def _handle_preliquidacion(db: Session, period: Period, st: Stage, sdef: StageDef, actor: str):
    client = period.client
    _clear_alerts(db, period, st.key)
    lines = list(db.scalars(select(NoveltyLine).where(NoveltyLine.period_id == period.id)))
    res = preliquidacion.compute(client, period.year, period.month, lines)
    for w in res.warnings:
        _alert(db, period, st.key, "advertencia", w)
    for txt in res.adjustments:
        _alert(db, period, st.key, "info", "Ajuste manual aplicado: " + txt)
    if res.errors:
        for e in res.errors:
            _alert(db, period, st.key, "error", e)
        st.status = "bloqueada"
        st.message = f"{len(res.errors)} problema(s) de configuración impiden calcular la preliquidación."
        st.result = {"errores": res.errors}
        return
    nov_doc = storage.current(db, client.id, period.id, "novedades")
    meta = {"Planilla de novedades": f"{nov_doc.filename} v{nov_doc.version}" if nov_doc else "-",
            "SHA-256 novedades": nov_doc.sha256 if nov_doc else "-"}
    content = preliquidacion.build_workbook(client, period.year, period.month, res, meta)
    fname = f"Preliquidacion_{storage.slugify(client.name)}_{period.year}-{period.month:02d}.xlsx"
    doc, _ = storage.save(db, client=client, period=period, kind="preliquidacion", filename=fname,
                          content=content, actor=actor, source="generado")
    docs = [doc.id]
    work = storage.current(db, client.id, None, "planilla_trabajo")
    if work:
        try:
            wb_bytes = preliquidacion.add_period_sheet(storage.read_bytes(work), work.filename, period.year,
                                                       period.month, res)
            wdoc, _ = storage.save(db, client=client, period=period, kind="planilla_trabajo_periodo",
                                   filename=work.filename, content=wb_bytes, actor=actor, source="generado",
                                   notes=f"Copia de {work.filename} v{work.version} con la pestaña del período")
            docs.append(wdoc.id)
        except Exception as exc:
            _alert(db, period, st.key, "advertencia",
                   f"No se pudo agregar la pestaña a la planilla de trabajo: {exc}")
    else:
        _alert(db, period, st.key, "info", "El cliente no tiene planilla de trabajo cargada; "
                                           "se generó solo la preliquidación independiente.")
    total = sum((s.neto for s in res.summaries), Decimal(0))
    st.result = {"documentos": docs, "lineas": [ln.as_dict() for ln in res.lines], "ajustes": res.adjustments,
                 "resumen": [s.as_dict() for s in res.summaries], "total_neto": str(total)}
    st.status = "completada"
    st.message = f"Preliquidación generada: {len(res.summaries)} empleados, {len(res.lines)} conceptos"


def _handle_comparacion(db: Session, period: Period, st: Stage, sdef: StageDef, actor: str):
    _clear_alerts(db, period, st.key)
    pre = stage(period, "preliquidacion").result.get("lineas")
    if pre is None:
        raise WorkflowError("No hay preliquidación calculada")
    doc = storage.current(db, period.client_id, period.id, "liquidacion_sistema")
    if doc is None:
        raise WorkflowError("No hay resultado del sistema de liquidación cargado")
    sysfile = comparacion.parse_system_file(doc.filename, storage.read_bytes(doc))
    if sysfile.errors:
        for e in sysfile.errors:
            _alert(db, period, st.key, "error", f"Archivo del sistema: {e}")
        st.status = "bloqueada"
        st.message = "No se pudo leer correctamente el resultado del sistema."
        st.result = {"errores_archivo": sysfile.errors, "diferencias": []}
        return
    diffs = comparacion.compare(pre, sysfile)
    st.result = {"document_id": doc.id, "diferencias": diffs, "conceptos_sistema": len(sysfile.items)}
    if diffs:
        for d in diffs:
            _alert(db, period, st.key, "error",
                   f"Legajo {d['legajo']} concepto {d['codigo']}: preliquidación {_fmt(d['preliquidacion'])} "
                   f"/ sistema {_fmt(d['sistema'])} ({d['detalle']})", **d)
        st.status = "bloqueada"
        st.message = f"{len(diffs)} diferencia(s) entre el sistema y la preliquidación. No se puede avanzar."
    else:
        st.status = "completada"
        st.message = "El sistema y la preliquidación coinciden exactamente."


def _handle_aprobacion(db: Session, period: Period, st: Stage, sdef: StageDef, actor: str):
    st.status = "requiere_aprobacion"
    st.message = "Revisá los resultados y aprobá para continuar."


def _handle_confirmacion(db: Session, period: Period, st: Stage, sdef: StageDef, actor: str):
    if st.key == "envio":
        st.result = email_draft(db, period)
        st.message = "Borrador listo. Enviá el correo y registrá el envío."
    st.status = "requiere_confirmacion"


REQUIRED_CLOSING_DOCS = ["preliquidacion", "liquidacion_sistema", "recibos", "libro_sueldos", "cargas_sociales"]
OPTIONAL_CLOSING_DOCS = ["asientos", "no_remunerativos"]


def _handle_cierre(db: Session, period: Period, st: Stage, sdef: StageDef, actor: str):
    _clear_alerts(db, period, st.key)
    pending = [s.key for s in period.stages if s.order_index < st.order_index and s.status != "completada"]
    if pending:
        st.status, st.message = "bloqueada", "Hay etapas sin completar: " + ", ".join(pending)
        return
    approvals = {a.stage_key for a in db.scalars(select(Approval).where(Approval.period_id == period.id,
                                                                        Approval.decision == "aprobada"))}
    for key in ("aprobacion_liquidacion", "aprobacion_cargas"):
        if key not in approvals:
            st.status, st.message = "bloqueada", f"Falta la aprobación: {STAGE_BY_KEY[key].title}"
            return
    from .models import DOC_TIPOS
    missing = [k for k in REQUIRED_CLOSING_DOCS if not storage.current(db, period.client_id, period.id, k)]
    if missing:
        st.status = "bloqueada"
        st.message = "Falta documentación para el cierre: " + ", ".join(DOC_TIPOS[k] for k in missing)
        _alert(db, period, st.key, "error", st.message)
        return
    for k in OPTIONAL_CLOSING_DOCS:
        if not storage.current(db, period.client_id, period.id, k):
            _alert(db, period, st.key, "advertencia", f"No se cargó: {DOC_TIPOS[k]}")
    period.closed_at = now()
    st.status, st.message = "completada", "Período cerrado con toda la documentación requerida."
    st.result = {"cerrado": period.closed_at.isoformat()}


HANDLERS = {
    "carga": _handle_carga,
    "aprobacion": _handle_aprobacion,
    "confirmacion": _handle_confirmacion,
    "validacion": _handle_validacion,
    "escala": _handle_escala,
    "preliquidacion": _handle_preliquidacion,
    "comparacion": _handle_comparacion,
    "cierre": _handle_cierre,
}


# ------------------------------------------------------------------ decisiones humanas

def approve(db: Session, period: Period, key: str, actor: str, comment: str = ""):
    st = stage(period, key)
    sdef = STAGE_BY_KEY[key]
    if sdef.kind != "aprobacion":
        raise WorkflowError("Esta etapa no es un punto de aprobación")
    if st.status != "requiere_aprobacion":
        raise WorkflowError("La etapa no está esperando aprobación")
    earlier = [s for s in period.stages if s.order_index < st.order_index and s.status != "completada"]
    if earlier:
        raise WorkflowError("Hay etapas anteriores sin completar")
    if key == "aprobacion_liquidacion" and stage(period, "comparacion").result.get("diferencias"):
        raise WorkflowError("No se puede aprobar: hay diferencias entre el sistema y la preliquidación")
    db.add(Approval(period_id=period.id, stage_key=key, decision="aprobada", comment=comment, user=actor))
    st.status, st.finished_at = "completada", now()
    st.message = f"Aprobada por {actor}"
    audit.log(db, actor, "etapa_aprobada", entity="etapa", entity_id=st.id, client_id=period.client_id,
              period_id=period.id, etapa=key, comentario=comment)
    db.commit()


def confirm(db: Session, period: Period, key: str, actor: str, comment: str = ""):
    st = stage(period, key)
    if st.status != "requiere_confirmacion":
        raise WorkflowError("La etapa no está esperando confirmación")
    if key == "envio" and not comment.strip():
        raise WorkflowError("Indicá a quién y cuándo se envió el correo")
    db.add(Approval(period_id=period.id, stage_key=key, decision="confirmacion", comment=comment, user=actor))
    st.result = dict(st.result) | {"confirmada": True, "confirmado_por": actor, "comentario": comment}
    if key == "escala":
        st.status, st.message = "completada", f"Escala confirmada por {actor}: {comment}".rstrip(": ")
    else:
        st.status, st.message = "completada", f"Confirmado por {actor}"
    st.finished_at = now()
    audit.log(db, actor, "etapa_confirmada", entity="etapa", entity_id=st.id, client_id=period.client_id,
              period_id=period.id, etapa=key, comentario=comment)
    db.commit()


def mark_not_applicable(db: Session, period: Period, key: str, actor: str, comment: str):
    st = stage(period, key)
    sdef = STAGE_BY_KEY[key]
    if not sdef.allow_not_applicable:
        raise WorkflowError("Esta etapa no se puede marcar como 'no corresponde'")
    if not comment.strip():
        raise WorkflowError("Indicá el motivo")
    if st.status != "esperando_carga":
        raise WorkflowError("La etapa no está esperando documentos")
    st.result = {"no_aplica": True, "motivo": comment}
    st.status, st.message, st.finished_at = "completada", f"No corresponde: {comment}", now()
    db.add(Approval(period_id=period.id, stage_key=key, decision="no_corresponde", comment=comment, user=actor))
    audit.log(db, actor, "etapa_no_corresponde", entity="etapa", entity_id=st.id, client_id=period.client_id,
              period_id=period.id, etapa=key, motivo=comment)
    db.commit()


def request_correction(db: Session, period: Period, from_key: str, target_key: str, actor: str, comment: str):
    origin, target = stage(period, from_key), stage(period, target_key)
    if target.order_index > origin.order_index:
        raise WorkflowError("Solo se puede volver a una etapa anterior o a la misma")
    if not comment.strip():
        raise WorkflowError("Describí qué hay que corregir")
    db.add(Approval(period_id=period.id, stage_key=from_key, decision="correccion",
                    comment=f"Volver a '{STAGE_BY_KEY[target_key].title}': {comment}", user=actor))
    reset_from(db, period, target_key, actor, f"Corrección solicitada: {comment}")
    target.message = f"Corrección solicitada por {actor}: {comment}"
    db.commit()


def reopen_for_adjustment(db: Session, period: Period, actor: str, reason: str) -> bool:
    """Un ajuste manual cambia la preliquidación: si ya estaba calculada, se vuelve a ese paso
    (y se anulan los okays posteriores). Un mes cerrado no se toca."""
    if period.closed_at is not None:
        return False
    st = stage(period, "preliquidacion")
    if st.status == "pendiente":
        return False
    db.add(Approval(period_id=period.id, stage_key="preliquidacion", decision="correccion",
                    comment=f"Ajuste manual: {reason}", user=actor))
    reset_from(db, period, "preliquidacion", actor, f"Ajuste manual: {reason}")
    stage(period, "preliquidacion").message = f"Hay un ajuste manual nuevo ({reason}). Seguí para recalcular."
    return True


def set_paused(db: Session, period: Period, paused: bool, actor: str):
    period.paused = paused
    audit.log(db, actor, "periodo_pausado" if paused else "periodo_reanudado", entity="periodo",
              entity_id=period.id, client_id=period.client_id, period_id=period.id)
    db.commit()


# ------------------------------------------------------------------ correo

DEFAULT_SUBJECT = "{cliente} - Recibos {periodo}"
DEFAULT_BODY = ("Buenos días, adjuntamos la documentación correspondiente al período {periodo}. "
                "Ante cualquier duda o consulta, estamos a disposición. Saludos.")


def email_draft(db: Session, period: Period) -> dict:
    client = period.client
    values = {"cliente": client.name, "periodo": period.label}
    subject = (client.email_subject_template or DEFAULT_SUBJECT).format_map(_SafeDict(values))
    body = (client.email_body_template or DEFAULT_BODY).format_map(_SafeDict(values))
    attach_kinds = ["recibos", "libro_sueldos", "cargas_sociales", "asientos", "no_remunerativos", "boleta_sindical"]
    attachments = []
    for k in attach_kinds:
        doc = storage.current(db, client.id, period.id, k)
        if doc:
            attachments.append({"document_id": doc.id, "filename": doc.filename, "tipo": k})
    return {"para": client.contact_emails, "asunto": subject, "cuerpo": body, "adjuntos": attachments,
            "preparado": datetime.now().isoformat(timespec="seconds")}


def _fmt(value) -> str:
    if value is None:
        return "—"
    return f"{Decimal(value):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


class _SafeDict(dict):
    def __missing__(self, key):
        return "{" + key + "}"
