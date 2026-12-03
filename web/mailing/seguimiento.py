import html
import os
from datetime import datetime, timedelta, timezone

from web import email_util, entregas
from web.mail_simple import html_mensaje, parrafo

# Ficha de The Tech Room Arg en Google Maps: ahí dejan la reseña.
URL_RESENIA_GOOGLE = "https://maps.app.goo.gl/crMrcybmq8RqQNBq9"

DIAS_HASTA_SEGUIMIENTO = 7
# Pasado este plazo ya no se manda: evita mailear pedidos viejos (ej. la
# primera corrida) y acota los reintentos si Resend falla varios días.
DIAS_MAXIMOS_SEGUIMIENTO = 14
REPLY_TO_SEGUIMIENTO = os.environ.get("MAIL_SEGUIMIENTO_REPLY_TO", "thetechroomarg@gmail.com")


def _fecha_entrega_argentina(recibo_enviado_en):
    return datetime.fromisoformat(recibo_enviado_en).astimezone(entregas.ZONA_HORARIA).date()


def pedidos_para_notificar(client, hoy=None):
    hoy = hoy or entregas.ahora_argentina().date()
    resultado = []
    for pedido in client.table("pedidos").select("*").execute().data:
        if not pedido.get("cliente_id") or pedido.get("seguimiento_enviado_en"):
            continue
        if not pedido.get("recibo_enviado_en"):
            continue
        dias = (hoy - _fecha_entrega_argentina(pedido["recibo_enviado_en"])).days
        if DIAS_HASTA_SEGUIMIENTO <= dias <= DIAS_MAXIMOS_SEGUIMIENTO:
            resultado.append(pedido)
    return resultado


def _descripcion_pedido(pedido):
    detalle = pedido.get("detalle") or []
    if detalle:
        return ", ".join(item.get("nombre", "") for item in detalle if item.get("nombre"))
    return ", ".join(pedido.get("productos") or [])


def _html_seguimiento(nombre, producto):
    nombre = (nombre or "").strip()
    return html_mensaje(
        "Tu opinión", "¿Qué te pareció tu compra?",
        saludo=f"Hola, {html.escape(nombre)}." if nombre else "Hola.",
        cuerpo_html=parrafo(
            f"Hace una semana te entregué {html.escape(producto)}. Si te gustó la atención y el producto, "
            "me ayudás un montón dejando tu reseña en Google: te lleva un minuto y es lo que más "
            "me sirve para que más gente confíe en mí."),
        boton=(URL_RESENIA_GOOGLE, "Dejar mi reseña"),
        cierre="Si algo no estuvo bien, respondé este mail y lo resuelvo.",
        motivo="hace una semana te entregué una compra",
        preheader="Contame qué te pareció tu compra, en un minuto",
    )


def enviar_seguimientos(client, hoy=None, enviar_email_fn=None):
    enviar_email_fn = enviar_email_fn or email_util.enviar_email
    # Si la columna todavía no existe en la base, esto falla antes de mandar
    # nada: sin poder marcar los pedidos, cada corrida volvería a mailearlos.
    client.table("pedidos").select("id, seguimiento_enviado_en").execute()
    enviados = 0
    fallidos = 0
    for pedido in pedidos_para_notificar(client, hoy=hoy):
        filas = client.table("clientes").select("*").eq("id", pedido["cliente_id"]).execute().data
        email = (filas[0].get("email") or "").strip() if filas else ""
        if not email:
            continue
        try:
            enviar_email_fn(
                email,
                "¿Qué te pareció tu compra? — The Tech Room Arg",
                _html_seguimiento(filas[0].get("nombre") or "", _descripcion_pedido(pedido) or "tu compra"),
                reply_to=REPLY_TO_SEGUIMIENTO,
            )
        except email_util.EnvioEmailError:
            fallidos += 1
            continue
        client.table("pedidos").update({
            "seguimiento_enviado_en": datetime.now(timezone.utc).isoformat(),
        }).eq("id", pedido["id"]).execute()
        enviados += 1
    return {"enviados": enviados, "fallidos": fallidos}
