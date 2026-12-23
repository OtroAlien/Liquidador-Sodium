"""Guía del circuito mensual, en el lenguaje de la liquidadora.

Agrupa las etapas del motor (workflow.STAGES) en las tres partes del circuito que
contó la clienta en la reunión de relevamiento, y para cada etapa dice:

* cómo se hace hoy (lo que contó en la reunión),
* qué hay que hacer ahora en la app, en una frase,
* qué se automatiza más adelante (enlaces a las pantallas de demostración).

Es solo texto de interfaz: no cambia ninguna regla del motor.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from . import workflow


@dataclass(frozen=True)
class Parte:
    numero: int
    titulo: str
    resumen: str
    etapas: list[str]
    cierre: str  # qué pasa al terminar la parte


PARTES: list[Parte] = [
    Parte(1, "Novedades y liquidación",
          "De la planilla que manda el cliente a la liquidación en E-sueldos, controlada contra tu Excel.",
          ["novedades", "validacion", "escala", "preliquidacion", "liquidacion_sistema", "comparacion",
           "aprobacion_liquidacion"],
          "Se detiene para tu primer okay."),
    Parte(2, "Libro ley, cargas sociales y boletas",
          "Con la liquidación aprobada, se cruza la información y se preparan las cargas y las boletas.",
          ["libro_sueldos", "cargas_sociales", "boletas_sindicales", "aprobacion_cargas"],
          "Se detiene para tu segundo okay."),
    Parte(3, "Cierre y envío",
          "Todo guardado en la carpeta del cliente y el mail con la documentación.",
          ["cierre", "envio"],
          "El mes queda cerrado y guardado."),
]
PARTE_DE = {key: p for p in PARTES for key in p.etapas}


@dataclass(frozen=True)
class Guia:
    hoy: str  # cómo lo hace hoy, según la reunión
    ahora: str  # qué hacer en la app, en una frase
    proximo: list[tuple[str, str]] = field(default_factory=list)  # (pantalla demo, qué se automatiza)


GUIAS: dict[str, Guia] = {
    "novedades": Guia(
        "El cliente manda por mail la planilla de siempre: legajo, CUIL, nombre y una columna por novedad con "
        "el código arriba (18 vacaciones, 50 licencia paga).",
        "Subí la planilla de novedades que te mandó el cliente.",
        [("bandeja", "Leer el mail y tomar la planilla sola"),
         ("descargas", "Guardar el adjunto en la carpeta del cliente"),
         ("recordatorios", "Recordarle al cliente que no mandó novedades")]),
    "validacion": Guia(
        "Revisás que cada código exista en la pestaña de conceptos del cliente (19 día no trabajado, "
        "18 vacaciones, 36 descuento de vacaciones) y que no falte nada.",
        "La app lee la planilla y marca lo que esté mal. Si hay errores, corregí y reintentá.",
        [("errores", "Corregir cada error en un clic"),
         ("coherencia", "Comparar con los meses anteriores")]),
    "escala": Guia(
        "Buscás la escala nueva y la actualizás en la pestaña Escalas de tu planilla.",
        "Revisá que la escala del mes esté cargada. Si no hubo cambios, confirmalo.",
        [("convenios", "Una sola escala por convenio para todos los clientes"),
         ("convenios", "Avisar cuando sale una escala nueva")]),
    "preliquidacion": Guia(
        "Pasás las novedades a tu planilla borrador del cliente: su carpeta, el mes, una pestaña nueva.",
        "La app calcula la preliquidación y agrega la pestaña del mes a la planilla de trabajo.",
        [("drive", "Trabajar directo sobre la planilla borrador en Drive"),
         ("pasaje", "Pasar la planilla del cliente a la del sistema")]),
    "liquidacion_sistema": Guia(
        "Exportás la planilla de E-sueldos, la completás con el número de empresa y la volvés a subir. "
        "Revisás que la escala esté en el sistema y, si falta, le mandás un mail para que la suban.",
        "Liquidá en E-sueldos y subí acá el resultado exportado.",
        [("esueldos", "Cargar, liquidar y descargar en E-sueldos solo"),
         ("esueldos", "Verificar la escala en E-sueldos y pedir que la suban")]),
    "comparacion": Guia(
        "La liquidación tiene que dar tal cual el Excel. Si no da, se lo consultás a tu ChatGPT.",
        "La app compara concepto por concepto. Si algo no da, te muestra dónde.",
        [("ia", "Consultar a tu ChatGPT con la diferencia y su explicación")]),
    "aprobacion_liquidacion": Guia(
        "Acá frenás y revisás que esté todo bien.",
        "Revisá y dale tu okay para seguir.",
        []),
    "libro_sueldos": Guia(
        "Bajás el libro ley del sistema y lo comparás con la planilla de liquidación.",
        "Subí el libro de sueldos del mes.",
        [("esueldos", "Descargar el libro ley y compararlo solo")]),
    "cargas_sociales": Guia(
        "Bajás las cargas sociales del sistema y cruzás la información con la liquidación.",
        "Subí las cargas sociales del mes.",
        [("cargas", "Descargar las cargas y hacer los cruces con el F.931")]),
    "aprobacion_cargas": Guia(
        "Cuando está todo listo pero sin cerrar, das el okay y recién ahí se cierra.",
        "Revisá libro, cargas y boletas, y dale tu segundo okay.",
        []),
    "boletas_sindicales": Guia(
        "Generás las boletas de cada sindicato con tus planillas: Comercio es la mayoría, SEFA y La Estrella se "
        "suben por Excel y Camioneros por TXT.",
        "Subí las boletas, o marcá que este cliente no tiene sindicato.",
        [("sindicatos", "Generar las boletas con tus mismas planillas")]),
    "cierre": Guia(
        "Hacés el cierre completo, sin dejar nada para después: recibos, libro, cargas, asientos, "
        "no remunerativos y boletas, guardados en la carpeta del cliente y del año.",
        "La app revisa que esté toda la documentación y cierra el mes.",
        [("cierre", "Armar asientos y declaración de no remunerativos"),
         ("drive", "Guardar el cierre en Drive, por cliente, año y mes"),
         ("buscador", "Encontrar documentación de años anteriores")]),
    "envio": Guia(
        "Mandás siempre el mismo mail: \"Cliente - Recibos 12 2026\", \"Buenos días, envío los recibos, "
        "cualquier duda estamos a disposición\".",
        "Copiá el mail armado, envialo y registrá el envío.",
        [("cierre", "Enviar el mail con los adjuntos, en la fecha de cada cliente")]),
}

# Qué botón ve la liquidadora en el panel según dónde quedó cada empresa.
ACCION_PANEL = {
    "esperando_carga": "Cargar",
    "bloqueada": "Revisar errores",
    "requiere_aprobacion": "Dar el okay",
    "requiere_confirmacion": "Confirmar",
    "pendiente": "Continuar",
    "en_proceso": "Ver",
}

# Funciones que no pertenecen a una etapa: sirven para todo el estudio.
PARA_TODO_EL_ESTUDIO = [
    ("asistente", "Jarvis: pedirle tareas en palabras"),
    ("usuarios", "Usuarios: quién carga y quién aprueba"),
    ("especiales", "SAC, vacaciones y liquidaciones finales"),
    ("alta", "Alta rápida de clientes nuevos"),
    ("vencimientos", "Calendario de vencimientos"),
    ("whatsapp", "Avisos por WhatsApp"),
    ("resumen", "Resumen semanal por mail"),
    ("seguridad", "Claves de ARCA y sindicatos protegidas"),
    ("portal", "Portal para que el cliente baje su documentación"),
]


def accion_corta(stage) -> str:
    """Texto del botón del panel para la etapa actual de un período."""
    if stage is None:
        return "Ver"
    sdef = workflow.STAGE_BY_KEY[stage.key]
    if stage.status == "esperando_carga" and sdef.doc_kind:
        from .models import DOC_TIPOS
        return "Cargar " + DOC_TIPOS[sdef.doc_kind].lower()
    return ACCION_PANEL.get(stage.status, "Ver")


def partes_de(period) -> list[dict]:
    """Estado de cada parte del circuito para un período."""
    by_key = {st.key: st for st in period.stages}
    cur = workflow.current_stage(period)
    out = []
    for p in PARTES:
        stages = [by_key[k] for k in p.etapas if k in by_key]
        done = sum(1 for s in stages if s.status == "completada")
        if done == len(stages):
            estado = "hecha"
        elif cur is not None and cur.key in p.etapas:
            estado = "actual"
        else:
            estado = "pendiente"
        out.append({"parte": p, "stages": stages, "hechas": done, "total": len(stages), "estado": estado})
    return out
