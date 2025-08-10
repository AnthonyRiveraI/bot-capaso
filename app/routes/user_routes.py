from fastapi import APIRouter, Depends, HTTPException, Request
import logging
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, delete
from sqlalchemy.exc import IntegrityError
from uuid import UUID
from app.database.connection import get_db
from app.models.user_model import Usuario
from app.models.message_model import Mensaje
from app.models.reto_model import Reto
from app.schemas.user_schema import UserCreate, UserResponse, UserUpdate
from app.utils.phone import norm_phone
from app.services.evolution import send_text, send_media
import os

router = APIRouter(prefix="/usuarios", tags=["Usuarios"])
logger = logging.getLogger("uvicorn.error")

@router.post("/", response_model=UserResponse)
async def crear_usuario(user: UserCreate, request: Request, db: AsyncSession = Depends(get_db)):
    payload = user.model_dump()
    payload["telefono"] = norm_phone(payload.get("telefono"))
    nuevo_usuario = Usuario(**payload)
    db.add(nuevo_usuario)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="El teléfono ya existe")
    await db.refresh(nuevo_usuario)

    # Saludo de bienvenida (no bloquear si falla) — formato amigable para WhatsApp
    welcome_text = (
        "*¡Bienvenido/a a Capaso!* 👋\n\n"
        "Estoy aquí para ayudarte a crecer con pequeños retos diarios.\n\n"
        "🧭 *¿Qué puedes hacer ahora?*\n"
        "• Escribe *reto* para recibir el reto de hoy.\n"
        "• Cuando lo termines, responde *done* (o *listo* / *hecho*).\n"
        "• Escribe *estado* para ver tus puntos y racha.\n"
        "• Define intereses: *intereses: lectura, fitness, finanzas*.\n"
        "• Ajusta nivel (1-5): *nivel 3*.\n"
        "• Mira el *ranking* o escribe *ayuda* para ver comandos."
    )

    try:
        # Imagen de bienvenida: preferir un solo mensaje (imagen con caption)
        ext_url = os.getenv("WELCOME_IMAGE_URL") or os.getenv("CAPASO_IMAGE_URL")
        public_base = os.getenv("PUBLIC_BASE_URL")
        img_url: str | None
        if ext_url:
            img_url = ext_url
        elif public_base:
            base = public_base.rstrip("/") + "/"
            img_url = f"{base}static/capi.jpg"
        else:
            img_url = None

        if img_url:
            try:
                url_l = img_url.lower()
                mimetype = "image/png" if url_l.endswith(".png") else "image/jpeg"
                await send_media(
                    payload["telefono"],
                    mediatype="image",
                    mimetype=mimetype,
                    media=img_url,
                    caption=welcome_text,
                    db=db,
                    usuario_id=nuevo_usuario.id,
                )
            except Exception:
                logger.exception("[usuarios] fallo al enviar imagen de bienvenida")
                # Fallback a texto único si la imagen falla
                try:
                    await send_text(payload["telefono"], welcome_text, db=db, usuario_id=nuevo_usuario.id)
                except Exception:
                    logger.exception("[usuarios] fallo al enviar texto de bienvenida tras fallo de imagen")
        else:
            # Si no hay URL pública, enviar solo texto
            logger.warning("[usuarios] Sin URL pública para imagen; enviando texto de bienvenida")
            await send_text(payload["telefono"], welcome_text, db=db, usuario_id=nuevo_usuario.id)
    except Exception:
        try:
            await db.rollback()
        except Exception:
            pass
        logger.exception("[usuarios] fallo al enviar mensaje de bienvenida")

    return nuevo_usuario

@router.get("/", response_model=list[UserResponse])
async def listar_usuarios(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Usuario))
    return result.scalars().all()



@router.put("/{usuario_id}", response_model=UserResponse)
async def actualizar_usuario(usuario_id: UUID, data: UserUpdate, db: AsyncSession = Depends(get_db)):
    q = await db.execute(select(Usuario).where(Usuario.id == usuario_id))
    user = q.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")

    # aplica solo los campos enviados
    for k, v in data.model_dump(exclude_unset=True).items():
        if k == "telefono":
            v = norm_phone(v)
        setattr(user, k, v)

    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="El teléfono ya existe")
    await db.refresh(user)
    return user

@router.delete("/{usuario_id}", status_code=204)
async def eliminar_usuario(usuario_id: UUID, db: AsyncSession = Depends(get_db)):
    q = await db.execute(select(Usuario).where(Usuario.id == usuario_id))
    user = q.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")

    # Borra dependencias por si la FK no tiene ON DELETE CASCADE en la BD
    await db.execute(delete(Mensaje).where(Mensaje.usuario_id == usuario_id))
    await db.execute(delete(Reto).where(Reto.usuario_id == usuario_id))
    await db.delete(user)
    await db.commit()
    return None