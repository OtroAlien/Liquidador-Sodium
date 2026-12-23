"""Carga empresas FICTICIAS de demostración en distintas etapas del flujo.

Uso:  python scripts/demo.py
No hace nada si ya existen. Los conceptos y porcentajes son solo de ejemplo.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import db, demo  # noqa: E402


def main():
    db.init_engine()
    with db.new_session() as s:
        print("Empresas de demostración creadas." if demo.seed(s) else "Ya existían empresas de demostración.")


if __name__ == "__main__":
    main()
