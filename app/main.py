"""Punto de entrada de la API de Capaso.

Configura FastAPI, crea tablas en el arranque y monta rutas/estáticos.
"""
# app/main.py
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from app.database.connection import engine
from app.models.base import Base

# Importa todos los modelos para que se registren en Base.metadata
from app.models import user_model, message_model, reto_model, evidencia_model

from app.routes import user_routes, webhook_routes, bot_routes, reto_routes

app = FastAPI(title="Capaso Bot API")


@app.on_event("startup")
async def startup():
    """Inicializa la base de datos y asegura defaults idempotentes."""
    async with engine.begin() as conn:
        # Solo necesitas esta extensión si usas server_default=text("gen_random_uuid()")
        await conn.run_sync(lambda sync_conn: sync_conn.execute(text("CREATE EXTENSION IF NOT EXISTS pgcrypto")))
        await conn.run_sync(Base.metadata.create_all)
        # Asegura default de timestamp en mensajes.created_at (idempotente)
        def _ensure_defaults(sync_conn):
            try:
                sync_conn.execute(text("ALTER TABLE IF EXISTS mensajes ALTER COLUMN created_at SET DEFAULT now()"))
            except Exception:
                pass
        await conn.run_sync(_ensure_defaults)


@app.get("/health")
def health():
    """Healthcheck simple para monitoreo."""
    return {"app": "fastapi", "ok": True}


# Registra tus rutas
app.include_router(user_routes.router)
app.include_router(webhook_routes.router)
app.include_router(bot_routes.router)
app.include_router(reto_routes.router)

# Static files for images (e.g., /static/capi.jpg)
app.mount("/static", StaticFiles(directory="app/static"), name="static")
