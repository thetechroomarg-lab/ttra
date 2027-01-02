"""Venta cruzada minorista: compatibilidad y logística, sin publicar costos ni proveedores."""
import re
from decimal import Decimal, InvalidOperation
from datetime import datetime
from zoneinfo import ZoneInfo

from web import catalogo
from web.productos import resolver_proveedor

DESCUENTO = Decimal('5')
MARGEN_MINIMO = Decimal('20')
ZONA = ZoneInfo('America/Argentina/Cordoba')
_NO_PROVEEDOR = {'', 'proveedor no identificado', 'stock propio', 'envío', 'envio', 'regalo', 'merch', 'merchandising', 'sin proveedor'}
_CAMPOS_PUBLICOS = ('nombre','categoria','marca','usd','pesos','transferencia','colores','merch')


def _proveedor(valor):
    normal = str(valor or '').strip().casefold()
    return normal if normal not in _NO_PROVEEDOR else None


def proveedores_del_dia(filas, ahora):
    ahora = ahora.astimezone(ZONA)
    disponibles = set()
    for fila in filas:
        if fila.get('borrado_en') or fila.get('recibo_enviado_en'):
            continue
        try:
            fecha = datetime.fromisoformat(str(fila['fecha']).replace('Z','+00:00'))
            if fecha.tzinfo is None:
                continue
            fecha = fecha.astimezone(ZONA)
        except (TypeError, ValueError, KeyError):
            continue
        if fecha.date() != ahora.date() or fecha > ahora:
            continue
        for item in fila.get('detalle') or []:
            if isinstance(item, dict) and item.get('nombre') and item.get('cantidad',0):
                proveedor = _proveedor(item.get('proveedor'))
                if proveedor:
                    disponibles.add(proveedor)
    return disponibles


def compatible(base, sugerido):
    nombre = str(sugerido.get('nombre') or '').casefold()
    base_nombre = str(base.get('nombre') or '').casefold()
    seccion = catalogo.seccion_de(base)
    if not nombre or nombre == base_nombre or sugerido.get('merch') or re.search(r'\bcargador\b(?! portátil)', nombre):
        return False
    equipo = seccion in ('Celulares','Tablets','Notebooks y Macbooks')
    if not equipo:
        return False
    # Solo compatibilidades comprobables por tipo/conector en el catálogo.
    if re.search(r'\b(auriculares?|headphones?|earbuds?|earphones?|parlante)\b',nombre) and re.search(r'\bbluetooth\b|\bwireless\b|\btws\b',nombre):
        return True
    if re.search(r'\bairpods\b|\bgalaxy\s+buds\b|\bredmi\s+buds\b',nombre):
        return True
    if seccion == 'Notebooks y Macbooks' and re.search(r'\b(mouse|rat[oó]n|teclado)\b',nombre) and 'bluetooth' in nombre:
        return True
    usb_c = re.search(r'\busb[- ]?c\b|\btipo\s*c\b',base_nombre)
    iphone = re.search(r'\biphone\s*(\d+)\b',base_nombre)
    if iphone and int(iphone.group(1)) >= 15:
        usb_c = True
    if re.search(r'\b(?:galaxy\s+)?s(?:24|25|26)\b|\bmacbook\b',base_nombre):
        usb_c = True
    if usb_c and re.search(r'\bcable\b',nombre) and re.search(r'usb[- ]?c\s*(?:a|to|/|–|-|x)\s*usb[- ]?c',nombre):
        return True
    if usb_c and re.search(r'\bpower\s*bank\b',nombre) and re.search(r'usb[- ]?c\b|tipo\s*c\b',nombre):
        return True
    return False


def margen(producto, costos):
    try:
        usd = Decimal(str(producto['usd']))
        costo = Decimal(str(costos[producto['nombre']]))
        if not usd.is_finite() or not costo.is_finite() or costo <= 0 or usd <= 0:
            return None
        return usd-costo
    except (InvalidOperation, KeyError, TypeError, ValueError):
        return None


def candidato_valido(producto_base, candidato, proveedores, costos, proveedores_pedidos_hoy):
    base_proveedor = _proveedor(resolver_proveedor(proveedores, producto_base.get('nombre')))
    proveedor = _proveedor(resolver_proveedor(proveedores, candidato.get('nombre')))
    ganancia = margen(candidato, costos)
    permitidos = {_proveedor(v) for v in proveedores_pedidos_hoy} | {base_proveedor}
    return bool(base_proveedor and proveedor and proveedor in permitidos and compatible(producto_base, candidato) and ganancia is not None and ganancia-DESCUENTO > MARGEN_MINIMO)


def sugerencias(producto_base, productos, proveedores, costos, proveedores_pedidos_hoy, modo_precio, limite=3):
    if modo_precio != 'minorista' or not producto_base:
        return []
    base_proveedor = _proveedor(resolver_proveedor(proveedores, producto_base.get('nombre')))
    x = [p for p in productos if candidato_valido(producto_base,p,proveedores,costos,proveedores_pedidos_hoy)]
    x.sort(key=lambda p: (_proveedor(resolver_proveedor(proveedores,p['nombre']))!=base_proveedor,-margen(p,costos),p['nombre']))
    vistos = set()
    salida = []
    for p in x:
        if p['nombre'] in vistos: continue
        vistos.add(p['nombre'])
        salida.append({k:p[k] for k in _CAMPOS_PUBLICOS if k in p})
        if len(salida)>=min(3,max(0,limite)): break
    return salida if limite>0 else []
