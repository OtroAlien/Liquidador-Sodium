"""Crea o actualiza un usuario de la aplicación.

Uso:  python scripts/crear_usuario.py <usuario> ["Nombre completo"]
La contraseña se pide por consola (no queda en el historial).
"""
from __future__ import annotations

import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select  # noqa: E402

from app import audit, db  # noqa: E402
from app.models import User  # noqa: E402
from app.security import hash_password  # noqa: E402


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    username = sys.argv[1].strip()
    full_name = sys.argv[2] if len(sys.argv) > 2 else ""
    password = getpass.getpass("Contraseña: ")
    if len(password) < 10:
        print("La contraseña debe tener al menos 10 caracteres.")
        sys.exit(1)
    if password != getpass.getpass("Repetir contraseña: "):
        print("Las contraseñas no coinciden.")
        sys.exit(1)
    db.init_engine()
    with db.new_session() as s:
        user = s.scalar(select(User).where(User.username == username))
        if user is None:
            user = User(username=username, full_name=full_name, password_hash=hash_password(password))
            s.add(user)
            audit.log(s, "consola", "usuario_creado", entity="usuario", usuario=username)
            print(f"Usuario '{username}' creado.")
        else:
            user.password_hash = hash_password(password)
            user.active = True
            audit.log(s, "consola", "usuario_contrasena_cambiada", entity="usuario", usuario=username)
            print(f"Contraseña de '{username}' actualizada.")
        s.commit()


if __name__ == "__main__":
    main()
