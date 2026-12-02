import logging
import uuid
from web import ganancia_servicio
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

logger = logging.getLogger("web.pedidos")


def decimal_monetario(valor):
    if isinstance(valor, bool):
        raise ValueError("Valor monetario inválido")
    try:
        resultado = Decimal(str(0 if valor is None else valor))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError("Valor monetario inválido") from exc
    if not resultado.is_finite():
        raise ValueError("Valor monetario inválido")
    return resultado


def numero_monetario_db(valor):
    decimal = decimal_monetario(valor)
    if decimal == decimal.to_integral_value():
        return int(decimal)
    return float(decimal)


def _sumar_monetarios(izquierdo, derecho):
    return numero_monetario_db(
        decimal_monetario(izquierdo) + decimal_monetario(derecho)
    )


def _normalizar_detalles(detalle):
    normalizados = []
    for item in detalle or []:
        copia = dict(item)
        for campo in ("usd_unitario", "usd_subtotal"):
            if copia.get(campo) is not None:
                copia[campo] = numero_monetario_db(copia[campo])
        normalizados.append(copia)
    return normalizados


def _combinar_detalles(actual, nuevo):
    combinados = [dict(item) for item in actual or []]
    posiciones = {
        (
            item.get("nombre"),
            item.get("color"),
            decimal_monetario(item.get("usd_unitario")),
            item.get("tipo"),
            item.get("codigo_promo"),
        ): indice
        for indice, item in enumerate(combinados)
    }
    for item in nuevo or []:
        clave = (
            item.get("nombre"),
            item.get("color"),
            decimal_monetario(item.get("usd_unitario")),
            item.get("tipo"),
            item.get("codigo_promo"),
        )
        if clave not in posiciones:
            posiciones[clave] = len(combinados)
            combinados.append(dict(item))
            continue
        destino = combinados[posiciones[clave]]
        destino["cantidad"] = int(destino.get("cantidad") or 0) + int(item.get("cantidad") or 0)
        destino["usd_subtotal"] = _sumar_monetarios(
            destino.get("usd_subtotal"), item.get("usd_subtotal")
        )
    return combinados


def _unir_productos(actual, nuevo):
    return list(dict.fromkeys([*(actual or []), *(nuevo or [])]))


def _escribir_pedido(escribir, datos):
    """Guarda el pedido; nunca pierde la compra por la marca de envío pendiente.

    La marca vive en una columna nueva. Si la base todavía no la tiene (migración
    sin aplicar), se reintenta sin ella y queda registrado en el log: el cliente
    termina su pedido igual.
    """
    try:
        return escribir(datos)
    except Exception:
        if "envio_pendiente_cotizacion" not in datos:
            raise
        logger.exception("No se pudo guardar el pedido con envio_pendiente_cotizacion; reintento sin la marca")
        sin_marca = {k: v for k, v in datos.items() if k != "envio_pendiente_cotizacion"}
        return escribir(sin_marca)


def guardar_pedido(
    client,
    cliente_id,
    productos,
    fecha_entrega=None,
    direccion_entrega=None,
    detalle=None,
    total_usd=None,
    descuento_usd=0,
    modo_precio="minorista",
    descuento_mayorista_usd=0,
    origen="whatsapp",
    lat=None,
    lng=None,
    piso_entrega=None,
    depto_entrega=None,
    envio_pendiente_cotizacion=False,
):
    fecha_iso = fecha_entrega.isoformat() if fecha_entrega else None
    detalle = _normalizar_detalles(detalle)
    total_usd = None if total_usd is None else numero_monetario_db(total_usd)
    descuento_usd = numero_monetario_db(descuento_usd)
    descuento_mayorista_usd = numero_monetario_db(descuento_mayorista_usd)
    if fecha_iso and detalle and total_usd is not None:
        existentes = [
            p for p in client.table("pedidos").select("*").eq("cliente_id", cliente_id).execute().data
            if not p.get("borrado_en")
        ]
        pendiente = next(
            (
                pedido for pedido in existentes
                if pedido.get("fecha_entrega") == fecha_iso
                and not pedido.get("recibo_enviado_en")
                and pedido.get("detalle")
                and pedido.get("total_usd") is not None
                and pedido.get("modo_precio", "minorista") == modo_precio
                and pedido.get("direccion_entrega") == direccion_entrega
                and (pedido.get("piso_entrega") or None) == (piso_entrega or None)
                and (pedido.get("depto_entrega") or None) == (depto_entrega or None)
            ),
            None,
        )
        if pendiente and ganancia_servicio.tiene_costos(client, pendiente["id"]):
            pendiente = None
        if pendiente:
            actualizado = {
                "productos": _unir_productos(pendiente.get("productos"), productos),
                "detalle": _combinar_detalles(pendiente.get("detalle"), detalle),
                "total_usd": _sumar_monetarios(pendiente.get("total_usd"), total_usd),
                "descuento_usd": _sumar_monetarios(
                    pendiente.get("descuento_usd"), descuento_usd
                ),
                "descuento_mayorista_usd": _sumar_monetarios(
                    pendiente.get("descuento_mayorista_usd"),
                    descuento_mayorista_usd,
                ),
                "direccion_entrega": direccion_entrega or pendiente.get("direccion_entrega"),
                "lat": lat if lat is not None else pendiente.get("lat"),
                "lng": lng if lng is not None else pendiente.get("lng"),
            }
            if envio_pendiente_cotizacion:
                actualizado["envio_pendiente_cotizacion"] = True
            _escribir_pedido(
                lambda datos: client.table("pedidos").update(datos).eq("id", pendiente["id"]).execute(),
                actualizado,
            )
            return ganancia_servicio.capturar_al_crear(client, {**pendiente, **actualizado})

    fila = {
        "id": str(uuid.uuid4()),
        "cliente_id": cliente_id,
        "productos": productos,
        "detalle": detalle or None,
        "total_usd": total_usd,
        "descuento_usd": descuento_usd,
        "modo_precio": modo_precio,
        "descuento_mayorista_usd": descuento_mayorista_usd,
        "fecha_entrega": fecha_iso,
        "direccion_entrega": direccion_entrega,
        "origen": origen,
        "fecha": datetime.now(timezone.utc).isoformat(),
        "lat": lat,
        "lng": lng,
        "piso_entrega": piso_entrega or None,
        "depto_entrega": depto_entrega or None,
    }
    if envio_pendiente_cotizacion:
        fila["envio_pendiente_cotizacion"] = True
    _escribir_pedido(lambda datos: client.table("pedidos").insert(datos).execute(), fila)
    fila.setdefault("envio_pendiente_cotizacion", False)
    return ganancia_servicio.capturar_al_crear(client, fila)


def editar_fecha_entrega(client, pedido_id, fecha_entrega):
    filas = client.table("pedidos").select("*").eq("id", pedido_id).execute().data
    if not filas:
        raise ValueError("Pedido no encontrado")
    pedido = filas[0]
    fecha_iso = fecha_entrega.isoformat()
    if pedido.get("fecha_entrega") == fecha_iso:
        return pedido
    candidatos = [
        p for p in client.table("pedidos").select("*").eq("cliente_id", pedido["cliente_id"]).execute().data
        if not p.get("borrado_en")
    ]
    destino = next(
        (
            otro for otro in candidatos
            if otro.get("id") != pedido_id
            and otro.get("fecha_entrega") == fecha_iso
            and not otro.get("recibo_enviado_en")
            and otro.get("detalle")
            and pedido.get("detalle")
            and otro.get("total_usd") is not None
            and pedido.get("total_usd") is not None
            and otro.get("modo_precio", "minorista") == pedido.get("modo_precio", "minorista")
            and otro.get("direccion_entrega") == pedido.get("direccion_entrega")
            and (otro.get("piso_entrega") or None) == (pedido.get("piso_entrega") or None)
            and (otro.get("depto_entrega") or None) == (pedido.get("depto_entrega") or None)
        ),
        None,
    )
    if destino and (ganancia_servicio.tiene_costos(client, pedido_id) or ganancia_servicio.tiene_costos(client, destino["id"])):
        destino = None
    if destino:
        actualizado = {
            "productos": _unir_productos(destino.get("productos"), pedido.get("productos")),
            "detalle": _combinar_detalles(destino.get("detalle"), pedido.get("detalle")),
            "total_usd": _sumar_monetarios(destino.get("total_usd"), pedido.get("total_usd")),
            "descuento_usd": _sumar_monetarios(
                destino.get("descuento_usd"), pedido.get("descuento_usd")
            ),
            "descuento_mayorista_usd": _sumar_monetarios(
                destino.get("descuento_mayorista_usd"),
                pedido.get("descuento_mayorista_usd"),
            ),
        }
        client.table("pedidos").update(actualizado).eq("id", destino["id"]).execute()
        client.table("pedidos").delete().eq("id", pedido_id).execute()
        return {**destino, **actualizado}
    client.table("pedidos").update({"fecha_entrega": fecha_iso}).eq("id", pedido_id).execute()
    return {**pedido, "fecha_entrega": fecha_iso}


def eliminar_pedido(client, pedido_id, borrado_por):
    filas = client.table("pedidos").select("*").eq("id", pedido_id).execute().data
    if not filas:
        raise ValueError("Pedido no encontrado")
    client.table("pedidos").update({
        "borrado_en": datetime.now(timezone.utc).isoformat(),
        "borrado_por": borrado_por,
    }).eq("id", pedido_id).execute()


def restaurar_pedido(client, pedido_id):
    filas = client.table("pedidos").select("*").eq("id", pedido_id).execute().data
    if not filas:
        raise ValueError("Pedido no encontrado")
    client.table("pedidos").update({"borrado_en": None, "borrado_por": None}).eq("id", pedido_id).execute()
