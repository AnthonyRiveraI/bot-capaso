"""Rutas REST para crear y completar retos por teléfono."""
# app/routes/reto_routes.py
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.database.connection import get_db
from app.models.user_model import Usuario
from app.schemas.user_schema import UserResponse
from app.services.reto_service import crear_reto_diario, marcar_completado

router = APIRouter(prefix="/retos", tags=["Retos"])

@router.post("/diario/{telefono}", response_model=dict)
async def reto_diario(telefono: str, db: AsyncSession = Depends(get_db)):
    """Crea el reto de hoy para el usuario y devuelve el texto."""
    q = await db.execute(select(Usuario).where(Usuario.telefono==telefono))
    user = q.scalar_one_or_none()
    if not user: raise HTTPException(404, "Usuario no encontrado")
    reto = await crear_reto_diario(db, user)
    return {"reto": reto.texto_reto}

@router.post("/completar/{telefono}", response_model=dict)
async def completar_reto(telefono: str, db: AsyncSession = Depends(get_db)):
    """Marca como completado el reto de hoy del usuario."""
    q = await db.execute(select(Usuario).where(Usuario.telefono==telefono))
    user = q.scalar_one_or_none()
    if not user: raise HTTPException(404, "Usuario no encontrado")
    reto, changed = await marcar_completado(db, user)
    if not reto: raise HTTPException(404, "No hay reto hoy")
    return {"ok": True, "puntos": user.puntos, "racha": user.racha, "changed": changed}
