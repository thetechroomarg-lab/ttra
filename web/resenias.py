"""Reseñas reales de Google Maps para el carrusel del home.

Se piden a Places API (New) con GOOGLE_PLACES_API_KEY, como mucho una vez cada
6 horas. Google entrega solo unas pocas reseñas por consulta, así que las que
llegan se acumulan en un archivo (`resenias-google.json`, junto a productos.json):
con el tiempo el carrusel tiene más para rotar y siempre arranca por las más nuevas.
Sin API key (o si Google falla) se sirve lo ya acumulado; nunca se inventa nada.
"""
import json
import logging
import os
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

logger = logging.getLogger(__name__)

URL_FICHA = "https://maps.app.goo.gl/crMrcybmq8RqQNBq9"
_NOMBRE = "The Tech Room Arg."
_CENTRO = {"latitude": -31.4274673, "longitude": -64.1744067}
_API = "https://places.googleapis.com/v1"
REFRESCO = timedelta(hours=6)
REINTENTO = timedelta(hours=1)
MAX_GUARDADAS = 40
MIN_ESTRELLAS = 4
_lock = threading.Lock()


def _leer(path):
    try:
        datos = json.loads(Path(path).read_text(encoding="utf-8"))
        return datos if isinstance(datos, dict) else {}
    except (OSError, ValueError):
        return {}


def _guardar(path, datos):
    destino = Path(path)
    tmp = destino.with_suffix(".tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
    tmp.replace(destino)


def _buscar_place_id(api_key):
    r = httpx.post(
        f"{_API}/places:searchText",
        headers={"X-Goog-Api-Key": api_key, "X-Goog-FieldMask": "places.id,places.displayName"},
        json={"textQuery": _NOMBRE, "languageCode": "es",
              "locationBias": {"circle": {"center": _CENTRO, "radius": 500.0}}},
        timeout=8,
    )
    r.raise_for_status()
    lugares = r.json().get("places") or []
    for lugar in lugares:
        if "tech room" in str((lugar.get("displayName") or {}).get("text", "")).lower():
            return lugar["id"]
    raise ValueError("No se encontró la ficha de The Tech Room Arg en Google")


def _normalizar(crudas):
    salida = []
    for r in crudas:
        texto = ((r.get("originalText") or r.get("text") or {}).get("text") or "").strip()
        autor = ((r.get("authorAttribution") or {}).get("displayName") or "").strip()
        estrellas = int(r.get("rating") or 0)
        if not (texto and autor and estrellas):
            continue
        salida.append({
            "id": r.get("name") or f"{autor}|{r.get('publishTime')}",
            "autor": autor, "estrellas": estrellas, "texto": texto,
            "publicada": r.get("publishTime") or "",
            "cuando": r.get("relativePublishTimeDescription") or "",
        })
    return salida


def actualizar(path, api_key, ahora=None):
    """Pide las reseñas a Google y las suma a las ya guardadas. Devuelve los datos."""
    ahora = ahora or datetime.now(timezone.utc)
    datos = _leer(path)
    datos["intento"] = ahora.isoformat()
    try:
        place_id = os.environ.get("GOOGLE_PLACE_ID") or datos.get("place_id") or _buscar_place_id(api_key)
        datos["place_id"] = place_id
        r = httpx.get(
            f"{_API}/places/{place_id}",
            headers={"X-Goog-Api-Key": api_key, "X-Goog-FieldMask": "reviews,rating,userRatingCount"},
            params={"languageCode": "es"}, timeout=8,
        )
        r.raise_for_status()
        cuerpo = r.json()
        por_id = {x["id"]: x for x in datos.get("resenias", [])}
        for nueva in _normalizar(cuerpo.get("reviews") or []):
            por_id[nueva["id"]] = nueva
        mas_nuevas = sorted(por_id.values(), key=lambda x: x["publicada"], reverse=True)[:MAX_GUARDADAS]
        datos.update(resenias=mas_nuevas, puntaje=cuerpo.get("rating"),
                     total=cuerpo.get("userRatingCount"), actualizado=ahora.isoformat())
    except Exception:
        logger.exception("No se pudieron traer las reseñas de Google")
    _guardar(path, datos)
    return datos


def _vencido(datos, ahora):
    def _fecha(clave):
        try:
            return datetime.fromisoformat(datos[clave])
        except (KeyError, TypeError, ValueError):
            return None
    ok, intento = _fecha("actualizado"), _fecha("intento")
    if ok and ahora - ok < REFRESCO:
        return False
    return not (intento and ahora - intento < REINTENTO)


def publicas(path, api_key=None, ahora=None):
    """Lo que ve el home: reseñas de 4 y 5 estrellas con texto, las más nuevas primero."""
    ahora = ahora or datetime.now(timezone.utc)
    with _lock:
        datos = _leer(path)
        if api_key and _vencido(datos, ahora):
            datos = actualizar(path, api_key, ahora)
    lista = [
        {k: x[k] for k in ("autor", "estrellas", "texto", "cuando")}
        for x in datos.get("resenias", []) if x.get("estrellas", 0) >= MIN_ESTRELLAS and x.get("texto")
    ]
    return {"resenias": lista, "puntaje": datos.get("puntaje"), "total": datos.get("total"), "url": URL_FICHA}
