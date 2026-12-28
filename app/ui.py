"""Textos de interfaz: traduce claves internas a palabras que entiende quien liquida.

Solo presentación. Ninguna regla de negocio depende de este módulo.
"""
from __future__ import annotations

DECISION_LABELS = {
    "aprobada": "Okay dado",
    "confirmacion": "Confirmado",
    "correccion": "Volvió a un paso",
    "no_corresponde": "No corresponde",
}

LINE_STATUS_LABELS = {"ok": "Bien", "advertencia": "Para revisar", "error": "Error"}

SEVERITY_LABELS = {"error": "Error", "advertencia": "Ojo", "info": "Aviso"}

ACTION_LABELS = {
    "acceso_agregado": "Agregó un acceso",
    "acceso_eliminado": "Quitó un acceso",
    "cliente_activado": "Reactivó un cliente",
    "cliente_desactivado": "Desactivó un cliente",
    "cliente_creado": "Creó un cliente",
    "cliente_demo_creado": "Creó un cliente de ejemplo",
    "cliente_modificado": "Modificó un cliente",
    "concepto_activado": "Cambió el estado de un concepto",
    "concepto_guardado": "Guardó un concepto",
    "conceptos_importados": "Importó conceptos",
    "contrasena_cambiada": "Cambió su contraseña",
    "documento_descargado": "Bajó un archivo",
    "documento_guardado": "Subió un archivo",
    "empleado_alta": "Reactivó un empleado",
    "empleado_baja": "Dio de baja un empleado",
    "empleado_editado": "Editó un empleado",
    "usuario_creado": "Creó un usuario",
    "usuario_clave_reiniciada": "Reinició una contraseña",
    "usuario_activado": "Activó un usuario",
    "usuario_desactivado": "Desactivó un usuario",
    "ajuste_creado": "Cargó un ajuste manual",
    "ajuste_anulado": "Anuló un ajuste manual",
    "conceptos_base_agregados": "Agregó los conceptos base",
    "empleado_creado": "Agregó un empleado",
    "escala_guardada": "Guardó una escala",
    "escalas_importadas": "Importó escalas",
    "etapa_aprobada": "Dio el okay",
    "etapa_confirmada": "Confirmó un paso",
    "etapa_ejecutada": "Ejecutó un paso",
    "etapa_error": "Un paso dio error",
    "etapa_no_corresponde": "Marcó que no corresponde",
    "etapa_recuperada": "Retomó un paso interrumpido",
    "etapas_reabiertas": "Reabrió pasos",
    "login": "Ingresó",
    "login_fallido": "Intento de ingreso fallido",
    "nomina_importada": "Importó la nómina",
    "periodo_creado": "Abrió un mes",
    "periodo_pausado": "Pausó o reanudó un mes",
    "sindicato_asociado": "Asoció un sindicato",
    "sindicato_desasociado": "Quitó un sindicato",
    "usuario_inicial_creado": "Creó el usuario inicial",
}

DETAIL_KEYS = {
    "archivo": "archivo", "periodo": "mes", "etapas": "pasos", "motivo": "motivo", "legajo": "legajo",
    "usuario": "usuario", "tipo": "tipo", "version": "versión", "comentario": "comentario", "codigo": "código",
    "categoria": "categoría", "sistema": "sistema", "sindicato": "sindicato", "nombre": "nombre",
}


def detail_text(detail) -> str:
    """Convierte el detalle guardado (JSON) en una línea legible, sin perder datos."""
    if not detail:
        return ""
    if not isinstance(detail, dict):
        return str(detail)
    parts = []
    for k, v in detail.items():
        if v in (None, "", [], {}):
            continue
        if isinstance(v, (list, tuple)):
            v = ", ".join(str(x) for x in v)
        elif isinstance(v, dict):
            v = ", ".join(f"{a}: {b}" for a, b in v.items())
        parts.append(f"{DETAIL_KEYS.get(k, k.replace('_', ' '))}: {v}")
    return " · ".join(parts)


def initials(name: str | None) -> str:
    name = (name or "").strip()
    return (name[:2] if name else "?").upper()
