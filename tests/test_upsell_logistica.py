from datetime import datetime
from zoneinfo import ZoneInfo

from web import upsell_logistica as u

BASE = {"nombre": "Samsung Galaxy S25 Ultra 256GB", "categoria": "Samsung", "usd": 1000}
A = {"nombre": "Auriculares Bluetooth A", "categoria": "Accesorios", "usd": 65, "proveedor": "no publicar", "costo": 1}
B = {"nombre": "Auriculares Bluetooth B", "categoria": "Accesorios", "usd": 65}
C = {"nombre": "Auriculares Bluetooth C", "categoria": "Accesorios", "usd": 65}
D = {"nombre": "Auriculares Bluetooth D", "categoria": "Accesorios", "usd": 65}
PROV = {BASE['nombre']: 'israel', A['nombre']:'israel', B['nombre']:'franco', C['nombre']:'backup', D['nombre']:'otro'}
COSTOS = {p['nombre']: 35 for p in [A,B,C,D]}

def nombres(extras):
    return {p['nombre'] for p in extras}

def test_proveedores_durante_dia_y_privacidad():
    for permitidos, esperado in [(set(),{A['nombre']}), ({'franco'},{A['nombre'],B['nombre']}), ({'franco','backup'},{A['nombre'],B['nombre'],C['nombre']})]:
        extras=u.sugerencias(BASE,[BASE,A,B,C,D],PROV,COSTOS,permitidos,'minorista')
        assert nombres(extras)==esperado
        assert all('proveedor' not in p and 'costo' not in p and 'margen' not in p for p in extras)

def test_margen_estrictamente_mayor_a_20_y_compatibilidad():
    incompatible = {"nombre":"Funda iPhone 16","categoria":"Accesorios","usd":100}
    p = {**PROV, incompatible['nombre']:'israel'}
    assert u.sugerencias(BASE,[A,incompatible],p,{A['nombre']:40,incompatible['nombre']:5},set(),'minorista')==[]
    assert nombres(u.sugerencias(BASE,[A],p,{A['nombre']:39.99},set(),'minorista'))=={A['nombre']}
    assert u.sugerencias(BASE,[A],p,{},set(),'minorista')==[]
    assert u.sugerencias(BASE,[A],p,COSTOS,set(),'mayorista')==[]

def test_pedidos_del_dia_no_borrados_ni_entregados():
    hoy=datetime(2027,1,2,13,tzinfo=ZoneInfo('America/Argentina/Cordoba'))
    def orden(proveedor, fecha='2027-01-02T11:00:00-03:00', **kw):
        return {'fecha':fecha,'detalle':[{'nombre':'Producto','proveedor':proveedor,'cantidad':1}],**kw}
    rows=[orden('israel'),orden('franco'),orden('backup',fecha='2027-01-02T01:00:00+00:00'),orden('otro',borrado_en='x'),orden('entregado',recibo_enviado_en='x'),orden('stock propio'),orden('envío'),orden('sinfecha',fecha=None)]
    assert u.proveedores_del_dia(rows,hoy)=={'israel','franco'}
