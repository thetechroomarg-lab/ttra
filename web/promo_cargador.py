"""Cargador con precio promocional al sumar un teléfono al carrito (solo minoristas).

- Todo iPhone: Cargador Apple 20W Original a US$20 (suelto sale US$35).
- Todo Samsung, y los Motorola, Xiaomi y demás Android que digan expresamente que no
  traen cargador (s/cargador, sin cargador, slim): Cargador Samsung 45W Turbo Charge
  a US$25 (suelto sale US$40). Los que traen cargador en la caja no reciben la oferta.

No hay cargadores gratis: el cliente paga el precio promocional si lo suma.

Hasta un cargador promocional por cada teléfono que califica del pedido. No
cuenta para el descuento por cantidad ni para los códigos de descuento.
"""
import re

from web import catalogo

PROMOS = {
    "apple": {"nombre": "Cargador Apple 20W Original (premio promocional)", "usd": 20},
    "samsung": {"nombre": "Cargador Samsung 45W Turbo Charge (premio promocional)", "usd": 25},
}
PROMO_POR_NOMBRE = {promo["nombre"]: clave for clave, promo in PROMOS.items()}

_CAPACIDAD = re.compile(r"(?i)\d+\s*(gb|tb)\b")
_ES_ACCESORIO = re.compile(r"(?i)^\W*(xiaomi\s+)?(cargador|charger)|power\s*bank|\bcharger\b")
_SIN_CARGADOR = re.compile(r"(?i)\bs/\s*cargador|\bsin\s+cargador|\bslim\b")
# Google y Nothing no traen cargador en la caja aunque el nombre no lo diga.
_SIN_CARGADOR_POR_NOMBRE = re.compile(r"(?i)\bpixel\b|\bgoogle\b|\bnothing\b")


def _es_telefono(producto):
    nombre = producto.get("nombre") or ""
    return (
        catalogo.seccion_de(producto) == "Celulares"
        and bool(_CAPACIDAD.search(nombre))
        and not _ES_ACCESORIO.search(nombre)
    )


def promo_para_producto(producto):
    """Clave de PROMOS que se le ofrece a este producto, o None."""
    if not _es_telefono(producto):
        return None
    marca = catalogo.marca_de(producto)
    if marca == "Apple":
        return "apple"
    nombre = producto.get("nombre") or ""
    if marca == "Samsung" or _SIN_CARGADOR.search(nombre) or _SIN_CARGADOR_POR_NOMBRE.search(nombre):
        return "samsung"
    return None


def item_promo(clave, cotizacion):
    """El cargador promocional como ítem de carrito, con los mismos precios que el catálogo."""
    promo = PROMOS[clave]
    pesos = round(promo["usd"] * cotizacion)
    return {
        "nombre": promo["nombre"],
        "usd": promo["usd"],
        "pesos": pesos,
        "transferencia": round(pesos / 0.97),
    }


def con_ofertas(secciones, cotizacion):
    """Copia de las secciones del catálogo con `oferta_cargador` en cada teléfono que califica."""
    resultado = {}
    for seccion, productos in secciones.items():
        lista = []
        for producto in productos:
            clave = promo_para_producto(producto)
            lista.append({**producto, "oferta_cargador": item_promo(clave, cotizacion)} if clave else producto)
        resultado[seccion] = lista
    return resultado
