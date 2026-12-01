"""Tokens firmados de los enlaces de confirmación de la bolsa de trabajo."""
import os

from itsdangerous import BadData, URLSafeTimedSerializer

ACCIONES = ("seguir", "borrar")


def _serializador(accion: str) -> URLSafeTimedSerializer:
    if accion not in ACCIONES:
        raise ValueError("accion_invalida")
    secreto = os.environ.get("SESSION_SECRET")
    if not secreto:
        raise RuntimeError("SESSION_SECRET no configurado")
    return URLSafeTimedSerializer(secreto, salt=f"trabajo-{accion}")


def crear_token(tarjeta_id: str, accion: str) -> str:
    return _serializador(accion).dumps(str(tarjeta_id))


def leer_token(token: str, accion: str, max_age_seg: int = 60 * 86400) -> str:
    try:
        return _serializador(accion).loads(token, max_age=max_age_seg)
    except BadData as e:
        raise ValueError("token_invalido") from e
