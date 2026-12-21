"""Export exact product/color mappings and web-sized assets, preserving source originals."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


# Nombres exactos de proveedores del 18/12. Solo cambia la presentaci?n
# comercial o la memoria. No normalizar globalmente modelos, tama?os ni colores.
ALIAS = {
    "A08 4GB 128GB con cargador": "SAMSUNG A08 128/4GB Dual s/cargador",
    "SAMSUNG A36 5g 128/8GB Dual": "SAMSUNG A36 5G 8GB 128GB",
    "SAMSUNG A57 5g 128/8GB Dual": "SAMSUNG A57 5g 8GB 128GB Dual",
    "SAMSUNG A57 5g 512-12GB Dual": "Samsung A57 5G 12GB 512GB",
    "XIAOMI POCO M7 128gb/8gb": "POCO M7 8GB 256GB",
    "A07 4GB 128GB caja con cargador": "SAMSUNG A07 4GB 128GB con cargador",
    "Xiaomi Mi 15T 5G 12GB 512GB s/cargador": "Xiaomi Mi 15T 5G 12GB 512GB",
    "Se 3ra Gen 40mm": "Apple Watch Se 3ra Gen 40mm",
    "Apple Fuente Apple Tipo C 20W": "CARGADOR APPLE 20w ORIGINAL TIPO C",
}


def completar_alias(index):
    """Conservar las asignaciones propias y usar una referencia si falta el color."""
    for alias, modelo in ALIAS.items():
        if not index.get(modelo):
            continue
        variantes = index.setdefault(alias, [])
        colores = {v["color"] for v in variantes}
        for v in index[modelo]:
            if v["color"] not in colores:
                variantes.append({"color": v["color"], "src": v["src"]})
                colores.add(v["color"])
        if None not in colores:
            variantes.append({"color": None, "src": variantes[0]["src"]})


def fusionar_manuales(existing_index, index):
    """Las variantes manuales (fotos reales de usados -> 'fotos'; imágenes corregidas a mano con
    scripts/imagen_producto.py -> 'fija') se administran fuera del manifest generado: se conservan y
    tienen prioridad, para que regenerar el índice nunca revierta una corrección."""
    for product, variants in existing_index.items():
        manual = [v for v in variants if v.get("fotos") or v.get("fija")]
        if manual:
            colores = {v.get("color") for v in manual}
            generated = index.get(product, [])
            index[product] = manual + [v for v in generated if v.get("color") not in colores]
    return index


def main():
    from PIL import Image

    source = ROOT / "outputs/catalogo-imagenes"
    target = ROOT / "web/static/catalog-images"
    target.mkdir(parents=True, exist_ok=True)
    existing_index = json.loads((target / "index.json").read_text()) if (target / "index.json").exists() else {}
    m = json.loads((source / "manifest.json").read_text())
    assets = {a["id"]: a for a in m["assets"] if a["estado"] == "generada_pendiente_revision"}
    index = {}
    done = set()
    for row in m["asignaciones"]:
        a = assets.get(row["asset_id"])
        if not a:
            continue
        name = Path(a["archivo"]).stem + ".webp"
        if name not in done and not (target / name).exists():
            with Image.open(source / a["archivo"]) as img:
                img.thumbnail((640, 640))
                img.save(target / name, "WEBP", quality=82, method=0)
        done.add(name)
        # Si la imagen tenía fondo blanco, existe su versión recortada al contorno (<id>-cut.webp): usar esa.
        cut = Path(a["archivo"]).stem + "-cut.webp"
        shown = cut if (target / cut).exists() else name
        index.setdefault(row["nombre"], []).append({"color": row["color_original"], "src": "/catalog-images/" + shown})
    index = fusionar_manuales(existing_index, index)
    completar_alias(index)
    (target / "index.json").write_text(json.dumps(index, ensure_ascii=False, separators=(",", ":")))
    print(f"{len(index)} products; {len(done)} reusable images; {sum(p.stat().st_size for p in target.iterdir())/1024/1024:.1f} MB")


if __name__ == "__main__":
    main()
