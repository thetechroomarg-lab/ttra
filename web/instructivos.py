"""Instructivos PDF que van adjuntos al mail de pedido confirmado.

Según lo que compró el cliente se elige qué instructivos le corresponden:
iPhone, Android, notebook, MacBook o electro, y siempre el de buen uso en general. Los PDF están ya armados en web/instructivos/
(se generan con scripts/generar_instructivos.py), acá solo se eligen y se leen.
"""
import json
import logging
import re
from pathlib import Path

from . import catalogo

logger = logging.getLogger(__name__)

CARPETA = Path(__file__).resolve().parent / "instructivos"
PRODUCTOS_PATH = Path(__file__).resolve().parent / "productos.json"

# slug -> (archivo adjunto, nombre en el mail, de qué trata)
INSTRUCTIVOS = {
    "iphone": ("TTRA-Instructivo-Pasar-a-tu-iPhone-nuevo.pdf", "Pasar a tu iPhone nuevo",
               "De iPhone a iPhone y de Android a iPhone, más consejos de batería."),
    "android": ("TTRA-Instructivo-Pasar-a-tu-Android-nuevo.pdf", "Pasar a tu Android nuevo",
                "De Android a Android y de iPhone a Android, más consejos de batería."),
    "notebook": ("TTRA-Instructivo-Tu-notebook-nueva.pdf", "Tu notebook nueva",
                 "Batería, de notebook a notebook y de MacBook a Windows."),
    "macbook": ("TTRA-Instructivo-Tu-MacBook-nueva.pdf", "Tu MacBook nueva",
                "De Mac a Mac, de Windows a Mac y cuidado de la batería."),
    "electro": ("TTRA-Instructivo-Consejos-de-uso-electro.pdf", "Consejos de uso de tu electro",
                "Reglas básicas y consejos según el tipo de equipo."),
    "general": ("TTRA-Instructivo-Cuida-lo-que-compraste.pdf", "Cuidá lo que compraste",
                "Buen uso, líquidos, sobrecargas eléctricas, calor, golpes y limpieza."),
}
_ORDEN = ("iphone", "android", "notebook", "macbook", "electro", "general")

# El catálogo manda el cargador de MacBook a Notebooks; acá no es un equipo.
_CARGADOR = re.compile(r"(?i)^\s*cargador\b")
_IPHONE = re.compile(r"(?i)\biphone\b")
_MACBOOK = re.compile(r"(?i)mac\s*book")
_MAC_MINI = re.compile(r"(?i)mac\s*mini")
_NOTEBOOK = re.compile(r"(?i)\bnotebook\b|\blaptop\b|\bthinkpad\b|\bideapad\b|\bchromebook\b")

_cache = {"mtime": None, "por_nombre": {}}


def _norm(texto):
    return re.sub(r"\s+", " ", str(texto or "")).strip().lower()


def _catalogo():
    """Productos por nombre normalizado. Se relee solo si productos.json cambió."""
    try:
        mtime = PRODUCTOS_PATH.stat().st_mtime
        if _cache["mtime"] != mtime:
            productos = json.loads(PRODUCTOS_PATH.read_text(encoding="utf-8"))
            _cache.update(mtime=mtime, por_nombre={_norm(p.get("nombre")): p for p in productos})
    except (OSError, ValueError):
        logger.exception("No se pudo leer productos.json para elegir los instructivos")
    return _cache["por_nombre"]


def _producto(nombre):
    por_nombre = _catalogo()
    clave = _norm(nombre)
    if clave in por_nombre:
        return por_nombre[clave]
    # El pedido puede traer el color o un sufijo pegado al nombre del catálogo.
    candidatos = [n for n in por_nombre if n and clave.startswith(n)]
    return por_nombre[max(candidatos, key=len)] if candidatos else None


def _slugs_de_item(nombre):
    """Instructivo específico de un ítem (el general va con todo pedido, ver para_detalle)."""
    if not nombre or _CARGADOR.search(nombre):
        return set()
    producto = _producto(nombre)
    if not producto:
        # Fuera del catálogo (carga manual): solo lo que se reconoce sin dudas.
        if _IPHONE.search(nombre):
            return {"iphone"}
        if _MACBOOK.search(nombre) or _MAC_MINI.search(nombre):
            return {"macbook"}
        if _NOTEBOOK.search(nombre):
            return {"notebook"}
        return set()
    seccion, categoria = catalogo.seccion_de(producto), producto.get("categoria") or ""
    if seccion == "Celulares":
        return {"iphone"} if categoria.startswith("Apple") or _IPHONE.search(nombre) else {"android"}
    if seccion == "Electro":
        return {"electro"}
    if seccion == "Notebooks y Macbooks":
        return {"macbook"} if categoria == "Mac" or _MACBOOK.search(nombre) else {"notebook"}
    return set()


def para_detalle(detalle):
    """Slugs de los instructivos que corresponden a lo comprado, sin repetir y en orden fijo.
    "Cuidá lo que compraste" (buen uso, líquidos, electricidad) va con todo pedido, sea lo que sea.
    Solo los que tienen su PDF en disco: lo que el mail promete es lo que se adjunta."""
    nombres = [item.get("nombre") for item in detalle or [] if item.get("nombre")]
    slugs = {"general"} if nombres else set()
    for nombre in nombres:
        slugs |= _slugs_de_item(nombre)
    return [s for s in _ORDEN if s in slugs and (CARPETA / f"{s}.pdf").is_file()]


def adjuntos(slugs):
    """Adjuntos listos para enviar_email."""
    resultado = []
    for slug in slugs:
        try:
            resultado.append({"filename": INSTRUCTIVOS[slug][0], "content": (CARPETA / f"{slug}.pdf").read_bytes()})
        except OSError:
            logger.exception("No se pudo leer el instructivo %s", slug)
    return resultado
