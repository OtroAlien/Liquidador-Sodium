"""Rutas web (interfaz HTML)."""
from __future__ import annotations

from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import audit, guia, importers, storage, ui, workflow
from .db import get_db
from .models import (
    AJUSTE_TIPOS,
    APLICA_A,
    CALC_MODOS,
    CONCEPTO_CLASES,
    DOC_TIPOS,
    NOVEDAD_TIPOS,
    Adjustment,
    Alert,
    Approval,
    AuditLog,
    Client,
    ClientUnion,
    Concept,
    Document,
    Employee,
    ExternalAccess,
    NoveltyLine,
    Period,
    SalaryScale,
    Union,
    User,
)
from .security import verify_password

router = APIRouter()
templates = Jinja2Templates(directory=Path(__file__).parent / "templates")
templates.env.globals.update(STATUS_LABELS=workflow.STATUS_LABELS, STAGES=workflow.STAGES,
                             STAGE_BY_KEY=workflow.STAGE_BY_KEY,
                             STAGE_ORDER={s.key: i for i, s in enumerate(workflow.STAGES)}, DOC_TIPOS=DOC_TIPOS,
                             PERIOD_STATUS_LABELS=workflow.PERIOD_STATUS_LABELS, NOVEDAD_TIPOS=NOVEDAD_TIPOS,
                             CALC_MODOS=CALC_MODOS, APLICA_A=APLICA_A, AJUSTE_TIPOS=AJUSTE_TIPOS, CONCEPTO_CLASES=CONCEPTO_CLASES, PARTES=guia.PARTES,
                             PARTE_DE=guia.PARTE_DE, GUIAS=guia.GUIAS, PARA_TODO_EL_ESTUDIO=guia.PARA_TODO_EL_ESTUDIO)
MAX_UPLOAD = 25 * 1024 * 1024
MESES = ["", "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Octubre",
         "Noviembre", "Diciembre"]
templates.env.globals["MESES"] = MESES
templates.env.globals.update(DECISION_LABELS=ui.DECISION_LABELS, LINE_STATUS_LABELS=ui.LINE_STATUS_LABELS,
                             SEVERITY_LABELS=ui.SEVERITY_LABELS, ACTION_LABELS=ui.ACTION_LABELS)
templates.env.filters["detalle"] = ui.detail_text
templates.env.filters["iniciales"] = ui.initials


def fmt_money(value) -> str:
    if value in (None, "", "None"):
        return "—"
    d = Decimal(str(value))
    s = f"{d:,.2f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


templates.env.filters["money"] = fmt_money
templates.env.filters["fecha"] = lambda d: d.strftime("%d/%m/%Y") if d else ""
templates.env.filters["fechahora"] = lambda d: d.strftime("%d/%m/%Y %H:%M") if d else ""


class LoginRequired(Exception):
    pass


class PasswordChangeRequired(Exception):
    pass


def current_user(request: Request) -> str:
    user = request.session.get("user")
    if not user:
        raise LoginRequired()
    if request.session.get("must_change") and request.url.path not in ("/cuenta/contrasena", "/logout"):
        raise PasswordChangeRequired()
    return user


def _is_admin(username: str | None) -> bool:
    if not username:
        return False
    from .db import new_session
    with new_session() as s:
        return bool(s.scalar(select(User.is_admin).where(User.username == username, User.active.is_(True))))


def admin_user(request: Request, user: str = Depends(current_user)) -> str:
    if not _is_admin(user):
        from fastapi import HTTPException
        raise HTTPException(403, "Solo un administrador puede gestionar usuarios")
    return user


def flash(request: Request, message: str, kind: str = "ok"):
    request.session.setdefault("flash", []).append({"kind": kind, "message": message})


def render(request: Request, name: str, **ctx):
    ctx["user"] = request.session.get("user")
    ctx["is_admin"] = _is_admin(ctx["user"])
    ctx["flashes"] = request.session.pop("flash", [])
    if ctx["user"] and "nav_alerts" not in ctx:
        ctx["nav_alerts"] = _open_error_alerts()
    return templates.TemplateResponse(request, name, ctx)


def _open_error_alerts() -> int:
    """Cantidad de alertas de error abiertas, para el contador del menú."""
    from .db import new_session
    with new_session() as s:
        return s.scalar(select(func.count()).select_from(Alert).where(Alert.resolved.is_(False),
                                                                      Alert.severity == "error")) or 0


def back(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303)


async def read_upload(upload: UploadFile) -> bytes:
    content = await upload.read(MAX_UPLOAD + 1)
    if len(content) > MAX_UPLOAD:
        raise ValueError("El archivo supera el máximo de 25 MB")
    if not content:
        raise ValueError("El archivo está vacío")
    return content


def get_client(db: Session, client_id: int) -> Client:
    client = db.get(Client, client_id)
    if client is None:
        raise _not_found()
    return client


def _not_found():
    from fastapi import HTTPException
    return HTTPException(404, "No encontrado")


def get_period(db: Session, period_id: int) -> Period:
    period = db.get(Period, period_id)
    if period is None:
        raise _not_found()
    return period


def dec(value: str | None) -> Decimal | None:
    from . import tabular
    return tabular.parse_decimal(value)


# ------------------------------------------------------------------ autenticación

@router.get("/login", response_class=HTMLResponse)
def login_form(request: Request):
    return render(request, "login.html")


@router.post("/login")
def login(request: Request, username: str = Form(...), password: str = Form(...), db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.username == username.strip(), User.active.is_(True)))
    if user is None or not verify_password(password, user.password_hash):
        audit.log(db, username.strip()[:80], "login_fallido")
        db.commit()
        flash(request, "Usuario o contraseña incorrectos", "error")
        return back("/login")
    request.session.clear()
    request.session["user"] = user.username
    audit.log(db, user.username, "login")
    db.commit()
    if user.must_change_password:
        request.session["must_change"] = True
        flash(request, "Es tu primer ingreso: elegí una contraseña propia para seguir.", "warn")
        return back("/cuenta/contrasena")
    return back("/")


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return back("/login")


# ------------------------------------------------------------------ panel

@router.get("/", response_class=HTMLResponse)
def dashboard(request: Request, anio: int | None = None, mes: int | None = None, user: str = Depends(current_user),
              db: Session = Depends(get_db)):
    today = date.today()
    year, month = anio or today.year, mes or today.month
    clients = list(db.scalars(select(Client).where(Client.active.is_(True)).order_by(Client.name)))
    periods = {p.client_id: p for p in db.scalars(select(Period).where(Period.year == year, Period.month == month))}
    alert_counts = dict(db.execute(
        select(Alert.period_id, func.count()).where(Alert.resolved.is_(False), Alert.severity == "error")
        .group_by(Alert.period_id)).all())
    rows, counter = [], Counter()
    for c in clients:
        p = periods.get(c.id)
        status = workflow.period_status(p) if p else "sin_periodo"
        counter[status] += 1
        cur = workflow.current_stage(p) if p else None
        rows.append({"client": c, "period": p, "status": status, "progress": workflow.progress(p) if p else 0,
                     "stage": cur, "errors": alert_counts.get(p.id, 0) if p else 0,
                     "accion": guia.accion_corta(cur) if p else "",
                     "parte": guia.PARTE_DE.get(cur.key) if cur else None})
    groups = []
    for key, title, hint in DASHBOARD_GROUPS:
        items = [r for r in rows if r["status"] in key]
        if items:
            groups.append({"key": key[0], "title": title, "hint": hint, "rows": items})
    return render(request, "dashboard.html", rows=rows, groups=groups, counter=counter, year=year, month=month,
                  total_clients=len(clients))


# Orden del panel: primero lo que necesita a la liquidadora.
DASHBOARD_GROUPS = [
    (("requiere_intervencion",), "Te toca dar el okay", "Revisá y aprobá para que sigan solas."),
    (("con_errores",), "Con errores para revisar", "Algo no dio. Entrá, mirá el detalle y corregí."),
    (("esperando_documento",), "Esperando un archivo", "Falta subir un archivo para seguir."),
    (("pendiente", "en_proceso", "pausada"), "En marcha o sin empezar", ""),
    (("sin_periodo",), "Todavía sin abrir este mes", ""),
    (("finalizada",), "Terminadas", "Cerradas y enviadas."),
]


@router.get("/circuito", response_class=HTMLResponse)
def circuit(request: Request, user: str = Depends(current_user)):
    return render(request, "circuito.html")


@router.post("/periodos/crear-mes")
def create_month(request: Request, anio: int = Form(...), mes: int = Form(...), user: str = Depends(current_user),
                 db: Session = Depends(get_db)):
    created = 0
    for c in db.scalars(select(Client).where(Client.active.is_(True))):
        exists = db.scalar(select(Period.id).where(Period.client_id == c.id, Period.year == anio, Period.month == mes))
        if not exists:
            workflow.create_period(db, c, anio, mes, user)
            created += 1
    db.commit()
    flash(request, f"Se crearon {created} período(s) para {mes:02d}/{anio}")
    return back(f"/?anio={anio}&mes={mes}")


# ------------------------------------------------------------------ clientes

@router.get("/clientes", response_class=HTMLResponse)
def clients_list(request: Request, user: str = Depends(current_user), db: Session = Depends(get_db)):
    clients = list(db.scalars(select(Client).order_by(Client.active.desc(), Client.name)))
    emp_counts = dict(db.execute(select(Employee.client_id, func.count()).where(Employee.active.is_(True))
                                 .group_by(Employee.client_id)).all())
    return render(request, "clients.html", clients=clients, emp_counts=emp_counts)


CLIENT_FIELDS = ["name", "legal_name", "cuit", "contact_emails", "drive_folder_url", "payroll_system",
                 "payroll_company_code", "payroll_notes", "email_subject_template", "email_body_template", "notes"]


async def _client_form(request: Request) -> dict:
    form = await request.form()
    data = {f: str(form.get(f, "")).strip() for f in CLIENT_FIELDS}
    colmap = {}
    for field in ("legajo", "nombre", "codigo", "cantidad", "desde", "hasta", "importe", "observaciones"):
        v = str(form.get(f"col_{field}", "")).strip()
        if v:
            colmap[field] = v
    data["novedades_column_map"] = colmap
    return data


@router.get("/clientes/nuevo", response_class=HTMLResponse)
def client_new(request: Request, user: str = Depends(current_user)):
    return render(request, "client_form.html", client=None)


@router.post("/clientes/nuevo")
async def client_create(request: Request, user: str = Depends(current_user), db: Session = Depends(get_db)):
    data = await _client_form(request)
    if not data["name"]:
        flash(request, "El nombre es obligatorio", "error")
        return back("/clientes/nuevo")
    if db.scalar(select(Client).where(Client.name == data["name"])):
        flash(request, "Ya existe un cliente con ese nombre", "error")
        return back("/clientes/nuevo")
    client = Client(**data)
    db.add(client)
    db.flush()
    audit.log(db, user, "cliente_creado", entity="cliente", entity_id=client.id, client_id=client.id,
              nombre=client.name)
    db.commit()
    flash(request, f"Cliente {client.name} creado")
    return back(f"/clientes/{client.id}")


@router.get("/clientes/{client_id}", response_class=HTMLResponse)
def client_detail(request: Request, client_id: int, tab: str = "datos", user: str = Depends(current_user),
                  db: Session = Depends(get_db)):
    client = get_client(db, client_id)
    periods = sorted(client.periods, key=lambda p: (p.year, p.month), reverse=True)
    scales = sorted(client.scales, key=lambda s: (s.category, -s.valid_year, -s.valid_month))
    work = storage.history(db, client.id, None, "planilla_trabajo")
    unions = list(db.scalars(select(Union).order_by(Union.name)))
    today = date.today()
    return render(request, "client_detail.html", client=client, tab=tab, periods=periods, scales=scales,
                  work_docs=work, all_unions=unions, workflow=workflow, today=today)


@router.get("/clientes/{client_id}/editar", response_class=HTMLResponse)
def client_edit_form(request: Request, client_id: int, user: str = Depends(current_user),
                     db: Session = Depends(get_db)):
    return render(request, "client_form.html", client=get_client(db, client_id))


@router.post("/clientes/{client_id}/editar")
async def client_edit(request: Request, client_id: int, user: str = Depends(current_user),
                      db: Session = Depends(get_db)):
    client = get_client(db, client_id)
    data = await _client_form(request)
    if not data["name"]:
        flash(request, "El nombre es obligatorio", "error")
        return back(f"/clientes/{client_id}/editar")
    changes = {k: {"antes": getattr(client, k), "despues": v} for k, v in data.items() if getattr(client, k) != v}
    for k, v in data.items():
        setattr(client, k, v)
    audit.log(db, user, "cliente_modificado", entity="cliente", entity_id=client.id, client_id=client.id,
              cambios=changes)
    db.commit()
    flash(request, "Datos guardados")
    return back(f"/clientes/{client_id}")


@router.post("/clientes/{client_id}/activo")
def client_toggle(request: Request, client_id: int, user: str = Depends(current_user), db: Session = Depends(get_db)):
    client = get_client(db, client_id)
    client.active = not client.active
    audit.log(db, user, "cliente_activado" if client.active else "cliente_desactivado", entity="cliente",
              entity_id=client.id, client_id=client.id)
    db.commit()
    return back(f"/clientes/{client_id}")


# --- nómina

def _employee_fields(full_name: str, cuil: str, category: str, union_name: str, convenio: str,
                    hire_date: str, basic_salary: str) -> dict:
    from . import tabular
    salary = dec(basic_salary)
    if salary is not None and salary <= 0:
        raise ValueError("El sueldo pactado tiene que ser mayor a cero")
    conv = convenio.strip()
    if conv.lower() in ("fuera de convenio", "fuera", "fc"):
        conv = ""
    return {"full_name": full_name.strip(), "cuil": cuil.strip(), "category": category.strip(),
            "union_name": union_name.strip(), "convenio": conv,
            "hire_date": tabular.parse_date(hire_date) if hire_date.strip() else None, "basic_salary": salary}


@router.post("/clientes/{client_id}/empleados")
def employee_add(request: Request, client_id: int, legajo: str = Form(...), full_name: str = Form(...),
                 cuil: str = Form(""), category: str = Form(""), union_name: str = Form(""),
                 convenio: str = Form(""), hire_date: str = Form(""), basic_salary: str = Form(""),
                 user: str = Depends(current_user), db: Session = Depends(get_db)):
    client = get_client(db, client_id)
    legajo = legajo.strip()
    if any(e.legajo == legajo for e in client.employees):
        flash(request, f"El legajo {legajo} ya existe", "error")
        return back(f"/clientes/{client_id}?tab=empleados")
    try:
        fields = _employee_fields(full_name, cuil, category, union_name, convenio, hire_date, basic_salary)
    except ValueError as exc:
        flash(request, str(exc), "error")
        return back(f"/clientes/{client_id}?tab=empleados")
    emp = Employee(client_id=client.id, legajo=legajo, **fields)
    db.add(emp)
    db.flush()
    audit.log(db, user, "empleado_creado", entity="empleado", entity_id=emp.id, client_id=client.id, legajo=legajo,
              convenio=emp.convenio or "fuera de convenio",
              sueldo_pactado=str(emp.basic_salary) if emp.basic_salary is not None else "")
    db.commit()
    return back(f"/clientes/{client_id}?tab=empleados")


@router.post("/clientes/{client_id}/empleados/{emp_id}")
def employee_edit(request: Request, client_id: int, emp_id: int, full_name: str = Form(...),
                  cuil: str = Form(""), category: str = Form(""), union_name: str = Form(""),
                  convenio: str = Form(""), hire_date: str = Form(""), basic_salary: str = Form(""),
                  user: str = Depends(current_user), db: Session = Depends(get_db)):
    emp = db.get(Employee, emp_id)
    if emp is None or emp.client_id != client_id:
        raise _not_found()
    try:
        fields = _employee_fields(full_name, cuil, category, union_name, convenio, hire_date, basic_salary)
    except ValueError as exc:
        flash(request, str(exc), "error")
        return back(f"/clientes/{client_id}?tab=empleados")
    before = {k: str(getattr(emp, k) or "") for k in fields}
    for k, v in fields.items():
        setattr(emp, k, v)
    audit.log(db, user, "empleado_editado", entity="empleado", entity_id=emp.id, client_id=client_id,
              legajo=emp.legajo, antes=before, despues={k: str(v or "") for k, v in fields.items()})
    db.commit()
    flash(request, f"Legajo {emp.legajo} guardado")
    return back(f"/clientes/{client_id}?tab=empleados")


@router.post("/clientes/{client_id}/empleados/{emp_id}/activo")
def employee_toggle(request: Request, client_id: int, emp_id: int, user: str = Depends(current_user),
                    db: Session = Depends(get_db)):
    emp = db.get(Employee, emp_id)
    if emp is None or emp.client_id != client_id:
        raise _not_found()
    emp.active = not emp.active
    audit.log(db, user, "empleado_alta" if emp.active else "empleado_baja", entity="empleado", entity_id=emp.id,
              client_id=client_id, legajo=emp.legajo)
    db.commit()
    return back(f"/clientes/{client_id}?tab=empleados")


@router.post("/clientes/{client_id}/importar/{what}")
async def client_import(request: Request, client_id: int, what: str, archivo: UploadFile = File(...),
                        user: str = Depends(current_user), db: Session = Depends(get_db)):
    client = get_client(db, client_id)
    fn = {"empleados": importers.import_employees, "conceptos": importers.import_concepts,
          "escalas": importers.import_scales}.get(what)
    if fn is None:
        raise _not_found()
    try:
        content = await read_upload(archivo)
        result = fn(db, client, archivo.filename, content, user)
    except (ValueError, importers.ImportError_) as exc:
        db.rollback()
        flash(request, f"No se pudo importar: {exc}", "error")
        return back(f"/clientes/{client_id}?tab={what}")
    db.commit()
    flash(request, f"Importación: {result['creados']} nuevos, {result['actualizados']} actualizados")
    for e in result["errores"][:20]:
        flash(request, e, "error")
    return back(f"/clientes/{client_id}?tab={what}")


# --- conceptos

@router.post("/clientes/{client_id}/conceptos")
async def concept_save(request: Request, client_id: int, user: str = Depends(current_user),
                       db: Session = Depends(get_db)):
    client = get_client(db, client_id)
    form = await request.form()
    code = str(form.get("code", "")).strip().upper()
    concept_id = form.get("concept_id")
    try:
        if not code or not str(form.get("description", "")).strip():
            raise ValueError("Código y descripción son obligatorios")
        values = {
            "code": code,
            "system_code": str(form.get("system_code", "")).strip().upper(),
            "description": str(form.get("description")).strip(),
            "novedad_tipo": form.get("novedad_tipo") if form.get("novedad_tipo") in NOVEDAD_TIPOS else "otro",
            "concept_class": form.get("concept_class") if form.get("concept_class") in CONCEPTO_CLASES else "remunerativo",
            "calc_mode": form.get("calc_mode") if form.get("calc_mode") in CALC_MODOS else "informativo",
            "divisor": dec(form.get("divisor")),
            "factor": dec(form.get("factor")) or Decimal(1),
            "unit_value": dec(form.get("unit_value")),
            "percentage": dec(form.get("percentage")),
            "automatic": form.get("automatic") == "on",
            "order_index": int(form.get("order_index") or 100),
            "applies_to": str(form.get("applies_to", "")).strip(),
            "base_codes": " ".join(str(form.get("base_codes", "")).upper().replace(",", " ").split()),
        }
    except ValueError as exc:
        flash(request, str(exc), "error")
        return back(f"/clientes/{client_id}?tab=conceptos")
    if concept_id:
        concept = db.get(Concept, int(concept_id))
        if concept is None or concept.client_id != client.id:
            raise _not_found()
        before = {k: str(getattr(concept, k)) for k in values}
    else:
        if any(c.code == code for c in client.concepts):
            flash(request, f"El código {code} ya existe", "error")
            return back(f"/clientes/{client_id}?tab=conceptos")
        concept = Concept(client_id=client.id)
        db.add(concept)
        before = {}
    for k, v in values.items():
        setattr(concept, k, v)
    db.flush()
    audit.log(db, user, "concepto_guardado", entity="concepto", entity_id=concept.id, client_id=client.id,
              codigo=code, antes=before, despues={k: str(v) for k, v in values.items()})
    db.commit()
    flash(request, f"Concepto {code} guardado")
    return back(f"/clientes/{client_id}?tab=conceptos")


@router.post("/clientes/{client_id}/conceptos/base")
def concepts_starter(request: Request, client_id: int, user: str = Depends(current_user),
                     db: Session = Depends(get_db)):
    client = get_client(db, client_id)
    n = importers.add_starter_concepts(db, client, user)
    db.commit()
    flash(request, f"Se agregaron {n} conceptos base. Revisá los porcentajes de convenio antes de liquidar."
          if n else "Ya estaban todos los conceptos base")
    return back(f"/clientes/{client_id}?tab=conceptos")


@router.post("/clientes/{client_id}/conceptos/{concept_id}/activo")
def concept_toggle(request: Request, client_id: int, concept_id: int, user: str = Depends(current_user),
                   db: Session = Depends(get_db)):
    concept = db.get(Concept, concept_id)
    if concept is None or concept.client_id != client_id:
        raise _not_found()
    concept.active = not concept.active
    audit.log(db, user, "concepto_activado" if concept.active else "concepto_desactivado", entity="concepto",
              entity_id=concept.id, client_id=client_id, codigo=concept.code)
    db.commit()
    return back(f"/clientes/{client_id}?tab=conceptos")


# --- escalas

@router.post("/clientes/{client_id}/escalas")
def scale_add(request: Request, client_id: int, category: str = Form(...), amount: str = Form(...),
              vigencia: str = Form(...), source: str = Form(""), user: str = Depends(current_user),
              db: Session = Depends(get_db)):
    client = get_client(db, client_id)
    try:
        value = dec(amount)
        if value is None or value <= 0:
            raise ValueError("El básico debe ser mayor a cero")
        year, month = importers.parse_vigencia(vigencia)
    except ValueError as exc:
        flash(request, str(exc), "error")
        return back(f"/clientes/{client_id}?tab=escalas")
    importers.upsert_scale(db, client, category.strip(), value, year, month, source.strip() or "carga manual")
    audit.log(db, user, "escala_guardada", entity="cliente", entity_id=client.id, client_id=client.id,
              categoria=category, basico=str(value), vigencia=f"{month:02d}/{year}")
    db.commit()
    flash(request, f"Escala {category} {month:02d}/{year} guardada")
    return back(f"/clientes/{client_id}?tab=escalas")


# --- accesos y sindicatos

@router.post("/clientes/{client_id}/accesos")
def access_add(request: Request, client_id: int, system: str = Form(...), url: str = Form(""),
               username: str = Form(""), credential_ref: str = Form(""), notes: str = Form(""),
               user: str = Depends(current_user), db: Session = Depends(get_db)):
    client = get_client(db, client_id)
    acc = ExternalAccess(client_id=client.id, system=system.strip(), url=url.strip(), username=username.strip(),
                         credential_ref=credential_ref.strip(), notes=notes.strip())
    db.add(acc)
    db.flush()
    audit.log(db, user, "acceso_agregado", entity="acceso", entity_id=acc.id, client_id=client.id, sistema=system)
    db.commit()
    return back(f"/clientes/{client_id}?tab=accesos")


@router.post("/clientes/{client_id}/accesos/{acc_id}/borrar")
def access_delete(request: Request, client_id: int, acc_id: int, user: str = Depends(current_user),
                  db: Session = Depends(get_db)):
    acc = db.get(ExternalAccess, acc_id)
    if acc is None or acc.client_id != client_id:
        raise _not_found()
    audit.log(db, user, "acceso_eliminado", entity="acceso", entity_id=acc.id, client_id=client_id,
              sistema=acc.system, url=acc.url)
    db.delete(acc)
    db.commit()
    return back(f"/clientes/{client_id}?tab=accesos")


@router.post("/clientes/{client_id}/sindicatos")
def union_add(request: Request, client_id: int, union_name: str = Form(...), member_number: str = Form(""),
              import_format: str = Form(""), user: str = Depends(current_user), db: Session = Depends(get_db)):
    client = get_client(db, client_id)
    name = union_name.strip()
    union = db.scalar(select(Union).where(Union.name == name))
    if union is None:
        union = Union(name=name, import_format=import_format.strip())
        db.add(union)
        db.flush()
    if any(cu.union_id == union.id for cu in client.unions):
        flash(request, "El sindicato ya está asociado", "error")
        return back(f"/clientes/{client_id}?tab=accesos")
    db.add(ClientUnion(client_id=client.id, union_id=union.id, member_number=member_number.strip()))
    audit.log(db, user, "sindicato_asociado", entity="cliente", entity_id=client.id, client_id=client.id,
              sindicato=name)
    db.commit()
    return back(f"/clientes/{client_id}?tab=accesos")


@router.post("/clientes/{client_id}/sindicatos/{cu_id}/borrar")
def union_remove(request: Request, client_id: int, cu_id: int, user: str = Depends(current_user),
                 db: Session = Depends(get_db)):
    cu = db.get(ClientUnion, cu_id)
    if cu is None or cu.client_id != client_id:
        raise _not_found()
    audit.log(db, user, "sindicato_desasociado", entity="cliente", entity_id=client_id, client_id=client_id,
              sindicato=cu.union.name)
    db.delete(cu)
    db.commit()
    return back(f"/clientes/{client_id}?tab=accesos")


@router.post("/clientes/{client_id}/planilla")
async def workbook_upload(request: Request, client_id: int, archivo: UploadFile = File(...),
                          user: str = Depends(current_user), db: Session = Depends(get_db)):
    client = get_client(db, client_id)
    if not archivo.filename.lower().endswith((".xlsx", ".xlsm")):
        flash(request, "La planilla de trabajo debe ser .xlsx o .xlsm", "error")
        return back(f"/clientes/{client_id}?tab=documentos")
    try:
        content = await read_upload(archivo)
    except ValueError as exc:
        flash(request, str(exc), "error")
        return back(f"/clientes/{client_id}?tab=documentos")
    doc, new = storage.save(db, client=client, period=None, kind="planilla_trabajo", filename=archivo.filename,
                            content=content, actor=user)
    db.commit()
    flash(request, f"Planilla de trabajo guardada (versión {doc.version})" if new else "Ese archivo ya estaba cargado")
    return back(f"/clientes/{client_id}?tab=documentos")


# ------------------------------------------------------------------ períodos

@router.post("/clientes/{client_id}/periodos")
def period_create(request: Request, client_id: int, anio: int = Form(...), mes: int = Form(...),
                  user: str = Depends(current_user), db: Session = Depends(get_db)):
    client = get_client(db, client_id)
    try:
        period = workflow.create_period(db, client, anio, mes, user)
    except workflow.WorkflowError as exc:
        flash(request, str(exc), "error")
        return back(f"/clientes/{client_id}")
    db.commit()
    return back(f"/periodos/{period.id}")


@router.get("/periodos/{period_id}", response_class=HTMLResponse)
def period_detail(request: Request, period_id: int, user: str = Depends(current_user),
                  db: Session = Depends(get_db)):
    period = get_period(db, period_id)
    alerts = list(db.scalars(select(Alert).where(Alert.period_id == period.id, Alert.resolved.is_(False))
                             .order_by(Alert.id)))
    alerts.sort(key=lambda a: {"error": 0, "advertencia": 1, "info": 2}.get(a.severity, 3))
    lines = list(db.scalars(select(NoveltyLine).where(NoveltyLine.period_id == period.id)
                            .order_by(NoveltyLine.row_number)))
    docs = storage.history(db, period.client_id, period.id)
    approvals = list(db.scalars(select(Approval).where(Approval.period_id == period.id).order_by(Approval.id.desc())))
    log = list(db.scalars(select(AuditLog).where(AuditLog.period_id == period.id).order_by(AuditLog.id.desc())
                          .limit(100)))
    cierre_docs = []
    present = {d.kind for d in docs if not d.superseded}
    for k in workflow.REQUIRED_CLOSING_DOCS + workflow.OPTIONAL_CLOSING_DOCS:
        cierre_docs.append({"kind": k, "label": DOC_TIPOS[k], "ok": k in present,
                            "obligatorio": k in workflow.REQUIRED_CLOSING_DOCS})
    return render(request, "period.html", period=period, client=period.client, current=workflow.current_stage(period),
                  partes=guia.partes_de(period), cierre_docs=cierre_docs,
                  status=workflow.period_status(period), progress=workflow.progress(period), alerts=alerts,
                  lines=lines, docs=docs, approvals=approvals, log=log,
                  preliq=workflow.stage(period, "preliquidacion").result,
                  comparison=workflow.stage(period, "comparacion").result,
                  envio=workflow.stage(period, "envio").result)


@router.post("/periodos/{period_id}/documentos")
async def period_upload(request: Request, period_id: int, tipo: str = Form(...), archivo: UploadFile = File(...),
                        avanzar: str = Form(""), user: str = Depends(current_user), db: Session = Depends(get_db)):
    period = get_period(db, period_id)
    if tipo not in DOC_TIPOS or tipo in ("planilla_trabajo", "preliquidacion", "planilla_trabajo_periodo"):
        flash(request, "Tipo de documento inválido", "error")
        return back(f"/periodos/{period_id}")
    try:
        content = await read_upload(archivo)
    except ValueError as exc:
        flash(request, str(exc), "error")
        return back(f"/periodos/{period_id}")
    doc, new = storage.save(db, client=period.client, period=period, kind=tipo, filename=archivo.filename,
                            content=content, actor=user,
                            replace_previous=tipo != "boleta_sindical" and tipo != "otro")
    if new:
        workflow.on_document_uploaded(db, period, tipo, user)
    db.commit()
    if not new:
        flash(request, "Ese archivo ya estaba cargado (mismo contenido); no se duplicó.", "warn")
    else:
        flash(request, f"{DOC_TIPOS[tipo]} cargado (versión {doc.version})")
        if avanzar and not period.paused:
            return _advance(request, db, period, user)
    return back(f"/periodos/{period_id}")


def _advance(request: Request, db: Session, period: Period, user: str):
    try:
        st = workflow.advance(db, period, user)
    except workflow.WorkflowError as exc:
        flash(request, str(exc), "error")
        return back(f"/periodos/{period.id}")
    if st is None:
        flash(request, "El período está finalizado.")
    else:
        kind = "error" if st.status == "bloqueada" else "ok"
        flash(request, f"{workflow.STAGE_BY_KEY[st.key].title}: {workflow.STATUS_LABELS[st.status]}. {st.message}",
              kind)
    return back(f"/periodos/{period.id}")


@router.post("/periodos/{period_id}/avanzar")
def period_advance(request: Request, period_id: int, user: str = Depends(current_user),
                   db: Session = Depends(get_db)):
    return _advance(request, db, get_period(db, period_id), user)


@router.post("/periodos/{period_id}/decision")
def period_decision(request: Request, period_id: int, accion: str = Form(...), etapa: str = Form(...),
                    comentario: str = Form(""), volver_a: str = Form(""), user: str = Depends(current_user),
                    db: Session = Depends(get_db)):
    period = get_period(db, period_id)
    try:
        if accion == "aprobar":
            workflow.approve(db, period, etapa, user, comentario)
            flash(request, f"{workflow.STAGE_BY_KEY[etapa].title}: aprobada")
            if not period.paused:
                return _advance(request, db, period, user)
        elif accion == "confirmar":
            workflow.confirm(db, period, etapa, user, comentario)
            flash(request, "Confirmado")
            if not period.paused:
                return _advance(request, db, period, user)
        elif accion == "no_corresponde":
            workflow.mark_not_applicable(db, period, etapa, user, comentario)
            flash(request, "Etapa marcada como 'no corresponde'")
            if not period.paused:
                return _advance(request, db, period, user)
        elif accion == "correccion":
            workflow.request_correction(db, period, etapa, volver_a or etapa, user, comentario)
            flash(request, "Corrección registrada. Cuando esté resuelta, continuá el proceso.", "warn")
        else:
            flash(request, "Acción desconocida", "error")
    except workflow.WorkflowError as exc:
        db.rollback()
        flash(request, str(exc), "error")
    return back(f"/periodos/{period_id}")


@router.post("/periodos/{period_id}/pausa")
def period_pause(request: Request, period_id: int, pausar: str = Form(...), user: str = Depends(current_user),
                 db: Session = Depends(get_db)):
    period = get_period(db, period_id)
    workflow.set_paused(db, period, pausar == "1", user)
    flash(request, "Período pausado" if period.paused else "Período reanudado")
    return back(f"/periodos/{period_id}")


# ------------------------------------------------------------------ documentos

@router.get("/documentos/{doc_id}")
def document_download(request: Request, doc_id: int, user: str = Depends(current_user),
                      db: Session = Depends(get_db)):
    doc = db.get(Document, doc_id)
    if doc is None:
        raise _not_found()
    path = storage.absolute_path(doc)
    audit.log(db, user, "documento_descargado", entity="documento", entity_id=doc.id, client_id=doc.client_id,
              period_id=doc.period_id, archivo=doc.filename)
    db.commit()
    stem, suffix = Path(doc.filename).stem, Path(doc.filename).suffix
    name = f"{stem}_v{doc.version}{suffix}" if doc.version > 1 else doc.filename
    return FileResponse(path, filename=name)


@router.get("/plantillas/{name}.xlsx")
def template_download(name: str, user: str = Depends(current_user)):
    if name not in importers.TEMPLATES:
        raise _not_found()
    return Response(importers.template_bytes(name),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="plantilla_{name}.xlsx"'})


# ------------------------------------------------------------------ auditoría

@router.get("/auditoria", response_class=HTMLResponse)
def audit_view(request: Request, cliente: int | None = None, user: str = Depends(current_user),
               db: Session = Depends(get_db)):
    stmt = select(AuditLog).order_by(AuditLog.id.desc()).limit(500)
    if cliente:
        stmt = stmt.where(AuditLog.client_id == cliente)
    entries = list(db.scalars(stmt))
    names = dict(db.execute(select(Client.id, Client.name)).all())
    return render(request, "audit.html", entries=entries, names=names, cliente=cliente)


@router.get("/alertas", response_class=HTMLResponse)
def alerts_view(request: Request, user: str = Depends(current_user), db: Session = Depends(get_db)):
    alerts = list(db.scalars(select(Alert).where(Alert.resolved.is_(False), Alert.severity != "info")
                             .order_by(Alert.severity, Alert.id.desc()).limit(500)))
    alerts.sort(key=lambda a: (0 if a.severity == "error" else 1, -a.id))  # primero los errores
    return render(request, "alerts.html", alerts=alerts)


# ------------------------------------------------------------------ cuenta

@router.get("/cuenta/contrasena", response_class=HTMLResponse)
def password_form(request: Request, user: str = Depends(current_user)):
    return render(request, "password.html")


@router.post("/cuenta/contrasena")
def password_change(request: Request, actual: str = Form(...), nueva: str = Form(...), repetir: str = Form(...),
                    user: str = Depends(current_user), db: Session = Depends(get_db)):
    from .security import hash_password
    account = db.scalar(select(User).where(User.username == user))
    if account is None or not verify_password(actual, account.password_hash):
        flash(request, "La contraseña actual no es correcta", "error")
    elif len(nueva) < 10:
        flash(request, "La nueva contraseña debe tener al menos 10 caracteres", "error")
    elif nueva != repetir:
        flash(request, "Las contraseñas nuevas no coinciden", "error")
    elif nueva == actual:
        flash(request, "La nueva contraseña debe ser distinta de la actual", "error")
    else:
        account.password_hash = hash_password(nueva)
        account.must_change_password = False
        request.session.pop("must_change", None)
        audit.log(db, user, "contrasena_cambiada", entity="usuario", entity_id=account.id)
        db.commit()
        flash(request, "Contraseña actualizada")
        return back("/")
    return back("/cuenta/contrasena")


# ------------------------------------------------------------------ usuarios

@router.get("/usuarios", response_class=HTMLResponse)
def users_list(request: Request, user: str = Depends(admin_user), db: Session = Depends(get_db)):
    users = list(db.scalars(select(User).order_by(User.username)))
    created = request.session.pop("nuevo_usuario", None)
    return render(request, "users.html", users=users, created=created)


@router.post("/usuarios")
def users_create(request: Request, username: str = Form(...), full_name: str = Form(""),
                 user: str = Depends(admin_user), db: Session = Depends(get_db)):
    import re
    import secrets

    from .security import hash_password
    name = username.strip().lower()
    if not re.fullmatch(r"[a-z0-9._-]{3,40}", name):
        flash(request, "El usuario tiene que tener entre 3 y 40 letras, números, punto o guion, sin espacios", "error")
        return back("/usuarios")
    if db.scalar(select(User).where(User.username == name)):
        flash(request, f"Ya existe el usuario {name}", "error")
        return back("/usuarios")
    temporary = secrets.token_urlsafe(9)
    account = User(username=name, full_name=full_name.strip(), password_hash=hash_password(temporary),
                   must_change_password=True)
    db.add(account)
    db.flush()
    audit.log(db, user, "usuario_creado", entity="usuario", entity_id=account.id, usuario=name)
    db.commit()
    request.session["nuevo_usuario"] = {"username": name, "password": temporary}
    return back("/usuarios")


@router.post("/usuarios/{user_id}/clave")
def users_reset(request: Request, user_id: int, user: str = Depends(admin_user), db: Session = Depends(get_db)):
    import secrets

    from .security import hash_password
    account = db.get(User, user_id)
    if account is None:
        raise _not_found()
    temporary = secrets.token_urlsafe(9)
    account.password_hash = hash_password(temporary)
    account.must_change_password = True
    audit.log(db, user, "usuario_clave_reiniciada", entity="usuario", entity_id=account.id, usuario=account.username)
    db.commit()
    request.session["nuevo_usuario"] = {"username": account.username, "password": temporary}
    return back("/usuarios")


@router.post("/usuarios/{user_id}/activo")
def users_toggle(request: Request, user_id: int, user: str = Depends(admin_user), db: Session = Depends(get_db)):
    account = db.get(User, user_id)
    if account is None:
        raise _not_found()
    if account.username == user:
        flash(request, "No podés desactivar tu propio usuario", "error")
        return back("/usuarios")
    account.active = not account.active
    audit.log(db, user, "usuario_activado" if account.active else "usuario_desactivado", entity="usuario",
              entity_id=account.id, usuario=account.username)
    db.commit()
    return back("/usuarios")


# ------------------------------------------------------------------ ajustes excepcionales

@router.post("/clientes/{client_id}/ajustes")
def adjustment_add(request: Request, client_id: int, concept_id: int = Form(...), kind: str = Form(...),
                   employee_id: str = Form(""), value: str = Form(""), desde: str = Form(...), hasta: str = Form(""),
                   reason: str = Form(...), user: str = Depends(current_user), db: Session = Depends(get_db)):
    client = get_client(db, client_id)
    url = f"/clientes/{client_id}?tab=ajustes"
    try:
        concept = db.get(Concept, concept_id)
        if concept is None or concept.client_id != client.id:
            raise ValueError("Elegí un concepto de esta empresa")
        emp = None
        if employee_id:
            emp = db.get(Employee, int(employee_id))
            if emp is None or emp.client_id != client.id:
                raise ValueError("Elegí un empleado de esta empresa")
        if kind not in AJUSTE_TIPOS:
            raise ValueError("Tipo de ajuste inválido")
        amount = dec(value)
        if kind in ("importe", "porcentaje") and (amount is None or amount < 0):
            raise ValueError("Falta el valor del ajuste (un número positivo)")
        if kind == "porcentaje" and concept.calc_mode not in ("porcentaje_remunerativo", "antiguedad"):
            raise ValueError(f"{concept.code} no se calcula con porcentaje: usá un importe fijo")
        if kind == "no_aplicar":
            amount = None
        fy, fm = importers.parse_vigencia(desde)
        ty = tm = None
        if hasta.strip():
            ty, tm = importers.parse_vigencia(hasta)
            if (ty, tm) < (fy, fm):
                raise ValueError("'Hasta' no puede ser anterior a 'Desde'")
        if len(reason.strip()) < 5:
            raise ValueError("Escribí el motivo del ajuste")
    except ValueError as exc:
        flash(request, str(exc), "error")
        return back(url)
    adj = Adjustment(client_id=client.id, employee_id=emp.id if emp else None, concept_id=concept.id, kind=kind,
                     value=amount, from_year=fy, from_month=fm, to_year=ty, to_month=tm, reason=reason.strip(),
                     created_by=user)
    db.add(adj)
    db.flush()
    audit.log(db, user, "ajuste_creado", entity="ajuste", entity_id=adj.id, client_id=client.id,
              empleado=emp.legajo if emp else "todos", concepto=concept.code, tipo=kind,
              valor=str(amount) if amount is not None else "", meses=adj.range_label, motivo=adj.reason)
    reopened = _reopen_periods(db, client, adj, user, f"{concept.code} · {adj.reason}")
    db.commit()
    flash(request, "Ajuste guardado" + (f". Se volvió a la preliquidación en: {', '.join(reopened)}" if reopened else ""))
    return back(url)


@router.post("/clientes/{client_id}/ajustes/{adj_id}/anular")
def adjustment_cancel(request: Request, client_id: int, adj_id: int, user: str = Depends(current_user),
                      db: Session = Depends(get_db)):
    client = get_client(db, client_id)
    adj = db.get(Adjustment, adj_id)
    if adj is None or adj.client_id != client.id or not adj.active:
        raise _not_found()
    adj.active = False
    audit.log(db, user, "ajuste_anulado", entity="ajuste", entity_id=adj.id, client_id=client.id,
              concepto=adj.concept.code, motivo=adj.reason)
    reopened = _reopen_periods(db, client, adj, user, f"se anuló el ajuste de {adj.concept.code}")
    db.commit()
    flash(request, "Ajuste anulado" + (f". Se volvió a la preliquidación en: {', '.join(reopened)}" if reopened else ""))
    return back(f"/clientes/{client_id}?tab=ajustes")


def _reopen_periods(db: Session, client: Client, adj: Adjustment, user: str, reason: str) -> list[str]:
    out = []
    for period in client.periods:
        if adj.covers(period.year, period.month) and workflow.reopen_for_adjustment(db, period, user, reason):
            out.append(period.label)
    return out


# ------------------------------------------------------------------ primeros pasos

@router.get("/primeros-pasos", response_class=HTMLResponse)
def tutorial(request: Request, cliente: int | None = None, user: str = Depends(current_user),
             db: Session = Depends(get_db)):
    clients = list(db.scalars(select(Client).where(Client.active.is_(True)).order_by(Client.id.desc())))
    own = [c for c in clients if "(ficticia)" not in c.name]
    client = next((c for c in clients if c.id == cliente), None) if cliente else (own[0] if own else None)
    return render(request, "tutorial.html", clients=clients, client=client,
                  steps=guia.tutorial_steps(client) if client else guia.tutorial_steps(None))
