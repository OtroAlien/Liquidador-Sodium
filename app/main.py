from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from . import config, db, workflow
from .demo_views import router as demo_router
from .web import LoginRequired, PasswordChangeRequired, router


def create_app(db_url: str | None = None) -> FastAPI:
    db.init_engine(db_url)
    with db.new_session() as s:
        workflow.sync_stage_order(s)
        workflow.recover_interrupted(s)
        _bootstrap_admin(s)
        if os.environ.get("LIQ_DEMO_SEED") == "1":
            from . import demo
            demo.seed(s)

    app = FastAPI(title="Liquidador Sodium", docs_url=None, redoc_url=None)
    app.add_middleware(SessionMiddleware, secret_key=config.session_secret(), session_cookie="liq_session",
                       max_age=60 * 60 * 10, same_site="strict",
                       https_only=os.environ.get("LIQ_HTTPS_ONLY") == "1")
    app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
    app.include_router(router)
    app.include_router(demo_router)

    @app.exception_handler(LoginRequired)
    async def _login(request: Request, exc: LoginRequired):
        return RedirectResponse("/login", status_code=303)

    @app.exception_handler(PasswordChangeRequired)
    async def _change(request: Request, exc: PasswordChangeRequired):
        return RedirectResponse("/cuenta/contrasena", status_code=303)

    return app


def _bootstrap_admin(s):
    """Primer usuario en un servidor nuevo: solo si la base no tiene usuarios y están
    definidas LIQ_ADMIN_USER y LIQ_ADMIN_PASSWORD. Después se puede borrar la variable."""
    from sqlalchemy import func, select

    from . import audit
    from .models import User
    from .security import hash_password

    username = os.environ.get("LIQ_ADMIN_USER", "").strip()
    password = os.environ.get("LIQ_ADMIN_PASSWORD", "")
    if not s.scalar(select(func.count()).select_from(User).where(User.is_admin.is_(True))):
        # bases anteriores a los usuarios con permisos: el usuario inicial (o el primero) queda como administrador
        first = (s.scalar(select(User).where(User.username == username)) if username else None) or \
            s.scalar(select(User).order_by(User.id))
        if first is not None:
            first.is_admin = True
            s.commit()
    if not username or len(password) < 10:
        return
    if s.scalar(select(func.count()).select_from(User)):
        return
    s.add(User(username=username, password_hash=hash_password(password), is_admin=True))
    audit.log(s, "sistema", "usuario_inicial_creado", entity="usuario", usuario=username)
    s.commit()


app = create_app()
