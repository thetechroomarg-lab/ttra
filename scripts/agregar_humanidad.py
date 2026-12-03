"""Suma fotos nuevas a la humanidad del Black Hole (web/static/humanidad).

    .venv/bin/python scripts/agregar_humanidad.py buscar  <carpeta-trabajo>   # busca y baja candidatas
    .venv/bin/python scripts/agregar_humanidad.py cortar  <carpeta-trabajo>   # recorte con visión local (macOS)
    .venv/bin/python scripts/agregar_humanidad.py sumar   <carpeta-trabajo>   # las pasa a web/static/humanidad

Solo entran archivos de Wikimedia Commons con licencia libre (dominio público, CC0, CC BY, CC BY-SA); cada
una queda acreditada en creditos.json. A todas se les hace el recorte del sujeto (Vision, igual que a las
anteriores) para el efecto 3D del tesseract: las que no tienen un sujeto claro se descartan.
"""
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import httpx
from PIL import Image

RAIZ = Path(__file__).resolve().parent.parent
DESTINO = RAIZ / "web" / "static" / "humanidad"
API = "https://commons.wikimedia.org/w/api.php"
UA = {"User-Agent": "catalogo-humanidad/1.0 (script de curaduria de imagenes libres)"}
LICENCIAS_OK = re.compile(r"^(public domain|cc0|cc by(?!-n)|cc-by(?!-n)|pd\b|no restrictions)", re.I)
LADO_MAX = 960
ANCHO_CORTE = 512
MIN_ANCHO, MIN_ALTO = 700, 600

# Temas pedidos: la bomba atómica, la religión, las imágenes santas y los ángeles (su forma "verdadera":
# serafines, querubines, ofanim) además de gente de todo el mundo.
BUSQUEDAS = [
    # bomba atómica
    "Trinity test fireball", "Hiroshima atomic bomb mushroom cloud", "Nagasaki atomic bomb cloud",
    "Operation Crossroads Baker explosion", "Castle Bravo nuclear test", "Hiroshima after the bombing ruins",
    "Genbaku Dome Hiroshima", "Peace Statue Nagasaki", "nuclear test mushroom cloud Nevada", "atomic bomb survivors Hiroshima",
    "Fat Man Little Boy bomb", "Operation Upshot Knothole",
    # religión
    "Buddhist monks praying", "Hindu pilgrims Ganges", "Hajj pilgrims Kaaba", "Kumbh Mela sadhus", "Orthodox priest liturgy",
    "Catholic procession Holy Week", "Western Wall prayer Jerusalem", "whirling dervish Sufi", "Shinto shrine priest",
    "Buddha statue temple devotee", "Tibetan monk", "Sikh Golden Temple pilgrims", "church mass congregation", "mosque prayer congregation",
    # imágenes santas
    "Byzantine icon Christ Pantocrator", "icon Virgin Mary Theotokos", "Creation of Adam Michelangelo", "stained glass saint window",
    "Last Supper painting", "Madonna and Child painting", "Our Lady of Guadalupe", "Saint Francis painting", "Pieta sculpture",
    "Crucifixion painting", "Buddha thangka painting", "icon Saint George", "Nativity painting",
    # ángeles
    "seraphim painting", "cherubim angel painting", "Ophanim Ezekiel vision wheels", "Archangel Michael painting", "Gustave Dore angel",
    "William Blake angels", "Jacob's Ladder angels", "Annunciation Archangel Gabriel", "Dore Paradiso Dante angels", "Ezekiel vision four living creatures",
    "angel fresco ceiling", "fallen angel painting",
]


def _get(cliente, params, intentos=7):
    for i in range(intentos):
        r = cliente.get(API, params=params, headers=UA, timeout=30)
        if r.status_code == 429:
            time.sleep(12 * (i + 1))
            continue
        r.raise_for_status()
        return r.json()
    raise RuntimeError("Commons rate-limit")


def _limpio(valor):
    return re.sub(r"<[^>]+>", "", valor or "").strip()


def buscar(trabajo):
    trabajo.mkdir(parents=True, exist_ok=True)
    existentes = {x["titulo"] for x in json.loads((DESTINO / "creditos.json").read_text(encoding="utf-8"))}
    vistos = set()
    candidatas = []
    with httpx.Client(follow_redirects=True) as c:
        for q in BUSQUEDAS:
            datos = _get(c, {
                "action": "query", "format": "json", "generator": "search", "gsrsearch": f"{q} filetype:bitmap",
                "gsrnamespace": 6, "gsrlimit": 12, "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata",
                "iiurlwidth": 1200,
            })
            n = 0
            for pag in (datos.get("query", {}).get("pages") or {}).values():
                ii = (pag.get("imageinfo") or [{}])[0]
                meta = ii.get("extmetadata") or {}
                lic = _limpio((meta.get("LicenseShortName") or {}).get("value"))
                titulo = pag["title"].removeprefix("File:")
                if (ii.get("mime") != "image/jpeg" or ii.get("width", 0) < MIN_ANCHO or ii.get("height", 0) < MIN_ALTO
                        or not LICENCIAS_OK.match(lic) or titulo in existentes or titulo in vistos):
                    continue
                vistos.add(titulo)
                n += 1
                candidatas.append({
                    "titulo": titulo, "licencia": lic, "autor": _limpio((meta.get("Artist") or {}).get("value"))[:160],
                    "fuente": ii.get("descriptionurl"), "url": ii.get("thumburl") or ii["url"], "tema": q,
                })
            print(f"{q}: +{n}")
            time.sleep(2.5)
    (trabajo / "candidatas.json").write_text(json.dumps(candidatas, ensure_ascii=False, indent=1), encoding="utf-8")
    print("candidatas:", len(candidatas))
    originales = trabajo / "originales"
    originales.mkdir(exist_ok=True)
    with httpx.Client(follow_redirects=True) as c:
        for i, cand in enumerate(candidatas, start=1):
            destino = originales / f"{i:03d}.jpg"
            cand["id"] = f"{i:03d}"
            if destino.exists():
                continue
            for intento in range(4):
                r = c.get(cand["url"], headers=UA, timeout=60)
                if r.status_code == 429:
                    time.sleep(10 * (intento + 1))
                    continue
                break
            if r.status_code != 200:
                print("falló", cand["titulo"], r.status_code)
                continue
            destino.write_bytes(r.content)
            time.sleep(1.2)
    (trabajo / "candidatas.json").write_text(json.dumps(candidatas, ensure_ascii=False, indent=1), encoding="utf-8")


def cortar(trabajo):
    entrada, salida = trabajo / "png", trabajo / "recortes"
    entrada.mkdir(exist_ok=True)
    for jpg in sorted((trabajo / "originales").glob("*.jpg")):
        destino = entrada / f"{jpg.stem}.png"
        if destino.exists():
            continue
        with Image.open(jpg) as im:
            im = im.convert("RGB")
            im.thumbnail((LADO_MAX, LADO_MAX))
            im.save(destino)
    subprocess.run(["swift", str(RAIZ / "scripts" / "recortar_fondo.swift"), str(entrada), str(salida)], check=True)


def _cobertura(png):
    with Image.open(png) as im:
        alfa = im.convert("RGBA").getchannel("A").resize((64, 64))
    datos = list(alfa.getdata())
    return sum(1 for v in datos if v > 128) / len(datos)


def sumar(trabajo):
    cands = {c["id"]: c for c in json.loads((trabajo / "candidatas.json").read_text(encoding="utf-8"))}
    creditos = json.loads((DESTINO / "creditos.json").read_text(encoding="utf-8"))
    siguiente = max(int(Path(x["archivo"]).stem) for x in creditos) + 1
    (DESTINO / "cortes").mkdir(exist_ok=True)
    sumadas = 0
    for png in sorted((trabajo / "recortes").glob("*.png")):
        cand = cands.get(png.stem)
        original = trabajo / "originales" / f"{png.stem}.jpg"
        cob = _cobertura(png)
        # Sin sujeto claro (casi nada o casi todo recortado) no sirve para el efecto 3D.
        if not cand or not original.exists() or not (0.06 <= cob <= 0.85):
            print("descartada", png.stem, round(cob, 2), cand and cand["titulo"])
            continue
        nombre = f"{siguiente:03d}"
        with Image.open(original) as im:
            im = im.convert("RGB")
            im.thumbnail((LADO_MAX, LADO_MAX))
            im.save(DESTINO / f"{nombre}.jpg", quality=82, optimize=True)
        subprocess.run(["cwebp", "-quiet", "-q", "80", "-alpha_q", "90", "-resize", str(ANCHO_CORTE), "0",
                        str(png), "-o", str(DESTINO / "cortes" / f"{nombre}.webp")], check=True)
        creditos.append({
            "archivo": f"{nombre}.jpg", "titulo": cand["titulo"], "licencia": cand["licencia"],
            "autor": cand["autor"], "fuente": cand["fuente"], "corte": f"cortes/{nombre}.webp",
        })
        siguiente += 1
        sumadas += 1
    (DESTINO / "creditos.json").write_text(json.dumps(creditos, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("sumadas:", sumadas)


if __name__ == "__main__":
    accion, carpeta = sys.argv[1], Path(sys.argv[2])
    {"buscar": buscar, "cortar": cortar, "sumar": sumar}[accion](carpeta)
