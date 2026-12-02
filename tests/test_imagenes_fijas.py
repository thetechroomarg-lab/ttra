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
