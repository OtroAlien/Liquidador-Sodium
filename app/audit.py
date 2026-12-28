from __future__ import annotations

from sqlalchemy.orm import Session

from .models import AuditLog


def log(db: Session, actor: str, action: str, *, entity: str = "", entity_id: int | None = None,
        client_id: int | None = None, period_id: int | None = None, **detail) -> AuditLog:
    """Registra una operación. No hace commit: queda en la misma transacción que el cambio."""
    entry = AuditLog(actor=actor or "sistema", action=action, entity=entity, entity_id=entity_id,
                     client_id=client_id, period_id=period_id, detail=_jsonable(detail))
    db.add(entry)
    return entry


def _jsonable(value):
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)
