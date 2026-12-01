"""Hornea los fondos desenfocados de /trabajo (solo desktop).

    .venv/bin/python scripts/generar_fondos_trabajo.py <carpeta-originales> web/static/trabajo-fondos

Lee los originales pexels-<id>.jpg de la carpeta, los achica a 1600 px de ancho, les aplica el
desenfoque ya cocinado en la imagen (el navegador nunca corre un filtro en vivo sobre fotos grandes)
y escribe los 10 WebP. No descarga nada: los originales se bajan a mano y no se versionan.
"""
import os
import sys

from PIL import Image, ImageEnhance, ImageFilter

# (id de Pexels, nombre del archivo), en el orden en que rota el fondo.
FOTOS = (
    ("10407684", "refineria-noche"),
    ("32399141", "refineria-crepusculo"),
    ("36566099", "torres-alta-tension"),
    ("3730670", "siderurgia"),
    ("12706241", "deposito"),
    ("36652842", "puerto"),
    ("32550092", "supermercado"),
    ("5483233", "oficina"),
    ("2714630", "silos-agro"),
    ("19660456", "gruas-obra"),
)
ANCHO = 1600
# Única perilla para graduar cuánto se desenfocan las fotos (radio del desenfoque gaussiano, en píxeles a 1600 px de ancho):
# más chico = escena más reconocible, más grande = más abstracta. El desenfoque queda cocinado en el archivo.
RADIO_BLUR = 6
CALIDAD_WEBP = 75
SATURACION = 1.08


def hornear(origen, salida):
    os.makedirs(salida, exist_ok=True)
    total = 0
    for n, (id_foto, nombre) in enumerate(FOTOS, 1):
        im = Image.open(os.path.join(origen, f"pexels-{id_foto}.jpg")).convert("RGB")
        alto = round(im.height * ANCHO / im.width)
        im = im.resize((ANCHO, alto), Image.LANCZOS).filter(ImageFilter.GaussianBlur(radius=RADIO_BLUR))
        im = ImageEnhance.Color(im).enhance(SATURACION)
        ruta = os.path.join(salida, f"fondo-{n:02d}-{nombre}.webp")
        im.save(ruta, "WEBP", quality=CALIDAD_WEBP, method=6)
        peso = os.path.getsize(ruta)
        total += peso
        print(f"{os.path.basename(ruta)}  {im.size[0]}x{im.size[1]}  {peso / 1024:.1f} KB")
    print(f"total {total / 1024:.1f} KB")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("uso: generar_fondos_trabajo.py <carpeta-originales> <carpeta-salida>")
    hornear(sys.argv[1], sys.argv[2])
