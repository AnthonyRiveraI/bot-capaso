"""Servicios para registrar mensajes de entrada/salida en la base de datos."""
from app.models.message_model import Mensaje, Direction
from sqlalchemy.ext.asyncio import AsyncSession

async def log_incoming(db: AsyncSession, usuario_id, text=None, media_type=None, media_url=None):
    """Guarda un mensaje entrante.

    Args:
        db: sesión async de SQLAlchemy.
        usuario_id: UUID del usuario.
        text: contenido textual si existe.
        media_type: tipo de media (image, audio, etc.).
        media_url: URL del recurso si aplica.
    """
    db.add(Mensaje(usuario_id=usuario_id, direction=Direction.in_, text=text, media_type=media_type, media_url=media_url))
    await db.commit()

async def log_outgoing(db: AsyncSession, usuario_id, text):
    """Guarda un mensaje saliente de texto."""
    db.add(Mensaje(usuario_id=usuario_id, direction=Direction.out, text=text))
    await db.commit()
