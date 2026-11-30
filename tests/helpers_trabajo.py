import base64
import json

import itsdangerous
from fastapi.testclient import TestClient

import web.app as appmod
import web.email_util as email_util
from tests.fakes_supabase import FakeSupabaseClient


class _BucketTrabajo:
    def __init__(self, guardados):
        self.guardados = guardados

    def upload(self, ruta, contenido, opciones=None):
        self.guardados[ruta] = contenido

    def remove(self, rutas):
        for ruta in rutas:
            self.guardados.pop(ruta, None)

    def create_signed_url(self, ruta, segundos):
        return {"signedURL": f"https://storage.test/firmada/{ruta}?exp={segundos}"}


class FakeStorageTrabajo:
    def __init__(self):
        self.guardados = {}

    def from_(self, _bucket):
        return _BucketTrabajo(self.guardados)


def entorno_trabajo(monkeypatch):
    fake = FakeSupabaseClient()
    fake.storage = FakeStorageTrabajo()
    monkeypatch.setattr(appmod, "get_client", lambda: fake)
    monkeypatch.setattr(appmod, "ADMIN_CLIENTES_PASSWORD", "clave-admin")
    fake.correos = []

    def _enviar(destinatario, asunto, html, adjuntos=None, reply_to=None):
        fake.correos.append({"para": destinatario, "asunto": asunto, "html": html,
                             "adjuntos": adjuntos or [], "reply_to": reply_to})

    monkeypatch.setattr(appmod, "enviar_email", _enviar)
    monkeypatch.setattr(email_util, "enviar_email", _enviar)
    cliente = TestClient(appmod.app, base_url="https://testserver")
    return cliente, fake


def iniciar_sesion(client: TestClient, cliente_id: str):
    """Deja al TestClient con la cookie de sesión de ese cliente (firmada como Starlette)."""
    datos = base64.b64encode(json.dumps({"cliente_id": cliente_id}).encode("utf-8"))
    firma = itsdangerous.TimestampSigner(str(appmod._session_secret)).sign(datos)
    client.cookies.set("session", firma.decode("utf-8"))
