"""Arma las imágenes del merchandising (web/static/merch-images) a partir de las fotos de estudio.

    .venv/bin/python scripts/merch_imagenes.py <carpeta-estudio> <foto-remera>

Recorta el sujeto con Vision (macOS, scripts/recortar_fondo.swift), lo encuadra igual que el resto del
catálogo (caja + 6 % de aire, cuadrado) y escribe la versión web (640 px) y la zoom (1100 px) en
web/static/merch-images/, con su index.json. Va en carpeta propia, separada de catalog-images: las
actualizaciones del catálogo no la tocan.

En <carpeta-estudio> esperan: pad-*.png, llavero-verde-*.png, llavero-azul-*.png, abanico-*.png.
La remera es la foto del modelo: se recorta su silueta y solo se le corrige luz y nitidez (sin retocar a la persona).
"""
import glob
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageEnhance, ImageOps

RAIZ = Path(__file__).resolve().parent.parent
DESTINO = RAIZ / "web" / "static" / "merch-images"
LADO_WEB, LADO_ZOOM = 640, 1100

# (archivo de salida, nombre del producto, variante, patrón de la imagen de estudio)
PRODUCTOS = [
    ("pad", "Pad para mouse The Tech Room Arg 20x20", "Negro", "pad-*.png"),
    ("llavero-verde", "Llavero The Tech Room Arg 3D", "Verde", "llavero-verde-*.png"),
    ("llavero-azul", "Llavero The Tech Room Arg 3D", "Azul", "llavero-azul-*.png"),
    ("abanico", "Abanico The Tech Room Arg", "Negro", "abanico-*.png"),
]
TALLES = ("S", "M", "L", "XL", "XXL")
REMERA = ("remera", "Remera The Tech Room Arg 100% Algodón Peinado")


def recortar(origen_png, tmp):
    entrada, salida = tmp / "in", tmp / "out"
    entrada.mkdir(exist_ok=True)
    nombre = origen_png.stem + ".png"
    Image.open(origen_png).convert("RGB").save(entrada / nombre)
    exe = tmp / "recortar"
    if not exe.exists():
        subprocess.run(["swiftc", "-O", str(RAIZ / "scripts" / "recortar_fondo.swift"), "-o", str(exe)], check=True)
    out = subprocess.run([str(exe), str(entrada), str(salida)], check=True, capture_output=True, text=True).stdout
    if "OK" not in out:
        raise SystemExit(f"Vision no encontró el producto en {origen_png.name}: {out.strip()}")
    (entrada / nombre).unlink()
    return Image.open(salida / nombre).convert("RGBA")


def normalizar(im):
    caja = im.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
    im = im.crop(caja)
    lado = max(im.size)
    aire = int(lado * 0.06)
    lienzo = Image.new("RGBA", (lado + 2 * aire,) * 2, (0, 0, 0, 0))
    lienzo.paste(im, ((lienzo.width - im.width) // 2, (lienzo.height - im.height) // 2))
    return lienzo


def guardar(im, archivo):
    (DESTINO / "zoom").mkdir(parents=True, exist_ok=True)
    web = im.copy()
    web.thumbnail((LADO_WEB, LADO_WEB), Image.LANCZOS)
    web.save(DESTINO / f"{archivo}.webp", "WEBP", quality=84, method=4)
    zoom = im.copy()
    zoom.thumbnail((LADO_ZOOM, LADO_ZOOM), Image.LANCZOS)
    zoom.save(DESTINO / "zoom" / f"{archivo}.webp", "WEBP", quality=82, method=4)


def main(carpeta_estudio, foto_remera):
    tmp = Path(tempfile.mkdtemp(prefix="merch-"))
    indice = {}
    for archivo, nombre, variante, patron in PRODUCTOS:
        origen = Path(sorted(glob.glob(str(Path(carpeta_estudio) / patron)))[0])
        guardar(normalizar(recortar(origen, tmp)), archivo)
        indice.setdefault(nombre, []).append({"color": variante, "src": f"/merch-images/{archivo}.webp", "fija": True})
    # Remera: silueta del modelo con luz y nitidez corregidas (sin tocar rasgos).
    base = Image.open(foto_remera).convert("RGB")
    base = ImageOps.autocontrast(base, cutoff=0.4)
    base = ImageEnhance.Contrast(base).enhance(1.05)
    base = ImageEnhance.Sharpness(base).enhance(1.25)
    mejorada = tmp / "remera-mejorada.png"
    base.save(mejorada)
    guardar(normalizar(recortar(mejorada, tmp)), REMERA[0])
    # La remera elige talle (va en "color"): la misma foto sirve para todos.
    indice[REMERA[1]] = [{"color": t, "src": f"/merch-images/{REMERA[0]}.webp", "fija": True} for t in TALLES]
    (DESTINO / "index.json").write_text(json.dumps(indice, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("listo:", ", ".join(sorted(p.name for p in DESTINO.glob("*.webp"))))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
