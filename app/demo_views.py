"""Pantallas de demostración de las funciones planificadas (todavía no conectadas).

Cada pantalla muestra cómo va a funcionar una función de la hoja de ruta, con datos
de ejemplo. Todas llevan el aviso "Vista de demostración" para que nadie confunda
estas pantallas con funciones operativas.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import get_db
from .models import Client
from .web import current_user, render

router = APIRouter(prefix="/demo")

# (número, título, pantalla, tipo) tipo: R = conversado con Maru, E = extra
ROADMAP = [
    ("A", "Integraciones del circuito principal", [
        (1, "Lectura automática de mails de novedades", "bandeja", "R"),
        (2, "Trabajar sobre la planilla borrador real en Drive", "drive", "R"),
        (3, "Carpeta \"borrador\" en Drive", "drive", "R"),
        (4, "Datos de acceso desde la planilla borrador con bóveda cifrada", "seguridad", "R"),
        (5, "Planilla de carga masiva de E-sueldos", "esueldos", "R"),
        (6, "Verificar escala en E-sueldos y pedir que la suban", "esueldos", "R"),
        (7, "Robot de E-sueldos: subir, liquidar y descargar", "esueldos", "R"),
        (8, "Libro ley: descarga y comparación", "esueldos", "R"),
        (9, "Cargas sociales: descarga y cruces F.931", "cargas", "R"),
        (10, "Generadores de boletas sindicales", "sindicatos", "R"),
        (11, "Asientos de sueldos", "cierre", "R"),
        (12, "Declaración de conceptos no remunerativos", "cierre", "R"),
        (13, "Guardar el cierre en Drive", "drive", "R"),
        (14, "Envío real de mails con adjuntos", "cierre", "R"),
        (15, "Envío programado por cliente", "cierre", "R"),
        (16, "Nota del mes opcional en el mail", "cierre", "R"),
    ]),
    ("B", "Inteligencia artificial", [
        (17, "Consulta a su ChatGPT cuando la liquidación no da", "ia", "R"),
        (18, "Jarvis, asistente de operaciones", "asistente", "R"),
        (19, "Instructivo editable que la IA usa como contexto", "ia", "R"),
        (20, "Pasaje de la planilla del cliente a la del sistema", "pasaje", "R"),
    ]),
    ("C", "Operación del estudio", [
        (21, "Usuarios y roles (operadora / dueña que aprueba)", "usuarios", "R"),
        (22, "SAC, vacaciones y liquidaciones finales", "especiales", "R"),
        (23, "Alta rápida de clientes nuevos", "alta", "R"),
        (24, "Escala única por convenio", "convenios", "R"),
        (25, "Búsqueda de documentación histórica", "buscador", "R"),
    ]),
    ("D", "Extras", [
        (26, "Recordatorio a clientes que no mandaron novedades", "recordatorios", "E"),
        (27, "Calendario de vencimientos", "vencimientos", "E"),
        (28, "Aviso por WhatsApp", "whatsapp", "E"),
        (29, "Coherencia de novedades contra meses anteriores", "coherencia", "E"),
        (30, "Aviso cuando un cliente responde", "bandeja", "E"),
        (31, "Detección automática de nuevas escalas", "convenios", "E"),
        (32, "Resumen semanal por mail", "resumen", "E"),
        (33, "Seguridad reforzada", "seguridad", "E"),
        (34, "Portal para que cada cliente descargue su documentación", "portal", "E"),
    ]),
    ("E", "Pedidos de la demo", [
        (35, "Guardar los adjuntos de los mails en las carpetas de la compu", "descargas", "R"),
        (36, "Corrección de errores en un clic", "errores", "R"),
    ]),
]

SCREENS = {
    "bandeja": "Bandeja de correo",
    "drive": "Google Drive",
    "esueldos": "Robot E-sueldos",
    "cargas": "Cargas sociales",
    "sindicatos": "Boletas sindicales",
    "cierre": "Cierre y envíos",
    "ia": "Análisis con IA",
    "asistente": "Jarvis",
    "pasaje": "Pasaje de planillas",
    "usuarios": "Usuarios y roles",
    "especiales": "SAC y liquidaciones especiales",
    "alta": "Alta rápida de clientes",
    "convenios": "Escalas por convenio",
    "buscador": "Buscador histórico",
    "recordatorios": "Recordatorios a clientes",
    "vencimientos": "Calendario de vencimientos",
    "whatsapp": "Avisos por WhatsApp",
    "coherencia": "Coherencia de novedades",
    "resumen": "Resumen semanal",
    "seguridad": "Seguridad",
    "portal": "Portal de clientes",
    "descargas": "Adjuntos a carpetas",
    "errores": "Corrección de errores",
}


def _items_for(screen: str) -> list[tuple]:
    return [it for _, _, items in ROADMAP for it in items if it[2] == screen]


def _clients(db: Session) -> list[str]:
    names = [c.name for c in db.scalars(select(Client).where(Client.active.is_(True)).order_by(Client.name))]
    fallback = ["Panadería La Espiga (ficticia)", "Transportes del Sur (ficticia)", "Farmacia Central (ficticia)",
                "Estudio Contable Norte (ficticia)", "Ferretería El Tornillo (ficticia)", "Café Plaza (ficticia)",
                "Librería Alfa (ficticia)"]
    return (names + [n for n in fallback if n not in names])[:7]


@router.get("", response_class=HTMLResponse)
def index(request: Request, user: str = Depends(current_user)):
    return render(request, "demo/index.html", roadmap=ROADMAP, screens=SCREENS)


@router.get("/{screen}", response_class=HTMLResponse)
def screen(request: Request, screen: str, user: str = Depends(current_user), db: Session = Depends(get_db)):
    if screen not in SCREENS:
        from fastapi import HTTPException
        raise HTTPException(404, "No encontrado")
    clients = _clients(db)
    return render(request, f"demo/{screen}.html", screen=screen, title=SCREENS[screen], items=_items_for(screen),
                  c=clients, screens=SCREENS)
