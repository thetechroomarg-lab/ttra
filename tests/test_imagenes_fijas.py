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


def test_alias_catalogo_1812():
    from PIL import Image

    index = json.loads((WEB / "index.json").read_text(encoding="utf-8"))
    casos = {
        "A08 4GB 128GB con cargador": ("SAMSUNG A08 128/4GB Dual s/cargador", "Dark Blue"),
        "SAMSUNG A36 5g 128/8GB Dual": ("SAMSUNG A36 5G 8GB 128GB", "Awesome Black"),
        "SAMSUNG A57 5g 128/8GB Dual": ("SAMSUNG A57 5g 8GB 128GB Dual", "Awesome Gray"),
        "SAMSUNG A57 5g 512-12GB Dual": ("Samsung A57 5G 12GB 512GB", "Navy"),
        "XIAOMI POCO M7 128gb/8gb": ("POCO M7 8GB 256GB", "Blue"),
        "A07 4GB 128GB caja con cargador": ("SAMSUNG A07 4GB 128GB con cargador", "Green"),
        "Xiaomi Mi 15T 5G 12GB 512GB s/cargador": ("Xiaomi Mi 15T 5G 12GB 512GB", "Black"),
        "Se 3ra Gen 40mm": ("Apple Watch Se 3ra Gen 40mm", "Midnight"),
        "Apple Fuente Apple Tipo C 20W": ("CARGADOR APPLE 20w ORIGINAL TIPO C", "Blanco"),
    }
    reconstruido = {k: v for k, v in index.items() if k not in casos}
    _export().completar_alias(reconstruido)
    assert reconstruido == index
    for alias, (modelo, color) in casos.items():
        originales = {(v["color"], v["src"]) for v in index[modelo]}
        variantes = index[alias]
        assert any(v["color"] == color for v in variantes)
        assert {(v["color"], v["src"]) for v in variantes if v["color"]} == originales
        assert [v["src"] for v in variantes if v["color"] is None] == [index[modelo][0]["src"]]
        for v in variantes:
            archivo = v["src"].removeprefix("/catalog-images/")
            for carpeta in (WEB, WEB / "zoom"):
                with Image.open(carpeta / archivo) as im:
                    im.load()
                    if carpeta == WEB:
                        assert im.getchannel("A").getextrema()[0] < 250


def test_alias_respeta_asignaciones_propias_y_no_inventa_colores():
    alias = "A08 4GB 128GB con cargador"
    modelo = "SAMSUNG A08 128/4GB Dual s/cargador"
    propia = {"color": "Dark Blue", "src": "/catalog-images/propia.webp", "fija": True}
    index = {alias: [propia], modelo: [{"color": "Dark Blue", "src": "/catalog-images/otra.webp"}]}
    export = _export()
    export.completar_alias(index)
    export.completar_alias(index)
    assert index[alias] == [propia, {"color": None, "src": propia["src"]}]
    assert set(index) == {alias, modelo}
