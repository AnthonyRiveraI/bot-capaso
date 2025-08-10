from __future__ import annotations
import os
from datetime import date, timedelta
from typing import Optional
import random
import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.reto_model import Reto
from app.models.user_model import Usuario
from app.services.history import ultimos_mensajes, ultimos_retos

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
OPENAI_URL = "https://api.openai.com/v1/chat/completions"
MODEL = os.getenv("CAPASO_MODEL") or "gpt-4o-mini"
MAX_LEN = int(os.getenv("CAPASO_MAX_LEN") or 180)
TEMP_RETO = float(os.getenv("CAPASO_TEMP_RETO") or 0.7)
TEMP_REPLY = float(os.getenv("CAPASO_TEMP_REPLY") or 0.6)

SYSTEM_CAPASO = (
    "Eres Capaso IA (Capi), mentor peruano: cercano, directo y energético, hablas de tú. "
    "Objetivo: activar micro-acciones con propósito, sin sermonear. "
    f"Estilo: una sola frase, <= {MAX_LEN} caracteres, sin emojis ni hashtags, con mini chispa creativa y beneficio claro."
)

PROMPT_INSTRUCCIONES = (
    "Genera UN reto para HOY, con voz de Capi, personalizado con:\n"
    "- Intereses del usuario: {intereses}\n"
    "- Nivel (1 principiante–5 experto): {nivel}\n"
    "- Historial breve (últimos mensajes):\n{historial}\n"
    "- Retos recientes (con estado):\n{retos}\n\n"
    "Reglas de estilo y contenido:\n"
    f"1) Acción concreta realizable hoy (<=20 min si nivel 1–2, <=30 min si 3–4, libre si 5), una sola frase, <= {MAX_LEN} caracteres.\n"
    "2) Incluye micro-motivo (beneficio) en la MISMA línea.\n"
    "3) Varía el inicio (evita muletillas), usa verbo de acción y evita sonar genérico.\n"
    "4) No clichés ni frases hechas; cero emojis y cero hashtags.\n"
    "5) No repitas literalmente retos recientes."
)

def _cap(t: str) -> str:
    t = (t or "").strip()
    t = " ".join(t.split())
    return t[:MAX_LEN]

async def responder_mensaje(db: AsyncSession, usuario: Usuario, entrada: str) -> str:
    """Genera una respuesta corta y accionable al mensaje del usuario en el estilo Capi (<180 chars)."""
    intereses = (usuario.intereses or "temas generales").strip()
    nivel = int(usuario.nivel or 1)
    hist, retos = await _contexto(db, usuario)

    # Fallback si no hay API key
    if not OPENAI_API_KEY:
        ideas = [
            f"Para {intereses}, da 1 paso pequeño ligado a '{entrada[:40]}'; claridad primero, avance después.",
            f"Bloquea 10 min y haz 1 acción mínima sobre '{entrada[:40]}'; consistencia vence a la perfección.",
            f"Convierte '{entrada[:40]}' en un micro-objetivo hoy; al cerrar, anota 1 aprendizaje para fijarlo.",
        ]
        return _cap(random.choice(ideas))

    system = SYSTEM_CAPASO
    user_prompt = (
        "Responde en UNA frase (<=180 chars) al siguiente mensaje del usuario, dando una sugerencia concreta y breve.\n"
        f"Mensaje: {entrada}\n"
        f"Intereses: {intereses}\n"
        f"Nivel: {nivel}\n"
        f"Historial reciente:\n{hist}\n"
        f"Retos recientes:\n{retos}\n"
        "Reglas: sin emojis, sin hashtags, directo al punto, tono cálido y orientado a acción."
    )

    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user_prompt},
    ]
    headers = {"Authorization": f"Bearer {OPENAI_API_KEY}", "Content-Type": "application/json"}
    payload = {"model": MODEL, "messages": messages, "temperature": TEMP_REPLY, "max_tokens": 120}

    try:
        async with httpx.AsyncClient(timeout=20) as c:
            r = await c.post(OPENAI_URL, headers=headers, json=payload)
            r.raise_for_status()
            data = r.json()
            txt = (data.get("choices") or [{}])[0].get("message", {}).get("content") or ""
            if not txt.strip():
                raise ValueError("Respuesta de OpenAI vacía")
            return _cap(txt)
    except Exception:
        ideas = [
            f"Toma 12 min y resuelve 1 micro-pendiente de '{entrada[:40]}'; reduce fricción y gana inercia.",
            f"Define el primer paso visible de '{entrada[:40]}'; hazlo ahora y registra cómo te sentiste.",
        ]
        return _cap(random.choice(ideas))

async def _contexto(db: AsyncSession, usuario: Usuario) -> tuple[str, str]:
    # Conversación reciente
    convo = await ultimos_mensajes(db, usuario.id, limit=8)
    hist = "\n".join([f"- {r}: {m}" for r, m in convo]) if convo else "- (sin historial)"

    # Retos recientes
    rws = await ultimos_retos(db, usuario.id, limit=3)
    # rws: List[tuple[texto_reto:str, fecha:date, completado:bool]]
    retos = (
        "\n".join([f"- {f:%Y-%m-%d}: {'COMPLETADO' if c else 'PENDIENTE'} {txt}" for (txt, f, c) in rws])
        if rws else "- (aún sin retos)"
    )
    return hist, retos

async def generar_texto_reto(db: AsyncSession, usuario: Usuario) -> str:
    intereses = (usuario.intereses or "temas generales").strip()
    nivel = int(usuario.nivel or 1)
    hist, retos = await _contexto(db, usuario)

    # Fallback si no hay API key
    if not OPENAI_API_KEY:
        base = f"Durante 10 min, escribe 3 acciones para avanzar en {intereses} y ejecuta 1 hoy; te dará claridad y momentum."
        return _cap(base)

    messages = [
        {"role": "system", "content": SYSTEM_CAPASO},
        {"role": "user", "content": PROMPT_INSTRUCCIONES.format(
            intereses=intereses, nivel=nivel, historial=hist, retos=retos
        )},
    ]
    headers = {"Authorization": f"Bearer {OPENAI_API_KEY}", "Content-Type": "application/json"}
    payload = {"model": MODEL, "messages": messages, "temperature": TEMP_RETO, "max_tokens": 140}

    try:
        async with httpx.AsyncClient(timeout=25) as c:
            r = await c.post(OPENAI_URL, headers=headers, json=payload)
            r.raise_for_status()
            data = r.json()
            txt = (data.get("choices") or [{}])[0].get("message", {}).get("content") or ""
            if not txt.strip():
                raise ValueError("Respuesta de OpenAI vacía")
            return _cap(txt)
    except Exception:
        # Fallback robusto con voz de Capi
        ideas = [
            f"Abre {intereses} hoy con 12 min de foco en 1 tarea mínima y anota por qué te acerca a lo que quieres.",
            f"Elige 1 tema de {intereses}, consume 1 recurso corto y extrae 1 idea aplicable hoy; ganarás claridad.",
            f"Haz 1 micro-acción en {intereses} (<=15 min) y comparte 1 aprendizaje contigo mismo; te dará momentum.",
        ]
        return _cap(random.choice(ideas))

async def crear_reto_diario(db: AsyncSession, usuario: Usuario) -> Reto:
    hoy = date.today()

    # 0) Reset de racha si ayer no se completó
    ayer = hoy - timedelta(days=1)
    r_ayer = await db.execute(select(Reto).where(Reto.usuario_id == usuario.id, Reto.fecha == ayer))
    reto_ayer = r_ayer.scalar_one_or_none()
    if reto_ayer and not reto_ayer.completado:
        usuario.racha = 0
        await db.commit()

    # 1) Si ya hay reto hoy, devolver ese
    s = await db.execute(select(Reto).where(Reto.usuario_id == usuario.id, Reto.fecha == hoy))
    existente = s.scalar_one_or_none()
    if existente:
        return existente

    # 2) Generar y guardar
    texto = await generar_texto_reto(db, usuario)
    reto = Reto(usuario_id=usuario.id, texto_reto=texto, fecha=hoy, completado=False)
    db.add(reto)
    await db.commit()
    await db.refresh(reto)
    return reto

async def marcar_completado(db: AsyncSession, usuario: Usuario) -> tuple[Optional[Reto], bool]:
    hoy = date.today()
    q = await db.execute(select(Reto).where(Reto.usuario_id == usuario.id, Reto.fecha == hoy))
    reto = q.scalar_one_or_none()
    if not reto:
        return None, False

    if not reto.completado:
        reto.completado = True
        usuario.puntos = int((usuario.puntos or 0) + 10)
        usuario.racha = int((usuario.racha or 0) + 1)
        await db.commit()
        await db.refresh(reto)
        return reto, True
    # Ya estaba completado
    return reto, False
