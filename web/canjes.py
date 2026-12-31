"""Plan Canje: solicitudes de iPhone usado como parte de pago.

El cliente (con cuenta) sube las fotos y elige modelo y capacidad de la tabla
(canje_tabla.json). Vlad ve la solicitud en /admin/canjes y la aprueba o la
rechaza. Al aprobar se emite un código de descuento de una sola vez por el
valor de la tabla: queda reservado/consumido como cualquier otro código (ver
cupones.py) y no vuelve a existir después de usarse.
"""
import html
import json
import logging
import math
import re
import secrets
import string
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .mail_pedido import (
    URL_SITIO, _BLANCO, _BORDE, _CORAL, _CREMA, _MONO, _ROJO_CREMA, _SANS, _TENUE, _TEXTO,
    _TINTA, _TINTA_TENUE, _bloque, _boton, _documento, _etiqueta, _logo, _pie, _sticker, _tabla,
)

logger = logging.getLogger(__name__)
TABLA_PATH = Path(__file__).parent / "canje_tabla.json"
BUCKET = "recibos-series"
# Las ocho fotos que pide la página, en el orden en que se muestran.
ROTULOS_FOTOS = (
    "Frente", "Reverso", "Lado izquierdo", "Lado derecho",
    "Borde superior", "Borde inferior", "Captura de batería", "Captura de piezas y servicio",
)


# Un iPhone sin caja o sin cable se toma US$ 15 menos por cada faltante.
DESCUENTO_SIN_CAJA_USD = 15
DESCUENTO_SIN_CABLE_USD = 15
# Con menos de 85% de batería se toma US$ 50 menos: va a cambio de batería obligatorio.
# El campo `bateria_80_85` conserva su nombre porque así se llama la columna.
DESCUENTO_BATERIA_BAJA_USD = 50


# No se toman mini, Plus, plegables ni la línea "e": se filtran aunque vuelvan a aparecer en la tabla.
MODELO_EXCLUIDO = re.compile(r"\b(mini|plus|fold|flip|duo|ultra|plegable|\d+e)\b", re.IGNORECASE)


class CanjeError(Exception):
    pass


def cargar_tabla():
    filas = json.loads(TABLA_PATH.read_text(encoding="utf-8"))
    return [fila for fila in filas if not MODELO_EXCLUIDO.search(fila["modelo"])]


def buscar_equipo(equipo_id):
    return next((fila for fila in cargar_tabla() if fila["id"] == equipo_id), None)


def toma_como(canje):
    """Capacidad de la tabla cuyo precio se paga (1 TB y 2 TB se toman como 512 GB), o ''."""
    equipo = buscar_equipo(canje.get("equipo_id")) or {}
    return equipo.get("toma_como") or ""


def valor_con_accesorios(valor_tabla, con_caja=True, con_cable=True, bateria_80_85=False):
    """Valor de tabla menos lo que se descuenta por caja, cable y batería."""
    valor = int(valor_tabla)
    if not con_caja:
        valor -= DESCUENTO_SIN_CAJA_USD
    if not con_cable:
        valor -= DESCUENTO_SIN_CABLE_USD
    if bateria_80_85:
        valor -= DESCUENTO_BATERIA_BAJA_USD
    return max(valor, 0)


def texto_accesorios(canje):
    """'Sin caja (−US$ 15) · Sin cable (−US$ 15) · Batería…' o '' si no hay descuentos (o no se sabe)."""
    partes = []
    if canje.get("con_caja") is False:
        partes.append(f"Sin caja (−US$ {DESCUENTO_SIN_CAJA_USD})")
    if canje.get("con_cable") is False:
        partes.append(f"Sin cable (−US$ {DESCUENTO_SIN_CABLE_USD})")
    if canje.get("bateria_80_85") is True:
        partes.append(f"Batería de menos de 85%, cambio obligatorio (−US$ {DESCUENTO_BATERIA_BAJA_USD})")
    return " · ".join(partes)


def _ahora():
    return datetime.now(timezone.utc).isoformat()


def crear_solicitud(client, cliente_id, equipo, rutas_fotos, canje_id=None, con_caja=True, con_cable=True,
                    bateria_80_85=False):
    fila = {
        "id": canje_id or str(uuid.uuid4()),
        "cliente_id": cliente_id,
        "equipo_id": equipo["id"],
        "modelo": equipo["modelo"],
        "capacidad": equipo["capacidad"],
        "valor_usd": valor_con_accesorios(equipo["valor_usd"], con_caja, con_cable, bateria_80_85),
        "fotos": list(rutas_fotos),
        "estado": "pendiente",
        "codigo": None,
        "motivo_rechazo": None,
        "creado_en": _ahora(),
        "resuelto_en": None,
    }
    client.table("canjes").insert(fila).execute()
    # Qué trae el cliente queda anotado aparte: si las columnas todavía no
    # existen la solicitud igual vale lo correcto (valor_usd ya lo descuenta).
    try:
        client.table("canjes").update({"con_caja": con_caja, "con_cable": con_cable}).eq("id", fila["id"]).execute()
    except Exception:
        logger.exception("No se pudo anotar caja y cable del canje %s", fila["id"])
    # Aparte, para que una columna faltante no impida anotar la caja y el cable.
    try:
        client.table("canjes").update({"bateria_80_85": bateria_80_85}).eq("id", fila["id"]).execute()
    except Exception:
        logger.exception("No se pudo anotar la batería del canje %s", fila["id"])
    return {**fila, "con_caja": con_caja, "con_cable": con_cable, "bateria_80_85": bateria_80_85}


VENTANA_REENVIO_SEG = 60


def es_reenvio(canje, equipo, con_caja, con_cable, bateria_80_85):
    """True si esta solicitud pendiente es la misma que acaba de entrar."""
    valor = valor_con_accesorios(equipo["valor_usd"], con_caja, con_cable, bateria_80_85)
    if canje.get("equipo_id") != equipo["id"] or canje.get("valor_usd") != valor:
        return False
    hace = datetime.now(timezone.utc) - datetime.fromisoformat(canje["creado_en"])
    return hace.total_seconds() < VENTANA_REENVIO_SEG


def obtener(client, canje_id):
    filas = client.table("canjes").select("*").eq("id", canje_id).execute().data
    return filas[0] if filas else None


def listar(client):
    filas = client.table("canjes").select("*").execute().data or []
    return sorted(filas, key=lambda f: f.get("creado_en") or "", reverse=True)


def _codigo_unico(client):
    alfabeto = string.ascii_uppercase + string.digits
    for _ in range(12):
        codigo = "CANJE-" + "".join(secrets.choice(alfabeto) for _ in range(8))
        if not client.table("codigos_descuento").select("*").eq("code", codigo).execute().data:
            return codigo
    raise RuntimeError("No se pudo generar un código de canje único")


def aprobar(client, canje_id):
    """Pendiente -> aprobado, con un código de una sola vez por el valor de la
    tabla. Devuelve (canje, codigo). Solo se aprueba una vez."""
    canje = obtener(client, canje_id)
    if canje is None:
        raise CanjeError("No encontré la solicitud")
    if canje.get("estado") != "pendiente":
        raise CanjeError("Esta solicitud ya está resuelta")
    valor = int(canje["valor_usd"])
    codigo = _codigo_unico(client)
    client.table("codigos_descuento").insert({
        "cliente_id": canje["cliente_id"],
        "code": codigo,
        # Sin lista de productos + tope: vale para cualquier producto, por el
        # valor del equipo en total (igual que el premio de fidelidad).
        "productos": [],
        "descuento_usd": math.ceil(valor),
        "tope_total_usd": valor,
        "activo": True,
    }).execute()
    # Condicional: dos clics seguidos no emiten dos códigos.
    ganado = (
        client.table("canjes")
        .update({"estado": "aprobado", "codigo": codigo, "resuelto_en": _ahora()})
        .eq("id", canje_id).eq("estado", "pendiente").execute().data
    )
    if not ganado:
        client.table("codigos_descuento").delete().eq("code", codigo).execute()
        raise CanjeError("Esta solicitud ya está resuelta")
    return {**canje, "estado": "aprobado", "codigo": codigo}, codigo


def _cerrar(client, canje_id, estado, motivo):
    """Pendiente -> rechazado/cancelado, con el motivo en `motivo_rechazo`
    (la misma columna para los dos estados). Condicional: no pisa una
    solicitud ya resuelta."""
    canje = obtener(client, canje_id)
    if canje is None:
        raise CanjeError("No encontré la solicitud")
    ganado = (
        client.table("canjes")
        .update({"estado": estado, "motivo_rechazo": motivo or None, "resuelto_en": _ahora()})
        .eq("id", canje_id).eq("estado", "pendiente").execute().data
    )
    if not ganado:
        raise CanjeError("Esta solicitud ya está resuelta")
    return {**canje, "estado": estado, "motivo_rechazo": motivo}


def rechazar(client, canje_id, motivo=""):
    motivo = (motivo or "").strip()[:500]
    if not motivo:
        raise CanjeError("Contale al cliente el motivo del rechazo")
    return _cerrar(client, canje_id, "rechazado", motivo)


def cancelar(client, canje_id, motivo=""):
    """El motivo es opcional: si no hay, el mail avisa igual la cancelación."""
    return _cerrar(client, canje_id, "cancelado", (motivo or "").strip()[:500])


def equipo_por_codigo(client, codigo):
    """Nombre del iPhone que el cliente deja en parte de pago con este código
    de canje (por ejemplo "iPhone 15 Pro 128 GB"), o None si no es de un canje."""
    filas = client.table("canjes").select("*").eq("codigo", codigo).execute().data
    return f"{filas[0]['modelo']} {filas[0]['capacidad']}" if filas else None


def codigos_aprobados_de(client, cliente_id):
    """Códigos de canje del cliente (aprobados); cupones.disponible decide si
    todavía se pueden usar."""
    filas = client.table("canjes").select("*").eq("cliente_id", cliente_id).eq("estado", "aprobado").execute().data
    return [f["codigo"] for f in (filas or []) if f.get("codigo")]


# ---- Mails (mismo molde Classic oscuro que mail_pedido / mail_cuenta) ----

def _encabezado(etiqueta, valor):
    fila = (f'<tr><td valign="middle">{_logo()}</td>'
            f'<td valign="middle" align="right">{_etiqueta(etiqueta)}'
            f'<p style="margin:6px 0 0;font:700 17px/1 {_MONO};letter-spacing:0.5px;color:{_BLANCO}">{html.escape(valor)}</p></td></tr>')
    return f'<tr><td class="px" style="padding:24px 32px;border-bottom:1px solid {_BORDE}">{_tabla(fila)}</td></tr>'


def _titulo(kicker, titulo):
    return _bloque(
        f'<p style="margin:0 0 22px;font:600 11px/1 {_MONO};letter-spacing:2px;text-transform:uppercase;color:{_CORAL}">'
        f'&#9679;&nbsp;&nbsp;{html.escape(kicker)}</p>'
        f'<p class="titulo" style="margin:0;font:800 46px/1 {_SANS};letter-spacing:-2px;color:{_BLANCO}">'
        f'{html.escape(titulo)}<span style="color:{_CORAL}">.</span></p>',
        padding_top=44,
    )


def _renglones(pares):
    filas = "".join(
        f'<tr><td style="padding:10px 0;border-bottom:1px solid {_BORDE};font:600 11px/1.4 {_MONO};'
        f'letter-spacing:2px;text-transform:uppercase;color:{_TENUE}">{html.escape(k)}</td>'
        f'<td align="right" style="padding:10px 0;border-bottom:1px solid {_BORDE};font:600 15px/1.4 {_SANS};'
        f'color:{_TEXTO}">{html.escape(v)}</td></tr>'
        for k, v in pares
    )
    return _bloque(_tabla(filas), padding_top=32)


def _nombre(cliente):
    return f"{cliente.get('nombre') or ''} {cliente.get('apellido') or ''}".strip() or "Cliente"


def asunto_aviso(canje, cliente):
    return f"Plan Canje: {canje['modelo']} {canje['capacidad']} de {_nombre(cliente)}"


def html_aviso_vlad(canje, cliente, url_sitio=URL_SITIO):
    url_sitio = (url_sitio or URL_SITIO).rstrip("/")
    cuerpo = "".join((
        _encabezado("Plan Canje", "Solicitud"),
        _titulo("Nueva solicitud", f"{canje['modelo']} {canje['capacidad']}"),
        _renglones([
            ("Cliente", _nombre(cliente)),
            ("Celular", cliente.get("celular") or "—"),
            ("Email", cliente.get("email") or "—"),
            ("Valor de tabla", f"US$ {int(canje['valor_usd']):,}".replace(",", ".")
             + (f" (precio de {toma_como(canje)})" if toma_como(canje) else "")),
            ("Caja, cable y batería", texto_accesorios(canje) or "Sin descuentos"),
            ("Fotos adjuntas", " · ".join(ROTULOS_FOTOS)),
        ]),
        _boton(f"{url_sitio}/admin/canjes", "Aprobar o rechazar"),
    ))
    return _documento("Plan Canje", "Nueva solicitud con fotos adjuntas", cuerpo)


def asunto_resultado(canje):
    if canje["estado"] == "aprobado":
        return "Aprobé tu iPhone del Plan Canje: ya tenés tu descuento"
    if canje["estado"] == "cancelado":
        return "Cancelé tu solicitud del Plan Canje"
    return "Sobre tu iPhone del Plan Canje"


def _usd(valor):
    return f"US$ {int(valor):,}".replace(",", ".")


def _tarjeta_codigo(canje):
    """La card crema destacada con el código, como las credenciales del mail de cuenta."""
    equipo = f"{canje['modelo']} {canje['capacidad']}"
    etiqueta = lambda texto: (f'<p style="margin:0;font:600 11px/1.4 {_MONO};letter-spacing:2px;'
                              f'text-transform:uppercase;color:{_TINTA_TENUE}">{texto}</p>')
    return _bloque(_tabla(
        f'<tr><td style="background:{_CREMA};padding:26px 24px">'
        f'{etiqueta("Tu código de descuento")}'
        f'<p style="margin:8px 0 0;font:700 26px/1.2 {_MONO};letter-spacing:1px;color:{_TINTA};word-break:break-all">'
        f'{html.escape(canje["codigo"])}</p>'
        f'<div style="height:1px;background:#d9d9d9;margin:18px 0"></div>'
        f'{etiqueta("Descuento")}'
        f'<p style="margin:6px 0 0;font:800 30px/1.1 {_SANS};letter-spacing:-1px;color:{_TINTA}">{_usd(canje["valor_usd"])}</p>'
        f'<p style="margin:6px 0 0;font:400 14px/1.5 {_SANS};color:{_TINTA_TENUE}">por tu {html.escape(equipo)} en parte de pago</p>'
        f'<p style="margin:18px 0 0;font:600 14px/1.5 {_SANS};color:{_ROJO_CREMA}">'
        f'Sirve una sola vez y se aplica solo al abrir el carrito con tu sesión iniciada.</p>'
        f'</td></tr>'
    ), padding_top=36)


def _bloque_motivo(motivo):
    return _bloque(
        f'<p style="margin:0 0 8px;font:600 11px/1.4 {_MONO};letter-spacing:2px;text-transform:uppercase;color:{_TENUE}">Motivo</p>'
        f'<p style="margin:0;font:400 17px/1.5 {_SANS};color:{_BLANCO}">{html.escape(motivo)}</p>',
        padding_top=32,
    )


def html_resultado_cliente(canje, cliente, url_sitio=URL_SITIO):
    url_sitio = (url_sitio or URL_SITIO).rstrip("/")
    nombre = (cliente.get("nombre") or "").strip()
    saludo = f"Hola, {html.escape(nombre)}." if nombre else "Hola."
    equipo = html.escape(f"{canje['modelo']} {canje['capacidad']}")
    if canje["estado"] == "aprobado":
        cuerpo = "".join((
            _encabezado("Plan Canje", "Aprobado"),
            _titulo("Aprobado", "Tomo tu iPhone"),
            _bloque(f'<p style="margin:0;font:400 16px/1.6 {_SANS};color:{_TENUE}">{saludo} Revisé las fotos de tu '
                    f'<strong style="color:{_BLANCO}">{equipo}</strong> y lo acepto como parte de pago. '
                    f'Ya podés usar tu descuento en la próxima compra.</p>', padding_top=28),
            _tarjeta_codigo(canje),
            _boton(f"{url_sitio}/catalogo", "Elegir mi equipo"),
            _sticker("Cualquier duda, escribime y lo vemos."),
            _pie(url_sitio, "aprobé tu equipo del Plan Canje", ""),
        ))
        return _documento("Plan Canje aprobado", f"Tenés {_usd(canje['valor_usd'])} de descuento con tu código", cuerpo)
    motivo = (canje.get("motivo_rechazo") or "").strip()
    if canje["estado"] == "cancelado":
        cuerpo = "".join((
            _encabezado("Plan Canje", "Cancelado"),
            _titulo("Plan Canje", "Cancelé tu solicitud"),
            _bloque(f'<p style="margin:0;font:400 16px/1.6 {_SANS};color:{_TENUE}">{saludo} Cancelé tu solicitud del '
                    f'Plan Canje por tu <strong style="color:{_BLANCO}">{equipo}</strong>. No se generó ningún '
                    f'código de descuento.</p>', padding_top=28),
            _bloque_motivo(motivo) if motivo else "",
            _boton(f"{url_sitio}/plan-canje", "Ver el Plan Canje"),
            _sticker("Si querés, escribime y lo charlamos."),
            _pie(url_sitio, "cancelé tu solicitud del Plan Canje", ""),
        ))
        return _documento("Plan Canje", "Cancelé tu solicitud del Plan Canje", cuerpo)
    cuerpo = "".join((
        _encabezado("Plan Canje", "Resuelto"),
        _titulo("Plan Canje", "No lo puedo tomar"),
        _bloque(f'<p style="margin:0;font:400 16px/1.6 {_SANS};color:{_TENUE}">{saludo} Revisé las fotos de tu '
                f'<strong style="color:{_BLANCO}">{equipo}</strong> y esta vez no lo puedo tomar como parte de pago.</p>',
                padding_top=28),
        _bloque_motivo(motivo) if motivo else "",
        _boton(f"{url_sitio}/plan-canje", "Ver las condiciones"),
        _sticker("Si querés, escribime y lo charlamos."),
        _pie(url_sitio, "revisé tu equipo del Plan Canje", ""),
    ))
    return _documento("Plan Canje", "Sobre tu iPhone del Plan Canje", cuerpo)
