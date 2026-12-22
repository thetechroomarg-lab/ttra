import ast
import json
from pathlib import Path

from fastapi.testclient import TestClient

import web.app as appmod
from web import mcp_publico

PRODUCTOS = [
    {"nombre": "Samsung A56 8GB 256GB", "categoria": "Samsung", "usd": 400, "pesos": 684000,
     "transferencia": 705154, "colores": ["Black"], "proveedor": "secreto"},
    {"nombre": "Samsung A17 4GB 128GB", "categoria": "Samsung", "usd": 200},
    {"nombre": "iPhone 14 128GB Usado", "categoria": "Apple - iPhone Usado", "usd": 350},
]


def _cliente(monkeypatch):
    def base_prohibida():
        raise AssertionError("El MCP no puede tocar la base")

    monkeypatch.setattr(appmod, "get_client", base_prohibida)
    monkeypatch.setattr(appmod, "_cargar_productos", lambda: [dict(p) for p in PRODUCTOS])
    return TestClient(appmod.app, follow_redirects=False)


def _rpc(cliente, metodo, params=None, **extra):
    return cliente.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": metodo, "params": params or {}}, **extra)


def _llamar(cliente, nombre, argumentos=None):
    r = _rpc(cliente, "tools/call", {"name": nombre, "arguments": argumentos or {}})
    return r.json()["result"]["structuredContent"]


def test_handshake(monkeypatch):
    c = _cliente(monkeypatch)

    inicio = _rpc(c, "initialize", {"protocolVersion": "2025-06-18"}).json()["result"]
    aviso = c.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"})

    assert inicio["protocolVersion"] == "2025-06-18"
    assert inicio["capabilities"] == {"tools": {}}
    assert aviso.status_code == 202 and not aviso.content
    assert c.get("/mcp").status_code == 405
    assert c.delete("/mcp").status_code == 405


def test_solo_hay_herramientas_de_lectura(monkeypatch):
    herramientas = _rpc(_cliente(monkeypatch), "tools/list").json()["result"]["tools"]

    assert [h["name"] for h in herramientas] == ["buscar_productos", "ver_garantias"]
    assert all(h["annotations"]["readOnlyHint"] is True for h in herramientas)


def test_el_modulo_no_puede_escribir():
    fuente = Path(mcp_publico.__file__).read_text(encoding="utf-8")
    importados = set()
    for nodo in ast.walk(ast.parse(fuente)):
        if isinstance(nodo, ast.Import):
            importados.update(a.name for a in nodo.names)
        elif isinstance(nodo, ast.ImportFrom):
            importados.update(f"{nodo.module}.{a.name}" for a in nodo.names)
    assert importados == {"json", "unicodedata", "web.aeo", "web.catalogo", "web.garantias"}
    assert "open(" not in fuente and "write" not in fuente


def test_buscar_filtra_ordena_y_no_muestra_usados_ni_datos_internos(monkeypatch):
    c = _cliente(monkeypatch)

    todo = _llamar(c, "buscar_productos")
    samsung = _llamar(c, "buscar_productos", {"texto": "SAMSUNG", "precio_max_usd": 300})
    usados = _llamar(c, "buscar_productos", {"texto": "usado"})

    assert [p["usd"] for p in todo["productos"]] == [200, 400]
    assert [p["nombre"] for p in samsung["productos"]] == ["Samsung A17 4GB 128GB"]
    assert [p["nombre"] for p in usados["productos"]] == ["iPhone 14 128GB Usado"]
    assert "secreto" not in json.dumps(todo)


def test_garantias_y_pedidos_invalidos(monkeypatch):
    c = _cliente(monkeypatch)

    assert _llamar(c, "ver_garantias")["garantias"][0]["tipo"] == "Apple"
    assert _rpc(c, "tools/call", {"name": "borrar_producto"}).json()["error"]["code"] == -32602
    assert _rpc(c, "resources/write").json()["error"]["code"] == -32601
    assert c.post("/mcp", content=b"{roto", headers={"content-type": "application/json"}).status_code == 400
    assert _rpc(c, "tools/list", headers={"origin": "https://otro-sitio.com"}).status_code == 403
