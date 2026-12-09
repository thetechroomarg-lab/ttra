import json

import pytest

from web import instructivos, mail_pedido


def _d(*nombres):
    return [{"nombre": n, "cantidad": 1} for n in nombres]


def _catalogo():
    return json.loads(instructivos.PRODUCTOS_PATH.read_text(encoding="utf-8"))


def _de(categoria, excluir=("cargador",)):
    return next(p["nombre"] for p in _catalogo()
                if p["categoria"] == categoria and not any(x in p["nombre"].lower() for x in excluir))


IPHONE, MOTO = _de("Apple - iPhone"), _de("Motorola")


@pytest.mark.parametrize("nombres, esperado", [
    ([IPHONE], ["iphone", "general"]),
    ([MOTO], ["android", "general"]),
    (["MacBook Air M5 13 pulgadas – 16GB RAM / 512GB SSD"], ["macbook", "general"]),
    (["MacMini M6 12CPU12GPU 256GB 16GB"], ["macbook", "general"]),
    (["Notebook Lenovo IdeaPad 1 15.6 Core i5"], ["notebook", "general"]),
    (["Cecotec Cecofry Fantastik Inox 6500"], ["electro", "general"]),
    ([IPHONE, IPHONE, "Cecotec Cecofry Fantastik Inox 6500"], ["iphone", "electro", "general"]),
    ([IPHONE, MOTO], ["iphone", "android", "general"]),
    ([_de("Apple - AirPods")], ["general"]),
    (["Parlante JBL Flip 7"], ["general"]),
    (["Cargador Original en caja MacBook 67W USB C Enchufe Argentino"], ["general"]),
    (["Xtrem Mochila Notebook Xtrem Force 15.6''"], ["general"]),
    (["Algo que no existe en el catálogo"], ["general"]),
    ([], []),
])
def test_elige_el_instructivo_segun_lo_comprado(nombres, esperado):
    assert instructivos.para_detalle(_d(*nombres)) == esperado


def test_todo_producto_del_catalogo_recibe_el_de_buen_uso():
    for p in _catalogo():
        assert "general" in instructivos.para_detalle(_d(p["nombre"])), p["nombre"]


def test_reconoce_el_producto_aunque_el_nombre_traiga_color_o_no_este_en_el_catalogo():
    assert instructivos.para_detalle(_d(IPHONE + " - Naranja")) == ["iphone", "general"]
    assert instructivos.para_detalle(_d("iPhone 17 Pro Max 256GB - Naranja")) == ["iphone", "general"]
    assert instructivos.para_detalle(_d("MacBook Pro 14 M9 Max")) == ["macbook", "general"]


def test_cada_producto_del_catalogo_cae_en_el_instructivo_de_su_categoria():
    esperado = {"Apple - iPhone": "iphone", "Apple - iPhone Usado": "iphone", "Electro": "electro",
                "Motorola": "android", "Realme": "android"}
    for p in _catalogo():
        if p["categoria"] in esperado and "cargador" not in p["nombre"].lower():
            assert esperado[p["categoria"]] in instructivos.para_detalle(_d(p["nombre"])), p["nombre"]


def test_los_iphone_no_reciben_el_de_android_ni_al_reves():
    for p in _catalogo():
        slugs = instructivos.para_detalle(_d(p["nombre"]))
        if p["categoria"] == "Apple - iPhone":
            assert "android" not in slugs
        if p["categoria"] in ("Motorola", "Samsung", "Xiaomi") and "iphone" in slugs:
            raise AssertionError(p["nombre"])


def test_toda_notebook_del_catalogo_recibe_el_instructivo():
    notebooks = [p for p in _catalogo() if p["categoria"] == "Notebook" and "mochila" not in p["nombre"].lower()
                 and "tablet" not in p["nombre"].lower()]
    assert notebooks
    for p in notebooks:
        assert "notebook" in instructivos.para_detalle(_d(p["nombre"])), p["nombre"]


def test_los_pdf_existen_y_son_pdf():
    for slug, (archivo, _, _) in instructivos.INSTRUCTIVOS.items():
        contenido = (instructivos.CARPETA / f"{slug}.pdf").read_bytes()
        assert contenido.startswith(b"%PDF"), slug
        assert archivo.endswith(".pdf")


def test_todos_los_instructivos_piden_conservar_el_embalaje_original_completo():
    generador = pytest.importorskip("scripts.generar_instructivos")
    for slug in instructivos.INSTRUCTIVOS:
        assert "embalaje original completo" in generador.html_documento(slug), slug


def test_adjuntos_con_el_nombre_de_archivo_para_el_cliente():
    adjuntos = instructivos.adjuntos(["iphone", "general"])
    assert [a["filename"] for a in adjuntos] == [
        "TTRA-Instructivo-Pasar-a-tu-iPhone-nuevo.pdf", "TTRA-Instructivo-Cuida-lo-que-compraste.pdf"]
    assert all(a["content"].startswith(b"%PDF") for a in adjuntos)


def test_si_falta_el_pdf_no_se_promete_en_el_mail(monkeypatch, tmp_path):
    monkeypatch.setattr(instructivos, "CARPETA", tmp_path)
    assert instructivos.para_detalle(_d(IPHONE)) == []
    html = mail_pedido.html_pedido_confirmado({"nombre": "Ana"}, {"id": "x", "detalle": _d(IPHONE)})
    assert "Instructivos" not in html


def test_el_mail_lista_los_instructivos_adjuntos():
    html = mail_pedido.html_pedido_confirmado({"nombre": "Ana"}, {"id": "x", "detalle": _d(IPHONE)})
    assert "Instructivos:" in html and "Pasar a tu iPhone nuevo" in html and "Cuidá lo que compraste" in html
    assert "Te adjunté estos PDF" in html


def test_un_pedido_sin_nada_especifico_lleva_solo_el_de_buen_uso():
    html = mail_pedido.html_pedido_confirmado({"nombre": "Ana"}, {"id": "x", "detalle": _d("Algo que no existe")})
    assert "Te adjunté este PDF" in html and "Cuidá lo que compraste" in html
    assert "Pasar a tu" not in html
