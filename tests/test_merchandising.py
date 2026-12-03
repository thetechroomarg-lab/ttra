from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

import web.app as appmod
from tests.fakes_supabase import FakeSupabaseClient
from web import merchandising, remeras

REMERA = merchandising.NOMBRE_REMERA
LLAVERO = "Llavero The Tech Room Arg 3D"
PAD = "Pad para mouse The Tech Room Arg 20x20"


def _cliente(monkeypatch, tmp_path, stock=None):
    monkeypatch.setenv("REMERAS_PATH", str(tmp_path / "remeras.json"))
    remeras.fijar_stock("L", (stock or {}).get("L", 74))
    remeras.fijar_stock("XL", (stock or {}).get("XL", 15))
    fake = FakeSupabaseClient()
    monkeypatch.setattr(appmod, "get_client", lambda: fake)
    monkeypatch.setattr(appmod, "_cargar_productos", lambda: [{"nombre": "Elegible", "categoria": "Apple - iPhone", "usd": 180}])
    monkeypatch.setattr(appmod, "_cargar_cotizacion_catalogo", lambda: 1700)
    monkeypatch.setattr(
        appmod.entregas, "ahora_argentina",
        lambda: datetime(2026, 8, 24, 10, 0, tzinfo=ZoneInfo("America/Argentina/Cordoba")),
    )
    c = TestClient(appmod.app, base_url="https://testserver")
    c.post("/registro", json={
        "nombre": "Juan", "apellido": "Pérez", "celular": "3511234567", "email": "juan@x.com",
        "password": "clave1234", "provincia": "Córdoba", "direccion": "Av. Colón 123, Córdoba"})
    return c, fake


def _pedido(c, detalle, total):
    return c.post("/api/pedidos", json={
        "productos": ["x"], "fecha_entrega": "2026-08-24", "direccion_entrega": "Av. Colón 123",
        "detalle": detalle, "total_usd": total, "descuento_usd": 0,
    })


def _item(nombre, cantidad, usd, color=None):
    return {"nombre": nombre, "color": color, "cantidad": cantidad, "usd_unitario": usd, "usd_subtotal": usd * cantidad}


def test_catalogo_tiene_seccion_merchandising_con_precios_y_talles_con_stock(monkeypatch, tmp_path):
    c, _ = _cliente(monkeypatch, tmp_path)
    secciones = c.get("/api/catalogo").json()["secciones"]
    merch = {p["nombre"]: p for p in secciones["Merchandising"]}
    assert set(merch) == {REMERA, PAD, LLAVERO, "Abanico The Tech Room Arg"}
    assert merch[REMERA]["usd"] == 20 and merch[PAD]["usd"] == 7 and merch[LLAVERO]["usd"] == 3
    assert merch["Abanico The Tech Room Arg"]["usd"] == 15
    assert merch[PAD]["pesos"] == 7 * 1700 and merch[PAD]["merch"] is True
    assert merch[REMERA]["colores"] == ["S", "M", "L", "XL", "XXL"]
    assert merch[REMERA]["sin_stock"] == ["S", "M", "XXL"]
    assert merch[LLAVERO]["colores"] == ["Verde", "Azul"]
    assert merch[PAD]["colores"] == ["Negro"]
    assert all(p["nombre"] != REMERA for s, ps in secciones.items() if s != "Merchandising" for p in ps)


def test_merch_sigue_visible_si_el_catalogo_esta_actualizandose(monkeypatch, tmp_path):
    c, _ = _cliente(monkeypatch, tmp_path)
    monkeypatch.setattr(appmod, "_cargar_productos", lambda: [])
    datos = c.get("/api/catalogo").json()
    assert datos["mensaje"] == "Estoy actualizando los precios"
    assert len(datos["secciones"]["Merchandising"]) == 4


def test_merch_no_tiene_descuento_por_cantidad(monkeypatch, tmp_path):
    c, fake = _cliente(monkeypatch, tmp_path)
    r = _pedido(c, [_item(LLAVERO, 2, 3, "Verde"), _item(PAD, 1, 7, "Negro")], 13)
    assert r.status_code == 200
    pedido = fake.table("pedidos").select("*").execute().data[0]
    assert pedido["total_usd"] == 13 and pedido["descuento_usd"] == 0
    assert {i["proveedor"] for i in pedido["detalle"]} == {"merch"}


def test_merch_no_cuenta_para_el_descuento_de_otros_productos(monkeypatch, tmp_path):
    c, fake = _cliente(monkeypatch, tmp_path)
    # 1 producto del catálogo + 2 merch: el descuento por cantidad mira solo los productos que no son merch (1 → ninguno).
    r = _pedido(c, [_item("Elegible", 1, 180), _item(LLAVERO, 2, 3, "Azul")], 186)
    assert r.status_code == 200
    assert fake.table("pedidos").select("*").execute().data[0]["descuento_usd"] == 0


def test_remera_con_talle_sin_stock_se_rechaza_y_con_stock_se_acepta(monkeypatch, tmp_path):
    c, fake = _cliente(monkeypatch, tmp_path)
    assert _pedido(c, [_item(REMERA, 1, 20, "S")], 20).status_code == 409
    assert _pedido(c, [_item(REMERA, 1, 20, "XXL")], 20).status_code == 409
    assert _pedido(c, [_item(REMERA, 2, 20, "XL")], 40).status_code == 200
    # Lo pedido sin recibo queda reservado: XL tenía 15, quedan 13.
    assert remeras.disponibles(fake)["XL"] == 13


def test_remera_pedida_de_mas_que_el_stock_se_rechaza(monkeypatch, tmp_path):
    c, _ = _cliente(monkeypatch, tmp_path, stock={"XL": 1})
    assert _pedido(c, [_item(REMERA, 2, 20, "XL")], 40).status_code == 409


def test_codigo_con_tope_no_se_aplica_al_merch():
    fila = {"code": "FIDEL", "tope_total_usd": 20, "descuento_usd": 20, "productos": []}
    items = [type("I", (), {"nombre": LLAVERO, "cantidad": 1, "color": "Verde"})()]
    productos = merchandising.productos(1700)
    assert appmod._resolver_descuento_codigo(productos, fila, items) is None


def test_remera_vendida_descuenta_stock_con_el_recibo(monkeypatch, tmp_path):
    monkeypatch.setenv("REMERAS_PATH", str(tmp_path / "remeras.json"))
    remeras.fijar_stock("L", 74)
    detalle = [_item(REMERA, 2, 20, "L"), _item(LLAVERO, 1, 3, "Verde")]
    assert remeras.talles_vendidos(detalle) == ["L", "L"]
    remeras.descontar(remeras.talles_vendidos(detalle))
    assert remeras.leer_stock()["L"] == 72


def test_merch_no_cuenta_para_la_ganancia_de_la_remera_de_regalo():
    detalle = [{"nombre": "Elegible", "cantidad": 1, "usd_subtotal": 180, "proveedor": "x"},
               {"nombre": PAD, "cantidad": 3, "usd_subtotal": 21, "proveedor": "merch"}]
    assert remeras.ganancia_limpia(detalle, {"Elegible": 100}) == 180 - 100 - remeras.COSTO_ENTREGA_USD


def test_el_merch_no_lleva_garantia_de_producto():
    from web import garantias
    assert garantias.claves_para_detalle([_item(PAD, 1, 7, "Negro"), _item(REMERA, 1, 20, "L")]) == []
    assert garantias.claves_para_detalle([_item(PAD, 1, 7), _item("Cargador Genérico", 1, 10)]) == ["gaming"]
