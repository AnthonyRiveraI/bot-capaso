"""Webhook de Evolution/WhatsApp para recibir y responder mensajes."""
from __future__ import annotations
from fastapi import APIRouter, Request, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import Dict, Any
import re
import json
import logging
import os
from app.utils.phone import norm_phone
from app.database.connection import get_db
from app.models.user_model import Usuario
from app.services.evolution import send_text, send_media
from app.services.reto_service import crear_reto_diario, marcar_completado, responder_mensaje
from app.models.message_model import Mensaje, Direction

logger = logging.getLogger("uvicorn.error")
router = APIRouter(prefix="/webhook", tags=["Webhook"])

ALLOWED_EVENTS = {"MESSAGES_UPSERT"}


# --------- helpers ---------
def is_group(remote: str | None) -> bool:
    return bool(remote and remote.endswith("@g.us"))

def is_private(remote: str | None) -> bool:
    return bool(remote and remote.endswith("@s.whatsapp.net"))

# Número del bot para evitar bucles (opcional)
BOT_NUMBER = os.getenv("BOT_NUMBER") or ""
BOT_DIGITS = "".join(ch for ch in BOT_NUMBER if ch.isdigit())
BOT_LAST9 = BOT_DIGITS[-9:] if len(BOT_DIGITS) >= 9 else ""

def _get_event(data: Dict[str, Any], req: Request) -> str | None:
    return (
        req.headers.get("x-evolution-event")
        or data.get("event")
        or data.get("type")
        or data.get("trigger")
    )

def _get_msg_id(d: Dict[str, Any]) -> str | None:
    return (
        d.get("id")
        or d.get("message", {}).get("key", {}).get("id")
        or d.get("key", {}).get("id")
    )

def extract_from_and_text(data: dict) -> tuple[str, str]:
    # Si viene messages.upsert
    if isinstance(data.get("messages"), list) and data["messages"]:
        m = data["messages"][0]
        data = {**data, **m, "message": m.get("message") or {}}

    key = data.get("key") or {}
    remote = (
        key.get("remoteJid")
        or data.get("remoteJid")
        or data.get("chatId")
        or ""
    )
    participant = key.get("participant") or ""

    # Texto en variantes
    msg = data.get("message") or {}
    txt = (
        msg.get("conversation")
        or data.get("conversation")
        or msg.get("extendedTextMessage", {}).get("text")
        or data.get("extendedTextMessage", {}).get("text")
        or data.get("text")
        or data.get("body")
        or data.get("messageText")
        or ""
    )

    # Si es grupo, usamos el participant (quien envió dentro del grupo)
    if isinstance(remote, str) and remote.endswith("@g.us"):
        raw = participant or remote
    else:
        raw = remote

    # Normaliza teléfono
    telefono = norm_phone(raw or "")

    # Si no hay texto, etiqueta algunos medios
    if not txt:
        if "audioMessage" in msg:
            txt = "[audio]"
        elif "imageMessage" in msg:
            txt = "[imagen]"
        elif "documentMessage" in msg:
            txt = "[documento]"
        else:
            txt = ""

    return telefono, txt.strip()


async def read_payload_safely(request: Request) -> Dict[str, Any]:
    ct = (request.headers.get("content-type") or "").lower()
    if "application/json" in ct:
        try:
            return await request.json()
        except Exception:
            pass
    body = await request.body()
    if not body:
        return {}
    if "application/x-www-form-urlencoded" in ct or "multipart/form-data" in ct:
        try:
            form = await request.form()
            return dict(form)
        except Exception:
            pass
    try:
        return json.loads(body.decode("utf-8", "ignore"))
    except Exception:
        return {"raw": body.decode("utf-8", "ignore")}


# --------- webhook ---------
@router.get("/evolution")
async def evolution_probe():
    return {"ok": True}

@router.post("/evolution")
async def evolution_webhook(request: Request, db: AsyncSession = Depends(get_db)):
    logger.info("[webhook] evolution hit")
    data = await read_payload_safely(request)
    logger.debug("[webhook] payload: %s", str(data)[:350])

    # 1) Evento permitido
    event = (request.headers.get("x-evolution-event") 
             or data.get("event") 
             or data.get("type") 
             or data.get("trigger") 
             or "").lower()
    if event and event not in {"messages.upsert", "messages_upsert", "message.upsert"}:
        return {"ok": True, "skip": f"event:{event}"}

    # Algunas integraciones de Evolution envuelven el mensaje dentro de 'data'
    payload = data.get("data") or data

    # 2) Ignora salientes
    from_me = (
        payload.get("fromMe")
        or payload.get("key", {},).get("fromMe")
        or payload.get("message", {}).get("key", {}).get("fromMe")
    )
    if from_me:
        return {"ok": True, "skip": "fromMe"}

    # 3) Ignora grupos
    remote = (
        payload.get("key", {}).get("remoteJid")
        or payload.get("remoteJid")
        or payload.get("chatId")
        or ""
    )
    if isinstance(remote, str) and remote.endswith("@g.us"):
        return {"ok": True, "skip": "group"}

    # 4) Extraer remitente + texto
    telefono, txt = extract_from_and_text(payload)
    if not telefono:
        return {"ok": True, "skip": "no-phone"}

    # Evita bucle si te escribes a tu propio número (compara también por últimos 9 dígitos)
    if (BOT_LAST9 and telefono.endswith(BOT_LAST9)):
        return {"ok": True, "skip": "self-number"}

    logger.debug("[webhook] from %s: %s", telefono, txt)

    # 5) Validar que el teléfono exista en tu BD
    q = await db.execute(select(Usuario).where(Usuario.telefono == telefono))
    user = q.scalar_one_or_none()
    if not user:
            logger.info("[webhook] no registrado %s; auto-registro desactivado", telefono)
            # Auto-onboarding desactivado por solicitud.
            # Si deseas reactivarlo, descomenta el bloque siguiente:
            """
            alias = f"Usuario {telefono[-4:]}" if len(telefono) >= 4 else f"Usuario {telefono}"
            user = Usuario(nombre=alias, telefono=telefono)
            db.add(user)
            await db.commit()
            await db.refresh(user)
            try:
                await send_text(telefono, "Te registré automáticamente. Escribe 'reto' para tu reto de hoy. Escribe 'ayuda' para ver comandos.", db=db, usuario_id=user.id)
            except Exception:
                pass
            """
            try:
                await send_text(telefono, "No estás registrado en Capaso. Contacta al administrador para registrarte.", db=db)
            except Exception:
                pass
            return {"ok": True, "skip": "unregistered"}

    if txt:
        db.add(Mensaje(usuario_id=user.id, direction=Direction.in_, text=txt))
        await db.commit()

    # 6) Lógica de comandos
    m = (txt or "").strip().lower()
    # Normaliza para comandos (quita signos/punct y emojis básicos)
    m_clean = re.sub(r"[^a-z0-9áéíóúñ\s]", "", m).strip()

    # Preferencias: intereses
    if m.startswith("intereses:") or m.startswith("interes:"):
        nuevo = txt.split(":", 1)[1].strip() if ":" in txt else ""
        if nuevo:
            user.intereses = nuevo[:200]
            await db.commit()
            try:
                await send_text(telefono, f"Intereses guardados: {user.intereses}.", db=db, usuario_id=user.id)
            except Exception:
                logger.exception("[webhook] fallo al confirmar intereses")
        else:
            try:
                await send_text(telefono, "Escribe así: intereses: lectura, fitness, finanzas.", db=db, usuario_id=user.id)
            except Exception:
                logger.exception("[webhook] fallo al pedir formato intereses")
        return {"ok": True}

    # Preferencias: nivel 1-5
    if m.startswith("nivel"):
        nums = [ch for ch in m if ch.isdigit()]
        n = int(nums[0]) if nums else None
        if n is None:
            tip = "Indica un número del 1 al 5. Ej: nivel 3."
        else:
            n = max(1, min(5, n))
            user.nivel = n
            await db.commit()
            tip = f"Nivel guardado: {n}."
        try:
            await send_text(telefono, tip, db=db, usuario_id=user.id)
        except Exception:
            logger.exception("[webhook] fallo al confirmar nivel")
        return {"ok": True}

    # Estado rápido
    if m in {"estado", "mi estado", "puntos", "racha"}:
        msg = f"Puntos: {user.puntos} | Racha: {user.racha} día(s). Escribe 'reto' para hoy o 'ayuda' para ver comandos."
        try:
            await send_text(telefono, msg, db=db, usuario_id=user.id)
        except Exception:
            logger.exception("[webhook] fallo al enviar estado")
        return {"ok": True}

    # Ayuda / menú
    if m in {"ayuda", "menu"}:
        help_txt = (
            "Comandos: reto | done/listo/hecho | estado | intereses: ... | nivel 1-5."
        )
        try:
            await send_text(telefono, help_txt, db=db, usuario_id=user.id)
        except Exception:
            logger.exception("[webhook] fallo al enviar ayuda")
        return {"ok": True}

    # Ranking simple
    if (
        m == "ranking"
        or m_clean == "ranking"
        or m_clean.startswith("ranking ")
        or m_clean == "top"
        or m_clean.startswith("top ")
    ):
        try:
            res = await db.execute(select(Usuario.nombre, Usuario.puntos).order_by(Usuario.puntos.desc()).limit(5))
            top = res.all()
            if not top:
                text_rank = "Aún no hay ranking. Usa 'estado' para ver tus puntos."
            else:
                lines = [f"{i+1}. {n} - {p} pts" for i, (n, p) in enumerate(top)]
                text_rank = "Top 5:\n" + "\n".join(lines) + "\nUsa 'estado' para ver tus puntos."
            await send_text(telefono, text_rank, db=db, usuario_id=user.id)
        except Exception:
            logger.exception("[webhook] fallo al enviar ranking")
        return {"ok": True}
    if m == "reto":
        logger.info("[webhook] comando 'reto' para %s", telefono)
        reto = await crear_reto_diario(db, user)
        msg_text = (
            f"🔥 *Reto de hoy*\n{reto.texto_reto}\n\n"
            "✔️ Cuando termines, responde *done*.\n"
            "📊 Usa *estado* para ver tus puntos."
        )
        send_img = (os.getenv("SEND_RETO_IMAGE", "false").lower() == "true")
        send_img_only = (os.getenv("SEND_RETO_IMAGE_ONLY", "false").lower() == "true")

        if send_img_only:
            try:
                ext_url = os.getenv("RETO_IMAGE_URL") or os.getenv("WELCOME_IMAGE_URL") or os.getenv("CAPASO_IMAGE_URL")
                if not ext_url:
                    public_base = os.getenv("PUBLIC_BASE_URL")
                    base = public_base.rstrip("/") + "/" if public_base else str(request.base_url)
                    ext_url = f"{base}static/capi.jpg"
                url_l = ext_url.lower()
                mimetype = "image/png" if url_l.endswith(".png") else "image/jpeg"
                await send_media(telefono, mediatype="image", mimetype=mimetype, media=ext_url, caption=msg_text, db=db, usuario_id=user.id)
            except Exception as e:
                logger.exception("[webhook] fallo al enviar reto (media only): %s", e)
        else:
            # Primero texto
            try:
                await send_text(telefono, msg_text, db=db, usuario_id=user.id)
            except Exception as e:
                logger.exception("[webhook] fallo al enviar reto (texto): %s", e)
            # Luego imagen si está habilitada
            if send_img:
                try:
                    ext_url = os.getenv("RETO_IMAGE_URL") or os.getenv("WELCOME_IMAGE_URL") or os.getenv("CAPASO_IMAGE_URL")
                    if not ext_url:
                        public_base = os.getenv("PUBLIC_BASE_URL")
                        base = public_base.rstrip("/") + "/" if public_base else str(request.base_url)
                        ext_url = f"{base}static/capi.jpg"
                    url_l = ext_url.lower()
                    mimetype = "image/png" if url_l.endswith(".png") else "image/jpeg"
                    await send_media(telefono, mediatype="image", mimetype=mimetype, media=ext_url, caption=msg_text, db=db, usuario_id=user.id)
                except Exception as e:
                    logger.exception("[webhook] fallo al enviar reto (media): %s", e)

    elif m in {"done", "listo", "hecho", "completado", "complete", "terminado"}:
        logger.info("[webhook] comando 'done' para %s", telefono)
        r, changed = await marcar_completado(db, user)
        if r and changed:
            try:
                await send_text(telefono, f"✅ ¡Bien! +10 pts. Racha: {user.racha} día(s). Usa 'estado' o 'ranking'.", db=db, usuario_id=user.id)
            except Exception as e:
                logger.exception("[webhook] fallo al enviar confirmación done: %s", e)
        elif r and not changed:
            try:
                await send_text(telefono, f"Ya habías completado el reto de hoy. Puntos: {user.puntos} | Racha: {user.racha} día(s). Usa 'estado' o 'ayuda'.", db=db, usuario_id=user.id)
            except Exception as e:
                logger.exception("[webhook] fallo al enviar aviso ya completado: %s", e)
        else:
            try:
                await send_text(telefono, "Aún no tienes reto hoy. Escribe 'reto' o 'ayuda' para ver comandos.", db=db, usuario_id=user.id)
            except Exception as e:
                logger.exception("[webhook] fallo al enviar aviso sin reto: %s", e)

    else:
        # Respuesta automática breve basada en contexto
        if m:
            reply = await responder_mensaje(db, user, m)
        else:
            reply = "Escribe 'reto' para recibir uno hoy, 'done' al terminar, y 'ayuda' para ver comandos."
        try:
            await send_text(telefono, reply, db=db, usuario_id=user.id)
        except Exception as e:
            logger.exception("[webhook] fallo al enviar auto-respuesta: %s", e)


    return {"ok": True}
