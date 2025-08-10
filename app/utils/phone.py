"""Utilidades para normalización de teléfonos."""
def norm_phone(phone: str | None) -> str:
    """Normaliza teléfonos a solo dígitos; si es móvil de Perú (9 dígitos inicia en 9), antepone 51."""
    if not phone:
        return ""
    p = "".join(ch for ch in phone if ch.isdigit())
    if len(p) == 9 and p.startswith("9"):
        p = "51" + p
    return p
