"""MCP público de la tienda (/mcp), de solo lectura.

Un asistente de IA puede buscar productos y leer garantías. Este módulo no importa
Supabase, pedidos, cuentas ni nada que escriba: recibe el catálogo ya cargado y
solo lo lee. No sumar acá herramientas que modifiquen algo.

Protocolo MCP sobre HTTP, sin sesión: un POST con JSON-RPC, una respuesta JSON.
"""
import json
import unicodedata

from web import aeo, catalogo, garantias

VERSIONES = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
MAX_RESULTADOS = 20
_MAX_TEXTO = 120

INSTRUCCIONES = (
    "Catálogo de The Tech Room Arg (celulares, notebooks y accesorios en Córdoba, Argentina). "
    "Solo consulta: desde acá no se compra, no se reserva ni se modifica nada. Precios minoristas "
    "sujetos a cambios; la disponibilidad se confirma por WhatsApp: https://wa.me/543512145217"
)

_SOLO_LECTURA = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True,
                 "openWorldHint": False}

HERRAMIENTAS = [
    {
        "name": "buscar_productos",
        "title": "Buscar productos",
        "description": "Busca en el catálogo por nombre, categoría y precio máximo. Devuelve precios, "
                       "colores y link de cada producto, del más barato al más caro.",
        "inputSchema": {"type": "object", "additionalProperties": False, "properties": {
            "texto": {"type": "string", "description": "Palabras del nombre, ej. 'samsung 256gb'."},
            "categoria": {"type": "string", "enum": list(catalogo.SECCIONES)},
            "precio_max_usd": {"type": "number", "description": "Precio máximo en dólares."},
            "limite": {"type": "integer", "minimum": 1, "maximum": MAX_RESULTADOS},
        }},
        "annotations": _SOLO_LECTURA,
    },
    {
        "name": "ver_garantias",
        "title": "Ver garantías",
        "description": "Condiciones de garantía por marca o tipo de producto.",
        "inputSchema": {"type": "object", "additionalProperties": False, "properties": {}},
        "annotations": _SOLO_LECTURA,
    },
]


def _plano(texto):
    normal = unicodedata.normalize("NFKD", str(texto)).lower()
    return "".join(c for c in normal if not unicodedata.combining(c))


def _es_usado(producto):
    texto = _plano(f"{producto.get('nombre')} {producto.get('categoria')}")
    return "usad" in texto or "cpo" in texto.split()


def buscar_productos(argumentos, productos, cotizacion):
    texto = _plano(argumentos.get("texto") or "")[:_MAX_TEXTO]
    categoria = argumentos.get("categoria")
    if categoria:
        productos = catalogo.secciones_catalogo(productos).get(categoria, [])
    maximo = argumentos.get("precio_max_usd")
    limite = argumentos.get("limite")
    limite = max(1, min(limite, MAX_RESULTADOS)) if isinstance(limite, int) else 10
    palabras = texto.split()
    # Los usados solo aparecen si se piden.
    pide_usados = "usad" in texto or "cpo" in palabras
    vistos = {}
    for producto in aeo.con_precio(productos):
        nombre = _plano(producto.get("nombre") or "")
        if _es_usado(producto) and not pide_usados:
            continue
        if not all(p in nombre or (p.startswith("usad") and _es_usado(producto)) for p in palabras):
            continue
        if isinstance(maximo, (int, float)) and producto["usd"] > maximo:
            continue
        vistos.setdefault(producto["nombre"], producto)
    hallados = sorted(vistos.values(), key=lambda p: (p["usd"], p["nombre"]))
    return {
        "total": len(hallados),
        "cotizacion_dolar": cotizacion,
        "productos": [{
            "nombre": p["nombre"], "usd": p["usd"], "pesos_efectivo": p.get("pesos"),
            "pesos_transferencia": p.get("transferencia"), "colores": p.get("colores") or [],
            "url": aeo.url_producto(p["nombre"]),
        } for p in hallados[:limite]],
    }


def ver_garantias():
    textos = garantias.cargar()
    return {"garantias": [
        {"tipo": textos[c]["titulo"], "desde": textos[c]["desde"], "alcance": textos[c].get("alcance")}
        for c in garantias.ORDEN if c in textos
    ]}


def _error(identificador, codigo, mensaje):
    return {"jsonrpc": "2.0", "id": identificador, "error": {"code": codigo, "message": mensaje}}


def responder(mensaje, cargar_productos, cargar_cotizacion):
    """Respuesta JSON-RPC, o None si era una notificación."""
    if not isinstance(mensaje, dict) or not isinstance(mensaje.get("method"), str):
        return _error(None, -32600, "Invalid Request")
    if "id" not in mensaje:
        return None
    identificador, metodo = mensaje["id"], mensaje["method"]
    parametros = mensaje.get("params") if isinstance(mensaje.get("params"), dict) else {}

    if metodo == "initialize":
        pedida = parametros.get("protocolVersion")
        resultado = {
            "protocolVersion": pedida if pedida in VERSIONES else VERSIONES[0],
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "the-tech-room-arg", "title": "The Tech Room Arg", "version": "1.0.0"},
            "instructions": INSTRUCCIONES,
        }
    elif metodo == "ping":
        resultado = {}
    elif metodo == "tools/list":
        resultado = {"tools": HERRAMIENTAS}
    elif metodo == "tools/call":
        nombre = parametros.get("name")
        argumentos = parametros.get("arguments")
        argumentos = argumentos if isinstance(argumentos, dict) else {}
        if nombre == "buscar_productos":
            datos = buscar_productos(argumentos, cargar_productos(), cargar_cotizacion())
        elif nombre == "ver_garantias":
            datos = ver_garantias()
        else:
            return _error(identificador, -32602, "Herramienta desconocida")
        resultado = {"content": [{"type": "text", "text": json.dumps(datos, ensure_ascii=False)}],
                     "structuredContent": datos, "isError": False}
    else:
        return _error(identificador, -32601, "Method not found")
    return {"jsonrpc": "2.0", "id": identificador, "result": resultado}
