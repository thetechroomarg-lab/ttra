"""Export exact product/color mappings and web-sized assets, preserving source originals."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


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
    (target / "index.json").write_text(json.dumps(index, ensure_ascii=False, separators=(",", ":")))
    print(f"{len(index)} products; {len(done)} reusable images; {sum(p.stat().st_size for p in target.iterdir())/1024/1024:.1f} MB")


if __name__ == "__main__":
    main()
