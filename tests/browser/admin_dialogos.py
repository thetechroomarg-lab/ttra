"""Browser regression against real HTML with fictional records and intercepted mutations."""
import json
import mimetypes
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect
from pytest import MonkeyPatch
from tests.test_app_saldo_cadete import _clientes
from web import app as appmod

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'outputs' / 'admin-dialogos'
BASE = 'https://admin-fixture.test'


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    monkeypatch = MonkeyPatch()
    fake, admin, cadete = _clientes(monkeypatch)
    hoy = appmod.entregas.ahora_argentina().date().isoformat()
    fake.table('movimientos_cadete').insert({'id':'demo-mov','tipo':'tarea','referencia_id':'demo-ref','descripcion':'Movimiento de prueba','monto_ars':6000,'creado_en':hoy+'T15:00:00+00:00'}).execute()
    fake.table('tareas_entrega').insert({'id':'demo-tarea','fecha_entrega':hoy,'titulo':'Tarea de prueba','nota':'Descripción demo','orden':1}).execute()
    fake.table('tareas_entrega').insert({'id':'demo-cadete','fecha_entrega':hoy,'titulo':'Tarea del cadete','nota':'Nota de prueba','asignado_a':'alejo','orden':2}).execute()
    fake.table('clientes').insert({'id':'demo-cliente','nombre':'Cliente de prueba','celular':'3510000000','email':'demo@example.invalid','provincia':'Córdoba'}).execute()
    fake.table('pagos_cadete').insert({'id':'demo-pago','monto_ars':1000,'creado_en':hoy+'T10:00:00+00:00','movimientos':0,'cadete':'alejo'}).execute()
    fake.table('cadetes').insert({'id':'demo-inactivo','nombre':'Cadete inactivo demo','email':'inactivo@example.invalid','aprobado':True,'activo':False,'slug':'demo-inactivo'}).execute()
    pages = {path: admin.get(path).text for path in ('/admin/cadete/saldo','/admin/clientes','/admin/cadetes','/admin/clientes/demo-cliente/historial')}
    pages['/admin/cadete'] = cadete.get('/admin/cadete').text
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for width,height in [(1366,768),(390,844),(320,568)]:
            ctx = browser.new_context(viewport={'width':width,'height':height},color_scheme='light',reduced_motion='reduce',service_workers='block')
            mutations=[]; natives=[]; errors=[]
            def route(r):
                u=urlsplit(r.request.url)
                if u.hostname!='admin-fixture.test': return r.abort()
                if r.request.method!='GET':
                    mutations.append((r.request.method,u.path,r.request.post_data or ''))
                    # No actual transactions are sent. Error exercises restore/notice.
                    return r.fulfill(status=400,content_type='application/json',body=json.dumps({'error':'Error de prueba'}))
                if u.path=='/api/catalogo': return r.fulfill(content_type='application/json',body=json.dumps({'secciones':{'Prueba':[{'nombre':'Producto demo','usd':12.5}]}}))
                if u.path in pages: return r.fulfill(content_type='text/html; charset=utf-8',body=pages[u.path])
                static=ROOT/'web'/'static'/u.path.lstrip('/')
                if static.is_file() and static.suffix in ('.js','.css','.woff2','.png','.svg','.webmanifest'):
                    return r.fulfill(path=str(static),content_type=mimetypes.guess_type(static.name)[0] or 'application/octet-stream')
                return r.fulfill(content_type='application/json',body='{}')
            ctx.route('**/*',route)
            page=ctx.new_page();page.on('dialog',lambda d:(natives.append(d.type),d.dismiss()));page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto(BASE+'/admin/cadete/saldo',wait_until='domcontentloaded')
            assert page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--op-accent').trim()")=='#d52f27'
            select=page.get_by_role('button',name='Elegir comprobante');expect(select).to_be_visible()
            expect(page.locator('#pago-comprobante')).to_be_hidden()
            with page.expect_file_chooser() as chooser:
                select.click()
            chooser.value.set_files({'name':'comprobante-demo.pdf','mimeType':'application/pdf','buffer':b'%PDF-1.4\nprueba'})
            expect(page.locator('#pago-nombre-comprobante')).to_have_text('comprobante-demo.pdf')
            page.screenshot(path=str(OUT/f'archivo-{width}.png'))
            pagar=page.get_by_role('button',name='Registrar pago');pagar.click()
            dlg=page.locator('dialog.admin-dialogo[open]');expect(dlg).to_be_visible()
            expect(dlg).to_contain_text('¿Cuánto le transferiste?')
            assert dlg.evaluate('(d)=>d.scrollWidth<=d.clientWidth+1')
            assert dlg.evaluate('(d)=>getComputedStyle(d).backgroundColor.match(/\\d+/g).slice(0,3).every(v=>Number(v)<100)')
            page.screenshot(path=str(OUT/f'monto-{width}.png'))
            dlg.get_by_role('button',name='Cancelar').click();expect(dlg).to_have_count(0);assert not mutations
            pagar.click();dlg.locator('input').fill('0');dlg.get_by_role('button',name='Enviar').click();expect(dlg).to_contain_text('Ingresá un monto mayor a cero');dlg.get_by_role('button',name='Entendido').click();assert not mutations
            pagar.click();dlg.locator('input').fill('5.300');dlg.get_by_role('button',name='Enviar').click();expect(dlg).to_contain_text('¿Registrar un pago de $ 5.300?');expect(dlg).to_contain_text('le seguís debiendo $ 700');page.screenshot(path=str(OUT/f'confirmar-{width}.png'));dlg.get_by_role('button',name='Cancelar').click();assert not mutations
            pagar.click();dlg.locator('input').fill('7.000');dlg.get_by_role('button',name='Enviar').click();expect(dlg).to_contain_text('tu saldo a favor queda en $ 1.000');dlg.get_by_role('button',name='Aceptar').click();expect(dlg).to_contain_text('Error de prueba');assert len(mutations)==1 and mutations[0][:2]==('POST','/admin/cadete/movimientos/pagar');assert '7000' in mutations[0][2] and 'comprobante-demo.pdf' in mutations[0][2];dlg.get_by_role('button',name='Entendido').click();expect(pagar).to_be_enabled()
            # Edit/borrar use exact previous PUT/DELETE pathways, but cancel has no side effect.
            page.get_by_role('button',name='Editar monto').click();expect(dlg.locator('input')).to_have_value('6000');expect(dlg.locator('input')).to_have_attribute('inputmode','numeric');expect(dlg).to_contain_text('sin puntos ni comas');dlg.get_by_role('button',name='Cancelar').click();assert len(mutations)==1
            page.get_by_role('button',name='Borrar',exact=True).click();expect(dlg).to_contain_text('¿Borrar este movimiento?');dlg.get_by_role('button',name='Cancelar').click();assert len(mutations)==1
            page.goto(BASE+'/admin/clientes',wait_until='domcontentloaded')
            edit=page.locator('.btn-editar-texto-tarea').first;expect(edit).to_be_visible();edit.click();expect(dlg.locator('input')).to_have_value('Tarea de prueba');dlg.locator('input').fill('Título modificado');dlg.get_by_role('button',name='Aceptar').click();expect(dlg.locator('input')).to_have_value('Descripción demo');dlg.get_by_role('button',name='Cancelar').click();assert len(mutations)==1
            # Enlace en el editor conserva la selección original tras el panel flotante.
            page.locator('a[href="#clientes"]').click()
            page.locator('.cliente-check').first.check()
            page.locator('#btn-mail-masivo').click()
            expect(page.locator('#modal-mail')).to_be_visible()
            assert page.locator('#salir').evaluate('(e)=>!!e.closest("[inert]")'), 'El fondo debe quedar inerte'
            assert page.locator('#modal-mail').evaluate('(e)=>getComputedStyle(e).backdropFilter.includes("blur")')
            # Intentar enfocar una acción de fondo no puede sacar el foco del panel.
            page.locator('#salir').evaluate('(e)=>e.focus()')
            assert page.evaluate('!!document.activeElement.closest("#modal-mail")')
            for _ in range(9):
                page.keyboard.press('Tab')
                assert page.evaluate('!!document.activeElement.closest("#modal-mail")')
            editor=page.locator('#mail-mensaje');editor.fill('Texto de prueba')
            editor.evaluate('(e)=>{const r=document.createRange();r.selectNodeContents(e);const s=getSelection();s.removeAllRanges();s.addRange(r)}')
            page.locator('#mail-agregar-link').click();expect(dlg).to_contain_text('Pegá el enlace');dlg.locator('input').fill('https://example.invalid/demo');dlg.get_by_role('button',name='Aceptar').click();expect(editor.locator('a')).to_have_text('Texto de prueba');expect(editor.locator('a')).to_have_attribute('href','https://example.invalid/demo')
            page.locator('#mail-cancelar').click();assert len(mutations)==1
            expect(page.locator('#modal-mail')).to_be_hidden()
            assert not page.locator('#salir').evaluate('(e)=>!!e.closest("[inert]")')
            # Panel de Plan Canje situado dentro de una sección, no en la raíz.
            page.locator('a[href="#canjes"]').click()
            page.locator('#canje-modal-publicar').evaluate('(e)=>e.hidden=false')
            expect(page.locator('#canje-modal-publicar')).to_be_visible()
            assert page.locator('#salir').evaluate('(e)=>!!e.closest("[inert]")')
            assert not page.locator('#canje-publicar-usd').evaluate('(e)=>!!e.closest("[inert]")')
            page.locator('#canje-modal-publicar .canje-modal-cancelar').click()
            expect(page.locator('#canje-modal-publicar')).to_be_hidden()
            assert not page.locator('#salir').evaluate('(e)=>!!e.closest("[inert]")')
            # Un upload de comprobante antiguo conserva exactamente la ruta y FormData.
            page.goto(BASE+'/admin/cadete/saldo',wait_until='domcontentloaded')
            with page.expect_file_chooser() as chooser:
                page.get_by_role('button',name='Subir comprobante').click()
            chooser.value.set_files({'name':'viejo-demo.pdf','mimeType':'application/pdf','buffer':b'%PDF-1.4\nprueba'})
            expect(dlg).to_contain_text('Error de prueba');assert len(mutations)==2 and mutations[-1][:2]==('POST','/admin/cadete/pagos/demo-pago/comprobante') and 'viejo-demo.pdf' in mutations[-1][2];dlg.get_by_role('button',name='Entendido').click()
            # Cadete: mismos colores, modal bloqueante, precio decimal y acciones activas solo dentro.
            page.goto(BASE+'/admin/cadete',wait_until='domcontentloaded')
            assert page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--op-accent').trim()")=='#d52f27'
            assert page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--op-warning').trim()")=='#ffb21a'
            recibo=page.locator('.btn-recibo-nota[data-id="demo-cadete"]');expect(recibo).to_be_visible();recibo.click()
            manual=page.locator('#modal-recibo-manual');expect(manual).to_be_visible()
            assert page.locator('#salir').evaluate('(e)=>!!e.closest("[inert]")')
            assert manual.evaluate('(e)=>getComputedStyle(e).backdropFilter.includes("blur")')
            page.locator('#recibo-manual-item-buscar').fill('Producto demo');page.locator('#recibo-manual-sugerencias li').click()
            precio=page.locator('.recibo-manual-precio');expect(precio).to_have_attribute('inputmode','decimal');precio.fill('14.50');expect(page.locator('#recibo-manual-total')).to_have_text('14.50')
            assert page.locator('#recibo-manual-enviar').evaluate('(e)=>getComputedStyle(e).backgroundColor')=='rgb(213, 47, 39)'
            page.screenshot(path=str(OUT/f'cadete-recibo-{width}.png'))
            page.locator('#recibo-manual-cancelar').click();expect(manual).to_be_hidden();assert not page.locator('#salir').evaluate('(e)=>!!e.closest("[inert]")')
            page.locator('.btn-editar-entrega[data-id="demo-cadete"]').click();expect(dlg).to_contain_text('Nueva fecha de entrega');dlg.get_by_role('button',name='Cancelar').click()
            assert len(mutations)==2
            page.goto(BASE+'/admin/cadete/saldo',wait_until='domcontentloaded')
            page.get_by_role('button',name='Editar monto').click();dlg.locator('input').fill('5300');dlg.get_by_role('button',name='Enviar').click();expect(dlg).to_contain_text('No se pudo guardar');assert mutations[-1][:2]==('PUT','/admin/cadete/movimientos/demo-mov') and json.loads(mutations[-1][2])=={'monto_ars':5300};dlg.get_by_role('button',name='Entendido').click()
            # Todos los regresar conservan destinos; estado de cadete mantiene doble acción.
            page.goto(BASE+'/admin/cadetes',wait_until='domcontentloaded')
            volver=page.get_by_role('link',name='Volver',exact=True);expect(volver).to_have_attribute('href','/admin/clientes')
            assert volver.evaluate('(e)=>{const c=getComputedStyle(e);return c.width==="48px" && c.height==="48px" && c.borderRadius==="50%"}')
            baja=page.get_by_role('button',name='Dar de baja');reactivar=page.get_by_role('button',name='Reactivar');expect(baja).to_be_visible();expect(reactivar).to_be_visible()
            assert reactivar.evaluate('(e)=>getComputedStyle(e).appearance')=='none'
            assert reactivar.evaluate('(e)=>getComputedStyle(e).backgroundColor')=='rgb(213, 47, 39)'
            page.screenshot(path=str(OUT/f'cadetes-{width}.png'))
            n=len(mutations);baja.click();expect(page.get_by_role('button',name='¿Seguro? Tocá de nuevo')).to_be_visible();assert len(mutations)==n
            page.get_by_role('button',name='¿Seguro? Tocá de nuevo').click();expect(page.locator('#aviso')).to_contain_text('No se pudo guardar el cambio');assert mutations[-1][:2]==('POST','/admin/cadetes/cadete-test/desactivar')
            reactivar.click();expect(page.locator('#aviso')).to_contain_text('No se pudo guardar el cambio');assert mutations[-1][:2]==('POST','/admin/cadetes/demo-inactivo/activar')
            volver.click();expect(page).to_have_url(BASE+'/admin/clientes')
            page.goto(BASE+'/admin/clientes/demo-cliente/historial',wait_until='domcontentloaded');expect(page.get_by_role('link',name='Volver',exact=True)).to_have_attribute('href','/admin/clientes/lista')
            assert not natives,natives
            assert not errors,errors
            print(f'PASS {width} × {height}: selector, pago, cancelaciones, errores, edición de tarea, sin ventanas nativas')
            ctx.close()
        browser.close()
    monkeypatch.undo()

if __name__=='__main__': main()
