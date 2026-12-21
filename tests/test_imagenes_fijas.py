"""Las imágenes corregidas a mano ("fija") sobreviven a cualquier regeneración del índice."""
import importlib.util
import json
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
WEB = RAIZ / "web/static/catalog-images"


def _export():
    spec = importlib.util.spec_from_file_location("export_catalog_images", RAIZ / "scripts/export_catalog_images.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_export_no_pisa_imagen_fija():
    viejo = {"Aspiradora X": [{"color": None, "src": "/catalog-images/bien.webp", "fija": True}]}
    generado = {"Aspiradora X": [{"color": None, "src": "/catalog-images/celular.webp"}], "Otro": [{"color": None, "src": "/catalog-images/o.webp"}]}
    res = _export().fusionar_manuales(viejo, generado)
    assert res["Aspiradora X"] == [{"color": None, "src": "/catalog-images/bien.webp", "fija": True}]
    assert res["Otro"] == [{"color": None, "src": "/catalog-images/o.webp"}]


def test_fija_solo_reemplaza_su_color():
    viejo = {"P": [{"color": "Negro", "src": "/catalog-images/a.webp", "fija": True}]}
    generado = {"P": [{"color": "Negro", "src": "/catalog-images/mal.webp"}, {"color": "Blanco", "src": "/catalog-images/b.webp"}]}
    res = _export().fusionar_manuales(viejo, generado)
    assert [v["src"] for v in res["P"]] == ["/catalog-images/a.webp", "/catalog-images/b.webp"]


def test_cada_imagen_fija_tiene_archivo_y_zoom():
    index = json.loads((WEB / "index.json").read_text())
    for nombre, variantes in index.items():
        for v in variantes:
            if v.get("fija"):
                archivo = v["src"][len("/catalog-images/"):]
                assert (WEB / archivo).exists(), (nombre, archivo)
                assert (WEB / "zoom" / archivo).exists(), (nombre, archivo)


def test_reutilizaciones_por_color_sobreviven_exportacion():
    from PIL import Image

    index = json.loads((WEB / "index.json").read_text(encoding="utf-8"))
    banco = json.loads((RAIZ / "catalogo-imagenes-originales/banco.json").read_text(encoding="utf-8"))
    mapeo = {(r["nombre"], r["color"], r["imagen"]) for r in banco["mapeo"]}
    exportado = _export().fusionar_manuales(index, {})
    colores_a57 = ["Awesome Gray", "Awesome Icyblue", "Awesome Lilac", "Awesome Navy"]
    casos = {
        "A08 4GB 128GB con cargador": ["Dark Blue"],
        "XIAOMI POCO M7 128gb/8gb": ["Black", "Blue", "Silver"],
        "SAMSUNG A36 5g 128/8GB Dual": ["Awesome Black", "Awesome Lime", "Awesome White", "Awesome Lavender"],
        "SAMSUNG A57 5g 128/8GB Dual": colores_a57,
        "SAMSUNG A57 5g 512-12GB Dual": colores_a57,
        "A07 4GB 128GB caja con cargador": ["Black", "Green", "Light Violet"],
        "Xiaomi Mi 15T 5G 12GB 512GB s/cargador": ["Black", "Gray"],
        "Se 3ra Gen 40mm": [
            "Midnight", "Starlight", "midnight Aluminium Case with midnight Sport Band",
            "Starlight Aluminium Case with Starlight Sport Band",
        ],
        "Apple Fuente Apple Tipo C 20W": ["Blanco"],
    }
    originales = {(v["color"], v["src"]) for k, vs in index.items() if k not in casos for v in vs}
    for nombre, colores in casos.items():
        filas = exportado[nombre]
        assert {" ".join(v["color"].split()) for v in filas if v["color"]} == set(colores)
        assert [v["src"] for v in filas if v["color"] is None] == [filas[0]["src"]]
        for v in filas:
            if v["color"]:
                assert (" ".join(v["color"].split()), v["src"]) in originales
        for v in filas:
            archivo = v["src"].removeprefix("/catalog-images/")
            assert (nombre, v["color"], archivo) in mapeo
            for carpeta in (WEB, WEB / "zoom"):
                with Image.open(carpeta / archivo) as im:
                    im.load()
                    assert im.getchannel("A").getextrema()[0] < 250
                    assert max(im.size) == 640 if carpeta == WEB else 640 < max(im.size) <= 1100
    assert exportado["SAMSUNG A57 5g 128/8GB Dual"] == exportado["SAMSUNG A57 5g 512-12GB Dual"]


def test_series_s_digital_solo_como_referencia_sin_color():
    from PIL import Image

    nombre = "Xbox Series S 512GB SSD DIGITAL"
    index = json.loads((WEB / "index.json").read_text(encoding="utf-8"))
    archivo = "xbox-series-s-512gb.webp"
    filas = _export().fusionar_manuales(index, {})[nombre]
    assert filas == [{"color": None, "src": "/catalog-images/" + archivo, "fija": True}]
    for carpeta, lado in ((WEB, 640), (WEB / "zoom", 1100)):
        with Image.open(carpeta / archivo) as im:
            assert im.size == (lado, lado)
            assert im.getchannel("A").getextrema() == (0, 255)
    assert all(v["src"] != filas[0]["src"] for k, vs in index.items() if "Series X" in k for v in vs)


def test_lote_2112_originales_indice_y_zoom():
    from PIL import Image

    raiz_banco = RAIZ / "catalogo-imagenes-originales"
    banco = json.loads((raiz_banco / "banco.json").read_text(encoding="utf-8"))
    index = json.loads((WEB / "index.json").read_text(encoding="utf-8"))
    fijas = _export().fusionar_manuales(index, {})
    ids = """
        lenovo-legion-5i-15irx10 jbl-partybox-720 jbl-xtreme-5 xbox-series-x-digital
        xbox-series-s-512gb acer-notebook-5825u mini-camera-infantil-verde
        malla-band-9-active-v2 malla-band-8-9-10 xiaomi-mijia-air-pump-2d
        haylou-flowbuds-n50 lenovo-lp40-pro noax-a7-kit-2 zenei-carry-on
        skmei-1123 skmei-1251 skmei-1389 skmei-9185
    """.split()
    for asset in ids:
        archivo = asset + ".webp"
        meta = banco["imagenes"][archivo]
        original = RAIZ / meta["original"]
        assert original == raiz_banco / (asset + ".png")
        assert RAIZ / meta["zoom"] == WEB / "zoom" / archivo
        with Image.open(original) as im:
            assert im.format == "PNG" and min(im.size) >= 1100
            assert im.getchannel("A").getextrema() == (0, 255)
        for carpeta, lado in ((WEB, 640), (WEB / "zoom", 1100)):
            with Image.open(carpeta / archivo) as im:
                assert im.format == "WEBP" and im.size == (lado, lado)
                assert im.getchannel("A").getextrema() == (0, 255)
        filas = [r for r in banco["mapeo"] if r["imagen"] == archivo]
        assert any(r["color"] is None for r in filas)
        for r in filas:
            assert any(v["color"] == r["color"] and v["src"] == "/catalog-images/" + archivo
                       for v in fijas[r["nombre"]])
