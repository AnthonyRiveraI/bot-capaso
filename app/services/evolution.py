# app/services/evolution.py
import httpx, os, logging
from typing import Optional, Union
from uuid import UUID
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.message_model import Mensaje, Direction

BASE = os.getenv("EVOLUTION_BASE_URL")
KEY  = os.getenv("EVOLUTION_API_KEY")
INST = os.getenv("EVOLUTION_INSTANCE")
IMG_ENDPOINT_OVERRIDE = os.getenv("EVOLUTION_IMAGE_ENDPOINT")  # e.g., "message/sendFile/{instance}" or "message/sendImage/{instance}"
MEDIA_ENDPOINT_OVERRIDE = os.getenv("EVOLUTION_MEDIA_ENDPOINT")  # e.g., "message/sendMedia/{instance}"
BOT_NUMBER = os.getenv("BOT_NUMBER") or ""
_BOT_DIGITS = "".join(ch for ch in BOT_NUMBER if ch.isdigit())
_BOT_LAST9 = _BOT_DIGITS[-9:] if len(_BOT_DIGITS) >= 9 else ""
logger = logging.getLogger("uvicorn.error")

async def send_text(
    number: str,
    text: str,
    *,
    db: Optional[AsyncSession] = None,
    usuario_id: Optional[Union[UUID, str]] = None,   # <- acepta UUID o str
) -> dict:
    # Evita auto-enviarte mensajes (posible bucle)
    target_digits = "".join(ch for ch in (number or "") if ch.isdigit())
    if _BOT_LAST9 and target_digits.endswith(_BOT_LAST9):
        return {"ok": True, "skip": "self-number"}

    url = f"{BASE}/message/sendText/{INST}"
    headers = {"apikey": KEY, "Content-Type": "application/json"}
    payload = {"number": number, "text": text}

    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.post(url, headers=headers, json=payload)
        r.raise_for_status()
        data = r.json()

    # Guarda mensaje saliente (normaliza a UUID si viene como str)
    if db and usuario_id and text:
        uid = usuario_id
        if isinstance(uid, str):
            try:
                uid = UUID(uid)
            except Exception:
                pass
        try:
            db.add(Mensaje(usuario_id=uid, direction=Direction.out, text=text))
            await db.commit()
        except Exception:
            try:
                await db.rollback()
            except Exception:
                pass

    return data

async def send_image(
    number: str,
    url: str,
    *,
    caption: str | None = None,
    db: Optional[AsyncSession] = None,
    usuario_id: Optional[Union[UUID, str]] = None,
) -> dict:
    # Evita auto-enviarte mensajes (posible bucle)
    target_digits = "".join(ch for ch in (number or "") if ch.isdigit())
    if _BOT_LAST9 and target_digits.endswith(_BOT_LAST9):
        return {"ok": True, "skip": "self-number"}

    headers = {"apikey": KEY, "Content-Type": "application/json"}
    # Intentos de endpoints compatibles con Evolution (varía por versión)
    candidates = []
    # 0) Override explícito por ENV
    if IMG_ENDPOINT_OVERRIDE:
        path = IMG_ENDPOINT_OVERRIDE.format(instance=INST) if "{instance}" in IMG_ENDPOINT_OVERRIDE else f"{IMG_ENDPOINT_OVERRIDE.rstrip('/')}/{INST}"
        candidates.append((path, {"number": number, "url": url, **({"caption": caption} if caption else {})}))
    # 1) Caminos comunes
    candidates.extend([
        (f"message/sendImage/{INST}", {"number": number, "url": url, **({"caption": caption} if caption else {})}),
        (f"message/sendImageUrl/{INST}", {"number": number, "url": url, **({"caption": caption} if caption else {})}),
        # Genérico desde URL
        (f"message/sendMediaFromUrl/{INST}", {
            "number": number,
            "url": url,
            "mediatype": "image",
            "mimetype": "image/png" if str(url).lower().endswith(".png") else "image/jpeg",
            **({"caption": caption} if caption else {}),
        }),
    ])

    last_error: Exception | None = None
    async with httpx.AsyncClient(timeout=25) as client:
        for path, payload in candidates:
            # path puede venir completo (message/xxx/{INST}) o solo acción (sendImage)
            api = f"{BASE}/{path}" if path.startswith("message/") else f"{BASE}/message/{path}/{INST}"
            try:
                r = await client.post(api, headers=headers, json=payload)
                r.raise_for_status()
                data = r.json()
                break
            except httpx.HTTPStatusError as e:
                last_error = e
                try:
                    logger.error("[evolution] %s fallo %s: %s", path, e.response.status_code, e.response.text)
                except Exception:
                    pass
                continue
            except Exception as e:
                last_error = e
                continue
        else:
            # Ningún intento funcionó
            if last_error:
                raise last_error
            raise RuntimeError("Fallo al enviar imagen por URL: sin detalles")

    # Guarda mensaje saliente (solo caption como texto)
    if db and usuario_id:
        uid = usuario_id
        if isinstance(uid, str):
            try:
                uid = UUID(uid)
            except Exception:
                pass
        try:
            db.add(Mensaje(usuario_id=uid, direction=Direction.out, text=(caption or "[imagen]")))
            await db.commit()
        except Exception:
            try:
                await db.rollback()
            except Exception:
                pass

    return data

async def send_media(
    number: str,
    *,
    mediatype: str,
    mimetype: str,
    media: str,
    caption: str | None = None,
    fileName: str | None = None,
    db: Optional[AsyncSession] = None,
    usuario_id: Optional[Union[UUID, str]] = None,
) -> dict:
    # Evita auto-enviarte mensajes (posible bucle)
    target_digits = "".join(ch for ch in (number or "") if ch.isdigit())
    if _BOT_LAST9 and target_digits.endswith(_BOT_LAST9):
        return {"ok": True, "skip": "self-number"}

    headers = {"apikey": KEY, "Content-Type": "application/json"}
    url_is_http = str(media).lower().startswith(("http://", "https://"))
    # Derivar nombre de archivo si no viene
    if not fileName and url_is_http:
        try:
            fileName = str(media).rsplit("/", 1)[-1] or None
        except Exception:
            fileName = None

    # Intentar varias variantes de payload y endpoint para máxima compatibilidad
    variants: list[tuple[str, dict]] = []
    # 0) Override explícito por ENV
    if MEDIA_ENDPOINT_OVERRIDE:
        custom_path = MEDIA_ENDPOINT_OVERRIDE.format(instance=INST) if "{instance}" in MEDIA_ENDPOINT_OVERRIDE else f"{MEDIA_ENDPOINT_OVERRIDE.rstrip('/')}/{INST}"
        variants.append((custom_path, {"number": number, "mediatype": mediatype, "mimetype": mimetype, "media": media, **({"caption": caption} if caption else {}), **({"fileName": fileName} if fileName else {})}))
    # sendMedia variantes
    variants.append((
        "sendMedia",
        {"number": number, "mediatype": mediatype, "mimetype": mimetype, "media": media, **({"caption": caption} if caption else {}), **({"fileName": fileName} if fileName else {})}
    ))
    variants.append((
        "sendMedia",
        {"number": number, "type": mediatype, "mimetype": mimetype, "media": media, **({"caption": caption} if caption else {}), **({"fileName": fileName} if fileName else {})}
    ))
    variants.append((
        "sendMedia",
        {"number": number, "mediatype": mediatype, "mimetype": mimetype, "url": media, **({"caption": caption} if caption else {}), **({"fileName": fileName} if fileName else {})}
    ))
    variants.append((
        "sendMedia",
        {"number": number, "mediatype": mediatype, "mimetype": mimetype, "path": media, **({"caption": caption} if caption else {}), **({"fileName": fileName} if fileName else {})}
    ))
    variants.append((
        "sendMedia",
        {"number": number, "url": media, **({"caption": caption} if caption else {}), **({"fileName": fileName} if fileName else {})}
    ))
    # Alternativos comunes
    variants.append((
        "sendFile",
        {"number": number, "path": media, **({"caption": caption} if caption else {}), **({"fileName": fileName} if fileName else {})}
    ))
    variants.append((
        "sendUrlFile",
        {"number": number, "url": media, **({"caption": caption} if caption else {}), **({"fileName": fileName} if fileName else {})}
    ))

    last_error: Exception | None = None
    async with httpx.AsyncClient(timeout=25) as client:
        for path, payload in variants:
            api = f"{BASE}/{path}" if path.startswith("message/") else f"{BASE}/message/{path}/{INST}"
            try:
                r = await client.post(api, headers=headers, json=payload)
                r.raise_for_status()
                data = r.json()
                break
            except httpx.HTTPStatusError as e:
                last_error = e
                try:
                    logger.error("[evolution] %s fallo %s: %s", path, e.response.status_code, e.response.text)
                except Exception:
                    pass
                continue
            except Exception as e:
                last_error = e
                continue
        else:
            # Como último recurso, si es imagen y URL, intenta send_image variantes
            if mediatype.lower() == "image" and url_is_http:
                return await send_image(number, str(media), caption=caption, db=db, usuario_id=usuario_id)
            if last_error:
                raise last_error
            raise RuntimeError("Fallo al enviar media: sin detalles")

    # Guarda mensaje saliente (solo caption como texto)
    if db and usuario_id:
        uid = usuario_id
        if isinstance(uid, str):
            try:
                uid = UUID(uid)
            except Exception:
                pass
        try:
            db.add(Mensaje(usuario_id=uid, direction=Direction.out, text=(caption or f"[media:{mediatype}]")))
            await db.commit()
        except Exception:
            try:
                await db.rollback()
            except Exception:
                pass

    return data
