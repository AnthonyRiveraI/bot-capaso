# app/schemas/user_schema.py
from pydantic import BaseModel
from pydantic import ConfigDict
from uuid import UUID
from typing import Optional

class UserCreate(BaseModel):
    nombre: str
    telefono: str
    intereses: Optional[str] = None
    nivel: Optional[int] = 1

class UserUpdate(BaseModel):
    nombre: Optional[str] = None
    telefono: Optional[str] = None
    intereses: Optional[str] = None
    nivel: Optional[int] = None

class UserResponse(BaseModel):
    id: UUID
    nombre: str
    telefono: str
    intereses: Optional[str] = None
    nivel: int
    puntos: int
    racha: int

    # Pydantic v2: reemplaza orm_mode
    model_config = ConfigDict(from_attributes=True)
