"""Helpers de presentacion compartidos por los paneles HTML.

Viven aca y no en app.py para que los paneles (web/paginas_admin.py y
web/paginas_cadete.py) los puedan importar sin arrastrar el modulo entero.
El codigo es identico al que estaba inline en app.py.
"""

import hashlib
import hmac
import os
import secrets
import time
import json
import re
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import Request

BASE = Path(__file__).parent
_UI_DIR = BASE / "ui"

# El slug del cadete: identifica a quien esta asignada una entrega.
CADETE_SLUG = "alejo"


def _html_direccion_entrega(direccion):
    """Línea visible con la dirección de destino dentro de una tarjeta de entrega."""
    import html
    direccion = (direccion or "").strip()
    if not direccion:
        return ""
    return f'<br><span class="direccion-entrega">Dirección: {html.escape(direccion)}</span>'


def _leer_ui(nombre):
    """Lee un fragmento estatico de HTML/CSS desde web/ui/.

    Vive fuera de web/static/ (que se sirve publico) y fuera del codigo para
    que los modulos no carguen con decenas de KB de CSS inline. Lo que
    devuelve es identico al literal que habia antes.
    """
    return (_UI_DIR / nombre).read_text(encoding="utf-8")


ADMIN_SESION_MAX_SEG = 12 * 3600


def _clientes_admin_activo(request: Request):
    # La versión ata la sesión a la contraseña vigente (rotarla echa a todos)
    # y "desde" le pone vencimiento: la cookie se renueva sola en cada
    # respuesta, así que sin esto una sesión de admin robada no vencería nunca.
    try:
        desde = float(request.session.get("clientes_admin_desde", 0))
    except (TypeError, ValueError):
        return False
    return bool(request.session.get("clientes_admin_ok")) and secrets.compare_digest(
        str(request.session.get("clientes_admin_version", "")),
        admin_session_version(_password_admin()),
    ) and 0 <= time.time() - desde < ADMIN_SESION_MAX_SEG


def _password_admin():
    # Se lee de web.app (y no del entorno) para que valga la misma contraseña
    # que usa el login, incluida la que parchean los tests.
    from web import app as appmod
    return appmod.ADMIN_CLIENTES_PASSWORD or ""


def admin_session_version(password):
    return hmac.new(os.environ.get("SESSION_SECRET", "").encode(),
                    ("admin:" + password).encode(), hashlib.sha256).hexdigest()


def _cadete_activo(request: Request):
    # Se delega en web.app para que valgan los mismos criterios (cuenta propia
    # o contraseña única) y el mismo get_client que parchean los tests.
    from web import app as appmod
    return appmod._cadete_activo(request)


def _puede_operar_entrega(request: Request, fila: dict):
    if _clientes_admin_activo(request):
        return True
    return _cadete_activo(request) and fila.get("asignado_a") == CADETE_SLUG


def _json_para_script(valor):
    # json.dumps no escapa "<", ">" ni "&", así que un dato de usuario (ej. un
    # nombre de cliente) que contenga "</script>" cerraría el bloque e
    # inyectaría HTML/JS arbitrario. Usar esto en vez de json.dumps() para
    # cualquier valor con datos de usuario embebido dentro de un <script>.
    return (
        json.dumps(valor, ensure_ascii=False)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )


def _formatear_entero_ar(valor):
    if valor is None:
        return "—"
    return f"{int(valor):,}".replace(",", ".")


def descuentos_pedido(pedido):
    """Descuentos del pedido como renglones (rótulo, monto positivo).

    El pedido guarda un solo descuento_usd (cantidad + cupón); el de cantidad
    se recalcula con la misma regla de la web (2 a 5 unidades US$5 c/u, 6 o más
    US$7,5 c/u) y lo que sobra es el cupón. Sin detalle guardado no hay renglones.
    """
    detalle = pedido.get("detalle") or []
    descuento = float(pedido.get("descuento_usd") or 0)
    if not detalle or descuento <= 0:
        return []
    unidades = sum(
        int(i.get("cantidad") or 0) for i in detalle
        if i.get("proveedor") != "envío" and i.get("tipo") != "regalo_promocional"
        and float(i.get("usd_unitario") or 0) > 0
    )
    por_cantidad = 0.0
    if pedido.get("modo_precio", "minorista") == "minorista":
        por_cantidad = 7.5 * unidades if unidades >= 6 else 5.0 * unidades if unidades >= 2 else 0.0
    por_cantidad = min(por_cantidad, descuento)
    cupon = round(descuento - por_cantidad, 2)
    filas = []
    if por_cantidad:
        filas.append((f"Descuento por cantidad ({unidades} unidades)", por_cantidad))
    if cupon > 0:
        filas.append(("Descuento por cupón (sellos, referidos o mailing)", cupon))
    return filas


def _query_maps(direccion, lat, lng):
    # Con coordenadas exactas (geolocalización del cliente al pedir, o el
    # punto elegido en el autocomplete) el link va directo a la casa puntual
    # — clave en barrios privados, donde la dirección de texto sola no
    # alcanza. Sin coordenadas, cae al texto de siempre.
    if lat is not None and lng is not None:
        return f"{lat},{lng}"
    return direccion


def _link_whatsapp_cliente(celular):
    digitos = re.sub(r"\D", "", celular or "")
    if not digitos:
        return None
    if not digitos.startswith("54"):
        digitos = "549" + digitos
    return f"https://wa.me/{digitos}"

_DIAS_SEMANA = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


def _formatear_fecha_ar(fecha_iso):
    """Las fechas se guardan en UTC (ver pedidos.py) — acá se muestran en
    hora de Argentina (UTC-3 fijo, sin horario de verano) para que
    coincidan con lo que el cliente realmente vivió al hacer el pedido."""
    if not fecha_iso:
        return "—", "—", "—"
    try:
        momento = datetime.fromisoformat(fecha_iso.replace("Z", "+00:00")) - timedelta(hours=3)
    except ValueError:
        return fecha_iso, "—", "—"
    return momento.strftime("%d/%m/%Y"), _DIAS_SEMANA[momento.weekday()], momento.strftime("%H:%M")


def _ranking_productos_consultados(filas_interacciones):
    conteos = {}
    ultima_fecha = {}
    for fila in filas_interacciones:
        tipo = (fila.get("tipo_evento") or "").strip()
        producto = (fila.get("producto_nombre") or "").strip()
        if tipo not in {"view_item", "select_product", "view_product"} or not producto:
            continue
        conteos[producto] = conteos.get(producto, 0) + 1
        fecha = fila.get("fecha", "") or ""
        if fecha > (ultima_fecha.get(producto) or ""):
            ultima_fecha[producto] = fecha
    ranking = [
        {"producto": producto, "vistas": vistas, "ultima_fecha": ultima_fecha.get(producto, "")}
        for producto, vistas in conteos.items()
    ]
    ranking.sort(key=lambda r: (-r["vistas"], -(0 if not r["ultima_fecha"] else 1), r["producto"].lower()))
    ranking.sort(key=lambda r: r["ultima_fecha"], reverse=True)
    ranking.sort(key=lambda r: r["vistas"], reverse=True)
    return ranking

_ICONO_OJO = (
    '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
    'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<path d="M1 12S5 5 12 5s11 7 11 7-4 7-11 7S1 12 1 12Z"/><circle cx="12" cy="12" r="3"/></svg>'
)

_ICONO_TACHO = (
    '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
    'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<path d="M3 6h18"/><path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>'
    '<path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6"/><path d="M14 11v6"/></svg>'
)


_OPERACIONES_ESTILO = _leer_ui("operations_editorial.css.html")
_ADMIN_CLIENTES_ESTILO = _leer_ui("admin_clientes.css.html") + _OPERACIONES_ESTILO

# Alejo entra siempre desde el celular — a diferencia del panel de admin
# (pensado para escritorio, con overrides mobile en un @media), este es
# mobile-first sin media query: una sola columna y botones grandes siempre.
_CADETE_ESTILO = _leer_ui("cadete.css.html") + _OPERACIONES_ESTILO

_ADMIN_CLIENTES_PWA_HEAD = """
<script src="/fechas.js" defer></script>
<link rel="stylesheet" href="/admin-dialogos.css?v=1">
<script src="/admin-dialogos.js?v=1"></script>
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="manifest" href="/admin-clientes.webmanifest">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<meta name="theme-color" content="#111318">
"""

_CADETE_PWA_HEAD = """
<script src="/fechas.js" defer></script>
<link rel="stylesheet" href="/admin-dialogos.css?v=1">
<script src="/admin-dialogos.js?v=1"></script>
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="manifest" href="/admin-cadete.webmanifest">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<meta name="theme-color" content="#111318">
"""

_ADMIN_CLIENTES_PWA_SCRIPT = """
<script>
if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("/sw.js").catch(() => {});
}
</script>
"""
