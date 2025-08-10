"""Rutas utilitarias del bot (envío directo, ranking y broadcast)."""
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc
from app.database.connection import get_db
from app.models.user_model import Usuario
from app.services.evolution import send_text
from app.services.reto_service import crear_reto_diario, marcar_completado
from datetime import datetime
import asyncio

router = APIRouter(prefix="/bot", tags=["Bot"])

@router.get("/ping")
async def ping():  # health
    """Healthcheck del módulo bot."""
    return {"ok": True}

@router.post("/send")
async def send(number: str, text: str):
    """Envia un texto a un número (soporte de pruebas)."""
    return await send_text(number, text)

@router.post("/reto/diario/{telefono}")
async def reto_diario(telefono: str, db: AsyncSession = Depends(get_db)):
    """Genera y envía el reto diario a un usuario por teléfono."""
    q = await db.execute(select(Usuario).where(Usuario.telefono == telefono))
    u = q.scalar_one_or_none()
    if not u: 
        return {"ok": False, "msg": "Usuario no encontrado"}
    reto = await crear_reto_diario(db, u)
    await send_text(telefono, f"🔥 Reto de hoy: {reto.texto_reto}", db=db, usuario_id=u.id)
    return {"ok": True}

@router.post("/reto/completar/{telefono}")
async def reto_completar(telefono: str, db: AsyncSession = Depends(get_db)):
    """Marca el reto de hoy como completado y notifica al usuario."""
    q = await db.execute(select(Usuario).where(Usuario.telefono == telefono))
    u = q.scalar_one_or_none()
    if not u: 
        return {"ok": False, "msg": "Usuario no encontrado"}

    r, changed = await marcar_completado(db, u)
    if not r:
        return {"ok": False, "msg": "No hay reto hoy"}
    if changed:
        await send_text(telefono, f"✅ ¡Bien! +10 pts. Racha: {u.racha} día(s). Usa 'estado' o 'ranking'.", db=db, usuario_id=u.id)
    else:
        await send_text(telefono, f"Ya habías completado el reto de hoy. Puntos: {u.puntos} | Racha: {u.racha} día(s). Usa 'estado' o 'ayuda'.", db=db, usuario_id=u.id)
    return {"ok": True, "puntos": u.puntos, "racha": u.racha, "changed": changed}


@router.get("/ranking")
async def ranking(db: AsyncSession = Depends(get_db)):
    """Devuelve el Top 5 por puntos."""
    q = await db.execute(select(Usuario.nombre, Usuario.puntos).order_by(desc(Usuario.puntos)).limit(5))
    top = q.all()
    return {"top": [{"nombre": n, "puntos": p} for (n, p) in top]}




@router.post("/broadcast/reto-diario")
async def broadcast_reto_diario(db: AsyncSession = Depends(get_db)):
    """Envía el reto diario a todos los usuarios registrados."""
    # Cargar solo datos inmutables necesarios para evitar lazy-load tras rollbacks
    q = await db.execute(select(Usuario.id, Usuario.telefono))
    usuarios = q.all()  # list[tuple[id, telefono]]

    enviados, fallos = 0, 0
    detalles = []
    fecha = datetime.utcnow()

    for uid, tel in usuarios:
        try:
            # Recargar el usuario en cada iteración para evitar atributos expirados
            q_u = await db.execute(select(Usuario).where(Usuario.id == uid))
            u = q_u.scalar_one_or_none()
            if not u:
                detalles.append({"tel": tel, "ok": False, "err": "usuario no encontrado"})
                fallos += 1
                continue
            reto = await crear_reto_diario(db, u)  # usa historial; no duplica por día
            await send_text(tel, f"🔥 Reto de hoy: {reto.texto_reto}", db=db, usuario_id=u.id)
            enviados += 1
            detalles.append({"tel": tel, "ok": True})
        except Exception as e:
            await db.rollback()  # <- IMPRESCINDIBLE por usuario
            fallos += 1
            detalles.append({"tel": tel, "ok": False, "err": str(e)})

    return {
        "ok": True,
        "fecha": fecha,
        "total": len(usuarios),
        "enviados": enviados,
        "fallos": fallos,
        "detalles": detalles,
    }