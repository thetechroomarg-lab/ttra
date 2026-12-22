"""Lo que leen los buscadores con IA: /llms.txt y datos de producto (schema.org).

Solo datos que ya son públicos en la web: precios minoristas, nunca proveedor ni costo.
"""
from urllib.parse import quote

from web import catalogo, garantias

BASE_URL = "https://www.thetechroomarg.com"


def _numero(valor):
    return f"{round(valor):,}".replace(",", ".")


def url_producto(nombre):
    return f"{BASE_URL}/?producto={quote(nombre, safe='')}"


def con_precio(productos):
    return [p for p in productos if isinstance(p.get("usd"), (int, float))]


def precios(producto):
    partes = [f"US${_numero(producto['usd'])}"]
    if producto.get("pesos"):
        partes.append(f"${_numero(producto['pesos'])} en efectivo")
    if producto.get("transferencia"):
        partes.append(f"${_numero(producto['transferencia'])} por transferencia")
    return " · ".join(partes)


def item_list(categoria, productos):
    elementos = []
    for posicion, producto in enumerate(con_precio(productos), start=1):
        url = url_producto(producto["nombre"])
        item = {"@type": "Product", "name": producto["nombre"], "url": url, "category": categoria,
                "offers": {"@type": "Offer", "price": producto["usd"], "priceCurrency": "USD", "url": url,
                           "seller": {"@type": "Organization", "name": "The Tech Room Arg"}}}
        if producto.get("colores"):
            item["color"] = ", ".join(producto["colores"])
        elementos.append({"@type": "ListItem", "position": posicion, "item": item})
    return {"@context": "https://schema.org", "@type": "ItemList",
            "name": f"{categoria} en Córdoba", "itemListElement": elementos}


def llms_txt(productos, cotizacion):
    lineas = [
        "# The Tech Room Arg",
        "",
        "> Celulares, iPhones, notebooks y accesorios en Córdoba, Argentina. Precios en dólares, "
        "pesos y transferencia. Entrega en el día.",
        "",
        f"- Sitio: {BASE_URL}/",
        "- WhatsApp: https://wa.me/543512145217",
        f"- Conector MCP de solo consulta para asistentes de IA: {BASE_URL}/mcp",
        "- Instagram: https://instagram.com/thetechroomarg",
        "- TikTok: https://tiktok.com/@thetechroomarg",
        f"- Cotización del dólar usada en la web: ${_numero(cotizacion)}",
        "- Precios minoristas, sujetos a cambios. La disponibilidad se confirma por WhatsApp.",
        "",
        "## Páginas",
        "",
        f"- [Catálogo]({BASE_URL}/catalogo)",
        f"- [Plan Canje]({BASE_URL}/plan-canje): entregás tu usado como parte de pago",
        f"- [Avisos de stock]({BASE_URL}/avisos-stock): pedir aviso de un producto sin stock",
        "",
        "## Garantías",
        "",
    ]
    textos = garantias.cargar()
    lineas += [f"- {textos[c]['titulo']}: {textos[c]['desde']}" for c in garantias.ORDEN if c in textos]
    vistos = set()
    for categoria, items in catalogo.secciones_catalogo(productos).items():
        nuevos = [p for p in con_precio(items) if p["nombre"] not in vistos]
        if not nuevos:
            continue
        vistos.update(p["nombre"] for p in nuevos)
        lineas += ["", f"## {categoria}", ""]
        for p in nuevos:
            colores = f" · colores: {', '.join(p['colores'])}" if p.get("colores") else ""
            lineas.append(f"- [{p['nombre']}]({url_producto(p['nombre'])}): {precios(p)}{colores}")
    return "\n".join(lineas) + "\n"
