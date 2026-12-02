"""Crea la cuenta especial "TTRA" que publica los avisos externos de /trabajo.

Uso:
  .venv/bin/python scripts/crear_cuenta_ttra.py              # solo mira si existe
  .venv/bin/python scripts/crear_cuenta_ttra.py --aplicar    # la crea si falta

Es un contacto sin login: sin usuario de auth, sin mail y con celular de relleno, así nadie
puede entrar con ella ni recibe mailings. Imprime su id para --cliente del cargador.
"""
import os
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), "..", "web", ".env"))
from web.supabase_client import get_client

CELULAR_RELLENO = "0000000000"


def main(argv):
    client = get_client()
    existe = client.table("clientes").select("id,nombre,apellido").eq(
        "celular", CELULAR_RELLENO).execute().data
    if existe:
        print(f"Ya existe: {existe[0]['id']} ({existe[0]['nombre']} {existe[0]['apellido']})")
        return 0
    if "--aplicar" not in argv:
        print("No existe todavía. Usá --aplicar para crearla.")
        return 0
    cliente_id = str(uuid.uuid4())
    client.table("clientes").insert({
        "id": cliente_id, "nombre": "TTRA", "apellido": "Avisos externos",
        "celular": CELULAR_RELLENO, "provincia": "Córdoba", "tipo_cliente": "minorista",
    }).execute()
    print(f"Creada: {cliente_id}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
