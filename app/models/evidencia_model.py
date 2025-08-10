from sqlalchemy import Column, String, Text, ForeignKey, DateTime
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func
import uuid
from app.models.base import Base

class Evidencia(Base):
    __tablename__ = "evidencias"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    reto_id = Column(UUID(as_uuid=True), ForeignKey("retos.id", ondelete="CASCADE"), index=True, nullable=False)
    tipo = Column(String, nullable=False)     # "image" | "audio" | "texto"
    url = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
