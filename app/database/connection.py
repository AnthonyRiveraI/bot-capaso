"""Configuración de SQLAlchemy async (engine y sesiones)."""
from collections.abc import AsyncGenerator
from urllib.parse import urlparse, urlunparse
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from app.config import DATABASE_URL 

raw = DATABASE_URL

if raw is None:
    raise RuntimeError("DATABASE_URL no está definido en .env")


p = urlparse(raw.replace("postgres://", "postgresql://", 1))
p = p._replace(scheme="postgresql+asyncpg", query="")
DATABASE_URL = urlunparse(p)

engine = create_async_engine(
    DATABASE_URL,
    echo=False,
    connect_args={"ssl": True},
    pool_pre_ping=True,
    pool_recycle=1800,
)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)

async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Provee una sesión async por petición."""
    async with SessionLocal() as session:
        yield session
