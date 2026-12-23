"""Almacenamiento de documentos por cliente / año / período.

Estructura: data/documentos/<cliente>/<año>/<MM>/<tipo>/v<N>_<archivo>
Los documentos del cliente sin período (p. ej. su planilla de trabajo) van en
data/documentos/<cliente>/general/<tipo>/.

Nunca se sobrescribe un archivo: cada carga crea una versión nueva y la anterior
queda marcada como reemplazada. Si se carga exactamente el mismo archivo (mismo
hash) se reutiliza el documento existente para no duplicar operaciones.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import audit, config
from .models import Client, Document, Period


def slugify(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^A-Za-z0-9._-]+", "_", text).strip("_")
    return text[:80] or "archivo"


def _folder(client: Client, period: Period | None, kind: str) -> Path:
    base = config.DOCS_DIR / f"{client.id:04d}_{slugify(client.name)}"
    if period is None:
        return base / "general" / kind
    return base / str(period.year) / f"{period.month:02d}" / kind


def current(db: Session, client_id: int, period_id: int | None, kind: str) -> Document | None:
    stmt = select(Document).where(Document.client_id == client_id, Document.kind == kind,
                                  Document.superseded.is_(False))
    stmt = stmt.where(Document.period_id.is_(None) if period_id is None else Document.period_id == period_id)
    return db.scalars(stmt.order_by(Document.version.desc())).first()


def history(db: Session, client_id: int, period_id: int | None, kind: str | None = None) -> list[Document]:
    stmt = select(Document).where(Document.client_id == client_id)
    stmt = stmt.where(Document.period_id.is_(None) if period_id is None else Document.period_id == period_id)
    if kind:
        stmt = stmt.where(Document.kind == kind)
    return list(db.scalars(stmt.order_by(Document.kind, Document.version.desc())))


def save(db: Session, *, client: Client, period: Period | None, kind: str, filename: str, content: bytes,
         actor: str, source: str = "carga_manual", notes: str = "", replace_previous: bool = True) -> tuple[Document, bool]:
    """Guarda un archivo. Devuelve (documento, es_nuevo)."""
    sha = hashlib.sha256(content).hexdigest()
    period_id = period.id if period else None
    existing = current(db, client.id, period_id, kind)
    if existing and existing.sha256 == sha:
        return existing, False

    stmt = select(Document.version).where(Document.client_id == client.id, Document.kind == kind)
    stmt = stmt.where(Document.period_id.is_(None) if period_id is None else Document.period_id == period_id)
    last_version = max(db.scalars(stmt).all(), default=0)
    version = last_version + 1

    folder = _folder(client, period, kind)
    folder.mkdir(parents=True, exist_ok=True)
    safe_name = slugify(Path(filename).stem) + Path(filename).suffix.lower()
    path = folder / f"v{version}_{safe_name}"
    path.write_bytes(content)

    if replace_previous and existing:
        existing.superseded = True
    doc = Document(client_id=client.id, period_id=period_id, kind=kind, filename=filename,
                   stored_path=str(path.relative_to(config.DOCS_DIR).as_posix()), sha256=sha,
                   size=len(content), version=version, source=source, uploaded_by=actor, notes=notes)
    db.add(doc)
    db.flush()
    audit.log(db, actor, "documento_guardado", entity="documento", entity_id=doc.id, client_id=client.id,
              period_id=period_id, tipo=kind, archivo=filename, version=version, sha256=sha, origen=source)
    return doc, True


def absolute_path(doc: Document) -> Path:
    path = (config.DOCS_DIR / doc.stored_path).resolve()
    if config.DOCS_DIR.resolve() not in path.parents:
        raise ValueError("Ruta de documento fuera del almacenamiento")
    return path


def read_bytes(doc: Document) -> bytes:
    return absolute_path(doc).read_bytes()
