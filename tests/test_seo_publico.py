from urllib.parse import quote
from web.catalogo import SECCIONES
from urllib.robotparser import RobotFileParser
from xml.etree import ElementTree

from fastapi.testclient import TestClient

from web.app import app


def test_sitemap_publico():
    client = TestClient(app, follow_redirects=False)
    base = "https://www.thetechroomarg.com"
    robots = RobotFileParser()
    robots.parse(client.get("/robots.txt").text.splitlines())
    assert robots.site_maps() == [base + "/sitemap.xml"]
    sitemap = ElementTree.fromstring(client.get("/sitemap.xml").content)
    urls = [loc.text for loc in sitemap.findall(".//{*}loc")]
    rutas = ["/", "/plan-canje", "/avisos-stock", "/trabajo"]
    rutas.append("/catalogo")
    rutas.extend("/catalogo?categoria=" + quote(c) for c in SECCIONES)
    assert sorted(urls) == sorted(base + ruta for ruta in rutas)
    for ruta in rutas:
        assert robots.can_fetch("Googlebot", base + ruta)
        page = client.get(ruta)
        assert page.status_code == 200
        assert page.text.count('rel="canonical"') == 1
        assert f'rel="canonical" href="{base}{ruta}"' in page.text
        assert "noindex" not in page.text.lower()
        assert "noindex" not in page.headers.get("X-Robots-Tag", "").lower()

    assert robots.can_fetch("Googlebot", base + "/login.html")
    assert "noindex" in client.get("/login.html").text
    assert not robots.can_fetch("Googlebot", base + "/admin")
    assert not robots.can_fetch("Googlebot", base + "/perfil.html")


def test_urls_search_console(monkeypatch):
    import web.app as appmod

    monkeypatch.setattr(appmod, "_cargar_productos", lambda: [
        {"nombre": "PlayStation 5 Slim <Digital>", "categoria": "Gaming"},
        {"nombre": "MOTO E15", "categoria": "Motorola"},
    ])
    client = TestClient(app, follow_redirects=False)
    gaming = client.get("/catalogo?categoria=Gaming")
    assert gaming.status_code == 200
    assert '<h1 id="catalog-title">Gaming<span>' in gaming.text
    assert "PlayStation 5 Slim &lt;Digital&gt;" in gaming.text
    assert "MOTO E15" not in gaming.text
    assert 'href="https://www.thetechroomarg.com/catalogo?categoria=Gaming"' in gaming.text
    login = "/login.html?volver=/catalogo?categoria%3DCelulares%26buscar=1&q=Xiaomi+Redmi+Note+14+PRO+5G+12GB+512GB"
    robots = RobotFileParser()
    robots.parse(client.get("/robots.txt").text.splitlines())
    for ruta in (login, "/blackhole"):
        assert robots.can_fetch("Googlebot", "https://www.thetechroomarg.com" + ruta)
        page = client.get(ruta)
        assert page.status_code == 200
        assert '<meta name="robots" content="noindex' in page.text


def test_busqueda_xiaomi_canonica_de_celulares():
    client = TestClient(app, follow_redirects=False)
    categoria = "https://www.thetechroomarg.com/catalogo?categoria=Celulares"
    busqueda = categoria + "&buscar=1&q=Xiaomi+Redmi+Note+14+PRO+5G+12GB+512GB"
    for url in (busqueda, categoria):
        page = client.get(url)
        assert page.status_code == 200
        assert page.text.count('rel="canonical"') == 1
        assert f'<link rel="canonical" href="{categoria}">' in page.text
        assert "noindex" not in page.text.lower()
    assert "buscar=1" not in client.get("/sitemap.xml").text


def _catalogo_de_prueba(monkeypatch):
    import web.app as appmod

    monkeypatch.setattr(appmod, "_cargar_productos", lambda: [
        {"nombre": "MOTO E15 2GB 64GB", "categoria": "Motorola", "usd": 170, "pesos": 290700,
         "transferencia": 299691, "colores": ["Quarry Blue"], "proveedor": "secreto"},
        {"nombre": "Parlante </script> raro", "categoria": "Motorola"},
    ])
    return TestClient(app, follow_redirects=False)


def test_llms_txt_describe_la_tienda_y_lista_precios_publicos(monkeypatch):
    r = _catalogo_de_prueba(monkeypatch).get("/llms.txt")

    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/plain")
    assert "Córdoba" in r.text and "https://wa.me/543512145217" in r.text
    assert ("- [MOTO E15 2GB 64GB](https://www.thetechroomarg.com/?producto=MOTO%20E15%202GB%2064GB): "
            "US$170 · $290.700 en efectivo · $299.691 por transferencia · colores: Quarry Blue") in r.text
    assert "Garantía oficial mundial" in r.text
    # Sin precio no se lista, y nunca datos internos.
    assert "Parlante" not in r.text and "secreto" not in r.text


def test_categoria_publica_datos_estructurados_de_productos(monkeypatch):
    import json
    import re

    page = _catalogo_de_prueba(monkeypatch).get("/catalogo?categoria=Celulares")

    bloque = re.search(r'<script type="application/ld\+json">(.*?)</script>', page.text, re.S).group(1)
    datos = json.loads(bloque)
    assert datos["@type"] == "ItemList"
    productos = [e["item"] for e in datos["itemListElement"]]
    assert productos[0]["name"] == "MOTO E15 2GB 64GB"
    assert productos[0]["offers"]["price"] == 170
    assert productos[0]["offers"]["priceCurrency"] == "USD"
    assert "US$170 · $290.700" in page.text
    assert "secreto" not in page.text and len(productos) == 1
