"""Mantenimiento de los avisos externos de /trabajo (cuenta especial TTRA).

Lo usa la rutina semanal: Claude revisa en la web si cada aviso sigue vigente y con estos
subcomandos lee, borra, renueva y repone. Todo opera SOLO sobre avisos de la cuenta TTRA que
tienen origen_url; nunca toca avisos de otras cuentas.

  contar                       cuántos avisos externos hay y la meta (150)
  listar                       JSON con id, puesto, empresa, zona, origen_url de cada uno
  eliminar ID [ID ...]         borra esos avisos (los que ya no están vigentes)
  renovar ID [ID ...]          le da 30 días más a los que siguen vigentes
  cargar archivo.json          agrega avisos nuevos (mismo formato que cargar_avisos_externos.py);
                               saltea links ya cargados y se frena al llegar a la meta
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), "..", "web", ".env"))
from scripts.cargar_avisos_externos import preparar
from web import avisos
from web.supabase_client import get_client

META = 150
CELULAR_CUENTA_TTRA = "0000000000"


def cuenta_ttra(client) -> str:
    filas = client.table("clientes").select("id").eq("celular", CELULAR_CUENTA_TTRA).execute().data
    if not filas:
        raise SystemExit("No existe la cuenta TTRA. Correr scripts/crear_cuenta_ttra.py --aplicar.")
    return filas[0]["id"]


def externos(client) -> list:
    cuenta = cuenta_ttra(client)
    filas = client.table("avisos_empleo").select("*").eq("cliente_id", cuenta).execute().data or []
    return [f for f in filas if f.get("origen_url")]


def _propios(client, ids) -> list:
    por_id = {f["id"]: f for f in externos(client)}
    ajenos = [i for i in ids if i not in por_id]
    if ajenos:
        print(f"Ignorados (no son avisos externos de TTRA): {', '.join(ajenos)}")
    return [por_id[i] for i in ids if i in por_id]


def eliminar(client, ids) -> int:
    filas = _propios(client, ids)
    for f in filas:
        avisos.borrar(client, f["id"])
    return len(filas)


def renovar(client, ids) -> int:
    filas = _propios(client, ids)
    for f in filas:
        client.table("avisos_empleo").update(
            {"vence_en": avisos._vence_en(), "actualizado_en": avisos._ahora()}
        ).eq("id", f["id"]).execute()
    return len(filas)


def cargar(client, crudos, meta=META) -> tuple[int, list]:
    cuenta = cuenta_ttra(client)
    existentes = {f["origen_url"] for f in externos(client)}
    cupo = meta - len(existentes)
    validos, errores = preparar(crudos)
    cargados = 0
    for fila in validos:
        if cargados >= cupo:
            break
        if fila["origen_url"] in existentes:
            continue
        avisos.crear_externo(client, cuenta, fila)
        existentes.add(fila["origen_url"])
        cargados += 1
    return cargados, errores


def main(argv) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 1
    cmd, args, client = argv[1], argv[2:], get_client()
    if cmd == "contar":
        print(f"{len(externos(client))} avisos externos (meta {META})")
    elif cmd == "listar":
        print(json.dumps([{k: f.get(k) for k in ("id", "puesto", "empresa", "zona", "origen_url")}
                          for f in externos(client)], ensure_ascii=False, indent=1))
    elif cmd == "eliminar":
        print(f"Eliminados: {eliminar(client, args)}")
    elif cmd == "renovar":
        print(f"Renovados: {renovar(client, args)}")
    elif cmd == "cargar":
        with open(args[0], encoding="utf-8") as fh:
            cargados, errores = cargar(client, json.load(fh))
        for i, puesto, motivo in errores:
            print(f"MAL  #{i} {puesto}: {motivo}")
        print(f"Cargados: {cargados}. Total ahora: {len(externos(client))}")
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
