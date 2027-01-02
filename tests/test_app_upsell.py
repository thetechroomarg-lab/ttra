from datetime import datetime
from zoneinfo import ZoneInfo
from fastapi.testclient import TestClient
from tests.fakes_supabase import FakeSupabaseClient
import web.app as appmod
from tests.test_upsell_logistica import BASE,A,B,C,D,PROV,COSTOS


def cliente(monkeypatch):
    fake=FakeSupabaseClient()
    monkeypatch.setattr(appmod,'get_client',lambda:fake)
    monkeypatch.setattr(appmod,'_cargar_productos',lambda:[dict(p) for p in [BASE,A,B,C,D]])
    monkeypatch.setattr(appmod,'_cargar_proveedores',lambda:PROV)
    monkeypatch.setattr(appmod,'_cargar_costos',lambda:COSTOS)
    monkeypatch.setattr(appmod.entregas,'ahora_argentina',lambda:datetime(2027,1,2,13,tzinfo=ZoneInfo('America/Argentina/Cordoba')))
    monkeypatch.setattr(appmod.entregas,"fecha_entrega_valida",lambda _:True)
    c=TestClient(appmod.app,base_url='https://testserver')
    c.post('/registro',json={'nombre':'Ana','apellido':'Gomez','celular':'3511234567','email':'ana@x.com','password':'clave1234','provincia':'Córdoba','direccion':'Av. Colón 123, Córdoba'})
    return c,fake


def test_oferta_usa_pedidos_del_dia_sin_filtrar_datos_privados(monkeypatch):
    c,f=cliente(monkeypatch)
    f.table('pedidos').insert({'fecha':'2027-01-02T12:00:00-03:00','detalle':[{'nombre':'Producto','proveedor':'franco','cantidad':1}]}).execute()
    r=c.get('/api/sugeridos',params={'producto':BASE['nombre']})
    assert r.status_code==200
    assert {p['nombre'] for p in r.json()['productos']}=={A['nombre'],B['nombre']}
    assert r.json()['oferta_cargador']['usd']==25
    assert 'franco' not in r.text and 'proveedor' not in r.text and 'costo' not in r.text


def pedido(c, accesorio=A, desc=True, base=BASE, **extra):
    precio=accesorio['usd']-5 if desc else accesorio['usd']
    detalle=[{'nombre':base['nombre'],'cantidad':1,'usd_unitario':base['usd'],'usd_subtotal':base['usd']}, {'nombre':accesorio['nombre'],'cantidad':1,'usd_unitario':precio,'usd_subtotal':precio,'sugerido_de':base['nombre'],'upsell_descuento':desc}]
    return c.post('/api/pedidos',json={'productos':[x['nombre'] for x in detalle],'fecha_entrega':'2027-01-02','direccion_entrega':'Av. Colón 123, Córdoba','detalle':detalle,'total_usd':base['usd']+precio-(0 if desc else 10),**extra})


def test_checkout_descuenta_cinco_sin_descuento_doble(monkeypatch):
    c,f=cliente(monkeypatch)
    r=pedido(c)
    assert r.status_code==200, r.text
    row=f.table('pedidos').select('*').execute().data[-1]
    assert row['total_usd']==1060
    assert row['detalle'][1]['proveedor']=='israel'
    assert row['detalle'][1]['usd_unitario']==60


def test_checkout_rechaza_otro_proveedor_fuera_de_ruta(monkeypatch):
    c,f=cliente(monkeypatch)
    assert pedido(c,B).status_code==409
    assert f.table('pedidos').select('*').execute().data==[]


def test_oferta_tercera_ruta_y_cancelacion_se_revalida(monkeypatch):
    c,f=cliente(monkeypatch)
    for proveedor in ['franco','backup']:
        f.table('pedidos').insert({'id':proveedor,'fecha':'2027-01-02T12:00:00-03:00','detalle':[{'nombre':'Equipo','proveedor':proveedor,'cantidad':1}]}).execute()
    assert {p['nombre'] for p in c.get('/api/sugeridos',params={'producto':BASE['nombre']}).json()['productos']}=={A['nombre'],B['nombre'],C['nombre']}
    f.table('pedidos').update({'borrado_en':'2027-01-02T13:00:00-03:00'}).eq('id','franco').execute()
    assert pedido(c,B).status_code==409


def test_no_combina_precio_promocional_con_codigo(monkeypatch):
    c,f=cliente(monkeypatch)
    r=pedido(c,codigo_descuento='TEST123')
    assert r.status_code==409 and r.json()['conflicto']=='upsell'
    assert f.table('pedidos').select('*').execute().data==[]


def test_margen_cambia_entre_oferta_y_checkout(monkeypatch):
    c,f=cliente(monkeypatch)
    monkeypatch.setattr(appmod,'_cargar_costos',lambda:{A['nombre']:40})
    assert pedido(c,A).status_code==409
    assert f.table('pedidos').select('*').execute().data==[]
