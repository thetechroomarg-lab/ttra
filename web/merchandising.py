"""Merchandising propio de The Tech Room Arg (remera, pad, llaveros, abanico).

Vive APARTE del catálogo de proveedores: sus datos están en web/merchandising.json y sus fotos en
web/static/merch-images/, así que regenerar productos.json / costos.json / el manifest (las
actualizaciones de catálogo) no los toca. La app los suma al catálogo recién al servirlo.

Reglas de negocio (por pedido de Vladimir):
- No participan de promociones (códigos de descuento, premio de fidelidad, cargadores promocionales)
  ni del descuento por cantidad. Marcados con "merch": True; el carrito y el servidor los dejan afuera.
- La remera se vende de S a XXL y comparte el stock real con la remera de regalo (web/remeras.py):
  se descuenta al enviar el recibo.
"""
import json
import math
from pathlib import Path

from . import remeras

RUTA = Path(__file__).with_name("merchandising.json")
CATEGORIA = "Merchandising"
PROVEEDOR = "merch"
NOMBRE_REMERA = remeras.NOMBRE_VENTA


def _definiciones():
    try:
        datos = json.loads(RUTA.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    return [p for p in datos.get("productos", []) if p.get("nombre") and p.get("usd") is not None]


def nombres():
    return {p["nombre"] for p in _definiciones()}


def es_merch(nombre):
    return nombre in nombres()


def productos(cotizacion, disponibles=None):
    """Productos de merchandising con la forma de una fila del catálogo.

    `disponibles`: stock por talle de la remera ({"L": 74, ...}); los talles sin stock siguen visibles
    (se pueden ver todos, de S a XXL) pero marcados en `sin_stock` para que no se puedan elegir."""
    resultado = []
    for p in _definiciones():
        usd = p["usd"]
        pesos = round(usd * cotizacion) if cotizacion else None
        fila = {
            "nombre": p["nombre"], "categoria": CATEGORIA, "usd": usd, "pesos": pesos,
            "transferencia": round(pesos / 0.97) if pesos else None,
            "link_imagen": "", "merch": True, "descripcion": p.get("descripcion", ""),
        }
        if p.get("talles"):
            fila["colores"] = list(p["talles"])
            fila["variante"] = p.get("variante") or "Talle"
            if disponibles is not None:
                fila["sin_stock"] = [t for t in p["talles"] if not disponibles.get(t)]
        elif p.get("colores"):
            fila["colores"] = list(p["colores"])
        resultado.append(fila)
    return resultado


def stock_de(client):
    """Stock disponible por talle (stock real menos lo ya pedido y sin recibo)."""
    return remeras.disponibles(client)


def lineas_de_remera(detalle):
    """[(talle, cantidad)] de las remeras vendidas en un detalle de pedido."""
    return [(i.get("color"), int(i.get("cantidad") or 0)) for i in detalle or []
            if (i or {}).get("nombre") == NOMBRE_REMERA]
