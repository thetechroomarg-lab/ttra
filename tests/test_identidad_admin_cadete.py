from pathlib import Path
import re
ROOT = Path(__file__).resolve().parents[1]


def token(css, key):
    return re.search(r'--'+key+r':\s*(#[0-9a-fA-F]{6})', css).group(1).lower()


def test_ambos_paneles_comparten_rojo_y_ambar_de_la_tienda():
    tienda = (ROOT/'web/static/pizarra.css').read_text()
    operativo = (ROOT/'web/ui/operations_editorial.css.html').read_text()
    for op, web in [('op-accent','pz-red'), ('op-accent-hover','pz-red-hover'), ('op-warning','pz-amber'), ('op-focus','pz-amber'), ('op-bg','pz-board'), ('op-surface','pz-cell'), ('op-surface-2','pz-frame'), ('op-text','pz-plate'), ('op-text-dim','pz-dim')]:
        assert token(operativo, op) == token(tienda, web), op
    for path in ('web/ui/admin_clientes.css.html','web/ui/cadete.css.html','web/app.py'):
        css = (ROOT/path).read_text()
        assert token(css,'op-accent') == token(tienda,'pz-red'),path
        assert token(css,'op-accent-hover') == token(tienda,'pz-red-hover'),path


def test_volver_y_acciones_del_panel_cadetes_tienen_estilo_propio(monkeypatch):
    from tests.test_app_saldo_cadete import _clientes
    fake, admin, cadete = _clientes(monkeypatch)
    fake.table('cadetes').insert({'id':'cadete-inactivo','nombre':'Inactivo demo','email':'inactivo@example.invalid','aprobado':True,'activo':False,'slug':'inactivo'}).execute()
    paginas = ((admin,'/admin/cadetes','/admin/clientes'),(admin,'/admin/cadete/saldo','/admin/clientes'),(cadete,'/admin/cadete/saldo','/admin/cadete'),(cadete,'/admin/cadete/papelera','/admin/cadete'))
    for cliente,url,destino in paginas:
        html=cliente.get(url).text
        assert re.search(r'class="[^\"]*ttra-volver-flecha[^\"]*" href="'+re.escape(destino)+r'"[^>]*aria-label="Volver"',html),url
        assert 'M19 12H5M11 6l-6 6 6 6' in html,url
    css=(ROOT/'web/static/admin-dialogos.css').read_text()
    assert '.btn-accion' in css and '.btn-baja' in css
    assert '.admin-volver' in css
