from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from . import config, db, workflow
from .web import LoginRequired, router


def create_app(db_url: str | None = None) -> FastAPI:
    db.init_engine(db_url)
    with db.new_session() as s:
        workflow.recover_interrupted(s)

    app = FastAPI(title="Liquidador Sodium", docs_url=None, redoc_url=None)
    app.add_middleware(SessionMiddleware, secret_key=config.session_secret(), session_cookie="liq_session",
                       max_age=60 * 60 * 10, same_site="strict", https_only=False)
    app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
    app.include_router(router)

    @app.exception_handler(LoginRequired)
    async def _login(request: Request, exc: LoginRequired):
        return RedirectResponse("/login", status_code=303)

    return app


app = create_app()
