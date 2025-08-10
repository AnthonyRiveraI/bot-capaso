"""Consultas de historial de mensajes y retos recientes por usuario."""
from typing import List, Tuple, Union
from uuid import UUID
from sqlalchemy import select, desc
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.message_model import Mensaje, Direction
from app.models.reto_model import Reto

UsuarioId = Union[UUID, str]

async def ultimos_mensajes(db: AsyncSession, usuario_id: UsuarioId, limit=8) -> List[Tuple[str, str]]:
    """Devuelve una conversación resumida (rol, texto) ordenada del más antiguo al más reciente."""
    q = await db.execute(
        select(Mensaje.direction, Mensaje.text)
        .where(Mensaje.usuario_id == usuario_id)
        .order_by(desc(Mensaje.created_at))
        .limit(limit)
    )
    rows = q.all()
    convo = []
    for d, t in rows[::-1]:
        role = "user" if d == Direction.in_ else "assistant"
        if t:
            convo.append((role, t))
    return convo

async def ultimos_retos(db: AsyncSession, usuario_id: UsuarioId, limit=3):
    """Lista de retos recientes (texto, fecha, completado)."""
    q = await db.execute(
        select(Reto.texto_reto, Reto.fecha, Reto.completado)
        .where(Reto.usuario_id == usuario_id)
        .order_by(desc(Reto.fecha))
        .limit(limit)
    )
    return q.all()
