import secrets
import string

from web import referidos

DESCUENTO_FIDELIDAD_USD = 20
SELLOS_PARA_PREMIO = 5
# Cada sello son US$500 comprados; se dibuja en porciones de US$50.
USD_POR_SELLO = 500
USD_POR_TRAMO = 50
_INTENTOS = 3


def tramos_del_resto(resto_usd):
    """Porciones (0 a 9) del sello en curso. Redondea hacia abajo."""
    return int((float(resto_usd or 0) % USD_POR_SELLO) // USD_POR_TRAMO)


def calcular(cliente, monto_usd):
    """(sellos, resto_usd) del cliente después de comprar `monto_usd`.

    `resto_usd` es lo comprado que todavía no es un sello. Con la tarjeta llena
    (premio pendiente) se acumula ahí para la próxima tarjeta.
    """
    sellos = int(cliente.get("sellos_fidelidad") or 0)
    total = round(float(cliente.get("fidelidad_resto_usd") or 0) + float(monto_usd or 0), 2)
    if cliente.get("fidelidad_ultimo_codigo"):
        return sellos, total
    nuevos = max(0, min(int(total // USD_POR_SELLO), SELLOS_PARA_PREMIO - sellos))
    return sellos + nuevos, round(total - nuevos * USD_POR_SELLO, 2)


def _generar_codigo_fidelidad(client):
    alfabeto = string.ascii_uppercase + string.digits
    for _ in range(12):
        codigo = "TTRA-" + "".join(secrets.choice(alfabeto) for _ in range(8))
        existe = client.table("codigos_descuento").select("*").eq("code", codigo).execute().data
        if not existe:
            return codigo
    raise RuntimeError("No se pudo generar un código de fidelidad único")


def registrar_entrega_completada(client, cliente_id, monto_usd):
    for _ in range(_INTENTOS):
        filas = client.table("clientes").select("*").eq("id", cliente_id).execute().data
        if not filas:
            return None
        cliente = filas[0]
        # Los códigos de descuento solo aplican a precio minorista: un mayorista
        # juntaría un premio que nunca podría usar.
        if cliente.get("tipo_cliente") == "mayorista":
            return None

        previo = int(cliente.get("sellos_fidelidad") or 0)
        pendiente = cliente.get("fidelidad_ultimo_codigo")
        resto_previo = cliente.get("fidelidad_resto_usd")
        sellos, resto = calcular(cliente, monto_usd)
        codigo_emitido = (
            _generar_codigo_fidelidad(client)
            if sellos >= SELLOS_PARA_PREMIO and not pendiente else None
        )
        actualizacion = {"sellos_fidelidad": sellos, "fidelidad_resto_usd": resto}
        if codigo_emitido:
            actualizacion["fidelidad_ultimo_codigo"] = codigo_emitido

        # Update condicional: si otro envío de recibo cambió la tarjeta entre la
        # lectura y acá, se vuelve a leer en vez de pisarla o emitir dos códigos.
        consulta = (
            client.table("clientes").update(actualizacion)
            .eq("id", cliente_id)
            .eq("sellos_fidelidad", previo)
        )
        consulta = (consulta.eq("fidelidad_ultimo_codigo", pendiente) if pendiente
                    else consulta.is_("fidelidad_ultimo_codigo", "null"))
        if resto_previo is not None:
            consulta = consulta.eq("fidelidad_resto_usd", resto_previo)
        if consulta.execute().data:
            break
    else:
        return None

    if codigo_emitido:
        try:
            client.table("codigos_descuento").insert({
                "cliente_id": cliente_id,
                "code": codigo_emitido,
                # Sin lista de productos + tope: vale para cualquier producto,
                # también los que entren al catálogo después, US$20 en total.
                "productos": [],
                "descuento_usd": DESCUENTO_FIDELIDAD_USD,
                "tope_total_usd": DESCUENTO_FIDELIDAD_USD,
                "activo": True,
            }).execute()
        except Exception:
            client.table("clientes").update({
                "sellos_fidelidad": previo, "fidelidad_ultimo_codigo": None,
                "fidelidad_resto_usd": resto_previo or 0,
            }).eq("id", cliente_id).execute()
            raise
        # Solo entra un código por compra: los US$20 pasan al cupón único del
        # cliente junto con lo que tenga de referidos.
        codigo_emitido = referidos.refrescar_cupon(client, cliente_id) or codigo_emitido
    return {"sellos_fidelidad": sellos, "codigo_emitido": codigo_emitido}


def marcar_codigo_fidelidad_usado(client, cliente_id, codigo):
    filas = client.table("clientes").select("*").eq("id", cliente_id).execute().data
    if not filas or not codigo or filas[0].get("fidelidad_ultimo_codigo") != codigo:
        return False
    client.table("clientes").update({
        "sellos_fidelidad": 0, "fidelidad_ultimo_codigo": None,
    }).eq("id", cliente_id).execute()
    return True
