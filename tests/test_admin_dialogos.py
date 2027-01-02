"""No deben volver los diálogos del navegador a la UI operativa."""
import re
import subprocess
from html.parser import HTMLParser
from pathlib import Path

from tests.test_app_saldo_cadete import _clientes

ROOT = Path(__file__).resolve().parents[1]
NATIVO = re.compile(r'(?<![\w.])(?:window\.)?(?:alert|confirm|prompt)\s*\(')


def test_plantillas_operativas_sin_dialogos_nativos():
    for nombre in ('web/app.py', 'web/paginas_admin.py', 'web/paginas_cadete.py', 'web/ui/admin_secciones.js.html'):
        codigo = (ROOT / nombre).read_text()
        assert not NATIVO.search(codigo), nombre


class Scripts(HTMLParser):
    def __init__(self):
        super().__init__()
        self.scripts = []
        self._script = None

    def handle_starttag(self, tag, attrs):
        if tag == 'script' and not dict(attrs).get('src') and dict(attrs).get('type', '') in ('', 'text/javascript'):
            self._script = ''

    def handle_data(self, data):
        if self._script is not None:
            self._script += data

    def handle_endtag(self, tag):
        if tag == 'script' and self._script is not None:
            self.scripts.append(self._script)
            self._script = None


def test_paginas_operativas_cargan_dialogos_y_js_valido(monkeypatch):
    _, admin, cadete = _clientes(monkeypatch)
    for cliente, url in ((admin, '/admin/clientes'), (admin, '/admin/cadete/saldo'),
                         (admin, '/admin/cadetes'), (cadete, '/admin/cadete'), (cadete, '/admin/cadete/papelera')):
        pagina = cliente.get(url)
        assert pagina.status_code == 200, url
        assert '/admin-dialogos.js' in pagina.text, url
        parser = Scripts()
        parser.feed(pagina.text)
        for script in parser.scripts:
            assert not NATIVO.search(script), url
            check = subprocess.run(['node', '--check'], input=script, text=True, capture_output=True)
            assert check.returncode == 0, f'{url}: {check.stderr}'


def test_pago_muestra_cta_y_oculta_control_archivo(monkeypatch):
    _, admin, _ = _clientes(monkeypatch)
    pagina = admin.get('/admin/cadete/saldo').text
    assert 'id="pago-comprobante" type="file" accept="image/*,application/pdf" hidden' in pagina
    assert 'id="pago-elegir-comprobante" type="button"' in pagina
    assert 'Elegir comprobante' in pagina
    assert 'id="pago-nombre-comprobante"' in pagina
