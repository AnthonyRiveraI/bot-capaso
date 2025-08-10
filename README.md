# Capaso Bot API

Asistente de retos diarios (WhatsApp) construido con FastAPI, SQLAlchemy Async y Evolution API. Este README resume instalación, configuración, rutas y comportamiento del bot para operar y mantenerlo.

## 🚀 Resumen
- Bot de WhatsApp que:
  - Registra usuarios manualmente (auto-registro desactivado por diseño).
  - Genera un reto diario personalizado (voz "Capi").
  - Marca retos como completados y suma puntos/racha.
  - Muestra ranking, estado, ayuda y preferencias de usuario.
- Integraciones:
  - Evolution API para enviar mensajes y medios.
  - OpenAI (opcional) para generar retos y respuestas cortas.
- Persistencia en Postgres (asyncpg), con modelos `Usuario`, `Reto` y `Mensaje`.

## 📦 Requisitos
- Python 3.11+ (probado con 3.13)
- Postgres accesible por `DATABASE_URL` (el engine usa SSL por defecto)
- Evolution API: `EVOLUTION_BASE_URL`, `EVOLUTION_INSTANCE`, `EVOLUTION_API_KEY`
- (Opcional) OpenAI: `OPENAI_API_KEY`

## 🛠️ Instalación y ejecución (Windows CMD)
1) Crear/usar un virtualenv e instalar dependencias:
```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requeriments.txt
```

2) Configurar variables de entorno (crear `.env` en la carpeta `app` o raíz si prefieres):
```env
# Base de datos (usa Postgres con asyncpg)
DATABASE_URL=postgresql://USER:PASSWORD@HOST:PORT/DBNAME
# Opcional: OpenAI para retos y respuestas
OPENAI_API_KEY=sk-...

# Evolution
EVOLUTION_BASE_URL=https://your-evolution-host/api
EVOLUTION_INSTANCE=your-instance-id
EVOLUTION_API_KEY=your-api-key
BOT_NUMBER=51XXXXXXXXX   # Número del bot para evitar bucles

# Medios/estáticos
PUBLIC_BASE_URL=https://tu-dominio-o-ngrok/  # Base pública; p.ej. https://miapp.com/
WELCOME_IMAGE_URL=https://.../capi.png      # Imagen pública de bienvenida (opcional)
RETO_IMAGE_URL=https://.../capi.png         # Imagen pública para reto (opcional)
SEND_RETO_IMAGE=true                         # Enviar imagen junto al reto (true/false)
SEND_RETO_IMAGE_ONLY=false                   # Enviar solo imagen con caption (true/false)

# Overrides para compatibilidad con Evolution (si tu servidor usa rutas distintas)
EVOLUTION_IMAGE_ENDPOINT=message/sendUrlFile/{instance}
EVOLUTION_MEDIA_ENDPOINT=message/sendFile/{instance}

# Ajustes de tono Capi (opcional)
CAPASO_MODEL=gpt-4o-mini
CAPASO_MAX_LEN=180
CAPASO_TEMP_RETO=0.7
CAPASO_TEMP_REPLY=0.6
```

3) Ejecutar el servidor de desarrollo (ejemplo con Uvicorn):
```bat
.venv\Scripts\activate
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```
- Healthcheck: http://localhost:8000/health
- Estáticos: http://localhost:8000/static/capi.jpg

## 🧭 Estructura (resumen)
- `app/main.py`: Bootstrap FastAPI, tablas y rutas. Monta `/static`.
- `app/database/connection.py`: Engine async y sesiones (expire_on_commit=False).
- `app/models/*`: Modelos `Usuario`, `Reto`, `Mensaje`.
- `app/routes/*`: 
  - `webhook_routes.py`: webhook de Evolution; comandos por chat.
  - `user_routes.py`: CRUD de usuarios y bienvenida.
  - `bot_routes.py`: utilidades (ranking, broadcast, envíos puntuales).
  - `reto_routes.py`: crear/completar reto por teléfono.
- `app/services/*`: 
  - `evolution.py`: envío de texto/imagen/media a Evolution (robusto con fallbacks).
  - `reto_service.py`: genera reto/gestiona completado y respuestas cortas.
  - `history.py` y `logs.py`: contexto e inserción de mensajes.
- `app/utils/phone.py`: normalización de teléfono.

## 🔌 Webhook (Evolution)
- Endpoint: `POST /webhook/evolution`
- Acepta varias formas de payload (`data.messages[0]`, `message`, `text`, etc.).
- Ignora: mensajes salientes (`fromMe`) y grupos (`@g.us`).
- Auto-registro: DESACTIVADO. Si escribe un número desconocido, se responde:
  "No estás registrado en Capaso. Contacta al administrador para registrarte." (puedes reactivarlo descomentando el bloque en `webhook_routes.py`).

## 💬 Comandos por chat
- `reto` → genera y envía el reto de hoy (opcionalmente con imagen).
- `done`, `listo`, `hecho`, `completado` → marca como completado el reto de hoy: +10 puntos y suma racha (solo 1 vez por día).
- `estado`, `puntos`, `racha` → muestra puntos y racha.
- `intereses: lectura, fitness` → guarda intereses.
- `nivel 1..5` → establece nivel.
- `ayuda`, `menu` → lista breve de comandos.
- `ranking` / `top` (soporta variaciones como `ranking?`, emojis, etc.) → muestra Top 5.

## 📡 Rutas principales
- Health: `GET /health`
- Usuarios:
  - `POST /usuarios/` (crear) → envía bienvenida (imagen+caption si config disponible).
  - `GET /usuarios/` (listar)
  - `PUT /usuarios/{id}` (actualizar)
  - `DELETE /usuarios/{id}` (borrar con dependencias)
- Bot utilidades:
  - `POST /bot/send?number=&text=` (enviar texto directo)
  - `POST /bot/reto/diario/{telefono}` (forzar reto para un usuario)
  - `POST /bot/reto/completar/{telefono}` (forzar completar)
  - `GET /bot/ranking` (Top 5)
  - `POST /bot/broadcast/reto-diario` (envía reto a todos; seguro ante rollbacks/lazy-load)
- Retos (REST):
  - `POST /retos/diario/{telefono}` → devuelve el texto del reto de hoy
  - `POST /retos/completar/{telefono}` → marca como completado y devuelve puntos/racha

## 🧠 Generación de retos y respuestas
- Usa OpenAI si hay `OPENAI_API_KEY`. Si no, tiene fallbacks con frases cortas.
- Voz de Capi: directa, clara y sin emojis; 1 sola frase concisa (≤180 chars por defecto).
- Personalización por intereses, nivel e historial reciente (mensajes y retos).

## 🖼️ Envío de imágenes/medios (Evolution)
- Envío de texto: `message/sendText/{instance}` (header `apikey`).
- Imágenes/medios: el servicio intenta varias rutas/payloads (su API puede variar). Si tu instancia usa rutas distintas, ajusta:
  - `EVOLUTION_IMAGE_ENDPOINT` (ej.: `message/sendUrlFile/{instance}`)
  - `EVOLUTION_MEDIA_ENDPOINT` (ej.: `message/sendFile/{instance}`)
- Si falla media, se hace fallback (en algunos flujos) a texto simple.

## 🗃️ Modelos (resumen)
- Usuario: `id`, `nombre`, `telefono` (único), `intereses`, `nivel`, `puntos`, `racha`.
- Reto: `usuario_id`, `texto_reto`, `fecha`, `completado`.
- Mensaje: `usuario_id`, `direction` (in/out), `text`, `media_*`, `created_at` (default `now()`).

## 🔎 Buenas prácticas y notas
- Sesiones async con `expire_on_commit=False`; manejar `await db.rollback()` ante cualquier error dentro de bucles (ej. broadcast).
- Para evitar lazy-loads/atributos expirados:
  - En broadcast se capturan `(id, telefono)` y se recarga el usuario por `id` en cada iteración.
- Evita bucles de auto-mensaje comparando últimos 9 dígitos del `BOT_NUMBER`.
- Grupos (`@g.us`) ignorados por diseño.

## 🧪 Pruebas rápidas
- Crear usuario (POST `/usuarios/`) y enviar "reto" por WhatsApp.
- Completar con "done" y verificar puntos/racha con "estado".
- Ver Top con "ranking".
- Probar broadcast con `POST /bot/broadcast/reto-diario`.

## 🧯 Solución de problemas
- No llegan imágenes (400/404 Evolution):
  - Revisa logs: verás qué ruta falló y el cuerpo del servidor.
  - Ajusta `EVOLUTION_IMAGE_ENDPOINT`/`EVOLUTION_MEDIA_ENDPOINT` para tu servidor.
  - Asegura que las URLs de imágenes sean públicas (usa `PUBLIC_BASE_URL` o enlaces externos).
- Postgres local sin SSL: el engine usa `connect_args={"ssl": True}`. Si tu instancia no soporta SSL,
  deberás adaptar `app/database/connection.py` o usar un Postgres gestionado con SSL.
- Mensajes duplicados en bienvenida: la implementación actual prioriza imagen con caption
  y cae a un solo texto si falla (no debe duplicar).
- Ranking no responde: se normaliza el comando (quita signos/emojis). Usa `ranking`, `ranking?`, `top`, etc.

## 📌 Roadmap corto
- Página de administración simple.
- Tests unitarios para servicios y rutas.
- Enriquecer prompts y contexto.

---
Hecho con FastAPI y mucho foco en crear hábitos con micro-acciones. ✨
"# bot-capaso" 
