"""Asigna a un producto una imagen real y la deja FIJA (el export de imágenes no la pisa).

Flujo para un producto nuevo (o con imagen equivocada):
  1. Buscar en Google el nombre EXACTO del producto y elegir una foto limpia (fondo liso, producto entero).
  2. python scripts/imagen_producto.py "NOMBRE EXACTO" --url https://...jpg [--color Negro]
     (o --archivo ruta/local.png; si el archivo ya tiene transparencia no se recorta)
  3. El script recorta el producto con Vision (macOS), lo encuadra igual que el resto, escribe la versión web
     (640 px) y la zoom (1100 px), la marca "fija" en index.json y actualiza el banco.
  4. Mirar el resultado (se imprime la ruta) y correr scripts/verificar_mapeo_imagenes.py.

Uso:
  python scripts/imagen_producto.py "NOMBRE" (--url URL | --archivo RUTA) [--color COLOR]
"""
import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

from PIL import Image

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "scripts"))
from generar_zoom_imagenes import LADO, normalizar, tiene_alpha  # noqa: E402

WEB = RAIZ / "web/static/catalog-images"
ORIGINALES = RAIZ / "catalogo-imagenes-originales"
BANCO = ORIGINALES / "banco.json"
INDEX = WEB / "index.json"
LADO_WEB = 640


def descargar(url, destino):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        datos = r.read()
    destino.write_bytes(datos)
    return destino


def recortar_con_vision(origen):
    """Recorta el sujeto principal con Vision (scripts/recortar_fondo.swift). Devuelve un PNG con transparencia."""
    tmp = Path(tempfile.mkdtemp(prefix="imagen-producto-"))
    (tmp / "in").mkdir()
    im = Image.open(origen)
    im.load()
    im.convert("RGB").save(tmp / "in" / "x.png")
    exe = tmp / "recortar"
    subprocess.run(["swiftc", "-O", str(RAIZ / "scripts/recortar_fondo.swift"), "-o", str(exe)], check=True)
    out = subprocess.run([str(exe), str(tmp / "in"), str(tmp / "out")], check=True, capture_output=True, text=True).stdout
    if "OK" not in out:
        raise SystemExit(f"Vision no encontró un producto en la imagen ({out.strip()}). Probá con otra foto.")
    return tmp / "out" / "x.png"


def fijar(nombre, color, origen):
    """Deja `origen` como imagen fija de (nombre, color). Devuelve el nombre del archivo web."""
    im = Image.open(origen)
    im.load()
    png = origen if tiene_alpha(im) else recortar_con_vision(origen)
    final = normalizar(Image.open(png))
    id_ = hashlib.sha1(f"{nombre}|{color}|{origen.name}".encode()).hexdigest()[:16]
    archivo = f"{id_}.webp"
    ORIGINALES.mkdir(exist_ok=True)
    final.save(ORIGINALES / archivo, "WEBP", lossless=True)
    web = final.copy()
    web.thumbnail((LADO_WEB, LADO_WEB), Image.LANCZOS)
    web.save(WEB / archivo, "WEBP", quality=82, method=4)
    zoom = final.copy()
    zoom.thumbnail((LADO, LADO), Image.LANCZOS)
    (WEB / "zoom").mkdir(exist_ok=True)
    zoom.save(WEB / "zoom" / archivo, "WEBP", quality=80, method=4)

    index = json.loads(INDEX.read_text())
    variantes = [v for v in index.get(nombre, []) if v.get("color") != color]
    variantes.append({"color": color, "src": "/catalog-images/" + archivo, "fija": True})
    index[nombre] = variantes
    INDEX.write_text(json.dumps(index, ensure_ascii=False, separators=(",", ":")))

    banco = json.loads(BANCO.read_text()) if BANCO.exists() else {"version": 1, "imagenes": {}, "mapeo": []}
    banco["mapeo"] = [r for r in banco["mapeo"] if not (r["nombre"] == nombre and r.get("color") == color)]
    banco["mapeo"].append({"nombre": nombre, "color": color, "imagen": archivo})
    banco["imagenes"][archivo] = {"original": f"catalogo-imagenes-originales/{archivo}", "zoom": f"web/static/catalog-images/zoom/{archivo}"}
    banco["mapeo"].sort(key=lambda r: (r["imagen"], r["nombre"], r.get("color") or ""))
    banco["imagenes"] = dict(sorted(banco["imagenes"].items()))
    BANCO.write_text(json.dumps(banco, ensure_ascii=False, indent=1))
    return archivo


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("nombre")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--url")
    g.add_argument("--archivo")
    ap.add_argument("--color")
    a = ap.parse_args()
    if a.url:
        origen = descargar(a.url, Path(tempfile.mkdtemp(prefix="imagen-producto-dl-")) / "foto")
    else:
        origen = Path(a.archivo).resolve()
    archivo = fijar(a.nombre, a.color, origen)
    print(f"OK {a.nombre} [{a.color}] -> /catalog-images/{archivo}")


if __name__ == "__main__":
    main()
