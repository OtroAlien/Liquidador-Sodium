"""Configuración de la aplicación.

Todo se puede sobrescribir con variables de entorno. Por defecto los datos
(base SQLite y documentos) quedan en ./data, que está fuera del control de git
porque contiene información personal y salarial.
"""
from __future__ import annotations

import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("LIQ_DATA_DIR", BASE_DIR / "data")).resolve()
DOCS_DIR = DATA_DIR / "documentos"
DB_URL = os.environ.get("LIQ_DB_URL", f"sqlite:///{(DATA_DIR / 'liquidador.db').as_posix()}")


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    DOCS_DIR.mkdir(parents=True, exist_ok=True)


def session_secret() -> str:
    """Clave de firma de sesiones: variable de entorno o archivo local generado una vez."""
    env = os.environ.get("LIQ_SECRET_KEY")
    if env:
        return env
    ensure_dirs()
    key_file = DATA_DIR / "secret.key"
    if not key_file.exists():
        key_file.write_text(secrets.token_hex(32), encoding="utf-8")
    return key_file.read_text(encoding="utf-8").strip()
