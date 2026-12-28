"""Modelo de datos.

Organización: Cliente -> Período (año/mes) -> Etapas, Documentos, Novedades,
Alertas y Aprobaciones. Todo cambio relevante queda en AuditLog (solo se agrega,
nunca se modifica).
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base, DecimalStr


def now() -> datetime:
    return datetime.now().replace(microsecond=0)


class User(Base):
    __tablename__ = "usuarios"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True)
    full_name: Mapped[str] = mapped_column(String(160), default="")
    password_hash: Mapped[str] = mapped_column(String(255))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)  # puede crear y desactivar usuarios
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Client(Base):
    __tablename__ = "clientes"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    legal_name: Mapped[str] = mapped_column(String(200), default="")
    cuit: Mapped[str] = mapped_column(String(20), default="")
    contact_emails: Mapped[str] = mapped_column(Text, default="")  # separados por coma
    drive_folder_url: Mapped[str] = mapped_column(String(500), default="")
    payroll_system: Mapped[str] = mapped_column(String(120), default="")
    payroll_company_code: Mapped[str] = mapped_column(String(60), default="")
    payroll_notes: Mapped[str] = mapped_column(Text, default="")
    # Mapeo opcional de columnas de la planilla de novedades: {"legajo": "Nro Legajo", ...}
    novedades_column_map: Mapped[dict] = mapped_column(JSON, default=dict)
    email_subject_template: Mapped[str] = mapped_column(String(300), default="")
    email_body_template: Mapped[str] = mapped_column(Text, default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    employees: Mapped[list[Employee]] = relationship(back_populates="client", order_by="Employee.legajo")
    concepts: Mapped[list[Concept]] = relationship(back_populates="client", order_by="Concept.order_index")
    scales: Mapped[list[SalaryScale]] = relationship(back_populates="client")
    accesses: Mapped[list[ExternalAccess]] = relationship(back_populates="client")
    unions: Mapped[list[ClientUnion]] = relationship(back_populates="client")
    periods: Mapped[list[Period]] = relationship(back_populates="client")
    adjustments: Mapped[list[Adjustment]] = relationship(back_populates="client", order_by="Adjustment.id")


class ExternalAccess(Base):
    """Enlace y usuario de un sistema externo. Las contraseñas NO se guardan acá:
    solo una referencia al gestor de credenciales donde viven."""

    __tablename__ = "accesos_externos"
    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clientes.id", ondelete="CASCADE"))
    system: Mapped[str] = mapped_column(String(120))  # Sistema de liquidación, ARCA, sindicato...
    url: Mapped[str] = mapped_column(String(500), default="")
    username: Mapped[str] = mapped_column(String(120), default="")
    credential_ref: Mapped[str] = mapped_column(String(200), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    client: Mapped[Client] = relationship(back_populates="accesses")


class Union(Base):
    __tablename__ = "sindicatos"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160), unique=True)
    import_format: Mapped[str] = mapped_column(String(40), default="")  # excel / txt / portal
    portal_url: Mapped[str] = mapped_column(String(500), default="")
    notes: Mapped[str] = mapped_column(Text, default="")


class ClientUnion(Base):
    __tablename__ = "cliente_sindicatos"
    __table_args__ = (UniqueConstraint("client_id", "union_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clientes.id", ondelete="CASCADE"))
    union_id: Mapped[int] = mapped_column(ForeignKey("sindicatos.id"))
    member_number: Mapped[str] = mapped_column(String(80), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    client: Mapped[Client] = relationship(back_populates="unions")
    union: Mapped[Union] = relationship()


class Employee(Base):
    __tablename__ = "empleados"
    __table_args__ = (UniqueConstraint("client_id", "legajo"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clientes.id", ondelete="CASCADE"))
    legajo: Mapped[str] = mapped_column(String(30))
    full_name: Mapped[str] = mapped_column(String(200))
    cuil: Mapped[str] = mapped_column(String(20), default="")
    category: Mapped[str] = mapped_column(String(120), default="")
    hire_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    union_name: Mapped[str] = mapped_column(String(160), default="")
    # Convenio colectivo del empleado. Vacío = fuera de convenio.
    convenio: Mapped[str] = mapped_column(String(160), default="")
    # Sueldo pactado: si está cargado, se usa como básico en lugar de la escala de la categoría.
    basic_salary: Mapped[Decimal | None] = mapped_column(DecimalStr, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    client: Mapped[Client] = relationship(back_populates="employees")

    @property
    def en_convenio(self) -> bool:
        return bool(self.convenio.strip())


# Tipos de novedad que el sistema entiende para validar (días, superposiciones, etc.)
NOVEDAD_TIPOS = {
    "vacaciones": "Vacaciones",
    "licencia_sin_goce": "Licencia sin goce de sueldo",
    "maternidad": "Licencia por maternidad",
    "paternidad": "Licencia por paternidad",
    "estudio": "Licencia por estudio",
    "dias_no_trabajados": "Días no trabajados",
    "enfermedad": "Licencia por enfermedad",
    "horas_extra": "Horas extra",
    "otro": "Otro concepto",
}

# Cómo se calcula el importe de un concepto en la preliquidación.
CALC_MODOS = {
    "basico_escala": "Básico de la escala × factor (automático por empleado)",
    "dias_basico": "Básico ÷ divisor × cantidad × factor",
    "horas_basico": "Básico ÷ divisor × cantidad × factor",
    "valor_unitario": "Valor unitario × cantidad × factor",
    "importe_informado": "Importe informado en la novedad × factor",
    "porcentaje_remunerativo": "% sobre una base × factor (si no indicás base, el total remunerativo)",
    "antiguedad": "Antigüedad: base × % × años de antigüedad × factor (si no indicás base, el básico)",
    "informativo": "Solo cantidad (sin importe)",
}

APLICA_A = {
    "": "Todos los empleados",
    "en_convenio": "Solo empleados en convenio",
    "fuera_convenio": "Solo fuera de convenio",
}

CONCEPTO_CLASES = {
    "remunerativo": "Remunerativo",
    "no_remunerativo": "No remunerativo",
    "descuento": "Descuento / retención",
}


class Concept(Base):
    """Tabla de referencia de códigos de conceptos, propia de cada cliente."""

    __tablename__ = "conceptos"
    __table_args__ = (UniqueConstraint("client_id", "code"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clientes.id", ondelete="CASCADE"))
    code: Mapped[str] = mapped_column(String(30))  # código que usa el cliente en la planilla
    system_code: Mapped[str] = mapped_column(String(30), default="")  # código en el sistema de liquidación
    description: Mapped[str] = mapped_column(String(200))
    novedad_tipo: Mapped[str] = mapped_column(String(40), default="otro")
    concept_class: Mapped[str] = mapped_column(String(30), default="remunerativo")
    calc_mode: Mapped[str] = mapped_column(String(40), default="informativo")
    divisor: Mapped[Decimal | None] = mapped_column(DecimalStr, nullable=True)
    factor: Mapped[Decimal] = mapped_column(DecimalStr, default=Decimal("1"))
    unit_value: Mapped[Decimal | None] = mapped_column(DecimalStr, nullable=True)
    percentage: Mapped[Decimal | None] = mapped_column(DecimalStr, nullable=True)
    automatic: Mapped[bool] = mapped_column(Boolean, default=False)  # se aplica a todos sin novedad
    # A quién se aplica: "" todos, "en_convenio", "fuera_convenio" o el nombre exacto de un convenio.
    applies_to: Mapped[str] = mapped_column(String(160), default="")
    # Base de los porcentajes y de la antigüedad: códigos de conceptos separados por espacio o coma.
    # También se aceptan REM (total remunerativo) y NOREM (total no remunerativo) calculados hasta ese momento.
    base_codes: Mapped[str] = mapped_column(String(300), default="")
    order_index: Mapped[int] = mapped_column(Integer, default=100)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    client: Mapped[Client] = relationship(back_populates="concepts")

    @property
    def payroll_code(self) -> str:
        return self.system_code or self.code

    def applies(self, emp: "Employee") -> bool:
        target = (self.applies_to or "").strip()
        if not target:
            return True
        if target == "en_convenio":
            return emp.en_convenio
        if target == "fuera_convenio":
            return not emp.en_convenio
        return emp.convenio.strip().lower() == target.lower()


class SalaryScale(Base):
    __tablename__ = "escalas"
    __table_args__ = (UniqueConstraint("client_id", "category", "valid_year", "valid_month"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clientes.id", ondelete="CASCADE"))
    category: Mapped[str] = mapped_column(String(120))
    amount: Mapped[Decimal] = mapped_column(DecimalStr)
    valid_year: Mapped[int] = mapped_column(Integer)
    valid_month: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(200), default="")
    client: Mapped[Client] = relationship(back_populates="scales")


AJUSTE_TIPOS = {
    "importe": "Importe fijo (reemplaza el cálculo, o agrega el concepto si no estaba)",
    "porcentaje": "Porcentaje distinto (para conceptos con %, como antigüedad o presentismo)",
    "no_aplicar": "No liquidar este concepto",
}


class Adjustment(Base):
    """Ajuste manual para casos excepcionales: cambia cómo se liquida un concepto para un empleado
    (o para toda la empresa) en un mes o desde un mes en adelante. Siempre con motivo y registro."""

    __tablename__ = "ajustes"
    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clientes.id", ondelete="CASCADE"))
    employee_id: Mapped[int | None] = mapped_column(ForeignKey("empleados.id"), nullable=True)  # None = todos
    concept_id: Mapped[int] = mapped_column(ForeignKey("conceptos.id"))
    kind: Mapped[str] = mapped_column(String(20))
    value: Mapped[Decimal | None] = mapped_column(DecimalStr, nullable=True)
    from_year: Mapped[int] = mapped_column(Integer)
    from_month: Mapped[int] = mapped_column(Integer)
    to_year: Mapped[int | None] = mapped_column(Integer, nullable=True)  # None = sin fin
    to_month: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reason: Mapped[str] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    client: Mapped[Client] = relationship(back_populates="adjustments")
    employee: Mapped[Employee | None] = relationship()
    concept: Mapped[Concept] = relationship()

    def covers(self, year: int, month: int) -> bool:
        if (year, month) < (self.from_year, self.from_month):
            return False
        return self.to_year is None or (year, month) <= (self.to_year, self.to_month)

    @property
    def range_label(self) -> str:
        desde = f"{self.from_month:02d}/{self.from_year}"
        if self.to_year is None:
            return f"desde {desde} en adelante"
        if (self.to_year, self.to_month) == (self.from_year, self.from_month):
            return f"solo {desde}"
        return f"{desde} a {self.to_month:02d}/{self.to_year}"


class Period(Base):
    __tablename__ = "periodos"
    __table_args__ = (UniqueConstraint("client_id", "year", "month"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clientes.id", ondelete="CASCADE"))
    year: Mapped[int] = mapped_column(Integer)
    month: Mapped[int] = mapped_column(Integer)
    paused: Mapped[bool] = mapped_column(Boolean, default=False)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    client: Mapped[Client] = relationship(back_populates="periods")
    stages: Mapped[list[Stage]] = relationship(back_populates="period", order_by="Stage.order_index",
                                               cascade="all, delete-orphan")

    @property
    def label(self) -> str:
        return f"{self.month:02d}/{self.year}"


class Stage(Base):
    __tablename__ = "etapas"
    __table_args__ = (UniqueConstraint("period_id", "key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    period_id: Mapped[int] = mapped_column(ForeignKey("periodos.id", ondelete="CASCADE"))
    key: Mapped[str] = mapped_column(String(40))
    order_index: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(30), default="pendiente")
    message: Mapped[str] = mapped_column(Text, default="")
    result: Mapped[dict] = mapped_column(JSON, default=dict)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    period: Mapped[Period] = relationship(back_populates="stages")


DOC_TIPOS = {
    "planilla_trabajo": "Planilla de trabajo del cliente",
    "novedades": "Planilla de novedades",
    "preliquidacion": "Preliquidación (Excel)",
    "planilla_trabajo_periodo": "Planilla de trabajo con pestaña del período",
    "liquidacion_sistema": "Resultado del sistema de liquidación",
    "recibos": "Recibos",
    "libro_sueldos": "Libro de sueldos",
    "cargas_sociales": "Cargas sociales",
    "asientos": "Asientos de sueldos",
    "no_remunerativos": "Declaración de conceptos no remunerativos",
    "boleta_sindical": "Boleta sindical",
    "otro": "Otro documento",
}


class Document(Base):
    """Archivo guardado. Nunca se sobrescribe: cada carga es una versión nueva."""

    __tablename__ = "documentos"
    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clientes.id", ondelete="CASCADE"))
    period_id: Mapped[int | None] = mapped_column(ForeignKey("periodos.id", ondelete="CASCADE"), nullable=True)
    kind: Mapped[str] = mapped_column(String(40))
    filename: Mapped[str] = mapped_column(String(300))
    stored_path: Mapped[str] = mapped_column(String(600))
    sha256: Mapped[str] = mapped_column(String(64))
    size: Mapped[int] = mapped_column(Integer)
    version: Mapped[int] = mapped_column(Integer, default=1)
    source: Mapped[str] = mapped_column(String(40), default="carga_manual")  # carga_manual / generado
    superseded: Mapped[bool] = mapped_column(Boolean, default=False)
    uploaded_by: Mapped[str] = mapped_column(String(80), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class NoveltyLine(Base):
    __tablename__ = "novedades"
    id: Mapped[int] = mapped_column(primary_key=True)
    period_id: Mapped[int] = mapped_column(ForeignKey("periodos.id", ondelete="CASCADE"))
    document_id: Mapped[int] = mapped_column(ForeignKey("documentos.id"))
    row_number: Mapped[int] = mapped_column(Integer)
    legajo: Mapped[str] = mapped_column(String(30), default="")
    employee_name: Mapped[str] = mapped_column(String(200), default="")
    employee_id: Mapped[int | None] = mapped_column(ForeignKey("empleados.id"), nullable=True)
    code: Mapped[str] = mapped_column(String(30), default="")
    concept_id: Mapped[int | None] = mapped_column(ForeignKey("conceptos.id"), nullable=True)
    quantity: Mapped[Decimal | None] = mapped_column(DecimalStr, nullable=True)
    amount: Mapped[Decimal | None] = mapped_column(DecimalStr, nullable=True)
    date_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    date_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    observations: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="ok")  # ok / advertencia / error
    issues: Mapped[list] = mapped_column(JSON, default=list)
    employee: Mapped[Employee | None] = relationship()
    concept: Mapped[Concept | None] = relationship()


class Alert(Base):
    __tablename__ = "alertas"
    id: Mapped[int] = mapped_column(primary_key=True)
    period_id: Mapped[int] = mapped_column(ForeignKey("periodos.id", ondelete="CASCADE"))
    stage_key: Mapped[str] = mapped_column(String(40))
    severity: Mapped[str] = mapped_column(String(20))  # error / advertencia / info
    message: Mapped[str] = mapped_column(Text)
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    resolved: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    period: Mapped[Period] = relationship()


class Approval(Base):
    __tablename__ = "aprobaciones"
    id: Mapped[int] = mapped_column(primary_key=True)
    period_id: Mapped[int] = mapped_column(ForeignKey("periodos.id", ondelete="CASCADE"))
    stage_key: Mapped[str] = mapped_column(String(40))
    decision: Mapped[str] = mapped_column(String(30))  # aprobada / correccion / confirmacion
    comment: Mapped[str] = mapped_column(Text, default="")
    user: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class AuditLog(Base):
    __tablename__ = "auditoria"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    actor: Mapped[str] = mapped_column(String(80))
    action: Mapped[str] = mapped_column(String(80))
    entity: Mapped[str] = mapped_column(String(60), default="")
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    client_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    period_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
