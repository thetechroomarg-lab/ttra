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
