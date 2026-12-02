"""Carga avisos externos (ofertas de otros portales, con link al original) en avisos_empleo.

Uso:
  .venv/bin/python scripts/cargar_avisos_externos.py avisos.json            # solo simula
  .venv/bin/python scripts/cargar_avisos_externos.py avisos.json --aplicar --cliente <uuid>

El JSON es una lista de objetos con puesto, empresa, zona, sueldo, horario, origen_fuente
y origen_url. Por defecto no toca la base: valida todo y muestra qué haría.
Antes de aplicar hay que correr supabase/migrations/20261203_avisos_externos.sql.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from web import avisos  # noqa: E402

# Palabra clave en el puesto -> (grupo, rubro). El primero que coincide gana.
REGLAS = [
    (("moza", "mozo", "camarer"), ("Gastronomía", "Atención de salón")),
    (("barista", "bartender"), ("Gastronomía", "Barra y bebidas")),
    (("cocina", "cocinero", "parrillero", "panadero", "sushi"), ("Gastronomía", "Cocina")),
    (("promotor", "repositor", "activador"), ("Ventas y atención al cliente", "Promotoría y reposición")),
    (("cajer", "recepcion", "atención al público", "atención al cliente"),
     ("Ventas y atención al cliente", "Atención al cliente")),
    (("ejecutivo comercial", "asesor comercial", "comercial", "vendedor de calle"),
     ("Ventas y atención al cliente", "Ventas a empresas")),
    (("vendedor", "vendedora", "ventas"), ("Ventas y atención al cliente", "Vendedor de mostrador")),
    (("contable",), ("Administración y contabilidad", "Contabilidad e impuestos")),
    (("administrativ", "secretaria"), ("Administración y contabilidad", "Administración general")),
    (("maestranza", "ordenanza", "limpieza"), ("Hogar y servicios", "Limpieza")),
    (("chofer",), ("Logística y transporte", "Conducción")),
    (("repartidor", "empaquetador"), ("Logística y transporte", "Cadetería y mensajería")),
    (("depósito", "deposito", "logística", "logistica"), ("Logística y transporte", "Depósito y almacén")),
    (("herrero",), ("Oficios y construcción", "Herrería y soldadura")),
    (("pintor",), ("Oficios y construcción", "Pintura")),
    (("electric", "electromec"), ("Oficios y construcción", "Electricidad")),
    (("médico", "farmac"), ("Salud y bienestar", "Profesionales de la salud")),
    (("scrum", "sistemas", "e-commerce", "analista funcional"),
     ("Tecnología y software", "Desarrollo de software")),
]


def categoria(puesto: str) -> dict:
    p = puesto.lower()
    for claves, (grupo, rubro) in REGLAS:
        if any(c in p for c in claves):
            return {"grupo": grupo, "rubro": rubro, "especialidad": "Otros",
                    "otros_texto": puesto[:avisos.OTROS_TEXTO_MAX]}
    return {"grupo": "Otros", "otros_texto": puesto[:avisos.OTROS_TEXTO_MAX]}


def preparar(crudos: list) -> tuple[list, list]:
    validos, errores = [], []
    vistos = set()
    for i, c in enumerate(crudos, 1):
        try:
            fila = avisos.validar_externo({**categoria(c.get("puesto", "")), **c})
        except avisos.AvisoError as e:
            errores.append((i, c.get("puesto"), str(e)))
            continue
        if fila["origen_url"] in vistos:
            errores.append((i, c.get("puesto"), "link repetido"))
            continue
        vistos.add(fila["origen_url"])
        validos.append(fila)
    return validos, errores


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("archivo")
    ap.add_argument("--aplicar", action="store_true")
    ap.add_argument("--cliente", help="uuid de la cuenta que publica los avisos")
    args = ap.parse_args()
    validos, errores = preparar(json.loads(Path(args.archivo).read_text(encoding="utf-8")))
    for fila in validos:
        print(f"OK   {fila['puesto']} | {fila['zona']} | {fila['grupo']} > {fila.get('rubro')}")
    for i, puesto, motivo in errores:
        print(f"MAL  #{i} {puesto}: {motivo}")
    print(f"\n{len(validos)} válidos, {len(errores)} con error.")
    if not args.aplicar:
        print("Simulación: no se escribió nada. Usá --aplicar --cliente <uuid>.")
        return 0
    if not args.cliente or errores:
        print("Para aplicar hace falta --cliente y que no haya errores.")
        return 1
    from web.app import get_client
    client = get_client()
    for fila in validos:
        avisos.crear_externo(client, args.cliente, fila)
    print(f"Cargados {len(validos)} avisos.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
