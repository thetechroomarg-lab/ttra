"""Recordatorios por mail de la bolsa de trabajo: pregunta cada tanto si la tarjeta sigue vigente."""
import html
import logging
from datetime import datetime, timedelta, timezone

from web import email_util, laburantes
from web.canjes import _encabezado, _titulo
from web.mail_pedido import URL_SITIO, _bloque, _boton, _documento, _pie, _sticker
from web.trabajo_tokens import crear_token

PRIMER_AVISO_DIAS = 28
INTERVALO_DIAS = 28
MAX_RECORDATORIOS = 2
ESPERA_FINAL_DIAS = 14

log = logging.getLogger(__name__)


def _fecha(valor):
    if not valor:
        return None
    fecha = datetime.fromisoformat(str(valor))
    return fecha if fecha.tzinfo else fecha.replace(tzinfo=timezone.utc)


def _referencia(fila):
    """Fecha de referencia de la tarjeta, o None (con log del id) si falta o no se puede leer."""
    try:
        fechas = [f for f in (_fecha(fila.get(c)) for c in
                              ("creado_en", "confirmada_en", "ultimo_recordatorio_en")) if f]
    except (ValueError, TypeError):
        log.warning("tarjeta %s con fecha ilegible, se saltea", fila.get("id"))
        return None
    if not fechas:
        log.warning("tarjeta %s sin fecha de referencia, se saltea", fila.get("id"))
    return max(fechas) if fechas else None


def _publicadas(client):
    return client.table("laburantes").select("*").eq("estado", "publicada").execute().data


def tarjetas_a_recordar(client, ahora: datetime) -> list:
    resultado = []
    for fila in _publicadas(client):
        enviados = int(fila.get("recordatorios_enviados") or 0)
        if enviados >= MAX_RECORDATORIOS:
            continue
        umbral = timedelta(days=PRIMER_AVISO_DIAS if enviados == 0 else INTERVALO_DIAS)
        ref = _referencia(fila)
        if ref and ahora - ref >= umbral:
            resultado.append(fila)
    return resultado


def tarjetas_a_ocultar(client, ahora: datetime) -> list:
    resultado = []
    for fila in _publicadas(client):
        if int(fila.get("recordatorios_enviados") or 0) < MAX_RECORDATORIOS:
            continue
        try:
            ultimo = _fecha(fila.get("ultimo_recordatorio_en"))
        except (ValueError, TypeError):
            log.warning("tarjeta %s con fecha ilegible, se saltea", fila.get("id"))
            continue
        if ultimo and ahora - ultimo >= timedelta(days=ESPERA_FINAL_DIAS):
            resultado.append(fila)
    return resultado


def _mail(nombre, kicker, titulo, texto, botones, base_url):
    cuerpo = "".join((
        _encabezado("Bolsa de trabajo", "Tu tarjeta"),
        _titulo(kicker, titulo),
        _bloque(f'<p style="margin:0;font:400 17px/1.6 \'Helvetica Neue\',Arial,sans-serif;color:#f5f5f5">'
                f'Hola, {html.escape(nombre)}. {texto}</p>', padding_top=32),
        *(_boton(url, etiqueta) for etiqueta, url in botones),
        _sticker("Cualquier duda, escribime y lo vemos."),
        _pie(base_url, motivo="publicaste tu tarjeta en la bolsa de trabajo", aclaracion=""),
    ))
    return _documento(titulo, texto, cuerpo)


def _html_recordatorio(nombre, tarjeta_id, base_url):
    return _mail(
        nombre, "Recordatorio", "¿Seguís buscando?",
        "Tu tarjeta en la bolsa de trabajo sigue publicada. Contame si todavía te sirve o si ya conseguiste.",
        [("Sí, seguir publicada", f"{base_url}/trabajo/seguir/{crear_token(tarjeta_id, 'seguir')}"),
         ("Ya conseguí, borrar mi tarjeta", f"{base_url}/trabajo/borrar/{crear_token(tarjeta_id, 'borrar')}")],
        base_url)


def _html_oculta(nombre, tarjeta_id, base_url):
    return _mail(
        nombre, "Tarjeta oculta", "Tu tarjeta quedó oculta",
        "Como no me respondiste, la saqué de la lista. Si todavía buscás, la reactivás con un toque.",
        [("Reactivar mi tarjeta", f"{base_url}/trabajo/seguir/{crear_token(tarjeta_id, 'seguir')}")],
        base_url)


def _email_de(client, cliente_id):
    filas = client.table("clientes").select("*").eq("id", cliente_id).execute().data
    return (filas[0].get("email") or "").strip() if filas else ""


def enviar_recordatorios(client, ahora=None, base_url=URL_SITIO, enviar=None) -> dict:
    ahora = ahora or datetime.now(timezone.utc)
    if ahora.tzinfo is None:
        ahora = ahora.replace(tzinfo=timezone.utc)
    enviar = enviar or email_util.enviar_email
    base_url = base_url.rstrip("/")
    enviados = ocultadas = 0
    for fila in tarjetas_a_recordar(client, ahora):
        email = _email_de(client, fila["cliente_id"])
        if not email:
            log.warning("tarjeta %s sin email de cuenta, no se recuerda", fila["id"])
            continue
        try:
            enviar(email, "¿Seguís buscando trabajo? — The Tech Room Arg",
                   _html_recordatorio(fila.get("nombre") or "", fila["id"], base_url))
        except Exception:
            log.warning("falló el recordatorio de la tarjeta %s", fila["id"])
            continue
        client.table("laburantes").update({
            "recordatorios_enviados": int(fila.get("recordatorios_enviados") or 0) + 1,
            "ultimo_recordatorio_en": ahora.isoformat(),
        }).eq("id", fila["id"]).execute()
        enviados += 1
    for fila in tarjetas_a_ocultar(client, ahora):
        laburantes.cambiar_estado(client, fila["id"], "oculta", "sistema")
        ocultadas += 1
        email = _email_de(client, fila["cliente_id"])
        if not email:
            continue
        try:
            enviar(email, "Tu tarjeta quedó oculta — The Tech Room Arg",
                   _html_oculta(fila.get("nombre") or "", fila["id"], base_url))
        except Exception:
            log.warning("falló el aviso de ocultar la tarjeta %s", fila["id"])
    return {"enviados": enviados, "ocultadas": ocultadas}


def main() -> None:
    from web.supabase_client import get_client
    resumen = enviar_recordatorios(get_client())
    print(f"Recordatorios de trabajo: {resumen['enviados']} enviados, {resumen['ocultadas']} ocultadas")


if __name__ == "__main__":
    main()
