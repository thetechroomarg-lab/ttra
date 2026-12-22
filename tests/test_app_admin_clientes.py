from fastapi.testclient import TestClient

import web.app as appmod
from tests.fakes_supabase import FakeSupabaseClient



def _jpeg_chico():
    from io import BytesIO
    from PIL import Image
    salida = BytesIO()
    Image.new("RGB", (4, 4)).save(salida, "JPEG")
    return salida.getvalue()


_JPEG_CHICO = _jpeg_chico()

def _cliente_logueado(monkeypatch):
    fake = FakeSupabaseClient()
    monkeypatch.setattr(appmod, "get_client", lambda: fake)
    monkeypatch.setattr(appmod, "ADMIN_CLIENTES_PASSWORD", "clave-admin")
    c = TestClient(appmod.app, base_url="https://testserver")
    c.post("/registro", json={
        "nombre": "Juan", "apellido": "Pérez", "celular": "3511234567",
        "email": "juan@x.com", "password": "clave1234",
    "provincia": "Córdoba", "direccion": "Av. Colón 123, Córdoba",})
    c.post("/api/pedidos", json={"productos": ["iPhone 13"]})
    c.post("/logout")
    c.post("/admin/clientes/login", json={"password": "clave-admin"})
    return c


def test_admin_clientes_lista_nombre_y_link_a_historial(monkeypatch):
    c = _cliente_logueado(monkeypatch)
    r = c.get("/admin/clientes/lista")
    assert r.status_code == 200
    assert "Juan" in r.text
    assert "/historial" in r.text
    assert "Productos consultados" not in r.text


def test_admin_clientes_lista_pagina_de_a_50(monkeypatch):
    c = _cliente_logueado(monkeypatch)
    fake = appmod.get_client()
    for n in range(60):
        fake.table("clientes").insert({
            "id": f"cliente-{n}", "nombre": f"Cliente{n}", "apellido": "Prueba",
            "celular": f"351000{n:04d}", "email": f"cliente{n}@x.com", "provincia": "Córdoba",
        }).execute()

    r = c.get("/admin/clientes/lista")

    assert r.status_code == 200
    assert 'id="paginacion-clientes"' in r.text
    assert "const CLIENTES_POR_PAGINA = 50;" in r.text
    assert "function actualizarVistaClientes()" in r.text
    assert r.text.count('class="cliente-fila"') == 61


def test_admin_clientes_lista_redirige_a_seccion_integrada(monkeypatch):
    c = _cliente_logueado(monkeypatch)
    r = c.get("/admin/clientes/lista", follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"] == "/admin/clientes#clientes"


def test_admin_clientes_lista_admite_campos_nulos_de_clientes_legados(monkeypatch):
    c = _cliente_logueado(monkeypatch)
    fake = appmod.get_client()
    fake.table("clientes").insert({
        "id": "cliente-legado",
        "nombre": "Cliente legado",
        "apellido": None,
        "celular": None,
        "email": None,
        "provincia": None,
        "creado_en": None,
        "auth_id": None,
        "direccion": None,
    }).execute()

    r = c.get("/admin/clientes/lista")

    assert r.status_code == 200
    assert "Cliente legado" in r.text
    assert "Sin especificar" in r.text


def test_admin_habilita_y_revoca_acceso_mayorista(monkeypatch):
    c = _cliente_logueado(monkeypatch)
    fake = appmod.get_client()
    cliente = fake.table("clientes").select("*").execute().data[0]

    habilitar = c.post(f'/admin/clientes/{cliente["id"]}/mayorista', json={"habilitado": True})
    assert habilitar.status_code == 200
    assert fake.table("clientes").select("*").eq("id", cliente["id"]).execute().data[0]["tipo_cliente"] == "mayorista"
    assert "Quitar mayorista" in c.get("/admin/clientes/lista").text

    revocar = c.post(f'/admin/clientes/{cliente["id"]}/mayorista', json={"habilitado": False})
    assert revocar.status_code == 200
    assert fake.table("clientes").select("*").eq("id", cliente["id"]).execute().data[0]["tipo_cliente"] == "minorista"


def test_revocar_mayorista_borra_la_aceptacion_de_condiciones(monkeypatch):
    c = _cliente_logueado(monkeypatch)
    fake = appmod.get_client()
    cliente = fake.table("clientes").select("*").execute().data[0]

    c.post(f'/admin/clientes/{cliente["id"]}/mayorista', json={"habilitado": True})
    fake.table("clientes").update(
        {"condiciones_mayorista_aceptadas_en": "2026-08-27T12:00:00+00:00"}
    ).eq("id", cliente["id"]).execute()

    c.post(f'/admin/clientes/{cliente["id"]}/mayorista', json={"habilitado": False})

    fila = fake.table("clientes").select("*").eq("id", cliente["id"]).execute().data[0]
    assert fila["condiciones_mayorista_aceptadas_en"] is None

    c.post(f'/admin/clientes/{cliente["id"]}/mayorista', json={"habilitado": True})
    fila = fake.table("clientes").select("*").eq("id", cliente["id"]).execute().data[0]
    assert fila["condiciones_mayorista_aceptadas_en"] is None


def test_admin_no_habilita_contacto_sin_cuenta(monkeypatch):
    c = _cliente_logueado(monkeypatch)
    fake = appmod.get_client()
    fake.table("clientes").insert({"id": "lead", "nombre": "Lead", "auth_id": None}).execute()

    r = c.post("/admin/clientes/lead/mayorista", json={"habilitado": True})

    assert r.status_code == 400


def test_admin_lista_explica_que_no_habilita_mayorista_sin_cuenta(monkeypatch):
    c = _cliente_logueado(monkeypatch)
    fake = appmod.get_client()
    fake.table("clientes").insert({"id": "lead", "nombre": "Lead", "auth_id": None}).execute()

    r = c.get("/admin/clientes/lista")

    assert 'class="btn-mayorista" disabled' in r.text
    assert "El cliente todavía no tiene una cuenta" in r.text


def test_landing_admin_integra_clientes_en_una_seccion_accesible(monkeypatch):
    c = _cliente_logueado(monkeypatch)

    r = c.get("/admin/clientes")

    assert 'href="#clientes"' in r.text
    assert 'id="admin-seccion-clientes" hidden' in r.text
    assert "Clientes" in r.text
    assert "Buscar por nombre, email, celular o provincia" in r.text


def test_admin_historial_muestra_el_icono_de_calendario_claro(monkeypatch):
    c = _cliente_logueado(monkeypatch)

    r = c.get("/admin/clientes")

    assert 'color-scheme:dark' in r.text
    assert '#fecha-historial-pedidos::-webkit-calendar-picker-indicator' in r.text
    assert 'filter:none' in r.text


def test_admin_apila_controles_y_muestra_clientes_como_tarjetas_en_mobile(monkeypatch):
    c = _cliente_logueado(monkeypatch)

    r = c.get("/admin/clientes/lista")

    assert ".filtros-clientes { flex-direction:column; }" in r.text
    assert ".pedido-hoy { align-items:stretch; flex-direction:column; }" in r.text
    assert "overflow-wrap:anywhere" in r.text
    assert ".tabla-scroll { overflow:visible; }" in r.text
    assert "#tabla-clientes thead { display:none; }" in r.text
    assert '#tabla-clientes td:nth-child(2)::before { content:"Nombre"; }' in r.text
    assert "#tabla-clientes, #tabla-clientes tbody, #tabla-clientes tr, #tabla-clientes td" in r.text
    assert "#filtro-clientes { flex:0 1 auto; min-height:38px; }" in r.text
    assert "#filtro-historial-pedidos { box-sizing:border-box; display:block; margin:0 0 10px; min-height:38px; width:100%; }" in r.text
    assert "#tabla-clientes tr[hidden] { display:none !important; }" in r.text
    assert "#tabla-clientes .col-check { justify-content:flex-start; text-align:left; }" in r.text
    assert ".pedido-acciones > * { box-sizing:border-box; flex:1 1 140px; min-height:42px; }" in r.text
    assert ".pedido-acciones .btn-direcciones, .pedido-acciones .btn-agregar-direccion { align-items:center; display:flex; justify-content:center; }" in r.text
    assert ".pedido-acciones .btn-enviar-recibo, .pedido-acciones .btn-recibo-nota { grid-area:recibo; }" in r.text
    assert ".pedido-acciones .btn-direcciones { grid-area:direcciones; }" in r.text
    assert ".pedido-acciones .btn-editar-entrega { grid-area:editar; }" in r.text
    assert ".pedido-acciones .btn-eliminar-entrega { grid-area:eliminar; }" in r.text
    assert 'grid-template-areas:"recibo direcciones" "editar eliminar"' in r.text


def test_admin_muestra_pedidos_programados_para_hoy(monkeypatch):
    c = _cliente_logueado(monkeypatch)
    fake = appmod.get_client()
    cliente = fake.table("clientes").select("*").eq("email", "juan@x.com").execute().data[0]
    fake.table("pedidos").insert({
        "id": "pedido-hoy", "cliente_id": cliente["id"], "productos": ["iPhone 13"],
        "fecha_entrega": "2026-08-24",
    }).execute()
    monkeypatch.setattr(appmod.entregas, "ahora_argentina", lambda: __import__("datetime").datetime(2026, 8, 24, 10, 0, tzinfo=appmod.entregas.ZONA_HORARIA))

    r = c.get("/admin/clientes")

    assert "Pedidos pendientes para hoy" in r.text
    assert "iPhone 13" in r.text


def test_admin_muestra_el_proveedor_solo_en_el_detalle_interno(monkeypatch):
    c = _cliente_logueado(monkeypatch)
    fake = appmod.get_client()
    cliente = fake.table("clientes").select("*").eq("email", "juan@x.com").execute().data[0]
    fake.table("pedidos").insert({
        "id": "pedido-proveedor", "cliente_id": cliente["id"], "productos": ["iPhone 13"],
        "fecha_entrega": "2026-08-24",
        "detalle": [{"nombre": "iPhone 13", "cantidad": 1, "proveedor": "az"}],
    }).execute()
    monkeypatch.setattr(appmod.entregas, "ahora_argentina", lambda: __import__("datetime").datetime(2026, 8, 24, 10, 0, tzinfo=appmod.entregas.ZONA_HORARIA))

    r = c.get("/admin/clientes")

    assert r.status_code == 200
    assert "Proveedor: az" in r.text


def test_admin_envia_recibo_y_marca_el_pedido(monkeypatch):
    c = _cliente_logueado(monkeypatch)
    fake = appmod.get_client()
    cliente = fake.table("clientes").select("*").eq("email", "juan@x.com").execute().data[0]
    fake.table("pedidos").insert({
        "id": "pedido-recibo", "cliente_id": cliente["id"], "productos": ["iPhone 13"],
        "fecha_entrega": "2026-08-24",
        "detalle": [{
            "nombre": "iPhone 13", "color": "Negro", "cantidad": 1,
            "usd_unitario": 500, "usd_subtotal": 500,
        }],
        "total_usd": 500,
        "descuento_usd": 0,
    }).execute()
    enviados = []
    monkeypatch.setattr(appmod, "enviar_email", lambda *args: enviados.append(args))

    r = c.post("/admin/pedidos/pedido-recibo/recibo")

    assert r.status_code == 200
    assert enviados[0][0] == "juan@x.com"
    pedido = fake.table("pedidos").select("*").eq("id", "pedido-recibo").execute().data[0]
    assert pedido["recibo_id"] == "0001-1993"
    assert pedido["recibo_enviado_en"]
    assert enviados[0][3][0]["filename"] == "recibo-0001-1993.pdf"


def test_enviar_recibo_suma_un_sello_de_fidelidad(monkeypatch):
    c = _cliente_logueado(monkeypatch)
    fake = appmod.get_client()
    cliente = fake.table("clientes").select("*").eq("email", "juan@x.com").execute().data[0]
    fake.table("clientes").update({"sellos_fidelidad": 1}).eq("id", cliente["id"]).execute()
    fake.table("pedidos").insert({
        "id": "pedido-fidelidad", "cliente_id": cliente["id"], "productos": ["iPhone 13"],
        "fecha_entrega": "2026-08-24",
        "detalle": [{
            "nombre": "iPhone 13", "color": "Negro", "cantidad": 1,
            "usd_unitario": 500, "usd_subtotal": 500,
        }],
        "total_usd": 500,
        "descuento_usd": 0,
    }).execute()
    monkeypatch.setattr(appmod, "enviar_email", lambda *args: None)

    r = c.post("/admin/pedidos/pedido-fidelidad/recibo")

    assert r.status_code == 200
    actualizado = fake.table("clientes").select("*").eq("id", cliente["id"]).execute().data[0]
    assert actualizado["sellos_fidelidad"] == 2


def _pedido_para_recibo(fake, cliente_id, pedido_id):
    fake.table("pedidos").insert({
        "id": pedido_id, "cliente_id": cliente_id, "productos": ["iPhone 13"],
        "fecha_entrega": "2026-08-24",
        "detalle": [{"nombre": "iPhone 13", "cantidad": 1, "usd_unitario": 500, "usd_subtotal": 500}],
        "total_usd": 500,
    }).execute()


def test_mail_del_recibo_muestra_sellos_con_esta_compra_y_link_de_referido(monkeypatch):
    c = _cliente_logueado(monkeypatch)
    fake = appmod.get_client()
    cliente = fake.table("clientes").select("*").eq("email", "juan@x.com").execute().data[0]
    fake.table("clientes").update({"sellos_fidelidad": 1}).eq("id", cliente["id"]).execute()
    _pedido_para_recibo(fake, cliente["id"], "pedido-beneficios")
    enviados = []
    monkeypatch.setattr(appmod, "enviar_email", lambda *args: enviados.append(args))

    r = c.post("/admin/pedidos/pedido-beneficios/recibo")

    assert r.status_code == 200
    cuerpo = enviados[0][2]
    codigo = fake.table("clientes").select("*").eq("id", cliente["id"]).execute().data[0]["codigo_referido"]
    assert codigo
    assert f"ref={codigo}" in cuerpo
    assert "2 de 5 sellos. Cada sello son US$500 en compras" in cuerpo
    assert [a.get("content_id") for a in enviados[0][3] if a.get("content_id")] == [
        "sello-lleno-1", "sello-lleno-2", "sello-vacio-3", "sello-vacio-4", "sello-vacio-5"]


def test_mail_del_recibo_de_un_mayorista_no_muestra_beneficios(monkeypatch):
    c = _cliente_logueado(monkeypatch)
    fake = appmod.get_client()
    cliente = fake.table("clientes").select("*").eq("email", "juan@x.com").execute().data[0]
    fake.table("clientes").update({"tipo_cliente": "mayorista"}).eq("id", cliente["id"]).execute()
    _pedido_para_recibo(fake, cliente["id"], "pedido-mayorista")
    enviados = []
    monkeypatch.setattr(appmod, "enviar_email", lambda *args: enviados.append(args))

    r = c.post("/admin/pedidos/pedido-mayorista/recibo")

    assert r.status_code == 200
    assert "Tus beneficios" not in enviados[0][2]


def test_reenviar_recibo_no_suma_otro_sello(monkeypatch):
    c = _cliente_logueado(monkeypatch)
    fake = appmod.get_client()
    cliente = fake.table("clientes").select("*").eq("email", "juan@x.com").execute().data[0]
    fake.table("clientes").update({"sellos_fidelidad": 1}).eq("id", cliente["id"]).execute()
    fake.table("pedidos").insert({
        "id": "pedido-reenvio-sello", "cliente_id": cliente["id"], "productos": ["iPhone 13"],
        "fecha_entrega": "2026-08-24", "recibo_id": "0001-1993",
        "recibo_enviado_en": "2026-08-24T15:00:00+00:00",
        "detalle": [{"nombre": "iPhone 13", "cantidad": 1, "usd_unitario": 500, "usd_subtotal": 500}],
        "total_usd": 500,
    }).execute()
    monkeypatch.setattr(appmod, "enviar_email", lambda *args: None)

    r = c.post("/admin/pedidos/pedido-reenvio-sello/recibo")

    assert r.status_code == 200
    actualizado = fake.table("clientes").select("*").eq("id", cliente["id"]).execute().data[0]
    assert actualizado["sellos_fidelidad"] == 1


def test_admin_incluye_fotos_de_serie_en_el_pdf_del_recibo(monkeypatch):
    c = _cliente_logueado(monkeypatch)
    fake = appmod.get_client()
    cliente = fake.table("clientes").select("*").eq("email", "juan@x.com").execute().data[0]
    fake.table("pedidos").insert({
        "id": "pedido-con-foto", "cliente_id": cliente["id"], "productos": ["iPhone 13"],
        "fecha_entrega": "2026-08-24",
        "detalle": [{"nombre": "iPhone 13", "cantidad": 1, "usd_unitario": 500, "usd_subtotal": 500}],
        "total_usd": 500,
    }).execute()

    class StorageFalso:
        def from_(self, _bucket):
            return self

        def upload(self, _ruta, _contenido, _opciones):
            return None

    fake.storage = StorageFalso()
    fotos_en_pdf = []
    monkeypatch.setattr(appmod.recibos, "pdf_recibo", lambda _c, _p, fotos=None: fotos_en_pdf.append(fotos) or b"%PDF")
    monkeypatch.setattr(appmod, "enviar_email", lambda *_args: None)

    r = c.post(
        "/admin/pedidos/pedido-con-foto/recibo",
        files=[("fotos", ("serie.jpg", _JPEG_CHICO, "image/jpeg"))],
    )

    assert r.status_code == 200
    assert fotos_en_pdf == [[_JPEG_CHICO]]


def test_recibo_rechaza_fotos_que_no_son_imagen(monkeypatch):
    assert not appmod._foto_valida(b"foto-comprimida")
    assert appmod._foto_valida(_JPEG_CHICO)


def test_admin_reenvia_recibo_y_conserva_la_fecha_original(monkeypatch):
    c = _cliente_logueado(monkeypatch)
    fake = appmod.get_client()
    cliente = fake.table("clientes").select("*").eq("email", "juan@x.com").execute().data[0]
    original = "2026-08-20T15:00:00+00:00"
    fake.table("pedidos").insert({
        "id": "pedido-reenvio", "cliente_id": cliente["id"], "productos": ["iPhone 13"],
        "fecha_entrega": "2026-08-24", "recibo_id": "TTRA-ORIGINAL",
        "recibo_enviado_en": original,
        "detalle": [{"nombre": "iPhone 13", "cantidad": 1, "usd_unitario": 500, "usd_subtotal": 500}],
        "total_usd": 500,
    }).execute()
    monkeypatch.setattr(appmod, "enviar_email", lambda *args: None)

    r = c.post("/admin/pedidos/pedido-reenvio/recibo")

    assert r.status_code == 200
    assert r.json()["reenviado"] is True
    pedido = fake.table("pedidos").select("*").eq("id", "pedido-reenvio").execute().data[0]
    assert pedido["recibo_emitido_en"] == original
    assert pedido["recibo_enviado_en"] != original


def test_pdf_recibo_requiere_admin_y_recibo_emitido(monkeypatch):
    anon = TestClient(appmod.app, base_url="https://testserver")
    assert anon.get("/admin/pedidos/cualquiera/recibo.pdf").status_code == 401

    c = _cliente_logueado(monkeypatch)
    fake = appmod.get_client()
    cliente = fake.table("clientes").select("*").eq("email", "juan@x.com").execute().data[0]
    fake.table("pedidos").insert({
        "id": "pendiente-pdf", "cliente_id": cliente["id"], "productos": ["iPhone 13"],
        "detalle": [{"nombre": "iPhone 13", "cantidad": 1, "usd_unitario": 500, "usd_subtotal": 500}],
        "total_usd": 500,
    }).execute()

    assert c.get("/admin/pedidos/pendiente-pdf/recibo.pdf").status_code == 400


def test_pdf_historico_recupera_fotos_de_serie_del_bucket_privado(monkeypatch):
    c = _cliente_logueado(monkeypatch)
    fake = appmod.get_client()
    cliente = fake.table("clientes").select("*").eq("email", "juan@x.com").execute().data[0]
    fake.table("pedidos").insert({
        "id": "pdf-con-fotos", "cliente_id": cliente["id"], "recibo_id": "0001-2000",
        "recibo_enviado_en": "2026-08-24T15:00:00+00:00",
        "detalle": [{"nombre": "iPhone 13", "cantidad": 1, "usd_unitario": 500, "usd_subtotal": 500}],
        "total_usd": 500, "fotos_series": ["pedidos/pdf-con-fotos/serie.jpg"],
    }).execute()

    class StorageFalso:
        def from_(self, _bucket):
            return self

        def download(self, ruta):
            assert ruta == "pedidos/pdf-con-fotos/serie.jpg"
            return b"foto-guardada"

    fake.storage = StorageFalso()
    fotos_en_pdf = []
    monkeypatch.setattr(appmod.recibos, "pdf_recibo", lambda _c, _p, fotos=None: fotos_en_pdf.append(fotos) or b"%PDF")

    r = c.get("/admin/pedidos/pdf-con-fotos/recibo.pdf")

    assert r.status_code == 200
    assert fotos_en_pdf == [[b"foto-guardada"]]


def test_admin_muestra_solo_pedidos_hoy_pendientes_de_recibo(monkeypatch):
    c = _cliente_logueado(monkeypatch)
    fake = appmod.get_client()
    cliente = fake.table("clientes").select("*").eq("email", "juan@x.com").execute().data[0]
    for pedido in (
        {"id": "pendiente", "recibo_enviado_en": None, "productos": ["Galaxy A56"]},
        {"id": "emitido", "recibo_enviado_en": "2026-08-24T12:00:00+00:00", "productos": ["iPhone 15"]},
    ):
        fake.table("pedidos").insert({
            **pedido, "cliente_id": cliente["id"], "fecha_entrega": "2026-08-24",
            "detalle": [{"nombre": pedido["productos"][0], "cantidad": 1, "usd_unitario": 300, "usd_subtotal": 300}],
            "total_usd": 300,
        }).execute()
    monkeypatch.setattr(appmod.entregas, "ahora_argentina", lambda: __import__("datetime").datetime(2026, 8, 24, 10, 0, tzinfo=appmod.entregas.ZONA_HORARIA))

    r = c.get("/admin/clientes")

    assert "Pedidos pendientes para hoy (1)" in r.text
    assert "Galaxy A56" in r.text
    assert 'data-pedido-id="pendiente"' in r.text
    assert 'data-pedido-id="emitido"' not in r.text


def test_admin_muestra_historial_de_pedidos_para_la_fecha_elegida(monkeypatch):
    c = _cliente_logueado(monkeypatch)
    fake = appmod.get_client()
    cliente = fake.table("clientes").select("*").eq("email", "juan@x.com").execute().data[0]
    fake.table("pedidos").insert({
        "id": "historico", "cliente_id": cliente["id"], "productos": ["Notebook Lenovo"],
        "fecha_entrega": "2026-08-20", "recibo_id": "TTRA-ABCD1234",
        "recibo_enviado_en": "2026-08-20T15:00:00+00:00",
        "detalle": [{"nombre": "Notebook Lenovo", "cantidad": 1, "usd_unitario": 700, "usd_subtotal": 700}],
        "total_usd": 700,
    }).execute()

    r = c.get("/admin/clientes?fecha_pedidos=2026-08-20")

    assert "Historial de pedidos" in r.text
    assert 'value="2026-08-20"' in r.text
    assert 'id="filtro-historial-pedidos"' in r.text
    assert 'data-busqueda-historial="juan pérez notebook lenovo' in r.text
    assert "function filtrarHistorialPedidos()" in r.text
    assert 'filtroHistorialPedidos.addEventListener("input", filtrarHistorialPedidos);' in r.text
    assert "Notebook Lenovo" in r.text
    assert "Recibo enviado" in r.text
    assert 'class="btn-ver-recibo-pdf"' in r.text
    assert 'class="btn-reenviar-recibo"' in r.text


def test_admin_historial_oculta_pendientes_y_pedidos_de_otras_fechas(monkeypatch):
    c = _cliente_logueado(monkeypatch)
    fake = appmod.get_client()
    cliente = fake.table("clientes").select("*").eq("email", "juan@x.com").execute().data[0]
    fake.table("pedidos").insert({
        "id": "pendiente-hoy", "cliente_id": cliente["id"], "productos": ["Galaxy A56"],
        "fecha_entrega": "2026-08-24", "detalle": [{"nombre": "Galaxy A56", "cantidad": 1}], "total_usd": 300,
    }).execute()
    fake.table("pedidos").insert({
        "id": "emitido-ayer", "cliente_id": cliente["id"], "productos": ["iPhone 15"],
        "fecha_entrega": "2026-08-23", "recibo_enviado_en": "2026-08-23T18:00:00+00:00",
        "detalle": [{"nombre": "iPhone 15", "cantidad": 1}], "total_usd": 500,
    }).execute()
    monkeypatch.setattr(appmod.entregas, "ahora_argentina", lambda: __import__("datetime").datetime(2026, 8, 24, 10, 0, tzinfo=appmod.entregas.ZONA_HORARIA))

    r = c.get("/admin/clientes?fecha_pedidos=2026-08-23")

    assert "iPhone 15" in r.text
    assert "Galaxy A56" not in r.text
    assert "Pedidos pendientes para hoy" not in r.text


def test_admin_puede_editar_y_eliminar_una_entrega_pendiente(monkeypatch):
    c = _cliente_logueado(monkeypatch)
    fake = appmod.get_client()
    cliente = fake.table("clientes").select("*").eq("email", "juan@x.com").execute().data[0]
    fake.table("pedidos").insert({
        "id": "editable", "cliente_id": cliente["id"], "productos": ["Galaxy A56"],
        "fecha_entrega": "2026-08-24",
        "detalle": [{"nombre": "Galaxy A56", "cantidad": 1, "usd_unitario": 300, "usd_subtotal": 300}],
        "total_usd": 300,
    }).execute()
    monkeypatch.setattr(appmod.entregas, "ahora_argentina", lambda: __import__("datetime").datetime(2026, 8, 24, 10, 0, tzinfo=appmod.entregas.ZONA_HORARIA))

    editar = c.put("/admin/pedidos/editable/fecha-entrega", json={"fecha_entrega": "2026-08-25"})

    assert editar.status_code == 200
    assert fake.table("pedidos").select("*").eq("id", "editable").execute().data[0]["fecha_entrega"] == "2026-08-25"
    eliminar = c.delete("/admin/pedidos/editable")
    assert eliminar.status_code == 200
    fila = fake.table("pedidos").select("*").eq("id", "editable").execute().data[0]
    assert fila["borrado_en"] is not None


def test_admin_puede_adelantar_un_pedido_a_hoy_pasado_el_corte(monkeypatch):
    # Después de las 16:30, "hoy" no es una fecha ofrecida al cliente (entregas.fecha_entrega_valida
    # la excluye), pero el admin tiene que poder adelantar igual un pedido agendado para mañana.
    c = _cliente_logueado(monkeypatch)
    fake = appmod.get_client()
    cliente = fake.table("clientes").select("*").eq("email", "juan@x.com").execute().data[0]
    fake.table("pedidos").insert({
        "id": "adelantable", "cliente_id": cliente["id"], "productos": ["Galaxy A56"],
        "fecha_entrega": "2026-08-25",
    }).execute()
    monkeypatch.setattr(
        appmod.entregas, "ahora_argentina",
        lambda: __import__("datetime").datetime(2026, 8, 24, 18, 0, tzinfo=appmod.entregas.ZONA_HORARIA),
    )
    assert appmod.entregas.fecha_entrega_valida(
        __import__("datetime").date(2026, 8, 24), appmod.entregas.ahora_argentina()
    ) is False

    editar = c.put("/admin/pedidos/adelantable/fecha-entrega", json={"fecha_entrega": "2026-08-24"})

    assert editar.status_code == 200
    assert fake.table("pedidos").select("*").eq("id", "adelantable").execute().data[0]["fecha_entrega"] == "2026-08-24"


def test_admin_historial_muestra_acciones_para_un_pedido_pendiente_de_otra_fecha(monkeypatch):
    c = _cliente_logueado(monkeypatch)
    fake = appmod.get_client()
    cliente = fake.table("clientes").select("*").eq("email", "juan@x.com").execute().data[0]
    fake.table("pedidos").insert({
        "id": "pendiente-manana", "cliente_id": cliente["id"], "productos": ["Galaxy A56"],
        "fecha_entrega": "2026-08-25",
        "detalle": [{"nombre": "Galaxy A56", "cantidad": 1, "usd_unitario": 300, "usd_subtotal": 300}],
        "total_usd": 300,
    }).execute()

    r = c.get("/admin/clientes?fecha_pedidos=2026-08-25")

    assert 'data-id="pendiente-manana"' in r.text
    assert 'class="btn-enviar-recibo"' in r.text
    assert 'class="btn-editar-entrega"' in r.text
    assert 'class="btn-eliminar-entrega"' in r.text


def test_admin_historial_muestra_acciones_para_una_tarea_pendiente_de_otra_fecha(monkeypatch):
    c = _cliente_logueado(monkeypatch)
    fake = appmod.get_client()
    fake.table("tareas_entrega").insert({
        "id": "tarea-manana", "fecha_entrega": "2026-08-25",
        "titulo": "Visitar cliente", "orden": 1,
    }).execute()

    r = c.get("/admin/clientes?fecha_pedidos=2026-08-25")

    assert 'class="btn-completar-tarea"' in r.text
    assert 'class="btn-editar-tarea"' in r.text
    assert 'class="btn-eliminar-tarea"' in r.text


def test_admin_puede_eliminar_un_pedido_del_historial_con_recibo_enviado(monkeypatch):
    c = _cliente_logueado(monkeypatch)
    fake = appmod.get_client()
    cliente = fake.table("clientes").select("*").eq("email", "juan@x.com").execute().data[0]
    fake.table("pedidos").insert({
        "id": "con-recibo", "cliente_id": cliente["id"], "productos": ["iPhone 13"],
        "fecha_entrega": "2026-08-20", "recibo_id": "0001-1993",
        "recibo_enviado_en": "2026-08-20T15:00:00+00:00",
        "detalle": [{"nombre": "iPhone 13", "cantidad": 1, "usd_unitario": 500, "usd_subtotal": 500}],
        "total_usd": 500,
    }).execute()

    eliminar = c.delete("/admin/pedidos/con-recibo")

    assert eliminar.status_code == 200
    fila = fake.table("pedidos").select("*").eq("id", "con-recibo").execute().data[0]
    assert fila["borrado_en"] is not None


def test_historial_muestra_boton_para_eliminar_pedido_con_recibo(monkeypatch):
    c = _cliente_logueado(monkeypatch)
    fake = appmod.get_client()
    cliente = fake.table("clientes").select("*").eq("email", "juan@x.com").execute().data[0]
    fake.table("pedidos").insert({
        "id": "con-recibo", "cliente_id": cliente["id"], "productos": ["iPhone 13"],
        "fecha_entrega": "2026-08-20", "recibo_id": "0001-1993",
        "recibo_enviado_en": "2026-08-20T15:00:00+00:00",
        "detalle": [{"nombre": "iPhone 13", "cantidad": 1, "usd_unitario": 500, "usd_subtotal": 500}],
        "total_usd": 500,
    }).execute()
    monkeypatch.setattr(appmod.entregas, "ahora_argentina", lambda: __import__("datetime").datetime(2026, 8, 20, 10, 0, tzinfo=appmod.entregas.ZONA_HORARIA))

    r = c.get("/admin/clientes")

    assert '<button class="btn-eliminar-historial" type="button" data-id="con-recibo"' in r.text


def test_admin_puede_agregar_direccion_a_una_entrega_pendiente(monkeypatch):
    c = _cliente_logueado(monkeypatch)
    fake = appmod.get_client()
    cliente = fake.table("clientes").select("*").eq("email", "juan@x.com").execute().data[0]
    fake.table("pedidos").insert({
        "id": "sin-direccion", "cliente_id": cliente["id"], "productos": ["Galaxy A56"],
        "fecha_entrega": "2026-08-24",
        "detalle": [{"nombre": "Galaxy A56", "cantidad": 1, "usd_unitario": 300, "usd_subtotal": 300}],
        "total_usd": 300,
    }).execute()
    monkeypatch.setattr(appmod.entregas, "ahora_argentina", lambda: __import__("datetime").datetime(2026, 8, 24, 10, 0, tzinfo=appmod.entregas.ZONA_HORARIA))

    panel = c.get("/admin/clientes")
    guardar = c.put("/admin/pedidos/sin-direccion/direccion", json={"direccion_entrega": "Av. Colón 123, Córdoba"})

    assert 'class="btn-agregar-direccion"' in panel.text
    assert "Agregar dirección" in panel.text
    assert 'id="modal-direccion"' in panel.text
    assert 'id="direccion-entrega-admin"' in panel.text
    assert 'id="modal-pago"' in panel.text
    assert 'id="pago-fotos"' in panel.text
    assert guardar.status_code == 200
    pedido = fake.table("pedidos").select("*").eq("id", "sin-direccion").execute().data[0]
    assert pedido["direccion_entrega"] == "Av. Colón 123, Córdoba"


def test_admin_centra_los_paneles_flotantes_en_todas_las_resoluciones(monkeypatch):
    c = _cliente_logueado(monkeypatch)

    panel = c.get("/admin/clientes")

    assert ".modal-series, .modal-direccion { display:flex;" in panel.text


def test_admin_ubica_historial_arriba_y_muestra_controles_de_entrega(monkeypatch):
    c = _cliente_logueado(monkeypatch)
    fake = appmod.get_client()
    cliente = fake.table("clientes").select("*").eq("email", "juan@x.com").execute().data[0]
    fake.table("pedidos").insert({
        "id": "con-controles", "cliente_id": cliente["id"], "productos": ["Galaxy A56"],
        "fecha_entrega": "2026-08-24",
        "detalle": [{"nombre": "Galaxy A56", "cantidad": 1, "usd_unitario": 300, "usd_subtotal": 300}],
        "total_usd": 300,
    }).execute()
    monkeypatch.setattr(appmod.entregas, "ahora_argentina", lambda: __import__("datetime").datetime(2026, 8, 24, 10, 0, tzinfo=appmod.entregas.ZONA_HORARIA))

    r = c.get("/admin/clientes")

    assert r.text.index("Historial de pedidos") < r.text.index("Pedidos pendientes para hoy")
    assert 'class="btn-editar-entrega"' in r.text
    assert 'class="btn-eliminar-entrega"' in r.text


def test_admin_clientes_es_instalable_y_responsive_en_mobile(monkeypatch):
    c = _cliente_logueado(monkeypatch)

    panel = c.get("/admin/clientes/lista")
    manifest = c.get("/admin-clientes.webmanifest")

    assert panel.status_code == 200
    assert '<meta name="viewport" content="width=device-width, initial-scale=1">' in panel.text
    assert '<link rel="manifest" href="/admin-clientes.webmanifest">' in panel.text
    assert 'navigator.serviceWorker.register("/sw.js")' in panel.text
    assert 'class="tabla-scroll"' in panel.text
    assert "@media (max-width: 640px)" in panel.text
    assert manifest.status_code == 200
    assert manifest.json()["start_url"] == "/admin/clientes"
    assert manifest.json()["scope"] == "/admin/clientes"
    assert manifest.json()["display"] == "standalone"


def test_admin_clientes_historial_muestra_pedidos_del_cliente(monkeypatch):
    c = _cliente_logueado(monkeypatch)
    fake = appmod.get_client()
    cliente_id = fake.table("clientes").select("*").eq("email", "juan@x.com").execute().data[0]["id"]
    fake.table("interacciones_cliente").insert({
        "id": "inter-1",
        "cliente_id": cliente_id,
        "anon_id": "anon-juan",
        "session_id": "anon-juan",
        "tipo_evento": "view_item",
        "producto_nombre": "iPhone 13",
        "metadata": {},
        "fecha": "2026-08-22T18:35:00+00:00",
    }).execute()

    r = c.get(f"/admin/clientes/{cliente_id}/historial")
    assert r.status_code == 200
    assert "Juan" in r.text
    assert "iPhone 13" in r.text
    assert "view item" in r.text
    assert 'href="/admin/clientes/lista"' in r.text


def test_admin_clientes_historial_muestra_ranking_de_productos_consultados(monkeypatch):
    c = _cliente_logueado(monkeypatch)
    fake = appmod.get_client()
    cliente_id = fake.table("clientes").select("*").eq("email", "juan@x.com").execute().data[0]["id"]
    fake.table("interacciones_cliente").insert({
        "id": "inter-1",
        "cliente_id": cliente_id,
        "anon_id": "anon-juan",
        "session_id": "anon-juan",
        "tipo_evento": "view_item",
        "producto_nombre": "iPhone 13",
        "metadata": {},
        "fecha": "2026-08-22T18:35:00+00:00",
    }).execute()
    fake.table("interacciones_cliente").insert({
        "id": "inter-2",
        "cliente_id": cliente_id,
        "anon_id": "anon-juan",
        "session_id": "anon-juan",
        "tipo_evento": "view_item",
        "producto_nombre": "iPhone 13",
        "metadata": {},
        "fecha": "2026-08-22T18:36:00+00:00",
    }).execute()
    fake.table("interacciones_cliente").insert({
        "id": "inter-3",
        "cliente_id": cliente_id,
        "anon_id": "anon-juan",
        "session_id": "anon-juan",
        "tipo_evento": "view_item",
        "producto_nombre": "Galaxy A56",
        "metadata": {},
        "fecha": "2026-08-22T18:37:00+00:00",
    }).execute()

    r = c.get(f"/admin/clientes/{cliente_id}/historial")

    assert r.status_code == 200
    assert "Productos más consultados" in r.text
    assert "Ranking por cantidad de vistas" in r.text
    assert "iPhone 13</td><td>2</td>" in r.text
    assert "Galaxy A56</td><td>1</td>" in r.text
    assert r.text.index("iPhone 13</td><td>2</td>") < r.text.index("Galaxy A56</td><td>1</td>")


def test_admin_envia_mailing_solo_con_productos_disponibles(monkeypatch):
    c = _cliente_logueado(monkeypatch)
    fake = appmod.get_client()
    cliente_id = fake.table("clientes").select("*").eq("email", "juan@x.com").execute().data[0]["id"]
    monkeypatch.setattr(
        appmod,
        "_cargar_productos",
        lambda: [
            {"nombre": "iPhone 13", "categoria": "Apple - iPhone", "usd": 560, "pesos": 873600, "transferencia": 900619},
            {"nombre": "Galaxy A56", "categoria": "Samsung", "usd": 300, "pesos": 468000, "transferencia": 482474},
        ],
    )
    mails_enviados = []
    monkeypatch.setattr(
        appmod, "enviar_email",
        lambda destinatario, asunto, html: mails_enviados.append((destinatario, asunto, html)),
    )

    r = c.post(
        f"/admin/clientes/{cliente_id}/mailing-oferta",
        json={"productos": ["iPhone 13", "Galaxy A56", "No existe"]},
    )

    assert r.status_code == 200
    assert r.json()["ok"] is True
    assert r.json()["enviados"] == 2
    assert r.json()["omitidos"] == ["No existe"]
    assert r.json()["codigo"].startswith("TTRA-")
    assert len(mails_enviados) == 1
    assert mails_enviados[0][0] == "juan@x.com"
    assert "iPhone 13" in mails_enviados[0][2]
    assert "Galaxy A56" in mails_enviados[0][2]
    assert "No existe" not in mails_enviados[0][2]
    assert "U$D 5 de descuento" in mails_enviados[0][2]
    assert "USD billete: U$D 555" in mails_enviados[0][2]
    assert "Dólar banco USA: U$D 570" in mails_enviados[0][2]
    assert "USDT: U$D 561" in mails_enviados[0][2]
    assert "Pesos contado: $ 865.800" in mails_enviados[0][2]
    assert "Transferencia en pesos: $ 892.578" in mails_enviados[0][2]
    assert "te ofrezco" in mails_enviados[0][2]
    assert "te armo la propuesta" in mails_enviados[0][2]
    assert r.json()["codigo"] in mails_enviados[0][2]
    assert f"codigo={r.json()['codigo']}" in mails_enviados[0][2]
    assert "agregar=1" in mails_enviados[0][2]
    assert "producto=iphone-13" in mails_enviados[0][2]
    filas_codigo = fake.table("codigos_descuento").select("*").eq("code", r.json()["codigo"]).execute().data
    assert len(filas_codigo) == 1
    assert filas_codigo[0]["cliente_id"] == cliente_id
    assert filas_codigo[0]["activo"] is True
    assert filas_codigo[0]["productos"] == ["iPhone 13", "Galaxy A56"]


def test_admin_mailing_falla_si_nada_sigue_disponible(monkeypatch):
    c = _cliente_logueado(monkeypatch)
    fake = appmod.get_client()
    cliente_id = fake.table("clientes").select("*").eq("email", "juan@x.com").execute().data[0]["id"]
    monkeypatch.setattr(appmod, "_cargar_productos", lambda: [{"nombre": "Galaxy A56", "categoria": "Samsung"}])

    r = c.post(
        f"/admin/clientes/{cliente_id}/mailing-oferta",
        json={"productos": ["iPhone 13"]},
    )

    assert r.status_code == 400
    assert "sigue disponible" in r.json()["error"].lower()


def test_admin_mailing_informa_si_falta_tabla_codigos_descuento(monkeypatch):
    c = _cliente_logueado(monkeypatch)
    fake = appmod.get_client()
    cliente_id = fake.table("clientes").select("*").eq("email", "juan@x.com").execute().data[0]["id"]
    monkeypatch.setattr(
        appmod,
        "_cargar_productos",
        lambda: [{"nombre": "iPhone 13", "categoria": "Apple - iPhone", "usd": 560, "pesos": 873600, "transferencia": 900619}],
    )

    class ClientSinCodigos:
        def table(self, nombre):
            if nombre == "codigos_descuento":
                raise Exception('relation "codigos_descuento" does not exist')
            return fake.table(nombre)

    monkeypatch.setattr(appmod, "get_client", lambda: ClientSinCodigos())

    r = c.post(
        f"/admin/clientes/{cliente_id}/mailing-oferta",
        json={"productos": ["iPhone 13"]},
    )

    assert r.status_code == 503
    assert "codigos_descuento" in r.json()["error"]


def test_admin_clientes_historial_requiere_sesion_admin():
    c = TestClient(appmod.app, base_url="https://testserver")
    r = c.get("/admin/clientes/algun-id/historial", follow_redirects=False)
    assert r.status_code in (302, 307)


def test_admin_clientes_historial_cliente_inexistente(monkeypatch):
    c = _cliente_logueado(monkeypatch)
    r = c.get("/admin/clientes/id-que-no-existe/historial")
    assert r.status_code == 404


def test_admin_resetea_password_y_manda_mail(monkeypatch):
    c = _cliente_logueado(monkeypatch)
    fake = appmod.get_client()
    cliente_id = fake.table("clientes").select("*").eq("email", "juan@x.com").execute().data[0]["id"]

    mails_enviados = []
    monkeypatch.setattr(
        appmod, "enviar_email",
        lambda destinatario, asunto, html: mails_enviados.append((destinatario, asunto, html)),
    )

    r = c.post(f"/admin/clientes/{cliente_id}/resetear-password")

    assert r.status_code == 200
    assert len(mails_enviados) == 1
    assert mails_enviados[0][0] == "juan@x.com"


def test_admin_resetea_password_requiere_sesion_admin():
    c = TestClient(appmod.app, base_url="https://testserver")
    r = c.post("/admin/clientes/algun-id/resetear-password")
    assert r.status_code == 401


def test_admin_resetea_password_cliente_inexistente(monkeypatch):
    c = _cliente_logueado(monkeypatch)
    r = c.post("/admin/clientes/id-que-no-existe/resetear-password")
    assert r.status_code == 400


def test_panel_pedidos_tiene_link_a_papelera(monkeypatch):
    fake = FakeSupabaseClient()
    monkeypatch.setattr(appmod, "get_client", lambda: fake)
    monkeypatch.setattr(appmod, "ADMIN_CLIENTES_PASSWORD", "clave-admin")
    cliente = TestClient(appmod.app, base_url="https://testserver")
    cliente.post("/admin/clientes/login", json={"password": "clave-admin"})

    assert 'href="#borrados"' in cliente.get("/admin/clientes").text
    assert 'href="#borrados"' in cliente.get("/admin/clientes/lista").text


def test_admin_ve_piso_y_depto_como_aclaracion_y_puede_editarlos(monkeypatch):
    c = _cliente_logueado(monkeypatch)
    fake = appmod.get_client()
    cliente = fake.table("clientes").select("*").eq("email", "juan@x.com").execute().data[0]
    fake.table("pedidos").insert({
        "id": "con-depto", "cliente_id": cliente["id"], "productos": ["Galaxy A56"],
        "fecha_entrega": "2026-08-24", "direccion_entrega": "Av. Colón 123, Córdoba",
        "piso_entrega": "3", "depto_entrega": "B",
        "detalle": [{"nombre": "Galaxy A56", "cantidad": 1, "usd_unitario": 300, "usd_subtotal": 300}],
        "total_usd": 300,
    }).execute()
    monkeypatch.setattr(appmod.entregas, "ahora_argentina", lambda: __import__("datetime").datetime(2026, 8, 24, 10, 0, tzinfo=appmod.entregas.ZONA_HORARIA))

    panel = c.get("/admin/clientes").text
    assert '<span class="piso-depto">Piso 3 · Depto B</span>' in panel
    assert 'data-piso="3" data-depto="B"' in panel
    assert 'id="piso-entrega-admin"' in panel and 'id="depto-entrega-admin"' in panel
    # El link a Maps usa solo la calle: el piso/depto confundiría la búsqueda.
    assert "Piso+3" not in panel

    r = c.put("/admin/pedidos/con-depto/direccion", json={
        "direccion_entrega": "Av. Colón 123, Córdoba", "piso_entrega": "", "depto_entrega": "C",
    })
    assert r.status_code == 200
    fila = fake.table("pedidos").select("*").eq("id", "con-depto").execute().data[0]
    assert (fila["piso_entrega"], fila["depto_entrega"]) == (None, "C")


def test_descuento_reservado_se_consume_recien_al_enviar_el_recibo(monkeypatch):
    # Regla de oro: el premio se le resta al cliente cuando sale el recibo.
    c = _cliente_logueado(monkeypatch)
    fake = appmod.get_client()
    cliente = fake.table("clientes").select("*").eq("email", "juan@x.com").execute().data[0]
    fake.table("clientes").update({
        "sellos_fidelidad": 5, "fidelidad_ultimo_codigo": "TTRA-PREMIO01",
    }).eq("id", cliente["id"]).execute()
    fake.table("pedidos").insert({
        "id": "pedido-con-premio", "cliente_id": cliente["id"], "productos": ["iPhone 13"],
        "fecha_entrega": "2026-08-24",
        "detalle": [{"nombre": "iPhone 13", "color": "Negro", "cantidad": 1, "usd_unitario": 500, "usd_subtotal": 500}],
        "total_usd": 480, "descuento_usd": 20,
    }).execute()
    fake.table("codigos_descuento").insert({
        "cliente_id": cliente["id"], "code": "TTRA-PREMIO01", "productos": [],
        "descuento_usd": 20, "tope_total_usd": 20, "activo": True,
        "reservado_pedido_id": "pedido-con-premio",
    }).execute()
    monkeypatch.setattr(appmod, "enviar_email", lambda *args: None)

    r = c.post("/admin/pedidos/pedido-con-premio/recibo")

    assert r.status_code == 200
    codigo = fake.table("codigos_descuento").select("*").eq("code", "TTRA-PREMIO01").execute().data[0]
    assert codigo["usado_en"]
    actualizado = fake.table("clientes").select("*").eq("id", cliente["id"]).execute().data[0]
    # Se cerró el premio (vuelve a 0) y estos US$480 cuentan para la tarjeta nueva.
    assert actualizado["fidelidad_ultimo_codigo"] is None
    assert actualizado["sellos_fidelidad"] == 0
    assert actualizado["fidelidad_resto_usd"] == 480


def test_admin_muestra_cada_item_y_el_descuento_como_renglones(monkeypatch):
    c = _cliente_logueado(monkeypatch)
    fake = appmod.get_client()
    cliente = fake.table("clientes").select("*").eq("email", "juan@x.com").execute().data[0]
    fake.table("pedidos").insert({
        "id": "con-cupon", "cliente_id": cliente["id"], "productos": ["iPhone 15"],
        "fecha_entrega": "2026-08-20", "recibo_id": "TTRA-CUPON001",
        "recibo_enviado_en": "2026-08-20T15:00:00+00:00",
        "detalle": [{"nombre": "iPhone 15", "color": "Negro", "cantidad": 1,
                     "usd_unitario": 500, "usd_subtotal": 500, "proveedor": "az"}],
        "descuento_usd": 20, "total_usd": 480,
    }).execute()

    r = c.get("/admin/clientes?fecha_pedidos=2026-08-20")

    assert "iPhone 15 · Negro × 1" in r.text
    assert "U$D 500" in r.text
    assert "Descuento por cupón (sellos, referidos o mailing)" in r.text
    assert "−U$D 20" in r.text
    assert "Total con descuentos" in r.text
    assert "U$D 480" in r.text
