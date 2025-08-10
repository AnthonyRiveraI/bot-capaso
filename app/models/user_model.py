from sqlalchemy.orm import declarative_base, Mapped, mapped_column
from sqlalchemy import String, Integer, Text
from sqlalchemy.dialects.postgresql import UUID
import uuid
from app.models.base import Base


class Usuario(Base):
    __tablename__ = "usuarios"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    nombre: Mapped[str] = mapped_column(String, nullable=False)
    telefono: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    intereses: Mapped[str | None] = mapped_column(Text, nullable=True)
    nivel: Mapped[int] = mapped_column(Integer, default=1)
    puntos: Mapped[int] = mapped_column(Integer, default=0)
    racha: Mapped[int] = mapped_column(Integer, default=0)
