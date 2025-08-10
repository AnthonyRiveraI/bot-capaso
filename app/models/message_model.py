# app/models/message_model.py
import uuid
from enum import Enum as PyEnum
from sqlalchemy import Column, String, ForeignKey, DateTime, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import relationship
from app.models.base import Base

class Direction(PyEnum):
    in_ = "in"
    out = "out"

class Mensaje(Base):
    __tablename__ = "mensajes"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id", ondelete="CASCADE"), nullable=False)
    direction = Column(SAEnum(Direction, name="direction_enum"), nullable=False)
    text = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    usuario = relationship("Usuario", backref="mensajes")

